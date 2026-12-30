
import torch
import comfy.model_management
import comfy.ops
import comfy.quant_ops
from comfy.ldm.minimax import model as h3
from comfy.ldm.modules.attention import get_attention_function
from comfy_api.latest import io
from comfy_extras.nodes_model_advanced import ModelAttentionBackend
from comfy_extras.nodes_sparse_attention import BlockSparseAttention
from comfy_extras.nodes_slg import SkipLayerGuidanceDiTSimple

from .. import preview_decoder, preview_override
from .contracts import schema as nodes_schema, PIPE, ensure_pipe, evolve, patch_models, require
from ..console import say

Pipe = io.Custom(PIPE)


def chunk_feed_forward(model, chunks, threshold=4096):
    """A copy of the MiniMax H3 model whose feed-forward layers run over the packed tokens in `chunks` pieces (exact: rows are independent).
    The result is written over the input, which the block makes for this call alone."""
    patched = model.clone()
    blocks = getattr(patched.get_model_object("diffusion_model"), "blocks", None)
    if not blocks or not hasattr(blocks[0], "mlp") or not hasattr(blocks[0].mlp, "fc1"):
        return model

    def forward_of(mlp):
        def forward(x):
            if x.shape[0] <= threshold:
                return comfy.ops.linear_input_act(mlp.fc2, mlp.fc1(x), "swiglu")
            for part in torch.chunk(x, chunks, dim=0):
                part.copy_(comfy.ops.linear_input_act(mlp.fc2, mlp.fc1(part), "swiglu"))
            return x
        return forward

    for index, block in enumerate(blocks):
        patched.add_object_patch(f"diffusion_model.blocks.{index}.mlp.forward", forward_of(block.mlp))
    return patched


def chunk_attention(model, groups, rows=8192, threshold=32768):
    """A copy of the MiniMax H3 model whose dense attention runs over its heads in `groups` pieces (exact: heads are independent). Only one
    piece's queries, keys and values exist at a time, and the result is written over the input, which the block makes for this call alone.
    Every further piece costs one more qkv projection. The sparse attention path projects in slices already and does not use this."""
    patched = model.clone()
    blocks = getattr(patched.get_model_object("diffusion_model"), "blocks", None)
    if not blocks or not hasattr(blocks[0], "attn"):
        return model
    ck = comfy.quant_ops.ck

    def forward_of(attn):
        original = attn.forward
        inner = attn.heads * attn.head_dim

        def forward(x, rope_freqs=None, transformer_options={}):
            count = x.shape[0]
            if rope_freqs is None or count <= threshold:
                return original(x, rope_freqs, transformer_options)
            qw = comfy.model_management.cast_to(attn.q_norm.weight, device=x.device)
            kw = comfy.model_management.cast_to(attn.k_norm.weight, device=x.device)
            rot = rope_freqs.shape[-3] * 2
            result = torch.empty(count, attn.heads, attn.head_dim, dtype=x.dtype, device=x.device)
            size = -(-attn.heads // groups)
            for first in range(0, attn.heads, size):
                heads = min(size, attn.heads - first)
                held = [torch.empty(1, heads, count, attn.head_dim, dtype=x.dtype, device=x.device) for _ in range(3)]
                for start in range(0, count, rows):
                    projected = [part.view(1, -1, attn.heads, attn.head_dim) for part in attn.qkv_proj(x[start:start + rows]).split(inner, dim=-1)]
                    ck.rms_rope_split_half_(projected[0], projected[1], rope_freqs[:, start:start + rows], qw, kw, epsilon=attn.q_norm.eps, rot_dim=rot)
                    for whole, part in zip(held, projected):
                        whole[:, :, start:start + rows] = part[:, :, first:first + heads].transpose(1, 2)
                    del projected, part
                del whole
                # the containers hold the only references, so the attention can free each tensor as soon as it has read it
                queries, keys, values = (h3.AttentionTensorContainer(held.pop(0)) for _ in range(3))
                out = h3.optimized_attention(queries, keys, values, heads, preferred_attention=attn.comfy_attention, mask=None, skip_reshape=True,
                                             transformer_options=transformer_options)
                result[:, first:first + heads] = out.view(count, heads, attn.head_dim)
                del out
            for start in range(0, count, rows):
                x[start:start + rows] = attn.out_proj(result[start:start + rows].flatten(1))
            return x
        return forward

    for index, block in enumerate(blocks):
        patched.add_object_patch(f"diffusion_model.blocks.{index}.attn.forward", forward_of(block.attn))
    return patched


class Performance(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("PERFORMANCE", "", "Speed & Memory Settings", inputs=[Pipe.Input("pipe", optional=True), io.Model.Input("model", optional=True),
                                 io.Combo.Input("attention", options=["as loaded", "pytorch attention", "comfy kitchen attention"]),
                                 io.Int.Input("ffn_chunks", default=2, min=1, max=64, tooltip="MiniMax H3 feed-forward chunks; other families retain their implementation."),
                                 io.Boolean.Input("sparse_attention", default=False, tooltip="Video Sparse Attention from 20% of the schedule on. Only for VSA-trained MiniMax H3 checkpoints (FastH3-VSA); others lose quality. Leave Sol attention off with it."),
                                 io.Float.Input("keep_percent", default=10.0, min=0.5, max=100.0, step=0.1),
                                 io.Boolean.Input("use_slg", default=False, tooltip="Skip layer guidance: skips the listed layers on the early steps. Most MOSS checkpoints are tuned with it, layer 22, ending at 0.5."),
                                 io.String.Input("slg_layers", default="22", tooltip="Comma separated layer indices skipped during guidance."),
                                 io.Float.Input("slg_start", default=0.0, min=0.0, max=1.0, step=0.01),
                                 io.Float.Input("slg_end", default=0.5, min=0.0, max=1.0, step=0.01),
                                 io.Float.Input("vsa_start", default=0.2, min=0.0, max=1.0, step=0.01, optional=True, tooltip="Video sparse attention: attention stays dense before this point of the schedule."),
                                 io.Float.Input("vsa_end", default=1.0, min=0.0, max=1.0, step=0.01, optional=True, tooltip="Video sparse attention: attention returns to dense after this point."),
                                 io.Int.Input("vsa_min_tokens", default=12288, min=0, max=1 << 20, step=512, optional=True, tooltip="Video sparse attention: sequences shorter than this stay dense."),
                                 io.String.Input("vsa_dense_blocks", default="", optional=True, tooltip="Video sparse attention: transformer blocks that always run dense, e.g. '0, 1, 47-49'. Empty: none."),
                                 io.Combo.Input("vsa_conditioning", options=["exact_kv", "exact_kv_and_rows", "text_and_audio", "off"], default="exact_kv_and_rows", optional=True,
                                                tooltip="Video sparse attention: how much of the text, audio and references is attended exactly. exact_kv_and_rows also keeps the audio rows dense; "
                                                        "text_and_audio lets references go sparse with the video; off makes everything sparse.")],
                         outputs=[Pipe.Output(), io.Model.Output("model")])

    @classmethod
    def execute(cls, pipe=None, attention="as loaded", ffn_chunks=2, sparse_attention=False, keep_percent=10.0,
                use_slg=False, slg_layers="22", slg_start=0.0, slg_end=0.5,
                vsa_start=0.2, vsa_end=1.0, vsa_min_tokens=12288, vsa_dense_blocks="", vsa_conditioning="exact_kv_and_rows", model=None):
        pipe = evolve(ensure_pipe(pipe, model=model), artifacts={"model": model} if model is not None else None)
        if sparse_attention and pipe["family"] != "minimax_h3":
            raise ValueError("This sparse-attention preset is specific to MiniMax H3.")

        def patch(model):
            if attention != "as loaded":
                model = ModelAttentionBackend.execute(model, attention).args[0]
            if pipe["family"] == "minimax_h3":
                if ffn_chunks > 1:
                    model = chunk_feed_forward(model, ffn_chunks)
                if sparse_attention:
                    model = BlockSparseAttention.execute(model, {"selection": "vsa", "keep_percent": keep_percent},
                                                         vsa_start, vsa_end, dense_blocks=vsa_dense_blocks, min_tokens=vsa_min_tokens, sink_conditioning=vsa_conditioning).args[0]
            if use_slg:
                model = SkipLayerGuidanceDiTSimple.execute(model, slg_start, slg_end, "", slg_layers).args[0]
            return model

        artifacts = patch_models(pipe, patch)
        return io.NodeOutput(evolve(pipe, "performance", {"attention": attention, "ffn_chunks": ffn_chunks,
                                                          "sparse_attention": sparse_attention, "keep_percent": keep_percent,
                                                          "use_slg": use_slg, "slg_layers": slg_layers,
                                                          "slg_start": slg_start, "slg_end": slg_end, "vsa_start": vsa_start, "vsa_end": vsa_end,
                                                          "vsa_min_tokens": vsa_min_tokens, "vsa_dense_blocks": vsa_dense_blocks, "vsa_conditioning": vsa_conditioning},
                                   artifacts, invalidate=("images", "audio", "video")), artifacts["model"])


class PreviewSettings(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("PREVIEW", "SETTINGS", "Live Preview Settings", description="Live sampling preview override. For MiniMax H3, select taeh3 from models/vae_approx to watch a decoded video preview while sampling.",
                         inputs=[Pipe.Input("pipe", optional=True), io.Model.Input("model", optional=True),
                                 io.Boolean.Input("enabled", default=False, tooltip="Patch the sampler to send live preview frames to this node."),
                                 io.Boolean.Input("override_default_preview", default=True, tooltip="Hide ComfyUI's own single-frame node preview while sampling; Samurai Forge's live preview and the progress bar stay."),
                                 io.Int.Input("max_resolution", default=512, min=64, max=2048, step=16, tooltip="Maximum preview width or height."),
                                 io.Int.Input("preview_frames", default=4096, min=1, max=4096, tooltip="Frames encoded into each live preview update."),
                                 io.Int.Input("preview_fps", default=12, min=1, max=60, tooltip="Playback rate for the live preview."),
                                 io.Int.Input("preview_quality", default=80, min=10, max=100, tooltip="JPEG quality of the preview frames."),
                                 io.Combo.Input("tiny_vae", options=preview_decoder.decoder_names(), default=preview_decoder.default_decoder(), tooltip="MiniMax H3 video preview: taeh3. Other video models can use latent2rgb or a matching tiny decoder.")],
                         hidden=[io.Hidden.unique_id], outputs=[Pipe.Output()])

    @classmethod
    def execute(cls, pipe=None, enabled=False, override_default_preview=True, max_resolution=512, preview_frames=4096, preview_fps=12,
                preview_quality=80, tiny_vae=preview_decoder.LATENT2RGB, model=None):
        pipe = evolve(ensure_pipe(pipe, model=model), artifacts={"model": model} if model is not None else None)
        artifacts = {"model": require(pipe, "model")}
        if enabled:
            artifacts = patch_models(pipe, lambda model: preview_override.apply(model, cls.hidden.unique_id if cls.hidden else None, label="V2", max_resolution=max_resolution,
                                     quality=preview_quality, suppress_default=override_default_preview, frames=preview_frames, fps=preview_fps, tiny_vae=tiny_vae))
        return io.NodeOutput(evolve(pipe, "preview", {"enabled": enabled, "override_default_preview": override_default_preview,
                                                        "max_resolution": max_resolution, "preview_frames": preview_frames,
                                                        "preview_fps": preview_fps, "tiny_vae": tiny_vae}, artifacts))


# label -> the name ComfyUI registers the attention function under; only those installed here are offered
BACKENDS = {"pytorch attention": "pytorch", "comfy kitchen int8": "comfy_kitchen_int8", "sage attention": "sage", "sage attention 3": "sage3"}


def sol_model(model, speedup):
    """`model` with Sol sparse attention, a fresh patch for each sampling so nothing of one run's attention carries into the next."""
    return BlockSparseAttention.execute(model, {"selection": "sol-attn", "tau": speedup["sol_tau"]}, speedup["sol_start_percent"], speedup["sol_end_percent"],
                                        extra_tokens=speedup["sol_extra_tokens"], sink_conditioning="exact_kv_and_rows", verbose=speedup.get("log_to_console", True)).args[0]


class H3Speedup(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        backends = ["as loaded", *(label for label, name in BACKENDS.items() if get_attention_function(name, None) is not None)]
        return nodes_schema("H3", "SPEEDUP", "Video Speedups (Experimental)", description="Optional MiniMax H3 speedups, all off by default. Place it after Speed & Memory Settings and Live Preview Settings and before Encode Video Prompt, with no model wire into the encode, first pass or second pass nodes. Compare the same seed with it bypassed.",
                            inputs=[Pipe.Input("pipe", optional=True), io.Model.Input("model", optional=True),
                                    io.Boolean.Input("sol_attention", default=False, tooltip="Sol-Attn block-sparse attention (ComfyUI's Model Sparse Attention, training-free). Skips low-scoring attention blocks, so the result differs from dense attention."),
                                    io.Combo.Input("sol_when", options=["both passes", "first pass only", "second pass only"], default="both passes",
                                                   tooltip="Which passes run sparse. The first pass forms the layout, the second only refines detail."),
                                    io.Float.Input("sol_tau", default=1.3, min=0.0, max=4.0, step=0.05, tooltip="Higher is sparser and faster: 1.0 keeps about 16% of blocks exact, 1.5 about 7%, 2.0 about 2.7%. Lower is closer to dense."),
                                    io.Float.Input("sol_start_percent", default=0.2, min=0.0, max=1.0, step=0.01, tooltip="Attention stays dense before this point of the schedule, where the composition forms."),
                                    io.Float.Input("sol_end_percent", default=1.0, min=0.0, max=1.0, step=0.01),
                                    io.Int.Input("sol_extra_tokens", default=256, min=0, max=256, step=64, tooltip="Extra top-scoring tokens kept per block. 256 is closest to dense."),
                                    io.Combo.Input("attention_backend", options=backends, default="as loaded", tooltip="Dense attention implementation, also used wherever sparse attention is inactive. The int8 and Sage backends are approximations."),
                                    io.Boolean.Input("keep_models_for_first_pass", default=False, tooltip="Video First Pass Preview decodes without unloading the sampling model first, so the refine pass need not load it again. Same output; may be slower or run low on VRAM with a large decode VAE."),
                                    io.Boolean.Input("log_to_console", default=True, tooltip="Print whether each attention shape really ran sparse, and why not.")],
                            outputs=[Pipe.Output(), io.Model.Output("model")])

    @classmethod
    def execute(cls, pipe=None, sol_attention=False, sol_when="both passes", sol_tau=1.3, sol_start_percent=0.2, sol_end_percent=1.0, sol_extra_tokens=256,
                attention_backend="as loaded", keep_models_for_first_pass=False, log_to_console=True, model=None):
        pipe = evolve(ensure_pipe(pipe, family="minimax_h3", model=model), artifacts={"model": model} if model is not None else None)
        if pipe["family"] != "minimax_h3":
            raise ValueError("Video Speedups (Experimental) is for MiniMax H3.")
        artifacts = {"model": require(pipe, "model")}
        if attention_backend != "as loaded":
            function = get_attention_function(BACKENDS.get(attention_backend), None)
            if function is None:
                raise ValueError(f"The attention backend '{attention_backend}' is not available on this machine.")

            def backend(model):
                model = model.clone()
                model.set_model_optimized_attention(function)
                return model
            artifacts = patch_models(pipe, backend)
        if sol_attention and pipe["settings"].get("performance", {}).get("sparse_attention"):
            raise ValueError("Turn off sparse_attention on the Speed & Memory Settings node to use Sol attention: one sparse method at a time.")

        settings = {"sol_attention": sol_attention, "sol_when": sol_when, "sol_tau": sol_tau, "sol_start_percent": sol_start_percent, "sol_end_percent": sol_end_percent,
                    "sol_extra_tokens": sol_extra_tokens, "attention_backend": attention_backend, "keep_models_for_first_pass": keep_models_for_first_pass,
                    "log_to_console": log_to_console}
        if log_to_console:
            say("experimental speedup: " + ", ".join(f"{key}={value}" for key, value in settings.items()))
        # the pipe keeps the plain model: each pass takes Sol on at sampling, on top of the LoRAs and preview it runs with
        return io.NodeOutput(evolve(pipe, "speedup", settings, artifacts, invalidate=("images", "audio", "video")),
                             sol_model(artifacts["model"], settings) if sol_attention else artifacts["model"])


NODES = [Performance, PreviewSettings, H3Speedup]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

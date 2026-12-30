"""Optional image second stage: the latent upscale (learned SesquiLSR or plain bicubic) and the Refine sampler after it."""

import comfy.model_management
import comfy.model_patcher
import comfy.utils
import folder_paths
import torch
from comfy_api.latest import io
from comfy_extras import nodes_hunyuan, nodes_minimax_h3

from .contracts import schema as nodes_schema, PIPE, ensure_pipe, evolve, require, take
from ..console import say

Pipe = io.Custom(PIPE)
METHODS = ["auto", "SesquiLSR Wan 2.1", "SesquiLSR Flux 2", "MiniMax H3", "bicubic", "nearest-exact", "area", "bislerp", "bilinear", "vae", "Steppe", "NN"]
SIZE_MODES = ["percent simplified", "megapixels", "scale per side"]
# format: (weight prefix, external latent channels, model channels)
FORMATS = {"Wan 2.1": ("upscaler_Wan21", 16, 16), "Flux 2": ("upscaler_Flux2", 128, 32)}
FAMILY_FORMAT = {"anima": "Wan 2.1", "krea2": "Wan 2.1", "moss_image": "Flux 2"}


def find_model(format):
    prefix = FORMATS[format][0]
    return next((name for name in folder_paths.get_filename_list("latent_upscale_models")
                 if name.rsplit("/", 1)[-1].startswith(prefix)), None)


def find_h3_model():
    """The H3 video latent upscaler: MiniMax H3 Image uses the same 24 channel video latent."""
    names = [name for name in folder_paths.get_filename_list("latent_upscale_models") if name.rsplit("/", 1)[-1].lower().startswith("minimax_h3_latent_upscaler")]
    return next((name for name in names if "fp32" in name), names[0] if names else None)


def h3_upscale(latent, height, width, name):
    samples = latent["samples"]
    video = samples if samples.ndim == 5 else samples.unsqueeze(2)
    model = nodes_hunyuan.LatentUpscaleModelLoader.execute(name).args[0]
    upscaled = nodes_minimax_h3.MiniMaxH3LatentUpscaleWithModel.execute(model, {"samples": video}, width * 16, height * 16).args[0]["samples"]
    return upscaled if samples.ndim == 5 else upscaled.squeeze(2)


def cell_size(pipe, latent):
    """Pixels per latent cell. The model knows it: sampling drops the latent's own note of it."""
    model = pipe["artifacts"].get("model")
    return model.model.latent_format.spacial_downscale_ratio if model is not None else latent.get("downscale_ratio_spacial") or 8


def side_scale(latent, mode, percent, megapixels, scale, ratio):
    """The per-side factor that gives the asked size: percent of the pixel area, a target megapixel count, or the factor itself."""
    if mode == "percent simplified":
        return (percent / 100.0) ** 0.5
    if mode == "megapixels":
        height, width = latent["samples"].shape[-2:]
        return (megapixels * 1e6 / (height * width * ratio * ratio)) ** 0.5
    return scale


def target_size(samples, scale, unit=2):
    """Latent size after scaling, in multiples of unit; the even default always fits a patch size of 2."""
    height, width = samples.shape[-2:]
    return max(unit, unit * round(height * scale / unit)), max(unit, unit * round(width * scale / unit))


_SESQUI_NODE = {}


def _sesqui_node():
    """The SesquiLSR pack's own node, when installed: it knows the architecture its weights were trained for."""
    if "node" in _SESQUI_NODE:
        return _SESQUI_NODE["node"]
    import importlib.util
    from pathlib import Path
    node = None
    roots = Path(__file__).resolve().parents[2]
    for folder in roots.iterdir() if roots.is_dir() else ():
        candidate = folder / "nodes.py"
        if not candidate.is_file() or folder.name == "ComfyUI-SamuraiForge":
            continue
        try:
            if "sesqui_lsr" not in candidate.read_text(encoding="utf-8", errors="ignore"):
                continue
            spec = importlib.util.spec_from_file_location(f"samurai_sesqui_{folder.name}", candidate)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            found = getattr(module, "SesquiLatentUpscale", None)
            if found is not None:
                node = found
                break
        except Exception:  # a broken or unrelated pack must not stop the upscale
            continue
    _SESQUI_NODE["node"] = node
    return node


def sesqui_upscale(samples, format, name, height, width):
    try:
        import sesqui_lsr as sesqui
    except ImportError as exc:
        raise ValueError("SesquiLSR is not installed; clone it into custom_nodes or pick bicubic.") from exc
    # prefer the installed pack's own inference path: weights and model code stay in step
    node = _sesqui_node()
    if node is not None:
        scale = height / samples.shape[-2]
        latent = {"samples": samples}
        try:
            result = node().upscale(latent, "Flux2" if format == "Flux 2" else "Wan 2.1", scale, True)
            samples = result[0]["samples"] if isinstance(result, tuple) else result["samples"]
            if samples.shape[-2:] != (height, width):
                # the pack rounds the target size; keep the node's own divisible-by target
                samples = torch.nn.functional.interpolate(samples.float(), size=(height, width), mode="bilinear").to(samples.dtype)
            return samples
        except Exception as error:  # different pack versions name things differently; fall back to our path
            say(f"SesquiLSR's own node could not upscale ({type(error).__name__}: {error}); trying the direct path.", "warn")
    # Wan latents are already raw VAE latents; Flux2 needs its batch-norm adaptor
    adaptor = sesqui.make_flux2() if format == "Flux 2" else sesqui.make_identity(16)
    model = sesqui.LatentUpscaler(in_channels=FORMATS[format][2])
    model.load_state_dict(comfy.utils.load_torch_file(folder_paths.get_full_path_or_raise("latent_upscale_models", name), safe_load=True))
    model.eval()
    device = comfy.model_management.get_torch_device()
    patcher = comfy.model_patcher.CoreModelPatcher(model, load_device=device, offload_device=torch.device("cpu"))
    try:
        comfy.model_management.load_models_gpu([patcher], memory_required=max(4 * samples.shape[-2] * samples.shape[-1],
                                                             height * width) * 128 * 4 * 16, force_full_load=True)
        latent = adaptor.to_vae_latent(samples.to(device=device, dtype=torch.float32))
        upscaled = model(latent, adaptor.vae_target_size((height, width)))
        return adaptor.from_vae_latent(upscaled.float()).to(device=samples.device, dtype=samples.dtype)
    finally:
        patcher.detach()


def upscale_latent(pipe, latent, method, scale):
    samples = latent["samples"]
    if method == "auto":
        method = {"anima": "SesquiLSR Wan 2.1", "krea2": "SesquiLSR Wan 2.1", "moss_image": "SesquiLSR Flux 2", "minimax_image": "MiniMax H3"}.get(pipe["family"], "bicubic")
    if samples.ndim not in (4, 5):
        raise ValueError(f"Image latent upscaling expects a 4D or 5D latent, got {tuple(samples.shape)}.")
    # Format's divisible_by holds for the second pass too, counted here in latent cells
    divisible = pipe["settings"].get("format", {}).get("divisible_by", 16)
    height, width = target_size(samples, scale, max(2, divisible // cell_size(pipe, latent)))
    format = None
    if scale < 1:
        # the learned upscalers only enlarge; area averaging shrinks a latent without aliasing
        method = "area"
    plain = method in ("bicubic", "area", "nearest-exact", "bislerp", "bilinear")
    if method == "NN":
        # the vendored neural latent upscaler: a small trained network per architecture,
        # no VAE round-trip. Krea 2 and Anima use 16-channel Wan-family latents.
        from .. import nn_latent_upscale
        version = {"krea2": "Wan2.2", "anima": "Wan2.2"}.get(pipe["family"])
        if version is None:
            raise ValueError("NN latent upscaling has trained weights for the Wan-family latents (Krea 2, Anima) only.")
        return nn_latent_upscale.upscale(latent, version, scale if 1.0 <= scale <= 2.0 else min(2.0, max(1.0, scale)))
    if method == "Steppe":
        # the generative latent upscaler vendored into this pack: un-normalizes with
        # the VAE's own channel statistics, so the enlarged latent stays on the manifold
        from .. import steppe_upscale
        model_name = {"krea2": "steppe_wan_2_1_200M_1step.safetensors",
                      "anima": "steppe_wan_2_1_200M_1step.safetensors",
                      "moss_image": "steppe_flux_2_200M_1step.safetensors"}.get(pipe["family"])
        if model_name is None:
            raise ValueError("Steppe latent upscaling supports the Krea 2 and MOSS families.")
        return steppe_upscale.upscale(model_name, latent)
    if method == "vae":
        # decode, enlarge in pixel space, encode again: the cleanest enlargement,
        # at the cost of two VAE passes
        vae = require(pipe, "vae")
        import nodes as _nodes
        images = _nodes.VAEDecode().decode(vae, {"samples": samples})[0]
        ratio = max(1, round(images.shape[2] / samples.shape[-2]))
        pixels = comfy.utils.common_upscale(images.movedim(-1, 1), width * ratio, height * ratio, "lanczos", "disabled").movedim(1, -1)
        return dict(latent, samples=_nodes.VAEEncode().encode(vae, pixels)[0]["samples"])
    if method == "MiniMax H3":
        if pipe["family"] != "minimax_image" or samples.shape[1] != 24:
            raise ValueError("The MiniMax H3 upscaler works on MiniMax H3 Image latents only.")
        name = find_h3_model()
        if name is not None:
            return dict(latent, samples=h3_upscale(latent, height, width, name))
        say("no minimax_h3_latent_upscaler* model in latent_upscale_models; using bicubic")
    elif not plain:
        format = "Flux 2" if method.endswith("Flux 2") else "Wan 2.1"
        prefix, channels, _ = FORMATS[format]
        expected = FAMILY_FORMAT.get(pipe["family"])
        if samples.shape[1] != channels or (expected is not None and expected != format):
            used = expected or f"{samples.shape[1]}-channel"
            raise ValueError(f"{method} needs {channels}-channel {format} latents; the {pipe['family']} family uses {used}.")
        name = find_model(format)
        if name is None:
            say(f"no {prefix}* model in latent_upscale_models; using bicubic")
            format = None

    result = dict(latent)
    if format is None:
        result["samples"] = comfy.utils.common_upscale(samples, width, height, method if plain else "bicubic", "disabled")
    else:
        try:
            if samples.ndim == 5:
                # Anima keeps a length-1 temporal axis; the learned upscaler works per frame
                batch, channels, frames, old_height, old_width = samples.shape
                frames_4d = samples.movedim(2, 0).reshape(batch * frames, channels, old_height, old_width)
                upscaled = sesqui_upscale(frames_4d, format, name, height, width)
                result["samples"] = upscaled.reshape(frames, batch, channels, height, width).movedim(0, 2)
            else:
                result["samples"] = sesqui_upscale(samples, format, name, height, width)
        except Exception as error:
            # weights trained for a newer architecture than the installed SesquiLSR pack, or a missing dependency
            say(f"{format} upscaler unusable ({type(error).__name__}: {error}); using bicubic. "
                  f"Update the SesquiLSR pack so it matches its weights.", "warn")
            result["samples"] = comfy.utils.common_upscale(samples, width, height, "bicubic", "disabled")
    if "noise_mask" in latent:
        mask = latent["noise_mask"]
        if mask.shape[-2:] != result["samples"].shape[-2:]:
            result["noise_mask"] = torch.nn.functional.interpolate(mask.reshape(-1, 1, *mask.shape[-2:]).float(),
                                                                  size=result["samples"].shape[-2:], mode="nearest").reshape(*mask.shape[:-2], *result["samples"].shape[-2:]).to(mask.dtype)
    return result


class ImageLatentUpscale(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("IMAGE", "LATENT_UPSCALE", "Upscale Before Image Second Pass",
                            [Pipe.Input("pipe", optional=True), io.Latent.Input("latent", optional=True),
                             io.Combo.Input("method", options=METHODS, default="auto",
                                            tooltip="auto picks the learned upscaler of the model's family (SesquiLSR Wan 2.1 for Anima and Krea 2, Flux 2 for MOSS, the H3 latent upscaler for MiniMax H3 Image). bicubic always works. Without the SesquiLSR weights the method falls back to bicubic."),
                             io.Float.Input("scale", default=1.41, min=1.0, max=4.0, step=0.01,
                                            tooltip="Used by the scale per side mode: the factor of width and height. 1.41 doubles the megapixels."),
                             io.Combo.Input("mode", options=SIZE_MODES, default=SIZE_MODES[0], optional=True,
                                            tooltip="How the second pass size is set. Percent simplified scales the pixel area, so 200 doubles it. Megapixels sets the target area. Scale per side uses the scale above. The aspect never changes."),
                             io.Float.Input("percent", default=200.0, min=10.0, max=800.0, step=5.0, optional=True,
                                            tooltip="Under 100 shrinks the latent, so the refine stage samples a smaller picture than the first pass."),
                             io.Float.Input("megapixels", default=2.0, min=0.1, max=64.0, step=0.1, optional=True)],
                            [Pipe.Output("pipe"), io.Latent.Output("latent")])

    @classmethod
    def execute(cls, pipe=None, latent=None, method="auto", scale=1.41, mode=SIZE_MODES[0], percent=200.0, megapixels=2.0):
        from .image import image_pipe  # image imports this module
        pipe = take(image_pipe(ensure_pipe(pipe)), latent=latent)
        mode = mode if mode in SIZE_MODES else SIZE_MODES[0]
        source = require(pipe, "latent")
        # the switch lives in Sampling Settings, with the other second stage settings
        if not pipe["settings"].get("sampling", {}).get("second_stage", False):
            return io.NodeOutput(pipe, source)
        side = side_scale(source, mode, percent, megapixels, scale, cell_size(pipe, source))
        pipe = evolve(pipe, "upscale", {"method": method, "scale": side, "mode": mode, "percent": percent, "megapixels": megapixels}, invalidate=("images",))
        latent = upscale_latent(pipe, source, method, side)
        fmt = pipe["settings"].get("format")
        if fmt:
            ratio = cell_size(pipe, latent)
            height, width = latent["samples"].shape[-2] * ratio, latent["samples"].shape[-1] * ratio
            pipe = evolve(pipe, "format", dict(fmt, width=width, height=height, megapixels=round(width * height / 1_000_000, 3)))
        pipe = evolve(pipe, artifacts={"latent": latent, "first_pass_latent": source}, invalidate=("images",))
        return io.NodeOutput(pipe, latent)


class ImageRefine(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("IMAGE", "REFINE", "Image Second Pass",
                            [Pipe.Input("pipe", optional=True), io.Model.Input("model", optional=True),
                             io.Model.Input("refine_model", optional=True,
                                            tooltip="A second model for the refine pass, for example a different Krea 2 turbo checkpoint: the first pass runs the pipe's model, this one finishes it. The schedule still spans both passes."),
                             io.Latent.Input("latent", optional=True)],
                            [Pipe.Output("pipe"), io.Latent.Output("latent")], hidden=[io.Hidden.prompt])

    @classmethod
    def execute(cls, pipe=None, model=None, refine_model=None, latent=None):
        from .image import image_pipe, refine  # image imports this module
        pipe = take(image_pipe(ensure_pipe(pipe)), model=model, refine_model=refine_model, latent=latent)
        if not pipe["settings"].get("sampling", {}).get("second_stage", False):
            return io.NodeOutput(pipe, require(pipe, "latent"))
        result = refine(pipe, require(pipe, "latent"), cls.hidden.prompt if cls.hidden else None)
        return io.NodeOutput(result, require(result, "latent"))


NODES = [ImageLatentUpscale, ImageRefine]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

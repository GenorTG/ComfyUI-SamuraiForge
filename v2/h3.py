"""Explicit MiniMax H3 audiovisual stages using local ComfyUI core APIs.

Reference banks contain ordered entries {name, kind, data, audio}; selection
uses comma-separated names and preserves that order. Video references are 24fps.
"""
import math
import re
import os
import time

import torch
import torch.nn.functional as F
import folder_paths
import nodes
import node_helpers
import latent_preview
import comfy.audio
import comfy.utils
import comfy.samplers
import comfy.model_management
import comfy.model_prefetch
import comfy.nested_tensor
from comfy_api.latest import io, ui, InputImpl
from comfy_execution.utils import get_executing_context
from server import PromptServer
from comfy_extras import nodes_minimax_h3 as core
from comfy_extras import nodes_hunyuan, nodes_custom_sampler, nodes_audio, nodes_upscale_model
from .. import frame_buffer, minimax_decode, video_save, unified_loader as loader
from . import live
from .performance import chunk_attention, chunk_feed_forward, sol_model
from .contracts import schema as nodes_schema, PIPE, new_pipe, ensure_pipe, evolve, require, second_pass_model, take
from .image import _with_lora, CLOSEST, SAME, closest_aspect, pick_random, snap
from .shared import SAVE_FOLDER, expand_tokens, free_vram, retry_unloaded
from .upscale import find_h3_model
# the sequence nodes use these same encode/sample/upscale/refine/decode/join services
from .h3_sequence import H3Parts, H3Continuity, H3Sequence
from ..console import say

Pipe = io.Custom(PIPE)
DIRTY = ("positive", "negative", "latent", "images", "audio", "video", "first_pass_audio")
OUTPUTS = ("images", "audio", "video")
MODES = ["t2v", "i2v", "l2v", "fl2v", "ref2v", "continue"]
DECODE_VAE = "decode vae"
# H3 is trained on about 124 to 362 frames, which the carried ones share with the new ones
MAX_CARRIED = 124
DECODE_CHOICES = [DECODE_VAE, "video vae"]
DECODE_TOOLTIP = ("decode vae: the Load Video Model's decode_vae_name (the video VAE when it says same); a wired vae input is not used then. "
                  "video vae: the main video VAE, or the one wired into vae.")


def schema(key, title, inputs, outputs=None, output=False):
    return nodes_schema("H3", key, title, inputs, outputs, output)


def checked(pipe):
    if pipe["family"] != "minimax_h3":
        raise ValueError("H3 stages require a minimax_h3 family pipe.")
    return pipe


def grown(kind, name):
    return io.Autogrow.Input(name, optional=True, template=io.Autogrow.TemplatePrefix(
        input=kind.Input("item"), prefix="item_", min=0))


class H3Model(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("MODEL", "Load Video Model", [
            io.Combo.Input("model_name", options=loader._tagged(loader.MODEL_SOURCES) or ["(no models found)"]),
            io.Combo.Input("clip_name", options=loader._tagged(loader.CLIP_SOURCES) or ["(no models found)"]),
            io.Combo.Input("vae_name", options=loader._vae_names() or ["(no models found)"]),
            io.Combo.Input("audio_vae_name", options=loader._vae_names() or ["(no models found)"]),
            io.Combo.Input("decode_vae_name", options=["same"] + loader._vae_names(), default="same"),
            io.Combo.Input("weight_dtype", options=list(loader.WEIGHT_DTYPES), default="default"),
            io.Combo.Input("optimize_for", options=["balanced", "quality", "speed"], default="balanced"),
            Pipe.Input("pipe", optional=True),
            # last, after the widgets older workflows saved; the node's own menu filters model_name with it
            io.Combo.Input("family", options=["minimax_h3", "all"], default="minimax_h3", optional=True,
                           tooltip="Which files model_name lists: MiniMax H3 models only, or every model file."),
            io.Boolean.Input("turbo", default=False, optional=True,
                             tooltip="Puts the turbo LoRA below on the model, before the LoRA Stack, and brings this model's turbo settings. For checkpoints without a turbo baked in; take the same LoRA out of the LoRA Stack."),
            io.Combo.Input("turbo_lora", options=["(none)"] + folder_paths.get_filename_list("loras"), default="(none)", optional=True,
                           tooltip="Speed LoRA for this model, used only while turbo is on."),
            io.Float.Input("turbo_strength", default=1.0, min=-10, max=10, step=0.05, optional=True,
                           tooltip="How strongly the turbo LoRA works, used only while turbo is on. 1 is what these LoRAs are made for.")],
            [Pipe.Output("pipe"), io.Model.Output("model"), io.Clip.Output("clip"), io.Vae.Output("vae"),
             io.Vae.Output("audio_vae"), io.Vae.Output("decode_vae", tooltip="The decode VAE, or the video VAE when decode_vae_name is same.")])

    @classmethod
    def validate_inputs(cls, turbo=False, turbo_lora="(none)"):
        # an unused turbo LoRA that is not on this machine does not stop the run
        if turbo and turbo_lora != "(none)" and folder_paths.get_full_path("loras", turbo_lora) is None:
            return f'The turbo LoRA "{turbo_lora}" is not in the loras folder. Pick another one or turn turbo off.'
        return True

    @classmethod
    def execute(cls, model_name, clip_name, vae_name, audio_vae_name, decode_vae_name="same", weight_dtype="default", optimize_for="balanced", pipe=None,
                family="minimax_h3", turbo=False, turbo_lora="(none)", turbo_strength=1.0):
        pipe = checked(pipe) if pipe is not None else new_pipe("minimax_h3")
        model, clip, vae, audio_vae, decoder, _, _ = loader.SAMURAI_Loader().load(
            model_name, "auto", weight_dtype, optimize_for, clip_name, loader.NONE, loader.NONE, loader.NONE,
            "minimax", "default", vae_name, audio_vae_name,
            loader.NONE if decode_vae_name == "same" else decode_vae_name)
        decoder = decoder or vae
        speed = {}
        if turbo and turbo_lora != "(none)":
            model, report = _with_lora(model, "turbo", turbo_lora, turbo_strength)
            speed = {"turbo_lora": turbo_lora, "turbo_strength": turbo_strength}
            say(f"turbo LoRA: {report}")
        result = evolve(pipe, section="models", settings={"model": model_name, "clip": clip_name, "vae": vae_name,
            "audio_vae": audio_vae_name, "decode_vae": decode_vae_name, "weight_dtype": weight_dtype, "optimize_for": optimize_for, **speed},
            artifacts={"model": model, "clip": clip, "vae": vae, "audio_vae": audio_vae, "decode_vae": decoder}, invalidate=DIRTY)
        return io.NodeOutput(result, model, clip, vae, audio_vae, decoder)


def format_video(pipe, sizing="custom", preset="minimax h3 1 -> 2 MP 4:3", aspect="custom", megapixels=1.0,
                 orientation="landscape", width=864, height=1216, image=None, mask=None, seed=0,
                 divisible_by="32", seconds=5.0):
    """Size and length of one H3 clip; a named preset carries the first pass and the second pass megapixels."""
    from .image import H3_PRESETS
    refine, single = None, sizing == "presets" and preset == "single pass only"
    if sizing == "presets" and preset in H3_PRESETS:
        # the pair only sets the two areas; the ratio stays whatever aspect says
        first, refine = H3_PRESETS[preset]
        megapixels = first or megapixels
    if aspect != "custom":
        aspect, orientation = pick_random(aspect, orientation, seed, pipe["family"])
    closest = aspect == CLOSEST
    if closest:
        aspect, orientation = closest_aspect(pipe, image, mask)
    if aspect != "custom":
        aw, ah = (float(value) for value in aspect.split(":"))
        upright = orientation == "portrait" or orientation != "landscape" and aw < ah
        ratio = max(aw, ah) / min(aw, ah)
        height = math.sqrt(megapixels * 1024 * 1024 / ratio)
        width = height * ratio
        if upright:
            width, height = height, width
    orientation = "portrait" if height > width else "landscape" if width > height else "square"
    frames = core.align_frame_count(max(5, math.ceil(seconds * 24)))
    step = int(divisible_by)
    fmt = {"width": snap(width, step), "height": snap(height, step), "divisible_by": step,
           "fps": 24, "seconds": frames / 24, "frames": frames, "requested_seconds": seconds,
           "aspect": aspect, "megapixels": megapixels, "orientation": orientation,
           **({"refine_megapixels": refine} if refine else {}), **({"single_pass": True} if single else {}), **({"closest": True} if closest else {})}
    result = evolve(pipe, section="format", settings=fmt, invalidate=DIRTY)
    model = result["artifacts"].get("model")
    latent = None
    if model is not None:
        lf = model.model.latent_format
        ratio = lf.spacial_downscale_ratio
        latent_frames = 5 * ((fmt["frames"] - 5) // 17) + 2 if fmt["frames"] >= 22 else 2
        shape = [1, lf.latent_channels, latent_frames, fmt["height"] // ratio, fmt["width"] // ratio]
        latent = {"samples": torch.zeros(shape, device=comfy.model_management.intermediate_device(),
                                         dtype=comfy.model_management.intermediate_dtype()),
                  "downscale_ratio_spacial": ratio}
        result = evolve(result, artifacts={"latent": latent})
    return io.NodeOutput(result, latent)


class H3References(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("REFERENCES", "Video Mode & References", [Pipe.Input("pipe", optional=True), io.Combo.Input("mode", options=MODES, default="t2v"),
            io.Combo.Input("ref_image_size", options=["match", "max"], default="match"),
            io.Combo.Input("frame_fit", options=["match first frame", "crop to workflow aspect"], default="match first frame",
                           tooltip="Match first frame sizes the video from the frame, so nothing is stretched or cut. Crop keeps the format size."),
            io.Image.Input("first_frame", optional=True), io.Image.Input("last_frame", optional=True),
            io.Image.Input("reference_video", optional=True), io.Audio.Input("reference_audio", optional=True),
            grown(io.Image, "reference_images")])

    @classmethod
    def execute(cls, pipe=None, mode="t2v", ref_image_size="match", frame_fit="match first frame",
                first_frame=None, last_frame=None, reference_video=None, reference_audio=None, reference_images=None):
        checked(pipe)
        if mode not in MODES:
            raise ValueError("Unknown H3 reference mode.")
        artifacts = {name: value for name, value in {"first_frame": first_frame, "last_frame": last_frame,
            "reference_video": reference_video, "reference_audio": reference_audio}.items() if value is not None}
        if reference_images:
            artifacts["reference_images"] = [value for value in reference_images.values() if value is not None]
        a = {**pipe["artifacts"], **artifacts}
        if mode in ("i2v", "fl2v") and a.get("first_frame") is None and a.get("source_image") is not None:
            artifacts["first_frame"] = a["source_image"][:1]
        if mode in ("l2v", "fl2v") and a.get("last_frame") is None and a.get("source_image") is not None:
            artifacts["last_frame"] = a["source_image"][-1:]
        if mode == "continue":
            for target, source in (("reference_video", "continue_video"), ("reference_audio", "continue_audio")):
                if target not in artifacts and a.get(source) is not None:
                    artifacts[target] = a[source]
        frame = first_frame if first_frame is not None else last_frame
        for candidate in ("first_frame", "last_frame", "images"):
            if frame is None and a.get(candidate) is not None:
                frame = a[candidate]
        # a format already fitted to the reference keeps its listed ratio
        if frame_fit == "match first frame" and frame is not None and mode in ("i2v", "fl2v", "l2v") and not pipe["settings"].get("format", {}).get("closest"):
            pipe = _frame_format(pipe, frame)
        refs = dict(pipe["settings"].get("references", {}), mode=mode, ref_image_size=ref_image_size, frame_fit=frame_fit)
        return io.NodeOutput(evolve(pipe, section="references", settings=refs, artifacts=artifacts, invalidate=DIRTY))


def _frame_format(pipe, frame):
    """Size the clip from the frame: same aspect, same megapixels, no stretch or crop."""
    fmt = dict(pipe["settings"]["format"])
    megapixels = fmt.get("megapixels") or fmt["width"] * fmt["height"] / 1e6
    height, width = frame.shape[1:3]
    scale = (megapixels * 1e6 / (width * height)) ** 0.5
    # 32 is the smallest safe step: 16 for the VAE and 2 for the patch
    step = fmt.get("divisible_by", 32)
    width, height = max(64, snap(width * scale, step)), max(64, snap(height * scale, step))
    pipe = evolve(pipe, "format", dict(fmt, width=width, height=height, aspect=f"{width}:{height}",
                                       orientation="portrait" if height > width else "landscape",
                                       megapixels=round(width * height / 1e6, 2)))
    return pipe


def fit_frame(image, width, height):
    """Centre-crop to the target aspect, then scale: never stretch."""
    return comfy.utils.common_upscale(image.movedim(-1, 1), width, height, "lanczos", "center").movedim(1, -1)


def video_at_24(frames, fps):
    if fps == 24:
        return frames
    if fps <= 0:
        raise ValueError("Reference video frame rate must be positive.")
    count = max(1, round(frames.shape[0] * 24 / fps))
    indices = torch.arange(count, device=frames.device).mul(fps / 24).floor().long().clamp(max=frames.shape[0] - 1)
    return torch.index_select(frames, 0, indices, out=frame_buffer.empty((count, *frames.shape[1:]), frames.dtype, frames.device))


_SECTIONS = {"t2v": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
             "i2v": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
             "l2v": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
             "fl2v": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
             "ref2v": ("subject_definitions", "summary", "retention_analysis", "detailed_description",
                       "overall_soundscape", "non_diegetic_music"),
             "continue": ("subject_definitions", "summary", "retention_analysis", "detailed_description",
                          "overall_soundscape", "non_diegetic_music")}


def check_syntax(text, mode):
    """H3 reads fixed sections with numbered shots; refuse text the model cannot parse."""
    sections = _SECTIONS.get(mode, _SECTIONS["t2v"])
    positions = []
    for name in sections:
        match = re.search(rf"^{name}:", text, re.M)
        if match is None:
            raise ValueError(f"H3 {mode} prompt is missing the '{name}:' section heading.")
        positions.append(match.start())
    if positions != sorted(positions):
        raise ValueError("H3 prompt sections are out of order: " + ", ".join(sections))
    from .prompting import shot_numbers
    shots = shot_numbers(text)
    if not shots or shots != list(range(1, len(shots) + 1)):
        raise ValueError("H3 prompt needs [Shot 1] first, then consecutive [Shot N] labels.")


def repaired(text, pipe, mode):
    """The prompt with the sections and sound lines H3 needs filled in."""
    from .prompting import _h3_repair_audio, _h3_repair_sections
    text = _h3_repair_audio(_h3_repair_sections(text, pipe, mode), pipe, mode)
    # H3 reads only , . ? ! inside a spoken line: dashes, ellipses and colons become pauses it knows
    def marks(match):
        said = re.sub(r"\s*(?:\.{2,}|[\u2026\u2014\u2013;:])\s*", ", ", match.group(1))
        return "<d>" + re.sub(r",\s*$", ".", said.strip()) + "</d>"
    return re.sub(r"<d>(.*?)</d>", marks, text, flags=re.S)


def carried_count(pipe, available):
    """How many frames of an ending are carried forward: Continuity's number on H3's 17k + 5 grid, or one."""
    count = max(1, min(pipe["settings"].get("continuity", {}).get("carried_frames", 22), available, MAX_CARRIED))
    return 1 if count < 5 else count - ((count - 5) % 17)


def held(latent, image, audio, vae, audio_vae):
    """`latent` with the carried frames and their sound written over its start and masked out of the denoising: the frames are
    kept in place instead of being added as guide rows beside a target that makes them again."""
    video, sound = (tensor.clone() for tensor in latent["samples"].unbind())
    frames = comfy.utils.common_upscale(image[..., :3].movedim(-1, 1), video.shape[4] * 16, video.shape[3] * 16, "lanczos", "center").movedim(1, -1)
    encoded = vae.encode(frames).to(video)
    steps = encoded.shape[2]
    video[:, :, :steps] = encoded
    video_mask = torch.ones(1, 1, *video.shape[2:])
    video_mask[:, :, :steps] = 0
    sound_mask = torch.ones(1, 1, *sound.shape[2:])
    if audio is not None:
        encoded, length = core._encode_ref_audio(audio_vae, audio)
        length = min(length, sound.shape[-1])
        sound[..., :length] = encoded[..., :length].to(sound)
        sound_mask[..., :length] = 0
    return {**latent, "samples": comfy.nested_tensor.NestedTensor((video, sound)), "noise_mask": comfy.nested_tensor.NestedTensor((video_mask, sound_mask))}


def add_guides(pipe, positive, latent, mode):
    """Anchors the ending a part continues from and the video's last frame: (positive, latent, carried frames or 0)."""
    a = pipe["artifacts"]
    source, audio = a.get("carried_video"), a.get("carried_audio")
    if source is None and mode == "continue":
        source = video_at_24(require(pipe, "reference_video"), a.get("reference_video_fps", a.get("continue_fps", 24)))
        audio = a.get("reference_audio") or a.get("reference_video_audio")
    count = 0
    if source is not None:
        count = carried_count(pipe, min(source.shape[0], pipe["settings"]["format"]["frames"]))
        if audio is not None:
            audio = dict(audio, waveform=audio["waveform"][..., -round(count / 24 * audio["sample_rate"]):].clone())
        image = source[-count:]
        video = latent["samples"].tensors[0]
        height, width = video.shape[3] * 16, video.shape[4] * 16
        # a part's ending comes out of an upscale that rounds width and height apart (640x832 -> 864x1152 stretches it 2.6% taller);
        # the guide's centre crop kept that stretch, and the next part replayed it as a jump in scale at the join: stretch it back
        if abs(math.log(image.shape[2] * height / (image.shape[1] * width))) < .05:
            image = comfy.utils.common_upscale(image.movedim(-1, 1), width, height, "lanczos", "disabled").movedim(1, -1)
        if count >= 5 and pipe["settings"].get("continuity", {}).get("carry") == "held in place":
            latent = held(latent, image, audio, require(pipe, "vae"), a.get("audio_vae"))
        else:
            positive = core.MiniMaxH3AddGuide.execute(positive, latent, 0, vae=require(pipe, "vae"),
                audio_vae=a.get("audio_vae"), image=image, audio=audio).args[0]
        # a single carried still replays nothing, so the join keeps it
        if mode != "continue" and source.shape[0] == 1:
            count = 0
    if a.get("end_frame") is not None:
        positive = core.MiniMaxH3AddGuide.execute(positive, latent, -1, vae=require(pipe, "vae"), image=a["end_frame"][:1]).args[0]
    for frame, image, sound in a.get("guides", []):
        positive = core.MiniMaxH3AddGuide.execute(positive, latent, frame, vae=require(pipe, "vae"),
            audio_vae=a.get("audio_vae"), image=image, audio=sound).args[0]
    return positive, latent, count


def encode(pipe, seconds=0.0):
    checked(pipe)
    prompt = pipe["settings"].get("prompt", {})
    writer = pipe["artifacts"].get("writer", {})
    # "unchecked" is a written prompt that failed a lint, which the writer keeps anyway
    if prompt.get("source") != "raw" and writer.get("status") not in ("valid", "unchecked"):
        raise ValueError("Run the prompt writer successfully before encoding enhanced text.")
    clip, vae, text = require(pipe, "clip", "vae", "text")
    fmt = pipe["settings"]["format"]
    if seconds and seconds > 0:
        frames = core.align_frame_count(max(5, math.ceil(seconds * 24)))
        fmt = {**fmt, "frames": frames, "seconds": frames / 24, "requested_seconds": seconds}
    refs = pipe["settings"].get("references", {})
    mode = refs.get("mode", "t2v")
    # a LoRA's own template (body_swap:, vfx_edit: ...) is sent as written: rebuilt into H3's sections it loses its trigger
    if not prompt.get("exact"):
        text = repaired(text, pipe, mode)
        check_syntax(text, mode)
    a = pipe["artifacts"]
    args = {"clip": clip, "vae": vae, "prompt": text, "width": fmt["width"], "height": fmt["height"], "length": fmt["frames"]}
    if mode == "ref2v":
        say(f"references: {len(a.get('reference_images') or [])} pictures, "
              f"{len(a.get('reference_videos') or [])} videos, {len(a.get('reference_audios') or [])} voices")
        videos = a.get("reference_videos") or ([video_at_24(a["reference_video"], a.get("reference_video_fps", 24))] if a.get("reference_video") is not None else [])
        audios = a.get("reference_audios") or ([a["reference_audio"]] if a.get("reference_audio") is not None else [])
        positive, latent = core.MiniMaxH3ReferenceToVideo.execute(**args, audio_vae=a.get("audio_vae"),
            ref_image_size=refs.get("ref_image_size", "match"),
            ref_images={f"ref_image_{i}": v for i, v in enumerate(a.get("reference_images", []), 1)},
            ref_videos={f"ref_video_{i}": v for i, v in enumerate(videos, 1)},
            ref_video_audios={f"ref_video_audio_{i}": v for i, v in enumerate(a.get("reference_video_audios") or [a.get("reference_video_audio")], 1)},
            ref_audios={f"ref_audio_{i}": v for i, v in enumerate(audios, 1)}).args
    else:
        if mode in ("i2v", "fl2v"):
            args["first_frame"] = fit_frame(require(pipe, "first_frame"), fmt["width"], fmt["height"])
        if mode in ("l2v", "fl2v"):
            args["last_frame"] = fit_frame(require(pipe, "last_frame"), fmt["width"], fmt["height"])
        positive, latent = core.MiniMaxH3ImageToVideo.execute(**args).args
    positive, latent, count = add_guides(pipe, positive, latent, mode)
    if count:
        pipe = evolve(pipe, artifacts={"continuation_overlap": count})
    negative_text = pipe["settings"].get("prompt", {}).get("negative", "")
    negative = clip.encode_from_tokens_scheduled(clip.tokenize(negative_text))
    return evolve(pipe, artifacts={"positive": positive, "negative": negative, "latent": latent}, invalidate=OUTPUTS)


class H3Encode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("ENCODE", "Encode Video Prompt", [Pipe.Input("pipe", optional=True), io.Model.Input("model", optional=True),
            io.String.Input("text", optional=True, force_input=True, tooltip="Prompt text when no prompt stage is chained."),
            io.Int.Input("clip_skip", default=-1, min=-24, max=-1, step=1,
                         tooltip="Encoder layer stop: -1 uses the last layer, -2 skips one, -3 two. Older anime checkpoints are trained with -2."),
            io.Clip.Input("clip", optional=True), io.Vae.Input("vae", optional=True), io.Latent.Input("latent", optional=True),
            io.Float.Input("seconds", default=0.0, min=0.0, max=3600, step=0.1, optional=True,
                           tooltip="Clip length in seconds when the Image & Video Size node carries no length (sized as an image). 0 uses the format's own length; the Director sets each part's length itself.")], [Pipe.Output("pipe"),
            io.Conditioning.Output("positive"), io.Conditioning.Output("negative"), io.Latent.Output("latent")])

    @classmethod
    def execute(cls, pipe=None, clip=None, vae=None, latent=None, model=None, text=None, clip_skip=-1, seconds=0.0):
        pipe = take(checked(ensure_pipe(pipe, model=model)), model=model, clip=clip, vae=vae, latent=latent)
        if clip_skip != -1:
            pipe = evolve(pipe, artifacts={"clip": nodes.CLIPSetLastLayer().set_last_layer(pipe["artifacts"]["clip"], clip_skip)[0]})
        if text and not pipe["artifacts"].get("text"):
            pipe = evolve(pipe, artifacts={"text": text})
            if not pipe["settings"].get("prompt"):
                pipe = evolve(pipe, section="prompt", settings={"source": "raw", "text": text, "negative": ""})
        result = retry_unloaded("encoding", lambda: encode(pipe, seconds))
        return io.NodeOutput(result, *require(result, "positive", "negative", "latent"))


def sampling_inputs():
    return [Pipe.Input("pipe", optional=True), io.Int.Input("seed", default=0, min=0, max=0xffffffffffffffff),
        io.Int.Input("steps", default=8, min=1, max=1000), io.Float.Input("cfg", default=1.0, min=0, max=100, step=0.1),
        io.Combo.Input("sampler_name", options=comfy.samplers.KSampler.SAMPLERS, default="euler"),
        io.Combo.Input("scheduler", options=list(dict.fromkeys([*comfy.samplers.KSampler.SCHEDULERS, "beta57"])), default="beta57"),
        io.Float.Input("shift_video", default=0.0, min=0.0, max=100, step=0.1, tooltip="0 = the model's own video shift (12 for MiniMax H3)."),
        io.Float.Input("shift_audio", default=0.0, min=0.0, max=100, step=0.1, tooltip="0 = the model's own audio shift (3 for MiniMax H3).")]


def refresh_keyframes(pipe, positive, latent):
    """The second pass's guides and held frames, made again at its size: (positive, latent)."""
    refs = pipe["settings"].get("references", {})
    mode = refs.get("mode", "t2v")
    positive = node_helpers.conditioning_set_values(positive, {"minimax_keyframes": []})
    video = latent["samples"].unbind()[0]
    width, height = video.shape[-1] * 16, video.shape[-2] * 16
    for name, index in (("first_frame", 0), ("last_frame", -1)):
        if name == "first_frame" and mode not in ("i2v", "fl2v") or name == "last_frame" and mode not in ("l2v", "fl2v"):
            continue
        # cropped to fit the way encode cropped it, so the guide matches the first pass
        image = fit_frame(require(pipe, name)[:1], width, height)
        positive = core.MiniMaxH3AddGuide.execute(positive, latent, index, vae=require(pipe, "vae"), image=image).args[0]
    return add_guides(pipe, positive, latent, mode)[:2]


# bytes of activations per packed token in one block, in the order they are alive together, at 2 bytes each
# FIXED_VRAM is what the desktop, other programs, CUDA and the streamed weights take
# FILL leaves room for the preview decoder and what the card holds besides: a pass estimated past it is split further before it starts
OVERHEAD, FIXED_VRAM, FILL = 1.2, 4.5 * 2**30, 0.9


def packed_tokens(latent, positive):
    """Rows the transformer sees: every 2x2 patch of every latent frame, two rows per audio step, the text, and the guides and references
    packed beside them. The video an edit works from is a guide as large as the result, so it doubles the count."""
    tensors = getattr(latent["samples"], "tensors", [latent["samples"]])
    patches = lambda tensor: tensor.shape[2] * ((tensor.shape[3] + 1) // 2) * ((tensor.shape[4] + 1) // 2)  # noqa: E731
    rows = patches(tensors[0]) + sum(tensor.shape[-1] * 2 for tensor in tensors[1:])

    def beside(entry):
        held = [*(entry[1].get("minimax_keyframes") or []), *(entry[1].get("minimax_refs") or [])]
        return (entry[0].shape[1] + sum(patches(item["latent"]) for item in held if item.get("latent") is not None)
                + sum(item["audio_latent"].shape[-1] * 2 for item in held if item.get("audio_latent") is not None))
    return rows + max((beside(entry) for entry in positive), default=0)


def block_bytes(model, chunks, groups):
    """Peak activation bytes per token of one block. Dense attention holds the stream, its norm, qkv and the output. In groups of heads it holds
    the stream, the norm, the output, and the queries, keys and values of one group, twice while they are turned into int8. The feed-forward
    holds the stream and norm plus its widest tensors one chunk at a time."""
    block = model.get_model_object("diffusion_model").blocks[0]
    hidden, inner, ffn = block.attn.out_proj.out_features, block.attn.out_proj.in_features, block.mlp.fc2.in_features
    attention = 2 * (2 * hidden + 4 * inner) if groups == 1 else 2 * (2 * hidden + inner) + 9 * inner / groups
    return max(attention, 2 * (2 * hidden) + 2 * (3 * ffn + hidden) / chunks)


def fit_memory(model, tokens, chunks, fill=FILL):
    """(feed-forward chunks, attention head groups, estimated bytes, budget) for this card: the fewest pieces that fit within `fill` of the budget, as more are slower."""
    budget = comfy.model_management.get_total_memory(comfy.model_management.get_torch_device()) * 0.96 - FIXED_VRAM
    limit = budget * fill
    for groups in (1, 2, 4, 8):
        count = max(chunks, 1)
        while count < 32 and tokens * block_bytes(model, count, groups) * OVERHEAD > limit and block_bytes(model, count, groups) > block_bytes(model, count * 2, groups):
            count *= 2
        if tokens * block_bytes(model, count, groups) * OVERHEAD <= limit:
            break
    return count, groups, tokens * block_bytes(model, count, groups) * OVERHEAD, budget


def preview_callback(model, steps, x0_output=None, size=768, quality=80, fps=10, decoder="", frames=4, override_default_preview=True):
    """Step callback that also keeps the newest preview frame for the sidebar.

    The built-in previews reach only the client that queued the prompt, so the frame is
    decoded here (own TAEH, independent of the preview setting) and stored for any page.
    """
    previewer = None
    if live.ENABLED:
        try:
            previewer = live.previewer_for(model, decoder, frames)
        except Exception as error:
            say(f"own preview decoder unavailable: {error}", "warn")
    if previewer is None:
        previewer = latent_preview.get_previewer(model.load_device, model.model.latent_format)
    pbar = comfy.utils.ProgressBar(steps)

    def callback(step, x0, x, total_steps):
        if x0_output is not None:
            x0_output["x0"] = x0
        images = None
        if previewer is not None:
            try:
                if hasattr(previewer, "take"):
                    images = previewer.take(x0)
                else:
                    if x0.is_nested:
                        x0 = x0.tensors[0]
                    images = [previewer.decode_latent_to_preview_image("JPEG", x0)[1]]
            except Exception as error:
                say(f"live preview frame failed: {error}", "warn")
                images = None
        # the queueing page still gets ComfyUI's inline node preview unless this preview overrides it
        inline = None if override_default_preview else ("JPEG", images[-1], 512) if images else None
        pbar.update_absolute(step + 1, total_steps, inline)
        if images and live.ENABLED:
            try:
                live.set_preview(images, size, quality, fps)
            except Exception as error:
                say(f"live preview store failed: {error}", "warn")
    return callback


def sparse(pipe, model, first):
    """The model a pass samples with: Sol where Video Speedups (Experimental) asks for it on this pass."""
    speedup = pipe["settings"].get("speedup", {})
    sol = speedup.get("sol_attention") and speedup.get("sol_when") in ("both passes", "first pass only" if first else "second pass only")
    return sol_model(model, speedup) if sol else model


def sample(pipe, seed=0, steps=30, cfg=1.0, sampler_name="euler", scheduler="simple", shift_video=12.0, shift_audio=3.0, start_sigma=None):
    checked(pipe)
    model, positive, negative, latent = require(pipe, "model", "positive", "negative", "latent")
    model = sparse(pipe, model, start_sigma is None)
    # a leftover encoder can starve the sampler; the model comes back from the patcher
    if comfy.model_management.get_free_memory() < 1 << 30:
        free_vram()
    if start_sigma is not None:
        positive, latent = refresh_keyframes(pipe, positive, latent)
    if shift_video or shift_audio:
        original = model.get_model_object("model_sampling")
        video_shift = shift_video or original.shift
        audio_shift = shift_audio or original.audio_shift or original.shift
        model = core.MiniMaxH3SigmaShift.execute(model, video_shift, audio_shift).args[0]
    view = pipe["settings"].get("preview", {})
    # a preview override patch already draws this sampling; do not decode it twice
    overridden = "samuraiforge_preview" in comfy.patcher_extension.get_all_wrappers(
        comfy.patcher_extension.WrappersMP.OUTER_SAMPLE, model.model_options, is_model_options=True)
    preview = {"size": int(view.get("max_resolution", 768)), "quality": int(view.get("preview_quality", 80)),
               "fps": int(view.get("preview_fps", 10)), "decoder": str(view.get("tiny_vae", "")),
               "frames": int(view.get("preview_frames", 4)), "override_default_preview": bool(view.get("override_default_preview", True))}

    # per-step timing in the log: a step is the time since the one before, the first one includes loading the model
    timings = []
    def timed(callback):
        last = [time.perf_counter()]
        def wrapped(step, x0, x, total):
            callback(step, x0, x, total)
            now = time.perf_counter()
            timings.append(now - last[0])
            last[0] = now
            say(f"{'second' if start_sigma is not None else 'first'} pass step {step + 1}/{total}: {timings[-1]:.1f}s"
                + (f", about {sum(timings) / len(timings) * (total - step - 1):.0f}s left" if step + 1 < total else ""))
        # the preview override keeps it when it replaces the default preview: it only logs
        wrapped.log_only = True
        return wrapped

    def run(model):
        if start_sigma is None and scheduler != "beta57":
            image = latent["samples"]
            image = comfy.sample.fix_empty_latent_channels(model, image, latent.get("downscale_ratio_spacial"), latent.get("downscale_ratio_temporal"))
            noise = comfy.sample.prepare_noise(image, seed, latent.get("batch_index"))
            result = latent.copy()
            result["samples"] = comfy.sample.sample(model, noise, steps, cfg, sampler_name, scheduler, positive, negative, image,
                                                    noise_mask=latent.get("noise_mask"), callback=timed(preview_callback(model, steps, **preview)) if not overridden else timed(lambda *a: None),
                                                    disable_pbar=not comfy.utils.PROGRESS_BAR_ENABLED, seed=seed)
            return result
        if scheduler == "beta57":
            sigmas = comfy.samplers.beta_scheduler(model.get_model_object("model_sampling"), steps, alpha=0.5, beta=0.7)
            if start_sigma is not None:
                sigmas = sigmas * (start_sigma / float(sigmas[0]))
        elif scheduler == "linear from start":
            # 1.0486 bows the line like the reference 3-step sigmas (0.9035, 0.6316, 0.3158); it is capped so any step count keeps decreasing
            bow = min(1.0486, steps / max(steps - 1, 1) * 0.999)
            sigmas = torch.tensor([start_sigma] + [start_sigma * bow * (steps - i) / steps for i in range(1, steps)] + [0.0])
        else:
            sigmas = nodes_custom_sampler.BasicScheduler.execute(model, scheduler, steps, 1.0).args[0]
            sigmas = sigmas * (start_sigma / float(sigmas[0]))
        sampler = comfy.samplers.sampler_object(sampler_name)
        image = latent["samples"]
        work = latent.copy()
        image = comfy.sample.fix_empty_latent_channels(model, image, work.get("downscale_ratio_spacial"), work.get("downscale_ratio_temporal"))
        work["samples"] = image
        noise = nodes_custom_sampler.Noise_RandomNoise(seed).generate_noise(work)
        samples = comfy.sample.sample_custom(model, noise, cfg, sampler, sigmas, positive, negative, image,
                                             noise_mask=work.get("noise_mask"), callback=timed(preview_callback(model, int(sigmas.shape[-1]) - 1, **preview)) if not overridden else timed(lambda *a: None),
                                             disable_pbar=not comfy.utils.PROGRESS_BAR_ENABLED, seed=seed)
        out = work.copy()
        out.pop("downscale_ratio_spacial", None)
        out.pop("downscale_ratio_temporal", None)
        out["samples"] = samples
        return out

    # split the feed-forward and attention when the card is small
    tokens = packed_tokens(latent, positive)
    chunks, groups, estimate, budget = fit_memory(model, tokens, pipe["settings"].get("performance", {}).get("ffn_chunks", 1))
    say(f"sampling {tokens} tokens: about {estimate / 2**30:.1f} of {budget / 2**30:.1f} GiB for activations at {chunks} feed-forward chunks{f', attention in {groups} groups' if groups > 1 else ''}.")

    def pieces(chunks, groups):
        patched = chunk_feed_forward(model, chunks) if chunks > 1 else model
        return chunk_attention(patched, groups) if groups > 1 else patched

    # an out-of-memory pass starts again one step smaller, then in the smallest pieces; every split gives the same picture
    tries = [(chunks, groups), fit_memory(model, tokens, chunks, fill=0.6)[:2], (32, 8)]
    tries = [split for index, split in enumerate(tries) if split not in tries[:index]]
    output = None
    for index, (chunks, groups) in enumerate(tries):
        if index:
            # outside the except block, so the traceback no longer holds the failed run's tensors
            say(f"out of memory while sampling; starting this pass again at {chunks} feed-forward chunks, attention in {groups} groups: slower, same picture.", "warn")
            comfy.model_prefetch.cleanup_prefetch_queues()
            free_vram()
            timings.clear()
        try:
            output = run(pieces(chunks, groups))
            break
        except Exception as exc:
            if index == len(tries) - 1:
                raise
            comfy.model_management.raise_non_oom(exc)
    if timings:
        say(f"sampling timing: {len(timings)} steps, total {sum(timings):.1f}s, "
              f"first {timings[0]:.2f}s, avg {sum(timings) / len(timings):.2f}s, max {max(timings):.2f}s")
    settings = dict(pipe["settings"].get("sampling", {}))
    settings["refine" if start_sigma is not None else "first"] = dict(seed=seed, steps=steps, cfg=cfg, sampler_name=sampler_name,
        scheduler=scheduler, shift_video=shift_video, shift_audio=shift_audio, **({"start_sigma": start_sigma} if start_sigma is not None else {}))
    return evolve(pipe, section="sampling", settings=settings, artifacts={"latent": output, "positive": positive},
                  invalidate=OUTPUTS if start_sigma is not None else (*OUTPUTS, "first_pass_audio"))


class H3SamplingSettings(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        inputs = sampling_inputs()
        inputs += [io.Int.Input("refine_steps", default=3, min=1, max=1000,
                tooltip="The refine_* inputs and start_sigma drive the second pass, which runs only when Upscale Settings is enabled."),
            io.Float.Input("refine_cfg", default=1.0, min=0, max=100, step=0.1),
            io.Combo.Input("refine_sampler", options=[SAME, *comfy.samplers.KSampler.SAMPLERS], default=SAME),
            io.Combo.Input("refine_scheduler", options=list(dict.fromkeys([SAME, "linear from start", *comfy.samplers.KSampler.SCHEDULERS, "beta57"])), default=SAME),
            io.Float.Input("start_sigma", default=0.9035, min=0.001, max=1.0, step=0.01, tooltip="The noise level the second pass starts from. Not a denoise share: at video shift 12, denoise 0.4 is sigma 0.89, and sigma 0.4 is only the last 5% of the schedule. 0.9035 is the usual start.")]
        return schema("SAMPLING_SETTINGS", "Video Sampling Settings", inputs)

    @classmethod
    def execute(cls, pipe=None, seed=0, steps=8, cfg=1.0, sampler_name="euler", scheduler="beta57",
                shift_video=0.0, shift_audio=0.0, refine_steps=3, refine_cfg=1.0, refine_sampler=SAME,
                refine_scheduler=SAME, start_sigma=0.9035):
        pipe = checked(ensure_pipe(pipe, family="minimax_h3"))
        first = {"seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler_name, "scheduler": scheduler,
                     "shift_video": shift_video, "shift_audio": shift_audio}
        second = dict(first, seed=(seed + 7) % 2**64, steps=refine_steps, cfg=refine_cfg,
                      sampler_name=sampler_name if refine_sampler == SAME else refine_sampler,
                      scheduler=scheduler if refine_scheduler == SAME else refine_scheduler, start_sigma=start_sigma)
        return io.NodeOutput(evolve(pipe, section="sampling", settings={"first": first, "refine": second},
            invalidate=OUTPUTS))


def refine_sample(pipe, **settings):
    """The second pass, with the LoRA stack's second-pass model when there is one. The pipe keeps its first-pass model."""
    if "second_pass" not in pipe["artifacts"]:
        return sample(pipe, **settings)
    result = sample(evolve(pipe, artifacts={"model": second_pass_model(pipe)}), **settings)
    return evolve(result, artifacts={"model": pipe["artifacts"]["model"]})


class H3Sample(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("SAMPLE", "Generate Video First Pass", [Pipe.Input("pipe", optional=True), io.Model.Input("model", optional=True),
            io.Conditioning.Input("positive", optional=True), io.Conditioning.Input("negative", optional=True),
            io.Latent.Input("latent", optional=True),
            io.Boolean.Input("pipe_settings", default=True, tooltip="On: use the Video Sampling Settings node when one is chained. Off: use the widgets here."),
            io.Int.Input("seed", optional=True, force_input=True,
                         tooltip="Connected seed for this call. Unconnected takes the seed from Sampling Settings."),
            io.Int.Input("steps", default=8, min=1, max=10000),
            io.Float.Input("cfg", default=1.0, min=0.0, max=100.0, step=0.1),
            io.Combo.Input("sampler_name", options=comfy.samplers.KSampler.SAMPLERS, default="euler"),
            io.Combo.Input("scheduler", options=list(dict.fromkeys([*comfy.samplers.KSampler.SCHEDULERS, "beta57"])), default="beta57"),
            io.Float.Input("shift_video", default=0.0, min=0.0, max=100, step=0.1, tooltip="0 = the model's own video shift (12 for MiniMax H3)."),
            io.Float.Input("shift_audio", default=0.0, min=0.0, max=100, step=0.1, tooltip="0 = the model's own audio shift (3 for MiniMax H3).")],
            [Pipe.Output("pipe"), io.Latent.Output("latent")])

    @classmethod
    def execute(cls, pipe=None, model=None, positive=None, negative=None, latent=None, pipe_settings=True,
                seed=None, steps=8, cfg=1.0, sampler_name="euler", scheduler="beta57", shift_video=0.0, shift_audio=0.0):
        pipe = take(checked(ensure_pipe(pipe, model=model)), model=model, positive=positive, negative=negative, latent=latent)
        if not pipe_settings or not pipe["settings"].get("sampling"):
            seed = seed if seed is not None else pipe["settings"].get("sampling", {}).get("first", {}).get("seed", 0)
            pipe = H3SamplingSettings.execute(pipe, seed, steps, cfg, sampler_name, scheduler, shift_video, shift_audio).args[0]
        result = sample(pipe, **pipe["settings"]["sampling"]["first"])
        return io.NodeOutput(result, require(result, "latent"))


class H3Refine(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("REFINE", "Video Second Pass", [Pipe.Input("pipe", optional=True), io.Model.Input("model", optional=True),
            io.Latent.Input("latent", optional=True), io.Boolean.Input("enabled", default=True)],
            [Pipe.Output("pipe"), io.Latent.Output("latent")])

    @classmethod
    def execute(cls, pipe=None, model=None, latent=None, enabled=True):
        pipe = take(checked(ensure_pipe(pipe, model=model)), model=model, latent=latent)
        settings = pipe["settings"]["sampling"]
        second_pass = pipe["settings"].get("upscale", {}).get("enabled", False)
        result = refine_sample(pipe, **settings["refine"]) if enabled and second_pass else pipe
        return io.NodeOutput(result, require(result, "latent"))


class H3UpscaleSettings(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("UPSCALE_SETTINGS", "Video Upscale Settings", [Pipe.Input("pipe", optional=True),
            io.Combo.Input("upscale_model", options=folder_paths.get_filename_list("latent_upscale_models") or ["(no models found)"], default=find_h3_model()),
            io.Boolean.Input("enabled", default=False, tooltip="On: upscale the first pass, then refine it with the refine settings from Sampling Settings."),
            io.Combo.Input("mode", options=["megapixels", "percent simplified", "percent per side", "format preset"], default="megapixels",
                           tooltip="Megapixels sets the second pass area (0.5 to 1.0). Percent simplified scales the pixel area, so 200 doubles it. Percent per side scales width and height, so 200 makes four times the pixels. The aspect never changes."),
            io.Float.Input("percent", default=200.0, min=100.0, max=800.0, step=5.0),
            io.Float.Input("megapixels", default=1.0, min=0.05, max=64.0, step=0.05),
            io.Combo.Input("audio_from", options=["first pass", "second pass"], default="first pass", optional=True,
                           tooltip="Which pass the Director's soundtrack comes from. The second pass rebuilds the sound in its few refine steps, which flattens voices; the first pass keeps the sound of its full sampling.")])

    @classmethod
    def execute(cls, pipe=None, upscale_model="", enabled=False, mode="percent", percent=200.0, megapixels=1.0, audio_from="first pass"):
        pipe = checked(ensure_pipe(pipe, family="minimax_h3"))
        return io.NodeOutput(evolve(pipe, section="upscale", settings={"model": upscale_model, "enabled": enabled,
            "mode": mode, "percent": percent, "megapixels": megapixels, "audio_from": audio_from}, invalidate=OUTPUTS))


class H3LatentUpscale(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("LATENT_UPSCALE", "Upscale Before Video Second Pass", [Pipe.Input("pipe", optional=True), io.Latent.Input("latent", optional=True),
            io.Boolean.Input("enabled", default=True)],
            [Pipe.Output("pipe"), io.Latent.Output("latent")])

    @classmethod
    def execute(cls, pipe=None, latent=None, enabled=True):
        pipe = take(checked(ensure_pipe(pipe, family="minimax_h3")), latent=latent)
        settings = pipe["settings"].get("upscale", {})
        if not enabled or not settings.get("enabled", False):
            return io.NodeOutput(pipe, require(pipe, "latent"))
        source = require(pipe, "latent")
        # size the second pass from the latent that is actually here, never from the format
        video = source["samples"].tensors[0] if source["samples"].is_nested else source["samples"]
        height, width = video.shape[-2] * 16, video.shape[-1] * 16
        percent = settings.get("percent", 200.0) / 100.0
        if settings.get("mode") == "percent per side":
            scale = percent
        elif settings.get("mode") == "percent simplified":
            scale = percent ** 0.5
        elif settings.get("mode") == "format preset":
            target = pipe["settings"]["format"].get("refine_megapixels")
            scale = (target * 1e6 / (width * height)) ** 0.5 if target else percent ** 0.5
        else:
            scale = (settings["megapixels"] * 1e6 / (width * height)) ** 0.5
        step = pipe["settings"]["format"].get("divisible_by", 32)
        # rounding the sides apart changes the shape (640x832 -> 864x1152 is 2.6% taller): of the widths next to the target,
        # take the one whose rounded height keeps the first pass's shape best
        shape = height / width
        sizes = [(w, max(64, snap(w * shape, step))) for w in (max(64, snap(width * scale, step) + k * step) for k in (-1, 0, 1))]
        area = width * height * scale * scale
        width, height = min(sizes, key=lambda size: (round(abs(math.log(size[1] / size[0] / shape)), 3), abs(size[0] * size[1] - area)))
        # the upscaler loads its own checkpoint; give it every byte the sampler held
        free_vram()
        model = nodes_hunyuan.LatentUpscaleModelLoader.execute(settings["model"]).args[0]
        latent = retry_unloaded("upscaling", lambda: core.MiniMaxH3LatentUpscaleWithModel.execute(model, source, width, height).args[0])
        free_vram()
        video = latent["samples"].tensors[0] if latent["samples"].is_nested else latent["samples"]
        height, width = video.shape[-2] * 16, video.shape[-1] * 16
        pipe = evolve(pipe, "format", dict(pipe["settings"]["format"], width=width, height=height,
            aspect=f"{width}:{height}", orientation="portrait" if height > width else "landscape",
            megapixels=round(width * height / 1e6, 2)))
        result = evolve(pipe, artifacts={"latent": latent, "first_pass_audio": source["samples"].unbind()[1]}, invalidate=OUTPUTS)
        return io.NodeOutput(result, latent)


def decode(pipe, tile_size=256, frames_per_pass=0, output_device="auto", audio_normalize=False, audio_gain_db=0.0, audio_from="first pass", decode_with=DECODE_VAE, keep_models=False):
    checked(pipe)
    latent, vae, audio_vae = require(pipe, "latent", "vae", "audio_vae")
    # H3 Model's decode_vae is the video VAE itself when decode_vae_name is "same"
    decoder = pipe["artifacts"].get("decode_vae", vae) if decode_with == DECODE_VAE else vae
    if not keep_models:
        free_vram()
    # 256 px tiles are what the upscale VAE decodes cleanly; under pressure only the
    # frame batch shrinks, never the tile, so the seams stay consistent
    free = comfy.model_management.get_free_memory()
    if free < 2 << 30 and not keep_models:  # kept models are moved aside by the decoder's own load; an OOM still frees everything below
        frames_per_pass = frames_per_pass or 8
    attempts = [(256, frames_per_pass)]
    attempts += [(256, frames_per_pass or 8), (256, frames_per_pass or 4)]
    images = None
    for index, (tiles, per_pass) in enumerate(attempts):
        try:
            images = minimax_decode.SAMURAI_MiniMaxDecode().decode(latent, decoder, tiles, per_pass, 0, output_device, True)[0]
            tile_size, frames_per_pass = tiles, per_pass
            break
        except torch.cuda.OutOfMemoryError:
            if index == len(attempts) - 1:
                raise
            free_vram()
    frames = pipe["settings"]["format"]["frames"]
    images = images[:frames]

    def sound(samples):
        audio = nodes_audio.vae_decode_audio(audio_vae, {"samples": samples})
        length = round(images.shape[0] / 24 * audio["sample_rate"])
        waveform = audio["waveform"][..., :length]
        if waveform.shape[-1] < length:
            waveform = torch.nn.functional.pad(waveform, (0, length - waveform.shape[-1]))
        if audio_normalize:
            peak = waveform.abs().amax()
            if peak > 1e-4:
                waveform = waveform * (0.708 / peak)
        if audio_gain_db:
            waveform = waveform * (10 ** (audio_gain_db / 20))
        return dict(audio, waveform=waveform.clamp(-1.0, 1.0))

    # after a second pass both soundtracks are decoded: the other one can be previewed beside the video
    first, second = pipe["artifacts"].get("first_pass_audio"), latent["samples"].unbind()[1]
    chosen, other = (first, second) if audio_from == "first pass" and first is not None else (second, first)
    audio = sound(chosen)
    sounds = {"audio": audio}
    if other is not None:
        sounds["other_audio"] = dict(sound(other), name="second pass sound" if audio_from == "first pass" else "first pass sound")
    pipe = evolve(pipe, section="timing", settings={"fps": 24})
    return evolve(pipe, section="decode", settings={"tile_size": tile_size, "frames_per_pass": frames_per_pass,
                  "output_device": output_device, "audio_normalize": audio_normalize, "audio_gain_db": audio_gain_db, "audio_from": audio_from,
                  "decode_with": decode_with},
                  artifacts={"images": images, **sounds}, invalidate=("video", "other_audio"))


class H3Decode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("DECODE", "Decode Video & Sound", [Pipe.Input("pipe", optional=True), io.Vae.Input("vae", optional=True),
            io.Latent.Input("latent", optional=True), io.Int.Input("tile_size", default=256, min=0, max=4096, step=16),
            io.Int.Input("frames_per_pass", default=0, min=0, max=4096),
            io.Combo.Input("output_device", options=["auto", "gpu", "cpu"], default="auto"),
            io.Boolean.Input("audio_normalize", default=False, tooltip="Peak-normalise the decoded audio to -3 dBFS."),
            io.Float.Input("audio_gain_db", default=0.0, min=-30.0, max=30.0, step=0.1),
            io.Combo.Input("audio_from", options=["first pass", "second pass"], default="first pass", optional=True,
                           tooltip="Which pass the soundtrack comes from. First pass keeps the audio the first sampling made, before the refine pass reworked it; only differs when a second pass runs."),
            io.Combo.Input("decode_with", options=DECODE_CHOICES, default=DECODE_VAE, optional=True, tooltip=DECODE_TOOLTIP)],
            [Pipe.Output("pipe"), io.Image.Output("images"), io.Audio.Output("audio")])

    @classmethod
    def execute(cls, pipe=None, vae=None, latent=None, tile_size=256, frames_per_pass=0, output_device="auto",
                audio_normalize=False, audio_gain_db=0.0, audio_from="first pass", decode_with=DECODE_VAE):
        result = decode(take(checked(ensure_pipe(pipe, family="minimax_h3")), vae=vae, latent=latent),
                        tile_size, frames_per_pass, output_device, audio_normalize, audio_gain_db, audio_from, decode_with)
        return io.NodeOutput(result, *require(result, "images", "audio"))


def match_levels(tail, right, fade):
    """Move the new part's per-channel level and contrast onto the previous tail, fading the correction out over `fade` frames."""
    count = min(tail.shape[0], right.shape[0])
    mean_t, mean_r = tail[-count:].mean((0, 1, 2)), right[:count].mean((0, 1, 2))
    std_t, std_r = tail[-count:].std((0, 1, 2)), right[:count].std((0, 1, 2))
    gain = torch.where(std_r > 1e-3, (std_t / std_r.clamp(min=1e-3)).clamp(.8, 1.25), torch.ones_like(std_r))
    corrected = (right * gain + (mean_t - mean_r * gain)).clamp(0, 1)
    weight = torch.cat((torch.ones(count), torch.linspace(1, 0, fade + 2)[1:-1])).to(right)[:right.shape[0]]
    weight = torch.nn.functional.pad(weight, (0, right.shape[0] - weight.shape[0])).view(-1, 1, 1, 1)
    return right + (corrected - right) * weight


def deflicker(images, count):
    """A continued clip pumps in brightness for a few frames after its guide frames (measured: swings of +-8 levels within 6 frames).
    Each of the first `count` frames moves to the clip's own smooth brightness: a 15-frame median, then a 9-frame mean, so slow changes stay."""
    count = min(count, images.shape[0])
    if count < 9:
        return images
    weights = torch.tensor([.299, .587, .114], device=images.device, dtype=images.dtype)
    luma = (images[:count, ..., :3] * weights).sum(-1).mean((1, 2))
    padded = torch.nn.functional.pad(luma[None, None], (7, 7), mode="replicate")[0, 0]
    median = padded.unfold(0, 15, 1).median(-1).values
    smooth = torch.nn.functional.avg_pool1d(torch.nn.functional.pad(median[None, None], (4, 4), mode="replicate"), 9, 1)[0, 0]
    shift = (smooth - luma).clamp(-.1, .1)
    shift[-8:] *= torch.linspace(1, 0, 8, device=shift.device, dtype=shift.dtype)
    corrected = images.clone()
    corrected[:count] = (images[:count] + shift.view(-1, 1, 1, 1)).clamp(0, 1)
    return corrected


def repair_stalls(images, count):
    """The frames a continued clip pins to the source arrive almost without motion (measured: 0.4x the usual step at frames 17 and 22), then the
    motion jumps: two stutters about 0.2 s apart. A frame that arrives with under half the surrounding motion becomes the midpoint of its neighbours."""
    count = min(count, images.shape[0])
    if count < 14:
        return images
    gray = images[:count, ..., :3].mean(-1)
    step = (gray[1:] - gray[:-1]).abs().mean((1, 2))
    local = torch.nn.functional.pad(step[None, None], (6, 6), mode="replicate")[0, 0].unfold(0, 13, 1).median(-1).values
    repaired = images.clone()
    for index in (step < .5 * local).nonzero().flatten().tolist():
        held = index + 1
        # a blend of frames far apart shows every moving edge twice, which looks worse than one held frame
        if 0 < held < count - 1 and ((gray[held + 1] - gray[index]).abs() > .1).float().mean() <= .035:
            repaired[held] = (repaired[index] + repaired[held + 1]) / 2
    return repaired


def fill_hole(wave, start, rate):
    """H3 often falls almost silent for up to a second where its replayed sound ends (measured: a steady harbour dropping to a tenth).
    A steady bed that drops out there is carried on by the second before it, played back and forth."""
    window, span = round(.05 * rate), round(1.2 * rate)
    if start < rate or wave.shape[-1] < start + span + rate:
        return wave

    def levels(part):
        return part.mean((0, 1)).unfold(0, window, window).square().mean(-1).sqrt()

    before, bed, hole = levels(wave[..., start - rate:start]), wave[..., start - rate:start], levels(wave[..., start:start + span])
    target = min(float(before.median()), float(levels(wave[..., start + span:start + span + 2 * rate]).median()))
    # speech or music with its own pauses is left alone
    if target < 1e-4 or float(before.std() / before.median().clamp(min=1e-6)) > .35 or float(hole.min()) > .4 * target:
        return wave
    missing = (1 - hole / (.8 * target)).clamp(0, 1)
    missing = torch.nn.functional.interpolate(missing[None, None], span, mode="linear")[0, 0]
    carried = torch.cat((bed.flip(-1), bed), -1)[..., :span] * (target / before.median().clamp(min=1e-6))
    filled = wave.clone()
    filled[..., start:start + span] += carried * missing.sqrt()
    return filled


def match_sound(wave, start, rate):
    """Where its replay ends H3's sound picks up again at another level and colour (measured: steps of 2 to 6 dB, most in the highs) and
    keeps it for the whole part, which plays as the sound starting over: each octave of what follows `start` is moved onto the second
    before it, for the rest of the track."""
    window, span = round(.05 * rate), round(2 * rate)
    if start < rate or wave.shape[-1] < start + span:
        return wave

    def unsteady(part):
        # footsteps and other single sounds stand out of a steady bed; speech or music that comes or goes moves its median
        level = part.mean((0, 1)).unfold(0, window, window).square().mean(-1).sqrt()
        return float((level - level.median()).abs().median() / level.median().clamp(min=1e-6)) > .35

    if unsteady(wave[..., start - rate:start]) or unsteady(wave[..., start:start + span]):
        return wave
    size, hop = 2048, 512
    part = wave[..., start - rate:]
    spec = torch.stft(part.flatten(0, 1), size, hop, window=torch.hann_window(size, device=wave.device), return_complex=True)
    power = spec.abs().square().mean(0)
    seconds = torch.arange(spec.shape[-1], device=wave.device) * hop / rate
    octave = (torch.fft.rfftfreq(size, 1 / rate, device=wave.device) / 125).clamp(min=1).log2().floor().clamp(max=7).long()
    bands = torch.zeros(8, spec.shape[-1], device=wave.device).index_add_(0, octave, power)
    gain = (bands[:, seconds < 1].median(-1).values / bands[:, (seconds >= 1) & (seconds < 3)].median(-1).values.clamp(min=1e-10)).sqrt().clamp(.5, 2)
    # the replayed second keeps its own sound; the step is taken over a tenth of a second at the seam
    weight = ((seconds - 1) / .1).clamp(0, 1)
    spec = spec * gain[octave][:, None].pow(weight)
    matched = wave.clone()
    matched[..., start - rate:] = torch.istft(spec, size, hop, window=torch.hann_window(size, device=wave.device), length=part.shape[-1]).view(part.shape)
    return matched


def join_audio(left, right, shared, rate):
    """The two tracks as one: the first `shared` samples of the new one replay the end of the old one."""
    if not shared:
        # two different places: no overlap to blend, only keep the splice from clicking
        edge = min(round(.08 * rate), left.shape[-1], right.shape[-1])
        ramp = torch.linspace(0, 1, edge, device=left.device, dtype=left.dtype)
        left, right = left.clone(), right.clone()
        left[..., left.shape[-1] - edge:] *= ramp.flip(0)
        right[..., :edge] *= ramp
        return torch.cat((left, right), -1)
    # The replay comes back some milliseconds early or late (the audio latent's grid does not fall on the video's): line it up first
    reach = min(round(.025 * rate), shared // 4)
    old = left[..., -shared:].mean((0, 1))
    new = torch.nn.functional.pad(right[..., :shared].mean((0, 1)), (reach, reach))
    match = torch.nn.functional.conv1d(new[None, None], old[None, None])[0, 0]
    energy = torch.nn.functional.avg_pool1d(new[None, None].square(), shared, 1)[0, 0] * shared
    match = match / (old.norm() * energy.sqrt()).clamp(min=1e-8)
    best = int(match.argmax())
    alike = float(match[best])
    lag = best - reach
    if alike > .5 and lag:
        right = right[..., lag:] if lag > 0 else torch.nn.functional.pad(right, (-lag, 0))
    weight = torch.linspace(0, 1, shared, device=left.device, dtype=left.dtype)
    # copies of one sound add in amplitude, unrelated ones in power
    fall, rise = (1 - weight, weight) if alike > .5 else ((1 - weight).sqrt(), weight.sqrt())
    blended = torch.cat((left[..., :-shared], left[..., -shared:] * fall + right[..., :shared] * rise, right[..., shared:]), -1)
    return fill_hole(match_sound(blended, left.shape[-1], rate), left.shape[-1], rate)


def join(previous, current, overlap_frames=0, transition="crossfade", level=True, out=None):
    """previous and current as one clip; `out` is a buffer to write it into when it is long enough, and may already start with previous."""
    checked(previous)
    checked(current)
    left, la = require(previous, "images", "audio")
    right, ra = require(current, "images", "audio")
    if previous["settings"]["format"]["fps"] != current["settings"]["format"]["fps"]:
        raise ValueError("Join Video Clips requires matching frame rates; use Frame Interpolation first.")
    if left.shape[1:] != right.shape[1:]:
        raise ValueError("Join Video Clips requires matching decoded dimensions.")
    n = min(max(0, overlap_frames), left.shape[0], right.shape[0])
    kept = left.shape[0] - n
    total = kept + right.shape[0]
    images = out[:total] if out is not None and out.shape[0] >= total and out.shape[1:] == left.shape[1:] and out.dtype == left.dtype \
        else frame_buffer.empty((total, *left.shape[1:]), left.dtype, left.device)
    # only the start of the new part is ever corrected or blended, so only that is held a second time
    edge = n or min(12, left.shape[0], right.shape[0])
    fade = max(2 * edge, 24)
    changed = min(right.shape[0], max(n + 36, edge + fade) if level else n)
    head = right[:changed].to(left, copy=True)
    if level:
        head = match_levels(left[-edge:], repair_stalls(deflicker(head, n + 36), n + 36), fade)
    if images.data_ptr() != left.data_ptr():
        images[:kept] = left[:kept]
    if n and transition == "crossfade":
        weight = torch.linspace(0, 1, n, device=left.device, dtype=left.dtype).view(-1, 1, 1, 1)
        images[kept:left.shape[0]] = left[kept:] * (1 - weight) + head[:n] * weight
    else:
        images[kept:left.shape[0]] = left[kept:]
    images[left.shape[0]:kept + changed] = head[n:]
    images[kept + changed:] = right[changed:]
    seam = left.shape[0]
    if level and transition == "cut" and seam < images.shape[0]:
        # the model's own light often steps where its replayed frames end; carry the last level across and let it go
        step = (images[seam - 1] - images[seam]).mean((0, 1)).clamp(-.02, .02)
        count = min(48, images.shape[0] - seam)
        images[seam:seam + count] = (images[seam:seam + count] + step * torch.linspace(1, 0, count).to(step).view(-1, 1, 1, 1)).clamp(0, 1)
    fps = current["settings"]["format"]["fps"]

    def spliced(la, ra):
        rate = la["sample_rate"]
        lw = la["waveform"]
        rw = ra["waveform"]
        if ra["sample_rate"] != rate:
            rw = comfy.audio.resample(rw, ra["sample_rate"], rate)
        rw = rw.to(lw)
        if lw.shape[1] != rw.shape[1]:
            channels = max(lw.shape[1], rw.shape[1])
            lw, rw = (wave.expand(-1, channels, -1) if wave.shape[1] == 1 else wave for wave in (lw, rw))
        if rw.shape[:2] != lw.shape[:2]:
            raise ValueError(f"Join Video Clips requires matching audio batch and channel counts, got {tuple(lw.shape[:2])} and {tuple(rw.shape[:2])}.")

        # Align both audio tracks to their video clocks before splicing.
        def fit(wave, length):
            return torch.nn.functional.pad(wave[..., :length], (0, max(0, length - wave.shape[-1])))
        lw = fit(lw, round(left.shape[0] / fps * rate))
        rw = fit(rw, round(right.shape[0] / fps * rate))
        # the picture may cut where the sound still has to blend
        wave = join_audio(lw, rw, min(round(n / fps * rate), lw.shape[-1], rw.shape[-1]), rate)
        return {"waveform": fit(wave, round(images.shape[0] / fps * rate)), "sample_rate": rate}

    sounds = {"audio": spliced(la, ra)}
    lo, ro = previous["artifacts"].get("other_audio"), current["artifacts"].get("other_audio")
    if lo is not None and ro is not None:
        sounds["other_audio"] = dict(spliced(lo, ro), name=ro["name"])
    fmt = dict(current["settings"]["format"], frames=images.shape[0], seconds=images.shape[0] / fps,
               width=images.shape[2], height=images.shape[1])
    return evolve(current, section="format", settings=fmt, artifacts={"images": images, **sounds}, invalidate=("video", "other_audio"))


class H3SourceClip(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("SOURCE_CLIP", "Source Video Clip", [Pipe.Input("pipe", optional=True)],
            [Pipe.Output("pipe"), io.Image.Output("images"), io.Audio.Output("audio")])

    @classmethod
    def execute(cls, pipe=None):
        pipe = checked(ensure_pipe(pipe, family="minimax_h3"))
        a = pipe["artifacts"]
        frames = require(pipe, "continue_video")
        frames = video_at_24(frames, a.get("reference_video_fps", a.get("continue_fps", 24)))
        audio = a.get("continue_audio")
        if audio is None:
            audio = {"waveform": torch.zeros(1, 2, round(frames.shape[0] / 24 * 48000)), "sample_rate": 48000}
        fmt = dict(pipe["settings"].get("format", {}), width=frames.shape[2], height=frames.shape[1],
                   fps=24, seconds=frames.shape[0] / 24, frames=frames.shape[0])
        result = evolve(pipe, section="format", settings=fmt, artifacts={"images": frames, "audio": audio}, invalidate=("video",))
        result = evolve(result, section="timing", settings={"fps": 24})
        return io.NodeOutput(result, frames, audio)


class H3Join(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("JOIN", "Join Video Clips", [Pipe.Input("pipe", optional=True), Pipe.Input("previous", optional=True),
            io.Image.Input("images", optional=True), io.Audio.Input("audio", optional=True),
            io.Boolean.Input("use_source", default=False),
            io.Int.Input("overlap_frames", default=0, min=0, max=36000),
            io.Combo.Input("transition", options=["cut", "crossfade"], default="crossfade"),
            io.Boolean.Input("match_levels", default=True, tooltip="Match the new part's brightness, colour and contrast to the end of the previous part over the overlap, fading out afterwards.")],
            [Pipe.Output("pipe"), io.Image.Output("images"), io.Audio.Output("audio")])

    @classmethod
    def execute(cls, pipe=None, previous=None, images=None, audio=None, use_source=False, overlap_frames=0, transition="crossfade", match_levels=True):
        pipe = take(checked(ensure_pipe(pipe, family="minimax_h3")), images=images, audio=audio)
        if use_source:
            previous = H3SourceClip.execute(pipe).args[0]
        if previous is None:
            raise ValueError("Join needs a previous clip pipe or use_source enabled.")
        result = join(previous, pipe, overlap_frames, transition, match_levels)
        return io.NodeOutput(result, *require(result, "images", "audio"))


VISUALLY_LOSSLESS = "visually lossless (auto)"


DOWNSCALE_METHODS = ["auto", "area", "bicubic", "bilinear", "lanczos", "nearest-exact", "upscale model"]


def downscale_models():
    """Upscale models, the fast video ones (models/upscale_models/fast for video) first."""
    names = folder_paths.get_filename_list("upscale_models")
    return sorted(names, key=lambda name: not name.replace("\\", "/").startswith("fast for video/")) or ["(no models found)"]


def status(text):
    """A step of a long node: in the console and as the line under the running node."""
    say(text)
    context = get_executing_context()
    if context:
        PromptServer.instance.send_progress_text(text, context.node_id)


def shrunk(images, mode, megapixels, sharpen, method="auto", upscaler=None):
    """A smaller copy of a clip. Half per side averages each 2x2 block, which undoes the 2x VAE decode exactly: the noise
    averages out and the detail stays, so it looks sharper than a clip rendered at that size. Auto takes area for half per
    side and antialiased bicubic for a megapixel target. An upscale model first draws the frames larger with its own detail,
    and area then averages them down to the size. A light unsharp mask can follow."""
    count, height, width = (int(side) for side in images.shape[:3])
    scale = 0.5 if mode == "half per side" else min(1.0, (megapixels * 1024 * 1024 / (width * height)) ** 0.5)
    size = (max(2, round(height * scale / 2) * 2), max(2, round(width * scale / 2) * 2))
    if method == "auto":
        method = "area" if mode == "half per side" else "bicubic"
    device = comfy.model_management.get_torch_device()
    steps = f"upscale model {upscaler.scale:g}x, then area" if method == "upscale model" else method
    status(f"Downscale: {count} frames {width}x{height} -> {size[1]}x{size[0]} by {steps}" + (f", then sharpen {sharpen}" if sharpen > 0 else ""))
    out = frame_buffer.empty((count, *size, images.shape[3]), images.dtype, images.device)
    blur = torch.tensor([1.0, 2.0, 1.0], device=device)
    blur = (blur[:, None] * blur[None, :] / 16).expand(images.shape[3], 1, 3, 3)
    # a model works on frames many times larger: a few at a time, in half precision when it allows (about 2.7x faster
    # than the core node's float32, no visible change), in 1024 tiles (1.5x faster than 512 for small video models, under
    # 4 GB with four 4x frames)
    step = 4 if method == "upscale model" else 16
    if method == "upscale model":
        dtype = torch.float16 if upscaler.supports_half and comfy.model_management.should_use_fp16(device) else torch.float32
        upscaler.model.to(dtype)
        comfy.model_management.load_models_gpu([upscaler.patcher], memory_required=4 * 2**30, force_full_load=True)
        say(f"Downscale: the upscale model runs in {str(dtype).removeprefix('torch.')} on {device}, {step} frames at a time in 1024 tiles.")
    bar = comfy.utils.ProgressBar(count)
    begin, told = time.perf_counter(), 0
    for start in range(0, count, step):
        chunk = images[start:start + step].to(device).movedim(-1, 1)
        if method == "upscale model":
            chunk = comfy.utils.tiled_scale(chunk, lambda tile: upscaler(tile.to(dtype)).float(), tile_x=1024, tile_y=1024, overlap=32,
                                            upscale_amount=upscaler.scale, output_device=device)
        if method == "lanczos":
            chunk = comfy.utils.common_upscale(chunk, size[1], size[0], "lanczos", "disabled")
        elif method in ("bicubic", "bilinear"):
            chunk = F.interpolate(chunk, size=size, mode=method, antialias=True)
        else:
            chunk = F.interpolate(chunk, size=size, mode="area" if method == "upscale model" else method)
        if sharpen > 0:
            soft = F.conv2d(F.pad(chunk, (1, 1, 1, 1), mode="replicate"), blur.to(chunk.dtype), groups=chunk.shape[1])
            chunk = torch.lerp(soft, chunk, 1 + sharpen)
        out[start:start + step] = chunk.clamp_(0, 1).movedim(1, -1).to(out.device, out.dtype)
        bar.update(len(chunk))
        # the model pass can take minutes: a line every quarter so the log does not look stuck
        done = min(count, start + step)
        if method == "upscale model" and done * 4 // count > told and done < count:
            told = done * 4 // count
            elapsed = time.perf_counter() - begin
            status(f"Downscale: {done}/{count} frames in {elapsed:.0f}s, about {elapsed * (count - done) / done:.0f}s left")
    say(f"Downscale: {count} frames done in {time.perf_counter() - begin:.1f}s.")
    return out


class H3PreviewSave(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("PREVIEW_SAVE", "Save Video", [Pipe.Input("pipe", optional=True), io.Image.Input("images", optional=True),
            io.Audio.Input("audio", optional=True), io.Boolean.Input("save", default=False, label_on="save file", label_off="preview only",
                                                                 tooltip="Off: preview only. The file goes to ComfyUI's temp folder, which is emptied when ComfyUI starts, and nothing is saved to output."),
            io.String.Input("filename_prefix", default=f"{SAVE_FOLDER}/%mode%_%seed%",
                            tooltip="Prefix for the saved file. Tokens expand per run: %date:yyyy-MM-dd%, %date:yyyy-MM-dd_HH-mm-ss%, %date:yyyy%, %date:MM%, %date:dd%, plus %family_name%, %family%, %model%, %mode%, %source%, %category%, %action% and %seed% from the run."),
            io.Combo.Input("encoder_preset", options=[VISUALLY_LOSSLESS, "auto by size", "high quality", "balanced", "small file", "lossless-ish", "fast (GPU)", "compatible", "custom"], default=VISUALLY_LOSSLESS,
                           tooltip="visually lossless: looks the same as the render at a small size and plays in every browser: AV1 on an RTX 40+ card (about 2 MB a second at 1920x2560), h264 on older NVIDIA cards, else the CPU. "
                                   "custom uses the encoder widgets below as they are set."),
            io.Combo.Input("codec", options=list(video_save.CODECS), default="h265 (cpu x265)"),
            io.Combo.Input("speed", options=list(video_save.SPEEDS), default="slow"),
            io.Combo.Input("rate_control", options=["quality", "bitrate"], default="quality"),
            io.Int.Input("quality", default=17, min=0, max=63),
            io.Int.Input("bitrate_mbit", default=40, min=1, max=999),
            io.Combo.Input("bit_depth", options=["8", "10"], default="10"),
            io.Int.Input("audio_bitrate_kbps", default=320, min=32, max=512),
            io.Float.Input("film_grain", default=0.0, min=0.0, max=0.1, step=0.01),
            # keep pingpong/save_metadata after film_grain: the frontend serializes them there,
            # so a saved workflow lines up with the declaration order
            io.Boolean.Input("pingpong", default=False),
            io.Boolean.Input("save_metadata", default=True),
            io.Boolean.Input("show_preview", default=True),
            io.Boolean.Input("loop_preview", default=True),
            io.Boolean.Input("autoplay_preview", default=True),
            io.Combo.Input("playback", options=["real time", "half speed"], default="real time", optional=True,
                           tooltip="half speed writes the frames at half the frame rate so a clip can be studied slowly; the audio stays at its real speed."),
            io.Combo.Input("audio_preset", options=["lossless-ish 512", "high 320", "standard 192", "small 96"], default="high 320", optional=True,
                           tooltip="Sets the audio bitrate. A distorted soundtrack usually means the encoder is crushing it; high 320 is the practical ceiling for AAC."),
            io.Combo.Input("downscaled_copy", options=["off", "half per side", "megapixels"], default="off", optional=True, display_name="downscaled copy",
                           tooltip="Makes a smaller copy and shows it as the run's result; the full video is still saved when save is on, but not shown. Off skips it. "
                                   "Half per side undoes the 2x VAE decode: the noise averages out, so it looks sharper than a clip rendered at that size, in a quarter of the file. "
                                   "Megapixels shrinks to the area below."),
            io.Float.Input("downscaled_megapixels", default=2.0, min=0.1, max=64.0, step=0.1, optional=True),
            io.Float.Input("downscaled_sharpen", default=0.25, min=0.0, max=1.0, step=0.05, optional=True,
                           tooltip="Light unsharp mask on the smaller copy; 0 is off."),
            io.Boolean.Input("save_downscaled", default=True, optional=True, label_on="save file", label_off="preview only", display_name="save downscaled copy",
                             tooltip="Off: the smaller copy is only shown in the Result Preview node and goes to ComfyUI's temp folder. It is also not saved when save is off."),
            io.Combo.Input("downscale_method", options=DOWNSCALE_METHODS, default="auto", optional=True, display_name="downscale method",
                           tooltip="How the copy is made smaller. Auto: area for half per side, bicubic for megapixels. Area averages pixels; nearest-exact keeps them hard. "
                                   "Upscale model draws the frames larger with the model below first, then averages them down: slower, often more detail."),
            io.Combo.Input("downscale_model", options=downscale_models(), default=downscale_models()[0], optional=True, display_name="downscale model",
                           tooltip="The upscale model the upscale model method uses. The ones in \"fast for video/\" are small models that do a "
                                   "10 second 1080p clip in about 20 seconds; the others can take minutes."),
            io.Boolean.Input("save_other_sound", default=False, optional=True, display_name="save the other soundtrack",
                             tooltip="After a second pass the shown video also comes with the soundtrack of the other pass, as a view to switch to (Soundtrack from in the "
                                     "Second pass settings picks which one the video gets). On: that copy is saved beside the video too.")],
            [Pipe.Output("pipe"), io.Video.Output("video")], output=True)

    @classmethod
    def execute(cls, pipe=None, images=None, audio=None, save=False, filename_prefix=f"{SAVE_FOLDER}/%mode%_%seed%",
                encoder_preset="auto by size", codec="h265 (nvenc)", speed="slow", rate_control="quality",
                quality=17, bitrate_mbit=40, bit_depth="10", pingpong=False, save_metadata=True,
                audio_bitrate_kbps=320, film_grain=0.0, show_preview=True, loop_preview=True, autoplay_preview=True, audio_preset="high 320", playback="real time",
                downscaled_copy="off", downscaled_megapixels=2.0, downscaled_sharpen=0.25, save_downscaled=True, downscale_method="auto", downscale_model="", save_other_sound=False):
        pipe = take(checked(ensure_pipe(pipe, family="minimax_h3")), images=images, audio=audio)
        audio_bitrate_kbps = {"lossless-ish 512": 512, "high 320": 320, "standard 192": 192, "small 96": 96}.get(audio_preset, audio_bitrate_kbps)
        if codec not in video_save.CODECS or speed not in video_save.SPEEDS or rate_control not in ("quality", "bitrate") or bit_depth not in ("8", "10"):
            raise ValueError("Unsupported video encoder settings.")
        bit_depth = video_save.bit_depth_for(codec, bit_depth)
        # a prompts-only run has no pictures to encode, only the report of the parts
        if pipe["artifacts"].get("images") is None:
            return io.NodeOutput(pipe, None)
        images, audio = require(pipe, "images", "audio")
        # the preset writes the encoder set; auto keeps big frames slow-crisp and small ones instant
        width = int(images.shape[2])
        chosen = {
            VISUALLY_LOSSLESS: video_save.visually_lossless(),
            "auto by size": ("h264 (nvenc)", "fastest", 20, "8") if width <= 1024 else
                            (("h265 (nvenc)", "balanced", 22, "10") if width <= 1600 else ("h265 (nvenc)", "balanced", 19, "10")),
            "high quality": ("h265 (cpu x265)", "slow", 17, "10"),
            "balanced": ("h265 (nvenc)", "balanced", 20, "10"),
            "small file": ("h265 (nvenc)", "balanced", 26, "10"),
            "lossless-ish": ("h265 (cpu x265)", "slow", 12, "10"),
            "fast (GPU)": ("h264 (nvenc)", "fastest", 19, "8"),
            "compatible": ("h264 (cpu x264)", "medium", 18, "8"),
        }.get(encoder_preset)
        if chosen:
            codec, speed, quality, bit_depth = chosen
        fps = pipe["settings"].get("timing", {}).get("fps", pipe["settings"]["format"]["fps"])
        if playback == "half speed":
            fps = fps / 2
        root = folder_paths.get_output_directory() if save else folder_paths.get_temp_directory()
        filename_prefix = expand_tokens(filename_prefix, pipe)
        full, _, _, _, _ = folder_paths.get_save_image_path(filename_prefix, root, images.shape[2], images.shape[1])
        if os.path.commonpath((os.path.realpath(full), os.path.realpath(root))) != os.path.realpath(root):
            raise ValueError("Video filename prefix must stay within the output directory.")
        frames, size = int(images.shape[0]), f"{int(images.shape[2])}x{int(images.shape[1])}"
        status(f"{'Saving' if save else 'Previewing'} {filename_prefix}: {frames} frames {size}, {codec} {speed} q{quality}")
        encode_begin = time.perf_counter()
        saved = video_save.SAMURAI_SaveVideo().save(images, fps, filename_prefix, codec, speed,
            rate_control, quality, bitrate_mbit, bit_depth, save, pingpong, save_metadata, audio=audio,
            audio_bitrate_kbps=audio_bitrate_kbps, show_preview=show_preview, loop_preview=loop_preview,
            autoplay_preview=autoplay_preview, film_grain=film_grain)
        status(f"{'Saved' if save else 'Previewed'} {filename_prefix}: {frames} frames {size} in {time.perf_counter() - encode_begin:.1f}s")
        item = saved["ui"]["images"][0]
        path = os.path.join(root, item["subfolder"], item["filename"])
        video = InputImpl.VideoFromFile(path)
        views = {"final": dict(item, kind="video")}
        shown_type = io.FolderType.output if save else io.FolderType.temp
        # a downscaled copy is the run's result and the Result Preview node opens on it; the full video stays a view to compare
        if downscaled_copy != "off":
            upscaler = nodes_upscale_model.UpscaleModelLoader.execute(downscale_model).args[0] if downscale_method == "upscale model" else None
            target = "half per side" if downscaled_copy == "half per side" else f"{downscaled_megapixels} MP"
            status(f"Downscaled copy: {target}, method {downscale_method}" + (f", model {downscale_model}" if upscaler else ""))
            small = shrunk(images, downscaled_copy, downscaled_megapixels, downscaled_sharpen, downscale_method, upscaler)
            kept = save and save_downscaled
            small_size = f"{int(small.shape[2])}x{int(small.shape[1])}"
            status(f"{'Saving' if kept else 'Previewing'} the downscaled copy {filename_prefix}_downscaled: {small_size}")
            encode_begin = time.perf_counter()
            copy = video_save.SAMURAI_SaveVideo().save(small, fps, filename_prefix + "_downscaled", codec, speed,
                rate_control, quality, bitrate_mbit, bit_depth, kept, pingpong, save_metadata, audio=audio,
                audio_bitrate_kbps=audio_bitrate_kbps, film_grain=film_grain)
            item = copy["ui"]["images"][0]
            small_root = folder_paths.get_output_directory() if kept else folder_paths.get_temp_directory()
            video = InputImpl.VideoFromFile(os.path.join(small_root, item["subfolder"], item["filename"]))
            views = {"final": dict(item, kind="video"), "full size": views["final"]}
            shown_type = io.FolderType.output if kept else io.FolderType.temp
            status(f"{'Saved' if kept else 'Previewed'} the downscaled copy {small_size} in {time.perf_counter() - encode_begin:.1f}s; it is the shown result")
            del small
        other = pipe["artifacts"].get("other_audio")
        if other is not None:
            # the same picture with the other pass's sound: copied, not encoded again
            kept = save and save_other_sound
            folder, name, counter, subfolder, _ = folder_paths.get_save_image_path(f"{filename_prefix}_{other['name'].replace(' ', '_')}",
                folder_paths.get_output_directory() if kept else folder_paths.get_temp_directory())
            os.makedirs(folder, exist_ok=True)
            filename = f"{name}_{counter:05}.mp4"
            shown_root = folder_paths.get_output_directory() if shown_type == io.FolderType.output else folder_paths.get_temp_directory()
            video_save.resound(os.path.join(shown_root, item["subfolder"], item["filename"]), os.path.join(folder, filename), other, audio_bitrate_kbps)
            views[other["name"]] = {"filename": filename, "subfolder": subfolder, "type": "output" if kept else "temp", "kind": "video"}
        result = evolve(pipe, section="output", settings={"save": save, "codec": codec, "speed": speed,
            "rate_control": rate_control, "quality": quality, "bitrate_mbit": bitrate_mbit, "bit_depth": bit_depth,
            "pingpong": pingpong, "save_metadata": save_metadata, "audio_bitrate_kbps": audio_bitrate_kbps,
            "film_grain": film_grain, "show_preview": show_preview, "loop_preview": loop_preview,
            "autoplay_preview": autoplay_preview, "filename_prefix": filename_prefix,
            "encoder_preset": encoder_preset, "downscaled_copy": downscaled_copy, "save_downscaled": save_downscaled,
            "downscale_method": downscale_method, "downscale_model": downscale_model, "save_other_sound": save_other_sound}, artifacts={"video": video, "views": {**pipe["artifacts"].get("views", {}), **views}})
        # sent even with the preview off: the node hides the player, so the switch works without another run
        preview = ui.PreviewVideo([ui.SavedResult(item["filename"], item["subfolder"], shown_type)])
        return io.NodeOutput(result, video, ui=preview)


class H3FirstPassPreview(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("FIRST_PASS_PREVIEW", "Video First Pass Preview", [Pipe.Input("pipe", optional=True),
            io.Boolean.Input("enabled", default=True), io.Boolean.Input("save", default=True, label_on="save file", label_off="preview only", tooltip="Off: preview only. The file goes to ComfyUI's temp folder, which is emptied when ComfyUI starts, and nothing is saved to output."),
            io.String.Input("filename_prefix", default=f"{SAVE_FOLDER}/%mode%_%seed%_first_pass"),
            io.Combo.Input("decode_with", options=DECODE_CHOICES, default=DECODE_VAE, optional=True, tooltip=DECODE_TOOLTIP)], output=True)

    @classmethod
    def execute(cls, pipe=None, enabled=False, save=True, filename_prefix=f"{SAVE_FOLDER}/%mode%_%seed%_first_pass", decode_with=DECODE_VAE):
        pipe = checked(ensure_pipe(pipe, family="minimax_h3"))
        # a single pass render has no first pass: the final is it
        if not enabled or not pipe["settings"].get("upscale", {}).get("enabled", False):
            return io.NodeOutput(pipe)
        first = pipe["artifacts"].get("sequence_first_pass")
        if first is not None:
            preview = evolve(pipe, artifacts=first["artifacts"])
        elif pipe["artifacts"].get("latent") is None:
            return io.NodeOutput(pipe)
        else:
            status(f"Decoding the first pass with {decode_with}")
            preview = decode(pipe, **{**pipe["settings"].get("decode", {}), "decode_with": decode_with},
                             keep_models=pipe["settings"].get("speedup", {}).get("keep_models_for_first_pass", False))
        # the first pass runs at the model's own frame rate; interpolation behind this node raised the pipe's timing
        native = float(pipe["settings"]["format"].get("fps", 24))
        timing = dict(preview["settings"].get("timing", {}))
        if timing.get("fps") != native:
            preview = evolve(preview, "timing", {**timing, "fps": native, "native_fps": native,
                                                 "duration": preview["artifacts"]["images"].shape[0] / native})
        # a look at the first pass, so it encodes fast: about 40x less encoder time than the final's x265 slow, and 8-bit h264 plays in every browser
        codec = "h264 (nvenc)" if video_save.opens("h264_nvenc") else "h264 (cpu x264)"
        saved = H3PreviewSave.execute(preview, save=save, filename_prefix=filename_prefix, encoder_preset="custom", codec=codec, speed="fastest",
                                      quality=20, bit_depth="8", audio_bitrate_kbps=192, show_preview=False)
        # shown in the Result Preview node only: the job's asset in ComfyUI's queue is the final video
        views = {**pipe["artifacts"].get("views", {}), "first pass": saved.args[0]["artifacts"]["views"]["final"]}
        return io.NodeOutput(evolve(pipe, artifacts={"views": views}))


NODES = [H3Model, H3References, H3SamplingSettings,
         H3Encode, H3Sample, H3UpscaleSettings, H3LatentUpscale, H3Refine, H3Decode, H3SourceClip, H3Join, H3PreviewSave, H3FirstPassPreview,
         H3Parts, H3Continuity, H3Sequence]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

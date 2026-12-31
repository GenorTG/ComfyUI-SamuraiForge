"""V2 image stages. Live artifacts stay in the versioned pipe, never in settings."""
import json
import math
import random

import torch

import comfy.model_management
import comfy.samplers
import comfy.utils
import folder_paths
from . import edit_adapters, edit_loras, live
import nodes
from comfy_api.latest import io
from comfy import supported_models
from comfy_extras import nodes_minimax_h3, nodes_moss_image
from comfy_extras.nodes_easycache import EasyCacheNode
from comfy_extras.nodes_model_advanced import ModelSamplingAuraFlow

from .. import lora_loader, unified_loader as loader
from .contracts import schema as nodes_schema, PIPE, edit_mode, new_pipe, ensure_pipe, evolve, family_of_model, picture_allowance, require, second_pass_model, take
from .krea import _crop_to_mask, encode_grounded, patch_model, prepare_character
from .shared import SAVE_FOLDER, expand_tokens, retry_unloaded
from ..console import say

Pipe = io.Custom(PIPE)
FAMILIES = {"krea2": "Krea 2", "moss_image": "MOSS Image", "anima": "Anima", "minimax_image": "MiniMax H3 Image"}

# what an edit can do, from each model's own supported use; the value picks the LoRA, the reference roles and the template
EDIT_MODES = ["off", "in-place", "add object", "remove object", "swap background", "restyle", "person into scene",
              "two people", "two references", "combine references", "character swap", "place or prop"]
EDIT_MODES_FAMILY = {
    "krea2": ["off", "in-place", "add object", "remove object", "swap background", "restyle", "person into scene", "two people", "two references"],
    "moss_image": ["off", "in-place", "person into scene"],
    "minimax_image": ["off", "in-place", "person into scene", "combine references", "character swap", "place or prop"],
    "anima": ["off", "in-place", "person into scene"],
}
# the layout the shipped edit LoRA (moss_image_edit_lora_bf16) was trained with, per the official MOSS-Image edit template
MOSS_EDIT_FORMAT = "Moss-Image-Edit"


def image_pipe(pipe):
    """Image stages take the image families; decode/save also accept the neutral family."""
    if pipe["family"] not in (*FAMILIES, "image"):
        raise ValueError("Image stages require " + ", ".join(FAMILIES) + ".")
    return pipe


def schema(key, title, inputs, outputs=None, **kwargs):
    return nodes_schema("IMAGE", key, title, inputs, outputs, **kwargs)


def _with_lora(model, kind, name, strength):
    """(the model with this LoRA on it, what the loader reports)."""
    items = json.dumps({"items": [{"name": name, "on": True, "model": strength}]})
    patched, _, _, report = lora_loader.SAMURAI_LoraLoader().load(model, items, 0, False)
    if strength and not patched.patches:
        raise ValueError(f'The {kind} LoRA "{name}" does not fit this model: none of its layers match. Pick another one or turn it off.')
    return patched, report


def _edit_lora(family, mode, picked):
    """The edit LoRA the Load Image Model node puts on for this job, downloaded when it is the stock one; Krea's is on Krea Edit Settings."""
    if family not in ("moss_image", "minimax_image", "anima") or mode == "off" or picked == "off":
        return ""
    if picked != "auto":
        if folder_paths.get_full_path("loras", picked) is None:
            raise ValueError(f'The edit LoRA "{picked}" is not in the loras folder. Set edit_lora on Model to auto.')
        if family == "anima" and edit_adapters.family_of(picked) != "anima":
            raise ValueError(f'"{picked}" cannot read a picture on Anima. Set edit_lora on Model to auto.')
        return picked
    broken = edit_loras.ensure(family, mode)
    if broken and family == "minimax_image":
        return ""
    if broken:
        raise ValueError("Editing needs " + ", ".join(broken) + ", which could not be downloaded. Check the connection and run again, or put the file in the loras folder.")
    return edit_loras.lora_for(family, mode) if edit_loras.needed(family, mode) else ""


def with_edit_lora(pipe, mode):
    """The pipe with the edit LoRA of `mode` on its model, for a node that sets the job after Model has run."""
    name = _edit_lora(pipe["family"], mode, "auto") if "edit_lora" not in pipe["artifacts"] else ""
    if not name:
        return pipe
    model = pipe["artifacts"]["model"]
    return evolve(pipe, artifacts={"model": model if edit_adapters.family_of(name) else _with_lora(model, "edit", name, 1.0)[0], "edit_lora": name, "edit_lora_auto": True, "edit_lora_by": "Same Character"})


def with_photo_lora(pipe):
    """The pipe with MOSS's general edit LoRA where Model put the character adapter on auto: that one knows drawings and gives a photo's person another face."""
    artifacts = pipe["artifacts"]
    if not artifacts.get("edit_lora_auto") or not edit_adapters.family_of(artifacts.get("edit_lora")):
        return pipe
    name = _edit_lora("moss_image", "in-place", "auto")
    patched = {key: _with_lora(artifacts[key], "edit", name, 1.0)[0] for key in ("model", "refine_model") if artifacts.get(key) is not None}
    return evolve(pipe, artifacts={**patched, "edit_lora": name, "edit_lora_by": "Same Character, avatar set to photo"})


class ImageModel(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("MODEL", "Load Image Model", [
            io.Combo.Input("family", options=list(FAMILIES)),
            io.Combo.Input("model", options=loader._tagged(loader.MODEL_SOURCES) or ["(no models found)"]),
            io.Combo.Input("clip", options=[loader.BAKED] + loader._tagged(loader.CLIP_SOURCES)),
            io.Combo.Input("vae", options=[loader.BAKED] + loader._vae_names()),
            io.Combo.Input("weight_dtype", options=list(loader.WEIGHT_DTYPES), default="auto"),
            io.Combo.Input("optimize_for", options=["balanced", "quality", "speed"]),
            io.Combo.Input("clip_device", options=["default", "cpu"]),
            io.Combo.Input("second_model", options=["(same as first)", *(loader._tagged(loader.MODEL_SOURCES) or [])], optional=True, default="(same as first)",
                           tooltip="Model for the second stage of the two stage refine. (same as first) keeps the model above; pick another checkpoint to finish with it instead of adding a second Load Image Model node."),
            io.Boolean.Input("edit_model", default=False, optional=True,
                             tooltip="On for edit workflows: the Prompt node then offers the edit modes of this family and picks the matching edit LoRA. Off is a text-to-image setup."),
            io.Combo.Input("edit_mode", options=list(EDIT_MODES), default="off", optional=True,
                           tooltip="What the edit does. The family decides which modes apply; the one that fits drives the edit LoRA, the reference placement and the writer template. restyle is carried by a styled checkpoint or a style LoRA, not by the prompt."),
            io.Boolean.Input("turbo", default=False, optional=True,
                             tooltip="Puts the turbo LoRA below on the model, before the LoRA Stack, and brings this model's turbo sampling settings. Off loads nothing of it and brings the normal settings back."),
            io.Combo.Input("turbo_lora", options=["(none)"] + folder_paths.get_filename_list("loras"), default="(none)", optional=True,
                           tooltip="Speed LoRA for this model, used only while turbo is on. (none) switches the sampling settings alone."),
            io.Float.Input("turbo_strength", default=1.0, min=-10, max=10, step=0.05, optional=True,
                           tooltip="How strongly the turbo LoRA works, used only while turbo is on. 1 is what these LoRAs are made for; a turbo profile sets another value only where the maker of the checkpoint says so."),
            io.Combo.Input("edit_lora", options=["auto", "off"] + folder_paths.get_filename_list("loras"), default="auto", optional=True,
                           tooltip="Edits with MOSS Image and MiniMax H3 Image: auto puts the family's edit LoRA on the model and downloads it when it is missing. Pick a file to edit with another one. MOSS cannot edit with it off; MiniMax can, and keeps faces a little less."),
        ], [Pipe.Output("pipe"), io.Model.Output("model"), io.Clip.Output("clip"), io.Vae.Output("vae"), io.String.Output("info")])

    @classmethod
    def validate_inputs(cls, turbo=False, turbo_lora="(none)", edit_lora="auto"):
        # a remembered LoRA whose file is gone must not stop a run that does not use it; `execute` names a missing edit LoRA
        if turbo and turbo_lora != "(none)" and turbo_lora not in edit_loras.TURBO and folder_paths.get_full_path("loras", turbo_lora) is None:
            return f'The turbo LoRA "{turbo_lora}" is not in the loras folder. Pick another one or turn turbo off.'
        return True

    @classmethod
    def execute(cls, family, model, clip, vae, weight_dtype="auto", optimize_for="balanced", clip_device="default", second_model="(same as first)", edit_model=False, edit_mode="off",
                turbo=False, turbo_lora="(none)", turbo_strength=1.0, edit_lora="auto"):
        if family not in FAMILIES:
            raise ValueError("Unsupported image family: " + family)
        # VAELoader handles built-in approximate VAEs as well as ordinary files
        if vae != loader.BAKED and vae not in loader._vae_names():
            raise ValueError("Select a registered VAE file.")
        result = loader.SAMURAI_Loader().load(
            model, FAMILIES[family], weight_dtype, optimize_for, clip,
            loader.NONE, loader.NONE, loader.NONE,
            {"krea2": "krea2", "moss_image": "moss_image", "anima": "stable_diffusion", "minimax_image": "minimax"}[family], clip_device,
            vae, loader.NONE, loader.NONE)
        model_obj, clip_obj, vae_obj = result[:3]
        if clip_obj is None or vae_obj is None:
            raise ValueError("Image Model needs an explicit encoder and VAE for diffusion-only files.")
        # by name: a ComfyUI from before a family existed must still load the others
        expected = getattr(supported_models, {"krea2": "Krea2", "moss_image": "MOSSImage", "anima": "Anima", "minimax_image": "MiniMaxH3Image"}[family])
        actual = model_obj.model.model_config
        if not isinstance(actual, expected):
            raise ValueError(f"Selected {family}, but the loaded model is {type(actual).__name__}.")
        info, speed = result[5], {}
        mode = edit_mode if edit_mode in EDIT_MODES_FAMILY.get(family, ["off"]) else "off"
        loras = []
        edit = _edit_lora(family, mode if edit_model else "off", edit_lora)
        if edit and edit_adapters.family_of(edit):
            info += f"\nedit adapter: {edit}, put on by Encode with the pictures"
        elif edit:
            loras.append(("edit", edit, 1.0))
        if turbo and turbo_lora != "(none)":
            found = edit_loras.turbo(turbo_lora)
            if not found:
                raise ValueError(f'The turbo LoRA "{turbo_lora}" could not be downloaded. Check the connection and run again, or turn turbo off.')
            turbo_lora = found
            loras.append(("turbo", turbo_lora, turbo_strength))
            speed = {"turbo_lora": turbo_lora, "turbo_strength": turbo_strength}
        for lora in loras:
            model_obj, report = _with_lora(model_obj, *lora)
            info += f"\n{lora[0]} LoRA: {report}"
        shift = edit_loras.shift_of(turbo_lora) if speed else 0
        if shift:
            model_obj = ModelSamplingAuraFlow().patch_aura(model_obj, shift)[0]
            info += f"\nshift {shift:g}, as the turbo LoRA asks for"
        pipe = evolve(new_pipe(family), "models", {"model": model, "clip": clip, "vae": vae, "weight_dtype": weight_dtype,
                                                       "optimize_for": optimize_for, "clip_device": clip_device, "edit_model": bool(edit_model),
                                                       "edit_mode": mode, **speed},
                      {"model": model_obj, "clip": clip_obj, "vae": vae_obj, **({"edit_lora": edit, "edit_lora_auto": edit_lora == "auto", "edit_lora_by": "the Load Image Model node"} if edit else {})})
        if second_model and second_model != "(same as first)" and second_model != model:
            # only the diffusion model: the encoder and VAE of the first are shared
            stage2 = loader.SAMURAI_Loader().load(
                second_model, FAMILIES[family], weight_dtype, optimize_for, loader.NONE,
                loader.NONE, loader.NONE, loader.NONE,
                {"krea2": "krea2", "moss_image": "moss_image", "anima": "stable_diffusion", "minimax_image": "minimax"}[family], clip_device,
                loader.NONE, loader.NONE, loader.NONE)[0]
            for lora in loras:
                stage2 = _with_lora(stage2, *lora)[0]
            if shift:
                stage2 = ModelSamplingAuraFlow().patch_aura(stage2, shift)[0]
            pipe["artifacts"]["refine_model"] = stage2
        return io.NodeOutput(pipe, model_obj, clip_obj, vae_obj, info)


# landscape ratios, widest to square; orientation turns them around
ASPECT_NAMES = ("32:9", "3:1", "5:2", "12:5", "21:9", "2:1", "16:9", "5:3", "16:10", "3:2", "7:5", "4:3", "5:4", "6:5", "1:1")
ASPECTS = {name: int(name.split(":")[0]) / int(name.split(":")[1]) for name in ASPECT_NAMES}

# named sizes: (width, height, aspect, orientation). Presets only use the aspect keys above so switching to
# megapixels with the same choice lands on the same frame.
PRESETS = {
    "krea square 1024x1024": (1024, 1024, "1:1", "landscape"),
    "krea landscape 4:3 1152x864": (1152, 864, "4:3", "landscape"),
    "krea portrait 4:3 864x1152": (864, 1152, "4:3", "portrait"),
    "krea landscape 3:2 1200x800": (1200, 800, "3:2", "landscape"),
    "krea portrait 3:2 800x1200": (800, 1200, "3:2", "portrait"),
    "krea landscape 16:9 1344x768": (1344, 768, "16:9", "landscape"),
    "krea portrait 16:9 768x1344": (768, 1344, "16:9", "portrait"),
    "krea landscape 21:9 1456x624": (1456, 624, "21:9", "landscape"),
    "anima square 1024x1024": (1024, 1024, "1:1", "landscape"),
    "anima portrait 4:3 864x1152": (864, 1152, "4:3", "portrait"),
    "anima landscape 4:3 1152x864": (1152, 864, "4:3", "landscape"),
    "anima portrait 3:2 832x1248": (832, 1248, "3:2", "portrait"),
    "anima landscape 3:2 1248x832": (1248, 832, "3:2", "landscape"),
    "anima portrait 16:9 768x1344": (768, 1344, "16:9", "portrait"),
    "anima landscape 16:9 1344x768": (1344, 768, "16:9", "landscape"),
    "moss cover 1024x1536": (1024, 1536, "3:2", "portrait"),
    "moss cover 4:3 960x1280": (960, 1280, "4:3", "portrait"),
    "moss square 1024x1024": (1024, 1024, "1:1", "landscape"),
    "moss spread 1536x1024": (1536, 1024, "3:2", "landscape"),
    "moss spread 4:3 1280x960": (1280, 960, "4:3", "landscape"),
    "moss cinema 16:9 1344x768": (1344, 768, "16:9", "landscape"),
    "moss banner 21:9 1680x720": (1680, 720, "21:9", "landscape"),
    "minimax square 2048x2048": (2048, 2048, "1:1", "landscape"),
    "minimax landscape 4:3 2368x1760": (2368, 1760, "4:3", "landscape"),
    "minimax portrait 4:3 1760x2368": (1760, 2368, "4:3", "portrait"),
    "minimax landscape 3:2 2496x1664": (2496, 1664, "3:2", "landscape"),
    "minimax portrait 3:2 1664x2496": (1664, 2496, "3:2", "portrait"),
    "minimax landscape 16:9 2720x1536": (2720, 1536, "16:9", "landscape"),
    "minimax portrait 16:9 1536x2720": (1536, 2720, "16:9", "portrait"),
    "minimax square 1536x1536": (1536, 1536, "1:1", "landscape"),
    "minimax square 1024x1024": (1024, 1024, "1:1", "landscape"),
}
# MiniMax H3 video: (first pass megapixels, second pass megapixels, aspect, orientation)
# MiniMax H3 video: first pass -> second pass megapixels. The ratio is separate (the aspect widget),
# so any of these pairs can be shot at any shape.
# H3 video: the first pass area, and the second pass at twice that area, the step the latent upscale models are made for.
# "single pass only" renders at the megapixels set on the format and skips the second pass; other pairs are set by hand.
H3_PRESETS = {f"{first:g} -> {first * 2:g} MP": (first, first * 2) for first in (0.3, 0.4, 0.5, 0.6, 0.75, 1.0, 1.25, 1.5)}
H3_PRESETS["single pass only"] = (None, None)
GENERIC = {
    "generic square 512x512": (512, 512, "1:1", "landscape"),
    "generic square 768x768": (768, 768, "1:1", "landscape"),
    "generic square 1024x1024": (1024, 1024, "1:1", "landscape"),
    "generic hd 1280x720": (1280, 720, "16:9", "landscape"),
    "generic portrait hd 720x1280": (720, 1280, "16:9", "portrait"),
    "generic large 1536x864": (1536, 864, "16:9", "landscape"),
    "generic portrait large 864x1536": (864, 1536, "16:9", "portrait"),
}
SIZING = ("megapixels", "presets", "generic", "custom")
CLOSEST = "closest to input"
ASPECT_TOOLTIP = ("closest to input: the listed ratio and orientation nearest to the reference picture, taken from the image input or from "
                  "the Load nodes ahead of this one. With a mask connected, the ratio of the area Krea Edit Settings' crop_to_mask cuts out.")


def reference_inputs():
    return [io.Image.Input("image", optional=True, tooltip="Reference for 'closest to input'. Unconnected uses the first picture on the pipe."),
            io.Mask.Input("mask", optional=True, tooltip="With 'closest to input': measure the masked area instead of the whole picture.")]


def closest_aspect(pipe, image=None, mask=None):
    """(aspect, orientation) of the listed ratio nearest to the reference."""
    a = pipe["artifacts"]
    if image is None:
        found = (a.get("first_frame"), a.get("last_frame"), *(a.get("reference_images") or [])[:1], a.get("source_image"))
        image = next((value for value in found if value is not None), None)
    if image is None:
        raise ValueError("'closest to input' (fit reference) needs a picture: put the References or Load node ahead of Format on the pipe, or connect Format's image input.")
    if mask is not None:
        image = _crop_to_mask(image, mask)[0]
    height, width = image.shape[1:3]
    ratio = max(width, height) / min(width, height)
    aspect = min(ASPECTS, key=lambda name: abs(math.log(ASPECTS[name] / ratio)))
    return aspect, "portrait" if height > width else "landscape"
RANDOM = "randomize"
RANDOM_ALL = "randomize (all)"
RANDOM_TRAINED = "randomize (constrained)"
# the wider banners are left to be picked by hand
RANDOM_ASPECTS = ASPECT_NAMES[ASPECT_NAMES.index("21:9"):]
# the ratios each family was trained on, as in its presets; H3's from its model card
TRAINED_ASPECTS = {"krea2": ("21:9", "16:9", "3:2", "4:3", "1:1"), "moss_image": ("21:9", "16:9", "3:2", "4:3", "1:1"),
                   "anima": ("16:9", "3:2", "4:3", "1:1"), "minimax_image": ("16:9", "3:2", "4:3", "1:1"), "minimax_h3": ("21:9", "16:9", "4:3", "1:1")}
RANDOM_TOOLTIP = ("randomize (all) picks the aspect from 21:9 to 1:1 from this seed; randomize (constrained) only from the ratios the model family "
                  "was trained on. randomize on orientation picks landscape or portrait.")


def seed_input():
    return io.Int.Input("seed", default=0, min=0, max=2**32-1, optional=True, control_after_generate=io.ControlAfterGenerate.fixed,
                        tooltip="Used by a randomize aspect or orientation.")


def pick_random(aspect, orientation, seed, family):
    """aspect and orientation with every randomize replaced; the same seed gives the same picks."""
    rng = random.Random(seed)
    # a pipe of no model family has nothing to constrain to
    pool = TRAINED_ASPECTS.get(family, RANDOM_ASPECTS) if aspect == RANDOM_TRAINED else RANDOM_ASPECTS
    picked_aspect, picked_orientation = rng.choice(pool), rng.choice(("landscape", "portrait"))
    return picked_aspect if aspect in (RANDOM_ALL, RANDOM_TRAINED) else aspect, picked_orientation if orientation == RANDOM else orientation


DIVISIBLE = ["2", "4", "8", "16", "32", "64"]


def divisible_input():
    return io.Combo.Input("divisible_by", options=DIVISIBLE, default="32", optional=True,
                          tooltip="Width and height are rounded to a multiple of this, in every sizing mode. Many models need 32. "
                                  "A connected model's own VAE cell (8 or 16) is the smallest step it can make.")


def snap(value, step):
    # halves go up, as the size line on the node counts them
    return max(step, int(value / step + 0.5) * step)


def h3_video_format(pipe, sizing, preset, aspect, megapixels, orientation, width, height, image, mask, seed, divisible_by, seconds):
    """The one Image & Image & Video Size node for MiniMax H3 video; the shared implementation lives with the H3 stages."""
    from .h3 import format_video
    return format_video(pipe, sizing, preset, aspect, megapixels, orientation, width, height, image, mask, seed, divisible_by, seconds)


class ImageFormat(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("FORMAT", "Image & Video Size", [Pipe.Input("pipe", optional=True),
            io.Model.Input("model", optional=True),
            io.Combo.Input("sizing", options=list(SIZING), default="megapixels",
                           tooltip="How the size is chosen: a family or generic resolution list, aspect ratio + megapixels, or exact width and height."),
            io.Combo.Input("preset", options=[*PRESETS, *H3_PRESETS, *GENERIC], default="krea square 1024x1024",
                           tooltip="Named size for the presets and generic modes. Family presets follow each model's own training sizes."),
            io.Combo.Input("aspect", options=[*ASPECTS, CLOSEST, RANDOM_ALL, RANDOM_TRAINED, "custom"], default="1:1", tooltip=ASPECT_TOOLTIP + " " + RANDOM_TOOLTIP),
            io.Float.Input("megapixels", default=1.0, min=0.01, max=64.0, step=0.1,
                           tooltip="Area of the picture. Krea and MOSS work around 1 MP (the second stage or an upscaler grows it); "
                                   "MiniMax H3 Image is made for 16 MP in a single pass, so give it 16 and no second stage."),
            io.Combo.Input("orientation", options=["landscape", "portrait", RANDOM], tooltip=RANDOM_TOOLTIP),
            io.Int.Input("width", default=1024, min=16, max=nodes.MAX_RESOLUTION, step=8),
            io.Int.Input("height", default=1024, min=16, max=nodes.MAX_RESOLUTION, step=8),
            io.Int.Input("batch_size", default=1, min=1, max=4096),
            io.Float.Input("seconds", default=5.0, min=0.01, max=3600, step=0.1, optional=True,
                           tooltip="Length of one video clip (MiniMax H3 only; image models ignore it). 5 s clips render on H3's 17k+5 frame grid."),
            *reference_inputs(), seed_input(), divisible_input()],
            [Pipe.Output("pipe"), io.Latent.Output("latent")])

    @classmethod
    def execute(cls, pipe=None, sizing="megapixels", preset="krea square 1024x1024", aspect="1:1", megapixels=1.0,
                orientation="landscape", width=1024, height=1024, batch_size=1, model=None, image=None, mask=None, seed=0, divisible_by="32",
                seconds=5.0):
        pipe = take(ensure_pipe(pipe, model=model), model=model)
        if pipe["family"] == "minimax_h3":
            return h3_video_format(pipe, sizing, preset, aspect, megapixels, orientation, width, height, image, mask, seed, divisible_by, seconds)
        pipe = image_pipe(pipe)
        if sizing == "megapixels":
            aspect, orientation = pick_random(aspect, orientation, seed, pipe["family"])
        # closest to input is "fit reference": Format sits after References, so picture A is already on the pipe
        if sizing == "megapixels" and aspect == CLOSEST:
            aspect, orientation = closest_aspect(pipe, image, mask)
        entry = (GENERIC if sizing == "generic" else PRESETS).get(preset)
        model_obj = pipe["artifacts"].get("model")
        # a latent cannot be finer than the VAE cell
        step = max(int(divisible_by), model_obj.model.latent_format.spacial_downscale_ratio if model_obj is not None else 1)
        if entry is not None and sizing in ("presets", "generic"):
            width, height, aspect, orientation = entry
        elif sizing != "custom" and aspect != "custom":
            ratio = ASPECTS[aspect]
            if orientation == "portrait":
                ratio = 1 / ratio
            width, height = math.sqrt(megapixels * 1_000_000 * ratio), math.sqrt(megapixels * 1_000_000 / ratio)
        width, height = snap(width, step), snap(height, step)
        if sizing == "custom":
            orientation = "portrait" if height > width else "landscape"
        if sizing != "megapixels":
            megapixels = round(width * height / 1_000_000, 3)
        settings = {"aspect": aspect, "megapixels": megapixels, "orientation": orientation,
                    "width": width, "height": height, "batch_size": batch_size, "divisible_by": int(divisible_by)}
        result = evolve(pipe, section="format", settings=settings,
                        invalidate=("positive", "negative", "latent", "images", "krea_source_latents", "krea_references", "krea_text_references", "krea_writer_references", "krea_masks"))
        latent = None
        if model_obj is not None:
            lf = model_obj.model.latent_format
            ratio = lf.spacial_downscale_ratio
            shape = [batch_size, lf.latent_channels, height // ratio, width // ratio]
            latent = {"samples": torch.zeros(shape, device=comfy.model_management.intermediate_device(),
                                             dtype=comfy.model_management.intermediate_dtype()),
                      "downscale_ratio_spacial": ratio}
            result = evolve(result, artifacts={"latent": latent})
        return io.NodeOutput(result, latent)


class ImageSamplingSettings(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("SAMPLING_SETTINGS", "Image Sampling Settings", [Pipe.Input("pipe", optional=True),
            io.Model.Input("model", optional=True), io.Int.Input("seed", default=0, min=0, max=0xffffffffffffffff, control_after_generate=True),
            io.Int.Input("steps", default=10, min=1, max=10000,
                         tooltip="Steps of the first pass at the lower resolution. With the second stage on, Refine continues after the upscale; total steps = this + refine steps."),
            io.Float.Input("cfg", default=1.0, min=0.0, max=100.0, step=0.1),
            io.Combo.Input("sampler_name", options=comfy.samplers.KSampler.SAMPLERS, default="euler"),
            io.Combo.Input("scheduler", options=comfy.samplers.KSampler.SCHEDULERS, default="simple"),
            io.Float.Input("denoise", default=1.0, min=0.0, max=1.0, step=0.05),
            io.Float.Input("refine_denoise", default=0.25, min=0.0, max=1.0,
                           tooltip="Denoise of the Image Second Pass node's pass, after Upscale Before Image Second Pass. 0.20 to 0.25 keeps the first pass; around 0.5 recovers a plain bicubic.", step=0.05),
            io.Int.Input("refine_steps", default=4, min=1, max=1000,
                         tooltip="Steps actually run in the second stage. 'continue schedule' stops the first pass after 'steps' and continues the same plan here; 're-noise' denoises the enlarged latent again at refine_denoise; 'two stage' restarts from fresh noise at stage2_start, where it uses this many steps of its own plan (4 is plenty on turbo and lcm checkpoints, 8 or more tends to flatten detail)."),
            io.Boolean.Input("use_nag", default=False, tooltip="For models run at cfg 1, which ignore a negative: normalized attention guidance keeps it out anyway. A model with a real cfg above 1 uses the encoded negative directly, so leave this off."),
            io.Float.Input("nag_phi", default=4.0, min=0.0, max=20.0, step=0.1),
            io.Float.Input("nag_tau", default=2.5, min=0.01, max=20.0, step=0.1),
            io.Float.Input("nag_alpha", default=0.25, min=0.0, max=1.0, step=0.05),
            io.Boolean.Input("easycache", default=False, optional=True,
                             tooltip="Experimental: ComfyUI's EasyCache reuses earlier results to skip steps in the first pass. Faster on some models, and the picture changes."),
            io.Float.Input("easycache_threshold", default=0.2, min=0.0, max=3.0, step=0.01, optional=True,
                           tooltip="How much change EasyCache lets a skipped step hide. Higher skips more and drifts further from the normal picture."),
            io.Boolean.Input("second_stage", default=False, optional=True, label_on="second stage on", label_off="first pass only",
                             tooltip="The second stage: Latent Upscale enlarges the first pass (200% of the area by default) and Refine samples it again with the refine settings here, "
                                     "which makes a larger picture faster than sampling it large from the start. Off: those two nodes do not run (they show as bypassed)."),
            io.Combo.Input("refine_sampler", options=[SAME, *comfy.samplers.KSampler.SAMPLERS], default=SAME, optional=True,
                           tooltip="Sampler of the second stage. The same as the first pass unless you pick one."),
            io.Combo.Input("refine_scheduler", options=[SAME, *comfy.samplers.KSampler.SCHEDULERS], default=SAME, optional=True,
                           tooltip="Scheduler of the second stage. The same as the first pass unless you pick one."),
            io.Float.Input("refine_cfg", default=0.0, min=0.0, max=100.0, step=0.1, optional=True,
                           tooltip="Cfg of the second stage. 0 uses the first pass cfg."),
            io.Combo.Input("refine_seed_mode", options=["same", "+1", "-1", "random", "fixed"], default="+1", optional=True,
                           tooltip="Seed of the second stage: same as the first pass, its neighbour, a fresh random one, or the fixed seed below."),
            io.Int.Input("refine_seed", default=0, min=0, max=0xffffffffffffffff, optional=True,
                        tooltip="Used only when refine seed mode is fixed."),
            io.Combo.Input("refine_mode", options=["re-noise", "continue schedule", "two stage"], default="re-noise", optional=True,
                           tooltip="re-noise (old behaviour): the first pass finishes fully and Refine denoises the enlarged latent again at the refine denoise strength. "
                                   "continue schedule: the first pass stops early at full denoise and Refine continues the same sigma plan after the upscale, so steps + refine steps is the whole generation. "
                                   "two stage: the first pass finishes fully at the base size, and after the upscale stage 2 restarts from fresh noise at a sigma of its own schedule — the Krea two-model handoff. Use refine_model on Refine for a different finisher.",
                           ),
            io.Float.Input("stage2_start", default=50.0, min=1.0, max=90.0, step=1.0, optional=True,
                           tooltip="two stage only: where in stage 2's own schedule the handoff begins, in percent. 50 matches the tested Krea recipe (stage 2 takes the last half of its schedule); lower gives stage 2 more work."),
            io.Boolean.Input("refine_noise_correct", default=True, optional=True,
                             tooltip="continue schedule only: after the upscale, treat the enlarged latent as a clean estimate and add fresh noise scaled to the split sigma, so Refine starts from a real x_t of the schedule. VAE and generative upscalers need this on; plain interpolation keeps its own noise and is better with it off.")])

    @classmethod
    def execute(cls, pipe=None, seed=0, steps=10, cfg=1.0, sampler_name="euler", scheduler="simple", denoise=1.0,
                refine_denoise=0.25, refine_steps=4, use_nag=False, nag_phi=4.0, nag_tau=2.5, nag_alpha=0.25, model=None,
                easycache=False, easycache_threshold=0.2, second_stage=False,
                refine_sampler=None, refine_scheduler=None, refine_cfg=0.0, refine_seed_mode="+1", refine_seed=0,
                refine_mode="re-noise", refine_noise_correct=True, stage2_start=50.0):
        pipe = image_pipe(ensure_pipe(pipe, model=model))
        if use_nag and (pipe["family"] != "krea2" or cfg != 1.0):
            raise ValueError("Krea NAG requires family krea2 and CFG 1.")
        settings = {"seed": seed, "steps": steps, "cfg": cfg, "sampler_name": sampler_name, "scheduler": scheduler,
                        "denoise": denoise, "refine_denoise": refine_denoise, "refine_steps": refine_steps,
                        "use_nag": use_nag, "nag_phi": nag_phi, "nag_tau": nag_tau, "nag_alpha": nag_alpha,
                        "easycache": easycache, "easycache_threshold": easycache_threshold, "second_stage": second_stage,
                        "refine_sampler": refine_sampler or SAME, "refine_scheduler": refine_scheduler or SAME, "refine_cfg": refine_cfg or 0.0,
                        "refine_seed_mode": refine_seed_mode or "+1", "refine_seed": int(refine_seed),
                        "refine_mode": refine_mode or "re-noise",
                        "refine_noise_correct": refine_noise_correct,
                        "stage2_start": float(stage2_start)}

        settings.pop("refine_seed_used", None)
        return io.NodeOutput(evolve(pipe, section="sampling", settings=settings, invalidate=("images",)))


SAME = "same as first pass"


def pick(sampling, name, first, fallback):
    """The second stage's own choice, or the first pass's when it says the same."""
    value = sampling.get(name)
    return sampling.get(first, fallback) if value in (None, SAME) else value


def refine_seed(sampling):
    """The second pass's seed, from its own mode instead of the first pass's +1."""
    first = int(sampling.get("seed", 0))
    mode = sampling.get("refine_seed_mode") or "+1"
    if mode == "same":
        return first
    if mode == "+1":
        return (first + 1) % 2**64
    if mode == "-1":
        return (first - 1) % 2**64
    if mode == "fixed":
        return int(sampling.get("refine_seed", 0)) % 2**64
    import secrets
    # as large as the page can hold exactly, so "Fix all" repeats it
    return secrets.randbits(53)


def refine(pipe, latent, prompt=None):
    """Second pass: denoise the enlarged latent at the refine strength with the refine sampler settings."""
    sampling = pipe["settings"].get("sampling")
    if not sampling:
        raise ValueError("The second pass needs the Sampling Settings stage before Refine.")
    positive, negative = require(pipe, "positive", "negative")
    model = pipe["artifacts"].get("refine_model") or second_pass_model(pipe)
    if pipe["family"] == "krea2" and (pipe["artifacts"].get("krea_source_latents") or sampling.get("use_nag")):
        model = patch_model(model, pipe["artifacts"]["negative"], pipe["artifacts"].get("krea_source_latents", []),
                            {**pipe["settings"].get("krea_edit", {}), "masks": pipe["artifacts"].get("krea_masks")}, sampling)
    first_pass = pipe["artifacts"].get("first_pass_latent", latent)
    # a random refine seed is drawn once per pipe, not on every retry of this call
    if "refine_seed_used" not in sampling:
        sampling = {**sampling, "refine_seed_used": refine_seed(sampling)}
    if (sampling.get("refine_mode") or "re-noise") == "two stage":
        # The first pass finished fully at the base size, so the upscaled latent is a
        # clean estimate. Stage 2 restarts from fresh noise at a sigma of its own
        # schedule, handed to the sampler the same way the standalone Two-Stage
        # Sampler does it: noise at sigmas[0], no manual latent pre-noising.
        import comfy.samplers as _samplers
        # `refine_steps` counts the steps actually run; starting part way into the
        # schedule (stage2_start) needs a longer schedule to still deliver them.
        steps_run = max(1, int(sampling.get("refine_steps", 4)))
        start_percent = min(max(float(sampling.get("stage2_start", 50.0)), 1.0), 99.0)
        total = max(steps_run, math.ceil(steps_run * 100.0 / (100.0 - start_percent)))
        index = total - steps_run
        sigmas = _samplers.calculate_sigmas(model.get_model_object("model_sampling"),
                                           pick(sampling, "refine_scheduler", "scheduler", "simple"), total)[index:].clone()
        say(f"two stage: stage 2 starts at sigma {float(sigmas[0]):.4f} (step {index}/{total}, "
              f"{len(sigmas) - 1} steps of refine_steps {steps_run}) with the "
              f"{'refine model' if pipe['artifacts'].get('refine_model') else 'same model'}.")
        def _run_stage2():
            samples_in = latent["samples"]
            inner = live.step_callback(model, len(sigmas) - 1, prompt)
            def callback(step, x0, x, total, inner=inner):
                inner(step, x0, x, total)
                try:
                    live.push_latent(x0, model.model.latent_format, quality=int(pipe["settings"].get("preview", {}).get("preview_quality", 85)))
                except Exception:
                    pass
            out = comfy.sample.sample(model, comfy.sample.prepare_noise(samples_in, sampling["refine_seed_used"], latent.get("batch_index")),
                                       len(sigmas) - 1, sampling.get("refine_cfg") or sampling.get("cfg", 1.0),
                                       pick(sampling, "refine_sampler", "sampler_name", "euler"),
                                       pick(sampling, "refine_scheduler", "scheduler", "simple"),
                                       positive, negative, samples_in, denoise=1.0, disable_noise=False,
                                       sigmas=sigmas.to(comfy.model_management.get_torch_device()),
                                       callback=callback, disable_pbar=not comfy.utils.PROGRESS_BAR_ENABLED,
                                       seed=sampling["refine_seed_used"])
            say(f"two stage: stage 2 in {tuple(samples_in.shape)} out {tuple(out.shape)} type {type(out).__name__}")
            result = latent.copy()
            result.pop("downscale_ratio_spacial", None)
            result.pop("downscale_ratio_temporal", None)
            result["samples"] = out
            return result
        latent = retry_unloaded("refining", _run_stage2)
    elif (sampling.get("refine_mode") or "re-noise") == "continue schedule":
        # The first pass stopped at `steps` of a steps + refine_steps schedule. The
        # upscaled latent is not a real x_t of that schedule: interpolation leaves
        # shrunken noise, VAE and generative upscalers return a clean estimate. With
        # noise correction the enlarged latent counts as the clean part and fresh
        # noise scaled to the split sigma makes it a true x_t again.
        first = int(sampling.get("steps", 10))
        total = first + int(sampling.get("refine_steps", 4))
        if sampling.get("refine_noise_correct", True):
            import torch as _torch
            import comfy.samplers as _samplers
            model_sampling = model.get_model_object("model_sampling")
            sigmas = _samplers.calculate_sigmas(model_sampling,
                                               pick(sampling, "refine_scheduler", "scheduler", "simple"), total)
            sigma_t = float(sigmas[first])
            generator = _torch.Generator(device="cpu").manual_seed(int(sampling["refine_seed_used"]) % 2**63 + 1)
            noise = _torch.randn(latent["samples"].shape, generator=generator, dtype=_torch.float32)
            latent = dict(latent, samples=(latent["samples"].float() + sigma_t * noise.to(latent["samples"].device)).to(latent["samples"].dtype))
            say(f"refine: noise corrected to sigma {sigma_t:.4f} at step {first}/{total}.")
        latent = retry_unloaded("refining", lambda: nodes.common_ksampler(model, sampling["refine_seed_used"], total,
                                       sampling.get("refine_cfg") or sampling.get("cfg", 1.0), pick(sampling, "refine_sampler", "sampler_name", "euler"),
                                       pick(sampling, "refine_scheduler", "scheduler", "simple"), positive, negative, latent,
                                       start_step=first, disable_noise=True, force_full_denoise=True)[0])
    else:
        latent = retry_unloaded("refining", lambda: nodes.common_ksampler(model, sampling["refine_seed_used"], sampling.get("refine_steps", 4),
                                       sampling.get("refine_cfg") or sampling.get("cfg", 1.0), pick(sampling, "refine_sampler", "sampler_name", "euler"),
                                       pick(sampling, "refine_scheduler", "scheduler", "simple"), positive, negative, latent,
                                       denoise=sampling.get("refine_denoise", 0.25))[0])
    return evolve(pipe, section="sampling", settings={**pipe["settings"].get("sampling", {}), "refine_seed_used": sampling["refine_seed_used"]},
                  artifacts={"latent": latent, "first_pass_latent": first_pass}, invalidate=("images",))


class ImageEncode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("ENCODE", "Encode Image Prompt", [Pipe.Input("pipe", optional=True),
            io.Model.Input("model", optional=True), io.Combo.Input("task", options=["t2i", "edit"]),
            io.String.Input("text", optional=True, force_input=True, tooltip="Prompt text when no prompt stage is chained."),
            io.Int.Input("clip_skip", default=-1, min=-24, max=-1, step=1,
                         tooltip="Encoder layer stop: -1 uses the last layer, -2 skips one, -3 two. Older anime checkpoints are trained with -2."),
            io.Clip.Input("clip", optional=True), io.Vae.Input("vae", optional=True),
            io.Latent.Input("latent", optional=True), io.Boolean.Input("pipe_format", default=True, tooltip="On: take the size from the Image & Image & Video Size node when one is chained."),
            io.Int.Input("width", default=1024, min=16, max=nodes.MAX_RESOLUTION, step=16),
            io.Int.Input("height", default=1024, min=16, max=nodes.MAX_RESOLUTION, step=16),
            io.Int.Input("batch_size", default=1, min=1, max=4096),
            io.Combo.Input("moss_edit_format", options=list(nodes_moss_image.EDIT_FORMATS), default=MOSS_EDIT_FORMAT, optional=True,
                           tooltip="MOSS Image only: the layout the edit LoRA was trained with. Moss-Image-Edit is the stock edit LoRA; "
                                   "the ai-toolkit layouts are what the MOSS-Image-Edit-HQ LoRAs (armV3, armV5) were trained in.")],
            [Pipe.Output("pipe"), io.Conditioning.Output("positive"), io.Conditioning.Output("negative"), io.Latent.Output("latent")])

    @classmethod
    def execute(cls, pipe=None, task="t2i", clip=None, vae=None, latent=None, model=None, text=None,
                pipe_format=True, width=1024, height=1024, batch_size=1, clip_skip=-1, moss_edit_format=MOSS_EDIT_FORMAT):
        pipe = image_pipe(ensure_pipe(pipe, model=model))
        if pipe["family"] == "image" and model is not None:
            # a chain that starts at Load Image carries a neutral pipe; Encode owns the family branch
            pipe = {**pipe, "family": family_of_model(model)}
        pipe = take(pipe, model=model, clip=clip, vae=vae, latent=latent)
        if text and not pipe["artifacts"].get("text"):
            pipe = evolve(pipe, artifacts={"text": text})
            if not pipe["settings"].get("prompt"):
                pipe = evolve(pipe, section="prompt", settings={"source": "raw", "text": text, "negative": ""})
        require(pipe, "model", "clip", "vae")
        require(pipe, "text")
        prompt = pipe["settings"].get("prompt", {})
        writer = pipe["artifacts"].get("writer", {})
        # "unchecked" is a written prompt that failed a lint, which the writer keeps anyway
        if prompt.get("source") != "raw" and writer.get("status") not in ("valid", "unchecked"):
            raise ValueError("Run the prompt writer successfully before encoding enhanced text.")
        positive, negative = pipe["artifacts"]["text"], prompt.get("negative", "")
        if task == "edit" and pipe["family"] == "krea2" and pipe["settings"].get("character") and not pipe["artifacts"].get("krea_references"):
            pipe = prepare_character(pipe)
        artifacts = pipe["artifacts"]
        clip = artifacts["clip"]
        if clip_skip != -1:
            clip = nodes.CLIPSetLastLayer().set_last_layer(clip, clip_skip)[0]
        refs = artifacts.get("krea_references", [])
        allowance = picture_allowance(pipe)
        if allowance:
            refs = refs[:allowance]
        if task == "edit" and pipe["family"] == "krea2":
            if not refs:
                raise ValueError(
                    "Krea edit encoding needs Krea Edit Settings first. Its pipe input and output must be on the same line as "
                    "Encode Image Prompt (Image Sampling Settings -> Krea Edit Settings -> Encode Image Prompt); a disconnected Krea Edit Settings means its placement, "
                    "boost and mask settings would be ignored, so the run stops here instead.")
            seen = artifacts["krea_text_references"][:allowance] if allowance else artifacts["krea_text_references"]
            pos, neg = (encode_grounded(clip, text, seen, pipe["settings"]["krea_edit"]["grounding_px"]) for text in (positive, negative))
        elif task == "edit" and edit_adapters.family_of(artifacts.get("edit_lora")):
            pictures = artifacts.get("reference_images") or [value for value in (artifacts.get("source_image"),) if value is not None]
            if not pictures:
                raise ValueError("This edit needs a picture: chain a Load Image node ahead of Encode.")
            pipe = evolve(pipe, artifacts={"model": edit_adapters.put_on(pipe["family"], artifacts["model"], clip, artifacts["vae"], artifacts["edit_lora"], pictures,
                                                                        artifacts.get("reference_masks") or (), cfg=float(pipe["settings"].get("sampling", {}).get("cfg", 1)),
                                                                        look=pipe["settings"].get("character", {}).get("look", "same as the avatar") == "same as the avatar")})
            pos, neg = (clip.encode_from_tokens_scheduled(clip.tokenize(text)) for text in (positive, negative))
        elif task == "edit" and pipe["family"] == "moss_image":
            pictures = artifacts.get("reference_images") or [value for value in (artifacts.get("source_image"),) if value is not None]
            if not pictures:
                raise ValueError("MOSS Image editing needs a picture: chain a Load Image node ahead of Encode.")
            size = (pipe["settings"].get("format") if pipe_format else None) or {"width": width, "height": height}
            # the edit LoRA was trained with the edited picture at the generation size; the others keep their own shape at the same area,
            # and so does a character who goes into a new picture: stretched to another shape the face is another face
            edited = 0 if edit_mode(pipe) == "person into scene" else 1
            # pixel tensors are (B, H, W, C); common_upscale works channel-first on latents
            images = {}
            for index, picture in enumerate(pictures, 1):
                width, height = size["width"], size["height"]
                if index > edited:
                    scale = math.sqrt(width * height / (picture.shape[1] * picture.shape[2]))
                    width, height = (max(16, round(side * scale / 16) * 16) for side in (picture.shape[2], picture.shape[1]))
                images[f"image_{index}"] = comfy.utils.common_upscale(picture.movedim(-1, 1), width, height, "lanczos", "disabled").movedim(1, -1)
            pos = nodes_moss_image.TextEncodeMOSSImageEdit.execute(clip, positive, moss_edit_format, images, artifacts["vae"]).args[0]
            neg = nodes_moss_image.TextEncodeMOSSImageEdit.execute(clip, negative, moss_edit_format, images, artifacts["vae"]).args[0]
        elif pipe["family"] == "minimax_image":
            pictures = artifacts.get("reference_images") or [value for value in (artifacts.get("source_image"),) if value is not None]
            allowance = picture_allowance(pipe)
            if allowance:
                pictures = pictures[:allowance]
            if task == "edit" and not pictures:
                raise ValueError("MiniMax H3 Image editing needs a picture: chain a Load Image node ahead of Encode.")
            size = (pipe["settings"].get("format") if pipe_format else None) or {"width": width, "height": height}
            encoded = nodes_minimax_h3.MiniMaxH3ImageConditioning.execute(
                clip, positive, size["width"], size["height"], artifacts["vae"],
                {f"image_{index}": picture for index, picture in enumerate(pictures, 1)} if task == "edit" else None).args
            pos = encoded[0]
            neg = clip.encode_from_tokens_scheduled(clip.tokenize(negative)) if negative else nodes.ConditioningZeroOut().zero_out(pos)[0]
            if latent is None:
                latent = encoded[1]
        elif task == "edit":
            raise ValueError("This edit needs an edit LoRA: set edit_lora on Model to auto.")
        else:
            if refs:
                raise ValueError("A prepared Krea edit pipe requires task=edit; branch before Krea Edit Settings for T2I.")
            pos, neg = (clip.encode_from_tokens_scheduled(clip.tokenize(text)) for text in (positive, negative))
        if latent is None:
            fmt = pipe["settings"].get("format") if pipe_format else None
            fmt = fmt or {"width": width, "height": height, "batch_size": batch_size}
            lf = artifacts["model"].model.latent_format
            ratio = lf.spacial_downscale_ratio
            shape = [fmt["batch_size"], lf.latent_channels, fmt["height"] // ratio, fmt["width"] // ratio]
            latent = {"samples": torch.zeros(shape, device=comfy.model_management.intermediate_device(),
                                             dtype=comfy.model_management.intermediate_dtype()), "downscale_ratio_spacial": ratio}
        out = evolve(pipe, artifacts={"positive": pos, "negative": neg, "latent": latent}, invalidate=("images",))
        return io.NodeOutput(out, pos, neg, latent)


class ImageSample(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("SAMPLE", "Generate Image", [Pipe.Input("pipe", optional=True),
            io.Conditioning.Input("positive", optional=True), io.Conditioning.Input("negative", optional=True),
            io.Latent.Input("latent", optional=True, tooltip="Override only; the pipe's latent is used when this is empty. "
                                                           "Steps, cfg, sampler, scheduler, denoise and seed come from Sampling Settings."),
            io.Model.Input("model", optional=True)],
            [Pipe.Output("pipe"), io.Latent.Output("latent")], hidden=[io.Hidden.prompt])

    @classmethod
    def execute(cls, pipe=None, positive=None, negative=None, latent=None, model=None):
        pipe = image_pipe(ensure_pipe(pipe, model=model))
        pipe = take(pipe, model=model, positive=positive, negative=negative, latent=latent)
        if not pipe["settings"].get("sampling"):
            raise ValueError("Sample needs Sampling Settings on the pipe: connect one before it.")
        require(pipe, "model", "positive", "negative", "latent")
        a = pipe["artifacts"]
        s = pipe["settings"]["sampling"]
        model = a["model"]
        # before the Krea patch, so the cache wraps it; a model that arrives with its own EasyCache keeps that one
        if s.get("easycache") and "easycache" not in model.model_options["transformer_options"]:
            model = EasyCacheNode.execute(model, s.get("easycache_threshold", 0.2), 0.15, 0.95, False).args[0]
        if pipe["family"] == "krea2" and (a.get("krea_source_latents") or s.get("use_nag")):
            model = patch_model(model, a["negative"], a.get("krea_source_latents", []),
                                {**pipe["settings"].get("krea_edit", {}), "masks": a.get("krea_masks")}, s)
        total = int(s["steps"])
        continuing = bool(s.get("second_stage")) and (s.get("refine_mode") or "re-noise") == "continue schedule"
        if continuing:
            # the schedule spans both passes, so the first pass is a full-strength
            # run that only stops early: refine_denoise does not apply here
            total += int(s.get("refine_steps", 4))
            s = {**s, "denoise": 1.0}
        def sample():
            """The same sampling common_ksampler runs, with the live preview callback attached to it."""
            latent_image = comfy.sample.fix_empty_latent_channels(model, a["latent"]["samples"],
                                                                  a["latent"].get("downscale_ratio_spacial"),
                                                                  a["latent"].get("downscale_ratio_temporal"))
            noise = comfy.sample.prepare_noise(latent_image, s["seed"], a["latent"].get("batch_index"))
            callback = live.step_callback(model, total, cls.hidden.prompt if cls.hidden else None)
            quality = int((pipe["settings"].get("preview") or {}).get("preview_quality", 85))
            def preview(step, x0, x, steps, inner=callback):
                inner(step, x0, x, steps)
                try:
                    factors = getattr(model.model.latent_format, "latent_rgb_factors", None)
                    if factors is not None:
                        # a still image lives at dim 2 of a single frame, the same shape the colour table expects
                        live.push_latent(x0, model.model.latent_format, frames=1, quality=quality)
                    else:
                        # Krea and other latents without a colour table: decode through the workflow VAE
                        live.push_decoded(x0, a.get("vae"), quality=quality)
                except Exception:
                    pass
            samples = comfy.sample.sample(model, noise, total, s["cfg"], s["sampler_name"], s["scheduler"],
                                          a["positive"], a["negative"], latent_image, denoise=s["denoise"],
                                          last_step=int(s["steps"]) if continuing else None,
                                          noise_mask=a["latent"].get("noise_mask"), callback=preview,
                                          disable_pbar=not comfy.utils.PROGRESS_BAR_ENABLED, seed=s["seed"])
            out = a["latent"].copy()
            out.pop("downscale_ratio_spacial", None)
            out.pop("downscale_ratio_temporal", None)
            out["samples"] = samples
            return out
        latent = retry_unloaded("sampling", sample)
        return io.NodeOutput(evolve(pipe, artifacts={"latent": latent}, invalidate=("images", "first_pass_latent")), latent)


class ImageDecode(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("DECODE", "Decode Image", [Pipe.Input("pipe", optional=True), io.Vae.Input("vae", optional=True),
            io.Latent.Input("latent", optional=True),
            io.Float.Input("output_scale", default=1.0, min=0.25, max=1.0, step=0.05, optional=True, display_name="resize after decode",
                           tooltip="Shrinks the decoded picture with lanczos; 1 keeps its size. 0.5 after a large render keeps its detail in a quarter of the pixels, "
                                   "which hides the soft fine detail of MiniMax H3 Image.")],
            [Pipe.Output("pipe"), io.Image.Output("images")])

    @classmethod
    def execute(cls, pipe=None, vae=None, latent=None, output_scale=1.0):
        pipe = take(image_pipe(ensure_pipe(pipe)), vae=vae, latent=latent)
        require(pipe, "vae", "latent")
        images = nodes.VAEDecode().decode(pipe["artifacts"]["vae"], pipe["artifacts"]["latent"])[0]
        if output_scale < 1.0:
            height, width = (round(side * output_scale) for side in images.shape[1:3])
            images = comfy.utils.common_upscale(images.movedim(-1, 1), width, height, "lanczos", "disabled").movedim(1, -1)
        return io.NodeOutput(evolve(pipe, artifacts={"images": images}), images)


class ImageSave(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("SAVE", "Save Image", [Pipe.Input("pipe", optional=True), io.Image.Input("images", optional=True),
                      io.String.Input("filename_prefix", default=f"{SAVE_FOLDER}/%mode%_%seed%",
                                      tooltip="Prefix for the saved file. Tokens expand per run: %date:yyyy-MM-dd%, %date:yyyy-MM-dd_HH-mm-ss%, %date:yyyy%, %date:MM%, %date:dd%, plus %family_name%, %family%, %model%, %mode%, %source%, %category%, %action% and %seed% from the run."),
                      io.Boolean.Input("save", default=True, optional=True, label_on="save file", label_off="preview only", tooltip="Off: preview only. The file goes to ComfyUI's temp folder, which is emptied when ComfyUI starts, and nothing is saved to output.")],
                      outputs=[Pipe.Output("pipe"), io.Image.Output("images")],
                      output=True, hidden=[io.Hidden.prompt, io.Hidden.extra_pnginfo])

    @classmethod
    def execute(cls, pipe=None, images=None, filename_prefix=f"{SAVE_FOLDER}/%mode%_%seed%", save=True):
        pipe = take(image_pipe(ensure_pipe(pipe)), images=images)
        images = require(pipe, "images")
        a = pipe["artifacts"]
        hidden = getattr(cls, "hidden", None)
        saver = nodes.SaveImage() if save else nodes.PreviewImage()
        saved = saver.save_images(images, expand_tokens(filename_prefix, pipe), prompt=getattr(hidden, "prompt", None),
                                  extra_pnginfo=getattr(hidden, "extra_pnginfo", None))["ui"]["images"]
        views = {"final": dict(saved[0], kind="image")}
        # the first pass for the Result Preview node to compare, decoded only when a second stage made something to compare it with
        if pipe["settings"].get("sampling", {}).get("second_stage") and a.get("vae") is not None and a.get("first_pass_latent") is not None:
            first = nodes.VAEDecode().decode(a["vae"], a["first_pass_latent"])[0][:1]
            if first.shape[1:3] != images.shape[1:3]:
                first = comfy.utils.common_upscale(first.movedim(-1, 1), images.shape[2], images.shape[1], "bicubic", "disabled").movedim(1, -1)
            views["first pass"] = dict(nodes.PreviewImage().save_images(first, "SamuraiForgeCompare")["ui"]["images"][0], kind="image")
        pipe = evolve(pipe, artifacts={"views": {**a.get("views", {}), **views}})
        # the saved images always reach ComfyUI, so the queue, job history and assets list them
        return io.NodeOutput(pipe, images, ui={"images": saved})


NODE_CLASS_MAPPINGS = {"SAMURAI_V2_IMAGE_" + key: node for key, node in (
    ("MODEL", ImageModel), ("FORMAT", ImageFormat), ("SAMPLING_SETTINGS", ImageSamplingSettings),
    ("ENCODE", ImageEncode), ("SAMPLE", ImageSample), ("DECODE", ImageDecode), ("SAVE", ImageSave))}
NODE_DISPLAY_NAME_MAPPINGS = {key: node.define_schema().display_name for key, node in NODE_CLASS_MAPPINGS.items()}

"""V2 execution state. Configuration is copied; model/tensor artifacts are shared."""
from copy import deepcopy

from comfy_api.latest import io
from ..console import say

PIPE = "SAMURAI_V2_PIPE"
VERSION = 2

FAMILIES = {"IMAGE": "Image", "H3": "MiniMax H3", "KREA": "Krea 2", "ACE": "ACE-Step",
            "PROMPT": "Prompts", "SHARED": "Shared", "MEDIA": "Media", "MUSIC": "Music", "PERFORMANCE": "Performance", "MASK": "Mask"}


NODE_DESCRIPTIONS = {
    "SAMURAI_V2_FRAME_INTERPOLATE": "Interpolates frames to a higher frame rate, optionally with a frame-interpolation model.",
    "SAMURAI_V2_H3_CONTINUITY": "Controls how parts carry over: frames, transition, overlap, levels and memory frames.",
    "SAMURAI_V2_H3_DECODE": "Decodes H3 latents to frames and audio, with tiling and device controls.",
    "SAMURAI_V2_H3_ENCODE": "Encodes the H3 prompt and reference conditioning into the video latent.",
    "SAMURAI_V2_H3_FIRST_PASS_PREVIEW": "Optionally decodes and saves the first pass before the refine pass.",
    "SAMURAI_V2_H3_JOIN": "Joins the previous clip with the new one using overlap and transition settings.",
    "SAMURAI_V2_H3_LATENT_UPSCALE": "Applies the chosen H3 latent upscale to the first-pass latent.",
    "SAMURAI_V2_H3_MODEL": "Loads the MiniMax H3 video model with its clip, video VAE, audio VAE and decode VAE.",
    "SAMURAI_V2_H3_PARTS": "Turns a story into a plan of parts, each with its own prompt and seed policy.",
    "SAMURAI_V2_H3_PREVIEW_SAVE": "Encodes and saves the video, with codec, quality, grain, ping-pong and preview controls.",
    "SAMURAI_V2_H3_PROMPT": "Builds the prompt for MiniMax H3 video from idea, subjects, camera, sound and style.",
    "SAMURAI_V2_H3_PROMPT_WRITER": "Writes or rewrites the H3 video prompt locally or through an external API.",
    "SAMURAI_V2_H3_REFERENCES": "Selects the H3 input mode and reference images/video/audio for the generation.",
    "SAMURAI_V2_H3_REFINE": "Runs the H3 refine pass that sharpens the upscaled latent.",
    "SAMURAI_V2_H3_SAMPLE": "Runs the first denoising pass for a MiniMax H3 clip.",
    "SAMURAI_V2_H3_SAMPLING_SETTINGS": "Collects the H3 sampling settings, including the first-pass/refine split and sigma start.",
    "SAMURAI_V2_H3_SEQUENCE": "Runs the planned parts in order and joins them into one video with a run report.",
    "SAMURAI_V2_H3_SOURCE_CLIP": "Passes the source clip (frames and audio) through for continue/reference jobs.",
    "SAMURAI_V2_H3_UPSCALE_SETTINGS": "Chooses the H3 second-pass upscale model and size (percent or megapixels).",
    "SAMURAI_V2_PREVIEW": "The workflow's viewer: live sampling, then the saved passes with a wipe to compare them.",
    "SAMURAI_V2_IMAGE_COMPOSITE": "Composites a source image onto a destination through a mask.",
    "SAMURAI_V2_IMAGE_DECODE": "Decodes the latent to images with the workflow VAE.",
    "SAMURAI_V2_IMAGE_ENCODE": "Encodes prompt text and reference images into positive/negative conditioning and the latent.",
    "SAMURAI_V2_IMAGE_FORMAT": "Chooses the latent size from a preset, aspect and megapixels and makes the empty latent.",
    "SAMURAI_V2_IMAGE_LATENT_UPSCALE": "Upscales an image latent before decoding, by scale, percent or target megapixels.",
    "SAMURAI_V2_IMAGE_MODEL": "Loads the image model family (Krea 2, MOSS, MiniMax image) and its clip/VAE, with dtype and optimization controls.",
    "SAMURAI_V2_IMAGE_PROMPT": "Builds the prompt for image workflows from idea, subjects, camera, style and optional references.",
    "SAMURAI_V2_IMAGE_PROMPT_WRITER": "Writes or rewrites the image prompt locally or through an external API, with preset, sampling and retry controls.",
    "SAMURAI_V2_IMAGE_REFINE": "Runs a second-pass refine on the latent with a refine model for more detail.",
    "SAMURAI_V2_IMAGE_SAMPLE": "Runs the sampler on the conditioning and latent to produce the image latent.",
    "SAMURAI_V2_IMAGE_SAMPLING_SETTINGS": "Collects the sampling settings for the image pipeline: seed, steps, cfg, sampler, refine stage and caches.",
    "SAMURAI_V2_IMAGE_SAVE": "Saves images with a filename prefix and optional metadata.",
    "SAMURAI_V2_IMAGE_SCALE": "Resizes an image by width/height or megapixels, with optional crop.",
    "SAMURAI_V2_KREA_EDIT_PREPARE": "Prepares Krea 2 edit inputs: grounding crop, fit mode, reference boost and masks.",
    "SAMURAI_V2_LOAD_AUDIO": "Loads a reference audio file and passes it on the pipe for video sound.",
    "SAMURAI_V2_LOAD_IMAGE": "Loads a reference image from the input folder, with an optional role/description and SAM3 focus masking.",
    "SAMURAI_V2_LOAD_VIDEO": "Loads a reference video as frames plus its audio, with start/duration trim.",
    "SAMURAI_V2_LORA_STACK": "Loads a stack of LoRAs onto the model/clip from the pipe, with per-LoRA strength, per-layer targeting and optional rank limits.",
    "SAMURAI_V2_MASK_PREPARE": "Prepares a mask: invert, grow, feather.",
    "SAMURAI_V2_MUSIC_MODEL": "Loads a song model (ACE Music Flash, ACE-Step 1.5, HeartMuLa, MiniMax Music 3 or YuE2) with all its files, and picks the model that writes the songs.",
    "SAMURAI_V2_MUSIC_SAVE": "Plays the song and saves it as mp3, flac or opus, with its style and lyrics beside it.",
    "SAMURAI_V2_PERFORMANCE": "Applies the performance patch stack to a model: attention backend, FFN chunking, sparse attention and SLG layers.",
    "SAMURAI_V2_PROMPT_INSPECT": "Prints the prompt text travelling on the pipe and reports its length and structure.",
    "SAMURAI_V2_PROMPT_LIBRARY": "Stores named prompts in a local library and returns the chosen one on the pipe.",
    "SAMURAI_V2_RUN_INSPECT": "Reports the prompt, LoRAs and settings of the run, and keeps the whole workflow as a version for the sidebar.",
    "SAMURAI_V2_SAVE_METADATA": "Writes the run settings and prompt text to a JSON file next to the output.",
    "SAMURAI_V2_SHOW_TEXT": "Passes the pipe through and prints its text so you can read a prompt or report inside the graph.",
    "SAMURAI_V2_SINGLE_LORA": "Loads one LoRA with separate model and clip strengths, optional MLP-only and max-rank handling.",
    "SAMURAI_V2_WRITER_MODEL": "Loads the local text model used by the prompt writers; the writer nodes now embed this choice.",
}


def _display_name(title, label):
    """What the node does first, then its family when the title does not name it: a narrow list cuts the end off."""
    plain = label in ("Shared", "Performance", "Prompts") or set(label.split()) & set(title.split())
    return title if plain else f"{title} · {label}"


def schema(family, key, title, inputs, outputs=None, output=False, **extra):
    """One node schema shape: keyed id, consistent display name and category."""
    label = FAMILIES.get(family, "Shared")
    node_id = "_".join(part for part in ("SAMURAI_V2", family, key) if part)
    return io.Schema(node_id=node_id, display_name=_display_name(title, label),
                     category=f"🔮 Samurai Forge/{label}", inputs=inputs, search_aliases=["SamuraiForge", f"Samurai Forge V2 {label} {title}"],
                     outputs=outputs or [io.Custom(PIPE).Output()], is_output_node=output,
                     description=extra.pop("description", NODE_DESCRIPTIONS.get(node_id, "")), **extra)


def new_pipe(family):
    return {"schema_version": VERSION, "family": family, "settings": {}, "artifacts": {}, "history": []}


def validate(pipe):
    if not isinstance(pipe, dict) or pipe.get("schema_version") != VERSION:
        raise ValueError("Connect a Samurai Forge V2 pipe; legacy pipes use a different contract.")
    for key, kind in (("family", str), ("settings", dict), ("artifacts", dict), ("history", list)):
        if not isinstance(pipe.get(key), kind):
            raise ValueError(f"Invalid V2 pipe field: {key}.")
    return pipe


def evolve(pipe, section=None, settings=None, artifacts=None, invalidate=()):
    validate(pipe)
    result = {**pipe, "settings": deepcopy(pipe["settings"]), "artifacts": dict(pipe["artifacts"]), "history": list(pipe["history"])}
    if settings is not None:
        if not section:
            raise ValueError("A settings update needs its owning section.")
        result["settings"][section] = deepcopy(settings)
    for name in invalidate:
        result["artifacts"].pop(name, None)
    if artifacts:
        result["artifacts"].update(artifacts)
    if section:
        result["history"].append(section)
    return result


_FAMILY_BY_MODEL = {"Krea2": "krea2", "MOSSImage": "moss_image", "Anima": "anima", "MiniMaxH3Image": "minimax_image",
                    "ACEStep15": "ace_step", "AceMusicFlash": "ace_flash", "YuE2": "yue2", "MiniMaxMusic3": "minimax_music",
                    "MiniMaxH3": "minimax_h3", "MiniMaxH3VideoVAE": "minimax_h3"}


def family_of_model(model):
    config = getattr(getattr(model, "model", None), "model_config", None)
    family = _FAMILY_BY_MODEL.get(type(config).__name__)
    if family is None:
        raise ValueError(f"Unsupported model family: {type(config).__name__}")
    return family


def ensure_pipe(pipe, family=None, model=None):
    """Standalone nodes start their own pipe; a connected pipe always wins.

    Nodes that do not care about the family pass none and get a neutral one; nodes that do
    pass the family or the model.
    """
    if pipe is not None:
        return validate(pipe)
    family = family or (family_of_model(model) if model is not None else "image")
    return new_pipe(family)


def section(pipe, name, values):
    """Store widget-provided settings, skipping the ones left at None."""
    return {key: value for key, value in values.items() if value is not None} if name else values


def take(pipe, **artifacts):
    """Merge real socket artifacts into the pipe; unconnected sockets arrive as None."""
    provided = {name: value for name, value in artifacts.items() if value is not None}
    return evolve(pipe, artifacts=provided) if provided else pipe


def patch_models(pipe, patch):
    """Artifacts for `patch` applied to the pipe's model, and to the LoRA stack's second-pass model when there is one:
    a patch made on the first model alone would leave the second pass without its own LoRAs."""
    model = require(pipe, "model")
    patched = patch(model)
    pair = pipe["artifacts"].get("second_pass")
    if pair and pair[0] is model:
        return {"model": patched, "second_pass": (patched, patch(pair[1]))}
    return {"model": patched}


def second_pass_model(pipe):
    """The model of the second pass: the LoRA stack's own second-pass model when it made one for the connected model."""
    model = require(pipe, "model")
    pair = pipe["artifacts"].get("second_pass")
    if not pair:
        return model
    if pair[0] is model:
        return pair[1]
    say("the model changed after the LoRA stack, so the second pass uses the same model as the first.", "warn")
    return model


def prompt_reset(pipe):
    """The writer's own output, dropped when its inputs change. Text the user typed is kept: it is not derived."""
    source = (pipe["settings"].get("prompt") or {}).get("source")
    return () if source == "raw" else ("text", "writer")


def require(pipe, *artifact_names):
    validate(pipe)
    missing = [name for name in artifact_names if pipe["artifacts"].get(name) is None]
    if missing:
        raise ValueError("Missing V2 artifacts: " + ", ".join(missing) + ". Connect the preceding preparation stage.")
    values = tuple(pipe["artifacts"][name] for name in artifact_names)
    return values[0] if len(values) == 1 else values


def metadata(pipe):
    """Only configuration belongs in JSON; artifacts can contain live models."""
    validate(pipe)
    return {"schema_version": VERSION, "family": pipe["family"], "settings": deepcopy(pipe["settings"]), "history": list(pipe["history"])}


# which reference a mode uses: 1 = the source only, 2 = source plus a second picture, 0 = all that are connected
EDIT_REFS = {"off": 0, "in-place": 1, "add object": 1, "remove object": 1, "restyle": 1, "swap background": 2,
             "person into scene": 1, "two people": 2, "two references": 0, "combine references": 0, "character swap": 0, "place or prop": 0}


def edit_mode(pipe):
    """The edit job, as set on the Model node: it runs first, so every later stage reads the same value."""
    models = pipe["settings"].get("models") or {}
    return (models.get("edit_mode") or "off") if models.get("edit_model") else "off"


def picture_allowance(pipe):
    """How many pictures the chosen edit mode uses; 0 means every connected picture. Only Krea's edit LoRAs are bound to a number."""
    return EDIT_REFS.get(edit_mode(pipe), 0) if pipe["family"] == "krea2" else 0

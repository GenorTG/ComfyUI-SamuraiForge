"""Read-only metadata for phone clients (SamuraiForge Mobile).

Three gaps a client cannot close from /object_info alone:
  - widgets that only the web JS adds (they sit in `widgets_values` but not in /object_info),
  - the role of each node class (the template manifests' `roles`, by class instead of by node id),
  - a capability probe that tells "ComfyUI with Samurai Forge" from bare ComfyUI.
Every route is GET, returns pack metadata only, reads no user/input/output files and exposes no secrets.
"""
import json
from pathlib import Path

from aiohttp import web
from server import PromptServer

PACK_DIR = Path(__file__).resolve().parent.parent
API_LEVEL = 1
PREFIX = "/samuraiforge"
FEATURES = ("live", "live.mjpg", "live.webp", "live_prompt_id", "live_since", "browser", "templates", "roles", "widgets")
NO_STORE = {"Cache-Control": "no-store"}

# role per V2 class suffix
ROLES = {
    "IMAGE_MODEL": "model", "H3_MODEL": "model", "WRITER_MODEL": "writer_model",
    "LORA_STACK": "loras", "SINGLE_LORA": "edit_lora",
    "IMAGE_FORMAT": "format", "H3_FORMAT": "format",
    "IMAGE_PROMPT": "prompt", "H3_PROMPT": "prompt",
    "IMAGE_PROMPT_WRITER": "prompt_writer", "H3_PROMPT_WRITER": "prompt_writer",
    "PROMPT_INSPECT": "prompt_review", "RUN_INSPECT": "run_inspect",
    "IMAGE_ENCODE": "encode", "H3_ENCODE": "encode",
    "IMAGE_SAMPLING_SETTINGS": "sampling_first", "H3_SAMPLING_SETTINGS": "sampling_settings",
    "IMAGE_SAMPLE": "sample_first", "H3_SAMPLE": "sample_first",
    "IMAGE_REFINE": "sample_refine", "H3_REFINE": "sample_refine",
    "IMAGE_LATENT_UPSCALE": "latent_upscale", "H3_LATENT_UPSCALE": "latent_upscale", "H3_UPSCALE_SETTINGS": "upscale_settings",
    "IMAGE_DECODE": "decode", "H3_DECODE": "decode",
    "IMAGE_SAVE": "save_image", "H3_PREVIEW_SAVE": "save_video", "H3_FIRST_PASS_PREVIEW": "first_pass_preview",
    "PREVIEW": "compare", "IMAGE_RESULT": "compare",
    "PRESETS": "presets", "PERFORMANCE": "performance", "PREVIEW_SETTINGS": "preview", "H3_SPEEDUP": "speedup",
    "LOAD_IMAGE": "reference", "LOAD_VIDEO": "source_video", "LOAD_AUDIO": "audio",
    "H3_SOURCE_CLIP": "source_clip", "H3_REFERENCES": "references", "REFERENCES_MANAGER": "reference_board", "IMAGE_REFERENCES": "references",
    "KREA_EDIT_PREPARE": "edit_prepare", "SUBJECT_MASK": "subject_mask", "MASK_PREPARE": "edit_mask",
    "H3_CONTINUITY": "continuity", "H3_JOIN": "join_source", "H3_DIRECTOR": "director", "H3_PARTS": "director", "H3_SEQUENCE": "director",
    "FRAME_INTERPOLATE": "optional_rife", "VIDEO_CLEANUP": "optional_cleanup",
    "LOREBOOK": "lorebook", "PROMPT_WRITER_REFERENCE": "writer_reference",
}

SECTIONS = {
    "presets": "Presets", "model": "Model", "writer_model": "Model", "edit_lora": "Model", "loras": "LoRAs",
    "format": "Format", "prompt": "Prompt", "prompt_writer": "Prompt", "prompt_review": "Prompt", "lorebook": "Prompt",
    "writer_reference": "Prompt", "director": "Director", "sampling_first": "Sampling", "sampling_settings": "Sampling",
    "sample_first": "Sampling", "sample_refine": "Sampling", "save_image": "Output", "save_video": "Output",
    "compare": "Output", "run_inspect": "Output", "reference": "Inputs", "references": "Inputs", "reference_board": "Inputs",
    "source_video": "Inputs", "source_clip": "Inputs", "audio": "Inputs", "edit_prepare": "Inputs", "subject_mask": "Inputs",
    "edit_mask": "Inputs",
}

ORDER = ["presets", "model", "writer_model", "loras", "edit_lora", "reference", "references", "reference_board", "source_video",
         "source_clip", "audio", "edit_prepare", "subject_mask", "edit_mask", "format", "prompt", "prompt_writer", "prompt_review",
         "lorebook", "writer_reference", "director", "sampling_first", "sampling_settings", "sample_first", "sample_refine",
         "save_image", "save_video", "compare", "run_inspect"]

# widget name (as the web JS adds it) -> editor kind
JS_KINDS = {
    "lora_stack_editor": "lora_stack", "format_controls": "format", "prompt_controls": "prompt",
    "reference_file_selector": "reference_files", "reference_lanes": "reference_lanes", "part_cards": "parts",
    "director": "director", "preset_controls": "presets", "output_inspector": "inspector", "report_view": "report",
    "compare": "compare", "model_profiles": "model_profiles", "idea_advanced": "idea_advanced", "image_picker": "image_picker",
}
HIDDEN = {"control_after_generate", "control_filter_list", "upload"}


def _suffix(key):
    for prefix in ("SAMURAI_V2_",):
        if key.startswith(prefix):
            return key[len(prefix):]
    return None


def _version():
    try:
        for line in (PACK_DIR / "pyproject.toml").read_text(encoding="utf-8").splitlines():
            if line.startswith("version"):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


def _node_inputs(key):
    """Input names the server reports for a class (required + optional), or None when it cannot tell."""
    import nodes
    cls = nodes.NODE_CLASS_MAPPINGS.get(key)
    if cls is None:
        return None
    try:
        spec = cls.INPUT_TYPES()
    except Exception:
        return None
    return {name for group in ("required", "optional") for name in (spec.get(group) or {})}


def widgets_table():
    """Per class: the widget order the web JS saves in `widgets_values`, the JS-only names with their kind, hidden slots."""
    data = json.loads((PACK_DIR / "tools" / "frontend_widgets.json").read_text(encoding="utf-8"))
    out = {}
    for key, order in (data.get("widgets") or {}).items():
        known = _node_inputs(key)
        js_only = {}
        for name in order:
            if name in HIDDEN or (known is not None and name in known):
                continue
            if known is None and name not in JS_KINDS:
                continue
            js_only[name] = {"kind": JS_KINDS.get(name, "none"), "value": "json"}
        entry = {"order": order, "js_only": js_only, "hidden_slots": [name for name in order if name in HIDDEN]}
        out[key] = entry
        alias = key
        if alias != key:
            out.setdefault(alias, entry)
    return out


def roles_for(types):
    roles = {key: ROLES[s] for key in types if (s := _suffix(key)) in ROLES}
    return {"roles": roles, "section": SECTIONS, "order": ORDER}


routes = PromptServer.instance.routes


@routes.get(f"{PREFIX}/mobile/info")
async def info(request):
    return web.json_response({"pack": "Samurai Forge", "registry": "ComfyUI-PromptForge", "version": _version(), "api": API_LEVEL,
                              "route_prefix": PREFIX, "event_prefix": "samuraiforge.", "class_prefixes": ["SAMURAI_"],
                              "features": list(FEATURES)}, headers=NO_STORE)


@routes.get(f"{PREFIX}/mobile/widgets")
async def widgets(request):
    return web.json_response(widgets_table(), headers=NO_STORE)


@routes.get(f"{PREFIX}/mobile/roles")
async def roles(request):
    types = [t for t in (request.query.get("types") or "").split(",") if t]
    if not types:
        types = [f"SAMURAI_V2_{s}" for s in ROLES]
    return web.json_response(roles_for(types), headers=NO_STORE)

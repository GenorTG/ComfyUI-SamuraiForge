"""Sampler settings per checkpoint: shipped profiles from the creators' recommendations, plus your own named profiles.

presets/model_profiles.json is shipped. presets/model_profiles_user.json (gitignored) holds what you save from the
model node. A checkpoint can keep several named profiles; the selected one, yours or the shipped, is its default. Only sampler
fields are stored, so applying a profile never touches prompts, LoRAs or anything else in the workflow.

A checkpoint's turbo profiles sit beside the normal ones under "turbo", with their own default and the turbo LoRA in each, so
saving one side leaves the other alone. "turbo_default" turns turbo on when the checkpoint is picked. A shipped turbo profile
names its LoRA file; "turbo_files" are the other names the same file goes by.
"""
import json
import re
from pathlib import Path

from aiohttp import web
from server import PromptServer

import folder_paths

from .. import data_store

DIR = Path(__file__).resolve().parent.parent / "presets"
SHIPPED = DIR / "model_profiles.json"
USER = data_store.path("model_profiles_user.json")
LEGACY_USER = DIR / "model_profiles_user.json"
FIELDS = ("steps", "cfg", "sampler_name", "scheduler", "refine_steps", "refine_denoise", "refine_cfg", "refine_sampler", "refine_scheduler")
H3_FIELDS = ("shift_video", "shift_audio", "start_sigma")
TURBO_FIELDS = ("turbo_lora", "turbo_strength")
# stands in "selected" when the shipped profile is the default although there are saved ones
SHIPPED_PICK = "(shipped)"
QUANT = re.compile(r"\b(int8|convrot8?|row|wise|nvfp4|fp8|fp16|bf16|fp32)\b")


def key(model):
    """One name per checkpoint whatever its folder, loader tag or quantisation (int8 / convrot / fp8 ...)."""
    name = re.sub(r"^\[[^\]]+\]\s*", "", str(model)).replace("\\", "/").rsplit("/", 1)[-1].lower()
    name = re.sub(r"\.(safetensors|gguf|ckpt|pth)$", "", name)
    return " ".join(QUANT.sub(" ", re.sub(r"[^a-z0-9.]+", " ", name)).split())


def _read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _read_user():
    return data_store.read_json(USER, LEGACY_USER)


def _side(model, turbo):
    """What is stored for the checkpoint's normal or turbo profiles."""
    entry = _read_user().get(key(model)) or {}
    return entry.get("turbo") or {} if turbo else entry


def _user(model, turbo=False):
    entry = _side(model, turbo)
    profiles = dict(entry.get("profiles") or {})
    # old shape: one saved profile directly on the model key
    if "settings" in entry:
        profiles.setdefault("default", entry["settings"])
    return profiles


def shipped_profiles(model):
    """The shipped profiles of a checkpoint, its default first; "variants" are other ways to run it, such as without a second pass."""
    entry = _read(SHIPPED).get(key(model))
    if not entry:
        return []
    main = {name: value for name, value in entry.items() if name not in ("variants", "turbo")}
    return [{**main, "name": "profile", "user": False}, *({**main, **variant, "user": False} for variant in entry.get("variants", []))]


def shipped_turbo(model):
    """The shipped turbo profiles of a checkpoint, its default first, each with its LoRA under the name it has on this machine."""
    entry = (_read(SHIPPED).get(key(model)) or {}).get("turbo")
    if not entry:
        return []
    found = []
    for each in ({**entry, "name": "profile"}, *entry.get("variants", [])):
        settings = dict(each["settings"])
        names = {name.lower() for name in (settings["turbo_lora"].rsplit("/", 1)[-1], *each.get("turbo_files", []))}
        settings["turbo_lora"] = next((path for path in folder_paths.get_filename_list("loras") if path.replace("\\", "/").rsplit("/", 1)[-1].lower() in names), settings["turbo_lora"])
        found.append({"label": each["label"], "source": each["source"], "settings": settings, "name": each["name"], "user": False})
    return found


def profile(model, turbo=False):
    mine = _user(model, turbo)
    chosen = _side(model, turbo).get("selected")
    shipped = shipped_turbo(model) if turbo else shipped_profiles(model)
    if chosen in mine:
        return {**mine[chosen], "user": True, "name": chosen}
    picked = next((entry for entry in shipped if chosen == _pick(entry["name"])), None)
    if mine and not picked:
        first = next(iter(mine))
        return {**mine[first], "user": True, "name": first}
    return picked or next(iter(shipped), None)


def _pick(name):
    """How "selected" names a shipped profile."""
    return SHIPPED_PICK if name == "profile" else f"{SHIPPED_PICK} {name}"


def catalogue(model):
    mine = _user(model)
    chosen = _side(model, False).get("selected")
    return {
        "key": key(model),
        "selected": chosen if chosen in mine else next(iter(mine), ""),
        "profiles": [{"name": name, "settings": settings, "user": True} for name, settings in mine.items()],
        "shipped": shipped_profiles(model),
        "turbo": {"profile": profile(model, True), "profiles": [{"name": name, "settings": settings} for name, settings in _user(model, True).items()], "shipped": shipped_turbo(model)},
        "turbo_default": bool(_side(model, False).get("turbo_default")),
    }


def _write(model, name, settings, turbo=False):
    stored = _read_user()
    entry = stored.setdefault(key(model), {})
    if turbo:
        entry = entry.setdefault("turbo", {})
    profiles = entry.setdefault("profiles", {})
    # fold the old single-profile shape into the named ones
    if "settings" in entry:
        profiles.setdefault("default", entry.pop("settings"))
        entry.pop("label", None)
    profiles[name] = settings
    entry["selected"] = name
    data_store.write_json(USER, stored)


def set_default(model, name="", user=True, turbo=False):
    """Makes a saved profile, or the shipped one, what the model gets when it is picked, in place of the one before."""
    stored = _read_user()
    if user and name not in _user(model, turbo):
        raise ValueError(f'There is no saved profile "{name}" for this model.')
    entry = stored.setdefault(key(model), {})
    if turbo:
        entry = entry.setdefault("turbo", {})
    entry["selected"] = name if user else _pick(name or "profile")
    data_store.write_json(USER, stored)


def set_turbo_default(model, on):
    """Whether picking this model turns turbo on."""
    stored = _read_user()
    entry = stored.setdefault(key(model), {})
    entry.pop("turbo_default", None)
    if on:
        entry["turbo_default"] = True
    if not entry:
        stored.pop(key(model))
    data_store.write_json(USER, stored)


def remove(model, name, turbo=False):
    """Deletes one saved profile, or all of one side without a name; the other side and the model's turbo tick stay."""
    stored = _read_user()
    entry = stored.get(key(model)) or {}
    side = entry.get("turbo") or {} if turbo else entry
    if name:
        (side.get("profiles") or {}).pop(name, None)
    else:
        side.pop("profiles", None)
    if side.get("selected") == name:
        side["selected"] = next(iter(side.get("profiles") or {}), "")
    if not side.get("profiles"):
        for field in ("profiles", "selected", "settings", "label"):
            side.pop(field, None)
    if not entry.get("turbo"):
        entry.pop("turbo", None)
    if not entry:
        stored.pop(key(model), None)
    data_store.write_json(USER, stored)


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile/default")
async def default_profile(request):
    body = await request.json()
    model = body.get("model", "")
    try:
        set_default(model, str(body.get("name") or ""), bool(body.get("user", True)), bool(body.get("turbo")))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({**catalogue(model), "profile": profile(model)})


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile/turbo-default")
async def default_turbo(request):
    body = await request.json()
    model = body.get("model", "")
    if not key(model):
        return web.json_response({"error": "Name a model."}, status=400)
    set_turbo_default(model, bool(body.get("on")))
    return web.json_response({**catalogue(model), "profile": profile(model)})


@PromptServer.instance.routes.get("/samuraiforge/v2/model-profile")
async def get_profile(request):
    model = request.query.get("model", "")
    return web.json_response({**catalogue(model), "profile": profile(model)})


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile")
async def save_profile(request):
    body = await request.json()
    turbo = bool(body.get("turbo"))
    settings = {name: body["settings"][name] for name in FIELDS + H3_FIELDS + (TURBO_FIELDS if turbo else ()) if name in body.get("settings", {})}
    name = str(body.get("name") or "profile").strip() or "profile"
    if not key(body.get("model", "")) or not settings:
        return web.json_response({"error": "A model and at least one sampler setting are required."}, status=400)
    _write(body["model"], name, settings, turbo)
    return web.json_response({**catalogue(body["model"]), "profile": profile(body["model"])})


@PromptServer.instance.routes.delete("/samuraiforge/v2/model-profile")
async def delete_profile(request):
    model = request.query.get("model", "")
    name = request.query.get("name", "")
    remove(model, name, request.query.get("turbo") == "1")
    return web.json_response({**catalogue(model), "profile": profile(model)})

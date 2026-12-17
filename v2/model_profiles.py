"""Sampler settings per checkpoint: shipped profiles from the creators' recommendations, plus your own named profiles.

presets/model_profiles.json is shipped. presets/model_profiles_user.json (gitignored) holds what you save from the
model node. A checkpoint can keep several named profiles; the selected one, yours or the shipped, is its default. Only sampler
fields are stored, so applying a profile never touches prompts, LoRAs or anything else in the workflow.
"""
import json
import re
from pathlib import Path

from aiohttp import web
from server import PromptServer

from .. import data_store

DIR = Path(__file__).resolve().parent.parent / "presets"
SHIPPED = DIR / "model_profiles.json"
USER = data_store.path("model_profiles_user.json")
LEGACY_USER = DIR / "model_profiles_user.json"
FIELDS = ("steps", "cfg", "sampler_name", "scheduler", "refine_steps", "refine_denoise", "refine_cfg", "refine_sampler", "refine_scheduler")
H3_FIELDS = ("shift_video", "shift_audio", "start_sigma")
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


def _user(model):
    entry = _read_user().get(key(model))
    if not entry:
        return {}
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
    main = {name: value for name, value in entry.items() if name != "variants"}
    return [{**main, "name": "profile", "user": False}, *({**main, **variant, "user": False} for variant in entry.get("variants", []))]


def profile(model):
    name = key(model)
    mine = _user(model)
    stored = _read_user().get(name) or {}
    chosen = stored.get("selected")
    shipped = shipped_profiles(model)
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
    chosen = (_read_user().get(key(model)) or {}).get("selected")
    return {
        "key": key(model),
        "selected": chosen if chosen in mine else next(iter(mine), ""),
        "profiles": [{"name": name, "settings": settings, "user": True} for name, settings in mine.items()],
        "shipped": shipped_profiles(model),
    }


def _write(model, name, settings):
    stored = _read_user()
    entry = stored.setdefault(key(model), {})
    profiles = entry.setdefault("profiles", {})
    # fold the old single-profile shape into the named ones
    if "settings" in entry:
        profiles.setdefault("default", entry.pop("settings"))
        entry.pop("label", None)
    profiles[name] = settings
    entry["selected"] = name
    data_store.write_json(USER, stored)


def set_default(model, name="", user=True):
    """Makes a saved profile, or the shipped one, what the model gets when it is picked, in place of the one before."""
    stored = _read_user()
    if user and name not in _user(model):
        raise ValueError(f'There is no saved profile "{name}" for this model.')
    stored.setdefault(key(model), {})["selected"] = name if user else _pick(name or "profile")
    data_store.write_json(USER, stored)


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile/default")
async def default_profile(request):
    body = await request.json()
    model = body.get("model", "")
    try:
        set_default(model, str(body.get("name") or ""), bool(body.get("user", True)))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({**catalogue(model), "profile": profile(model)})


@PromptServer.instance.routes.get("/samuraiforge/v2/model-profile")
async def get_profile(request):
    model = request.query.get("model", "")
    return web.json_response({**catalogue(model), "profile": profile(model)})


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile")
async def save_profile(request):
    body = await request.json()
    settings = {name: body["settings"][name] for name in FIELDS + H3_FIELDS if name in body.get("settings", {})}
    name = str(body.get("name") or "profile").strip() or "profile"
    if not key(body.get("model", "")) or not settings:
        return web.json_response({"error": "A model and at least one sampler setting are required."}, status=400)
    _write(body["model"], name, settings)
    return web.json_response({**catalogue(body["model"]), "profile": profile(body["model"])})


@PromptServer.instance.routes.delete("/samuraiforge/v2/model-profile")
async def delete_profile(request):
    model = request.query.get("model", "")
    name = request.query.get("name", "")
    stored = _read_user()
    entry = stored.get(key(model))
    if entry:
        if name:
            (entry.get("profiles") or {}).pop(name, None)
            if entry.get("selected") == name:
                entry["selected"] = next(iter(entry.get("profiles") or {}), "")
            if not entry.get("profiles"):
                stored.pop(key(model), None)
        else:
            stored.pop(key(model), None)
        data_store.write_json(USER, stored)
    return web.json_response({**catalogue(model), "profile": profile(model)})

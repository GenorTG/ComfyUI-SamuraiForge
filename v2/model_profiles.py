"""Sampler settings per checkpoint: shipped profiles from the creators' recommendations, plus your own named profiles.

presets/model_profiles.json is shipped. presets/model_profiles_user.json (gitignored) holds what you save from the
model node. A checkpoint can keep several named profiles; the selected one, yours or the shipped, is its default. Only sampler
fields are stored, so applying a profile never touches prompts, LoRAs or anything else in the workflow.

A checkpoint's turbo profiles sit beside the normal ones under "turbo", with their own default and the turbo LoRA in each, so
saving one side leaves the other alone. A new version of a checkpoint (V1_1a to V1_2) starts with what the version before it had. "turbo_default" turns turbo on when the checkpoint is picked. A shipped turbo profile
names its LoRA file; "turbo_files" are the other names the same file goes by.
"""
import copy
import json
import re
from pathlib import Path

from aiohttp import web
from server import PromptServer

import folder_paths

from .. import data_store
from .. import unified_loader as loader

DIR = Path(__file__).resolve().parent.parent / "presets"
SHIPPED = DIR / "model_profiles.json"
USER = data_store.path("model_profiles_user.json")
LEGACY_USER = DIR / "model_profiles_user.json"
FIELDS = ("steps", "cfg", "sampler_name", "scheduler", "refine_steps", "refine_denoise", "refine_cfg", "refine_sampler", "refine_scheduler")
H3_FIELDS = ("shift_video", "shift_audio", "start_sigma")
# the rest of a video setup: one or two passes, the pass the sound comes from, and what is skipped for speed
VIDEO_FIELDS = ("second_pass", "audio_from", "sol_attention", "sol_when", "sol_tau", "sol_start_percent", "sol_end_percent", "sol_extra_tokens",
                "sparse_attention", "keep_percent", "vsa_start", "vsa_end", "attention_backend")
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


def _unversioned(name):
    """(the name of a checkpoint without its version numbers, those numbers): "snofsmossv1 2 sft" is ("snofsmoss sft", [1, 2])."""
    words, numbers = [], []
    for word in name.split():
        stem, digits = re.fullmatch(r"(.*?)v?((?:\d+(?:\.\d+)*[a-z]?)?)", word).groups()
        numbers += [int(number) for number in re.findall(r"\d+", digits)]
        words += [stem] if stem else []
    return " ".join(words), numbers


def _family_of_versions(name, names):
    """The names among these that are the same checkpoint in another version, newest first."""
    base = _unversioned(name)[0]
    return sorted((other for other in names if base and other != name and _unversioned(other)[0] == base), key=lambda other: _unversioned(other)[1], reverse=True)


def _own(stored, model):
    """What you saved for a checkpoint. A version without anything of its own has what you saved for the one before it."""
    name = key(model)
    if name in stored:
        return stored[name]
    mine = _unversioned(name)[1]
    before = [other for other in _family_of_versions(name, stored) if _unversioned(other)[1] < mine]
    return copy.deepcopy(stored[before[0]]) if before else {}


def newer(model):
    """The newest file here that is a later version of this checkpoint, or None; for one whose file is gone, the same one elsewhere or any version."""
    files = {}
    for path in loader._tagged(loader.MODEL_SOURCES) or []:
        files.setdefault(key(path), []).append(path)
    name = key(model)
    missing = not any(model in paths for paths in files.values())
    others = [other for other in _family_of_versions(name, files) if missing or _unversioned(other)[1] > _unversioned(name)[1]]
    if missing and name in files:
        others = [other for other in others if _unversioned(other)[1] > _unversioned(name)[1]] or [name]
    return {"value": files[others[0]][0], "missing": missing} if others else None


def _store(stored, model):
    """Writes the store; an entry with nothing left goes, unless what an older version has would come back in its place."""
    name = key(model)
    if stored.get(name) == {} and not _own({other: entry for other, entry in stored.items() if other != name}, model):
        stored.pop(name)
    data_store.write_json(USER, stored)


def _side(model, turbo):
    """What is stored for the checkpoint's normal or turbo profiles."""
    entry = _own(_read_user(), model)
    return entry.get("turbo") or {} if turbo else entry


def _user(model, turbo=False):
    entry = _side(model, turbo)
    profiles = dict(entry.get("profiles") or {})
    # old shape: one saved profile directly on the model key
    if "settings" in entry:
        profiles.setdefault("default", entry["settings"])
    return profiles


def _shipped(model):
    """The shipped entry of a checkpoint. A version we have not seen yet runs on the profile of the newest one we know."""
    known, name = _read(SHIPPED), key(model)
    if name in known:
        return known[name]
    versions = _family_of_versions(name, known)
    if not versions:
        return None
    entry = known[versions[0]]
    note = f"carried over from {entry['label']}, this version has none of its own yet; "
    return {**entry, "assumed": True, "source": note + entry["source"], "variants": [{**variant, "source": note + variant.get("source", entry["source"])} for variant in entry.get("variants", [])]}


def shipped_profiles(model):
    """The shipped profiles of a checkpoint, its default first; "variants" are other ways to run it, such as without a second pass."""
    entry = _shipped(model)
    if not entry:
        return []
    main = {name: value for name, value in entry.items() if name not in ("variants", "turbo")}
    return [{**main, "name": "profile", "user": False}, *({**main, **variant, "user": False} for variant in entry.get("variants", []))]


def shipped_turbo(model):
    """The shipped turbo profiles of a checkpoint, its default first, each with its LoRA under the name it has on this machine."""
    entry = (_shipped(model) or {}).get("turbo")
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
        "newer": newer(model),
    }


def _write(model, name, settings, turbo=False, select=True):
    stored = _read_user()
    entry = stored[key(model)] = _own(stored, model)
    if turbo:
        entry = entry.setdefault("turbo", {})
    profiles = entry.setdefault("profiles", {})
    # fold the old single-profile shape into the named ones
    if "settings" in entry:
        profiles.setdefault("default", entry.pop("settings"))
        entry.pop("label", None)
    profiles[name] = settings
    if select:
        entry["selected"] = name
    data_store.write_json(USER, stored)


def set_default(model, name="", user=True, turbo=False):
    """Makes a saved profile, or the shipped one, what the model gets when it is picked, in place of the one before."""
    stored = _read_user()
    if user and name not in _user(model, turbo):
        raise ValueError(f'There is no saved profile "{name}" for this model.')
    entry = stored[key(model)] = _own(stored, model)
    if turbo:
        entry = entry.setdefault("turbo", {})
    entry["selected"] = name if user else _pick(name or "profile")
    data_store.write_json(USER, stored)


def set_turbo_default(model, on):
    """Whether picking this model turns turbo on."""
    stored = _read_user()
    entry = stored[key(model)] = _own(stored, model)
    entry.pop("turbo_default", None)
    if on:
        entry["turbo_default"] = True
    _store(stored, model)


def remove(model, name, turbo=False):
    """Deletes one saved profile, or all of one side without a name; the other side and the model's turbo tick stay."""
    stored = _read_user()
    entry = stored[key(model)] = _own(stored, model)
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
    _store(stored, model)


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
    settings = {name: body["settings"][name] for name in FIELDS + H3_FIELDS + VIDEO_FIELDS + (TURBO_FIELDS if turbo else ()) if name in body.get("settings", {})}
    name = str(body.get("name") or "profile").strip() or "profile"
    if not key(body.get("model", "")) or not settings:
        return web.json_response({"error": "A model and at least one sampler setting are required."}, status=400)
    _write(body["model"], name, settings, turbo, bool(body.get("select", True)))
    return web.json_response({**catalogue(body["model"]), "profile": profile(body["model"])})


@PromptServer.instance.routes.delete("/samuraiforge/v2/model-profile")
async def delete_profile(request):
    model = request.query.get("model", "")
    name = request.query.get("name", "")
    remove(model, name, request.query.get("turbo") == "1")
    return web.json_response({**catalogue(model), "profile": profile(model)})

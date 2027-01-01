"""Sampler settings as named profiles: one list per model family, and for each checkpoint which of them it starts with.

presets/model_profiles.json is shipped: "families" holds the profiles, normal and turbo, "models" the checkpoints we know with the
profile their makers advise. A family's "parts" are choices that each set a few of a profile's settings (sampler, steps, speed-up), to mix by hand. models/SamuraiForge/model_profiles_user.json has the same two parts for what you save and pin. A profile holds
every sampler setting and names no checkpoint, so any model of the family can run on it; a turbo profile holds its turbo LoRA too.
Applying one never touches prompts, LoRAs or anything else in the workflow.

A new version of a checkpoint (V1_1a to V1_2) starts with the pins of the version before it. "turbo_built_in" marks a
checkpoint that needs no turbo LoRA. A shipped turbo profile names its LoRA file; "turbo_files" are the other names the same file goes by.
"""
import copy
import json
import re
from pathlib import Path

from aiohttp import web
from server import PromptServer

import folder_paths

from .. import data_store, families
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
SIDES = {False: "profiles", True: "turbo"}
# before a side: its default while the workflow is an edit
EDIT = "edit_"
QUANT = re.compile(r"\b(int8|convrot8?|row|wise|nvfp4|fp8|fp16|bf16|fp32)\b")


def key(model):
    """One name per checkpoint whatever its folder, loader tag or quantisation (int8 / convrot / fp8 ...)."""
    name = re.sub(r"^\[[^\]]+\]\s*", "", str(model)).replace("\\", "/").rsplit("/", 1)[-1].lower()
    name = re.sub(r"\.(safetensors|gguf|ckpt|pth)$", "", name)
    return " ".join(QUANT.sub(" ", re.sub(r"[^a-z0-9.]+", " ", name)).split())


def _read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _read_user():
    stored = data_store.read_json(USER, LEGACY_USER)
    return stored if "families" in stored else _by_family(stored)


def _by_family(stored):
    """The store from when every checkpoint had profiles of its own. Two that share a name and differ keep both, the later one with its checkpoint's name."""
    result = {"families": {}, "models": {}}
    for name, entry in stored.items():
        pins = result["models"][name] = {}
        for turbo, side in ((False, entry), (True, entry.get("turbo") or {})):
            saved = dict(side.get("profiles") or {})
            if "settings" in side:
                saved.setdefault("default", side["settings"])
            shared = result["families"].setdefault(_family_of_key(name, saved), {}).setdefault(SIDES[turbo], {})
            names = {}
            for title, settings in saved.items():
                names[title] = title if shared.get(title, settings) == settings else f"{title} ({name})"
                shared[names[title]] = settings
            chosen = side.get("selected") or ""
            if chosen in names or names and not chosen.startswith("(shipped)"):
                pins[SIDES[turbo]] = {"name": names.get(chosen) or next(iter(names.values())), "user": True}
    return result


def _family_of_key(name, saved):
    known = _read(SHIPPED)["models"]
    if name in known:
        return known[name]["family"]
    for path in loader._tagged(loader.MODEL_SOURCES) or []:
        if key(path) == name:
            return family(path)
    if any("start_sigma" in settings for settings in saved.values()):
        return "minimax_h3"
    found = families.family_from_text(name)
    return found.key if found else name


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


def family(model):
    """The family whose profiles a checkpoint can use; one we cannot place is a family of its own."""
    name, known = key(model), _known(model)
    if known:
        return known["family"]
    tagged = re.fullmatch(r"\[([^\]]+)\]\s+(.+)", str(model))
    folder = dict(loader.MODEL_SOURCES).get(tagged.group(1)) if tagged else None
    if folder and folder_paths.get_full_path(folder, tagged.group(2)):
        return loader._model_family_key(tagged.group(2), folder) or name
    found = next((found for part in reversed(str(model).replace("\\", "/").split("/")) if (found := families.family_from_text(part))), None)
    return found.key if found else name


def _pins(stored, model):
    """What is pinned to a checkpoint. A version without pins of its own has those of the one before it."""
    models, name = stored["models"], key(model)
    if name in models:
        return models[name]
    mine = _unversioned(name)[1]
    before = [other for other in _family_of_versions(name, models) if _unversioned(other)[1] < mine]
    return copy.deepcopy(models[before[0]]) if before else {}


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


def _known(model):
    """What we ship about a checkpoint: its makers' profile and where that comes from. A version we have not seen yet has that of the newest one we know."""
    known, name = _read(SHIPPED)["models"], key(model)
    if name in known:
        return known[name]
    versions = _family_of_versions(name, known)
    if not versions:
        return {}
    entry = known[versions[0]]
    return {**entry, "assumed": True, "source": f"carried over from {entry['title']}, this version has none of its own yet; {entry['source']}"}


def _saved(stored, model, turbo=False):
    """Your own profiles of the checkpoint's family. Those of a file whose family was unknown when they were carried over stand under its name."""
    shared = {}
    for name in (key(model), family(model)):
        shared.update(stored["families"].get(name, {}).get(SIDES[turbo], {}))
    return shared


def shipped_profiles(model, turbo=False):
    """The profiles that came with the pack for the checkpoint's family."""
    found = []
    for name, each in _read(SHIPPED)["families"].get(family(model), {}).get(SIDES[turbo], {}).items():
        settings = dict(each["settings"])
        if turbo:
            # the LoRA under the name it has on this machine
            names = {file.lower() for file in (settings["turbo_lora"].rsplit("/", 1)[-1], *each.get("turbo_files", []))}
            settings["turbo_lora"] = next((path for path in folder_paths.get_filename_list("loras") if path.replace("\\", "/").rsplit("/", 1)[-1].lower() in names), settings["turbo_lora"])
        found.append({"name": name, "label": each["label"], "source": each.get("source", ""), "settings": settings, "user": False})
    return found


def profile(model, turbo=False, edit=False):
    """What the checkpoint starts with: the profile pinned to it, else the one its makers advise, else none. Edits can have one of their own."""
    stored, known = _read_user(), _known(model)
    pins = _pins(stored, model)
    if edit and EDIT + SIDES[turbo] not in pins and EDIT + SIDES[turbo] not in known:
        edit = False
    pin, mine, shipped = pins.get(EDIT * edit + SIDES[turbo]) or {}, _saved(stored, model, turbo), {each["name"]: each for each in shipped_profiles(model, turbo)}
    if pin.get("user") and pin["name"] in mine:
        return {"name": pin["name"], "user": True, "settings": mine[pin["name"]]}
    if not pin.get("user") and pin.get("name") in shipped:
        return shipped[pin["name"]]
    if edit:
        return shipped.get(known.get(EDIT + SIDES[turbo])) or profile(model, turbo)
    if turbo:
        return shipped.get(known.get("turbo")) or next(iter(shipped.values()), None)
    advised = shipped.get(known.get("default"))
    return advised and {**advised, "source": known["source"], "assumed": bool(known.get("assumed"))}


def _side(stored, model, turbo):
    return {"profile": profile(model, turbo), "edit_profile": profile(model, turbo, True), "profiles": [{"name": name, "settings": settings, "user": True} for name, settings in _saved(stored, model, turbo).items()],
            "shipped": shipped_profiles(model, turbo)}


def catalogue(model):
    stored, name = _read_user(), family(model)
    return {"key": key(model), "family": families.BY_KEY[name].label if name in families.BY_KEY else name, **_side(stored, model, False), "turbo": _side(stored, model, True),
            "turbo_built_in": bool(_known(model).get("turbo_built_in")), "newer": newer(model), "parts": _read(SHIPPED)["families"].get(name, {}).get("parts", {})}


def _store(stored):
    kept = USER.with_name("model_profiles_user.per_model.json")
    before = data_store.read_json(USER, LEGACY_USER)
    # the old store stays beside the new one, once
    if before and "families" not in before and not kept.exists():
        data_store.write_json(kept, before)
    data_store.write_json(USER, stored)


def _pin(stored, model, turbo, name, user, edit=False):
    stored["models"][key(model)] = {**_pins(stored, model), EDIT * edit + SIDES[turbo]: {"name": name, "user": user}}


def save(model, name, settings, turbo=False, pin=False, edit=False):
    """Keeps a profile for the whole family. It becomes the checkpoint's default when asked to, or when it has none."""
    stored = _read_user()
    # where it stands already, for a file whose family was unknown before
    own = stored["families"].get(key(model), {}).get(SIDES[turbo], {})
    side = own if name in own else stored["families"].setdefault(family(model), {}).setdefault(SIDES[turbo], {})
    if pin or profile(model, turbo) is None:
        _pin(stored, model, turbo, name, True, edit)
    side[name] = settings
    _store(stored)


def set_default(model, name, user=True, turbo=False, edit=False):
    """Pins a profile to a checkpoint: what it starts with when it is picked."""
    stored = _read_user()
    if name not in (_saved(stored, model, turbo) if user else [each["name"] for each in shipped_profiles(model, turbo)]):
        raise ValueError(f'There is no profile "{name}" for this family of models.')
    _pin(stored, model, turbo, name, user, edit)
    _store(stored)


def rename(model, name, to, turbo=False):
    """Gives a saved profile another name. The checkpoints it is pinned to keep it."""
    stored, side = _read_user(), SIDES[turbo]
    holder = next((each for each in (key(model), family(model)) if name in stored["families"].get(each, {}).get(side, {})), None)
    if holder is None or not to or to in _saved(stored, model, turbo):
        raise ValueError(f'"{name}" cannot be renamed to "{to}".')
    shared = stored["families"][holder][side]
    stored["families"][holder][side] = {to if each == name else each: settings for each, settings in shared.items()}
    for checkpoint, pins in stored["models"].items():
        for place in (side, EDIT + side):
            if pins.get(place) == {"name": name, "user": True} and holder in (checkpoint, family(checkpoint)):
                pins[place]["name"] = to
    _store(stored)


def remove(model, name, turbo=False):
    """Deletes one saved profile for the whole family. A checkpoint it was pinned to goes back to its makers' one."""
    stored = _read_user()
    for holder in (key(model), family(model)):
        stored["families"].get(holder, {}).get(SIDES[turbo], {}).pop(name, None)
    _store(stored)


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile/default")
async def default_profile(request):
    body = await request.json()
    model = body.get("model", "")
    try:
        set_default(model, str(body.get("name") or ""), bool(body.get("user", True)), bool(body.get("turbo")), bool(body.get("edit")))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response(catalogue(model))


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile/rename")
async def rename_profile(request):
    body = await request.json()
    try:
        rename(body.get("model", ""), str(body.get("name") or ""), str(body.get("to") or "").strip(), bool(body.get("turbo")))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response(catalogue(body["model"]))


@PromptServer.instance.routes.get("/samuraiforge/v2/model-profile")
async def get_profile(request):
    model = request.query.get("model", "")
    return web.json_response(catalogue(model))


@PromptServer.instance.routes.post("/samuraiforge/v2/model-profile")
async def save_profile(request):
    body = await request.json()
    turbo = bool(body.get("turbo"))
    settings = {name: body["settings"][name] for name in FIELDS + H3_FIELDS + VIDEO_FIELDS + (TURBO_FIELDS if turbo else ()) if name in body.get("settings", {})}
    name = str(body.get("name") or "profile").strip() or "profile"
    if not key(body.get("model", "")) or not settings:
        return web.json_response({"error": "A model and at least one sampler setting are required."}, status=400)
    save(body["model"], name, settings, turbo, bool(body.get("pin")), bool(body.get("edit")))
    return web.json_response(catalogue(body["model"]))


@PromptServer.instance.routes.delete("/samuraiforge/v2/model-profile")
async def delete_profile(request):
    model = request.query.get("model", "")
    name = request.query.get("name", "")
    remove(model, name, request.query.get("turbo") == "1")
    return web.json_response(catalogue(model))

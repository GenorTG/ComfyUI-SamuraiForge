"""Krea Edit Settings presets: the edit LoRA, positions, boosts and which part of each picture is masked, per job.

presets/krea_edit_presets.json is shipped. models/SamuraiForge/krea_edit_presets.json holds what you save from the node and
wins over a shipped one of the same name. A preset never holds a picture, its name or its description.
"""
import json
import re
from pathlib import Path

from aiohttp import web
from server import PromptServer

from .. import data_store

DIR = Path(__file__).resolve().parent.parent / "presets"
SHIPPED = DIR / "krea_edit_presets.json"
USER = data_store.path("krea_edit_presets.json")
FIELDS = ("grounding_px", "crop_to_mask", "fit_mode", "edit_lora", "position_a", "position_b", "ref_boost_a", "ref_boost_b", "mask_boost_a", "mask_boost_b")
ROUTE = "/samuraiforge/v2/krea-edit-presets"


def _read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:60]


def presets():
    return {**{key: {**value, "user": False} for key, value in _read(SHIPPED).items()},
            **{key: {**value, "user": True} for key, value in _read(USER).items()}}


@PromptServer.instance.routes.get(ROUTE)
async def list_presets(request):
    return web.json_response(presets())


@PromptServer.instance.routes.post(ROUTE)
async def save_preset(request):
    body = await request.json()
    name, settings = str(body.get("name", "")).strip(), body.get("settings", {})
    key = slug(name)
    if not key or not any(field in settings for field in FIELDS):
        return web.json_response({"error": "Give the preset a name."}, status=400)
    stored = _read(USER)
    stored[key] = {"label": name, "source": "saved by you", "settings": {field: settings[field] for field in FIELDS if field in settings},
                   "focus": [str(words) for words in body.get("focus", [])][:2], "jobs": [str(body["job"])] if body.get("job") else []}
    data_store.write_json(USER, stored)
    return web.json_response({"key": key, "presets": presets()})


@PromptServer.instance.routes.delete(ROUTE)
async def delete_preset(request):
    key = request.query.get("key", "")
    stored = _read(USER)
    if key not in stored:
        return web.json_response({"error": "Only presets you saved can be deleted."}, status=404)
    del stored[key]
    data_store.write_json(USER, stored)
    return web.json_response({"presets": presets()})

"""Prompt Writer presets: the model choice and its sampling, shipped for the models on the list, plus the ones you save.

presets/writer_presets.json is shipped. models/SamuraiForge/writer_presets_user.json holds what you save from the node and
wins over a shipped one of the same name. A preset carries the model and how it writes; never the seed, the style prefix or any text.
"""
import json
import re
from pathlib import Path

from aiohttp import web
from server import PromptServer

from .. import data_store

DIR = Path(__file__).resolve().parent.parent / "presets"
SHIPPED = DIR / "writer_presets.json"
USER = data_store.path("writer_presets_user.json")
LEGACY_USER = DIR / "writer_presets_user.json"
FIELDS = ("temperature", "top_p", "top_k", "min_p", "dynatemp_range", "dry_multiplier", "repetition_penalty", "presence_penalty", "thinking", "thinking_tokens", "max_tokens", "retries", "checks",
          "length_words", "llm_quantization", "llm_context_size")


def _read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _read_user():
    return data_store.read_json(USER, LEGACY_USER)


def presets():
    shipped = {key: {**value, "user": False} for key, value in _read(SHIPPED).items()}
    user = {key: {**value, "user": True} for key, value in _read_user().items()}
    return {**shipped, **user}


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", str(name).lower()).strip("-")[:60]


@PromptServer.instance.routes.get("/samuraiforge/v2/writer-presets")
async def list_presets(request):
    return web.json_response(presets())


@PromptServer.instance.routes.post("/samuraiforge/v2/writer-presets")
async def save_preset(request):
    body = await request.json()
    name, settings = str(body.get("name", "")).strip(), body.get("settings", {})
    key = slug(name)
    if not key or not any(field in settings for field in FIELDS):
        return web.json_response({"error": "Give the preset a name and at least one writer setting."}, status=400)
    model = [str(part) for part in body.get("model", []) if str(part).strip()]
    stored = _read_user()
    stored[key] = {"label": name, "source": "saved by you", "model": model, "settings": {field: settings[field] for field in FIELDS if field in settings}}
    data_store.write_json(USER, stored)
    return web.json_response({"key": key, "presets": presets()})


@PromptServer.instance.routes.delete("/samuraiforge/v2/writer-presets")
async def delete_preset(request):
    key = request.query.get("key", "")
    stored = _read_user()
    if key not in stored:
        return web.json_response({"error": "Only presets you saved can be deleted."}, status=404)
    del stored[key]
    data_store.write_json(USER, stored)
    return web.json_response({"presets": presets()})

"""Versions: every finished run leaves a snapshot of its whole workflow, so any earlier state can be opened again.

Run Report & Versions records them. They live in `models/SamuraiForge/versions`, encrypted like works and chats, as two files each: a
small card for the list (thumbnail, model, LoRAs, seed) and the workflow with its run report.
"""
import asyncio
import base64
import io as streams
import json
import re
import time
import zlib

import numpy as np
from aiohttp import web
from PIL import Image
from server import PromptServer

from .. import data_store
from ..console import say
from .api_profiles import hide, show
from .contracts import edit_mode

# of each workflow; pinned and named ones stay
KEPT = 100
ID = re.compile(r"\d{10,20}")


def _file(key, kind):
    if not ID.fullmatch(str(key or "")):
        raise ValueError("No such version.")
    return data_store.folder("versions") / f"{key}.{kind}"


def _write(target, data):
    data_store.write_text(target, hide(base64.b64encode(zlib.compress(json.dumps(data).encode())).decode()))


def _read(target):
    return json.loads(zlib.decompress(base64.b64decode(show(target.read_text(encoding="utf-8")))))


def _thumb(images):
    if images is None or not len(images):
        return ""
    # a video's middle frame says more than its first
    frame = images[len(images) // 2 if len(images) > 8 else 0]
    picture = Image.fromarray((frame[..., :3].float().clamp(0, 1).cpu().numpy() * 255).astype(np.uint8))
    picture.thumbnail((320, 320))
    buffer = streams.BytesIO()
    picture.save(buffer, "WEBP", quality=78)
    return "data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode()


def _short(name):
    return str(name).replace("\\", "/").split("/")[-1].rsplit(".", 1)[0]


def record(pipe, report, workflow):
    settings, artifacts = pipe["settings"], pipe["artifacts"]
    models, sampling, size = settings.get("models") or {}, settings.get("sampling") or {}, settings.get("format") or {}
    # a video has its sampling per pass
    song = settings.get("song") or {}
    first = song or sampling.get("first") or sampling
    key = str(time.time_ns() // 1_000_000)
    card = {"id": key, "workflow": str(workflow.get("id") or ""), "saved": time.time(), "name": "", "pinned": False, "family": pipe["family"],
            "edit": edit_mode(pipe), "model": _short(models.get("model") or models.get("model_name") or ""),
            "loras": [f"{_short(item.get('name'))} {item.get('model', 1)}" for item in ((settings.get("loras") or {}).get("loras") or {}).get("items", []) if item.get("on", True)],
            "size": f"{size['width']}×{size['height']}" if size.get("width") else f"{song['length']} s" if song.get("length") else "", "seed": first.get("seed"), "steps": first.get("steps"),
            "text": " · ".join(filter(None, (song.get("title"), song.get("singer"), song.get("style"))))[:300] if song else str((settings.get("prompt") or {}).get("text") or artifacts.get("text") or "")[:300], "thumb": _thumb(artifacts.get("images"))}
    _write(_file(key, "version"), {"workflow": workflow, "report": report})
    _write(_file(key, "card"), card)
    _trim(card["workflow"])
    PromptServer.instance.send_sync("samuraiforge.v2.version", {"id": key})


def listing():
    cards = []
    for target in data_store.folder("versions").glob("*.card"):
        try:
            cards.append(_read(target))
        except (OSError, ValueError, zlib.error):
            say(f"the version {target.stem} cannot be read.", "warn")
    return sorted(cards, key=lambda card: -card["saved"])


def _remove(key):
    for kind in ("card", "version"):
        _file(key, kind).unlink(missing_ok=True)


def _trim(workflow):
    for card in [card for card in listing() if card["workflow"] == workflow and not card["pinned"] and not card["name"]][KEPT:]:
        _remove(card["id"])


routes = PromptServer.instance.routes


@routes.get("/samuraiforge/versions")
async def versions_list(request):
    key = request.query.get("id")
    try:
        return web.json_response(await asyncio.to_thread(_read, _file(key, "version")) if key else {"versions": await asyncio.to_thread(listing)})
    except (ValueError, FileNotFoundError):
        return web.json_response({"error": "That version is gone."}, status=404)


@routes.post("/samuraiforge/versions")
async def versions_change(request):
    """Names or pins a version."""
    body = await request.json()
    try:
        target = _file(body.get("id"), "card")
        card = _read(target)
    except (ValueError, FileNotFoundError):
        return web.json_response({"error": "That version is gone."}, status=404)
    if "name" in body:
        card["name"] = str(body["name"]).strip()[:80]
    if "pinned" in body:
        card["pinned"] = bool(body["pinned"])
    _write(target, card)
    return web.json_response(card)


@routes.delete("/samuraiforge/versions")
async def versions_delete(request):
    try:
        _remove(request.query.get("id"))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})


NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

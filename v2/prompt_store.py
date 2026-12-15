"""Local-only store for saved prompts and plans.

Nothing here is tracked by git. The browser sends the text; the server only
stores and lists files by name, never interpreting their contents.
"""
import json
import re

from aiohttp import web
from server import PromptServer

from .. import data_store

USER = data_store.ROOT
ROOT = USER / "saved_prompts"
KINDS = ("prompts", "plans")
NAME = re.compile(r"^[\w .()-]+\.json$")


def _folder(kind):
    if kind not in KINDS:
        raise ValueError("kind must be prompts or plans")
    path = ROOT / kind
    path.mkdir(parents=True, exist_ok=True)
    return path


def _files(kind):
    folder = _folder(kind)
    return {p.name: p.stat().st_mtime for p in folder.glob("*.json") if NAME.match(p.name)}


def _name(value):
    name = str(value or "").strip()
    if not NAME.match(name):
        raise ValueError("Use letters, numbers, spaces, dashes, dots or brackets, ending in .json")
    return name


@PromptServer.instance.routes.get("/samuraiforge/prompts/list")
async def _list(request):
    kind = request.query.get("kind", "prompts")
    try:
        return web.json_response({"kind": kind, "files": sorted(_files(kind))})
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@PromptServer.instance.routes.get("/samuraiforge/prompts/get")
async def _get(request):
    kind, name = request.query.get("kind", "prompts"), request.query.get("name", "")
    try:
        path = _folder(kind) / _name(name)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    if not path.is_file():
        return web.json_response({"error": "not found"}, status=404)
    return web.json_response({"kind": kind, "name": name, "data": json.loads(path.read_text(encoding="utf-8"))})


@PromptServer.instance.routes.post("/samuraiforge/prompts/save")
async def _save(request):
    body = await request.json()
    try:
        kind, name = str(body.get("kind") or "prompts"), _name(body.get("name"))
        data = body.get("data")
        if not isinstance(data, dict):
            return web.json_response({"error": "data must be an object"}, status=400)
        path = _folder(kind) / name
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        temporary.replace(path)
    except (ValueError, OSError) as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"ok": True, "kind": kind, "name": name})


@PromptServer.instance.routes.post("/samuraiforge/prompts/delete")
async def _delete(request):
    body = await request.json()
    try:
        path = _folder(str(body.get("kind") or "prompts")) / _name(body.get("name"))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    if path.is_file():
        path.unlink()
    return web.json_response({"ok": True})


NODES = []
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

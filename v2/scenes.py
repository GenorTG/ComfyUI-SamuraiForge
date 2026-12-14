"""Director scenes: everything one piece of work on the Director holds, saved under a name to come back to.

A scene is the Director's stored widgets (prompt, assets, timeline, settings) with its mode. Files live in
`models/SamuraiForge/scenes`, encrypted with the key the API profiles use, so a text editor shows nothing legible.
"""
import json
import re
import time

from aiohttp import web
from server import PromptServer

from .. import data_store
from .api_profiles import hide, show

FOLDER = ("scenes",)
FIELDS = ("parts_json", "story", "settings", "notes", "items", "seed")


def _file(name):
    """The scene's file; the name is reduced to a safe file name, so no path can leave the folder."""
    stem = re.sub(r"[^\w\- ]+", "", str(name)).strip()[:80]
    if not stem:
        raise ValueError("Give the scene a name.")
    return data_store.folder(*FOLDER) / f"{stem}.scene"


def read(name):
    target = _file(name)
    if not target.is_file():
        raise FileNotFoundError(f"No scene named {name}.")
    return json.loads(show(target.read_text(encoding="utf-8")))


def listing():
    scenes = []
    for target in data_store.folder(*FOLDER).glob("*.scene"):
        try:
            scene = json.loads(show(target.read_text(encoding="utf-8")))
        except ValueError:
            continue
        scenes.append({"name": scene.get("name", target.stem), "mode": scene.get("mode", ""), "saved": scene.get("saved", 0)})
    return sorted(scenes, key=lambda scene: -scene["saved"])


def write(name, mode, widgets):
    scene = {"name": str(name).strip(), "mode": mode, "saved": time.time(), "widgets": {field: widgets.get(field) for field in FIELDS if field in widgets}}
    _file(name).write_text(hide(json.dumps(scene)), encoding="utf-8")
    return scene


routes = PromptServer.instance.routes


@routes.get("/samuraiforge/scenes")
async def scenes_list(request):
    name = request.query.get("name")
    try:
        return web.json_response(read(name) if name else {"scenes": listing()})
    except (ValueError, FileNotFoundError) as error:
        return web.json_response({"error": str(error)}, status=404)


@routes.post("/samuraiforge/scenes")
async def scenes_save(request):
    body = await request.json()
    try:
        return web.json_response(write(body.get("name", ""), body.get("mode", ""), body.get("widgets") or {}))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.delete("/samuraiforge/scenes")
async def scenes_delete(request):
    try:
        _file(request.query.get("name", "")).unlink(missing_ok=True)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})

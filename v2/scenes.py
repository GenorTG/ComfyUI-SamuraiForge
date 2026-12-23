"""Named pieces of work to come back to: the Director's scenes, and the works of every other workflow.

A scene is the Director's stored widgets (prompt, assets, timeline, settings) with its mode and the video model its sampling settings are for. A work is the widgets of every
pack node before the Workflow Presets node, with the kind of workflow it belongs to. Files live in `models/SamuraiForge/scenes`
and `models/SamuraiForge/works`, encrypted with the key the API profiles use, so a text editor shows nothing legible.
"""
import json
import re
import time

from aiohttp import web
from server import PromptServer

from .. import data_store
from .api_profiles import hide, show
from .chat import unlink

FIELDS = ("parts_json", "story", "settings", "notes", "items", "seed", "model", "loras")


def _file(name, folder="scenes"):
    """The file of a scene or work; the name is reduced to a safe file name, so no path can leave the folder."""
    stem = re.sub(r"[^\w\- ]+", "", str(name)).strip()[:80]
    if not stem:
        raise ValueError("Give it a name.")
    return data_store.folder(folder) / f"{stem}.{folder[:-1]}"


def read(name, folder="scenes"):
    target = _file(name, folder)
    if not target.is_file():
        raise FileNotFoundError(f"No {folder[:-1]} named {name}.")
    return json.loads(show(target.read_text(encoding="utf-8")))


def listing(folder="scenes"):
    scenes = []
    for target in data_store.folder(folder).glob(f"*.{folder[:-1]}"):
        try:
            scene = json.loads(show(target.read_text(encoding="utf-8")))
        except ValueError:
            continue
        scenes.append({"name": scene.get("name", target.stem), "mode": scene.get("mode", ""), "saved": scene.get("saved", 0)})
    return sorted(scenes, key=lambda scene: -scene["saved"])


def write(name, mode, widgets, new=False):
    """Saves a scene; a new one never takes the place of a scene already saved under that name."""
    if new and _file(name).exists():
        raise FileExistsError(f'"{name}" already exists. Pick another name, or open it.')
    scene = {"name": str(name).strip(), "mode": mode, "saved": time.time(), "widgets": {field: widgets.get(field) for field in FIELDS if field in widgets}}
    _file(name).write_text(hide(json.dumps(scene)), encoding="utf-8")
    return scene


def rename(name, to):
    """Gives a saved scene another name, and its chats with it; a scene already saved under that name is never replaced."""
    source, target = _file(name), _file(to)
    scene = read(name)
    if target.exists():
        raise FileExistsError(f'"{to}" already exists. Pick another name.')
    scene["name"] = str(to).strip()
    target.write_text(hide(json.dumps(scene)), encoding="utf-8")
    source.unlink()
    unlink(f"scenes/{name}", f"scenes/{scene['name']}")
    return {"name": scene["name"]}


def write_work(name, kind, nodes, new=False):
    """Saves a work; a new one never takes the place of a work already saved under that name."""
    target = _file(name, "works")
    if new and target.exists():
        raise FileExistsError(f'"{name}" already exists. Pick another name, or open it.')
    work = {"name": str(name).strip(), "mode": kind, "saved": time.time(), "nodes": nodes}
    target.write_text(hide(json.dumps(work)), encoding="utf-8")
    return {"name": work["name"], "mode": kind, "saved": work["saved"]}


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
        return web.json_response(write(body.get("name", ""), body.get("mode", ""), body.get("widgets") or {}, bool(body.get("new"))))
    except FileExistsError as error:
        return web.json_response({"error": str(error)}, status=409)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.post("/samuraiforge/scenes/rename")
async def scenes_rename(request):
    body = await request.json()
    try:
        return web.json_response(rename(body.get("name", ""), body.get("to", "")))
    except FileExistsError as error:
        return web.json_response({"error": str(error)}, status=409)
    except FileNotFoundError as error:
        return web.json_response({"error": str(error)}, status=404)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.delete("/samuraiforge/scenes")
async def scenes_delete(request):
    try:
        _file(request.query.get("name", "")).unlink(missing_ok=True)
        unlink(f"scenes/{request.query['name']}")
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})


@routes.get("/samuraiforge/works")
async def works_list(request):
    name = request.query.get("name")
    try:
        return web.json_response(read(name, "works") if name else {"works": listing("works")})
    except (ValueError, FileNotFoundError) as error:
        return web.json_response({"error": str(error)}, status=404)


@routes.post("/samuraiforge/works")
async def works_save(request):
    body = await request.json()
    if not isinstance(body.get("nodes"), list):
        return web.json_response({"error": "Nothing to save."}, status=400)
    try:
        return web.json_response(write_work(body.get("name", ""), body.get("kind", ""), body["nodes"], bool(body.get("new"))))
    except FileExistsError as error:
        return web.json_response({"error": str(error)}, status=409)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.delete("/samuraiforge/works")
async def works_delete(request):
    try:
        _file(request.query.get("name", ""), "works").unlink(missing_ok=True)
        unlink(f"works/{request.query['name']}")
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})

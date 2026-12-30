"""Named pieces of work to come back to: the Director's scenes, and the works of every other workflow.

A scene is the Director's stored widgets (prompt, assets, timeline, settings) with its mode and the video model its sampling settings are for. A work is the widgets of every
pack node before the Saved Prompts & Settings node, with the kind of workflow it belongs to. Files live in `models/SamuraiForge/scenes`
and `models/SamuraiForge/works`, encrypted with the key the API profiles use, so a text editor shows nothing legible.
"""
import asyncio
import json
import re
import threading
import time

from aiohttp import web
from server import PromptServer

from .. import data_store
from .api_profiles import hide, show
from .chat import unlink

FIELDS = ("parts_json", "story", "settings", "notes", "items", "seed", "model", "loras")
_lock = threading.Lock()


class Outdated(FileExistsError):
    """The page saves over something it has not seen; `facts` tell it what."""

    def __init__(self, text, **facts):
        super().__init__(text)
        self.facts = facts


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
        scenes.append({"name": scene.get("name", target.stem), "mode": scene.get("mode", ""), "saved": scene.get("saved", 0), **_about(scene)})
    return sorted(scenes, key=lambda scene: -scene["saved"])


def _about(saved):
    """What tells one saved work or scene from another in a list: the start of its prompt and how many pictures it works from."""
    widgets = [node.get("widgets") or {} for node in saved.get("nodes") or []]
    text = next((str(entry[name]) for name in ("text", "idea", "style") for entry in widgets if entry.get(name)), "")
    items = next((entry["items"] for entry in widgets if entry.get("items")), "[]")
    if "widgets" in saved:  # a scene: the Director's own fields
        items = saved["widgets"].get("items") or "[]"
        try:
            text = str(json.loads(saved["widgets"].get("settings") or "{}").get("auto", {}).get("script") or "")
        except (TypeError, ValueError, AttributeError):
            text = ""
    try:
        items = json.loads(items)
    except (TypeError, ValueError):
        items = []
    return {"about": " ".join(text.split())[:160], "pictures": sum(1 for item in items if isinstance(item, dict) and item.get("enabled", True) and item.get("ref", True) is not False)}


def _store(folder, name, mode, content, new, base):
    """Writes a scene or work. A new one never takes the place of one already saved under that name; `base` is the stamp of
    the save the page works from, and nothing saved after it is replaced."""
    target = _file(name, folder)
    with _lock:
        if new and target.exists():
            raise FileExistsError(f'"{name}" already exists. Pick another name, or open it.')
        if base is not None:
            if not target.is_file():
                raise Outdated(f'"{name}" was deleted or renamed somewhere else.', gone=True)
            try:
                saved = read(name, folder).get("saved", 0)
            except ValueError:  # damaged: there is nothing to protect
                saved = 0
            if saved > float(base):
                raise Outdated(f'"{name}" was saved somewhere else after you opened it.', newer=True, saved=saved)
        entry = {"name": str(name).strip(), "mode": mode, "saved": time.time(), **content}
        data_store.write_text(target, hide(json.dumps(entry)))
    return entry


def write(name, mode, widgets, new=False, base=None):
    return _store("scenes", name, mode, {"widgets": {field: widgets.get(field) for field in FIELDS if field in widgets}}, new, base)


def rename(name, to, folder="scenes"):
    """Gives a saved scene or work another name, and its chats with it; one already saved under that name is never replaced."""
    source, target = _file(name, folder), _file(to, folder)
    with _lock:
        scene = read(name, folder)
        if target.exists():
            raise FileExistsError(f'"{to}" already exists. Pick another name.')
        scene["name"] = str(to).strip()
        data_store.write_text(target, hide(json.dumps(scene)))
        source.unlink()
    unlink(f"{folder}/{name}", f"{folder}/{scene['name']}")
    return {"name": scene["name"], "saved": scene.get("saved", 0)}


def write_work(name, kind, nodes, new=False, base=None):
    work = _store("works", name, kind, {"nodes": nodes}, new, base)
    return {"name": work["name"], "mode": kind, "saved": work["saved"]}


def delete(name, folder="scenes"):
    target = _file(name, folder)
    with _lock:
        target.unlink(missing_ok=True)
    unlink(f"{folder}/{name}")


routes = PromptServer.instance.routes


@routes.get("/samuraiforge/scenes")
async def scenes_list(request):
    name = request.query.get("name")
    try:
        return web.json_response(read(name) if name else {"scenes": await asyncio.to_thread(listing)})
    except (ValueError, FileNotFoundError) as error:
        return web.json_response({"error": str(error)}, status=404)


@routes.post("/samuraiforge/scenes")
async def scenes_save(request):
    body = await request.json()
    try:
        return web.json_response(write(body.get("name", ""), body.get("mode", ""), body.get("widgets") or {}, bool(body.get("new")), body.get("base")))
    except Outdated as error:
        return web.json_response({"error": str(error), **error.facts}, status=409)
    except FileExistsError as error:
        return web.json_response({"error": str(error)}, status=409)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.post("/samuraiforge/scenes/rename")
async def scenes_rename(request):
    body = await request.json()
    try:
        return web.json_response(await asyncio.to_thread(rename, body.get("name", ""), body.get("to", "")))
    except FileExistsError as error:
        return web.json_response({"error": str(error)}, status=409)
    except FileNotFoundError as error:
        return web.json_response({"error": str(error)}, status=404)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.delete("/samuraiforge/scenes")
async def scenes_delete(request):
    try:
        await asyncio.to_thread(delete, request.query.get("name", ""))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})


@routes.get("/samuraiforge/works")
async def works_list(request):
    name = request.query.get("name")
    try:
        return web.json_response(read(name, "works") if name else {"works": await asyncio.to_thread(listing, "works")})
    except (ValueError, FileNotFoundError) as error:
        return web.json_response({"error": str(error)}, status=404)


@routes.post("/samuraiforge/works")
async def works_save(request):
    body = await request.json()
    if not isinstance(body.get("nodes"), list):
        return web.json_response({"error": "Nothing to save."}, status=400)
    try:
        return web.json_response(write_work(body.get("name", ""), body.get("kind", ""), body["nodes"], bool(body.get("new")), body.get("base")))
    except Outdated as error:
        return web.json_response({"error": str(error), **error.facts}, status=409)
    except FileExistsError as error:
        return web.json_response({"error": str(error)}, status=409)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.post("/samuraiforge/works/rename")
async def works_rename(request):
    body = await request.json()
    try:
        return web.json_response(await asyncio.to_thread(rename, body.get("name", ""), body.get("to", ""), "works"))
    except FileExistsError as error:
        return web.json_response({"error": str(error)}, status=409)
    except FileNotFoundError as error:
        return web.json_response({"error": str(error)}, status=404)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)


@routes.delete("/samuraiforge/works")
async def works_delete(request):
    try:
        await asyncio.to_thread(delete, request.query.get("name", ""), "works")
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})

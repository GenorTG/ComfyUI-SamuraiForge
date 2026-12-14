"""Lorebook sync between ComfyUI instances, driven from the Samurai Forge sidebar.

The browser posts a target URL and an optional key; this module does the HTTP and merges newer files only.
Every book is a plain file in the pack's lorebooks folder. Nothing is tracked by git.
"""
import io
import json
import os
import re
import time
import zipfile

import aiohttp
from aiohttp import web
from server import PromptServer

from .lorebook import FOLDER, folder
from .. import data_store
from .net_guard import require_secure_url

NAME = re.compile(r"^[\w .()-]+\.(?:json|npz)$")
CONFIG = data_store.path("lorebook_sync.json")
MAX_BYTES = 64 * 1024 * 1024
MAX_FILES = 1000
HEADER = "X-Samurai Forge-Key"


def _config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(key, url=""):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({"key": key, "url": url.strip().rstrip("/")}, indent=1), encoding="utf-8")
    try:
        CONFIG.chmod(0o600)
    except OSError:
        pass


def _allowed(request):
    key = _config().get("key") or ""
    return not key or request.headers.get(HEADER, "") == key


def _local_books():
    return {path.name: path.stat().st_mtime for path in folder().glob("*.json") if NAME.match(path.name) and path.name != "manifest.json"} if folder().is_dir() else {}


def _archive(names):
    if not isinstance(names, dict):
        names = {name: (folder() / name).stat().st_mtime for name in names}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("manifest.json", json.dumps({"books": names}))
        for name in names:
            bundle.write(folder() / name, name)
    buffer.seek(0)
    return buffer


def _merge(data):
    """Write the files whose archived copy is newer than the local one; return (written, skipped)."""
    written, skipped = [], []
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        names = [entry.filename for entry in bundle.infolist() if NAME.match(entry.filename) and entry.filename != "manifest.json"][:MAX_FILES]
        manifest = {}
        if "manifest.json" in bundle.namelist():
            manifest = json.loads(bundle.read("manifest.json")).get("books") or {}
        FOLDER.mkdir(parents=True, exist_ok=True)
        for name in names:
            if "/" in name or "\\" in name:
                continue
            remote = float(manifest.get(name) or 0)
            target = FOLDER / name
            if target.exists() and target.stat().st_mtime >= remote:
                skipped.append(name)
                continue
            target.write_bytes(bundle.read(name))
            if remote:
                target.touch()
                os.utime(target, (remote, remote))
            written.append(name)
    return written, skipped


async def _fetch(url, key, limit=MAX_BYTES):
    headers = {HEADER: key} if key else {}
    timeout = aiohttp.ClientTimeout(total=120)
    async with aiohttp.ClientSession(timeout=timeout) as session, session.get(url, headers=headers) as response:
        if response.status == 401:
            raise ValueError("The other instance rejected the key.")
        if response.status != 200:
            raise ValueError(f"The other instance answered {response.status}.")
        if response.content_length and response.content_length > limit:
            raise ValueError("The other instance sent more than 64 MB.")
        return await response.read()


async def _send(url, key, data):
    headers = {HEADER: key} if key else {}
    timeout = aiohttp.ClientTimeout(total=120)
    async with aiohttp.ClientSession(timeout=timeout) as session, session.post(url, data=data, headers=headers) as response:
        body = await response.json(content_type=None)
        if response.status == 401:
            raise ValueError("The other instance rejected the key.")
        if response.status != 200:
            raise ValueError(body.get("error") or f"The other instance answered {response.status}.")
        return body


def _peer(url, key=""):
    url = url.strip().rstrip("/")
    require_secure_url(url, key)
    return url


def _key_for(url, given=""):
    """The key for this peer: the one the caller sent, or the stored one only for the stored address."""
    given = (given or "").strip()
    if given:
        return given
    config = _config()
    return (config.get("key") or "") if (config.get("url") or "").rstrip("/") == url.rstrip("/") else ""


@PromptServer.instance.routes.get("/samuraiforge/lorebooks/server")
async def _server(request):
    return web.json_response({"key_set": bool(_config().get("key")), "books": len(_local_books())})


@PromptServer.instance.routes.post("/samuraiforge/lorebooks/server")
async def _set_server(request):
    body = await request.json()
    # the key is stored with its address, so it is only ever sent back to that instance
    _save(str(body.get("key") or "").strip(), str(body.get("url") or ""))
    return web.json_response({"ok": True, "key_set": bool(_config().get("key"))})


@PromptServer.instance.routes.get("/samuraiforge/lorebooks/export")
async def _export(request):
    if not _allowed(request):
        return web.json_response({"error": "wrong key"}, status=401)
    books = _local_books()
    if not books:
        return web.json_response({"error": "this instance has no lorebooks"}, status=400)
    return web.json_response({"books": books})


@PromptServer.instance.routes.post("/samuraiforge/lorebooks/import")
async def _import(request):
    if not _allowed(request):
        return web.json_response({"error": "wrong key"}, status=401)
    data = await request.read()
    if len(data) > MAX_BYTES:
        return web.json_response({"error": "archive larger than 64 MB"}, status=400)
    try:
        written, skipped = _merge(data)
    except (zipfile.BadZipFile, ValueError, OSError) as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"written": written, "skipped": skipped})


@PromptServer.instance.routes.get("/samuraiforge/lorebooks/download")
async def _download(request):
    """The books this instance has, as a zip, straight to the browser."""
    books = _local_books()
    if not books:
        return web.json_response({"error": "this instance has no lorebooks"}, status=400)
    return web.Response(body=_archive(list(books)).read(), content_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="samuraiforge_lorebooks.zip"'})


@PromptServer.instance.routes.post("/samuraiforge/lorebooks/push")
async def _push(request):
    """Upload a browser-provided zip; used only for a manual file transfer."""
    if not _allowed(request):
        return web.json_response({"error": "wrong key"}, status=401)
    data = await request.read()
    try:
        written, skipped = _merge(data)
    except (zipfile.BadZipFile, ValueError, OSError) as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"written": written, "skipped": skipped})


@PromptServer.instance.routes.post("/samuraiforge/lorebooks/sync")
async def _sync(request):
    body = await request.json()
    url, key, direction = str(body.get("url") or ""), str(body.get("key") or ""), str(body.get("direction") or "both")
    url = _peer(url, key)
    key = _key_for(url, key)
    if direction not in ("pull", "push", "both"):
        return web.json_response({"error": "direction must be pull, push or both"}, status=400)
    report = {"pulled": [], "pushed": [], "skipped": []}
    try:
        if direction in ("both", "pull"):
            data = await _fetch(url + "/samuraiforge/lorebooks/download", key)
            written, skipped = _merge(data)
            report["pulled"], report["skipped"] = written, skipped
        if direction in ("both", "push"):
            mine = _local_books()
            if mine:
                result = await _send(url + "/samuraiforge/lorebooks/import", key, _archive(list(mine)).read())
                report["pushed"] = result.get("written") or []
    except Exception as error:  # noqa: BLE001 - report the real reason to the page
        import traceback
        traceback.print_exc()
        return web.json_response({"error": f"{type(error).__name__}: {error}", **report}, status=400)
    return web.json_response({**report, "ok": True, "at": time.time()})


NODES = []
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

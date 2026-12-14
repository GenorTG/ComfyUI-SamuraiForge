"""Local-only store for saved prompts and plans, with peer sync.

Nothing here is tracked by git. The browser sends the text; the server only
stores and lists files by name, never interpreting their contents.
"""
import io
import json
import os
import re
import time
import zipfile

import aiohttp
from .. import data_store
from .net_guard import require_secure_url
from aiohttp import web
from server import PromptServer

USER = data_store.ROOT
ROOT = USER / "saved_prompts"
KINDS = ("prompts", "plans")
NAME = re.compile(r"^[\w .()-]+\.json$")
CONFIG = USER / "prompt_sync.json"
MAX_BYTES = 32 * 1024 * 1024
MAX_FILES = 1000
HEADER = "X-Samurai Forge-Key"


def _config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _allowed(request):
    key = _config().get("key") or ""
    return not key or request.headers.get(HEADER, "") == key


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


def _archive(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        manifest = {}
        for kind, names in entries.items():
            for name in names:
                path = _folder(kind) / name
                if path.is_file():
                    bundle.write(path, f"{kind}/{name}")
                    manifest[f"{kind}/{name}"] = path.stat().st_mtime
        bundle.writestr("manifest.json", json.dumps(manifest))
    buffer.seek(0)
    return buffer


def _merge(data):
    written, skipped = [], []
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        names = [n for n in bundle.namelist() if n != "manifest.json" and n.count("/") == 1][:MAX_FILES]
        manifest = {}
        if "manifest.json" in bundle.namelist():
            loaded = json.loads(bundle.read("manifest.json"))
            if isinstance(loaded, dict):
                manifest = loaded
        for entry in names:
            kind, name = entry.split("/", 1)
            if kind not in KINDS or not NAME.match(name):
                continue
            remote = float(manifest.get(entry) or 0)
            target = _folder(kind) / name
            if target.exists() and target.stat().st_mtime >= remote:
                skipped.append(entry)
                continue
            target.write_bytes(bundle.read(entry))
            if remote:
                os.utime(target, (remote, remote))
            written.append(entry)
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
            raise ValueError("The other instance sent more than 32 MB.")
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


@PromptServer.instance.routes.get("/samuraiforge/prompts/server")
async def _server(request):
    return web.json_response({"key_set": bool(_config().get("key")),
                              "counts": {kind: len(_files(kind)) for kind in KINDS}})


@PromptServer.instance.routes.post("/samuraiforge/prompts/server")
async def _set_server(request):
    body = await request.json()
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    # stored with its address, so the key is only ever sent back to that instance
    CONFIG.write_text(json.dumps({"key": str(body.get("key") or "").strip(),
                                  "url": str(body.get("url") or "").strip().rstrip("/")}, indent=1), encoding="utf-8")
    try:
        CONFIG.chmod(0o600)
    except OSError:
        pass
    return web.json_response({"ok": True, "key_set": bool(_config().get("key"))})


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


@PromptServer.instance.routes.get("/samuraiforge/prompts/download")
async def _download(request):
    if not _allowed(request):
        return web.json_response({"error": "wrong key"}, status=401)
    entries = {kind: list(_files(kind)) for kind in KINDS}
    # an empty store is not an error: a peer pulling from a fresh instance gets an empty bundle
    return web.Response(body=_archive(entries).read(), content_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="samuraiforge_prompts.zip"'})


@PromptServer.instance.routes.post("/samuraiforge/prompts/import")
async def _import(request):
    if not _allowed(request):
        return web.json_response({"error": "wrong key"}, status=401)
    data = await request.read()
    if len(data) > MAX_BYTES:
        return web.json_response({"error": "archive larger than 32 MB"}, status=400)
    try:
        written, skipped = _merge(data)
    except (zipfile.BadZipFile, ValueError, OSError) as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"written": written, "skipped": skipped})


@PromptServer.instance.routes.post("/samuraiforge/prompts/sync")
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
            written, skipped = _merge(await _fetch(url + "/samuraiforge/prompts/download", key))
            report["pulled"], report["skipped"] = written, skipped
        if direction in ("both", "push"):
            entries = {kind: list(_files(kind)) for kind in KINDS}
            if any(entries.values()):
                result = await _send(url + "/samuraiforge/prompts/import", key, _archive(entries).read())
                report["pushed"] = result.get("written") or []
    except (aiohttp.ClientError, ValueError, zipfile.BadZipFile, OSError) as error:
        return web.json_response({"error": str(error), **report}, status=400)
    return web.json_response({**report, "ok": True, "at": time.time()})


NODES = []
NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

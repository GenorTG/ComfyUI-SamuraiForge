"""Named external endpoint connections for the writer: address, key, kind, model and sampling mode.

Profiles live in the Samurai Forge data folder under `models/`, so they travel between machines. The key is stored
encrypted (Fernet) with a secret that sits beside the profiles; the plain key only ever reaches the local page that
asks for it. `.env.katannaapi` in the pack can provide a key and endpoint for the "from .env" button.
"""
import os
from pathlib import Path

from aiohttp import web
from server import PromptServer

from .. import data_store

try:
    from cryptography.fernet import Fernet
except ImportError:  # a stripped environment still saves, just unencrypted
    Fernet = None

STORE = data_store.path("writer_api_profiles.json")
SECRET = data_store.path("api_profiles.key")
ENV_FILE = Path(__file__).resolve().parent.parent / ".env.katannaapi"
TYPES = ("auto", "chat completions", "anthropic")
SAMPLING = ("node", "provider")
NONE = "— no profile —"
ENV_NAMES = {"url": ("api_endpoint", "api_url", "endpoint", "base_url", "url"),
             "key": ("api_key", "key", "token", "api_token")}


def _fernet():
    if Fernet is None:
        return None
    if not SECRET.is_file():
        SECRET.parent.mkdir(parents=True, exist_ok=True)
        SECRET.write_bytes(Fernet.generate_key())
        os.chmod(SECRET, 0o600)
    return Fernet(SECRET.read_bytes().strip())


def hide(value):
    if not value:
        return value
    fernet = _fernet()
    if fernet is None:
        return value
    return "enc:" + fernet.encrypt(value.encode()).decode()


def show(value):
    if not value:
        return ""
    if not value.startswith("enc:"):
        return value
    fernet = _fernet()
    if fernet is None:
        return value
    try:
        return fernet.decrypt(value[4:].encode()).decode()
    except Exception:
        return ""


def _read():
    data = data_store.read_json(STORE)
    profiles = data.get("profiles") if isinstance(data, dict) else None
    return profiles if isinstance(profiles, dict) else {}


def _write(profiles):
    data_store.write_json(STORE, {"profiles": profiles})


def env_defaults():
    """The endpoint and key from the pack's `.env.katannaapi`, for the button that fills them in."""
    found = {"url": "", "key": "", "file": ENV_FILE.name}
    if not ENV_FILE.is_file():
        return found
    pairs = {}
    for line in ENV_FILE.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        pairs[name.strip().lower()] = value.strip().strip('"').strip("'")
    for field, names in ENV_NAMES.items():
        found[field] = next((pairs[name] for name in names if pairs.get(name)), "")
    return found


def listing():
    profiles = {}
    dirty = False
    for name, entry in _read().items():
        entry = dict(entry) if isinstance(entry, dict) else {}
        plain = entry.pop("key", "")
        if plain:  # the first read of an older profile encrypts what it holds
            entry["key_enc"] = hide(plain)
            dirty = True
        # the key never leaves the server: the page only needs to know that one is stored
        profiles[name] = {"url": entry.get("url", ""), "has_key": bool(entry.get("key_enc")),
                          "type": entry.get("type", "auto"), "model": entry.get("model", ""),
                          "sampling": entry.get("sampling") if entry.get("sampling") in SAMPLING else "node"}
    if dirty:
        _write(profiles)
    # the env file's key is served only by the loopback-only /env route
    env = env_defaults()
    env["has_key"] = bool(env.pop("key", ""))
    return {"profiles": profiles, "none": NONE, "env": env}


def save(body):
    name = str(body.get("name") or "").strip()
    if not name:
        raise ValueError("Give the profile a name.")
    url = str(body.get("url") or "").strip()
    if not url:
        raise ValueError("An endpoint address is required.")
    kind = str(body.get("type") or "auto").strip()
    sampling = str(body.get("sampling") or "node").strip()
    profiles = _read()
    for entry in profiles.values():  # fold anything still plaintext
        if isinstance(entry, dict) and entry.pop("key", ""):
            entry["key_enc"] = hide(entry["key"])
    key = str(body.get("key") or "").strip()
    if not key:  # editing a profile without retyping the key keeps the stored one
        key = show((profiles.get(name[:60]) or {}).get("key_enc", ""))
    profiles[name[:60]] = {"url": url, "key_enc": hide(key),
                           "type": kind if kind in TYPES else "auto", "model": str(body.get("model") or "").strip(),
                           "sampling": sampling if sampling in SAMPLING else "node"}
    _write(profiles)
    return name[:60]


def only_name():
    """The one saved profile, or "" - a masked workflow with no profile picked falls back to it."""
    names = list(_read())
    return names[0] if len(names) == 1 else ""


def key_for(name):
    """The decrypted key of a profile; the node only keeps a mask so no secret reaches the workflow file."""
    entry = _read().get(name or "")
    if not isinstance(entry, dict):
        return ""
    return show(entry.get("key_enc", ""))


def saved(name):
    """The whole profile (key decrypted), so a workflow that only names it runs without the frontend applying it."""
    entry = _read().get(name or "")
    if not isinstance(entry, dict):
        return {}
    return {"url": str(entry.get("url") or ""), "key": show(entry.get("key_enc", "")),
            "type": entry.get("type") if entry.get("type") in TYPES else "auto",
            "model": str(entry.get("model") or ""),
            "sampling": entry.get("sampling") if entry.get("sampling") in SAMPLING else "node"}


def key_for_url(name, url):
    """The profile's key only for the address it was saved for; another host never receives it."""
    entry = saved(name)
    if not entry or not entry.get("key"):
        return ""
    wanted = (entry.get("url") or "").strip().rstrip("/")
    given = (url or "").strip().rstrip("/")
    return entry["key"] if wanted and wanted == given else ""


def is_loopback(request):
    """True for a caller on this machine: the secret-bearing routes are for the local page only."""
    peer = request.remote or ""
    return peer in ("127.0.0.1", "::1", "localhost")


def delete(name):
    profiles = _read()
    if profiles.pop(name, None) is None:
        return False
    _write(profiles)
    return True


routes = PromptServer.instance.routes


@routes.get("/samuraiforge/v2/api-profiles")
async def _list(request):
    return web.json_response(listing())


@routes.get("/samuraiforge/v2/api-profiles/env")
async def _env(request):
    # the env file holds a plaintext key: only the local page may read it
    if not is_loopback(request):
        return web.json_response({"error": "The env key is only readable on this machine."}, status=403)
    return web.json_response(env_defaults())


@routes.post("/samuraiforge/v2/api-profiles")
async def _save(request):
    try:
        name = save(await request.json())
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({**listing(), "saved": name})


@routes.delete("/samuraiforge/v2/api-profiles")
async def _delete(request):
    if not delete(request.query.get("name", "")):
        return web.json_response({"error": "No such profile."}, status=404)
    return web.json_response(listing())


NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

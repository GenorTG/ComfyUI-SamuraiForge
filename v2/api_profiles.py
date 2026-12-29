"""Named external endpoint connections for the writer: address, key, kind, model and sampling mode.

Profiles live in the Samurai Forge data folder under `models/`, so they travel between machines. The key is stored
encrypted (Fernet) with a secret that sits beside the profiles and is never sent back to the page. A workflow only names
its profile: a key typed into an older workflow is moved into a profile before a run, so no picture's metadata holds it.
`.env.katannaapi` in the pack can provide a key and endpoint for the "from .env" button.
"""
import json
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import web
from server import PromptServer

from .. import data_store
from ..console import say

try:
    from cryptography.fernet import Fernet
except ImportError:  # a stripped environment still saves, just unencrypted
    Fernet = None

STORE = data_store.path("writer_api_profiles.json")
SECRET = data_store.path("api_profiles.key")
ENV_FILE = Path(__file__).resolve().parent.parent / ".env.katannaapi"
TYPES = ("auto", "chat completions", "anthropic")
SAMPLING = ("node", "provider")
# what the model can look at; a server that turns a video down gets still frames all the same
SEES = ("video", "pictures", "text")
NONE = "— no profile —"
MASK = "*****"
ENV_NAMES = {"url": ("api_endpoint", "api_url", "endpoint", "base_url", "url"),
             "key": ("api_key", "key", "token", "api_token")}


def _fernet():
    if Fernet is None:
        return None
    if not SECRET.is_file():
        data_store.write_text(SECRET, Fernet.generate_key().decode())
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
    profiles = profiles if isinstance(profiles, dict) else {}
    plain = [entry for entry in profiles.values() if isinstance(entry, dict) and "key" in entry]
    for entry in plain:  # an older profile holds its key as typed
        key = entry.pop("key")
        if key:
            entry["key_enc"] = hide(key)
    if plain and Fernet is not None:
        _write(profiles)
    return profiles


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
    for name, entry in _read().items():
        entry = entry if isinstance(entry, dict) else {}
        # the key never leaves the server: the page only needs to know that one is stored
        profiles[name] = {"url": entry.get("url", ""), "has_key": bool(entry.get("key_enc")),
                          "type": entry.get("type", "auto"), "model": entry.get("model", ""),
                          "sampling": entry.get("sampling") if entry.get("sampling") in SAMPLING else "node", "sees": _sees(entry)}
    # the env file's key stays on the server too: the page only asks for it to be used
    env = env_defaults()
    env["has_key"] = bool(env.pop("key", ""))
    return {"profiles": profiles, "none": NONE, "env": env}


def env_key(url, local):
    """The env file's key for this address: only for the one written beside it, or, when the file names none, for a caller on this machine."""
    env = env_defaults()
    allowed = _same_address(env["url"], url) if env["url"] else local
    return env["key"] if allowed else ""


def save(body, local=False):
    name = str(body.get("name") or "").strip()
    if not name:
        raise ValueError("Give the profile a name.")
    url = str(body.get("url") or "").strip()
    if not url:
        raise ValueError("An endpoint address is required.")
    kind = str(body.get("type") or "auto").strip()
    sampling = str(body.get("sampling") or "node").strip()
    profiles = _read()
    before = str(body.get("rename_from") or "").strip()
    if name[:60] != before and name[:60] in profiles and "rename_from" in body:
        raise ValueError(f'"{name[:60]}" already exists. Pick another name, or edit that one.')
    old = profiles.get(before or name[:60]) or {}
    key = str(body.get("key") or "").strip().strip("*")
    if not key and old.get("key_enc"):  # editing a profile without retyping the key keeps the stored one
        if not _same_address(old.get("url"), url):
            raise ValueError("The address changed: enter the key again, so the stored one is not sent somewhere new.")
        key = show(old["key_enc"])
    if not key and body.get("from_env"):
        key = env_key(url, local)
        if not key:
            raise ValueError("The .env key only goes to the address written beside it.")
    if key and Fernet is None:
        raise ValueError("The key cannot be encrypted: the cryptography package is missing.")
    if before:
        profiles.pop(before, None)
    profiles[name[:60]] = {"url": url, "key_enc": hide(key),
                           "type": kind if kind in TYPES else "auto", "model": str(body.get("model") or "").strip(),
                           "sampling": sampling if sampling in SAMPLING else "node", "sees": _sees(body if "sees" in body else old)}
    _write(profiles)
    return name[:60]


def _sees(entry):
    return entry.get("sees") if entry.get("sees") in SEES else "video"


def _same_address(one, other):
    return (one or "").strip().rstrip("/") == (other or "").strip().rstrip("/")


def adopt(body):
    """The profile for a connection typed into a workflow: the one that already holds it, or a new one named after its host."""
    url, key = str(body.get("url") or "").strip(), str(body.get("key") or "").strip().strip("*")
    profiles = _read()
    for name in profiles:
        entry = saved(name)
        if _same_address(entry["url"], url) and (not key or entry["key"] == key):
            return name
    host = urlsplit(url if "//" in url else f"//{url}").hostname or "API"
    name, number = host[:50], 2
    while name in profiles:
        name, number = f"{host[:50]} {number}", number + 1
    return save({**body, "name": name, "key": key})


def _typed(entry):
    """Whether these writer settings hold a key of their own."""
    return isinstance(entry, dict) and isinstance(entry.get("api_key"), str) and bool(entry["api_key"].strip().strip("*"))


def _move_key(entry, found):
    if not str(entry.get("api_url") or "").strip():
        # a key without an address belongs to no endpoint; the picked profile brings its own
        found.add(entry["api_key"])
        entry["api_key"] = ""
        return
    entry["api_profile"] = adopt({"url": entry["api_url"], "key": entry["api_key"], "type": entry.get("api_type"), "sampling": entry.get("api_sampling"),
                                  "model": entry.get("api_model_custom") or (entry.get("api_model") if entry.get("api_model") != "auto" else "")})
    found.add(entry["api_key"])
    entry["api_key"] = MASK


def _without(value, keys):
    if isinstance(value, str):
        for key in keys:
            # a short key could also be a word of the prompt
            value = MASK if value == key else value.replace(key, MASK) if len(key) >= 12 else value
        return value
    if isinstance(value, list):
        return [_without(entry, keys) for entry in value]
    if isinstance(value, dict):
        return {name: _without(entry, keys) for name, entry in value.items()}
    return value


def keep_keys_out(prompt):
    """Before a run: typed keys go into profiles, so neither the history nor a saved picture's metadata holds one."""
    found = set()
    for node in (prompt.get("prompt") or {}).values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        if not isinstance(inputs, dict) or not str(node.get("class_type", "")).startswith("SAMURAI"):
            continue
        try:
            if _typed(inputs):
                _move_key(inputs, found)
            if node["class_type"] == "SAMURAI_V2_H3_DIRECTOR" and isinstance(inputs.get("settings"), str):
                settings = json.loads(inputs["settings"] or "{}")
                if _typed(settings.get("writer")):
                    _move_key(settings["writer"], found)
                    inputs["settings"] = json.dumps(settings)
        except ValueError as error:
            say(f"API key not moved into a profile: {error}", "warn")
    if found:
        prompt["extra_data"] = _without(prompt.get("extra_data"), found)
        say("moved an API key out of the workflow into an encrypted API profile.")
    return prompt


PromptServer.instance.add_on_prompt_handler(keep_keys_out)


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
            "sampling": entry.get("sampling") if entry.get("sampling") in SAMPLING else "node", "sees": _sees(entry)}


def key_for_url(name, url):
    """The profile's key only for the address it was saved for; another host never receives it."""
    entry = saved(name)
    return entry["key"] if entry and entry["url"] and _same_address(entry["url"], url) else ""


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


@routes.post("/samuraiforge/v2/api-profiles")
async def _save(request):
    try:
        name = save(await request.json(), is_loopback(request))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({**listing(), "saved": name})


@routes.post("/samuraiforge/v2/api-profiles/adopt")
async def _adopt(request):
    try:
        name = adopt(await request.json())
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

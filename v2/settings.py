"""Pack-wide settings from the sidebar's Settings tab, kept in the Samurai Forge data folder."""
from aiohttp import web
from server import PromptServer

from .. import data_store

STORE = data_store.path("settings.json")
# auto_lora_shortlist: how many of the closest LoRAs the writer is shown; the models are "" for the one picked in the chat
DEFAULTS = {"auto_lora_shortlist": 12, "check_model": "", "chat_model": ""}


def load():
    stored = data_store.read_json(STORE)
    return {name: stored.get(name, value) for name, value in DEFAULTS.items()}


routes = PromptServer.instance.routes


@routes.get("/samuraiforge/v2/settings")
async def _get(request):
    return web.json_response(load())


@routes.post("/samuraiforge/v2/settings")
async def _set(request):
    body = await request.json()
    current = load()
    if "auto_lora_shortlist" in body:
        current["auto_lora_shortlist"] = max(1, min(50, int(body["auto_lora_shortlist"])))
    for name in ("check_model", "chat_model"):
        if name in body:
            current[name] = str(body[name] or "")
    data_store.write_json(STORE, current)
    return web.json_response(current)

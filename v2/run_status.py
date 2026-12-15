"""What the running prompt is doing, readable by any client.

ComfyUI sends `executing`, `progress` and this pack's text events only to the client that queued the
prompt, so a phone or a second browser cannot tell what a run started elsewhere is doing. This keeps the
latest run's state in memory (no files, no secrets) and `GET /samuraiforge/live/status` returns it next to
the `/samuraiforge/live` frames, which carry the same `prompt_id`.
"""
import json
import time

from aiohttp import web
from server import PromptServer

PREFIX = "/samuraiforge"
EVENT_PREFIX = "samuraiforge."
MAX_TEXTS = 40
MAX_TEXT = 4000
routes = PromptServer.instance.routes

RUN = {}


def _fresh(prompt_id):
    return {"prompt_id": prompt_id, "state": "running", "node": None, "value": 0, "max": 0,
            "started": time.time(), "updated": time.time(), "texts": [], "clips": []}


def _text_of(payload):
    for key in ("text", "prompt", "message"):
        if isinstance(payload.get(key), str) and payload[key].strip():
            return payload[key]
    return json.dumps(payload, default=str)


def record(event, data):
    """Mirror one outgoing socket message into RUN. Never raises into the server."""
    if not isinstance(data, dict):
        return
    pid = data.get("prompt_id")
    if event == "execution_start":
        RUN.clear()
        RUN.update(_fresh(pid))
        return
    if pid and RUN.get("prompt_id") not in (None, pid) and event not in ("status",):
        if event in ("executing", "progress", "progress_state", "execution_cached"):
            RUN.clear()
            RUN.update(_fresh(pid))
    if not RUN:
        return
    RUN["updated"] = time.time()
    if event == "executing":
        RUN["node"] = data.get("node")
        RUN["value"] = RUN["max"] = 0
        if data.get("node") is None and data.get("prompt_id") == RUN.get("prompt_id"):
            RUN["state"] = "done"
    elif event == "progress":
        RUN.update(node=data.get("node", RUN["node"]), value=int(data.get("value") or 0), max=int(data.get("max") or 0))
    elif event == "progress_state":
        for node_id, state in (data.get("nodes") or {}).items():
            if state.get("state") == "running":
                RUN.update(node=state.get("display_node_id") or node_id, value=int(state.get("value") or 0), max=int(state.get("max") or 0))
    elif event == "execution_success":
        RUN["state"] = "done"
    elif event == "execution_error":
        RUN.update(state="failed", error=str(data.get("exception_message") or data.get("exception_type") or "error")[:400])
    elif event == "execution_interrupted":
        RUN["state"] = "interrupted"
    elif event == "executed":
        texts = (data.get("output") or {}).get("text")
        for text in texts if isinstance(texts, list) else []:
            if isinstance(text, str) and text.strip():
                RUN["texts"] = (RUN["texts"] + [{"kind": "text", "node": data.get("node"), "text": text[:MAX_TEXT]}])[-MAX_TEXTS:]
    elif event.startswith(EVENT_PREFIX):
        kind = event[len(EVENT_PREFIX):]
        if kind == "preview":
            return
        if kind == "v2.clip":
            RUN["clips"] = (RUN["clips"] + [{key: data.get(key) for key in ("filename", "subfolder", "type", "index")}])[-MAX_TEXTS:]
            return
        RUN["texts"] = (RUN["texts"] + [{"kind": kind, "node": data.get("node"), "text": _text_of(data)[:MAX_TEXT]}])[-MAX_TEXTS:]


def _install():
    server = PromptServer.instance
    if getattr(server.send_sync, "_samuraiforge_status", False):
        return
    original = server.send_sync

    def send_sync(event, data, sid=None):
        try:
            record(event, data)
        except Exception:
            pass
        return original(event, data, sid)

    send_sync._samuraiforge_status = True
    server.send_sync = send_sync


def _node_title(prompt_id, node):
    """Class and title of the running node, from the queued prompt (the same data /queue already serves)."""
    if node is None:
        return None, None
    try:
        running, _ = PromptServer.instance.prompt_queue.get_current_queue_volatile()
    except Exception:
        return None, None
    for item in running:
        if item[1] == prompt_id:
            entry = (item[2] or {}).get(str(node)) or {}
            return entry.get("class_type"), (entry.get("_meta") or {}).get("title")
    return None, None


@routes.get(f"{PREFIX}/live/status")
async def status(request):
    if not RUN:
        return web.json_response({"prompt_id": None, "state": "idle", "texts": [], "clips": []}, headers={"Cache-Control": "no-store"})
    body = dict(RUN)
    body["node_class"], body["node_title"] = _node_title(RUN.get("prompt_id"), RUN.get("node"))
    body["now"] = time.time()
    return web.json_response(body, headers={"Cache-Control": "no-store"})


_install()

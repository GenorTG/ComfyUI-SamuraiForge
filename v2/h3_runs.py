"""Long H3 videos: every part's take saved to disk, and the page asked about it.

A take is the sampled latent (a few megabytes) plus the prompt and seed that made it; reusing one only decodes it again.
Its file is named after everything that shaped it, so a changed part renders again, its old take stays, and
changing the settings back finds it.
"""
import hashlib
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

import torch
from aiohttp import web
from server import PromptServer

import comfy.model_management
import comfy.utils
import folder_paths

from ..console import say

RUNS = "samuraiforge_runs"
MEDIA = ("first_frame", "last_frame", "reference_images", "reference_video", "reference_videos", "reference_audio",
         "reference_audios", "reference_video_audio", "reference_video_audios", "lead_video", "lead_audio")
# node id: the review the page has not answered yet
_waiting = {}
# node id: the model that checks its Director's runs, as the chat names it: the one picked in the Director, else its writer
checkers = {}
# run name: changes when a run ends with parts left, so queueing the same graph again runs it
unfinished = {}


def folder(run_name):
    name = run_name.strip()
    if not name:
        return None
    if not re.fullmatch(r"\w[\w .()-]*", name):
        raise ValueError("run_name takes letters, digits, spaces, dots, dashes, underscores and brackets.")
    # takes are a cache, not a result: temp, so output stays pictures and videos and ComfyUI clears them on start
    path = Path(folder_paths.get_temp_directory()) / RUNS / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _feed(digest, value):
    if torch.is_tensor(value):
        # about a million values spread over the whole tensor: a reference video is gigabytes
        flat = value.flatten()
        sample = flat[::max(1, flat.numel() // 1_000_000) | 1].detach().cpu().float()
        digest.update(f"{tuple(value.shape)}".encode())
        digest.update(sample.numpy().tobytes())
    elif isinstance(value, dict):
        for key in sorted(value, key=str):
            digest.update(str(key).encode())
            _feed(digest, value[key])
    elif isinstance(value, (list, tuple)):
        digest.update(f"[{len(value)}]".encode())
        for item in value:
            _feed(digest, item)
    else:
        digest.update(json.dumps(value, default=str).encode())
    digest.update(b"\0")


def digest(*values):
    """A short name for these values: the same for the same ones."""
    result = hashlib.sha256()
    for value in values:
        _feed(result, value)
    return result.hexdigest()


def fingerprint(pipe, part, previous_take, end_anchor, round_id=""):
    """Everything that shapes one part. The Sampling Settings and LoRA seeds are left out: they are randomized between
    queues, and a stopped run goes on with the takes it has. A part's own seed counts, and so does the round (see `round_of`)."""
    settings = pipe["settings"]
    sampling = {stage: {key: value for key, value in values.items() if key != "seed"}
                for stage, values in settings["sampling"].items()}
    shared = {name: settings.get(name) for name in ("models", "single_loras", "references")}
    # which pass the soundtrack comes from is read at decode, from the take's saved latents
    shared["upscale"] = {key: value for key, value in settings.get("upscale", {}).items() if key != "audio_from"}
    # how parts are joined can change without rendering them again
    shared["continuity"] = {key: value for key, value in settings.get("continuity", {}).items()
                            if key in ("mode", "carried_frames", "anchor_color", "memory_frames")}
    shared["sampling"] = sampling
    shared["story"] = settings["parts"].get("story", "")
    shared["loras"] = {key: value for key, value in settings.get("loras", {}).items() if key != "seed"}
    shared["prompt"] = {key: value for key, value in settings.get("prompt", {}).items() if key != "text"}
    shared["format"] = {key: value for key, value in settings["format"].items() if key not in ("frames", "seconds", "requested_seconds")}
    held = pipe["artifacts"].get("timeline_media") or {}
    return digest([shared, part, previous_take, end_anchor, round_id], {name: pipe["artifacts"].get(name) for name in MEDIA},
                  [held.get(guide["media"]) for guide in part.get("guides", [])])


def whole(pipe, joined):
    """What a run was asked for, without its seeds: the parts, and everything that only changes how they are joined."""
    plan = pipe["settings"]["parts"]["plan"]
    return digest([[fingerprint(pipe, part, None, False) for part in plan], pipe["settings"].get("continuity"), pipe["settings"].get("decode"),
                   pipe["settings"].get("upscale", {}).get("audio_from"), joined])


def round_of(path, asked, seeds):
    """The round a run's takes belong to. A finished run asked for again with other seeds is a new video, so it starts a new round;
    a stopped or an edited one keeps its round and the takes in it."""
    file = path / "run.json"
    state = json.loads(file.read_text(encoding="utf-8")) if file.is_file() else {"round": uuid.uuid4().hex}
    if state.get("finished") == asked and state["seeds"] != seeds:
        state = {"round": uuid.uuid4().hex}
    _write_record(file, state)
    return state["round"]


def finish(path, round_id, asked, seeds):
    _write_record(path / "run.json", {"round": round_id, "finished": asked, "seeds": seeds})


def _files(path, index, key):
    stem = f"part_{index + 1:03}_{key[:16]}"
    return path / f"{stem}.json", path / f"{stem}.safetensors"


def _write_record(file, record):
    partial = file.with_suffix(".json.tmp")
    partial.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(partial, file)


def save(path, index, key, record, tensors):
    record_file, tensor_file = _files(path, index, key)
    # the record goes last: a take without one was cut off while saving and renders again
    record_file.unlink(missing_ok=True)
    comfy.utils.save_torch_file({name: value.detach().cpu().contiguous() for name, value in tensors.items()}, str(tensor_file))
    _write_record(record_file, record)


def load(path, index, key):
    """(record, tensors) of a saved take, or None."""
    record_file, tensor_file = _files(path, index, key)
    if not record_file.is_file() or not tensor_file.is_file():
        return None
    return json.loads(record_file.read_text(encoding="utf-8")), comfy.utils.load_torch_file(str(tensor_file), safe_load=True)


def approve(path, index, key, record):
    _write_record(_files(path, index, key)[0], dict(record, approved=True))


def criticism(what, rejected, change):
    """What the writer is told after the user turned a plan or a prompt down."""
    if not change.strip():
        return ""
    return (f"The user rejected this {what}:\n{rejected}\n\nWhat is wrong with it and how it must be instead, which counts above everything else here: "
            f"{change.strip()}\nWrite a new {what} that fixes exactly this and keeps what was right.")


def watched():
    """Whether the run was queued from a ComfyUI page that is open now: only that page can answer a question.
    A run queued over the API or from a closed page goes straight through, as if every question was accepted."""
    server = PromptServer.instance
    return server.client_id is not None and server.client_id in server.sockets


# how often the chat may send one plan or prompt back
CHAT_REWRITES = 2


def ask(node_id, payload, unattended=None):
    """Shows a part on the page that queued the run and waits for the answer. Cancelling the run ends the wait.

    `unattended` is the answer when only the chat was asked and its page went away or never replied."""
    if "check" in payload:
        payload = dict(payload, check=dict(payload["check"], model=checkers.get(str(node_id), "")))
    slot = {"event": threading.Event(), "reply": None, "client": PromptServer.instance.client_id,
            "payload": dict(payload, node=str(node_id), token=uuid.uuid4().hex, prompt_id=getattr(PromptServer.instance, "last_prompt_id", None))}
    _waiting[str(node_id)] = slot
    PromptServer.instance.send_sync("samuraiforge.v2.review", slot["payload"], PromptServer.instance.client_id)
    stage = payload.get("stage")
    part = f"part {payload.get('index', 0) + 1} of {payload.get('total', 1)}"
    what = ("the edit" if stage == "edit" else "the plan" if stage == "plan" else "the written prompt" if stage == "prompt" and payload.get("total", 1) == 1
            else f"the prompt of {part}" if stage == "prompt" else f"the finished {part}")
    waiting = (f"the chat check of {what} (the model picked in the Director, else its own writer; the chat's model for a Prompt Writer)" if "check" in payload and not payload.get("ask_user")
               else f"you to review {what} on the page")
    who = payload.get("who", "Director")
    tell(node_id, f"{who}: waiting for {waiting}.")
    began = seen = told = time.monotonic()
    try:
        while not slot["event"].wait(0.5):
            comfy.model_management.throw_exception_if_processing_interrupted()
            now = time.monotonic()
            # a page that reloads is back within seconds
            seen = now if watched() else seen
            if unattended is not None and (now - seen > 60 or now - began > 900):
                tell(node_id, f"{who}: no answer about {what} after {now - began:.0f}s"
                     f"{'' if now - seen <= 60 else ', the page that queued the run is gone'}; the run goes on with it unchecked.")
                return unattended
            # an API model can take minutes: a line now and then so the run does not look stuck
            if now - told >= 20:
                told = now
                tell(node_id, f"{who}: still waiting for {waiting}, {now - began:.0f}s so far.")
    finally:
        _waiting.pop(str(node_id), None)
    reply = slot["reply"]
    verdict = {"approve": "approved", "approve_all": "approved", "render": "approved", "render_all": "approved",
               "rewrite": "sent back to be written again", "stop": "stopped"}.get(reply.get("action"), reply.get("action"))
    # what the check said quotes the prompt: it goes under the node only, never into the console log
    tell(node_id, f"{who}: {what} {verdict} after {time.monotonic() - began:.0f}s.",
         (f"\n{reply['checked']}" if reply.get("checked") else "") + (f"\nWhat to change: {reply['change']}" if reply.get("change") else ""))
    return reply


def tell(node_id, text, shown_only=""):
    """A line in the console and under the Director node; `shown_only` is added under the node alone."""
    say(text)
    if node_id is not None:
        PromptServer.instance.send_progress_text(text + shown_only, str(node_id))


@PromptServer.instance.routes.get("/samuraiforge/v2/review")
async def _waiting_reviews(request):
    # a reloaded page asks for what it missed: only the page that queued the run is answered, other people's pages are not
    client = request.query.get("client")
    return web.json_response([slot["payload"] for slot in _waiting.values() if client and slot["client"] == client])


@PromptServer.instance.routes.post("/samuraiforge/v2/review")
async def _answer_review(request):
    body = await request.json()
    slot = _waiting.get(str(body.get("node")))
    if slot is None or body.get("token") != slot["payload"]["token"]:
        return web.json_response({"error": "nothing is waiting for this review"}, status=404)
    slot["reply"] = body
    slot["event"].set()
    return web.json_response({})

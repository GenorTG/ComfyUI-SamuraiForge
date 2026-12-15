"""Chat with the writer's models from the sidebar.

The page owns the conversation and, when the user turns it on, the tools that work on the open workflow; this module runs one
reply at a time and streams it. A local model stays loaded between replies and leaves the GPU as soon as a run is queued, or
after a few quiet minutes. Chats are kept in `models/SamuraiForge/chats`, encrypted with the key the API profiles use.
"""
import asyncio
import gc
import json
import queue
import re
import threading
import time

import comfy.model_management
import torch
from aiohttp import web
from server import PromptServer

from .. import data_store
from ..console import say
from . import api_profiles
from .prompting import API_FIELDS, _services, _writer_choice
from .writer_presets import DIR

GUIDE = DIR / "chat_guide.md"
# keeps to the actions and to what the pictures show far better than the writer's default does
DEFAULT_MODEL = "Gemma 4 E4B Ultra Heretic Q8"
IDLE_SECONDS = 300
CONTEXT = 16384
STOPS = ["<|im_end|>", "<turn|>", "<end_of_turn>", "<|eot_id|>", "<|end|>"]
IMAGE_TOKENS = 1100
ID = re.compile(r"^[a-z0-9]{6,40}$")
# the page runs one tool at a time: nothing written after a finished call is wanted
ACTION = re.compile(r"```action\s*\n.*?\n\s*```", re.S)


class Job:
    def __init__(self, messages, options):
        self.messages, self.options = messages, options
        self.out = queue.Queue()
        self.cancelled = threading.Event()

    def send(self, **event):
        self.out.put(event)


def _size(message):
    content = message["content"]
    if isinstance(content, str):
        return len(content) // 3 + 8
    return sum(IMAGE_TOKENS if part["type"] == "image_url" else len(part["text"]) // 3 for part in content) + 8


def fitted(messages, room):
    """The system message and as many of the newest messages as fit in `room` tokens; the last one always stays.

    When older ones are left out, the words the conversation started with are kept in front of the rest."""
    head = messages[:1] if messages and messages[0]["role"] == "system" else []
    rest = messages[len(head):]
    room -= sum(map(_size, head))
    first = ""
    if sum(map(_size, rest)) > room:
        first = rest[0]["content"]
        first = (first if isinstance(first, str) else "\n".join(part["text"] for part in first if part["type"] == "text"))[:3000]
        room -= len(first) // 3
    kept = []
    for message in reversed(rest):
        room -= _size(message)
        if kept and room < 0:
            break
        kept.append(message)
    kept.reverse()
    # a conversation starts with the user
    while len(kept) > 1 and kept[0]["role"] != "user":
        kept.pop(0)
    if first and kept[0] is not rest[0]:
        start = f"[This conversation began with the request: {first}]\n\n"
        content = kept[0]["content"]
        kept[0] = {**kept[0], "content": start + content if isinstance(content, str) else [{"type": "text", "text": start}, *content]}
    return head + kept


def _has_pictures(messages):
    return any(isinstance(message["content"], list) for message in messages)


class Engine:
    """One local model on its own thread. The writer's loader opens it and hands over; leaving the hand-over closes it."""

    def __init__(self):
        self.lock = threading.Lock()
        self.thread, self.key, self.jobs, self.current = None, None, None, None

    def submit(self, job, model):
        vision = _has_pictures(job.messages)
        with self.lock:
            # a model opened with its vision file answers plain text too; the other way round needs a reload
            if not (self.thread and self.thread.is_alive() and self.key and self.key[0] == model and (self.key[1] or not vision)):
                self._close()
                self.key, self.jobs = (model, vision), queue.Queue()
                self.thread = threading.Thread(target=self._run, args=(model, vision, self.jobs), daemon=True, name="samuraiforge-chat")
                self.thread.start()
            self.jobs.put(job)

    def release(self):
        with self.lock:
            self._close()

    def _close(self):
        if self.current:
            self.current.cancelled.set()
        while self.jobs and not self.jobs.empty():
            # asked for while the model was still loading
            waiting = self.jobs.get_nowait()
            if waiting:
                waiting.send(type="stopped")
        if self.thread and self.thread.is_alive():
            self.jobs.put(None)
            self.thread.join(30)
        self.thread = self.key = None

    def _run(self, model, vision, jobs):
        service = _services()
        try:
            config, _ = service.SAMURAI_Model().build(model, "auto", 0, "", "")
            if config.get("source") != "GGUF":
                raise ValueError("The chat runs GGUF models and API profiles. Pick a [gguf] model.")
            # what the last run left behind goes first, as it does for the writer; the queue is empty here
            comfy.model_management.unload_all_models()
            gc.collect()
            comfy.model_management.soft_empty_cache()
            blank = torch.zeros(1, 64, 64, 3) if vision else None
            with torch.inference_mode():
                service.SAMURAI_PromptEnhancer()._generate(
                    full_prompt="", system_prompt="", user_prompt="", mode="inputs" if vision else "text_only", engine="gguf",
                    model_name=config.get("gguf_model", "auto"), quantization=config.get("quantization", "auto"), context_size=CONTEXT,
                    gpu_layers=config.get("gpu_layers", -1), batch_size=config.get("batch_size", 2048), ubatch_size=config.get("ubatch_size", 512),
                    kv_cache_type=config.get("kv_cache_type", "f16"), offload_kqv=config.get("offload_kqv", True), swa_full=config.get("swa_full", False),
                    flash_attn=config.get("flash_attn", "auto"), max_tokens=512, temperature=.7, top_p=.9, top_k=30, min_p=.04, num_beams=1,
                    repetition_penalty=1.05, presence_penalty=0, image=blank, image2=None, image3=None, video=None, frame_count=1, seed=0, clip=None,
                    local_model_path=config.get("local_model_path", ""), mmproj_path=config.get("mmproj_path", ""), disable_thinking=True,
                    auto_retry=False, converse=lambda turn: self._serve(turn, jobs, model))
        except Exception as error:  # noqa: BLE001 - whatever stopped the model is the answer the page shows
            say(f"chat model: {error}", "warn")
            while True:
                try:
                    job = jobs.get_nowait()
                except queue.Empty:
                    break
                if job:
                    job.send(type="error", text=str(error))

    def _serve(self, turn, jobs, model):
        while True:
            try:
                job = jobs.get(timeout=IDLE_SECONDS)
            except queue.Empty:
                # someone holding the lock is sending a job or closing this model
                if not self.lock.acquire(blocking=False):
                    continue
                try:
                    if not jobs.empty():
                        continue
                    self.key = None
                finally:
                    self.lock.release()
                say("chat model unloaded after a quiet while.")
                return
            if job is None:
                return
            self.current = job
            try:
                self._answer(turn, job, model)
            except Exception as error:
                job.send(type="error", text=str(error))
                raise
            finally:
                self.current = None

    @staticmethod
    def _answer(turn, job, model):
        llm, options = turn.llm, job.options
        limit = int(options.get("max_tokens", 3072))
        thinking = bool(options.get("thinking"))
        messages = fitted(job.messages, llm.n_ctx() - limit - 256)
        kwargs = {"max_tokens": limit, "temperature": float(options.get("temperature", .7)), "top_p": .9, "top_k": 30, "min_p": .04,
                  "repeat_penalty": 1.05, "stream": True}
        if turn.chat_template:
            prompt = _services().render_jinja_template([messages], chat_template=turn.chat_template, add_generation_prompt=True,
                                                       bos_token="", eos_token="", enable_thinking=thinking)[0][0]
            stream = llm.create_completion(prompt=prompt, stop=STOPS, **kwargs)
            if thinking and prompt.rstrip().endswith("<think>"):
                job.send(type="text", text="<think>")
        else:
            if "gemma" in model.lower() and messages[0]["role"] == "system":
                # its vision handler drops the system turn: fold it into the first user turn
                first = messages[1]["content"]
                parts = first if isinstance(first, list) else [{"type": "text", "text": first}]
                messages = [{"role": "user", "content": [{"type": "text", "text": messages[0]["content"] + "\n\n"}, *parts]}, *messages[2:]]
            stream = llm.create_chat_completion(messages=messages, **kwargs)
        written = ""
        started, count = time.time(), 0
        for chunk in stream:
            choice = chunk["choices"][0]
            text = choice.get("text") or choice.get("delta", {}).get("content") or ""
            written += text
            count += 1
            if text:
                job.send(type="text", text=text)
            if job.cancelled.is_set() or "```" in text and ACTION.search(written):
                break
        say(f"chat reply: {count} tokens in {time.time() - started:.1f}s.")
        job.send(type="stopped" if job.cancelled.is_set() else "done")


ENGINE = Engine()


def _leave_for_run(prompt):
    ENGINE.release()
    return prompt


# a queued run needs the whole GPU: the chat model goes before the run starts
PromptServer.instance.add_on_prompt_handler(_leave_for_run)


def _api_reply(job, profile):
    """One reply from a saved API profile, sent whole."""
    service = _services()
    try:
        choice = _writer_choice("", "auto", 0, "", "", use_api=True, api_profile=profile)
        config = {name: choice.get(name, "") for name in API_FIELDS}
        model = config.get("api_model_custom") or config.get("api_model")
        if not model or model == "auto":
            raise ValueError("This API profile has no model saved. Set one in the Prompt Writer's API settings.")
        kind = service._api_kind(config["api_url"], config["api_type"])
        messages = fitted(job.messages, 60000)
        payload = {"model": model, "max_tokens": int(job.options.get("max_tokens", 3072)), "stream": False}
        if kind == "anthropic":
            payload["system"] = "\n\n".join(message["content"] for message in messages if message["role"] == "system")
            payload["messages"] = [{"role": message["role"], "content": message["content"] if isinstance(message["content"], str) else [
                part if part["type"] == "text" else {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": part["image_url"]["url"].split(",", 1)[1]}}
                for part in message["content"]]} for message in messages if message["role"] != "system"]
        else:
            payload["messages"] = messages
        data = service._api_post(service._api_endpoint(config["api_url"], kind, "messages" if kind == "anthropic" else "chat/completions"), kind, config["api_key"], payload)
        if kind == "anthropic":
            text = "".join(part.get("text", "") for part in data.get("content") or [] if part.get("type") == "text")
        else:
            text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        done = ACTION.search(text)
        job.send(type="text", text=text[:done.end()] if done else text)
        job.send(type="done")
    except Exception as error:  # noqa: BLE001 - shown on the page
        job.send(type="error", text=str(error))


def _messages(value):
    """The page's messages, reduced to what the models take; two turns of one side in a row become one."""
    cleaned = []
    for message in value if isinstance(value, list) else []:
        role, content = message.get("role"), message.get("content")
        if role not in ("system", "user", "assistant") or not content:
            continue
        if isinstance(content, list):
            content = [{"type": "text", "text": str(part["text"])} if part.get("type") == "text" else {"type": "image_url", "image_url": {"url": part["image_url"]["url"]}}
                       for part in content if part.get("type") == "text" or str(part.get("image_url", {}).get("url", "")).startswith("data:image/")]
        else:
            content = str(content)
        if cleaned and cleaned[-1]["role"] == role:
            before = cleaned[-1]["content"]
            if isinstance(before, str) and isinstance(content, str):
                cleaned[-1]["content"] = before + "\n\n" + content
            else:
                as_parts = lambda item: item if isinstance(item, list) else [{"type": "text", "text": item}]
                cleaned[-1]["content"] = as_parts(before) + as_parts(content)
            continue
        cleaned.append({"role": role, "content": content})
    return cleaned


def guide():
    """The chat's instructions by section: who it is, how the nodes work, and what each kind of workflow needs."""
    parts = re.split(r"(?m)^=== (.+)$", GUIDE.read_text(encoding="utf-8"))
    return {name.strip(): text.strip() for name, text in zip(parts[1::2], parts[2::2])}


routes = PromptServer.instance.routes


@routes.get("/samuraiforge/chat/models")
async def chat_models(request):
    local = [option for option in _services().MODEL_OPTIONS if option.startswith("[gguf]")]
    return web.json_response({"local": local, "default": next((option for option in local if DEFAULT_MODEL in option), _services()._DEFAULT_MODEL), "guide": guide(), "api": list(api_profiles.listing().get("profiles") or [])})


@routes.post("/samuraiforge/chat/turn")
async def chat_turn(request):
    body = await request.json()
    messages = _messages(body.get("messages"))
    if not any(message["role"] == "user" for message in messages):
        return web.json_response({"error": "Nothing to answer."}, status=400)
    model = str(body.get("model") or _services()._DEFAULT_MODEL)
    job = Job(messages, body.get("options") or {})
    response = web.StreamResponse(headers={"Content-Type": "application/x-ndjson", "Cache-Control": "no-store"})
    await response.prepare(request)
    loop = asyncio.get_running_loop()

    async def send(event):
        await response.write((json.dumps(event) + "\n").encode())

    try:
        if model.startswith("api: "):
            threading.Thread(target=_api_reply, args=(job, model[5:]), daemon=True).start()
        else:
            waiting = False
            while PromptServer.instance.prompt_queue.get_tasks_remaining():
                if not waiting:
                    await send({"type": "status", "text": "Waiting for the run to finish…"})
                waiting = True
                await asyncio.sleep(1)
                await send({"type": "wait"})
            await loop.run_in_executor(None, ENGINE.submit, job, model)
        while True:
            try:
                event = await loop.run_in_executor(None, job.out.get, True, 2)
            except queue.Empty:
                await send({"type": "wait"})
                continue
            await send(event)
            if event["type"] in ("done", "stopped", "error"):
                break
    except (ConnectionResetError, asyncio.CancelledError):
        job.cancelled.set()
        raise
    await response.write_eof()
    return response


@routes.post("/samuraiforge/chat/unload")
async def chat_unload(request):
    await asyncio.get_running_loop().run_in_executor(None, ENGINE.release)
    return web.json_response({"ok": True})


def _file(key):
    if not ID.match(str(key)):
        raise ValueError("Bad chat id.")
    return data_store.folder("chats") / f"{key}.chat"


def _listing():
    chats = []
    for target in data_store.folder("chats").glob("*.chat"):
        try:
            chat = json.loads(api_profiles.show(target.read_text(encoding="utf-8")))
        except ValueError:
            continue
        chats.append({"id": target.stem, "title": chat.get("title", ""), "work": chat.get("work", ""), "saved": chat.get("saved", 0)})
    return sorted(chats, key=lambda chat: -chat["saved"])


def unlink(work):
    """The work or scene was deleted: its chats stay, but a new one under the same name does not get them."""
    for entry in _listing():
        if entry["work"] == work:
            target = _file(entry["id"])
            chat = json.loads(api_profiles.show(target.read_text(encoding="utf-8")))
            target.write_text(api_profiles.hide(json.dumps({**chat, "work": ""})), encoding="utf-8")


@routes.get("/samuraiforge/chat/chats")
async def chats_list(request):
    key = request.query.get("id")
    if not key:
        return web.json_response({"chats": _listing()})
    try:
        return web.json_response(json.loads(api_profiles.show(_file(key).read_text(encoding="utf-8"))))
    except (ValueError, FileNotFoundError):
        return web.json_response({"error": "That chat is gone."}, status=404)


@routes.post("/samuraiforge/chat/chats")
async def chats_save(request):
    body = await request.json()
    try:
        target = _file(body.get("id", ""))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    chat = {"title": str(body.get("title") or "")[:120], "saved": time.time(), "model": str(body.get("model") or ""), "work": str(body.get("work") or ""), "messages": body.get("messages") or []}
    target.write_text(api_profiles.hide(json.dumps(chat)), encoding="utf-8")
    return web.json_response({"ok": True})


@routes.delete("/samuraiforge/chat/chats")
async def chats_delete(request):
    try:
        _file(request.query.get("id", "")).unlink(missing_ok=True)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})

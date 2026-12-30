"""Chat with the writer's models from the sidebar.

The page owns the conversation and, when the user turns it on, the tools that work on the open workflow; this module runs one
reply at a time and streams it. A local model stays loaded between replies and leaves the GPU as soon as a run is queued, or
after a few quiet minutes. Chats are kept in `models/SamuraiForge/chats`, encrypted with the key the API profiles use.
"""
import asyncio
import base64
import fractions
import functools
import gc
import io as streams
import json
import queue
import re
import threading
import time

import av
import comfy.model_management
import execution
import torch
from aiohttp import web
from server import PromptServer

from .. import data_store, sampling
from ..console import say
from . import api_profiles, h3_runs
from .browser import _resolve
from .prompting import API_FIELDS, _services, _writer_choice, template_for, template_rules
from .krea_presets import DIR

GUIDE = DIR / "chat_guide.md"
# keeps to the actions and to what the pictures show far better than the writer's default does
DEFAULT_MODEL = "Gemma 4 E4B Ultra Heretic Q8"
IDLE_SECONDS = 300
# the longest a run waits for the chat model to leave the GPU; one that is still loading cannot be stopped before it is loaded
LEAVE_SECONDS = 180
CONTEXT = 16384
STOPS = ["<|im_end|>", "<turn|>", "<end_of_turn>", "<|eot_id|>", "<|end|>"]
IMAGE_TOKENS = 1100
VIDEO_TOKENS = 4000
# servers that turned a video down: they get its still frames from then on
NO_VIDEO = set()
ID = re.compile(r"^[a-z0-9]{6,40}$")
# the page runs one tool at a time: nothing written after a finished call is wanted
ACTION = re.compile(r"```action\s*\n.*?\n\s*```", re.S)


class Job:
    def __init__(self, messages, options):
        self.messages, self.options = messages, options
        self.out = queue.Queue()
        self.cancelled = threading.Event()
        self.written, self.thinking = "", False

    def hear(self, thinking, text):
        """A piece of an API model's answer, on to the page as it comes; True once the answer holds a whole action or nobody waits for it."""
        if thinking:
            self.send(type="text", text=thinking if self.thinking else "<think>" + thinking)
            self.thinking = True
        if text:
            before = len(self.written)
            self.written += text
            done = ACTION.search(self.written)
            if done:
                self.written = self.written[:done.end()]
            self.send(type="text", text=("</think>" if self.thinking else "") + self.written[before:])
            self.thinking = False
            if done:
                return True
        return self.cancelled.is_set()

    def send(self, **event):
        self.out.put(event)


def _size(message):
    content = message["content"]
    if isinstance(content, str):
        return len(content) // 3 + 8
    return sum({"image_url": IMAGE_TOKENS, "video": VIDEO_TOKENS}.get(part["type"]) or len(part["text"]) // 3 for part in content) + 8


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
        self.thread, self.key, self.jobs, self.current, self.leaving = None, None, None, None, None

    def submit(self, job, model):
        vision = _has_pictures(job.messages)
        with self.lock:
            # a model opened with its vision file answers plain text too; the other way round needs a reload
            if not (self.thread and self.thread.is_alive() and self.key and self.key[0] == model and (self.key[1] or not vision)):
                self._close()
                self.key, self.jobs = (model, vision), queue.Queue()
                self.thread = threading.Thread(target=self._run, args=(model, vision, self.jobs, self.leaving), daemon=True, name="samuraiforge-chat")
                self.thread.start()
            self.jobs.put(job)

    def stop(self):
        """Tells the model to leave, without waiting for it."""
        with self.lock:
            self._close()

    def release(self):
        """Returns once the model has left the GPU. Never called on the server's event loop: a loading model takes its time."""
        with self.lock:
            self._close()
            leaving = self.leaving
        if leaving:
            leaving.join(LEAVE_SECONDS)
            if leaving.is_alive():
                say("the chat model has not left the GPU yet; going on without waiting longer.", "warn")

    def _close(self):
        if self.thread and self.thread.is_alive():
            self.leaving = self.thread
        # before `current` is read: a job taken up right now sees it and cancels itself
        self.thread = self.key = None
        if self.current:
            self.current.cancelled.set()
        while self.jobs and not self.jobs.empty():
            # asked for while the model was still loading
            waiting = self.jobs.get_nowait()
            if waiting:
                waiting.send(type="stopped")
        if self.jobs:
            self.jobs.put(None)

    def _run(self, model, vision, jobs, before):
        if before:
            before.join(LEAVE_SECONDS)
        with self.lock:
            if self.thread is not threading.current_thread():
                return
        service = _services()
        try:
            config, _ = service.SAMURAI_Model().build(model, "auto", 0, "", "")
            if config.get("source") != "GGUF":
                raise ValueError("The chat runs GGUF models and API profiles. Pick a [gguf] model.")
            encoder = service.SAMURAI_PromptEnhancer()
            # a Director that waits for its check lends the writer it has open, so the same model is not loaded again
            encoder.resident = encoder.held
            if not encoder.resident:
                # what the last run left behind goes first, as it does for the writer
                comfy.model_management.unload_all_models()
                gc.collect()
                comfy.model_management.soft_empty_cache()
            blank = torch.zeros(1, 64, 64, 3) if vision else None
            with torch.inference_mode():
                encoder._generate(
                    full_prompt="", system_prompt="", user_prompt="", mode="inputs" if vision else "text_only", engine="gguf",
                    model_name=config.get("gguf_model", "auto"), quantization=config.get("quantization", "auto"), context_size=CONTEXT,
                    gpu_layers=config.get("gpu_layers", -1), batch_size=config.get("batch_size", 2048), ubatch_size=config.get("ubatch_size", 512),
                    kv_cache_type=config.get("kv_cache_type", "f16"), offload_kqv=config.get("offload_kqv", True), swa_full=config.get("swa_full", False),
                    flash_attn=config.get("flash_attn", "auto"), max_tokens=512, creativity="normal", num_beams=1, image=blank, image2=None, image3=None, video=None, frame_count=1, seed=0, clip=None,
                    local_model_path=config.get("local_model_path", ""), mmproj_path=config.get("mmproj_path", ""), disable_thinking=True,
                    auto_retry=False, converse=lambda turn: self._serve(turn, jobs, model))
        except Exception as error:  # noqa: BLE001 - whatever stopped the model is the answer the page shows
            say(f"chat model: {error}", "warn")
            with self.lock:
                if self.thread is threading.current_thread():
                    self.thread = self.key = None
                while not jobs.empty():
                    job = jobs.get_nowait()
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
            if self.thread is not threading.current_thread():
                job.cancelled.set()
            try:
                self._answer(turn, job, model)
            except Exception as error:
                job.send(type="error", text=str(error))
                raise
            finally:
                self.current = None

    @staticmethod
    def _answer(turn, job, model):
        job.send(type="status", text="The model is thinking…")
        llm, options = turn.llm, job.options
        limit = int(options.get("max_tokens", 3072))
        thinking = bool(options.get("thinking"))
        messages = fitted(job.messages, llm.n_ctx() - limit - 256)
        kwargs = {"max_tokens": limit, "stream": True}
        # a decision of the guided work: the reply is held to its JSON form while it is written, and nothing is reasoned first
        if isinstance(options.get("schema"), dict):
            from llama_cpp import LlamaGrammar
            kwargs["grammar"] = LlamaGrammar.from_json_schema(json.dumps(options["schema"]))
            thinking = False
        # the guided work asks for its decisions cold
        kwargs.update(sampling.llama(llm.model_path, thinking, "low" if float(options.get("temperature", .7)) < .6 else "normal"))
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
    ENGINE.stop()
    return prompt


# a queued run needs the whole GPU: the chat model is told to go as soon as it is queued
PromptServer.instance.add_on_prompt_handler(_leave_for_run)

_queue_get = execution.PromptQueue.get


def _get_after_chat(self, timeout=None):
    """The next run, handed to the executor's thread once the chat model has left the GPU."""
    item = _queue_get(self, timeout)
    if item is not None:
        ENGINE.release()
    return item


execution.PromptQueue.get = _get_after_chat


def _without_pictures(messages):
    """For a model that cannot see: its pictures become a note."""
    return [message if isinstance(message["content"], str) else {"role": message["role"], "content": "\n".join(
        part["text"] if part["type"] == "text" else "[A picture you cannot see. Do not describe it; go by its description.]" for part in message["content"])} for message in messages]


@functools.lru_cache(maxsize=4)
def _small_video(path, _changed, keep=()):
    """A video of the input folder as a short data URL: 12 pictures a second, 480 pixels, its first minute, no sound.
    With `keep` only those (start, end) seconds of it, behind one another."""
    buffer = streams.BytesIO()
    with av.open(str(path)) as source, av.open(buffer, "w", format="mp4") as target:
        video = source.streams.video[0]
        scale = min(1, 480 / max(video.width, video.height))
        out = target.add_stream("libx264", rate=12, options={"crf": "28", "preset": "veryfast"})
        out.width, out.height, out.pix_fmt = round(video.width * scale / 2) * 2, round(video.height * scale / 2) * 2, "yuv420p"
        first, written = float((video.start_time or 0) * video.time_base), 0
        if keep:
            source.seek(round(keep[0][0] / video.time_base) + (video.start_time or 0), stream=video)
        for frame in source.decode(video):
            time = frame.time - first
            if keep:
                if time >= keep[-1][1]:
                    break
                inside = next((index for index, (start, end) in enumerate(keep) if start <= time < end), None)
                if inside is None:
                    continue
                time += sum(end - start for start, end in keep[:inside]) - keep[inside][0]
            if time > 60:
                break
            # a source slower than 12 a second repeats a picture, so the clip keeps its length
            while written / 12 <= time + 1e-3:
                picture = frame.reformat(width=out.width, height=out.height, format="yuv420p")
                picture.pts, picture.time_base = written, fractions.Fraction(1, 12)
                target.mux(out.encode(picture))
                written += 1
        target.mux(out.encode(None))
    return "data:video/mp4;base64," + base64.b64encode(buffer.getvalue()).decode()


def _has_video(messages):
    return any(part["type"] == "video" for message in messages if isinstance(message["content"], list) for part in message["content"])


def _with_media(messages, video):
    """The videos as the server takes them: as they are, or as the still frames the page drew from them."""
    def ready(part):
        if part["type"] != "video":
            return part
        if video:
            # "clip.mp4#t=3-8,12-15": the stretches of it an edit keeps
            file, _, keep = part["file"].partition("#t=")
            # a finished video is named "folder/clip.mp4 [output]"
            path = _resolve("output" if file.endswith(" [output]") else "input", file.removesuffix(" [output]"))[1]
            keep = tuple(tuple(map(float, stretch.split("-"))) for stretch in keep.split(",")) if keep else ()
            return {"type": "video_url", "video_url": {"url": _small_video(path, path.stat().st_mtime_ns, keep)}}
        return {"type": "image_url", "image_url": {"url": part["still"]}}
    return [message if isinstance(message["content"], str) else {**message, "content": [ready(part) for part in message["content"]]} for message in messages]


def _api_send(service, job, config, kind, payload):
    url = service._api_endpoint(config["api_url"], kind, "messages" if kind == "anthropic" else "chat/completions")

    def pause(seconds, error):
        job.send(type="status", text="The API server is busy or restarting, trying again…")
        if job.cancelled.wait(seconds):
            raise error
        job.send(type="status", text="The model is thinking…")

    job.send(type="status", text="The model is thinking…")
    return service._api_ask(url, kind, config["api_key"], payload, pause, heard=job.hear)


def _api_text(service, job, config, kind, model, messages):
    payload = {"model": model, "stream": kind != "anthropic"}
    # an OpenAI-style server keeps its own answer limit and the model its own way of thinking: a limit sent from here counts
    # the thinking too, and a reasoning model spends all of it before it writes a word. Anthropic needs one and thinks only when asked.
    if kind == "anthropic":
        payload["max_tokens"] = int(job.options.get("max_tokens", 3072))
        payload["system"] = "\n\n".join(message["content"] for message in messages if message["role"] == "system")
        payload["messages"] = [{"role": message["role"], "content": message["content"] if isinstance(message["content"], str) else [
            part if part["type"] == "text" else {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": part["image_url"]["url"].split(",", 1)[1]}}
            for part in message["content"]]} for message in messages if message["role"] != "system"]
    else:
        payload["messages"] = messages
    data = _api_send(service, job, config, kind, payload)
    if kind == "anthropic":
        text = "".join(part.get("text", "") for part in data.get("content") or [] if part.get("type") == "text")
        full = data.get("stop_reason") == "max_tokens"
    else:
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message") or {}
        text, full = message.get("content") or "", choice.get("finish_reason") == "length"
        if not job.written and not job.thinking:  # a server that does not stream
            job.hear(message.get("reasoning_content") or message.get("reasoning") or "", "")
    if full and not text.strip():
        raise ValueError("The API server stopped the model before it wrote anything: its answer limit was used up, by thinking or the "
                         "length. Raise the model's maximum output tokens on the server, or lower its reasoning effort there.")
    return text


def _api_reply(job, profile):
    """One reply from a saved API profile, sent whole."""
    service = _services()
    try:
        choice = _writer_choice("", "auto", 0, "", "", use_api=True, api_profile=profile)
        config = {name: choice.get(name, "") for name in API_FIELDS}
        model = config.get("api_model_custom") or config.get("api_model")
        if not model or model == "auto":
            raise ValueError("This API profile has no model saved. Set one in the API tab.")
        kind = service._api_kind(config["api_url"], config["api_type"])
        talk, server = fitted(job.messages, 60000), (config["api_url"], model)
        sees = api_profiles.saved(profile).get("sees")
        if sees == "text":
            talk = _without_pictures(talk)
        native = kind != "anthropic" and sees != "pictures" and server not in NO_VIDEO
        try:
            try:
                text = _api_text(service, job, config, kind, model, _with_media(talk, native))
            except ValueError as error:
                # servers word it differently, so any refusal of a video is tried once more with its still frames
                if job.written or not (native and _has_video(talk)) or isinstance(error, (service.ApiBusy, service.ApiUnreachable)):
                    raise
                text = _api_text(service, job, config, kind, model, _with_media(talk, False))
                NO_VIDEO.add(server)
        except ValueError as error:
            if job.written or not _has_pictures(talk) or isinstance(error, (service.ApiBusy, service.ApiUnreachable)) or not re.search(r"image|vision|multimodal|mmproj|not an API error", str(error), re.I):
                raise
            text = _api_text(service, job, config, kind, model, _without_pictures(talk))
        if not job.written:
            job.hear("", text)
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
            content = [{"type": "text", "text": str(part["text"])} if part.get("type") == "text"
                       else {"type": "video", "file": str(part["file"]), "still": part["still"]} if part.get("type") == "video"
                       else {"type": "image_url", "image_url": {"url": part["image_url"]["url"]}}
                       for part in content if part.get("type") == "text" or str(part.get("still") or part.get("image_url", {}).get("url", "")).startswith("data:image/")]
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
    return web.json_response({"local": local, "default": next((option for option in local if DEFAULT_MODEL in option), _services()._DEFAULT_MODEL), "guide": guide(), "api": api_profiles.listing()["profiles"]})


H3_MODES = {"t2v": "t2va", "i2v": "i2va", "l2v": "l2va", "fl2v": "fl2va", "ref2v": "ref2va", "continue": "ref2va"}


@routes.post("/samuraiforge/chat/prompt-rules")
async def prompt_rules(request):
    """The Prompt Writer's template for the open workflow, chosen the way a run chooses it."""
    body = await request.json()
    family, edit = str(body.get("family") or ""), str(body.get("edit_mode") or "off")
    template = template_for(family, edit, int(body.get("pictures") or 0), mode=H3_MODES.get(body.get("mode"), "t2va") if family == "minimax_h3" else "", picked=str(body.get("picked") or ""))
    if template not in _services().SAMURAI_PRESETS:
        return web.json_response({"error": f"There is no writer template called {template}."}, status=404)
    return web.json_response({"template": template, "rules": template_rules(template, edit)})


@routes.post("/samuraiforge/chat/turn")
async def chat_turn(request):
    body = await request.json()
    messages = _messages(body.get("messages"))
    if not any(message["role"] == "user" for message in messages):
        return web.json_response({"error": "Nothing to answer."}, status=400)
    model = str(body.get("model") or _services()._DEFAULT_MODEL)
    checking = bool(body.get("check"))
    # a local check during a run borrows the GPU from the waiting Director and gives it back
    lending = checking and not model.startswith("api: ") and bool(PromptServer.instance.prompt_queue.get_tasks_remaining())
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
            # a Director waiting for its check holds the queue but not the GPU: the check's model loads in its place
            while PromptServer.instance.prompt_queue.get_tasks_remaining() and not (checking and h3_runs._waiting):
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
            ended = event["type"] in ("done", "stopped", "error")
            # the run goes on as soon as the page has the check's answer: its model leaves the card first
            if ended and lending:
                await loop.run_in_executor(None, ENGINE.release)
            await send(event)
            if ended:
                break
    except (ConnectionResetError, asyncio.CancelledError):
        job.cancelled.set()
        if lending:
            await loop.run_in_executor(None, ENGINE.release)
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


_index = {}  # chat file -> ((mtime, size), its line in the list): a chat holds its pictures, so reading all of them takes a while
_chats_lock = threading.Lock()


def _listing():
    chats = {}
    for target in data_store.folder("chats").glob("*.chat"):
        try:
            stat = target.stat()
            key, known = (stat.st_mtime_ns, stat.st_size), _index.get(target)
            if known is None or known[0] != key:
                chat = json.loads(api_profiles.show(target.read_text(encoding="utf-8")))
                known = (key, {"id": target.stem, "title": chat.get("title", ""), "work": chat.get("work", ""), "task": chat.get("task", ""), "saved": chat.get("saved", 0)})
        except (ValueError, FileNotFoundError):
            continue
        chats[target] = _index[target] = known
    for target in set(_index) - set(chats):
        _index.pop(target, None)
    return sorted((dict(entry) for _, entry in chats.values()), key=lambda chat: -chat["saved"])


def unlink(work, now=""):
    """The work or scene was deleted, or is called `now`: its chats stay, but a new one under the old name does not get them."""
    for entry in _listing():
        if entry["work"] == work:
            target = _file(entry["id"])
            with _chats_lock:
                chat = json.loads(api_profiles.show(target.read_text(encoding="utf-8")))
                data_store.write_text(target, api_profiles.hide(json.dumps({**chat, "work": now})))


@routes.get("/samuraiforge/chat/chats")
async def chats_list(request):
    key = request.query.get("id")
    if not key:
        return web.json_response({"chats": await asyncio.to_thread(_listing)})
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
    chat = {"title": str(body.get("title") or "")[:120], "saved": time.time(), "model": str(body.get("model") or ""), "work": str(body.get("work") or ""),
            "task": str(body.get("task") or ""), "plan": body.get("plan") or [], "messages": body.get("messages") or []}
    with _chats_lock:
        data_store.write_text(target, api_profiles.hide(json.dumps(chat)))
    return web.json_response({"ok": True})


@routes.delete("/samuraiforge/chat/chats")
async def chats_delete(request):
    try:
        _file(request.query.get("id", "")).unlink(missing_ok=True)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"deleted": True})

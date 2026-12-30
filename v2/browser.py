"""Sidebar browser: the output and input folders, per-file notes, and dry workflow templates.

Files in either folder can be deleted; files in the input folder can also be renamed, tagged and described;
the vision analysis reuses the pack's local vision GGUF loader, so it runs on the machine and
never blocks the request that starts it. Notes live in `samuraiforge/browser_meta.json` in the
user directory, keyed by root and relative path.

Every route takes `root=output|input` plus a path relative to that root and refuses anything
that resolves outside it. Templates are the blank workflows in `example_workflows`.
"""
import asyncio
import hashlib
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

import av

from aiohttp import web
from PIL import Image, ImageOps
from server import PromptServer

import execution
import folder_paths
from .. import data_store
import node_helpers

from .. import image_library
from . import video_frame

ROOT_NAMES = {"output": folder_paths.get_output_directory, "input": folder_paths.get_input_directory}
TEMPLATES = Path(__file__).resolve().parents[1] / "example_workflows"
# the same files ComfyUI's own template menu lists
TEMPLATE_TITLES = {
    "Anima": {"V2_anima_t2i": "Text to Image", "V2_anima_edit": "Edit", "V2_anima_character": "Same Character"},
    "Krea 2": {"V2_krea_t2i": "Text to Image", "V2_krea_edit": "Edit", "V2_krea_character": "Same Character"},
    "MOSS": {"V2_moss_t2i": "Text to Image", "V2_moss_edit": "Edit", "V2_moss_character": "Same Character"},
    "MiniMax H3 Image": {"V2_minimax_t2i": "Text to Image", "V2_minimax_edit": "Edit", "V2_minimax_character": "Same Character"},
    "Music": {"V2_ace_flash_song": "Song with ACE Music Flash", "V2_ace_step_song": "Song with ACE-Step 1.5", "V2_heartmula_song": "Song with HeartMuLa", "V2_minimax_song": "Song with MiniMax Music 3", "V2_yue2_song": "Song with YuE2"},
    "MiniMax H3 Video": {"V2_h3_long_video": "Director (every video mode)"},
}
KINDS = {"image": image_library.EXTENSIONS,
         "video": {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"},
         "audio": {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus"}}
LIMIT = 2000

routes = PromptServer.instance.routes
_store_lock = threading.Lock()
# thumbnails and video conversions get their own few threads: on the shared default pool a folder of hundreds
# of pictures starved the folder listing and the file the user had just clicked
_thumb_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="pf-thumb")
_convert_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pf-convert")


def _root(name):
    if name not in ROOT_NAMES:
        raise ValueError("root must be output or input")
    return Path(ROOT_NAMES[name]()).resolve()


def _resolve(name, rel):
    root = _root(name)
    path = (root / (rel or "")).resolve()
    if path != root and root not in path.parents:
        raise ValueError("Path leaves its root folder.")
    return root, path


def _store():
    return data_store.path("browser_meta.json")


def _read():
    return data_store.read_json(_store())


def _write(store):
    data_store.write_json(_store(), store)


def _legacy_note(legacy):
    """The image library's tags, caption and NSFW flag in the shape the browser stores."""
    if not legacy:
        return {}
    categories = [legacy[key] for key in ("subject", "style", "theme") if legacy.get(key) not in (None, "", "other")]
    # who and how many, as words a search for a picture uses: a nude picture's theme alone says neither
    people = int(legacy.get("people") or 0)
    categories += [word for word in ({"female": "woman", "male": "man"}.get(legacy.get("gender")) if people == 1 else None,
                                     {1: "solo", 2: "couple"}.get(people, "group" if people > 2 else None)) if word]
    return {"tags": [*legacy.get("tags", []), *categories], "description": legacy.get("caption", ""), "nsfw": bool(legacy.get("nsfw"))}


def _kind(path):
    suffix = path.suffix.lower()
    for kind, extensions in KINDS.items():
        if suffix in extensions:
            return kind
    return "other"


def _entry(root, path):
    stat = path.stat()
    return {"name": path.name, "path": path.relative_to(root).as_posix(), "kind": _kind(path),
            "size": stat.st_size, "mtime": stat.st_mtime}


@routes.get("/samuraiforge/browser/list")
async def _list(request):
    name = request.query.get("root", "output")
    rel = request.query.get("path", "")
    query = request.query.get("q", "").strip().lower()
    kind = request.query.get("kind", "all")
    try:
        payload = await asyncio.get_running_loop().run_in_executor(None, _listing, name, rel, query, kind)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    if payload is None:
        return web.json_response({"error": "Folder not found."}, status=404)
    return web.json_response(payload)


def _listing(name, rel, query, kind, limit=LIMIT):
    root, base = _resolve(name, rel)
    if not base.is_dir():
        return None
    notes = _read()
    legacy = image_library.tags() if name == "input" else {}
    dirs, files, total = [], [], 0
    for folder, children, names in os.walk(base, followlinks=False):
        children[:] = sorted(child for child in children if not child.startswith("."))
        current = Path(folder)
        if current != base:
            dirs.append({"name": current.name, "path": current.relative_to(root).as_posix(), "count": 0})
        for file_name in names:
            if file_name.startswith("."):
                continue
            path = current / file_name
            entry = _entry(root, path)
            note = notes.get(f"{name}:{entry['path']}") or _legacy_note(legacy.get(entry["path"]))
            if query and query not in entry["path"].lower() and query not in " ".join(note.get("tags", [])).lower() and query not in str(note.get("description", "")).lower():
                continue
            if kind != "all" and entry["kind"] != kind:
                continue
            entry["meta"] = note
            files.append(entry)
            if query:
                # keep the folder visible when searching below it
                folder_rel = current.relative_to(root).as_posix()
                for folder_entry in dirs:
                    if folder_entry["path"] == folder_rel:
                        folder_entry["count"] += 1
                        break
            total += 1
    files.sort(key=lambda item: item["mtime"], reverse=True)
    crumbs, walk = [], ""
    for part in base.relative_to(root).parts:
        walk = f"{walk}/{part}".lstrip("/")
        crumbs.append({"name": part, "path": walk})
    dirs.sort(key=lambda item: item["name"].lower())
    return {"root": name, "path": base.relative_to(root).as_posix() if base != root else "", "crumbs": crumbs,
            "dirs": dirs, "files": files[:limit], "total": total, "truncated": limit is not None and total > limit}


@routes.get("/samuraiforge/browser/file")
async def _file(request):
    try:
        _, path = _resolve(request.query.get("root", "output"), request.query.get("path", ""))
    except ValueError as error:
        return web.Response(status=400, text=str(error))
    if not path.is_file():
        return web.Response(status=404, text="File not found.")
    headers = {"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"}
    if _kind(path) == "other":
        # a web page or an SVG would run its scripts as if it were ComfyUI
        headers.update({"Content-Type": "application/octet-stream", "Content-Disposition": f"attachment; filename*=UTF-8''{quote(path.name)}"})
    return web.FileResponse(path, headers=headers)


def _poster(path):
    """The first frame of a video, or one a second in when it opens on black."""
    picture = video_frame.still(path, 0)
    if max(high for _, high in picture.getextrema()) < 32:
        try:
            return video_frame.still(path, 24)
        except ValueError:  # shorter than that
            pass
    return picture


def _thumbnail(path, size):
    stat = path.stat()
    digest = hashlib.sha1(f"{path}|{stat.st_mtime_ns}|{stat.st_size}|{size}".encode()).hexdigest()
    cached = image_library.store_dir() / "browser_thumbs" / f"{digest}.jpg"
    if not cached.exists():
        cached.parent.mkdir(parents=True, exist_ok=True)
        with _poster(path) if _kind(path) == "video" else node_helpers.pillow(Image.open, str(path)) as image:
            image.draft("RGB", (size, size))
            image = node_helpers.pillow(ImageOps.exif_transpose, image)
            if image.mode in ("RGBA", "LA", "P"):
                image = image.convert("RGBA")
                image = Image.alpha_composite(Image.new("RGBA", image.size, (24, 24, 24, 255)), image)
            image = image.convert("RGB")
            image.thumbnail((size, size))
            # two pages may ask for the same one at once
            partial = cached.with_name(f"{digest}.{threading.get_ident()}.part")
            image.save(partial, "JPEG", quality=82)
            partial.replace(cached)
    return cached


@routes.get("/samuraiforge/browser/thumb")
async def _thumb(request):
    try:
        _, path = _resolve(request.query.get("root", "output"), request.query.get("path", ""))
        size = min(512, max(48, int(request.query.get("size", 192))))
    except ValueError:
        return web.Response(status=400, text="Use root=output|input, a path and a size.")
    if not path.is_file() or _kind(path) not in ("image", "video"):
        return web.Response(status=404, text="No thumbnail for that file.")
    try:
        cached = await asyncio.get_running_loop().run_in_executor(_thumb_pool, _thumbnail, path, size)
    except video_frame.ERRORS:
        return web.Response(status=422, text="The file could not be decoded.")
    return web.FileResponse(cached, headers={"Cache-Control": "private, max-age=86400"})


def _playable(path):
    """An 8-bit H.264 copy of a video for browsers that cannot decode its codec (10-bit HEVC is what H3 saves)."""
    stat = path.stat()
    digest = hashlib.sha1(f"{path}|{stat.st_mtime_ns}|{stat.st_size}|play".encode()).hexdigest()
    cached = image_library.store_dir() / "browser_thumbs" / f"{digest}.mp4"
    if cached.exists():
        return cached
    cached.parent.mkdir(parents=True, exist_ok=True)
    partial = cached.with_suffix(".part.mp4")
    with av.open(str(path)) as source, av.open(str(partial), "w", format="mp4") as target:
        video = source.streams.video[0]
        rate = video.average_rate or 24
        out_video = target.add_stream("libx264", rate=rate, options={"crf": "23", "preset": "veryfast", "movflags": "+faststart"})
        out_video.width, out_video.height, out_video.pix_fmt = video.width - video.width % 2, video.height - video.height % 2, "yuv420p"
        audio = source.streams.audio[0] if source.streams.audio else None
        out_audio = target.add_stream("aac", rate=audio.rate) if audio else None
        for packet in source.demux(video, *([audio] if audio else [])):
            for frame in packet.decode():
                if isinstance(frame, av.VideoFrame):
                    frame = frame.reformat(width=out_video.width, height=out_video.height, format="yuv420p")
                    for encoded in out_video.encode(frame):
                        target.mux(encoded)
                else:
                    frame.pts = None
                    for encoded in out_audio.encode(frame):
                        target.mux(encoded)
        for stream in (out_video, out_audio):
            if stream is not None:
                for encoded in stream.encode(None):
                    target.mux(encoded)
    partial.replace(cached)
    return cached


# output file: how long the run that made it took; ComfyUI keeps run times only in memory, until a restart
_TOOK = data_store.path("generation_times.json")
_took_lock = threading.Lock()


def _took():
    return data_store.read_json(_TOOK)


def _remember_run_time(history_result, status):
    stamps = {event: data.get("timestamp") for event, data in (status.messages if status else []) if isinstance(data, dict)}
    end = stamps.get("execution_success") or stamps.get("execution_error") or stamps.get("execution_interrupted")
    if not stamps.get("execution_start") or not end:
        return
    seconds = round((end - stamps["execution_start"]) / 1000, 1)
    files = [item for output in history_result.get("outputs", {}).values() for items in output.values() if isinstance(items, list)
             for item in items if isinstance(item, dict) and item.get("filename") and item.get("type") == "output"]
    if not files:
        return
    root = folder_paths.get_output_directory()
    with _took_lock:
        took = _took()
        for item in files:
            took[os.path.realpath(os.path.join(root, item.get("subfolder", ""), item["filename"]))] = seconds
        # the newest 20000 are kept
        took = dict(list(took.items())[-20000:])
        data_store.write_json(_TOOK, took)


_task_done = execution.PromptQueue.task_done


def _task_done_timed(self, item_id, history_result, status, process_item=None):
    _task_done(self, item_id, history_result, status, process_item)
    try:
        _remember_run_time(history_result, status)
    except OSError as error:
        print(f"[Samurai Forge] could not save the run time: {error}")


execution.PromptQueue.task_done = _task_done_timed


@routes.get("/samuraiforge/browser/media_info")
async def media_info(request):
    """Matched start time of a clip: the save stamp from its metadata, else the file time; and how long its run took."""
    try:
        name, path = _resolve(request.query.get("root", ""), request.query.get("path", ""))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    stamp = path.stat().st_mtime
    try:
        probe = await asyncio.create_subprocess_exec("ffprobe", "-v", "error", "-show_entries",
                                                     "format_tags=creation_time", "-of", "default=nw=1:nk=1", str(path),
                                                     stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await probe.communicate()
        text = out.decode().strip()
        if text:
            from datetime import datetime
            stamp = datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except Exception:
        pass
    return web.json_response({"created": stamp, "took": _took().get(os.path.realpath(path))})


@routes.get("/samuraiforge/browser/playable")
async def _play(request):
    try:
        _, path = _resolve(request.query.get("root", "output"), request.query.get("path", ""))
    except ValueError as error:
        return web.Response(status=400, text=str(error))
    if not path.is_file() or path.suffix.lower() not in KINDS["video"]:
        return web.Response(status=404, text="No video at that path.")
    try:
        cached = await asyncio.get_running_loop().run_in_executor(_convert_pool, _playable, path)
    except (av.error.FFmpegError, OSError, IndexError) as error:
        return web.Response(status=422, text=f"The video could not be converted: {error}")
    return web.FileResponse(cached, headers={"Cache-Control": "private, max-age=3600"})


def _move_notes(name, moves):
    with _store_lock:
        store = _read()
        held = {new: store.pop(f"{name}:{old}") for old, new in moves if f"{name}:{old}" in store}
        if held:
            store.update({f"{name}:{new}": note for new, note in held.items()})
            _write(store)


# the library's theme folders move pictures too
image_library.moved.append(lambda moves: _move_notes("input", moves))


def _carry_notes(name, old_rel, new_rel):
    _move_notes(name, [(old_rel, new_rel)])
    if name == "input":
        image_library.carry({old_rel: new_rel})


@routes.post("/samuraiforge/browser/rename")
async def _rename(request):
    body = await request.json()
    name = str(body.get("root", ""))
    try:
        root, path = _resolve(name, str(body.get("path", "")))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    if not path.is_file():
        return web.json_response({"error": "File not found."}, status=404)
    new_name = Path(str(body.get("name", "")).strip()).name
    if not new_name or new_name.startswith("."):
        return web.json_response({"error": "Enter a file name."}, status=400)
    if not Path(new_name).suffix:
        new_name += path.suffix
    target = path.with_name(new_name)
    if target != path and target.exists():
        return web.json_response({"error": "A file with that name already exists."}, status=409)
    old_rel, new_rel = path.relative_to(root).as_posix(), target.relative_to(root).as_posix()
    path.rename(target)
    await asyncio.to_thread(_carry_notes, name, old_rel, new_rel)
    return web.json_response({"path": new_rel, "name": new_name})


def _delete_files(name, paths):
    """Deletes picture, video and audio files below the root together with their notes: (deleted, failed)."""
    deleted, failed = [], []
    for rel in paths:
        try:
            root, path = _resolve(name, str(rel))
            if not path.is_file() or _kind(path) == "other":
                raise ValueError("Only picture, video and audio files can be deleted.")
            path.unlink()
            deleted.append(path.relative_to(root).as_posix())
        except (OSError, ValueError) as error:
            failed.append({"path": str(rel), "error": str(error)})
    with _store_lock:
        store = _read()
        dropped = [store.pop(f"{name}:{rel}", None) for rel in deleted]
        if any(note is not None for note in dropped):
            _write(store)
    if name == "input" and deleted:
        image_library.carry(dict.fromkeys(deleted))
    return deleted, failed


def _delete_view(name, rel, query, kind, before, dry_run):
    """Everything one listing shows, past its display limit too. `before` spares files written after the user was asked."""
    listing = _listing(name, rel, query, kind, limit=None)
    if listing is None:
        raise ValueError("Folder not found.")
    files = [entry for entry in listing["files"] if before is None or entry["mtime"] <= before]
    counts = {"files": len(files), "bytes": sum(entry["size"] for entry in files), "kept": 0}
    if dry_run:
        return {**counts, "before": time.time()}
    deleted, failed = _delete_files(name, [entry["path"] for entry in files])
    if not query and kind == "all":
        _, base = _resolve(name, rel)
        # folders the deletion emptied go too; the one being viewed stays
        for folder, _, _ in os.walk(base, topdown=False, followlinks=False):
            current = Path(folder)
            if current != base and not current.name.startswith(".") and not any(current.iterdir()):
                current.rmdir()
    return {**counts, "deleted": len(deleted), "failed": failed}


@routes.post("/samuraiforge/browser/delete")
async def _delete(request):
    body = await request.json()
    deleted, failed = await asyncio.to_thread(_delete_files, str(body.get("root", "")), [body.get("path", "")])
    if failed:
        return web.json_response({"error": failed[0]["error"]}, status=404)
    return web.json_response({"deleted": deleted[0]})


@routes.post("/samuraiforge/browser/delete-many")
async def _delete_many(request):
    body = await request.json()
    paths = body.get("paths")
    if str(body.get("root", "")) not in ROOT_NAMES or not isinstance(paths, list):
        return web.json_response({"error": "Send root=output|input and a list of paths."}, status=400)
    deleted, failed = await asyncio.get_running_loop().run_in_executor(None, _delete_files, body["root"], paths)
    return web.json_response({"deleted": len(deleted), "failed": failed})


@routes.post("/samuraiforge/browser/delete-view")
async def _delete_all(request):
    body = await request.json()
    dry_run, before = body.get("dry_run") is not False, body.get("before")
    # deleting needs the time of the count the user agreed to
    if not dry_run and not isinstance(before, (int, float)):
        return web.json_response({"error": "Count the files first."}, status=400)
    try:
        result = await asyncio.get_running_loop().run_in_executor(
            None, _delete_view, str(body.get("root", "")), str(body.get("path", "")), str(body.get("q", "")).strip().lower(),
            str(body.get("kind", "all")), None if dry_run else before, dry_run)
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response(result)


@routes.post("/samuraiforge/browser/meta")
async def _meta(request):
    body = await request.json()
    name = str(body.get("root", ""))
    try:
        root, path = _resolve(name, str(body.get("path", "")))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    if not path.is_file():
        return web.json_response({"error": "File not found."}, status=404)
    key = f"{name}:{path.relative_to(root).as_posix()}"
    with _store_lock:
        store = _read()
        entry = store.setdefault(key, {"tags": [], "description": "", "nsfw": False})
        if "tags" in body:
            entry["tags"] = list(dict.fromkeys(word.strip().lower() for word in str(body["tags"]).split(",") if word.strip()))[:40]
        if "description" in body:
            entry["description"] = str(body["description"]).strip()[:2000]
        if "nsfw" in body:
            entry["nsfw"] = bool(body["nsfw"])
        entry["updated"] = int(time.time())
        _write(store)
    return web.json_response(entry)


_job = {"running": False, "root": "", "path": "", "error": "", "entry": None, "saved": False}
_job_lock = threading.Lock()


def _analyse(path, model):
    tagger = None
    try:
        tagger = image_library.Tagger(model)
        text = tagger.ask(path)
        entry = image_library.parse(text) or image_library.parse(tagger.ask(path))
        if entry is None:
            raise ValueError("The vision model returned no usable description.")
        with _job_lock:
            _job["entry"] = {"description": entry["caption"], "tags": entry["tags"], "nsfw": entry["nsfw"], "model": Path(model).name}
    except Exception as error:
        with _job_lock:
            _job["error"] = str(error)
    finally:
        try:
            if tagger is not None:
                tagger.close()
        finally:
            with _job_lock:
                _job["running"] = False


@routes.post("/samuraiforge/browser/analyse")
async def _analyse_start(request):
    body = await request.json()
    name = str(body.get("root", ""))
    try:
        root, path = _resolve(name, str(body.get("path", "")))
    except ValueError as error:
        return web.json_response({"error": str(error)}, status=400)
    if path.suffix.lower() not in KINDS["image"]:
        return web.json_response({"error": "Analysis works on image files only."}, status=400)
    if not path.is_file():
        return web.json_response({"error": "File not found."}, status=404)
    models = image_library.vision_models()
    if not models:
        return web.json_response({"error": "No local vision model with an mmproj was found in the model folders."}, status=400)
    # the vision model would load beside the run's models
    if PromptServer.instance.prompt_queue.get_tasks_remaining():
        return web.json_response({"started": False, "error": "ComfyUI is running; analyse when the queue is empty."}, status=409)
    with _job_lock:
        if _job["running"]:
            return web.json_response({"started": False, "error": "Another analysis is running."}, status=409)
        _job.update(running=True, root=name, path=path.relative_to(root).as_posix(), error="", entry=None, saved=False)
    threading.Thread(target=_analyse, args=(path, models[0]["id"]), daemon=True).start()
    return web.json_response({"started": True})


@routes.get("/samuraiforge/browser/analyse")
async def _analyse_status(request):
    with _job_lock:
        job = dict(_job)
        save = bool(job["entry"]) and not job["running"] and not job["saved"]
        if save:
            _job["saved"] = True
    if save:
        key = f"{job['root']}:{job['path']}"
        with _store_lock:
            store = _read()
            entry = store.setdefault(key, {"tags": [], "description": "", "nsfw": False})
            entry.update(job["entry"], updated=int(time.time()))
            _write(store)
    return web.json_response(job)


@routes.get("/samuraiforge/browser/templates")
async def _templates(request):
    groups = [{"family": family, "templates": [{"name": f"{stem}.json", "title": title} for stem, title in titles.items() if (TEMPLATES / f"{stem}.json").is_file()]}
              for family, titles in TEMPLATE_TITLES.items()]
    return web.json_response({"groups": [group for group in groups if group["templates"]]})


@routes.get("/samuraiforge/browser/template")
async def _template(request):
    name = request.query.get("name", "")
    root = TEMPLATES.resolve()
    path = (root / name).resolve()
    if root not in path.parents or path.suffix.lower() != ".json" or not path.is_file():
        return web.Response(status=404, text="Template not found.")
    return web.json_response(json.loads(path.read_text(encoding="utf-8")))


NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

"""Tidy the LoRA library: every LoRA under `<model family>/<category>/<clear name>`, each with an auto-LoRA note.

The chat's model decides category, name and note per LoRA from the facts `/lora-tidy/scan` gathers (with RULES as its
instructions). `/lora-tidy/apply` checks those answers, moves the ones the user chose to remove out of the models folder, moves and renames through the LoRA Manager so its cache,
previews and metadata follow (by hand when it is missing), writes the notes, and rewrites the old paths in the user's
workflows and Samurai Forge data. The LoRAs the pack loads by name are never listed or moved.
"""
import asyncio
import json
import os
import re
import shutil
import struct
import time
import zlib
from collections import Counter
from pathlib import Path

import aiohttp
import folder_paths
from aiohttp import web
from server import PromptServer

from .. import data_store, lora_loader
from . import auto_loras, edit_loras, versions
from .api_profiles import hide, show

FOLDERS = {"krea2": "Krea 2", "minimax_h3": "MiniMax H3", "minimax_image": "MiniMax H3 Image", "moss_image": "MOSS Image", "anima": "Anima", "ace": "ACE Audio"}
CATEGORIES = {
    "position_act": {"folder": "positions", "about": "a sexual position or act"},
    "body": {"folder": "body", "about": "anatomy, body shape, a body part"},
    "fluid_effect": {"folder": "fluids", "about": "cum, drool, sweat and similar"},
    "clothing_concept": {"folder": "concepts", "about": "outfit, prop, situation, scenario"},
    "camera": {"folder": "camera", "about": "viewpoint, framing, POV, composition"},
    "style": {"folder": "style", "about": "art, look or film style"},
    "character": {"folder": "characters", "about": "a specific person or character"},
    "quality": {"folder": "quality", "about": "realism, detail, skin, lighting, general enhancer"},
    "nsfw_general": {"folder": "nsfw", "about": "general NSFW unlocker"},
    "speed": {"folder": "speed", "about": "turbo, lightning, distill, few-step"},
    "edit": {"folder": "edit", "about": "image or video editing tools: swap, inpaint, edit-instruction LoRAs, reference or identity transfer"},
    "voice_audio": {"folder": "audio", "about": "accent, voice, speech or sound for MiniMax H3"},
    "music": {"folder": "music", "about": "ACE-Step music"},
    "motion": {"folder": "motion", "about": "video motion, action or camera motion for MiniMax H3"},
    "slider": {"folder": "sliders", "about": "a slider that dials one trait up or down (breast size, weight, age)"},
    "unknown": {"folder": "other", "about": "cannot be told from what is known"},
}
NOTE_FIELDS = ("does", "when", "triggers", "strength", "enabled")
SKIP = {"examples", "recipes", "put_loras_here"}
NAME = re.compile(r"^[A-Za-z0-9 _\-().+]{3,60}$")
# what never holds a LoRA path, or is too big to be the user's own text
BINARY = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".wav", ".mp3", ".flac", ".safetensors", ".gguf", ".bin",
          ".pt", ".pth", ".ckpt", ".npy", ".npz", ".key", ".part", ".onnx"}
TEXT_MAX = 50 * 2 ** 20
# a moved path is only rewritten where it starts a value, so "a.safetensors" never touches "sub/a.safetensors" or "my a.safetensors"
_STARTS = r"(?<![^\"'`:=,<>\[{(|\n\r\t])"

RULES = """You sort one LoRA of an NSFW image, video and audio pack. Read its facts and answer with JSON only:
{"category": "...", "name": "...", "does": "...", "when": "...", "triggers": "...", "strength": 0.8, "enabled": true}

category, one of:
""" + "\n".join(f"- {key}: {value['about']}" for key, value in CATEGORIES.items()) + """
An ACE (music) LoRA is always music. Use the descriptions, the trained words and the file and folder names; do not guess an act from a vague name. When unsure, unknown.

name: the new file name without folder or extension, "<What it is or does> - <short source tag>".
- First part: plain English, 2-6 words, what the LoRA shows or does, as a user would search for it: "Doggy style from side", "Missionary POV", "Atlanta accent female", "Cum dripping from pussy", "Breast size slider", "Character swap". Capitalize only the first word and proper nouns.
- Second part: what tells it apart and keeps its origin recognizable: its activation token if it has one (krea2doggy), else a short form of the author or model name, plus the version when there is one (v2, e20, epoch10). Examples: "Doggy style from side - krea2doggy", "Natural breasts - Novarchi v3".
- At most 60 characters; only ASCII letters, digits, space, hyphen, underscore, parentheses, period and plus. No family or category word unless it is part of what the LoRA is. Different from every name already used in its family.

The notes feed a prompt writer that sees the switched-on LoRAs of the run's model as "name; strength; word it reacts to: <triggers>; what it does: <does>; when it fits: <when>" and picks what a request needs. A LoRA is shortlisted when the request contains one of its triggers or is close in meaning to its name, does, when and triggers; its triggers are then added to the prompt. Name acts and body parts literally and plainly, no euphemism, no commentary. If the current note's does and when are already good and specific, keep them word for word.
- does: at most 20 words, concrete: what it makes appear, happen or be heard. Empty for unknown.
- when: at most 25 words: the requests that call for it. When it overlaps similar LoRAs (several doggy style ones), say what sets it apart (viewpoint, standing or kneeling, solo or couple, POV, side view, group).
- triggers: comma list: its own activation token(s) from the trained words (the made-up word like "kreamissionary") plus 1-3 short phrases a user would type ("missionary", "doggy style"). Never generic tags that match almost any request: 1girl, 1boy, hetero, realistic, photorealistic, uncensored, nude, completely nude, sex, penis, pussy, breasts, nipples, long hair, hair colours, indoors, solo focus, jewelry and the like. For speed, quality, style, edit, character and unknown: empty unless a token is needed for it to work.
- strength: the strength the description recommends (the middle of a recommended range); else the current note's strength when it is not 0.8, the old default; else 1.0.
- enabled: true for position_act, body, fluid_effect, clothing_concept, camera, voice_audio, motion, body-shape sliders (breast size, weight) and nsfw_general (only as a fallback: its when says "only when the request is explicit and no more specific LoRA fits"). false for style, quality, speed, edit, character, music, unknown, every other slider (age above all), and every family other than krea2, minimax_h3, minimax_image, moss_image and anima. A current note that is enabled stays enabled unless the LoRA is clearly speed, quality or edit."""

_headers = {}  # file path -> ((mtime, size), facts from its safetensors header)
_running = asyncio.Lock()


def protected(name):
    """The pack loads these by name: the edit modes' LoRAs and the Director's swap LoRAs keep their place and name."""
    loaded = {Path(each).name for each in (*edit_loras.REQUIRED, *(alias for aliases in edit_loras.ALIASES.values() for alias in aliases))}
    return lora_loader.managed(name) or Path(name).name in loaded


def _skipped(name):
    return bool(SKIP & {*Path(name).parts, Path(name).stem})


def placed(name, family):
    """True when the file sits at `<family folder>/<category folder>/<file>`."""
    parts = Path(name).parts
    folders = {"music"} if family == "ace" else {value["folder"] for value in CATEGORIES.values()}
    return len(parts) == 3 and parts[0] == FOLDERS[family] and parts[1] in folders


def _trim(text, limit):
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def _header(path):
    """What the training metadata in the safetensors header says; the header alone is read, once per file version."""
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _headers.get(path)
    if cached and cached[0] == key:
        return cached[1]
    meta = {}
    if path.endswith(".safetensors"):
        try:
            with open(path, "rb") as handle:
                size = struct.unpack("<Q", handle.read(8))[0]
                meta = json.loads(handle.read(min(size, 64 * 2 ** 20))).get("__metadata__") or {}
        except (OSError, ValueError, struct.error):  # a file still being copied in has no complete header yet
            meta = {}
    tags = Counter()
    try:
        frequency = json.loads(meta.get("ss_tag_frequency") or "{}")
    except ValueError:
        frequency = {}
    for dataset in frequency.values() if isinstance(frequency, dict) else ():
        for tag, count in dataset.items() if isinstance(dataset, dict) else ():
            tags[str(tag).strip()] += count if isinstance(count, (int, float)) else 0
    facts = {"output_name": meta.get("ss_output_name", ""), "base_model": meta.get("ss_base_model_version", ""),
             "title": meta.get("modelspec.title", ""), "description": _trim(meta.get("modelspec.description"), 400),
             "trigger": meta.get("modelspec.trigger_phrase", ""), "tags": [tag for tag, _ in tags.most_common(12) if tag]}
    facts = {key: value for key, value in facts.items() if value}
    _headers[path] = (key, facts)
    return facts


def _card(path):
    """What the LoRA Manager knows from Civitai (`<stem>.metadata.json`)."""
    try:
        card = json.loads(Path(os.path.splitext(path)[0] + ".metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    civitai = card.get("civitai") or {}
    model = civitai.get("model") or {}
    facts = {"model": model.get("name") or card.get("model_name") or "", "version": civitai.get("name") or "",
             "base_model": civitai.get("baseModel") or card.get("base_model") or "", "trained_words": (civitai.get("trainedWords") or [])[:6],
             "tags": (model.get("tags") or card.get("tags") or [])[:12],
             "description": _trim(lora_loader._plain(card.get("modelDescription") or model.get("description") or ""), 900),
             "version_description": _trim(lora_loader._plain(civitai.get("description") or ""), 400)}
    return {key: value for key, value in facts.items() if value}


def _library():
    """(name, path, family) of every LoRA the tidy may look at, and the stems each family already uses."""
    found, names = [], {}
    for name in folder_paths.get_filename_list("loras"):
        path = folder_paths.get_full_path("loras", name)
        if path is None:
            continue
        family = auto_loras.family_of(name)
        names.setdefault(family, {}).setdefault(Path(name).stem.casefold(), set()).add(name)
        if not protected(name) and not _skipped(name):
            found.append((name, path, family))
    return found, names


def scan():
    """Every LoRA out of place or without a note, with the facts the chat model needs to place and describe it."""
    found, names = _library()
    items = []
    for name, path, family in found:
        move = family in FOLDERS and not placed(name, family)
        note = auto_loras._read_sidecar(auto_loras.sidecar(path))
        if not move and note is not None and family:
            continue
        item = {"file": name, "family": family, "mb": round(os.path.getsize(path) / 2 ** 20), "move": move, "note": note is not None}
        header, card = _header(path), _card(path)
        if header:
            item["metadata"] = header
        if card:
            item["civitai"] = card
        if note is not None:
            item["current"] = {key: note.get(key) for key in (*NOTE_FIELDS, "clip") if key in note}
        items.append(item)
    used = {family: sorted(Path(next(iter(files))).stem for files in stems.values()) for family, stems in names.items() if family in FOLDERS}
    return {"items": items, "names": used}


def queue_busy():
    running, pending = PromptServer.instance.prompt_queue.get_current_queue_volatile()
    return bool(running or pending)


def _root(path):
    return next(Path(root) for root in folder_paths.get_folder_paths("loras") if Path(path).is_relative_to(root))


def _target(item, file, family, names):
    """The folder-relative name the item asks for, checked; the file's own name when it asks for no move."""
    if not item.get("category") and not item.get("name"):
        return file
    if family not in FOLDERS:
        raise ValueError("Its model family is unknown, so it stays where it is. Send only a note for it.")
    category = "music" if family == "ace" else str(item.get("category") or "")
    if category not in CATEGORIES:
        raise ValueError(f"Unknown category {category!r}.")
    stem = Path(file).stem
    name = str(item.get("name") or stem).strip()
    if name != stem and not NAME.match(name):
        raise ValueError(f"{name!r} is not a usable name: 3 to 60 letters, digits, spaces or - _ ( ) . +")
    if names.get(family, {}).get(name.casefold(), set()) - {file}:
        raise ValueError(f'Another {FOLDERS[family]} LoRA is already called "{name}".')
    return f"{FOLDERS[family]}/{CATEGORIES[category]['folder']}/{name}{Path(file).suffix}"


async def _manager(route, body):
    """One call to the LoRA Manager on this server; {} when it is not installed or the call fails."""
    server = PromptServer.instance
    host = "127.0.0.1" if server.address in ("0.0.0.0", "::", "") else server.address
    url = f"http://{f'[{host}]' if ':' in host else host}:{server.port}/api/lm/loras/{route}"
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600)) as session, session.post(url, json=body) as response:
            return await response.json(content_type=None) if response.status == 200 else {}
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        return {}


def move_by_hand(source, target):
    """Move a LoRA and every companion named `<stem>.…` beside it (previews, metadata, our note), renamed to the new stem."""
    models = tuple(folder_paths.folder_names_and_paths["loras"][1])
    pairs = [(source.parent / each, target.parent / (target.stem + each[len(source.stem):])) for each in sorted(os.listdir(source.parent))
             if each == source.name or (each.startswith(source.stem + ".") and not each.endswith(models))]
    taken = [str(destination) for _, destination in pairs if destination.exists()]
    if taken:
        raise FileExistsError(f"Already there: {', '.join(taken)}")
    target.parent.mkdir(parents=True, exist_ok=True)
    for origin, destination in pairs:
        shutil.move(origin, destination)


async def move(passed, target):
    """Move and rename through the LoRA Manager, by hand for whatever it did not do; every place the file lands is added to `passed`."""
    target.parent.mkdir(parents=True, exist_ok=True)
    source = current = passed[-1]
    if source.parent != target.parent:
        result = await _manager("move_model", {"file_path": str(source), "target_path": str(target.parent)})
        landed = Path(result.get("new_file_path") or target.parent / source.name)
        if result.get("success") and landed.is_file():
            current = landed
            passed.append(landed)
    if current.parent == target.parent and current.name != target.name:
        result = await _manager("rename", {"file_path": str(current), "new_file_name": target.stem})
        landed = Path(result.get("new_file_path") or target)
        if result.get("success") and landed.is_file():
            current = landed
            passed.append(landed)
    if current != target:
        await asyncio.to_thread(move_by_hand, current, target)


def _write_note(target, old_note, note):
    """Our note at the new place: the posted wording in our own words, else the old note as it was."""
    body = dict(old_note or {})
    if note:
        body.update({key: note[key] for key in NOTE_FIELDS if key in note}, triggers_source="own words")
    body["file"] = target
    return auto_loras.save(body, fresh=True)


# removed LoRAs leave the synced models folder but stay on this machine, in case one was wrong
REMOVED = Path(folder_paths.base_path).parent / "lora_backup_removed"


def remove(file):
    """Moves a LoRA and its companions out of the models folder, into a dated backup folder beside ComfyUI."""
    path = folder_paths.get_full_path("loras", file)
    # ComfyUI drops a leading ".." when it looks a file up; the folder it goes to is built from the name as given
    if path is None or ".." in Path(file).parts:
        raise ValueError(f"No LoRA called {file!r} in the loras folder.")
    if protected(file) or _skipped(file):
        raise ValueError("The pack loads this LoRA by its name; it stays as it is.")
    target = REMOVED / time.strftime("%Y%m%d") / file
    move_by_hand(Path(path), target)
    lora_loader._index.pop(file, None)
    return str(target)


async def apply_one(item, names, moved, left):
    """Place one LoRA and write its note; returns its new name. `moved` and `left` get what was moved, also when a later step fails."""
    file = str(item.get("file") or "")
    path = folder_paths.get_full_path("loras", file)
    if path is None:
        raise ValueError(f"No LoRA called {file!r} in the loras folder.")
    if protected(file) or _skipped(file):
        raise ValueError("The pack loads this LoRA by its name; it stays as it is.")
    family = auto_loras.family_of(file)
    target = _target(item, file, family, names)
    root = _root(path)
    if target != file and os.path.lexists(root / target):
        raise ValueError(f"{target} already exists.")
    old_note = auto_loras._read_sidecar(auto_loras.sidecar(path))
    note = item.get("note") if isinstance(item.get("note"), dict) else None
    if target != file:
        passed = [Path(path)]
        try:
            await move(passed, root / target)
        finally:
            landed = next((place for place in (root / target, *reversed(passed)) if place.is_file()), Path(path))
            if landed != Path(path):
                moved[file] = landed.relative_to(root).as_posix()
                left.add(Path(path).parent)
                lora_loader._index.pop(file, None)
                stems = names.setdefault(family, {})
                stems.get(Path(file).stem.casefold(), set()).discard(file)
                stems.setdefault(landed.stem.casefold(), set()).add(moved[file])
        for place in passed:
            stale = auto_loras.sidecar(place)
            if place != root / target and stale.is_file():
                stale.unlink()
    if note or old_note:
        await asyncio.to_thread(_write_note, target, old_note, note)
    return target


def _variants(old, new):
    """(old, new) as a path may be written: forward or back slashes, as is or escaped once or twice inside JSON strings.
    Forward slashes and plain forms come first: a path without a folder reads the same either way."""
    pairs = []
    for separator in ("/", "\\"):
        for ascii_only in (False, True):
            a, b = old.replace("/", separator), new.replace("/", separator)
            for _ in range(3):
                pairs.append((a, b))
                a, b = json.dumps(a, ensure_ascii=ascii_only)[1:-1], json.dumps(b, ensure_ascii=ascii_only)[1:-1]
    return pairs


def _texts():
    """(file, where its backup goes) for every workflow and every text file of the Samurai Forge data."""
    workflows = Path(folder_paths.get_user_directory()) / "default" / "workflows"
    found = [(path, Path("workflows") / path.relative_to(workflows)) for path in workflows.rglob("*.json")] if workflows.is_dir() else []
    backups = data_store.path("backups")
    if data_store.ROOT.is_dir():
        found += [(path, Path("SamuraiForge") / path.relative_to(data_store.ROOT)) for path in data_store.ROOT.rglob("*")
                  if path.is_file() and path.suffix.lower() not in BINARY and not path.is_relative_to(backups) and path.stat().st_size <= TEXT_MAX]
    return [(path, backup) for path, backup in found if "sync-conflict" not in path.name]


def rewrite(moved):
    """Point workflows, scenes, works, chats, the hidden list and every other saved text at the new paths; returns how many files changed.
    Every changed file is backed up first. Contents are never printed: they are the user's own prompts."""
    mapping = {}
    for old, new in moved.items():
        for written, rewritten in _variants(old, new):
            mapping.setdefault(written, rewritten)
    if not mapping:
        return 0
    # longest first, so a path is never cut short by another that it starts with
    pattern = re.compile(_STARTS + "(?:" + "|".join(map(re.escape, sorted(mapping, key=len, reverse=True))) + r")(?!\w)")
    backups = data_store.path("backups", "lora-tidy", time.strftime("%Y%m%d-%H%M%S"))
    changed = 0
    for path, backup in _texts():
        try:
            raw = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        sealed, version = raw.startswith("enc:"), path.suffix == ".version"
        try:
            # a version is packed below its encryption
            text = json.dumps(versions._read(path)) if version else show(raw) if sealed else raw
        except (ValueError, zlib.error):
            continue
        new = pattern.sub(lambda found: mapping[found.group(0)], text)
        if not text or new == text:
            continue
        (backups / backup).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, backups / backup)
        if version:
            versions._write(path, json.loads(new))
        else:
            data_store.write_text(path, hide(new) if sealed else new, path.stat().st_mode & 0o777)
        changed += 1
    return changed


def prune(folders):
    """Remove the category folders the moves left empty, never a family folder itself or anything outside them."""
    for folder in sorted(folders, key=lambda each: -len(each.parts)):
        root = _root(folder)
        parts = folder.relative_to(root).parts
        if not parts or parts[0] not in FOLDERS.values():
            continue
        while folder != root / parts[0] and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent


async def apply(items):
    _, names = await asyncio.to_thread(_library)
    results, moved, left = [], {}, set()
    for item in items:
        file = str(item.get("file") or "") if isinstance(item, dict) else ""
        try:
            if queue_busy():
                raise ValueError("A run started, so this one was left as it is. Apply it again once the queue is empty.")
            if item.get("remove") is True:
                results.append({"file": file, "to": await asyncio.to_thread(remove, file), "ok": True, "error": "", "removed": True})
                continue
            new = await apply_one(item, names, moved, left)
        except (ValueError, OSError) as error:
            results.append({"file": file, "to": moved.get(file, file), "ok": False, "error": str(error)})
            continue
        results.append({"file": file, "to": new, "ok": True, "error": ""})
    rewritten = await asyncio.to_thread(rewrite, moved)
    await asyncio.to_thread(prune, left)
    return {"results": results, "rewritten": rewritten}


def similar(rows, limit=3, floor=.72):
    """For each planned row, the LoRAs of its model closest in meaning (other rows and noted ones, on or off): the overlaps to ask the user about."""
    found = []
    for family in {row.get("family") for row in rows}:
        mine = [row for row in rows if row.get("family") == family]
        known = [entry for entry in auto_loras.entries(family) if entry["file"] not in {row.get("file") for row in mine}]
        pool = mine + known
        if len(pool) < 2:
            continue
        vectors = auto_loras.embed([auto_loras._entry_text(entry) for entry in pool])
        scores = vectors[:len(mine)] @ vectors.T
        for index, row in enumerate(mine):
            ranked = sorted(((float(score), pool[other]["file"]) for other, score in enumerate(scores[index]) if other != index), reverse=True)
            found += [{"file": row["file"], "other": other, "score": round(score, 3)} for score, other in ranked[:limit] if score >= floor]
            # the very same file under another name: only hashed when one of the noted LoRAs has its size
            path = folder_paths.get_full_path("loras", row["file"])
            twins = [entry for entry in known if path and entry.get("size") == os.path.getsize(path)]
            if twins:
                digest = auto_loras.digest(path)
                found += [{"file": row["file"], "other": entry["file"], "score": 1.0, "same_file": True} for entry in twins if entry.get("sha256") == digest]
    return found


routes = PromptServer.instance.routes


@routes.post("/samuraiforge/v2/lora-tidy/similar")
async def _similar_route(request):
    rows = [row for row in (await request.json()).get("rows") or [] if isinstance(row, dict) and row.get("file")]
    return web.json_response({"pairs": await asyncio.to_thread(similar, rows)})


@routes.get("/samuraiforge/v2/lora-tidy/scan")
async def _scan_route(request):
    return web.json_response({"rules": RULES, "categories": CATEGORIES, "families": FOLDERS, **await asyncio.to_thread(scan)})


@routes.post("/samuraiforge/v2/lora-tidy/apply")
async def _apply_route(request):
    items = (await request.json()).get("items")
    if not isinstance(items, list) or not items:
        return web.json_response({"error": "Nothing to apply."}, status=400)
    if _running.locked():
        return web.json_response({"error": "LoRAs are being tidied already."}, status=409)
    if queue_busy():
        return web.json_response({"error": "ComfyUI is running or has queued work. Tidy the LoRAs once the queue is empty."}, status=409)
    async with _running:
        return web.json_response(await apply(items))


NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

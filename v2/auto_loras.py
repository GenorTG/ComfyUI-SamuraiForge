"""LoRAs the prompt writer may add on its own: what each one does, when it fits, and how strong.

Every entry is stored in a sidecar next to its LoRA (`<file>.samuraiforge.json`), so it travels with the file.
The sidecar keeps the file's sha256 and size, so an entry finds its LoRA again after a move, a rename or a re-download.
Nothing is offered unless its entry is switched on. Samurai Forge's own data folder keeps the list for LoRAs outside
every lora folder.
"""
import hashlib
import json
import re
from pathlib import Path

import folder_paths
import numpy as np
import torch
from aiohttp import web
from server import PromptServer

from .. import data_store, lora_loader
from ..console import say

SUFFIX = ".samuraiforge.json"
LEGACY = data_store.path("auto_loras.json")
FAMILIES = {"krea2": "Krea 2", "moss_image": "MOSS Image", "minimax_image": "MiniMax H3 Image", "anima": "Anima", "minimax_h3": "MiniMax H3"}
TRIGGER_SOURCES = ("own words", "own words and metadata", "metadata only", "none")
NAME_MAX = 80
# words too common to say anything about the request; they never act as triggers
STOPWORDS = {"a", "an", "and", "are", "at", "by", "for", "from", "her", "his", "in", "is", "its",
             "of", "on", "or", "the", "their", "to", "with"}
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
_EMBEDDER = {}
_index = {}  # sidecar path -> ((mtime, size), entry)


def _embedder():
    """The embedding model and its tokenizer, loaded once per session; a download only happens the first time."""
    if "model" not in _EMBEDDER:
        from transformers import AutoModel, AutoTokenizer
        say(f"automatic LoRAs: loading {EMBED_MODEL} (downloaded on first use)...")
        tokenizer = AutoTokenizer.from_pretrained(EMBED_MODEL)
        model = AutoModel.from_pretrained(EMBED_MODEL).eval()
        model.to("cuda" if torch.cuda.is_available() else "cpu")
        _EMBEDDER.update(tokenizer=tokenizer, model=model)
    return _EMBEDDER["tokenizer"], _EMBEDDER["model"]


def embed(texts):
    tokenizer, model = _embedder()
    vectors = []
    with torch.no_grad():
        for start in range(0, len(texts), 32):
            batch = tokenizer(texts[start:start + 32], padding=True, truncation=True, max_length=256, return_tensors="pt").to(model.device)
            hidden = model(**batch).last_hidden_state
            mask = batch["attention_mask"].unsqueeze(-1)
            pooled = (hidden * mask).sum(1) / mask.sum(1).clamp(min=1)
            vectors.append(torch.nn.functional.normalize(pooled, dim=-1).cpu().numpy())
    return np.concatenate(vectors) if vectors else np.zeros((0, 384), dtype=np.float32)


def _roots():
    return [Path(path) for path in folder_paths.get_folder_paths("loras")]


def lora_files():
    """Every lora file with its folder-relative name, but the ones the Director puts on itself."""
    for name in folder_paths.get_filename_list("loras"):
        if lora_loader.managed(name):
            continue
        path = folder_paths.get_full_path("loras", name)
        if path:
            yield name, Path(path)


def sidecar(path):
    return Path(str(path) + SUFFIX)


def digest(path):
    sha = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def _relative(path):
    for root in _roots():
        try:
            return path.relative_to(root).as_posix()
        except ValueError:
            continue
    return str(path)


def pretty_name(file):
    """The name the writer calls a LoRA by: its file name without folder, extension or a stray sidecar suffix."""
    stem = re.sub(r"(?i)\.(safetensors|ckpt|pt|pth|bin)$", "", Path(file).name)
    stem = re.split(r"(?i)\.safetensors", stem)[0]
    stem = re.sub(r"[_+]+", " ", stem)
    stem = re.sub(r"\s{2,}", " ", stem).strip(" -.")
    if len(stem) > 60:
        stem = stem[:60].rsplit(" ", 1)[0] or stem[:60]
    return (stem or Path(file).stem)[:NAME_MAX]


def folder_of(file):
    parent = Path(file).parent.as_posix()
    return "" if parent == "." else parent


def resolve(entry):
    """The current folder-relative name of the entry's lora: its saved name, or a file with the same size and sha256."""
    name = entry.get("file") or ""
    if name and folder_paths.get_full_path("loras", name):
        return name
    want = entry.get("sha256")
    if not want:
        return ""
    size = entry.get("size")
    for candidate, path in lora_files():
        if size and path.stat().st_size != size:
            continue
        try:
            if digest(path) == want:
                return candidate
        except OSError:
            continue
    return ""


def _read_sidecar(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _scanned():
    """(every entry, by sidecar), re-reading only sidecars that changed."""
    found = []
    for _, path in lora_files():
        place = sidecar(path)
        try:
            stat = place.stat()
        except OSError:
            continue
        key = (stat.st_mtime_ns, stat.st_size)
        cached = _index.get(str(place))
        if cached is None or cached[0] != key:
            data = _read_sidecar(place)
            if data is None:
                continue
            cached = _index[str(place)] = (key, data)
        entry = dict(cached[1])
        entry.setdefault("file", _relative(path))
        found.append(entry)
    for path in list(_index):
        if not Path(path).is_file():
            _index.pop(path)
    return found


def _legacy():
    data = data_store.read_json(LEGACY)
    if not isinstance(data, dict):
        return []
    return [entry for listed in data.values() if isinstance(listed, list) for entry in listed if isinstance(entry, dict)]


def entries(family=""):
    """Every entry, from the sidecars and the legacy list; entries whose lora is gone are dropped."""
    listed = []
    seen = set()
    for entry in [*_scanned(), *_legacy()]:
        name = resolve(entry)
        if not name:
            continue
        entry = {**entry, "file": name, "family": entry.get("family") or family_of(name),
                 "name": pretty_name(name), "folder": folder_of(name)}
        if family and entry["family"] != family:
            continue
        key = name
        if key in seen:
            continue
        seen.add(key)
        entry["words"] = metadata_words(name)
        listed.append(entry)
    return listed


def available(family=""):
    """LoRAs in the library that have no entry yet, so they can be picked straight from the list."""
    found = []
    for name, path in lora_files():
        if sidecar(path).is_file():
            continue
        owner = family_of(name)
        if family and owner and owner != family:
            continue
        found.append({"file": name, "name": pretty_name(name), "family": owner, "folder": folder_of(name)})
    return found


def family_of(name):
    entry = lora_loader._describe(name) or {}
    return entry.get("family") or ""


def usable(family):
    return [entry for entry in entries(family) if entry.get("enabled")]


def metadata_words(file):
    """The trained words a LoRA's sidecar carries, if any; a sidecar may hold them as one comma list."""
    entry = lora_loader._describe(file) or {}
    words = []
    for value in entry.get("words") or []:
        words += [part.strip() for part in str(value).split(",") if part.strip()]
    return words


# what only makes a picture faster or cleaner says nothing about what is in it
_TECHNICAL = re.compile(r"(?i)(?:turbo|lightning|lcm|hyper|dmd|distill|detail|sharp|quality|upscal|enhanc|realis|refine)")
_ACCENT = re.compile(r"(?i)\b(?!(?:an?|the|this|with|strong|heavy|thick|light|slight|native|voice|speech|any|no|of|and|for|fe?male|wom[ae]n|minimax|lora|video|audio|model|various|multiple|different|several)\b)([a-z]{4,})(?: fe?male)? accents?\b")
# accents whose file is named otherwise than the words they were trained on
_ACCENT_WORDS = {"Northern Ireland": "Northern Irish", "Quebecois French": "Quebecois"}
# "Female-Accents-New Jersey-v2-e20": what follows the word, up to the version
_ACCENT_AFTER = re.compile(r"(?i)\baccents? ((?:(?!(?:lora|minimax|voice|audio|version|for|video|model|fe?male)\b)[a-z]{3,}(?: |$)){1,3})")


def about(file):
    """What is known about a LoRA in one line: the user's own words about it first, then its notes, its description and its trained words."""
    path = folder_paths.get_full_path("loras", file)
    if path is None:
        return ""
    own = _read_sidecar(sidecar(path)) or {}
    try:
        card = json.loads(Path(path).with_suffix(".metadata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        card = {}
    said = own.get("does") or card.get("notes") or lora_loader._plain(card.get("modelDescription") or "")
    said = " ".join(str(said).split())
    said = said if len(said) <= 220 else said[:220].rsplit(" ", 1)[0] + "…"
    title = str(card.get("model_name") or "").strip()
    words = ", ".join(metadata_words(file)[:8])
    return "; ".join(part for part in (title if title.lower() != Path(file).stem.lower() else "", said, f"trained on the words: {words}" if words else "") if part)


def accent(active):
    """The accent a switched-on LoRA gives to the voices, such as "Russian", or ""."""
    for entry in active:
        if entry["strength"] <= 0:
            continue
        name = re.sub(r"(?<=[a-z])(?=[A-Z])|[_\-.]+", " ", Path(entry["name"]).stem)
        found = _ACCENT.search(name) or _ACCENT_AFTER.search(name) or _ACCENT.search(entry["about"])
        if found:
            spoken = found.group(1).strip().title()
            return _ACCENT_WORDS.get(spoken, spoken)
    return ""


def telling(active):
    """The LoRAs of a run that change what is shown or heard, not only how fast or clean it comes out."""
    return [entry for entry in active if entry["strength"] and not lora_loader.managed(entry["name"]) and not _TECHNICAL.search(Path(entry["name"]).stem)]


def trigger_words(entry):
    """The wording this entry allows for trigger words, in the order it is allowed."""
    source = entry.get("triggers_source") or TRIGGER_SOURCES[0]
    words = []
    if source in (TRIGGER_SOURCES[0], TRIGGER_SOURCES[1]):
        # a phrase stays whole: "doggy style" split into words would match every request that says "style"
        words += [word for word in re.split(r"\s*,\s*", entry.get("triggers", "").strip()) if word and word.lower() not in STOPWORDS]
    if source in (TRIGGER_SOURCES[1], TRIGGER_SOURCES[2]):
        words += metadata_words(entry.get("file", ""))
    return list(dict.fromkeys(words))


def _clean(body, existing=None):
    """A complete entry; the name comes from the file, `strength` and `clip` are clamped to something loadable."""
    file = str(body.get("file") or (existing or {}).get("file") or "").strip()
    if not file:
        raise ValueError("Pick the LoRA file.")
    path = folder_paths.get_full_path("loras", file)
    if path is None:
        raise ValueError(f"No LoRA called {file!r} in the loras folder.")
    try:
        strength = round(float(body.get("strength", (existing or {}).get("strength", 0.8))), 2)
    except (TypeError, ValueError):
        strength = 0.8
    try:
        clip = round(float(body.get("clip", (existing or {}).get("clip", strength))), 2)
    except (TypeError, ValueError):
        clip = strength
    triggers = body.get("triggers", (existing or {}).get("triggers", ""))
    if isinstance(triggers, list):
        triggers = ", ".join(str(part).strip() for part in triggers if str(part).strip())
    source = str(body.get("triggers_source", (existing or {}).get("triggers_source", TRIGGER_SOURCES[0])))
    if source not in TRIGGER_SOURCES:
        source = TRIGGER_SOURCES[0]
    stat = Path(path).stat()
    return {"name": pretty_name(file), "file": file, "family": family_of(file),
            "sha256": digest(path), "size": stat.st_size,
            "does": str(body.get("does", (existing or {}).get("does", ""))).strip(),
            "triggers": str(triggers or "").strip(), "triggers_source": source,
            "when": str(body.get("when", (existing or {}).get("when", ""))).strip(),
            "strength": max(-2.0, min(2.0, strength)), "clip": max(-2.0, min(2.0, clip)),
            "enabled": bool(body.get("enabled", (existing or {}).get("enabled", False)))}


def save(body, fresh=False):
    """Write the entry for this file. A fresh entry keeps the values it was posted with."""
    file = str(body.get("file") or "").strip()
    if not file:
        raise ValueError("Pick the LoRA file.")
    path = folder_paths.get_full_path("loras", file)
    if path is None:
        raise ValueError(f"No LoRA called {file!r} in the loras folder.")
    place = sidecar(path)
    entry = _clean(body, None if fresh else _read_sidecar(place))
    data_store.write_json(place, entry)
    with open(place, encoding="utf-8") as handle:
        _index[str(place)] = ((place.stat().st_mtime_ns, place.stat().st_size), json.load(handle))
    return entry


def set_enabled(file, enabled):
    """Switch one entry on or off without touching its wording."""
    path = folder_paths.get_full_path("loras", file)
    if path is None:
        return False
    place = sidecar(path)
    entry = _read_sidecar(place)
    if entry is None:
        return False
    entry["enabled"] = bool(enabled)
    entry["name"] = pretty_name(file)
    data_store.write_json(place, entry)
    return True


def delete(name_or_file):
    """Remove the sidecar of the entry with this name (or file); False when there was none."""
    for entry in entries():
        if entry.get("name") != name_or_file and entry.get("file") != name_or_file:
            continue
        path = folder_paths.get_full_path("loras", entry["file"])
        if path is None:
            continue
        place = sidecar(path)
        if not place.is_file():
            continue
        place.unlink()
        _index.pop(str(place), None)
        return True
    return False


def _entry_text(entry):
    """What the embedder compares: the name, the effect, the conditions and the wording."""
    return " ".join([entry.get("name") or "", entry.get("does") or "", entry.get("when") or "", entry.get("triggers") or ""]).strip()


_INDEX_CACHE = {}


def _vectors(family, listed):
    stamp = tuple((entry["file"], entry.get("does") or "", entry.get("when") or "", entry.get("triggers") or "") for entry in listed)
    cached = _INDEX_CACHE.get(family)
    if cached and cached[0] == stamp:
        return cached[1]
    try:
        vectors = embed([_entry_text(entry) for entry in listed])
    except Exception as error:  # a download or model failure must not stop the writer
        say(f"auto LoRA vectors unavailable ({error}); using wording only.", "warn")
        return None
    _INDEX_CACHE[family] = (stamp, vectors)
    return vectors


def rank(family, text, limit=8, threshold=0.0):
    """The enabled entries closest in meaning to the request: (entry, score), best first; [] without the embedder."""
    listed = usable(family)
    if not listed:
        return []
    vectors = _vectors(family, listed)
    if vectors is None or len(vectors) != len(listed):
        return []
    try:
        query = embed([text or ""])[0]
    except Exception as error:
        say(f"auto LoRA vectors unavailable ({error}); using wording only.", "warn")
        return []
    scored = sorted(zip(listed, (vectors @ query).tolist()), key=lambda pair: -float(pair[1]))
    return [(entry, round(float(score), 3)) for entry, score in scored[:limit] if score >= threshold]


def render(entries, scores=None):
    lines = []
    for entry in entries:
        parts = [entry["name"], f'file {entry["file"]}', f"strength {entry['strength']}"]
        words = trigger_words(entry)
        if words:
            parts.append("word it reacts to: " + ", ".join(words))
        if entry.get("does"):
            parts.append("what it does: " + entry["does"])
        if entry.get("when"):
            parts.append("when it fits: " + entry["when"])
        if scores and scores.get(entry["file"]) is not None:
            parts.append(f"meaning match {scores[entry['file']]}")
        lines.append("- " + "; ".join(parts))
    return "\n".join(lines)


def block(family):
    """The list as the writer reads it: one line per enabled LoRA, with its trigger wording and its conditions."""
    listed = usable(family)
    return render(listed) if listed else ""


def shortlist(family, text, limit=6):
    """(entries this request should consider, {file: meaning score}); every entry when nothing fits."""
    listed = usable(family)
    if not listed:
        return [], {}
    lower = (text or "").lower()
    hits = [entry for entry in listed if any(re.search(rf"(?<!\w){re.escape(word.lower())}(?!\w)", lower) for word in trigger_words(entry))]
    ranked = rank(family, text or "", limit=limit)
    scores = {entry["file"]: score for entry, score in ranked}
    chosen = list({entry["file"]: entry for entry in [*hits, *(entry for entry, _ in ranked)]}.values())
    return (chosen, scores) if chosen else (listed, {})


def block_for(family, text, limit=6):
    """The shortlist as the writer reads it: wording hits first, then the closest meanings."""
    chosen, scores = shortlist(family, text, limit)
    return render(chosen, scores) if chosen else ""


routes = PromptServer.instance.routes


@routes.post("/samuraiforge/v2/lora-notes")
async def _notes_route(request):
    """What is known about the LoRAs of the open workflow, for the chat."""
    names = (await request.json()).get("names") or []
    return web.json_response({"notes": {name: about(name) for name in names[:60] if isinstance(name, str)}})


@routes.get("/samuraiforge/v2/auto-loras")
async def _list(request):
    family = request.query.get("family", "")
    listed = entries(family)
    return web.json_response({"families": FAMILIES, "entries": listed, "available": available(family)})


@routes.post("/samuraiforge/v2/auto-loras")
async def _save(request):
    body = await request.json()
    try:
        entry = save(body, fresh=bool(body.get("fresh")))
    except (ValueError, OSError) as error:
        return web.json_response({"error": str(error)}, status=400)
    return web.json_response({"entry": entry})


@routes.post("/samuraiforge/v2/auto-loras/bulk")
async def _bulk(request):
    """Delete, offer or withdraw several entries at once; everything else on them stays as it is."""
    body = await request.json()
    files = [str(file) for file in body.get("files") or [] if str(file).strip()]
    action = str(body.get("action") or "delete")
    if not files:
        return web.json_response({"error": "Nothing selected."}, status=400)
    done = 0
    for file in files:
        if action == "delete":
            done += delete(file)
        else:
            done += set_enabled(file, action == "enable")
    return web.json_response({"done": done})


@routes.delete("/samuraiforge/v2/auto-loras")
async def _delete(request):
    if not delete(request.query.get("name", "")):
        return web.json_response({"error": "No such entry."}, status=404)
    return web.json_response({"ok": True})


NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

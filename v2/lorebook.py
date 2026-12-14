"""Lorebooks: background entries the prompt writer reads when the request names their keys.

A book is a SillyTavern World Info JSON file in the pack's lorebooks folder, so books can be written in SillyTavern's editor.
Read per entry: key, keysecondary with selective (any secondary key must also match), content, comment (the title),
constant, disable and order (lower comes first). Keys match whole words without case; a key written /like this/i is a regex.

With `semantic` on, entries are also ranked by meaning: one small embedding model (BAAI/bge-small-en-v1.5, about 130 MB,
downloaded on first use) embeds the request and the entry texts, and entries close enough to the request activate even
when the wording differs. Keyword hits still win; vectors only add entries, they never remove a keyword hit.
Under (all books) meaning may not add an act, an ending or bare-skin detail to a clothed request; a named book may.
An ethnicity woman/man pair is split by the request's gender, and one act, ending or foreplay entry survives per request.

tools/lorebook_check.py exercises these rules without starting ComfyUI.
"""
import json
import re
from pathlib import Path

from aiohttp import web
from server import PromptServer

import numpy as np
import torch
from comfy_api.latest import io

from .contracts import schema as nodes_schema, PIPE, ensure_pipe, evolve
from .. import data_store
from ..console import say

FOLDER = data_store.path("lorebooks")
LEGACY_FOLDER = Path(__file__).resolve().parent.parent / "lorebooks"
EMBED_MODEL = "BAAI/bge-small-en-v1.5"
ALL_BOOKS = "(all books)"
# legacy and duplicate books: the curated sex books and the SFW pose list already carry these
ALL_SKIP = {"samuraiforge_positions.json", "sfw_poses.json", "sexual_positions.json", "oral_hands.json", "prompt_wording.json"}
# under (all books) the acts and endings need a keyword hit, so meaning alone cannot pull a random act into a nude portrait
VECTOR_BLOCK = {"act", "ending", "setting", "ethnicity", "look", "cum", "pussy piercing", "foreskin", "balls", "balls hair",
    "age look", "areola", "ass", "body build", "body hair", "breast shape", "breast size", "brows",
    "cheekbones", "chin", "expression", "eye colour", "eye shape", "eye state", "face shape", "facial hair",
    "feet", "hair colour", "hair length", "hair texture", "hands", "hips", "lashes", "lips", "neck",
    "nipples", "nose", "posture", "pubic hair", "shoulders", "skin feature", "skin tone", "teeth", "thighs", "waist"}
# a clothed portrait must not pull genital detail on meaning alone
NUDE = re.compile(r"(?i)\b(?:nude|naked|nudity|topless|bottomless|sex|sexual|penis|cock|vagina|pussy|breasts?|nipples?|anus|anal|cum|erect|fuck|suck|lick)\b")
# groups that only mean something on bare skin and need a nude-leaning request before meaning may add them
NUDE_GROUPS = {"pubic hair", "pussy hair", "pussy look", "pussy moisture", "clitoris", "pussy piercing",
               "cock shape", "foreskin", "balls", "balls hair", "cum", "areola", "nipples"}
# an ethnicity book has a woman and a man entry on one key; the request's gender picks between them
FEMALE = re.compile(r"(?i)\b(?:woman|women|female|girl|girls|lady|ladies|she|her|hers|actress|bride|mother|mom|sister|daughter|wife|milf|lesbian)\b")
MALE = re.compile(r"(?i)\b(?:man|men|male|boy|boys|guy|guys|he|him|his|actor|groom|father|dad|brother|son|husband)\b")
FEMALE_ANATOMY = re.compile(r"(?i)\b(?:pussy|vulva|labia|clit|clitoris|vagina|breasts|nipples|areola)\b")
MALE_ANATOMY = re.compile(r"(?i)\b(?:cock|penis|balls|scrotum|foreskin|prostate|shaft|glans)\b")
FEMALE_TITLE = re.compile(r"(?i)\b(?:woman|women|female|girl|pussy|vulva|labia|clit|clitoris|breasts|areola|nipples)\b")
MALE_TITLE = re.compile(r"(?i)\b(?:man|men|male|boy|cock|penis|balls|scrotum|foreskin|facial hair|chest hair|adam's apple)\b")
Pipe = io.Custom(PIPE)
HEAD = ("# Background knowledge\n"
        "Facts about what this request names. Use those that fit it. The request wins over every line here, "
        "nothing here adds a person, act or object the request does not have, and nothing is copied word for word.")

_EMBEDDER = {}


def folder():
    """Where the books are read from: the data folder, or the pack's old one until they have been moved."""
    return data_store.folder_or_legacy(FOLDER, LEGACY_FOLDER)


def books():
    return sorted(path.name for path in folder().glob("*.json"))


@PromptServer.instance.routes.get("/samuraiforge/v2/lorebooks")
async def list_books(request):
    data = []
    for book in books():
        groups = {}
        for index, entry in enumerate(load(book)):
            groups.setdefault(entry.get("group") or "other", []).append({
                "index": index, "comment": entry.get("comment") or "", "pack": entry.get("pack") or entry.get("group") or "",
                "content": entry.get("content") or ""})
        data.append({"name": book, "skip": book in ALL_SKIP,
                     "groups": [{"name": name, "entries": entries} for name, entries in groups.items()]})
    return web.json_response({"books": data, "skip": sorted(ALL_SKIP)})


def _key(key):
    regex = re.fullmatch(r"/(.+)/([a-z]*)", key.strip())
    if regex:
        return re.compile(regex.group(1), re.I if "i" in regex.group(2) else 0)
    return re.compile(rf"(?<!\w){re.escape(key.strip())}(?!\w)", re.I)


def _hit(key, text):
    """Whether a key matches and is not denied by a no/not/never/without just before it."""
    if not _key(key).search(text):
        return False
    if key.lstrip().startswith("/"):
        return True
    return not re.search(rf"(?i)\b(?:no|not|never|without)\s+(?:\w+\s+)?{re.escape(key.strip())}\b", text)


def load(name):
    # the combo value comes back from the client: only a file listed in the folder is opened
    if name not in books():
        raise ValueError(f"Lorebook not found in {folder()}: {name}")
    entries = json.loads((folder() / name).read_text(encoding="utf-8"))["entries"]
    return [entry for entry in (entries.values() if isinstance(entries, dict) else entries) if not entry.get("disable") and entry.get("content", "").strip()]


def _entry_text(entry):
    return " ".join([entry.get("comment") or "", *(entry.get("key") or []), entry["content"]]).strip()


def _embedder():
    """The embedding model and its tokenizer, loaded once per session; a download only happens the first time."""
    if "model" not in _EMBEDDER:
        from transformers import AutoModel, AutoTokenizer
        say(f"lorebook vectors: loading {EMBED_MODEL} (downloaded on first use)...")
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


def _vectors(name, entries):
    """The book's entry vectors, cached next to the book and rebuilt when the book changes."""
    base = folder()
    path = base / f"{name}.vectors.npz"
    stamp = (base / name).stat().st_mtime_ns
    try:
        saved = np.load(path)
        if int(saved["stamp"]) == stamp and saved["v"].shape[0] == len(entries):
            return saved["v"]
    except (OSError, ValueError, KeyError):
        pass
    vectors = embed([_entry_text(entry) for entry in entries])
    base.mkdir(parents=True, exist_ok=True)
    np.savez(path, v=vectors, stamp=stamp)
    return vectors


def matched(name, text, limit, semantic=False, threshold=.45, toggles=None):
    """The entries the text activates, constant ones included, best first, at most limit of them.
    A keyword hit beats vector similarity, and only the best entry of each `group` survives, so one position does not drag in another.
    `name` may be ALL_BOOKS: every book is searched and the same group rule applies across all of them."""
    # "not in her anus" is not an anal act, so it is cut before any key or comment matches
    text = re.sub(r"(?i)\b(?:not|never|no)\s+(?:in\s+)?(?:(?:her|his|the)\s+)?(?:anus|anal)\b", "", text)
    # "the anus stays empty" is a vaginal act: anus hits count only when the act itself is anal
    anal = re.search(r"(?i)\banal(?:ly)?\b|\bin (?:her |his |the )?anus\b|\b(?:enters?|entering|inside) (?:her |his )?anus\b", text)
    lower = text.lower()
    words = set(re.findall(r"[a-z]{3,}", lower))
    female, male = bool(FEMALE.search(text)) or bool(FEMALE_ANATOMY.search(text)), bool(MALE.search(text)) or bool(MALE_ANATOMY.search(text))
    query = None
    if semantic:
        try:
            query = embed([text])[0]
        except Exception as error:  # a download or model failure must not stop the prompt
            say(f"lorebook vectors unavailable ({error}); using keys only.", "warn")
    pool, off = [], set()
    chosen = books() if name == ALL_BOOKS else list(name) if isinstance(name, (list, tuple, set)) else [name]
    for book in chosen:
        if name == ALL_BOOKS and book in ALL_SKIP:
            continue
        entries = load(book)
        disabled = set((toggles or {}).get(book) or ())
        hits = []
        for index, entry in enumerate(entries):
            if index in disabled:
                off.add(id(entry))
                hits.append(([], False))
                continue
            keys = [key for key in entry.get("key") or () if key.strip() and _hit(key, text)
                    and (anal or key.lower().strip() not in ("anal", "anus", "anally"))]
            denied = any(key.strip() and not key.lstrip().startswith("/") and _key(key).search(text) and not _hit(key, text)
                         for key in entry.get("key") or ())
            secondary = entry.get("keysecondary")
            if keys and entry.get("selective") and secondary and not any(_hit(key, text) for key in secondary if key.strip()):
                keys = []
            hits.append((keys, denied))
        named = [sum(2 for word in words if word != "anal" and word in _comment_words(entry)) for entry in entries]
        scores = [(1.0 + len(keys) + sum(len(key.split()) for key in keys) + extra) if keys else 0.0 for (keys, _d), extra in zip(hits, named)]
        if query is not None and len(entries):
            try:
                vectors = _vectors(book, entries)
                if len(vectors) == len(entries):
                    scores = [max(score, min(.99, float(value))) for score, value in zip(scores, vectors @ query)]
            except Exception as error:  # a download or model failure must not stop the prompt
                say(f"lorebook vectors unavailable ({error}); using keys only.", "warn")
        for score, entry, (keys, denied) in zip(scores, entries, hits):
            group = entry.get("group")
            # under all books only descriptive groups may join on meaning; a specific book may add acts too
            vector_ok = name != ALL_BOOKS or group not in VECTOR_BLOCK
            if group in NUDE_GROUPS and not NUDE.search(text):
                vector_ok = False
            # a nude request does not need a garment chosen by meaning; a keyed garment still joins
            if NUDE.search(text) and str(group or "").startswith("garment"):
                vector_ok = False
            if entry.get("constant") or keys or (query is not None and score >= threshold and vector_ok and not denied):
                pool.append((score, entry, book))
    if off:
        pool = [item for item in pool if id(item[1]) not in off]
    # constants survive the limit, then strength plus specificity, then the authored order
    pool.sort(key=lambda item: (not item[1].get("constant"), -(item[0] + 1.5 * item[1].get("priority", 0)), item[1].get("order", 100)))
    anal_act = anal and any("anal" in key.lower() for _, entry, _ in pool for key in entry.get("key") or ())
    kept, groups = [], set()
    for score, entry, book in pool:
        group = entry.get("group")
        if group == "act" and anal_act and not any("anal" in key.lower() for key in entry.get("key") or ()):
            continue
        # an ethnicity woman/man pair is split by the request's gender; a scene with both keeps both
        if not _gender_ok(entry, female, male):
            continue
        # acts, endings and foreplay stay single across every book; an ethnicity may still give one woman and one man
        if group == "ethnicity":
            key = (group, "female" if FEMALE_TITLE.search(entry.get("comment") or "") else "male")
        else:
            # the bodies book and the genitals book describe the same pubic hair; only one of them may answer
            shared = "pussy hair" if group == "pubic hair" else group
            key = (shared,) if shared in ("act", "ending", "foreplay", "setting", "pussy hair", "look") else (book, shared) if name == ALL_BOOKS and shared else (shared,) if shared else None
        if key and key in groups and not entry.get("constant"):
            continue
        if key:
            groups.add(key)
        kept.append(entry)
        if len(kept) >= limit:
            break
    return kept


def _comment_words(entry):
    return set(re.findall(r"[a-z]{3,}", (entry.get("comment") or "").lower()))


def _gender_ok(entry, female, male):
    """Whether the request's gender allows this entry: an on-key woman and man pair must not both join for one person."""
    if female == male:
        return True
    comment = entry.get("comment") or ""
    if FEMALE_TITLE.search(comment):
        return female
    if MALE_TITLE.search(comment):
        return male
    return True


def section(entries):
    return "\n\n" + HEAD + "".join(f"\n\n## {entry.get('comment') or entry['key'][0]}\n{entry['content'].strip()}" for entry in entries)


class Lorebook(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("", "LOREBOOK", "Lorebook (deprecated, rework pending)", is_deprecated=True, description="Not for use right now: this node is being reworked. Gives the prompt writer the entries of a lorebook whose keys or meaning the request matches. "
                            "Books are SillyTavern World Info JSON files in the Samurai Forge lorebooks folder.",
                            inputs=[Pipe.Input("pipe"),
                                    io.Combo.Input("book", options=[ALL_BOOKS, *(books() or ["none"])],
                                                   tooltip="One book, or all books: the best entries are chosen from whichever books match. Only one act, ending and foreplay entry can join, and an ethnicity pair follows the request's gender."),
                                    io.String.Input("books", default="[]", optional=True, tooltip="JSON list from the checkbox panel. Empty falls back to the book picker."),
                                    io.String.Input("entry_toggles", default="{}", optional=True, tooltip="Disabled entry indexes per book from the panel."),
                                    io.Int.Input("max_entries", default=4, min=1, max=32, tooltip="Most entries one request may activate. A keyword hit beats meaning; the authored order only breaks ties."),
                                    io.Combo.Input("semantic", options=["off", "vectors"], default="off",
                                                   tooltip="vectors: also activate entries that mean the same as the request, using a small embedding model that downloads on first use. Keyword hits still win, and all books adds no act on meaning alone."),
                                    io.Float.Input("threshold", default=.45, min=.2, max=.9, step=.05, tooltip="How close the meaning must be to activate an entry (vectors only). Higher is stricter."),
                                    io.Combo.Input("position_reference", options=["replace", "keep"], default="replace",
                                                   tooltip="replace: the writer reads the book instead of the built-in position reference an idea gets for a named act. keep: it reads both."),
                                    io.Boolean.Input("enabled", default=True, optional=True, tooltip="Off keeps the book connected but unused, so the node can stay in a workflow."),
                                    io.String.Input("book_file", default="", optional=True,
                                                    tooltip="A file name in the lorebooks folder, e.g. from Lorebook Write. Overrides the picker and needs no restart.")])

    @classmethod
    def execute(cls, pipe, book, books="[]", entry_toggles="{}", max_entries=4, semantic="off", threshold=.45, position_reference="replace", enabled=True, book_file=""):
        pipe = ensure_pipe(pipe)
        if not enabled:
            return io.NodeOutput(pipe)
        chosen = []
        if books.strip():
            try:
                chosen = [name for name in json.loads(books) if name in globals()["books"]()]
            except ValueError:
                chosen = []
        for name in chosen:
            if "/" in name or "\\" in name:
                raise ValueError("A lorebook file name has no folders.")
            load(name)
        book = chosen if chosen else (book_file.strip() or book)
        if not chosen:
            if "/" in book or "\\" in book:
                raise ValueError("A lorebook file name has no folders.")
            if book != ALL_BOOKS:
                load(book)
        try:
            toggles = json.loads(entry_toggles) if entry_toggles.strip() else {}
        except ValueError:
            toggles = {}
        settings = [*pipe["settings"].get("lorebooks", []),
                    {"book": book, "entry_toggles": toggles, "max_entries": max_entries, "semantic": semantic == "vectors", "threshold": threshold, "position_reference": position_reference}]
        return io.NodeOutput(evolve(pipe, "lorebooks", settings, invalidate=("text", "positive", "negative")))


class LorebookWrite(io.ComfyNode):
    """Writes a World Info book into the lorebooks folder, so books can be authored in the graph."""

    @classmethod
    def define_schema(cls):
        return nodes_schema("", "LOREBOOK_WRITE", "Lorebook Write (deprecated, rework pending)", is_deprecated=True,
                            description="Save a book as SillyTavern World Info JSON in the Samurai Forge lorebooks folder. Wire the output into a Lorebook node's book_file.",
                            inputs=[io.String.Input("name", default="my_book", tooltip="File name without .json; letters, digits, spaces, dashes, underscores."),
                                    io.String.Input("entries", default='[{"comment": "Example", "key": ["example"], "content": "What the writer should know."}]', multiline=True,
                                                    tooltip="A JSON list of entries: comment, key, keysecondary, selective, constant, disable, order, priority, content."),
                                    io.Boolean.Input("overwrite", default=True)],
                            outputs=[io.String.Output("book")])

    @classmethod
    def execute(cls, name="my_book", entries="[]", overwrite=True):
        stem = re.sub(r"[^\w .()-]", "", name.strip().removesuffix(".json")) or "my_book"
        path = FOLDER / f"{stem}.json"
        if path.exists() and not overwrite:
            return io.NodeOutput(path.name)
        data = json.loads(entries)
        if isinstance(data, list):
            data = {"entries": {str(i): entry for i, entry in enumerate(data)}}
        elif isinstance(data, dict) and isinstance(data.get("entries"), list):
            data["entries"] = {str(i): entry for i, entry in enumerate(data["entries"])}
        if not isinstance(data, dict) or not isinstance(data.get("entries"), dict):
            raise ValueError("Entries must be a JSON list or an object with an entries list.")
        for entry in data["entries"].values():
            if not isinstance(entry, dict) or not str(entry.get("content", "")).strip():
                raise ValueError("Every entry needs content.")
            entry.setdefault("key", [])
            entry.setdefault("comment", "")
            entry.setdefault("order", 100)
            entry.setdefault("disable", False)
            entry.setdefault("constant", False)
            entry.setdefault("selective", False)
            entry.setdefault("keysecondary", [])
            if not isinstance(entry["key"], list):
                entry["key"] = [str(entry["key"])]
        FOLDER.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        say(f"lorebook written: {path.name} ({len(data['entries'])} entries)")
        return io.NodeOutput(path.name)


NODES = [Lorebook, LorebookWrite]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

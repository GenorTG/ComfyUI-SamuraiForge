"""Danbooru's own tags, fetched from its public API into the Samurai Forge data folder, so that an anime prompt names shows,
characters, artists and styles the way the image model learned them, and finds the tag for something seen.

The file is `tags/danbooru.csv`: name,category,count,"alias,alias" (the form tag autocomplete lists use, so one may be put there by hand).
`tags/definitions.json` holds the first paragraph of each general tag's wiki page: "akanbe" is found by "pulling down an eyelid".
Nothing about the user or their prompts is sent: the requests only list tags.
"""
import asyncio
import csv
import io
import json
import re
import math
import threading
import time
import urllib.parse
import urllib.request

import numpy as np
import torch
from aiohttp import web
from server import PromptServer

from .. import data_store
from ..console import say
from . import auto_loras

STORE = data_store.path("tags", "danbooru.csv")
DEFINITIONS = data_store.path("tags", "definitions.json")
VECTORS = data_store.path("tags", "vectors.npz")
HOST = "https://danbooru.donmai.us"
# rarer tags are too thin for an image model to have learned
FEWEST = 50
GENERAL, ARTIST, SERIES, CHARACTER = 0, 1, 3, 4
# general tags with this many posts are searched by meaning
SEARCHED = 100
_lock = threading.Lock()
_loaded = (None, {}, {}, {})
_search = (None, None)


def _pages(route, check):
    for page in range(1, 1001):
        check()
        request = urllib.request.Request(f"{HOST}/{route}&limit=1000&page={page}", headers={"User-Agent": "samuraiforge-tags"})
        with urllib.request.urlopen(request, timeout=60) as response:
            found = json.load(response)
        if not found:
            return
        yield found
        time.sleep(.15)


def update(check=lambda: None):
    """Fetches the list anew and returns how many tags it holds. A failed fetch leaves the old file as it was."""
    with _lock:
        tags = {}
        say(f"tag list: fetching Danbooru's tags with {FEWEST} posts or more, a minute or two.")
        for page in _pages("tags.json?search%5Border%5D=count&search%5Bhide_empty%5D=true", check):
            tags.update((tag["name"], (tag["category"], tag["post_count"])) for tag in page if tag["post_count"] >= FEWEST and not tag["is_deprecated"])
            if page[-1]["post_count"] < FEWEST:
                break
        aliases = {}
        for page in _pages("tag_aliases.json?search%5Bstatus%5D=active", check):
            for alias in page:
                if alias["consequent_name"] in tags:
                    aliases.setdefault(alias["consequent_name"], []).append(alias["antecedent_name"])
        out = io.StringIO()
        csv.writer(out).writerows((name, category, count, ",".join(aliases.get(name, ()))) for name, (category, count) in tags.items())
        definitions = {}
        query = urllib.parse.urlencode({"search[tag][category]": GENERAL, "search[tag][post_count]": f">={SEARCHED}", "search[hide_deleted]": "true", "only": "title,body"})
        for page in _pages(f"wiki_pages.json?{query}", check):
            definitions.update((_spoken(wiki["title"]), _definition(wiki["body"])) for wiki in page)
        data_store.write_json(DEFINITIONS, definitions)
        data_store.write_text(STORE, out.getvalue())
        say(f"tag list: {len(tags)} tags saved.")
        return len(tags)


def _spoken(tag):
    return tag.replace("_", " ").lower()


def _definition(body):
    """A wiki page's first paragraph in plain words."""
    text = body.replace("\r", "").strip().split("\n\n")[0]
    # a link reads as its words
    text = re.sub(r"\[\[(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", text)
    text = re.sub(r"\[/?[^\]]*\]|\{\{|\}\}|^h\d\.\s*|!(?:post|asset) #\d+", "", text)
    return " ".join(text.split())[:220]


def _index():
    """({spoken name: (category, count)}, {name or alias: its name}, {name without its series: names}) of the file, read again when it changes."""
    global _loaded
    try:
        stamp = STORE.stat().st_mtime_ns
    except OSError:
        return {}, {}, {}
    if _loaded[0] != stamp:
        names, spelled, bases = {}, {}, {}
        with open(STORE, encoding="utf-8", newline="") as handle:
            for row in csv.reader(handle):
                if len(row) < 3 or not row[1].isdigit() or not row[2].isdigit():
                    continue
                name = _spoken(row[0])
                names[name] = (int(row[1]), int(row[2]))
                aliases = [_spoken(alias) for alias in (row[3].split(",") if len(row) > 3 else ()) if alias]
                spelled.update(dict.fromkeys(aliases, name))
                spelled[name] = name
                if " (" in name:
                    bases.setdefault(name.split(" (")[0], []).append(name)
                if name.endswith(" (style)"):
                    # said without its brackets it is the same style
                    spelled.setdefault(name.replace("(style)", "style"), name)
        _loaded = (stamp, names, spelled, bases)
    return _loaded[1], _loaded[2], _loaded[3]


def _written(name, category):
    """The tag as a prompt takes it: an artist with @, brackets escaped so they are not read as weights."""
    return ("@" if category == ARTIST else "") + name.replace("(", "\\(").replace(")", "\\)")


def candidates(request, limit=40):
    """Tags of shows, characters, artists and styles that the request's words could mean, longest match first.
    Which of them it does mean is for the writer to say: "adventure time" is also two words."""
    names, spelled, bases = _index()
    words = [word.rstrip(".:!-") for word in re.findall(r"[a-z0-9][a-z0-9'.:!-]*", request.lower())]
    found = {}
    for size in range(5, 0, -1):
        for start in range(len(words) - size + 1):
            phrase = " ".join(words[start:start + size])
            if len(phrase) < 3:
                continue
            name = spelled.get(phrase)
            # "rubber hose" finds "rubber hose (style)"
            for meant in filter(None, (name, *(base for base in bases.get(phrase, ()) if base.endswith(" (style)")))):
                category, count = names[meant]
                style = "style" in meant
                # one everyday word ("dog", "one") is not a name unless the list knows it well and as nothing general
                if style or category in (ARTIST, SERIES, CHARACTER) and (size > 1 or count >= 200 and names.get(phrase, (1,))[0] != 0):
                    found.setdefault(meant, size)
    # a character the request names by the first name, once their show is named too
    shows = {name for name in found if names[name][0] == SERIES}
    for word in words:
        for name in bases.get(word, ()):
            if names[name][0] == CHARACTER and name[len(word) + 2:-1] in shows:
                found.setdefault(name, 1)
    best = sorted(found, key=lambda name: (-found[name], -names[name][1]))[:limit]
    return [_written(name, names[name][0]) for name in best]


def _embed(texts):
    tokenizer, model = auto_loras._embedder()
    vectors = []
    with torch.no_grad():
        for start in range(0, len(texts), 256):
            batch = tokenizer(texts[start:start + 256], padding=True, truncation=True, max_length=64, return_tensors="pt").to(model.device)
            # this model is made to be read from its first token
            vectors.append(torch.nn.functional.normalize(model(**batch).last_hidden_state[:, 0], dim=-1).cpu().numpy())
    return np.concatenate(vectors)


def _meanings(check):
    """(names, their definitions, popularity, vectors, the name each vector is of) of the general tags; built once for a tag list, then read."""
    global _search
    names = _index()[0]
    stamp = str(STORE.stat().st_mtime_ns)
    if _search[0] == stamp:
        return _search[1]
    pool = [name for name, (category, count) in names.items() if category == GENERAL and count >= SEARCHED]
    place = {name: index for index, name in enumerate(pool)}
    definitions = data_store.read_json(DEFINITIONS)
    spelled = _index()[1]
    # each tag is found by its name, by its other names and by what it means
    texts = [(name, index) for index, name in enumerate(pool)]
    texts += [(alias, place[name]) for alias, name in spelled.items() if alias != name and name in place and re.search("[a-z]{3}", alias)]
    texts += [(f"{name}: {definitions[name]}", index) for index, name in enumerate(pool) if definitions.get(name)]
    cached = None
    if VECTORS.is_file():
        with np.load(VECTORS) as file:
            if str(file["stamp"]) == stamp:
                cached = file["vectors"].astype(np.float32), file["of"]
    if cached is None:
        say(f"tag list: reading what {len(pool)} tags mean, once for this list.")
        parts = []
        for start in range(0, len(texts), 4096):
            check()
            parts.append(_embed([text for text, _ in texts[start:start + 4096]]))
        cached = np.concatenate(parts), np.array([index for _, index in texts])
        buffer = io.BytesIO()
        np.savez(buffer, stamp=stamp, vectors=cached[0].astype(np.float16), of=cached[1])
        VECTORS.write_bytes(buffer.getvalue())
    popularity = np.array([math.log10(names[name][1]) for name in pool], dtype=np.float32)
    _search = (stamp, (pool, definitions, popularity, *cached))
    return _search[1]


def search(queries, check=lambda: None, limit=7):
    """For each short description of something seen: the names it holds, then the general tags nearest in meaning, each with what it means."""
    pool, definitions, popularity, vectors, of = _meanings(check)
    asked = _embed(["Represent this sentence for searching relevant passages: " + query for query in queries])
    found = []
    for query, vector in zip(queries, asked):
        near = vectors @ vector
        best = np.full(len(pool), -1.0, dtype=np.float32)
        np.maximum.at(best, of, near)
        score = best + .02 * popularity
        words = set(re.findall(r"[a-z]+", query.lower()))
        ranked = sorted(np.argsort(-score)[:80], key=lambda index: -(score[index] + .08 * len(words & set(pool[index].split())) / len(pool[index].split())))
        # the nearest general tag to a character's name is the costume, so the name itself comes first
        named = [name for name in candidates(query, 3) if name not in {pool[index] for index in ranked[:limit]}]
        found.append([f"{tag} = {means[:70]}" if (means := meaning(tag)) else tag for tag in [*named, *(pool[index] for index in ranked[:limit])]])
    return found


# a first name alone means a character only when many pictures show one: "Asuka" does, "Mira" is the user's own person
KNOWN = 1000


def named(name, limit=5, sourced=True):
    """The tags a name could stand for: itself in the list's spelling, then the characters called that by first name, best known first.
    Without the show they are from, only well known ones."""
    names, spelled, _ = _index()
    said = _spoken(name)
    own = [spelled[said]] if said in spelled and names[spelled[said]][0] != GENERAL else []
    first = sorted((tag for tag, (category, _) in names.items() if category == CHARACTER and tag.startswith(said + " ") and (sourced or names[tag][1] >= KNOWN)), key=lambda tag: -names[tag][1])
    return [_written(tag, names[tag][0]) for tag in dict.fromkeys(own + first)][:limit]


def meaning(tag):
    """What a tag means to an image model trained on Danbooru, or None for a tag without a definition."""
    names, spelled, _ = _index()
    name = spelled.get(_spoken(tag.strip()).lstrip("@").replace("\\", ""))
    if name is None:
        return None
    kind = {ARTIST: "the artist", SERIES: "the show, game or book", CHARACTER: "the character"}.get(names[name][0])
    return f"{kind} {name}" if kind else _meanings(lambda: None)[1].get(name)


def canonical(tag):
    """A tag or another name of one in Danbooru's spelling; anything else as it came."""
    names, spelled, _ = _index()
    name = spelled.get(_spoken(tag).lstrip("@").replace("\\", ""))
    return _written(name, names[name][0]) if name else tag


routes = PromptServer.instance.routes


def state():
    names = _index()[0]
    return {"tags": len(names), "updated": STORE.stat().st_mtime if names else 0}


@routes.get("/samuraiforge/v2/tags")
async def _state_route(request):
    return web.json_response(await asyncio.to_thread(state))


@routes.post("/samuraiforge/v2/tags/update")
async def _update_route(request):
    if _lock.locked():
        return web.json_response({"error": "The list is being fetched already."}, status=409)
    try:
        await asyncio.to_thread(update)
    except (OSError, ValueError, KeyError) as error:
        return web.json_response({"error": f"Danbooru could not be reached: {error}"}, status=502)
    return web.json_response(await asyncio.to_thread(state))


NODE_CLASS_MAPPINGS = {}
NODE_DISPLAY_NAME_MAPPINGS = {}

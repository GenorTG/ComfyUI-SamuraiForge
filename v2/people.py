"""A person as a set of pictures: one Director asset holds as many pictures of somebody as the user likes, and each run hands the
model those that fit into the places it has. They stay one person all the way: one name, one description, one <Subject>."""
import random
from collections import OrderedDict

from ..console import say
from . import media, seen
from .agentic_writer import _json

LOOK = """What does this picture show of the person in it? Answer in one line with three parts and two semicolons, like this:
from the side; upper body; red coat, blue jeans
The first part is one of: from the front, three-quarter view, from the side, from behind. The second is one of: face close-up, upper body, full body. The third is what they wear in at most eight words, or naked."""
PICK = """You choose reference pictures of one person for a video model that has to keep them recognisable. Each picture is given by its number and what it shows.
Reply with one JSON object: {{"clothes_from": 0, "numbers": [...]}}.
"clothes_from": the number of the picture that shows the clothes this video has them in; 0 when no picture shows those, or the video does not say what they wear.
"numbers": exactly {count} different numbers, the most useful first.
The first is the clearest view of the face from the front. After it, cover what the video shows of this person: other sides of the head and body, the full body, and the clothes the video has them in. Of pictures that show the same, take one. Clothes the video does not have only come when nothing else is left."""
_CHOICE = {"type": "object", "properties": {"clothes_from": {"type": "integer"}, "numbers": {"type": "array", "items": {"type": "integer"}}}}
_SEEN = OrderedDict()
KEPT = 400


def pictures(item):
    """The set's pictures that are switched on, or None when the asset is a single file."""
    return None if not isinstance(item.get("pictures"), list) else [entry for entry in item["pictures"] if isinstance(entry, dict) and entry.get("file") and entry.get("on", True)]


def shares(sizes, room, wanted=None, rng=None):
    """How many pictures each set gives. `wanted` says it set by set: a number, "random", or None for an even share. Every set gives
    at least one, and numbers that ask for more than there is are cut from the largest down."""
    wanted = wanted or [None] * len(sizes)
    given = [max(1, min(size, want)) if isinstance(want, int) else 1 for size, want in zip(sizes, wanted)]
    while sum(given) > room and max(given) > 1:
        given[given.index(max(given))] -= 1
    while sum(given) < room:
        free = [index for index, want in enumerate(wanted) if not isinstance(want, int) and given[index] < sizes[index]]
        if not free:
            break
        lucky = [index for index in free if wanted[index] == "random"]
        given[rng.choice(free) if lucky else min(free, key=lambda index: given[index])] += 1
    return given


def look(ask, entry, model):
    """What a picture shows, in the user's words or seen once by the writer; `ask(system, request, file)` is one writer call."""
    if str(entry.get("note") or "").strip():
        return entry["note"].strip()
    key = (entry["file"], str(media.changed(entry["file"])), model)
    if key not in _SEEN and (known := seen.recall(LOOK, *key)) is not None:
        _SEEN[key] = known
    if key not in _SEEN:
        _SEEN[key] = " ".join(ask("You describe pictures exactly as asked, with nothing else in the reply.", LOOK, entry["file"]).split())[:160].strip(" .")
        seen.keep(_SEEN[key], LOOK, *key)
        while len(_SEEN) > KEPT:
            _SEEN.popitem(last=False)
    return _SEEN[key]


def chosen(reply, total, count, pinned=()):
    """The pictures the writer picked, from 0, filled up in the set's own order, and the one the clothes come from, or None."""
    found = _json(reply, ("numbers",)) or {}
    numbers, clothes = found.get("numbers"), found.get("clothes_from")
    clothes = clothes - 1 if isinstance(clothes, int) and 0 < clothes <= total else None
    picked = [number - 1 for number in numbers if isinstance(number, int) and 0 < number <= total] if isinstance(numbers, list) else []
    order = list(dict.fromkeys([*picked, *range(total)]))
    # the pinned ones and the outfit are in whatever else is, each at the place the writer gave it
    first = list(dict.fromkeys([*pinned, *([clothes] if clothes is not None else [])]))
    kept = {*first[:count], *[index for index in order if index not in first][:max(0, count - len(first))]}
    return [index for index in order if index in kept], clothes if clothes in kept else None


def drawn(rng, total, count, pinned=()):
    """The pinned pictures and random others."""
    others = [index for index in range(total) if index not in pinned]
    return [*pinned[:count], *rng.sample(others, max(0, count - len(pinned)))]


def _wanted(item):
    slots = item.get("slots")
    return slots if slots == "random" else int(slots) if str(slots or "").isdigit() and int(slots) else None


def expand(items, places, request, ask=None, model="", seed=0):
    """The references with every set spread out into its pictures, after the single ones so their numbers stay what the page shows.
    `places` is how many pictures the model takes. A set gives the pictures the writer finds best for the video, or with
    `pick: "random"` others each seed. Without `ask` nobody looks at the pictures and a set gives its first."""
    sets = [(item, pictures(item)) for item in items if pictures(item)]
    single = [item for item in items if pictures(item) is None]
    room = max(len(sets), places - sum(item["kind"] == "image" for item in single))
    result = list(single)
    counts = shares([len(held) for _, held in sets], room, [_wanted(item) for item, _ in sets], random.Random(f"slots {seed}"))
    for (item, held), count in zip(sets, counts):
        pinned, clothes = [index for index, entry in enumerate(held) if entry.get("pin")], None
        see = lambda index: look(ask, held[index], model) if ask else str(held[index].get("note") or "").strip()  # noqa: B023  (used within this turn of the loop)
        if item.get("pick") == "random":
            views = {index: see(index) for index in drawn(random.Random(f"{item.get('id')} {seed}"), len(held), count, pinned)}
            # the first picture is the one the face is read from
            order = sorted(views, key=lambda index: ("from the front" not in views[index].lower(), "face close-up" not in views[index].lower()))
        elif ask and len(held) > 1:
            views = dict(enumerate(map(see, range(len(held)))))
            listed = "\n".join(f"{number + 1}. {view}" for number, view in views.items())
            order, clothes = chosen(ask(PICK.format(count=count), f"The video: {request}\n\nPictures of {item.get('name')}:\n{listed}", None), len(held), count, pinned)
        else:
            order = [*pinned, *(index for index in range(len(held)) if index not in pinned)][:count]
            views = {index: see(index) for index in order}
        say(f"Director: {count} of {len(held)} pictures of one person go to the model{', drawn at random' if item.get('pick') == 'random' else ''}.")
        rest = {name: value for name, value in item.items() if name not in ("pictures", "slots", "pick", "saved")}
        result += [{**rest, "file": held[index]["file"], "person": item.get("name"), "view": "; ".join(views[index].split("; ")[:2]),
                    # only the outfit of this video is named: a writer dresses the person in every garment it reads about
                    **({"clothes": views[index].split("; ", 2)[-1]} if index == clothes else {})} for index in order]
    return result


def used(items):
    """The pictures a run gives the model, for the page: whose each is, its number and what the writer saw in it."""
    images = [item for item in items if item["kind"] == "image" and item.get("enabled", True)]
    return [{"asset": item.get("id"), "name": item.get("name"), "file": item["file"], "number": number, "view": item.get("view", ""), "clothes": item.get("clothes", "")}
            for number, item in enumerate(images, 1)]


def _there(file):
    try:
        return bool(media.input_path(file))
    except (ValueError, OSError):
        return False


def present(items):
    """The items without set pictures whose files are gone from the input folder."""
    kept = []
    for item in items:
        held = pictures(item)
        if held:
            found = [entry for entry in held if _there(entry["file"])]
            if not found:
                raise ValueError(f"None of the pictures of {item.get('name')} are in the input folder any more. Add them again in the Director.")
            if len(found) < len(held):
                say(f"Director: {len(held) - len(found)} pictures of one person are gone from the input folder and left out.")
            item = {**item, "pictures": found}
        kept.append(item)
    return kept

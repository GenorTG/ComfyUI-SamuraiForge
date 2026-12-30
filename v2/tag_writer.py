"""How the writer agent hands in tags: each fact of the request beside the tag chosen for it, so nothing is lost on the way and
a check can hold every tag, by what it means to the image model, against the words it stands for."""

from .. import tool_calls
from . import tag_list
from .agentic_writer import _json

BRIEF = ("You write the prompt for an anime image model, which reads Danbooru tags: short, lowercase, comma-separated, never a sentence. "
         "A tag means what its definition says, not what its words suggest.")

_TAGS = {"type": "array", "items": {"type": "string"}}
SUBMIT = tool_calls.tool("submit_prompt", "Hand in the finished tags.", {
    "rating": {"type": "string", "enum": ["safe", "nsfw"], "description": "nsfw when the request has anyone nude or any sex, otherwise safe."},
    "women": {"type": "integer", "description": "How many women are in the picture. Animals and things are not counted. This number already says woman and adult: tags has no entry for them."},
    "men": {"type": "integer", "description": "How many men, the same way."},
    "others": {"type": "integer", "description": "How many people whose sex is not known. 0 for a picture of only animals or things."},
    "tags": {**_TAGS,
             "description": 'At least one tag for each fact, in this order: named characters, show, artist (@name), era and drawing style; looks and clothes; act, pose and expression; '
                            "objects; place, light and camera. Copy the most exact tag from a search result whose definition shows the same thing, and give an object its own entry beside the act done with it; "
                            "with no such tag, two or three plain words. No tag for anything no fact says, like the usual looks or clothes of a known character."},
    "scenery": {**_TAGS, "description": "At most six tags for objects and background that belong to the place the request names; empty when it names none. Never a person, act, pose, expression or garment."}})

_ONLY_THINGS = "no person is in the picture, only animals, things or a place"

CHECK = """You check the tags chosen for an anime image model against the request. You did not choose them.
Each numbered line has one tag and what it means to the model.
Reply with one JSON object: {"facts": ["1 | 2, 3 | ", "2 | 4 | pipe", ...], "lines": ["1 | one girl | yes", ...], "added": []}
- "facts": one entry for each numbered fact of the request: its number | the numbers of the lines whose tags show it, nothing when none does | the person, thing, act or look in that fact which none of those tags names, in the fact's own word, nothing when all of it is there. For "smoking a pipe" with only the tag smoking, that is "pipe".
- "lines": one entry for each line: its number | in at most six words, what the tag's meaning makes the model draw | "yes" when that is all or part of something the request says, "no" when it draws what the request does not say. Judge the meaning, not the spelling: a tag can repeat a word of the request and mean another thing.
- "added": each scenery tag that brings in a person, act, pose, expression or garment, or does not belong to the place. Usually empty.
1girl is the woman and 1boy the man; their being adults needs no tag."""

_VERDICT = {"type": "object", "properties": {
    "facts": {"type": "array", "maxItems": 60, "items": {"type": "string", "maxLength": 120}},
    "lines": {"type": "array", "maxItems": 40, "items": {"type": "string", "maxLength": 100}},
    "added": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 60}}}}


def _sourced(names):
    """Each name and show of the request, and whether it says where that name is from."""
    return {part: bool(source) for name, source in names for part in (name, source) if part}


def spellings(names):
    """What the tag list calls each (name, what it is from), for the writer to pick from."""
    lines = [f'"{part}": {", ".join(tag_list.named(part, sourced=known)) or "no tag, write the name itself"}' for part, known in _sourced(names).items()]
    return "Danbooru's tags for the names; use the one that is meant, spelled like this:\n" + "\n".join(lines)


def _count(found):
    """The people of a hand-in as Danbooru counts them."""
    tags = [f"{number if number < 6 else '6+'}{who}{'s' if number > 1 else ''}" for field, who in (("women", "girl"), ("men", "boy"), ("others", "other"))
            if (number := found.get(field) or 0) > 0]
    return tags or ["no humans"]


def _tags(found):
    """The tags of a hand-in, one by one."""
    return [tag.strip() for line in found.get("tags") or [] for tag in str(line).split(",") if tag.strip()]


def _entries(lines):
    """(number, middle, last) of each "1 | one girl | yes" that has all three."""
    parts = [[part.strip() for part in str(line).split("|")] for line in lines or []]
    return [(int(part[0]), part[1], part[2]) for part in parts if len(part) == 3 and part[0].isdigit()]


def text(found, prefix=""):
    """The prompt a hand-in stands for."""
    facts = _tags(found)
    tags = [tag.strip() for part in [found.get("rating", ""), prefix, *_count(found), *facts, *(found.get("scenery") or [])] for tag in str(part).split(",")]
    # a known tag in the list's own spelling: its brackets are escaped, or they would be read as weights
    return ", ".join(dict.fromkeys(tag_list.canonical(tag) for tag in tags if tag)) if facts else ""


def faults(ask, request, found, stated, names):
    """What does not hold in a hand-in. `ask(system, user, schema)` is one writer call that replies in JSON."""
    people, tags = _count(found), _tags(found)
    chosen = people + tags
    lines = [f'{number}. {tag} = {_ONLY_THINGS if tag == "no humans" else tag_list.meaning(tag) or "(plain words)"}' for number, tag in enumerate(chosen, 1)]
    verdict = _json(ask(CHECK, f"# Request\n{request}\n\n# Facts\n" + "\n".join(f"{number}. {fact}" for number, fact in enumerate(stated, 1)) + "\n\n# Lines\n" + "\n".join(lines)
                        + "\n\n# Scenery\n" + ", ".join(found.get("scenery") or []), _VERDICT), ("lines",)) or {}
    off = [(number, shows) for number, shows, fits in _entries(verdict.get("lines")) if fits.lower() == "no" and 0 < number <= len(chosen)]
    wrong = [(chosen[number - 1], shows) for number, shows in off if number > len(people)]
    missing = []
    for number, shown, left in _entries(verdict.get("facts")):
        if 0 < number <= len(stated):
            fact = stated[number - 1]
            if not any(line.strip().isdigit() and 0 < int(line) <= len(chosen) for line in shown.split(",")):
                missing.append(fact)
            elif left and left.lower() in fact.lower():
                missing.append(left)
    missing = [fact for fact in missing if fact not in {part for pair in names for part in pair}]
    written = {tag_list.canonical(tag).lower() for tag in chosen}
    sourced = _sourced(names)
    lost = [part for part, known in sourced.items() if not any(part.lower() in tag for tag in written) and not written & {tag.lower() for tag in tag_list.named(part, sourced=known)}]
    # the look-ups are spent by now, so each fault comes with the tags nearest to what was meant
    near = tag_list.search([tag for tag, _ in wrong] + missing, limit=4) if wrong or missing else []
    return ([f"the numbers of women, men and others give {tag}: that is not who the request has in the picture" for tag in [chosen[number - 1] for number, _ in off if number <= len(people)]]
            + [f"{tag} draws {shows}, which the request does not say: leave it out, or use a nearer tag if the others leave something unsaid. Nearest tags: " + " | ".join(tags) for (tag, shows), tags in zip(wrong, near)]
            + [f'"{fact}" has no tag. Nearest tags: ' + " | ".join(tags) for fact, tags in zip(missing, near[len(wrong):])]
            + [f'the name "{part}" is not among the tags: write {" or ".join(tag_list.named(part, sourced=sourced[part])) or "the name itself, Danbooru has no tag for it"}' for part in lost]
            + [f"{tag} is not in the request: leave it out" for tag in verdict.get("added", []) if str(tag).strip()])

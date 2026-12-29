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
    "tags": {"type": "array", "items": {"type": "object", "properties": {"fact": {"type": "integer"}, "tag": {"type": "string"}}},
             "description": 'At least one {"fact": its number, "tag": the tag for it} for each fact, in this order: named characters, show, artist (@name), era and drawing style; looks and clothes; act, pose and expression; '
                            "objects; place, light and camera. Copy the most exact tag from a search result whose definition shows the same thing, and give an object its own entry beside the act done with it; "
                            "with no such tag, two or three plain words. No tag for anything no fact says, like the usual looks or clothes of a known character."},
    "scenery": {**_TAGS, "description": "At most six tags for objects and background that belong to the place the request names; empty when it names none. Never a person, act, pose, expression or garment."}})

_WHO = "how many women, men and others are in the picture"
_ONLY_THINGS = "no person is in the picture, only animals, things or a place"

CHECK = """You check the tags chosen for an anime image model against the request. You did not choose them.
Each numbered line has words of the request, one tag chosen for them, and what that tag means to the model. Several tags can share the same words, each showing a part of them.
Reply with one JSON object: {"facts": [{"number": 1, "lines": [2, 3], "unshown": ""}, ...], "lines": [{"number": 1, "shows": "...", "fits": "yes"}, ...], "added": []}
- "facts": for each numbered fact of the request, the numbers of the lines whose tags show it, [] when none does. "unshown": the person, thing, act or look in that fact which none of those tags names, in the fact's own word; "" when all of it is there. For "smoking a pipe" with only the tag smoking, "pipe" is unshown.
- "lines": one for each number. "shows": in at most eight words, what the tag's meaning makes the model draw. "fits": "yes" when that is all or part of what the words say, "no" when it draws something the words do not say. Judge the meaning, not the spelling: a tag can repeat a word of the request and mean another thing.
- "added": each scenery tag that brings in a person, act, pose, expression or garment, or does not belong to the place. Usually empty.
1girl is the woman and 1boy the man; their being adults needs no tag."""

_VERDICT = {"type": "object", "properties": {
    "facts": {"type": "array", "maxItems": 60, "items": {"type": "object", "properties": {
        "number": {"type": "integer"}, "lines": {"type": "array", "maxItems": 12, "items": {"type": "integer"}}, "unshown": {"type": "string", "maxLength": 80}}}},
    "lines": {"type": "array", "maxItems": 40, "items": {"type": "object", "properties": {
        "number": {"type": "integer"}, "shows": {"type": "string", "maxLength": 100}, "fits": {"type": "string", "enum": ["yes", "no"]}}}},
    "added": {"type": "array", "maxItems": 6, "items": {"type": "string", "maxLength": 60}}}}


def spellings(names):
    """What the tag list calls each (name, what it is from), for the writer to pick from."""
    lines = [f'"{part}": {", ".join(tag_list.named(part)) or "no tag, write the name itself"}' for part in dict.fromkeys(part for pair in names for part in pair if part)]
    return "Danbooru's tags for the names; use the one that is meant, spelled like this:\n" + "\n".join(lines)


def _count(found):
    """The people of a hand-in as Danbooru counts them."""
    tags = [f"{number if number < 6 else '6+'}{who}{'s' if number > 1 else ''}" for field, who in (("women", "girl"), ("men", "boy"), ("others", "other"))
            if (number := found.get(field) or 0) > 0]
    return tags or ["no humans"]


def text(found, prefix=""):
    """The prompt a hand-in stands for."""
    facts = [str(fact.get("tag", "")) for fact in found.get("tags") or [] if isinstance(fact, dict)]
    tags = [tag.strip() for part in [found.get("rating", ""), prefix, *_count(found), *facts, *(found.get("scenery") or [])] for tag in str(part).split(",")]
    # a known tag in the list's own spelling: its brackets are escaped, or they would be read as weights
    return ", ".join(dict.fromkeys(tag_list.canonical(tag) for tag in tags if tag)) if facts else ""


def faults(ask, request, found, stated, names):
    """What does not hold in a hand-in. `ask(system, user, schema)` is one writer call that replies in JSON."""
    facts = [(_WHO, str(tag)) for tag in _count(found)]
    given = [fact for fact in found.get("tags") or [] if isinstance(fact, dict)]
    loose = [str(fact.get("tag", "")) for fact in given if fact.get("fact") not in range(1, len(stated) + 1)]
    facts += [(stated[fact["fact"] - 1], tag.strip()) for fact in given if fact.get("fact") in range(1, len(stated) + 1) for tag in str(fact.get("tag", "")).split(",") if tag.strip()]
    lines = [f'{number}. "{says}" -> {tag} = {_ONLY_THINGS if tag == "no humans" else tag_list.meaning(tag) or "(plain words)"}' for number, (says, tag) in enumerate(facts, 1)]
    verdict = _json(ask(CHECK, f"# Request\n{request}\n\n# Facts\n" + "\n".join(f"{number}. {fact}" for number, fact in enumerate(stated, 1)) + "\n\n# Lines\n" + "\n".join(lines)
                        + "\n\n# Scenery\n" + ", ".join(found.get("scenery") or []), _VERDICT), ("lines",)) or {}
    off = [(facts[line["number"] - 1], line.get("shows", "")) for line in verdict.get("lines", []) if line.get("fits") == "no" and 0 < line.get("number", 0) <= len(facts)]
    wrong = [(fact, shows) for fact, shows in off if fact[0] != _WHO]
    missing = []
    for part in verdict.get("facts", []):
        if 0 < part.get("number", 0) <= len(stated):
            fact = stated[part["number"] - 1]
            left = str(part.get("unshown") or "").strip()
            if not any(0 < number <= len(facts) for number in part.get("lines", [])) and (left or not any(says == fact for says, _ in facts)):
                missing.append(fact)
            elif left and left.lower() in fact.lower():
                missing.append(left)
    missing = [fact for fact in missing if fact not in {part for pair in names for part in pair}]
    written = {tag_list.canonical(tag).lower() for _, tag in facts}
    lost = [part for part in dict.fromkeys(part for pair in names for part in pair if part)
            if not any(part.lower() in tag for tag in written) and not written & {tag.lower() for tag in tag_list.named(part)}]
    # the look-ups are spent by now, so each fault comes with the tags nearest to what was meant
    near = tag_list.search([says for (says, _), _ in wrong] + missing, limit=4) if wrong or missing else []
    return ([f"the numbers of women, men and others give {tag}: that is not who the request has in the picture" for (says, tag), _ in off if says == _WHO]
            + [f'{tag} draws {shows}, which is not "{says}": leave it out, or use a nearer tag if the others leave something unsaid. Nearest tags: ' + " | ".join(tags) for ((says, tag), shows), tags in zip(wrong, near)]
            + [f'"{fact}" has no tag. Nearest tags: ' + " | ".join(tags) for fact, tags in zip(missing, near[len(wrong):])]
            + [f'the name "{part}" is not among the tags: write {" or ".join(tag_list.named(part)) or "the name itself, Danbooru has no tag for it"}' for part in lost]
            + [f"{tag} stands for no fact: leave it out" for tag in loose]
            + [f"{tag} is not in the request: leave it out" for tag in verdict.get("added", []) if str(tag).strip()])

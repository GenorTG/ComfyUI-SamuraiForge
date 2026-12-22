"""Random slots in an idea, filled before the writer reads it.

{blonde|black|red} picks one of the options. [a hairstyle that suits her] has the writer name eight clearly different
options and one of them is picked. The seed picks, so a seed gives the same video again and a new seed new picks.
"""
import random
import re

CHOICE = re.compile(r"\{([^{}]*\|[^{}]*)\}")
# [Shot 2], [Picture 1] and the like are prompt markers, never a slot
SLOT = re.compile(r"\[(?!\s*(?:Shot|Picture|Image|Video|Audio)\s*\d+\s*\])([^\[\]\n]+)\]", re.I)
LIST_SYSTEM = "You list options for a picture or video idea. Answer with the list only: one option per line, no numbers, no bullets, nothing else."


def has_slots(text):
    return bool(text) and bool(CHOICE.search(text) or SLOT.search(text))


def fill(text, seed, ask):
    """(text with every slot filled, [(slot as written, pick)]). `ask(request)` is one writer answer."""
    rng, picks = random.Random(seed), []
    # innermost first, so {a|{b|c}} works
    while match := CHOICE.search(text):
        pick = rng.choice([option.strip() for option in match.group(1).split("|")])
        picks.append((match.group(0), pick))
        text = text[:match.start()] + pick + text[match.end():]
    while match := SLOT.search(text):
        what = match.group(1).strip()
        idea = text[:match.start()] + "<this>" + text[match.end():]
        answer = ask(f"Idea: {idea}\n\nList 8 clearly different, concrete options for <this>, which is: {what}. "
                     "Each option fits the idea and is a few words that can stand in its place.")
        options = [line.strip(" -*•\t\"") for line in answer.splitlines()]
        options = [re.sub(r"^\d+[.)]\s*", "", option) for option in options if option][:8]
        # no usable list: the words themselves stay, for the writer to fill
        pick = rng.choice(options).rstrip(".;,") if options else what
        # a listed option starts with a capital; inside a sentence it reads as one word among the others
        if match.start() and pick[:1].isupper() and pick[1:2].islower():
            pick = pick[0].lower() + pick[1:]
        picks.append((match.group(0), pick))
        text = text[:match.start()] + pick + text[match.end():]
    return text, picks


def apply(text, picks):
    """The same picks put into another copy of the idea."""
    for slot, pick in picks:
        text = text.replace(slot, pick, 1)
    return text


def shown(picks):
    return "; ".join(f"{slot} → {pick}" for slot, pick in picks)

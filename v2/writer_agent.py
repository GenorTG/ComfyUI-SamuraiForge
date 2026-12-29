"""The Prompt Writer as an agent: it reads the request, looks up what it needs, hands in a prompt and fixes what a check finds.

The request is the only thing it is asked to write. Craft knowledge (arrangements of bodies, how liquid reads, what the LoRAs do)
is offered by name and read only when the writer asks, so nothing of it can be taken for something the user wanted.
Every turn is one JSON object, which a local model can be held to and an API model can be asked for, so any writer works."""
import json
from dataclasses import dataclass, field

from ..console import say
from .agentic_writer import _json

# the writer's turns: look-ups first, then one or two hand-ins
TURNS = 7
# the corrected prompt is checked as well; the last one is taken as it is
HAND_INS = 3
_LOOK_UPS = 2

HOW = """# How you work
You are working on one request. Each of your turns is one JSON object naming one action; its result comes back to you.
{actions}
- {"action": "write", "prompt": "..."}: hand in the finished prompt. It is checked against the request; you are told what is wrong, and you hand it in again.
Look up what you do not know, at most once per thing, then write.

# The request comes first
- Everything the request states is in the prompt: each person, act, pose, look, garment, object, place, style and camera wish, in its own meaning.
- Never add a person, character, act, pose, expression, garment or body feature the request does not have, and never swap one of its facts for another.
- Detail that serves the stated scene is welcome: what belongs in that place (desks and a chalkboard in a classroom), materials, light, depth.
- Guides and look-ups tell you how to write. They are never content: take nothing from them the request does not have."""


@dataclass
class Guide:
    """Knowledge the writer may read: `about` is all it sees until it asks."""
    name: str
    about: str
    text: object  # () -> str
    listed: bool = True  # an unlisted one is named by another guide's text


@dataclass
class Task:
    system: str  # the family's way of writing a prompt
    request: str  # the user's own words
    choices: list = field(default_factory=list)  # what the user picked beside them: style, sound, camera
    guides: list = field(default_factory=list)
    search: object = None  # (queries) -> one list of tags per query
    check: object = None  # (prompt) -> what is wrong with it, a list


def _schema(actions):
    return {"type": "object", "required": ["action"], "properties": {
        "action": {"type": "string", "enum": actions},
        "queries": {"type": "array", "maxItems": 14, "items": {"type": "string", "maxLength": 80}},
        "name": {"type": "string", "maxLength": 80},
        "prompt": {"type": "string", "maxLength": 8000}}}


def _system(task):
    actions = []
    if task.search:
        actions.append('- {"action": "search_tags", "queries": ["pulling down an eyelid", ...]}: the image model\'s real tags nearest to each short description '
                       "of something seen, with what each means. Search what the request states, all of it in one call and nothing it does not state, and use a tag found in place of your own words. A result that says more than the request is left out.")
    if task.guides:
        actions.append('- {"action": "read_guide", "name": "..."}: read one of these guides, only when the request calls for it:\n'
                       + "\n".join(f"  - {guide.name}: {guide.about}" for guide in task.guides if guide.listed))
    return task.system + "\n\n" + HOW.replace("{actions}", "\n".join(actions))


def _opening(task):
    parts = ["# Request\n" + task.request]
    if task.choices:
        parts.append("# Chosen by the user beside the request\n" + "\n".join(task.choices))
    return "\n\n".join(parts)


def _transcript(messages):
    """The conversation as one message, for a writer that takes only one."""
    return "\n\n".join(message["content"] if message["role"] == "user" else "# Your turn\n" + message["content"] for message in messages[1:])


def run(turn, task):
    """The finished prompt and what the writer did to get there. `turn(system, messages, transcript, schema)` returns the model's
    next JSON reply. Raises ValueError when the writer never hands a prompt in."""
    guides = {guide.name: guide for guide in task.guides}
    actions = [name for name, offered in (("search_tags", task.search), ("read_guide", guides), ("write", True)) if offered]
    system = _system(task)
    messages = [{"role": "system", "content": system}, {"role": "user", "content": _opening(task)}]
    steps, draft, handed, looked = [], "", 0, 0
    for number in range(TURNS):
        # the last turns are for writing: a writer that keeps looking things up never hands anything in
        offered = actions if looked < _LOOK_UPS and number < TURNS - HAND_INS else ["write"]
        reply = turn(system, messages, _transcript(messages), _schema(offered))
        found = _json(reply, ("action",)) or {}
        action = found.get("action", "")
        if action == "search_tags" and action in offered:
            looked += 1
            queries = [str(query) for query in found.get("queries", []) if str(query).strip()] or [task.request]
            result = "\n".join(f"{query}:\n  " + "\n  ".join(tags) for query, tags in zip(queries, task.search(queries)))
            steps.append({"search_tags": queries})
        elif action == "read_guide" and action in offered:
            looked += 1
            name = str(found.get("name", "")).strip()
            result = guides[name].text() if name in guides else f"There is no guide {name!r}."
            steps.append({"read_guide": name})
        elif action == "write" and str(found.get("prompt", "")).strip():
            draft = found["prompt"].strip()
            handed += 1
            faults = task.check(draft) if task.check and handed < HAND_INS else []
            steps.append({"write": handed, "faults": faults})
            if not faults:
                return draft, steps
            result = ("Fix these and hand the whole prompt in again, everything else word for word:\n" + "\n".join(f"- {fault}" for fault in faults))
        else:
            result = "That was not one of the actions. Reply with one JSON object as described."
        say(f"writer: {next(iter(steps[-1])) if steps else 'a turn lost'}.")
        messages += [{"role": "assistant", "content": reply}, {"role": "user", "content": "# Result\n" + result}]
    if draft:
        return draft, steps
    raise ValueError("the writer handed no prompt in: " + json.dumps(steps)[:300])

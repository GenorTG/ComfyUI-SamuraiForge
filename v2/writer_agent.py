"""The Prompt Writer as an agent with one task: turn a request into a prompt that shows it.

It works with tools. It first takes the request apart into facts and names, before there is a draft to be biased by; looks up what it does not
know; and submits a prompt, which a fresh pair of eyes holds against those facts one by one. What is wrong comes back as the tool's result.
Craft knowledge is offered by name and read only when the writer asks, so nothing of it can be taken for something the user wanted."""
import json
import re
from dataclasses import dataclass, field

from .. import tool_calls
from ..console import say
from .agentic_writer import _json

TURNS = 10
# every one is checked; when none is clean the one with the fewest faults is taken
HAND_INS = 3
_LOOK_UPS = 2
_SMALL_WORDS = set("from with that this these those into onto over under their them they then than have has been were will would should very some while which where when what there also just like make want please the and for are but not you all any can had has her his him she who its our own out off was get got let may one see too use via yet how did does with".split())

HOW = """# Your task
You are an agent with one task: turn the request below into one finished prompt for the image model. Work with your tools, one call a turn, until submit_prompt accepts the prompt:
1. list_facts: take the request apart. You are then told how this image model wants its prompt written.
2. Look up what you do not know, when there is a tool for it and the request calls for it.
3. submit_prompt: hand in the finished prompt. It is held against your facts; when something is wrong you are told what, you put that right, and leave the rest word for word.

# The request comes first
- Every fact of the request is in the prompt: each person, act, pose, look, garment, object, place, style and camera wish, in its own meaning.
- A name is in the prompt as that name: a character, a real person, and the show, film, game or artist they are from. What they look like may stand beside the name, never in its place.
- Never add a person, character, act, pose, expression, garment or body feature against or beyond the request, and never swap one of its facts for another.
- Detail that serves the stated scene is welcome: what belongs in that place (desks and a chalkboard in a classroom), materials, light, depth.
- Guides and look-ups tell you how to write. They are never content: take nothing from them the request does not have."""

_TEXTS = {"type": "array", "items": {"type": "string"}}
_LIST = tool_calls.tool("list_facts", "Take the request apart before you write. Everything you list has to be in the prompt.", {
    "facts": {**_TEXTS, "description": "Every single thing the request states, each on its own, in the request's own words: who, looks, clothes, act, pose, expression, objects, "
                                       "place, time, light, colours, era, drawing style, camera. An act and the object it is done with are two. Nothing the request does not say. "
                                       'For "a tired nurse from Oslo smoking on a bench at dusk, film noir": ["a nurse", "tired", "from Oslo", "smoking", "a cigarette", "on a bench", "at dusk", "film noir"].'},
    "names": {"type": "array", "items": {"type": "object", "properties": {"name": {"type": "string"}, "from": {"type": "string"}}},
              "description": "Every proper name in the request, spelled as there: characters, real people, artists, brands, and a show, film or game named by itself. "
                             '"from" is the show, film or game the request says a character is from, "" when it says none: [{"name": "Dana Scully", "from": "The X-Files"}]. Empty when it has no names.'}})
_PROSE = tool_calls.tool("submit_prompt", "Hand in the finished prompt.", {
    "prompt": {"type": "string", "description": "The whole prompt as the image model gets it, nothing before or after it."}})

# written out whole for one wrong word, a video prompt takes ten seconds
_FIX = tool_calls.tool("fix_prompt", "Only after a prompt was not accepted: change the wrong places in it. The rest stays word for word.", {
    "changes": {"type": "array", "items": {"type": "object", "properties": {"old": {"type": "string"}, "new": {"type": "string"}}},
                "description": '"old": the words of your prompt to replace, copied exactly, as few as make the place clear. "new": what stands there instead; to add something, repeat the old words with it.'}})


def _pairs(changes):
    return [(str(change["old"]), str(change.get("new") or "")) for change in changes if isinstance(change, dict) and str(change.get("old") or "").strip()]


def _unplaced(prompt, changes):
    """The quoted words that the prompt does not have; a call that quotes nothing counts as one."""
    pairs = _pairs(changes)
    return [old for old, _ in pairs if old not in prompt] if pairs else [""]


def _changed(prompt, changes):
    for old, new in _pairs(changes):
        prompt = prompt.replace(old, new, 1)
    return prompt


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
    check: object = None  # (prompt, what was submitted, facts, names) -> what is wrong with it, a list
    submit: dict = field(default_factory=lambda: _PROSE)  # the tool a finished prompt is handed in with
    spellings: object = None  # (names) -> how the image model spells them, told with the facts
    text: object = lambda given: str(given.get("prompt", ""))  # the prompt a submission stands for
    start: str = "Start with list_facts."  # the last line of the request, which a small model holds to best
    how: str = HOW  # the task itself, for a writer of something else than a picture's prompt
    listing: dict = field(default_factory=lambda: _LIST)  # the tool the request is taken apart with


def _tools(task):
    tools = [task.listing]
    if task.search:
        tools.append(tool_calls.tool("search_tags", "The image model's real tags nearest to each short description of something seen, with what each means. Search all your facts in one call. "
                                     "A result that says more than the request is not used.",
                                     {"queries": {**_TEXTS, "description": 'Short descriptions, one per thing: "pulling down an eyelid".'}}))
    if task.guides:
        tools.append(tool_calls.tool("read_guide", "Read a guide, only when the request calls for it:\n" + "\n".join(f"- {guide.name}: {guide.about}" for guide in task.guides if guide.listed),
                                     {"name": {"type": "string", "description": "The guide's name."}}))
    return [*tools, task.submit, *([_FIX] if task.submit is _PROSE else [])]


def _opening(task):
    parts = ["# Request\n" + task.request]
    if task.choices:
        parts.append("# Chosen by the user beside the request\n" + "\n".join(task.choices))
    return "\n\n".join([*parts, task.start])


def transcript(messages):
    """The conversation as one message, for a writer that takes only one."""
    return "\n\n".join(message["content"] if message["role"] == "user" else "# Your turn\n" + message["content"] for message in messages[1:])


def _unlisted(request, listed):
    """Words of the request that none of its listed facts has."""
    known = set(re.findall(r"\w+", " ".join(listed).lower()))
    return [word for word in dict.fromkeys(re.findall(r"\w+", request.lower())) if len(word) > 2 and word not in known and word not in _SMALL_WORDS]


def _texts(values):
    return [str(value).strip() for value in values if str(value).strip()]


def _names(given):
    """(name, what it is from) of each listed name."""
    pairs = [(str(entry["name"]).strip(), str(entry.get("from") or "").strip()) for entry in given if isinstance(entry, dict) and str(entry.get("name") or "").strip()]
    return [(name, "" if source.lower() in ("none", "null", "n/a", "unknown", '""') else source) for name, source in pairs]


def _called(name, source):
    return f"{name} from {source}" if source else name


def run(turn, task):
    """The finished prompt and what the writer did to get there. `turn(messages, tools)` returns the model's next reply.
    Raises ValueError when the writer never hands a prompt in."""
    guides = {guide.name: guide for guide in task.guides}
    tools = _tools(task)
    messages = [{"role": "system", "content": task.how}, {"role": "user", "content": _opening(task)}]
    steps, best, handed, looked, facts, names, briefed, relisted, last = [], None, 0, 0, [], [], False, False, ""
    for _ in range(TURNS):
        reply = turn(messages, tools)
        name, given, wrong = tool_calls.parse(reply, tools)
        if not name and not wrong and facts and task.submit is _PROSE and len(reply.split()) > 20:
            # a writer that says its prompt instead of submitting it
            name, given = "submit_prompt", {"prompt": reply}
        if wrong or not name:
            steps.append({"no call": wrong or "text"})
            result = wrong or "That was no tool call. Call one of your tools."
        elif name == "list_facts":
            # a second call adds what the first left out
            facts = list(dict.fromkeys(facts + _texts(given["facts"])))
            names = list(dict.fromkeys(names + _names(given["names"])))
            left = _unlisted(task.request, facts + [word for pair in names for word in pair]) if not briefed else []
            # the camera picks are long and count against nobody's list
            asked = _unlisted(task.request.split("\nCamera, chosen by the user")[0], [])
            off = len([word for word in asked if word in left]) * 2 > len(asked)
            if off and relisted:
                # the same list again: the request stands for itself
                facts, left = [task.request], []
            steps.append({"list_facts": facts, "names": [_called(*pair) for pair in names]})
            if off and not relisted:
                # with a picture attached a small writer lists what it sees there; the check would then hold the prompt to that and never miss what was asked
                relisted, facts, names = True, [], []
                steps[-1] = {"not the request": steps[-1]["list_facts"]}
                result = f"That is not what the request asks for. Its words are: {task.request}\nCall list_facts again with only what these words ask for, in these words."
            else:
                result = "Noted:\n" + "\n".join(f"{number}. {fact}" for number, fact in enumerate(facts, 1)) + "\n"
                # asked for the list again, a small writer hands the same one in: the words themselves do as well
                result += f"No fact has these words of the request: {', '.join(left)}. What they show, or name, is in the prompt too." if left else "Go on."
                if not briefed:
                    # how to write is told when it is time to write: up front it only competes with the task
                    result += f"\n\n# How to write the prompt you submit\n{task.system}"
                    briefed = True
                if names and task.spellings:
                    result += f"\n\n{task.spellings(names)}".rstrip()
                elif names:
                    result += "\n\nThe prompt introduces each name in these words: " + "; ".join(_called(*pair) for pair in names) + ". The image model knows what they look like: give no hair, face, body or clothes of theirs that the request does not give."
                # a small writer that reads this far has forgotten what it did and lists the facts again
                result += "\n\nThe facts are listed. " + ("Next: search_tags." if task.search else "Next: submit_prompt.")
        elif not facts:
            steps.append({"no facts": name})
            result = "Call list_facts first."
        elif name == _FIX["function"]["name"] and not last:
            steps.append({"nothing to fix": name})
            result = "Nothing is handed in yet. Submit the whole prompt first."
        elif name == _FIX["function"]["name"] and (lost := _unplaced(last, given["changes"])):
            steps.append({"not found": len(lost)})
            result = "These words are not in the prompt as you quoted them: " + "; ".join(f'"{words}"' for words in lost) + ". Submit the whole prompt again."
        elif name in (task.submit["function"]["name"], _FIX["function"]["name"]):
            if name == _FIX["function"]["name"]:
                given = {"prompt": _changed(last, given["changes"])}
            draft = last = _unmarked(task.text(given))
            handed += 1
            faults = ["The prompt is empty."] if not draft else task.check(draft, given, facts, names) if task.check else []
            steps.append({"submit": handed, "faults": faults})
            if draft and (best is None or len(faults) <= best[0]):
                best = len(faults), draft
            if not faults or handed >= HAND_INS and best:
                return best[1], steps
            result = "Not accepted yet:\n" + "\n".join(f"- {fault}" for fault in faults)
            if task.submit is _PROSE:
                result += "\nPut these right with fix_prompt."
        elif looked >= _LOOK_UPS:
            steps.append({"too many look-ups": name})
            result = "You have looked up enough. Submit the prompt now."
        elif name == "search_tags":
            looked += 1
            queries = _texts(given["queries"])[:20] or facts
            steps.append({"search_tags": queries})
            result = "\n".join(f"{query}:\n  " + "\n  ".join(tags) for query, tags in zip(queries, task.search(queries)))
        else:
            looked += 1
            steps.append({"read_guide": given["name"]})
            result = guides[given["name"]].text() if given["name"] in guides else f"There is no guide {given['name']!r}."
        say(f"writer: {next(iter(steps[-1]))}.")
        messages.append({"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": name, "arguments": given}}]} if name
                        else {"role": "assistant", "content": reply})
        messages.append({"role": "tool", "name": name, "content": result} if name else {"role": "user", "content": result})
    if best:
        return best[1], steps
    raise ValueError("the writer handed no prompt in: " + json.dumps(steps)[:300])


CHECK = """You check a prompt written for an image model against the facts of the request it was written from. You did not write it. You judge the picture the prompt alone would make.
Reply with one JSON object on one line: {"facts": ["1 | red wool coat | shown", "2 | | missing", ...], "people": [{"who": "...", "asked": "yes", "looks": ""}, ...], "clashes": []}
- "facts": one line for each numbered fact, in order: its number, the two to four words of the prompt that show it best, copied, or nothing when there are none, and then "shown", "missing", or "different" when the prompt has something else in its place. Other words for the same thing count as shown.
- "people": each person or character the prompt puts in the picture, also in the background. "asked": "yes" when the request has them, "no" when it does not. "looks": only for someone with a known name: the prompt's words on their hair, face, body or clothes that the request does not give, copied, else "".
- "clashes": where the prompt contradicts itself or the request, or adds an act, a pose or a wetness of skin the request does not have, or a garment on someone the request has naked: the prompt's own words and what is wrong, in one line. At most two, usually empty. Matters of taste, and looks, clothes or things the request leaves open, are no clash."""

_VERDICT = {"type": "object", "properties": {
    "facts": {"type": "array", "maxItems": 60, "items": {"type": "string", "maxLength": 100}},
    "people": {"type": "array", "maxItems": 12, "items": {"type": "object", "properties": {
        "who": {"type": "string", "maxLength": 100}, "asked": {"type": "string", "enum": ["yes", "no"]}, "looks": {"type": "string", "maxLength": 200}}}},
    "clashes": {"type": "array", "maxItems": 2, "items": {"type": "string", "maxLength": 240}}}}


def _unmarked(text):
    """The prompt without the code fence, rule, "Prompt:" label and bold marks a chat model puts around it; no word changes."""
    text = re.sub(r"(?i)^(?:\s*(?:-{3,}|\**prompt:\**|#+ *prompt:?)[ \t]*\n)+", "", text)
    return re.sub(r"\*\*(.+?)\*\*", r"\1", re.sub(r"(?m)^\s*```\w*\s*$", "", text)).strip()


def _verdicts(lines):
    """(number, quoted words, state) of each "1 | words | shown" line that has all three."""
    found = [re.fullmatch(r"\s*(\d+)\s*\|\s*(.*?)\s*\|\s*(shown|missing|different)\W*", str(line), re.S) for line in lines]
    return [(int(line.group(1)), line.group(2).strip('"'), line.group(3)) for line in found if line]


def _quoted(quote, prompt):
    """Whether the words the checker says show a fact are in the prompt: a small checker calls a fact shown and quotes words of its own."""
    words = _telling(quote)
    # "laughing" is shown by "laughs", "photo" by "photograph"
    return bool(words) and sum(any(said.startswith(word[:5]) for said in prompt) for word in words) * 3 >= len(words) * 2


def _telling(text):
    """The words that carry a fact: "wearing a black coat" is not there because "wearing", "a" and "black" are."""
    words = re.findall(r"\w+", text.lower())
    return [word for word in words if word not in _SMALL_WORDS and word not in ("a", "an", "wearing", "wears", "style")] or words


def faults(ask, request, draft, facts, names, pictures=False, looks=True):
    """What does not hold in a prompt. `ask(system, user, schema)` is one writer call in a fresh context that replies in JSON.
    Without `looks` the prompt describes known characters too: a video model knows few of them. With `pictures` the draft may speak of people only the pictures show."""
    # no more lines than facts: with only one or two, a small checker goes on repeating them
    verdict = {**_VERDICT, "properties": {**_VERDICT["properties"], "facts": {**_VERDICT["properties"]["facts"], "maxItems": len(facts)}}}
    how = CHECK
    if not looks:
        # nobody reads the looks then, and copying them out is half the reply
        verdict["properties"]["people"] = {**_VERDICT["properties"]["people"], "items": {"type": "object", "properties": {
            name: part for name, part in _VERDICT["properties"]["people"]["items"]["properties"].items() if name != "looks"}}}
        how = re.sub(r' "looks": only for .*', "", how.replace(', "looks": ""', ""))
    verdict = _json(ask(how, f"# Request\n{request}\n\n# Facts\n" + "\n".join(f"{number}. {fact}" for number, fact in enumerate(facts, 1)) + f"\n\n# Prompt\n{draft}", verdict), ("facts",)) or {}
    said = " ".join(draft.lower().split())
    words = set(re.findall(r"\w+", said))
    # and it calls one missing that stands there word for word
    there = lambda number: 0 < number <= len(facts) and words.issuperset(_telling(facts[number - 1]))
    lines = [(number, quote, "shown" if state != "different" and there(number) else "missing" if state == "shown" and not _quoted(quote, words) else state) for number, quote, state in _verdicts(verdict.get("facts", []))]
    return ([f'the prompt does not say "{lost}": introduce them as "{_called(name, source)}", in the sentence that says who they are, not as a thing or a sign in the scene'
             for name, source in names if (lost := next((part for part in (name, source) if " ".join(part.lower().split()) not in said), ""))]
            + [f'"{facts[number - 1]}" is ' + ("missing" if state == "missing" else f'not what the prompt shows: "{quote}"')
               for number, quote, state in lines if state != "shown" and 0 < number <= len(facts)]
            + [f'{person.get("who")} is not in the request: take them out' for person in verdict.get("people", []) if person.get("asked") == "no" and not pictures]
            + [f'the image model knows how {person["who"]} looks and the request gives nothing on it, take this out: "{person["looks"]}"' for person in verdict.get("people", [])
               if looks and str(person.get("looks") or "").strip() and any(name.lower() in str(person.get("who")).lower() for name, _ in names)]
            + _texts(verdict.get("clashes", [])))

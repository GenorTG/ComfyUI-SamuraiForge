"""One prompt for a whole video: the writer model splits it into the clips the Director renders, and the page is asked about the split."""
import math
import random
import re

import comfy.model_management
from server import PromptServer

from . import h3_runs, people, randomize
from .agentic_writer import _json
from .prompting import (_AMBIENT_SOURCE, _CUMSHOT, _CUMSHOT_NOTE, _drop_clauses, _model_label, _people, _services, _step_write, _write, lora_facts, lora_note, negatives_rule, open_writer, reviewed, writer_from_pipe)
from ..console import say

CAST = """You read a video prompt and list who is in it. For every person, animal or character that acts, write one line:
name | the prompt's own words about how they look and what they wear, copied exactly and separated by commas
The name is the prompt's own name for them, or a short one made of its words, such as "the grey-haired baker". Someone who is named later is the same one line. Copy only looks and clothes: no actions, no things they carry or pick up, and nothing the prompt does not say; write "nothing" when it says nothing. Reply with these lines only."""

OUTLINE = """You are the director of one long video that is filmed as consecutive clips. The user's video prompt is given as numbered lines. Decide which clip films which line, and collect what stays the same through the whole video.

Sharing out the lines:
- Every line number goes to the clip where it happens, in the order of the prompt. Share the actions out evenly: every clip has some, none waits for the next. A line that only describes a person, the place, the light, the style, the music or the camera for the whole video goes under THROUGHOUT instead.
- Give each clip only what fits its length at a natural pace: a move into a new position takes about three seconds, and each position or activity needs about five seconds of its own. The ending gets its own seconds.
- A line that starts something that keeps going (a sex act and its position, a dance, a fight, rain) goes to every clip it lasts through, not only the first: a clip that adds a moan, a look or a line of speech lists that line too, so the act is still filmed in it, and its "shows" says the act goes on.
- With fewer lines than clips, one line may go to several clips: break its action into its physical steps and say in "shows" which step each clip films. Add no new event, person or place.
- A clip is CONTINUE when it carries straight on from the clip before as one unbroken shot, and CUT only when the prompt asks for a cut or the place or time changes.

Reply in exactly this form and nothing else. CHARACTERS, PLACE and LOOK are added to every clip, so they hold only what never changes: no camera, no actions, no poses, nothing that is put on, taken off, picked up or changed during the video.
ABOUT: two or three sentences on what happens over the whole video, from beginning to end
CHARACTERS: one line per person as "name: female or male, then face, hair, body and clothes as the prompt gives them, then their voice". The voice is pitch, timbre, pace and accent, such as "a low, husky voice, slow and teasing"; the prompt's own words when it gives one, else one that fits the person, and two people of the same sex never get the same voice. The name is how every clip will call them: the prompt's own name or a short one such as "the grey-haired baker". The list of who is in the prompt gives the names and the words that have to be there; add only what it leaves open and nothing that goes against it, and leave out what is not known. In a prompt of sex or nudity, a person it gives no clothes is naked: write "naked" for them and name no garment. For a person shown in reference material, use the reference's name and write only what the prompt itself says about them, such as their clothes; their looks are added from the picture
PLACE: the place, its fixed objects and where they stand. The background of a person's reference picture is only a backdrop, never the place. With no place in the prompt, choose one that fits what happens
LOOK: the light, colours and visual style
SOUNDSCAPE: the background sound that runs under the whole video: the ambience that fits PLACE (weather, nature, the street or the building around it) and the sounds of what goes on, with no device PLACE does not have
MUSIC: the score, or N/A when the prompt asks for none
REFERENCES: one line per reference as "name: what it shows, to keep the same", or N/A without references
THROUGHOUT: the numbers of the lines that hold for the whole video, or none
CLIP 1 | CUT
lines: the numbers of the lines this clip films
shows: one or two sentences on what this clip films, from where to where
CLIP 2 | CONTINUE
lines: ...
shows: ..."""

CLIP = """You write the shooting script of one clip of a longer video. A video model films the clip from your lines alone, so they are complete and precise.

- Film every one of the user's lines for this clip, with each action, person, object, colour, number, side (left or right), place and spoken line as the user gives it, in that order. Break each action into its physical steps: how it starts, what moves, how people react, how it finishes. Add no new event, person, object, place or spoken line.
- Film only this clip's share. What the clips before and after film is listed so you stay out of it: a finished action is not repeated and a later one is not begun.
- Name bodies and sex with everyday words (penis, head of his penis, shaft, balls, pussy, ass, breasts), never medical ones, and only what is seen from outside the bodies.
- Call every person by the name given in CHARACTERS, the same each time, never just "she" or "the man" where two could be meant. Their looks and clothes are as given there, and are only mentioned when they change.
- Keep track of what each person holds and wears, where they stand and their posture (standing, sitting, kneeling, lying). Nothing appears, disappears or changes without an action that shows it. A body position given only by its name is spelled out once where it begins: who is where, facing which way, where the hands are.
- The clip leads from its first instant to the given last instant, and to no other posture or place. When the user's lines only set the scene, the people are already as given and only live in it: a breath, a look, a hand that shifts.
- Every sentence tells something new, in fresh words. No phrase of an earlier clip or sentence comes back, no strings of adjectives or adverbs ("harder, faster, deeper"), no filler about mood. An act that goes on is told by what is different now: pace, depth, a hand, a face.
- The camera only changes by moving: say how it moves and where it stops. Keep the height and distance the user asks for.
- Something happens from the first second to the last. Write only what is seen and heard, never what is absent or does not happen.
- When the video goes on after this clip, it ends in the middle of what is under way: an act still going, bodies that are joined still joined, a sex act still in its rhythm. Nothing finishes, pulls out, separates, climaxes or comes to rest unless the user's lines for this clip say so; the next clip carries it on.

Reply in exactly this form and nothing else, with all five lines:
start: the first instant: who is where, in what pose, holding what, and what the camera shows (distance, angle)
action: 3 to 6 sentences, step by step in time order: who does what, how, and what changes, with every spoken line in quotation marks where it is said
sound: what is heard, with any spoken words in quotation marks and who says them
camera: what the camera does during this clip, or that it holds still
end: the last instant as a still picture, the one that is given: who is where, in what pose, wearing and holding what, and how much of them the camera shows. Two or three short sentences on people and what they hold, nothing about mood, window, walls or light. What is finished is written as how things now are ("the kettle stands on the stove"); only a movement still under way is written as moving"""

STATES = """You keep the continuity of one video that is filmed as consecutive clips. From the user's whole prompt and the list of clips, settle how things stand at the first and at the last instant of every clip, so that each clip starts exactly where the one before stopped.

Reply with one JSON object: {"during": ["...", ...], "clips": [{"start": "...", "end": "..."}, ...]}, with one entry per clip in both lists, in order.
- "during", settled first for all clips: the posture and place of each person that this clip's lines call for, in a few words ("she sits on the bench, he kneels"); for lines that only set the scene, those of the next clip.
- Each of them says for every person in the clip, by name: where they are, their posture and which way they face, whom or what they touch, what they wear and what they hold. Then the state of any object the story changes. One or two sentences, no camera, no feelings.
- A clip's start is the end of the clip before it, unless that clip is marked CUT.
- A posture, place, garment or held thing changes only in the clip whose lines change it, and stays so in every later clip until a line changes it again.
- The first clip starts with everyone already where the prompt's opening lines have them ("on a bed" is on the bed), never before they got there.
- A clip's "end" fits what is under way "during" it. Where the next clip needs another posture or place that its own lines do not bring about, this clip already ends in it.
- What the prompt leaves open gets the plainest choice that fits everything before and after it. No new act, person or thing."""

CHECK = """You check the script of one clip of a longer video before it is filmed. You did not write it. You look for drift: things that change by themselves, and things nobody asked for.
Reply with one JSON object: {"lines": [{"number": 1, "words": "...", "state": "shown"}, ...], "changes": [{"what": "from ... to ...", "movement": "...", "happens": "yes", "asked": "yes"}, ...], "added": [], "ends_right": "yes"}
- "lines": one for each numbered line of the user. "words": the few words under Action in which it happens, copied, "" when there are none; what only the last instant has does not count. "state": "shown", "missing" when it does not happen under Action, or "different". A line that only describes counts as shown when nothing goes against it.
- "changes": every lasting change between the first instant and the end of the script, and only these: another posture (standing, sitting, lying, kneeling), another place, a garment on or off, a thing taken up or put down, a person come or gone. Breath, looks, hands, hair, sound, pace and force are none. Compare each person's posture and place in the first instant with the script. "movement": the words under Action in which the body or the thing travels from the one to the other, copied, "" when there are none: someone who lies beside a person and is then on top of them has to climb over. "happens": "yes" with such words, else "no". "asked": "yes" when the user's lines or the planned end bring it, "no" when nothing does.
- "added": an act, event, person, garment, or sweat or wetness that neither the user's lines nor the planned end have, in the script's words. Small natural movement is no addition. Usually empty.
- "ends_right": "yes" when the script's last instant has everyone where and how the planned end has them, else "no"."""

_YES = {"type": "string", "enum": ["yes", "no"]}
_STATES = {"type": "object", "properties": {"during": {"type": "array", "items": {"type": "string", "maxLength": 200}}, "clips": {"type": "array", "items": {"type": "object", "properties": {"start": {"type": "string"}, "end": {"type": "string"}}}}}}
_VERDICT = {"type": "object", "properties": {
    "lines": {"type": "array", "maxItems": 30, "items": {"type": "object", "properties": {"number": {"type": "integer"}, "words": {"type": "string", "maxLength": 160}, "state": {"type": "string", "enum": ["shown", "missing", "different"]}}}},
    "changes": {"type": "array", "maxItems": 12, "items": {"type": "object", "properties": {"what": {"type": "string", "maxLength": 160}, "movement": {"type": "string", "maxLength": 160}, "happens": _YES, "asked": _YES}}},
    "added": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 160}}, "ends_right": _YES}}

SHEET = """You check a fact sheet that someone else made from a user's video prompt. You did not write it. The sheet says who the people are and what they look like and wear, what the place is, and how the picture looks (light, colours, film look). Every clip of the video is drawn from it, so a wrong look there is wrong everywhere.

The sheet never holds actions, events, spoken words, sounds, camera moves or things that only turn up later; a person's voice (pitch, timbre, pace, accent) is part of who they are and does belong under CHARACTERS. They are left out on purpose and written elsewhere: their absence is no fault, and one that is in the sheet is a fault to take out.

Work through it in writing: list every descriptive fact of the prompt (hair, glasses, clothes, colours, body, place, weather, time of day, light, film look) and whose it is, one per line, and after each write "there", "missing" or "different: " with what the sheet has. Looks the prompt leaves open are filled in by the sheet, which is welcome as long as they contradict nothing. Two inventions are faults all the same: a garment on people the prompt has naked, and sweat, drool, oil or wetness the prompt never asked for. LOOK has to be the prompt's kind of picture: live-action and photographic, or anime, 3D or painted, as the prompt or its pictures have it.

End with the heading VERDICT on a line of its own. Under it write one line per real fault: the prompt's own words in quotation marks, then what to change under CHARACTERS, PLACE or LOOK. A right sheet gets only the word OK."""

HEADERS = ("ABOUT", "CHARACTERS", "PLACE", "LOOK", "SOUNDSCAPE", "MUSIC", "REFERENCES", "THROUGHOUT")
_HEADER = re.compile(rf"(?ms)^\W{{0,4}}({'|'.join(HEADERS)})\W{{0,3}}:[ \t*]*(.*?)(?=^\W{{0,4}}(?:{'|'.join(HEADERS)})\W{{0,3}}:|^\W{{0,4}}CLIP\s*\d+\b|\Z)")
_CLIP = re.compile(r"(?ims)^\W{0,4}CLIP\s*(\d+)\b([^\n]*)$(.*?)(?=^\W{0,4}CLIP\s*\d+\b|\Z)")
_FIELDS = ("start", "action", "camera", "end", "sound", "lines", "shows")
_FIELD = re.compile(rf"(?ims)^\W{{0,4}}({'|'.join(_FIELDS)})\W{{0,3}}:[ \t*]*(.*?)(?=^\W{{0,4}}(?:{'|'.join(_FIELDS)})\W{{0,3}}:|\Z)")
# the story goes into every clip, so a view named there would hold the camera in place for the whole video
_VIEW = re.compile(r"(?i)\b(camera|close[- ]?ups?|(wide|medium|full|tracking|establishing) (shot|view|angle)|zoom(?:s|ing)? (?:in|out)|dolly|point of view)\b")
# words like "follows" or "looking down" are about the camera only in a line that names it
_CAMERA = re.compile(r"(?i)\b(?:camera|shot|lens|angle|filmed|footage|steadicam|drone|dolly|zoom\w*)\b")

# a reference backdrop leaking into PLACE: the prompt has to name it, or the place is invented
_BACKDROP = re.compile(r"(?i)\b(?:backdrop|studio|plain (?:grey |gray |white )?wall)\b")
# a place that changes or time that jumps is the only reason a clip may open on a new shot
_CUT_ASKED = re.compile(r"(?i)\b(?:(?:cut(?:s|ting)?|switch(?:es|ing)?) (?:to|back|away)|(?:hard|jump|smash|match) cut|later|meanwhile|next (?:day|morning|evening|night|scene)|new scene|scene \d+|elsewhere|flashback|montage)\b|\bcut[.:]")
# a prompt that already says what each clip shows
_OWN_SPLIT = re.compile(r"(?i)^\W{0,4}(?:clip|part|shot|scene)\s*#?\s*(\d+)\b")

# what a line states, cut to its clauses: tells how much there is to film in it
_STOP = set("""a an the of to in on at and or with her his hers she he is are be as it its their them they there this that these those by for from but one each also very into over under while which who
then other another keep keeps unchanged change put make makes give gives seen picture image photo video scene shot view hold holds holding wear wears wearing
reference references ref int much than him herself himself""".split())
_CLAUSE = re.compile(r"\s*\n\s*|(?<=[.!?])\s+|(?<=[.!?][\"”])\s+|[,;:]\s+(?![^\"]*\"[^\"]*(?:\"[^\"]*\"[^\"]*)*$)|\s+and\s+(?=(?:a|an|the|she|he|her|his|one|two|three|four|five|six)\b)")
# the headings, list marks and line labels of a structured request organise it and state nothing
_LAYOUT = re.compile(r"(?m)^\s*(?:(?:-|\d+\.)\s+)?(?:[A-Z][A-Za-z ]{0,30}:(?:\s+|$))?")
# a clause that rules something out is no fact the prompt has to state
_RULED_OUT = re.compile(r"(?i)\b(?:no|not|never|nobody|nothing|without|avoid|don't)\b")


_UNKNOWN = re.compile(r"(?i)\b(?:unknown|unspecified|unclear|(?:described|specified|mentioned|visible|given|stated) (?:in|by) the prompt|not (?:\w+ )?(?:described|specified|mentioned|visible|given|stated|known))\b")
_STATIC = re.compile(r"(?i)^(?:\W*(?:there|it) (?:is|are)\b|[^.,]*?\b(?:is|are|sits?|stands?|lies|waits?|works?|lives?|wears?|has|have)\b(?!.*\b(?:and|then)\b.*\b\w+s\b \w+))")
_TALK = re.compile(r"(?i)\b(?:say|said|ask|talk|speak|spoke|chat|tell|told|argu|shout|whisper|sing|voice|answer|repl|greet|call|dialog|conversation|yell|explain|introduc|joke)\w*")


def _content(text):
    """The words that carry a fact, cut to a rough stem: "pushes slowly" and "slow push" are the same two."""
    return {re.sub(r"(?<=...)(?:ing|ly|es|ed|s)$", "", word)[:5] for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in _STOP}


def _parts(request):
    """The request cut into the clauses that each state something."""
    pieces = (piece.strip(" .") for piece in _CLAUSE.split(_LAYOUT.sub("", request)))
    return [piece for piece in pieces if _content(piece) and not _RULED_OUT.search(piece)]


def numbered(script):
    """The video prompt cut into lines that each go to a clip, word for word; a quoted line is never cut."""
    pieces, start = [], 0
    for match in re.finditer(r"\s*\n\s*|(?<=[.!?])\s+|(?<=[.!?][\"”])\s+|(?<=;)\s+|,?\s+(?=(?:and )?then\b)", script.strip()):
        before = script.strip()[:match.start()]
        if before.count('"') % 2 or before.count("“") > before.count("”"):
            continue
        pieces.append(script.strip()[start:match.start()])
        start = match.end()
    pieces.append(script.strip()[start:])
    lines, held = [], ""
    for piece in filter(None, (piece.strip() for piece in pieces)):
        piece = f"{held} {piece}".strip()
        # a heading or a lone "Cut." belongs to what follows it
        held = piece if len(piece.split()) < 3 and '"' not in piece else ""
        if not held:
            lines.append(piece)
    if held:
        lines = [*lines[:-1], f"{lines[-1]} {held}"] if lines else [held]
    return lines


def clip_lengths(seconds, slice_seconds):
    """The video cut into equal clips no longer than the slice asked for."""
    count = max(1, math.ceil(seconds / slice_seconds - .01))
    return [round(seconds / count, 2)] * count


def without_views(story):
    """The story without the clauses that set a camera view."""
    return _drop_clauses(story, _VIEW)


def story_of(planned):
    """What goes into every clip."""
    return "\n".join(planned[name] for name in ("characters", "place", "look") if planned.get(name))


def _numbers(text):
    """The line numbers in a reply such as "1, 3-5"."""
    found = set()
    for first, last in re.findall(r"(\d+)(?:\s*(?:-|–|to)\s*(\d+))?", text):
        found.update(range(int(first), min(int(last or first), int(first) + 200) + 1))
    return found


def share_out(lines, wanted, throughout):
    """(line numbers of each clip, numbers that hold throughout). Every line ends up in one of them, whatever the writer forgot."""
    count, known = len(wanted), range(1, len(lines) + 1)
    owners = {number: [clip for clip in range(count) if number in wanted[clip]] for number in known}
    # what is said is said in a clip, and a line a clip films is not a description
    always = {number for number in known if number in throughout and not owners[number] and not re.search(r'["“]', lines[number - 1])}
    last = 0
    for number in known:
        if number in always:
            continue
        if not owners[number]:
            owners[number] = [last]
        last = owners[number][-1]
    return [[number for number in known if clip in owners[number] and number not in always] for clip in range(count)], sorted(always)


def outline(reply, lines, count):
    """The writer's outline: the fields that hold for the whole video and each clip's lines, or None without the right clips."""
    found = _CLIP.findall(reply)
    if count == 1 and not found:
        # a single clip films every line, whether the writer says so or not
        found = [("1", "CUT", "")]
    if [int(number) for number, _, _ in found] != list(range(1, count + 1)):
        return None
    planned = {name.lower(): text.strip() for name, text in _HEADER.findall(reply)}
    bodies = [{name.lower(): text.strip() for name, text in _FIELD.findall(body)} for _, _, body in found]
    shares, always = share_out(lines, [_numbers(body.get("lines", "")) for body in bodies], _numbers(planned.pop("throughout", "")))
    clips = [{"lines": share, "shows": " ".join(body.get("shows", "").split()), "cut": bool(re.search(r"\bCUT\b", heading, re.I))}
             for share, body, (_, heading, _) in zip(shares, bodies, found)]
    described = (line.split(":", 1) for line in planned.get("references", "").splitlines() if ":" in line)
    planned["references"] = {name.strip(" -*\"<>").lower(): text.strip() for name, text in described if text.strip()}
    if planned.get("music", "").strip(" .").upper() in ("N/A", "NONE", "NO MUSIC"):
        planned["music"] = "N/A"
    return dict(planned, clips=clips, always=always)


def _load(line):
    """Roughly how much a line has to film: its clauses, and its spoken lines once more. One that only sets the scene is no action for a clip."""
    if len(_parts(line)) < 3 and _STATIC.search(line) and not re.search(r'["“]', line):
        return .5
    return max(1, len(_parts(line))) + len(re.findall(r'["“]', line)) // 2


def balanced(lines, shares, always):
    """The shares with the lines spread over the clips by how much they hold, where the writer's own sharing leaves a clip idle or crams one."""
    events = [number for number in range(1, len(lines) + 1) if number not in always]
    count = len(shares)
    if len(events) < count:
        return shares
    loads = [_load(lines[number - 1]) for number in events]
    # best[clips][lines]: the fullest clip when the first lines are cut into that many clips, and where the last cut falls
    best = [[(0 if not upto else math.inf, 0) for upto in range(len(events) + 1)]]
    for _ in range(count):
        best.append([min(((max(best[-1][cut][0], sum(loads[cut:upto])), cut) for cut in range(upto)), default=(math.inf, 0)) for upto in range(len(events) + 1)])
    given = [sum(_load(lines[number - 1]) for number in share) for share in shares]
    single = sum(map(len, shares)) == len(events) and [number for share in shares for number in share] == events
    if single and min(given) >= 1 and max(given) <= 1.5 * best[count][-1][0]:
        return shares
    edges = [len(events)]
    for clips in range(count, 0, -1):
        edges.append(best[clips][edges[-1]][1])
    edges.reverse()
    return [events[low:high] for low, high in zip(edges, edges[1:])]


def own_split(lines, count):
    """Each clip's lines when the prompt itself is written clip by clip, or None."""
    heads = [(at, int(match.group(1))) for at, line in enumerate(lines, 1) if (match := _OWN_SPLIT.match(line))]
    if count < 2 or [number for _, number in heads] != list(range(1, count + 1)):
        return None
    ends = [at for at, _ in heads[1:]] + [len(lines) + 1]
    shares = [set(range(at, end)) for (at, _), end in zip(heads, ends)]
    for at, _ in heads:
        lines[at - 1] = re.sub(r"^[\s:.,|-]+", "", _OWN_SPLIT.sub("", lines[at - 1])) or lines[at - 1]
    return shares, set(range(1, heads[0][0]))


def even_split(lines, count):
    """An outline without the writer: the lines in order, each clip as many as the others."""
    edges = [round(clip * len(lines) / count) for clip in range(count + 1)]
    shares, _ = share_out(lines, [set(range(low + 1, high + 1)) for low, high in zip(edges, edges[1:])], set())
    return {"references": {}, "clips": [{"lines": share, "shows": "", "cut": False} for share in shares], "always": []}


def without_denials(camera):
    """The camera line without what the camera does not do: "no pans" reads as a pan further on."""
    sentences = (re.sub(r"(?i)\s*[,;\u2014\u2013-]*\s*\b(?:with(?:out| no)|no|not|nor|never)\b[^.]*", "", sentence).strip() for sentence in re.split(r"(?<=[.!?])\s+", camera)
                 if not re.match(r"(?i)\W*(?:no|there (?:is|are) no)\b", sentence))
    return " ".join(sentence if sentence.endswith((".", "!", "?")) else sentence + "." for sentence in sentences if len(sentence.split()) > 2) or "The camera holds still."


def _said(text):
    return re.findall(r'["\u201c]([^"\u201d\n]{2,})["\u201d]', text)


def _plain(text):
    return " ".join(re.findall(r"\w+", text.lower()))


def strange_lines(request, text):
    """Spoken lines of a finished clip prompt that its request does not have."""
    given = _plain(request)
    return [f'a line of another clip is spoken, leave it out: "{said.strip()}"' for said in re.findall(r"<d>\s*(?:\[[^\]]*\])?\s*([^<]+)</d>", re.split(r"(?m)^overall_soundscape:", text)[0])
            if _plain(said) not in given] if _said(request) else []


def clip_faults(fields, lines, seconds):
    """What code can tell for certain about one clip's script: a field that is not there and a spoken line that is not word for word. The rest is the editor's."""
    action = fields.get("action", "")
    missing = [name for name in ("start", "action", "camera", "end") if not fields.get(name)]
    faults = [f"there is no {', '.join(missing)} line"] if missing else []
    if action and len(action.split()) < 5 * min(seconds, 8):
        faults.append("the action is too short; describe it step by step")
    if not any(_TALK.search(line) or _said(line) for line in lines):
        faults += [f'nobody says "{said}" in the user\'s lines' for said in _said(action)]
    return faults + [f'the action does not have anyone say "{said}"' for line in lines for said in _said(line) if _plain(said) not in _plain(action)]


def repeated(action, filmed):
    """Runs of eight words that the action has twice or shares with the clip before; spoken lines may come back."""
    def runs(text):
        words = _plain(re.sub(r'["\u201c][^"\u201d\n]*["\u201d]', " ", text)).split()
        return [" ".join(words[at:at + 8]) for at in range(len(words) - 7)]
    seen, found, earlier = set(), [], set(runs(filmed))
    last = -8
    for at, run in enumerate(runs(action)):
        if (run in earlier or run in seen) and at >= last + 8:
            found.append(run)
            last = at
        seen.add(run)
    return found[:3]


def states_of(reply, cuts):
    """The first and last instant of each clip, every clip starting where the one before ended; None when a clip has none."""
    found = _json(reply, ("clips",))
    clips = found["clips"] if found and isinstance(found["clips"], list) else []
    if len(clips) != len(cuts) or not all(isinstance(clip, dict) and str(clip.get("start", "")).strip() and str(clip.get("end", "")).strip() for clip in clips):
        return None
    states = [{"start": str(clip["start"]).strip(), "end": str(clip["end"]).strip()} for clip in clips]
    for index in range(1, len(states)):
        if not cuts[index]:
            states[index]["start"] = states[index - 1]["end"]
    return states


def drift(reply, own):
    """What a fresh look at a clip's script found: lines not filmed, changes nothing brings about, additions, another end than planned."""
    found = _json(reply, ("lines",)) or {}
    return ([f'this line is {"missing" if line["state"] == "missing" else "filmed differently"}: {own[line["number"] - 1]}' for line in found.get("lines", [])
             if line.get("state") in ("missing", "different") and 0 < line.get("number", 0) <= len(own)]
            + [f'{change.get("what")}: ' + ("nobody asked for this change, leave it out" if change.get("asked") == "no" else "show the movement that brings it about")
               for change in found.get("changes", []) if "no" in (change.get("asked"), change.get("happens")) or not str(change.get("movement", "-")).strip()]
            + [f"nobody asked for this, leave it out: {extra}" for extra in found.get("added", []) if str(extra).strip()]
            + (["the last instant is not the given one"] if found.get("ends_right") == "no" else []))


def clip_part(fields, opening, seconds, new_scene):
    """One clip of the plan as the timeline holds it."""
    lines = [f"{'First frame, already so and not acted out again' if opening else 'Opens on'}: {opening or fields['start']}" if opening or fields.get("start") else "", fields["action"],
             f"Camera: {fields['camera']}" if fields.get("camera") else "", f"Ends on: {fields['end']}" if fields.get("end") else ""]
    return {"text": "\n".join(line for line in lines if line), "seconds": seconds, "source": "idea",
            **({"new_scene": True} if new_scene else {}), **({"sound": fields["sound"]} if fields.get("sound") else {})}


def with_looks(planned, looks, cast):
    """The plan with every person of a reference picture as the picture shows them, word for word, and then the prompt's own words about them."""
    lines, added = [], set()
    # two people on one line would both go when the first one's look is put in
    names = "|".join(re.escape(name) for name in (*looks, *cast))
    characters = re.sub(rf"(?i)(?<=[.;])\s+(?=(?:the )?(?:{names}):)", "\n", planned.get("characters", "")) if names else planned.get("characters", "")
    for line in characters.splitlines():
        name = next((name for name in looks if re.match(rf"(?i)\W*{re.escape(name)}\b", line)), None)
        if name is None or name in added:
            lines.append(line)
            continue
        added.add(name)
        said = next((words for other, words in cast.items() if re.search(rf"(?i)\b{re.escape(name)}\b", other)), "")
        lines.append(f"{name}: {looks[name].rstrip('.')}." + (f" In this video: {said}" if said else ""))
    lines += [f"{name}: {look.rstrip('.')}." for name, look in looks.items() if name not in added]
    return dict(planned, characters="\n".join(lines), references={**planned.get("references", {}), **{name.lower(): look for name, look in looks.items()}})


def _writer(pipe, writer_model):
    """The writer model the Director's settings pick: the wired one, or the one the pipe names, with the API choice over it."""
    model = writer_model or writer_from_pipe(pipe)
    if model is None:
        raise ValueError("Pick a writer model in the Director's settings.")
    choice = pipe["settings"].get("writer_llm") or {}
    model = dict(model)
    model.update({name: choice.get(name, model.get(name)) for name in ("llm_backend", "api_url", "api_key", "api_type", "api_model", "api_model_custom", "api_reasoning")})
    if model.get("llm_backend") != "api" and not model.get("source"):
        raise ValueError("Pick a writer model in the Director's settings.")
    return model


def randomized(pipe, text, seed, writer_model):
    """The idea with its random slots filled once, so every clip of the run gets the same picks; (text, picks)."""
    if not randomize.has_slots(text):
        return text, []
    model, service = _writer(pipe, writer_model), _services()
    encoder = open_writer()
    try:
        return randomize.fill(text, seed, lambda request: _write(encoder, service, model, randomize.LIST_SYSTEM, request, [], None, seed % (2**32 - 1) or 1,
                                                                 400, "high")[0])
    finally:
        encoder.release()


def describe(pipe, image, instruction, seed, writer_model, video=None):
    """One answer of the writer about one picture, such as a character description, or about 16 frames spread over a video."""
    model, service = _writer(pipe, writer_model), _services()
    encoder = open_writer()
    try:
        reply, _ = _write(encoder, service, model, "You answer exactly as asked about what you are shown, with nothing else in the reply.", instruction,
                          [] if image is None else [image], video,
                          seed % (2**32 - 1) or 1, 768, "low")
    finally:
        encoder.release()
    return " ".join(reply.split()).strip().rstrip(".")


SEEN = """These frames are the last {seconds:.1f} seconds of a finished video clip, in order; the next clip goes on from the very last one.
{people}Say in three to five plain sentences how things stand in the last frame: for each person where they are, their posture and which way they face, whom or what they touch and with which hand, what they wear or that they are naked, what they hold. Then what is still moving, in which direction and how fast, seen by comparing the frames. Then how much the camera shows and from which side and height. Only what is visible, nothing about what may follow."""
# two seconds are long enough to see which way things move, and 16 frames of them short enough for a small writer's context
SEEN_FRAMES = 48


def seen_end(pipe, images, seed, writer_model):
    """How a finished clip really ended, read off its last frames by the writer model; "" when it cannot look."""
    story = pipe["settings"]["parts"].get("story", "")
    people = re.search(r"(?ms)^CHARACTERS: .*?(?=^[A-Z]+: |\Z)", story)
    frames = images[-SEEN_FRAMES:]
    try:
        return describe(pipe, None, SEEN.format(seconds=frames.shape[0] / 24, people=f"Call the people by these names:\n{people.group(0).strip()}\n" if people else ""), seed, writer_model, video=frames)
    except ValueError as error:
        say(f"the writer could not look at the clip before ({error}); it goes on from the plan.", "warn")
        return ""


def spread_people(pipe, items, places, request, seed, writer_model, load):
    """The references with every set of pictures of one person spread out, the ones to use picked by the writer model."""
    items = people.present(items)
    try:
        model = _writer(pipe, writer_model)
    except ValueError:
        return people.expand(items, places, request, seed=seed)
    service = _services()
    encoder = open_writer()

    def ask(system, text, file):
        if file is None:
            return _step_write(encoder, service, model, system, text, [], seed % (2**32 - 1) or 1, 300, "low", "minimax_h3", people._CHOICE, False)
        picture = load({"id": f"person {file}", "kind": "image", "file": file})[0][:1]
        return _write(encoder, service, model, system, text, [picture], None, seed % (2**32 - 1) or 1, 80, "low")[0]
    try:
        return people.expand(items, places, request, ask, _model_label(model), seed)
    finally:
        encoder.release()


FRAME = "Describe this picture in three or four plain sentences: who is in it, their face, hair and clothes, what they are doing, where they are, the light and how the shot is framed. Only what is visible."


def write(pipe, auto, lengths, assets, seed, rejected, writer_model):
    """The plan from the writer model: first which clip films which line of the prompt, then each clip on its own from those lines."""
    model = _writer(pipe, writer_model)
    options = pipe["settings"].get("writer_options", {})
    script, count = auto["script"].strip(), len(lengths)
    lines = numbered(script)
    shared = []
    if pipe["settings"]["parts"].get("story"):
        shared.append("Holds for the whole video: " + pipe["settings"]["parts"]["story"])
    if assets:
        shared.append("Reference material, call people and things by these names:\n" + "\n".join(assets))
    avoid = (pipe["settings"].get("prompt", {}).get("avoid") or "").strip()
    if avoid:
        shared.append(negatives_rule(avoid))
    if note := lora_note(pipe):
        shared.append(note)
    service = _services()
    images = [image for image in pipe["artifacts"].get("reference_images") or []][:3]
    encoder = open_writer()

    def ask(system, request, pictures, offset, tokens, thinking=False):
        # one clip films every line, and sharing them out over several needs little thought: the whole budget of a written prompt
        # took a minute here and changed nothing
        reply, _ = _write(encoder, service, model, system, "\n\n".join(part for part in request if part), pictures, None, (seed + offset) % (2**32 - 1) or 1, tokens,
                          options.get("creativity", "normal"), thinking and count > 1, min(options.get("thinking_tokens", 1024), 256 + 128 * count))
        return reply
    try:
        # a plan made without seeing the given frames invents another person and place, and the video leaves the picture at once
        for name, which, rule in (("opening_frame", "first", "The first clip starts exactly there"), ("closing_frame", "last", "The last clip ends exactly there")):
            if (frame := pipe["artifacts"].get(name)) is not None:
                seen = " ".join(ask(FRAME, [], [frame[:1]], 0, 300).split())
                shared.append(f"The {which} frame of the video is a given picture: {seen} {rule}: its people, clothes, place, light and framing are these, and no others are invented in their place.")
        described = pipe["settings"].get("references", {}).get("descriptions", [])
        seen = _people(encoder, service, model, pipe["artifacts"].get("reference_images") or [], described, seed % (2**32 - 1) or 1)
        entries = {entry["index"]: entry for entry in described if entry.get("kind") == "image"}
        # the user's own description of a reference comes before what the writer sees in it
        looks = {entries[number]["name"]: entries[number].get("description", "").strip() or facts for number, facts in seen.items() if number in entries}
        request = [f"Clips: {count}, each about {lengths[0]:g} seconds, {sum(lengths):g} seconds in all.", *shared,
                   "How the people in the reference pictures look:\n" + "\n".join(f"{name}: {look}" for name, look in looks.items()) if looks else "",
                   "Video prompt:\n" + "\n".join(f"{number}. {line}" for number, line in enumerate(lines, 1)), rejected]
        cast = {}
        for row in ask(CAST, ["Video prompt:\n" + script], [], 17, 500).splitlines():
            name, _, words = row.strip(" -*").partition("|")
            # only what really stands in the prompt is the prompt's own word
            words = [word for word in (word.strip(" .\"") for word in words.split(",")) if word and word.lower() in script.lower()]
            if name.strip() and words:
                cast[name.strip(" *\"")] = ", ".join(words)
        if cast:
            request.insert(-1, "Who is in it, in the prompt's own words:\n" + "\n".join(f"{name}: {words}" for name, words in cast.items()))
        planned, wrong = None, ""
        for attempt in range(3):
            planned = outline(ask(OUTLINE, [*request, wrong], images, attempt, max(options.get("max_tokens", 4096), 1024 + 120 * count),
                                  str(options.get("thinking")).lower() in ("true", "on") and attempt == 0), lines, count) or planned
            backdrop = _BACKDROP.search(planned.get("place", "")) if planned and images else None
            if planned is None:
                wrong = f"Your last reply did not have exactly the clips CLIP 1 to CLIP {count}. Give every one of them, with its lines and shows."
            elif backdrop and not re.search(rf"(?i)\b{re.escape(backdrop.group(0))}", script) and attempt == 0:
                wrong = f'In your last reply PLACE had "{backdrop.group(0)}", which is the background of a reference picture. Use the place the prompt gives or one that fits it.'
            else:
                break
            if attempt < 2:
                say(f"asking the writer for the outline again: {'it did not give every clip' if planned is None else 'it took the place from a reference picture'}.")
        if planned is None:
            say("the writer gave no usable outline; the lines of the prompt are shared out evenly.", "warn")
            planned = even_split(lines, count)
        split = own_split(lines, count)
        if split:
            shares, planned["always"] = share_out(lines, *split)
        else:
            shares = balanced(lines, [clip["lines"] for clip in planned["clips"]], planned["always"])
        for clip, share in zip(planned["clips"], shares):
            if share != clip["lines"]:
                clip.update(lines=share, shows="")
        for name in ("characters", "place", "look"):
            planned[name] = _drop_clauses(without_views(planned.get(name, "")), _UNKNOWN)
        planned = with_looks(planned, looks, cast)
        always, clips = [lines[number - 1] for number in planned.pop("always")], planned.pop("clips")
        def headed():
            return "\n".join(f"{name.upper()}: {planned[name]}" for name in ("characters", "place", "look") if planned.get(name))
        story = headed()
        # several clips are drawn from these lines, so they are read against the prompt before anything is built on them; the prompt
        # of a single clip is checked against the user's words itself
        described = "\n".join([script, *(f"{name}: {words}" for name, words in cast.items()), *(f"{name} looks like this in the reference picture: {look}" for name, look in looks.items())])
        story, notes = reviewed(_write, encoder, service, model, described, story, seed + 53,
                                lambda fixed: bool(_HEADER.search(fixed)) and .6 < len(fixed.split()) / max(1, len(headed().split())) < 1.6, SHEET) if count > 1 else (story, [])
        if notes:
            # an editor that copies its notes under the sheet has them cut off
            story = story.split("# Editor's notes")[0]
            read = {name.lower(): text.strip() for name, text in _HEADER.findall(story)}
            planned = with_looks(dict(planned, **{name: read[name] for name in ("characters", "place", "look") if read.get(name)}), looks, cast)
            story = headed()
        owners = {number: [at for at, clip in enumerate(clips) if number in clip["lines"]] for number in range(1, len(lines) + 1)}
        # each clip is written out just before it renders, from how the clip before really ended: the plan holds the outline only
        parts, specs = [], []
        for index, (clip, seconds) in enumerate(zip(clips, lengths)):
            own = [lines[number - 1] for number in clip["lines"]]
            cut = index > 0 and clip["cut"] and any(_CUT_ASKED.search(line) for line in own)
            # a line several clips share is held against the last of them
            specs.append({"own": own, "exact": [lines[number - 1] for number in clip["lines"] if len(owners[number]) == 1]})
            parts.append({"text": clip["shows"] or " ".join(own), "seconds": seconds, "source": "idea", **({"new_scene": True} if cut else {})})
        cuts = [index > 0 and bool(part.get("new_scene")) for index, part in enumerate(parts)]
        listing = "\n".join(f"Clip {index} ({'CUT' if cut else 'goes straight on'}): " + (" ".join(spec["own"]) or part["text"]) for index, (spec, part, cut) in enumerate(zip(specs, parts, cuts), 1))
        states = None
        # one clip has no neighbours to agree with: its script settles its own start and end
        for attempt in range(2 if count > 1 else 0):
            states = states or states_of(_step_write(encoder, service, model, STATES, "\n\n".join([story, *shared, "Video prompt:\n" + script, "Clips:\n" + listing]), [],
                                                     (seed + 71 + attempt) % (2**32 - 1) or 1, 1024 + 160 * count, "low", "minimax_h3", _STATES, False), cuts)
        if states is None and count > 1:
            say("the writer gave no continuity for the clips; each goes on from the one before.", "warn")
        told = [clip["shows"] or " ".join(line for number in clip["lines"] if not _CAMERA.search(line := lines[number - 1])) for clip in clips]
    finally:
        encoder.release()
    planned["parts"] = parts
    heard = sorted({word.lower() for word in _AMBIENT_SOURCE.findall(script + " " + planned["place"])})
    planned["soundscape"] = _unheard(planned.get("soundscape", ""), heard)
    planned["drafting"] = {"story": story, "shared": shared, "always": always, "told": told, "states": states, "clips": specs, "script": script, "heard": heard}
    return planned


def _unheard(text, heard):
    """The text without the sound sources the prompt and its place never named."""
    invented = {word.lower() for word in _AMBIENT_SOURCE.findall(text)} - set(heard)
    return _drop_clauses(text, re.compile(r"(?i)\b(?:" + "|".join(map(re.escape, sorted(invented))) + r")\b")) if invented else text


def draft(pipe, part, index, before, writer_model, seed):
    """One clip of the plan written out just before it renders, from the outline and from how the clip before really ended; the part with it.
    `before` holds how the clip before ended ("ends": as seen on its frames, else as planned) and the prompt it was filmed from ("filmed")."""
    drafting = pipe["settings"]["parts"]["drafting"]
    spec, told, count, seconds = drafting["clips"][index], drafting["told"], len(drafting["clips"]), part["seconds"]
    own, exact, always, cut = spec["own"], spec["exact"], drafting["always"], bool(part.get("new_scene"))
    state = (drafting.get("states") or [None] * count)[index]
    opening, filmed = ("", "") if cut else (before.get("ends", ""), before.get("filmed", ""))
    request = [drafting["story"], *drafting["shared"],
               f"This is clip {index + 1} of {count}, about {seconds:g} seconds long. " + ("It is the last clip." if index + 1 == count else "The video goes on after it."),
               "Already filmed in the clips before:\n" + "\n".join(f"- {told[at]}" for at in range(index)) if index else "",
               f"Filmed later, in the next clip: {told[index + 1]}" if index + 1 < count else "",
               "The clip opens on a cut." if cut else f"The clip goes straight on from this last instant of the clip before. Repeat it as your start line:\n{opening}" if opening else "",
               f"How things stand when it starts:\n{state['start']}" if state and not opening else "",
               f"Its last instant, which the action has to bring about step by step:\n{state['end']}" if state else "",
               _CUMSHOT_NOTE.strip() if any(_CUMSHOT.search(line) for line in own) else "",
               "Holds in every clip:\n" + "\n".join(f"- {line}" for line in always) if always else "",
               "The user's lines for this clip:\n" + "\n".join(f"- {line}" for line in own) if own else "",
               f"This clip's share of them: {part['text']}"]
    model, options, service = _writer(pipe, writer_model), pipe["settings"].get("writer_options", {}), _services()
    encoder = open_writer()
    best, wrong = None, ""
    try:
        # the prompt of a single clip is checked against the user's words itself
        checks = options.get("checks", True) and count > 1
        # the prompt written from this draft is checked again, so one correction is enough: a third version seldom had fewer faults
        for attempt in range(2):
            reply, _ = _write(encoder, service, model, CLIP, "\n\n".join(line for line in [*request, wrong] if line), [], None, (seed + 101 * (index + 1) + attempt) % (2**32 - 1) or 1,
                              1200, options.get("creativity", "normal"))
            fields = {name.lower(): text.strip() for name, text in _FIELD.findall(reply) if name.lower() not in ("lines", "shows")}
            if fields.get("camera"):
                fields["camera"] = without_denials(fields["camera"])
            if opening:
                # the clip opens on the last frame of the one before: what stands only in its own start line is never used
                fields["start"] = opening
            faults = clip_faults(fields, exact, seconds)
            if fields.get("action"):
                faults += [f'said before, find other words: "{run}"' for run in repeated(fields["action"], filmed)]
                if checks:
                    faults += drift(_step_write(encoder, service, model, CHECK, "\n\n".join(filter(None, [
                        drafting["story"], "# First instant\n" + (opening or (state or {}).get("start") or fields.get("start", "")), "# Planned end\n" + state["end"] if state else "",
                        "# The user's lines\n" + "\n".join(f"{number}. {line}" for number, line in enumerate(own, 1)) if own else f"# What the clip shows\n{part['text']}",
                        "# Script\n## Action\n" + fields["action"] + "\n## Last instant\n" + fields.get("end", "")])), [], (seed + 211 * (index + 1) + attempt) % (2**32 - 1) or 1, 1500, "low", "minimax_h3", _VERDICT, False), own)
            if fields.get("action") and (best is None or len(faults) < len(best[1])):
                best = fields, faults
            if fields.get("action") and not faults:
                break
            if attempt == 0:
                say(f"asking the writer for clip {index + 1} again: {len(faults)} fault{'s' if len(faults) != 1 else ''}.")
            # shown its last version, a small writer hands it back unchanged
            wrong = "Faults of your last version, put them right: " + "; ".join(faults) + "."
    finally:
        encoder.release()
    fields = best[0] if best else {"action": " ".join(own) or part["text"]}
    # a spoken line the writer lost every time still reaches the clip, in the user's words
    drafted = clip_part(fields, opening, seconds, cut)
    # the writer of the final prompt reads the clip in the plan's words; the user's own words for it go along and decide, so nothing of them is retold away
    if own:
        drafted["text"] += "\nThe user's own words for this clip, which decide what it shows and how: " + " ".join(own)
    if drafted.get("sound"):
        drafted["sound"] = _unheard(drafted["sound"], drafting["heard"])
    return {**part, **drafted, "ends": fields.get("end", "")}


# the last plans by what they were made from: a run with the same seed and the same words keeps its plan, approved or corrected
_made = {}


def plan(node_id, pipe, auto, assets, seed, writer_model, progress_text=True):
    """The plan of the whole video, made from the seed and approved on the page when it is asked to be."""
    settings = pipe.get("settings", {})
    made_from = h3_runs.digest([seed, {name: auto.get(name) for name in ("script", "seconds", "slice", "ask_plan", "chat_check")}, assets,
                                {name: settings.get(name) for name in ("parts", "prompt", "loras", "references", "writer_llm", "writer_options")},
                                pipe["artifacts"].get("reference_images"), pipe["artifacts"].get("active_loras"),
                                pipe["artifacts"].get("opening_frame"), pipe["artifacts"].get("closing_frame")])
    if made_from not in _made:
        approved = _planned(node_id, pipe, auto, assets, seed, writer_model, progress_text)
        while len(_made) >= 16:
            del _made[next(iter(_made))]
        _made[made_from] = approved
    return _made[made_from]


def _planned(node_id, pipe, auto, assets, seed, writer_model, progress_text):
    lengths = clip_lengths(float(auto.get("seconds", 60)), float(auto.get("slice", 8)))
    open_page = node_id is not None and h3_runs.watched()
    asks, checks = auto.get("ask_plan", False) and open_page, auto.get("chat_check", False) and open_page
    sent_back = 0
    seed, rejected = seed % (2**32 - 1), ""
    while True:
        if node_id is not None and progress_text:
            PromptServer.instance.send_progress_text(f"Planning {len(lengths)} parts", node_id)
        planned = write(pipe, auto, lengths, assets, seed, rejected, writer_model)
        # what each clip is written from later stays on the run, not on the page or in the check
        drafting = planned.pop("drafting", None)
        if not asks and not checks:
            return dict(planned, drafting=drafting)
        reply = h3_runs.ask(node_id, {"stage": "plan", "ask_user": asks, **planned, **({"check": {"idea": auto["script"], "loras": lora_facts(pipe), "rewrites": h3_runs.CHAT_REWRITES - sent_back}} if checks else {})},
                            None if asks else {"action": "approve", "plan": planned})
        if reply["action"] == "approve":
            return dict(reply["plan"], drafting=drafting)
        if reply["action"] != "rewrite":
            raise comfy.model_management.InterruptProcessingException()
        sent_back += reply.get("by") == "chat"
        seed = random.getrandbits(31)
        shown = "\n".join(f"{name.upper()}: {planned[name]}" for name in ("about", "characters", "place", "look") if planned.get(name))
        clips = "\n".join(f"CLIP {number}:\n{part['text']}" for number, part in enumerate(planned["parts"], 1))
        rejected = h3_runs.criticism("plan", f"{shown}\n{clips}", reply.get("change", ""))

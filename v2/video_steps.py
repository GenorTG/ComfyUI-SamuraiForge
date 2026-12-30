"""A video clip planned in steps before it is written.

A small writer given the whole template at once keeps the rules it can quote and drops what it would
have to work out: what happens first, how long it takes, where the camera is while it does. Here it settles the start and
end pictures, the subject, the camera, the action beat by beat and the place, each as a JSON reply that code only checks for
form. The H3 template then writes the clip from those notes, so every mode keeps its own sections.
"""

import json
import re

from . import agentic_writer as agentic

_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}

def _filled(found, names):
    return next((f'"{name}" is empty' for name in names if not isinstance(found.get(name), str) or not found[name].strip()), "")


def _subject_problem(found):
    if not isinstance(found["people"], list) or not isinstance(found["things"], list):
        return "people and things are lists"
    if not all(isinstance(person, dict) and str(person.get("label", "")).strip() and isinstance(person.get("facts"), list) for person in found["people"]):
        return 'every person has a "label" and a list of "facts"'
    return _filled(found, ("main",))


SYSTEM = """You plan one short video clip for a video model, one step at a time, before its prompt is written. Every turn asks for one step.
Answer with only the JSON object that step asks for, on one line, and nothing else: no heading, no comment, no thinking aloud.
Plan only what the request asks for: every fact of it, and nothing it does not have beyond what the clip needs to be whole. Write plainly, in present tense."""

ENDS = """Step: the given pictures. {which}
Reply as {{"starts": "", "ends": ""}}
- starts: what the first frame shows: each person or thing, their place in the frame, their pose, the shot size and the light. "" when no picture is the first frame.
- ends: the same for the last frame. "" when no picture is the last frame."""

WHICH = {"i2va": "The picture is the clip's first frame.", "l2va": "The picture is the clip's last frame.",
         "fl2va": "The first picture is the clip's first frame and the second picture its last frame."}

SUBJECT = """Step: the subject. Who and what the clip is of.
Reply as {"main": "", "people": [{"label": "", "facts": []}], "things": []}
- main: the one subject the clip follows, in a few words.
- people: one entry per person, none when there is no one. label: the name the request or the reference list gives, else a short label that tells them apart (the woman, the taller man).
  facts: every lasting fact given about that person: age, build, hair, face, what they wear, what they hold. Nothing they do.
- things: every animal, object, vehicle or lettering the request names, with where it is."""

CAMERA = """Step: the camera, for a {orientation} frame.
Reply as {{"shot": "", "side": "", "height": "", "move": "", "layout": ""}}
- shot: how much is in frame at the start: close-up, waist up, full body, or wide with the place around. The whole action has to fit in it.
- side and height: where the camera is around the main subject, so the direction of the action crosses the frame and nothing hides it.
- move: the one camera move of the clip with its direction and speed (slow push in, pans left with her, handheld, following behind), or "holds still". One move is enough for a few seconds.
- layout: where the subject is in the frame and which side the action goes to.
Take the request's camera when it gives one; a clip with a first picture starts from that picture's camera; a clip that goes on from the one before keeps its camera."""

ACTION = """Step: the action, as {count} that fill {seconds:g} seconds.
Reply as {{"beats": [{{"who": "", "does": "", "motion": "", "says": ""}}], "last": ""}}
- beats: in the order they happen, each following from the one before. Every action of the request has its beat, in its order; none is left out and no new event is added.
  who: the person or thing that moves. does: the action, as it is seen. motion: which part moves, from where to where, how fast, and what it does to what it touches (weight, cloth, hair, dust, water).
  says: the words this person speaks in this beat, exactly as the request quotes them, else "".
- last: how the last frame looks: where everyone is and what is still moving.{ends}"""

SCENE = """Step: the place and the light.
Reply as {"place": "", "light": "", "moving": ""}
- place: where it happens, as the request or the first picture gives it, else the plainest place that fits, with at most two things near the subject.
- light: where it comes from, its colour, how it falls on the subject.
- moving: what moves in the place by itself (leaves, traffic, water), else "nothing"."""

SCHEMAS = {
    "ends": {"type": "object", "properties": {name: _TEXT for name in ("starts", "ends")}},
    "subject": {"type": "object", "properties": {"main": _TEXT, "people": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {"label": _TEXT, "facts": _TEXTS}}},
                                                 "things": _TEXTS}},
    "camera": {"type": "object", "properties": {name: _TEXT for name in ("shot", "side", "height", "move", "layout")}},
    "action": {"type": "object", "properties": {"beats": {"type": "array", "minItems": 1, "maxItems": 8, "items": {"type": "object", "properties": {
        name: _TEXT for name in ("who", "does", "motion", "says")}}}, "last": _TEXT}},
    "scene": {"type": "object", "properties": {name: _TEXT for name in ("place", "light", "moving")}},
}


def _plain(text):
    return " ".join(re.findall(r"\w+", str(text).lower()))


def beat_count(seconds):
    """How many beats fit: about one for every two seconds."""
    most = max(2, min(8, round(seconds / 2)))
    return "1 or 2 beats" if most == 2 else f"2 to {most} beats"


def _action_problem(found, speech):
    beats = found["beats"]
    if not isinstance(beats, list) or not beats or not all(isinstance(beat, dict) for beat in beats):
        return "beats is a list of objects"
    for number, beat in enumerate(beats, 1):
        wrong = _filled(beat, ("who", "does", "motion"))
        if wrong:
            return f"beat {number}: {wrong}"
    said = _plain(" ".join(str(beat.get("says", "")) for beat in beats))
    missing = [line for line in speech if _plain(line) not in said]
    if missing:
        return "no beat says these lines of the request: " + "; ".join(f'"{line}"' for line in missing)
    return _filled(found, ("last",))


def plan(ask, request, mode, orientation, seconds, speech, references, pictures, explicit=False):
    """The notes of one clip as text for the writer that writes its prompt, and the notes themselves.
    `ask(system, user, pictures, max_tokens, retry, schema=None, think=False)` is one writer call; `references` is what is known of the reference material, as text;
    `pictures` are the first and last frames of the modes that have them. An `explicit` clip is planned from the lorebook entries it needs. Raises ValueError when a step stays unusable."""
    notes, reference = {}, ""
    speech = [line.strip(' "\u201c\u201d') for line in speech]

    def step(name, question, fields, problem, shown=()):
        user = (f"# Request\n{request}\n\n" + (f"# Reference material\n{references}\n\n" if references else "") + (f"# Position reference\n{reference}\n\n" if reference else "")
                + "".join(f"# {key}\n{json.dumps(value, ensure_ascii=False)}\n\n" for key, value in notes.items()) + f"# Step\n{question}")
        for attempt in range(3):
            found = agentic._json(ask(SYSTEM, user, list(shown), 700, attempt, SCHEMAS.get(name) or agentic.SCHEMAS[name],
                                      # what happens in which order takes thought; the rest is read off the request
                                      think=name == "action"), fields)
            wrong = "the reply is not one JSON object with " + ", ".join(fields) if found is None else problem(found)
            if not wrong:
                notes[name] = found
                return
            user += f"\n\nYour last reply could not be used: {wrong}. Answer this step again."
        raise ValueError(f"the {name} step: {wrong}")

    if explicit:
        step("reference", agentic.PICK + agentic.INDEX, ("entries", "eyes"), lambda found: agentic.pick_problem(found, request))
        picked, eyes = agentic.picked_entries(notes.pop("reference"), request)
        reference = agentic.reference_text(picked, orientation, eyes) + (f"\nThe camera is {eyes}'s eyes." if eyes else "")
    if mode in WHICH and pictures:
        needed = {"i2va": ("starts",), "l2va": ("ends",), "fl2va": ("starts", "ends")}[mode]
        step("ends", ENDS.format(which=WHICH[mode]), ("starts", "ends"), lambda found: _filled(found, needed), pictures)
    step("subject", SUBJECT + (agentic.NAKED if explicit else ""), ("main", "people", "things"), _subject_problem)
    step("camera", CAMERA.format(orientation=orientation), ("shot", "side", "height", "move", "layout"), lambda found: _filled(found, ("shot", "side", "height", "move", "layout")))
    ends = " It is the given last picture, so the beats have to lead there." if notes.get("ends", {}).get("ends", "").strip() else ""
    step("action", ACTION.format(count=beat_count(seconds), seconds=seconds, ends=ends), ("beats", "last"), lambda found: _action_problem(found, speech))
    # only the request's own lines are spoken
    for beat in notes["action"]["beats"]:
        said = _plain(beat.get("says", ""))
        beat["says"] = " ".join(line for line in speech if _plain(line) and _plain(line) in said)
    step("scene", SCENE, ("place", "light", "moving"), lambda found: _filled(found, ("place", "light")))
    return written(notes, orientation, seconds) + (f"\nPosition reference: {reference}" if reference else ""), notes


def written(notes, orientation, seconds):
    """The notes as the lines the prompt writer reads."""
    lines = []
    ends = notes.get("ends", {})
    if ends.get("starts", "").strip():
        lines.append(f"The clip starts on the given picture: {ends['starts']}")
    found = notes["subject"]
    lines.append(f"Main subject: {found['main']}")
    lines += [f"{person['label']}: " + "; ".join(map(str, person["facts"])) for person in found["people"] if person["facts"]]
    if found["things"]:
        lines.append("Things: " + "; ".join(map(str, found["things"])))
    camera = notes["camera"]
    lines.append(f"Camera: {camera['shot']}, from {camera['side']}, {camera['height']}; move: {camera['move']}. In the {orientation} frame: {camera['layout']}.")
    lines.append(f"What happens in the {seconds:g} seconds, in this order:")
    speakers = {}
    for number, beat in enumerate(notes["action"]["beats"], 1):
        # a line handed over in quotes comes back in quotes, which the video model does not voice
        lines.append(f"{number}. {beat['who']}: {beat['does']}. {beat['motion']}" + (
            f" Speaks this line, written exactly as (S{speakers.setdefault(str(beat['who']).lower(), len(speakers) + 1)}) <d>{beat['says']}</d> with the voice described just before it." if beat["says"] else ""))
    lines.append(f"Last frame: {notes['action']['last']}")
    scene = notes["scene"]
    lines.append(f"Place: {scene['place']}. Light: {scene['light']}. Moving by itself: {scene['moving'] or 'nothing'}.")
    return "# The plan, settled step by step\nWrite the clip in the form and with the sections your instructions give, as flowing sentences, never as a list, with every beat of this plan in its order. " \
           "Where the plan and the request differ, the request wins.\n" + "\n".join(lines)

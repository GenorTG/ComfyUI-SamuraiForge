"""An H3 sex clip written in steps instead of in one go.

A small writer that gets every rule at once copies the rules it can quote and drops the geometry it would have to work out:
hands on thighs while on all fours, a shaft that shows more as she sinks. Here the writer settles the pose, then the motion,
then the beats, each as one JSON reply that code only checks for form, and then writes the paragraph part by part with those
notes in front of it. Code joins the parts into the one [Shot 1] paragraph H3 reads best.
"""

import json
import re
from pathlib import Path

# positions, acts and camera setups to reason from; the writer picks the entries a request needs from their summaries
LOREBOOK = {entry["name"]: entry for entry in json.loads((Path(__file__).parent.parent / "presets" / "sex_lorebook.json").read_text(encoding="utf-8"))["entries"]}

SYSTEM = """You plan and write one explicit sex clip for a video model, one step at a time. Every turn asks for one step.
Answer with only the JSON object that step asks for, on one line, and nothing else: no heading, no comment, no thinking aloud.
Write plainly and physically, in present tense, with the words of everyday speech."""

PROSE = """You write one explicit sex clip for a video model, one part at a time, from the notes you made for it. Every turn asks for one part.
Reply with only the sentences of that part: no heading, no label, no comment. Never quote speech: the spoken lines are added for you. Write plainly and physically, in present tense, with the words of everyday speech.
Write only what the camera sees: the outside of the bodies. Describe skin only by its tone and how the light falls on it."""

# a fact of the clip the writer reads before every part: light on skin otherwise turns into sweat in a small writer's hands
SKIN = "# Skin\nEveryone's skin is dry and matte from the first frame to the last; light only warms it and shapes it.\n\n"

WORDS = ("Words for the body, the ones the video model knows: penis, the head of his penis, shaft, balls, pussy, pussy lips, clit, ass, butt, "
         "breasts, nipples, hips, thighs, mouth, lips, tongue. Use these for every mention, one word for one thing: \"his head\" is only ever the head on his shoulders.")

PICK = """Step 1 of 5, the reference. Below is a list of positions, acts and camera setups. Pick every entry this clip needs: its position, its act, and its camera when the request names one (a point of view, a side view).
A "from his eyes" or "pov" entry only when the request asks for a certain person's point of view (Marco's POV, from her eyes, male POV); otherwise the plain entry.
Reply as {"entries": [], "eyes": ""}: entries are the numbers of one to four entries; an act or pose the list does not have gets the nearest entries, which you adapt.
eyes is the name of the person whose point of view the request asks for, else "".
"""

# a request asks for someone's point of view only by naming whose: "Marco's POV", "POV of Lena", "from his eyes", "male POV".
# A bare "POV" or "point of view" names no one, and the clip is filmed from outside.
_VIEW = r"(?:pov|point[- ]of[- ]view|perspective)"
POV = re.compile(rf"\b(?P<name>[\w-]+)'s (?:own )?{_VIEW}|\b(?:from|through) (?P<eyes>[\w-]+)'s (?:own )?eyes|\b{_VIEW} (?:of|from) (?P<after>[\w-]+)\b"
                 rf"|\b(?:his|her|male|female|man's|woman's|guy's|girl's) (?:own )?{_VIEW}|\b(?:from|through) (?:his|her) (?:own )?eyes", re.I)


def _asked_eyes(request, eyes):
    """Whether the request asks for this person's point of view: named for it, or a his/her/male/female view of someone it names."""
    for found in POV.finditer(request):
        named = found.group("name") or found.group("eyes") or found.group("after")
        if named and named.lower() not in ("his", "her", "their", "man", "woman", "guy", "girl"):
            if named.lower() == eyes.lower():
                return True
        elif re.search(rf"\b{re.escape(eyes)}\b", request, re.I):
            return True
    return False

OPENINGS = {"photo": "Live-action, cinematic", "anime": "2D-animated, anime", "3d": "3D CG", "painting": "Painted"}

POSE = """Step 2 of 5, the pose. Work out where every body is before anything is written.
Reply as {"camera": {"shot": "", "height": "", "side": "", "moves": ""}, "people": [{"name": "", "weight_on": [], "hands": "", "legs": "", "facing": ""}], "seen": ""}
- shot: how much of the bodies is in frame. height and side: where the camera is on a sphere around the bodies, so the contact and the line of each move are in view.
  side is any way round them (in front, behind, either side, a three-quarter angle, between the legs, at the head); height is any height (on the bed looking up,
  level, above, straight down). Take the request's camera when it gives one; a clip that goes on from the one before keeps the camera where that one left it;
  else the reference's camera.
  When the camera is someone's eyes, it is where their eyes are and looks where they look.
  moves: "still" unless the request or the reference moves the camera, then that move; a camera that is someone's eyes moves as their body moves it.
- one entry per person in the request. weight_on: the parts that carry their weight, from "back", "front", "side", "butt", "knees", "feet", "hands", "forearms".
  Hands or forearms that carry weight are on the bed or floor. hands: exactly where each hand is. legs: where the legs are. facing: which way the face and chest point. Every limb has one place, possible in this position.
- seen: what of the bodies and of the contact between them (penis, mouth, hand, tongue) is in the frame and where, top to bottom, as one phrase in lower case."""

MOTION = """Step 3 of 5, the motion. Work out the one movement the clip repeats.
Reply as {"mover": "", "part": "", "direction": "", "strike": "", "pace_start": 0, "pace_end": 0, "out": "", "answer": []}
- mover: who drives the strokes. part: the body part that moves (his hips, her hips, her head, his hand). direction: its line of travel, in this position's terms.
- strike: what meets what on the outside of the bodies at the deep end of a stroke (his pelvis on her butt or thighs, her lips at the base of his penis), and the sound it makes.
- pace_start and pace_end: strokes per second as numbers, the same twice when the pace holds.
- out: what shows at the shallow end of a stroke, so the move reads (how much of the penis, fingers or toy, with the head staying in; a tongue or lips lifting off).
- answer: two to four things the other body, and the camera when it is someone's eyes, do on every stroke."""

BEATS = """Step 4 of 5, the beats. Put what the request wants to happen in this clip in order, while the motion of step 3 runs under all of it.
Reply as {"beats": [{"what": "", "speaker": "", "line": ""}], "last": ""}
- two to five beats, each one short sentence of what changes: a look, a grip, a moan, a change of pace. Add no event the request does not have.
- a beat where someone speaks names the speaker and gives the line word for word as the request has it; every other beat leaves both empty.
- last: the very last instant of the clip, with the act still under way unless the request ends it."""

PARTS = (("camera", 'Write the camera from step 2: how much is in frame, from which side and height it looks at the bodies, and whether it holds still or moves and how. '
                    'It follows the words "{opening}," so start in lower case.', 30),
         ("place", "Write the place and the light: where they are, the one or two things around them, where the light comes from and how it falls on the bodies.", 30),
         ("people", "Write each person in one sentence: who they are and what they look like as the request gives it, then their pose from step 2 (what carries their weight, hands, legs, facing). "
                    "Naked people wear nothing and no garment is named. The contact and the motion come in later parts.{eyes}", 50),
         ("contact", "Write the contact as the camera sees it from outside: where the bodies meet (his penis, a mouth, a hand, a tongue), how much of it shows, "
                     "and what closes around it (her pussy lips, her lips, her fingers), in the words above.", 30),
         ("action", "Write the action: the motion of step 3 with its direction, strike and pace in strokes per second, then each beat of step 4 in order, "
                    "with the motion still running under every beat. Gasps and moans are described, never written as words.", 130),
         ("last", "Write the last instant from step 4: where every body is, still in the motion.", 30))

SPEECH = ' Put this in the sentence of the beat where it is said, exactly as written, with the voice of the speaker described just before it: {lines}.'


_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT, "minItems": 1, "maxItems": 4}
# the shape of each planning reply: a local writer is held to it while it writes, an API writer reads it from the step's wording
SCHEMAS = {
    "reference": {"type": "object", "properties": {"entries": {"type": "array", "items": {"type": "integer"}, "minItems": 1, "maxItems": 4}, "eyes": _TEXT}},
    "pose": {"type": "object", "properties": {
        "camera": {"type": "object", "properties": {name: _TEXT for name in ("shot", "height", "side", "moves")}},
        "people": {"type": "array", "minItems": 1, "maxItems": 6, "items": {"type": "object", "properties": {
            "name": _TEXT, "weight_on": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string", "enum": ["back", "front", "side", "butt", "knees", "feet", "hands", "forearms"]}},
            "hands": _TEXT, "legs": _TEXT, "facing": _TEXT}}},
        "seen": _TEXT}},
    "motion": {"type": "object", "properties": {"mover": _TEXT, "part": _TEXT, "direction": _TEXT, "strike": _TEXT,
                                                "pace_start": {"type": "number"}, "pace_end": {"type": "number"}, "out": _TEXT, "answer": _TEXTS}},
    "beats": {"type": "object", "properties": {
        "beats": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "object", "properties": {"what": _TEXT, "speaker": _TEXT, "line": _TEXT}}},
        "last": _TEXT}},
}


def _json(reply, fields):
    """The reply's object with these fields, or None. A cleaned reply can lose a closing brace on a line of its own."""
    start = reply.find("{")
    if start < 0:
        return None
    body = reply[start:].rstrip()
    for tail in ("", "}", "]}", "}]}", "\"}]}"):
        try:
            found = json.JSONDecoder().raw_decode(body + tail)[0]
        except ValueError:
            continue
        return found if isinstance(found, dict) and all(name in found for name in fields) else None
    return None


WEIGHT = {"back", "front", "side", "butt", "knees", "feet", "hands", "forearms"}


def _pose_problem(pose):
    camera, people = pose["camera"], pose["people"]
    if not isinstance(camera, dict) or not all(isinstance(camera.get(name), str) and camera[name].strip() for name in ("shot", "height", "side", "moves")):
        return 'camera needs "shot", "height", "side" and "moves", each filled in'
    if not isinstance(people, list) or not people:
        return "people needs one entry for each person in the request"
    for person in people:
        # a list of places reads as well as a sentence
        person.update({name: "; ".join(map(str, value)) for name, value in person.items() if name != "weight_on" and isinstance(value, list)} if isinstance(person, dict) else {})
    if not all(isinstance(person, dict) and all(isinstance(person.get(name), str) and person[name].strip() for name in ("name", "hands", "legs", "facing")) for person in people):
        return 'every person needs "name", "hands", "legs" and "facing", each filled in'
    for person in people:
        weight = person.get("weight_on")
        weight = person["weight_on"] = [weight] if isinstance(weight, str) else weight
        if not isinstance(weight, list) or not weight or not set(weight) <= WEIGHT:
            return f'{person["name"]}: weight_on lists parts from {sorted(WEIGHT)}'
    return ""


def _motion_problem(motion):
    for name in ("mover", "part", "direction", "strike", "out"):
        if not isinstance(motion[name], str) or not motion[name].strip():
            return f'"{name}" is empty'
    if not all(isinstance(motion[name], (int, float)) and .3 <= motion[name] <= 5 for name in ("pace_start", "pace_end")):
        return "pace_start and pace_end are numbers of strokes per second, between 0.3 and 5"
    if not isinstance(motion["answer"], list) or not motion["answer"]:
        return "answer lists what the other body does on every stroke"
    return ""


def _beats_problem(beats, speech):
    found = beats["beats"]
    if not isinstance(found, list) or not 1 <= len(found) <= 5 or not all(isinstance(beat, dict) and str(beat.get("what", "")).strip() for beat in found):
        return 'beats is a list of two to five {"what", "speaker", "line"} objects'
    said = " ".join(str(beat.get("line", "")) for beat in found)
    missing = [line for line in speech if line not in said]
    if missing:
        return "these lines are not given word for word: " + "; ".join(missing)
    if not str(beats["last"]).strip():
        return '"last" is empty'
    return ""


def _part_problem(text, cap, needed):
    if not text.strip():
        return "the text is empty"
    if len(text.split()) > cap * 1.3:
        return f"it is {len(text.split())} words; write it again in at most {cap}"
    missing = [piece for piece in needed if piece not in text]
    if missing:
        return "these are missing, exactly as written: " + ", ".join(missing)
    return ""


NAMES = list(LOREBOOK)
INDEX = "\n".join(f"{number}. {name}: {LOREBOOK[name]['summary']}" for number, name in enumerate(NAMES, 1))


def pick_problem(found, request):
    """What is wrong with a reply to the PICK step; it is mended in place where the meaning is plain."""
    # one number, a number as text or an entry's exact name all mean that entry
    entries = found["entries"] = [NAMES.index(item) + 1 if item in NAMES else int(item) if isinstance(item, str) and item.strip().isdigit() else item
                                  for item in (found["entries"] if isinstance(found["entries"], list) else [found["entries"]])]
    if not 1 <= len(entries) <= 4 or not all(isinstance(number, int) and 1 <= number <= len(NAMES) for number in entries):
        return "entries lists the numbers of one to four entries"
    # no point of view unless the request names whose it is: a point of view entry picked without one is dropped
    eyes = str(found["eyes"] or "").strip()
    if not eyes or not _asked_eyes(request, eyes):
        found["eyes"] = ""
        found["entries"] = [number for number in entries if not LOREBOOK[NAMES[number - 1]].get("pov")] or entries
        if all(LOREBOOK[NAMES[number - 1]].get("pov") for number in found["entries"]):
            return "a point of view entry is picked, but the request asks for no one's point of view: pick the plain entry"
    return ""


def picked_entries(found, request):
    """The entry names a checked PICK reply chose, and whose eyes the camera is, spelled as the request spells it."""
    eyes = str(found["eyes"] or "").strip()
    spelled = re.search(re.escape(eyes), request, re.I) if eyes else None
    return [NAMES[number - 1] for number in found["entries"]], spelled.group(0) if spelled else eyes


def reference_text(picked, orientation, eyes):
    """The picked entries in full, each with its camera for this frame unless the camera is someone's eyes."""
    # square frames take the wide camera
    frame = "portrait" if orientation == "portrait" else "landscape"
    return "\n".join(f"{name}: {LOREBOOK[name]['detail']}" + (f" Its camera for this {frame} frame: {LOREBOOK[name]['camera'][frame]}." if "camera" in LOREBOOK[name] and not eyes else "")
                      for name in picked)


def write(ask, request, look, orientation, speech, seconds, pictures):
    """The integrated_multimodal_description of one sex clip, and the notes it was written from.
    `ask(system, user, pictures, max_tokens, temperature, schema=None)` is one writer call; with a schema the reply is JSON of that shape. Raises ValueError when a step stays unusable."""
    notes, reference = {}, ""

    def step(name, question, fields, problem, temperature, shown=()):
        user = (f"# Request\n{request}\n\n" + (f"# Reference\n{reference}\n\n" if reference else "") + "".join(f"# {key}\n{json.dumps(value, ensure_ascii=False)}\n\n" for key, value in notes.items())
                + f"# Step\n{question}")
        for attempt in range(3):
            found = _json(ask(SYSTEM, user, list(shown), 700, temperature + .2 * attempt, SCHEMAS[name]), fields)
            wrong = "the reply is not one JSON object with " + ", ".join(fields) if found is None else problem(found)
            if not wrong:
                notes[name] = found
                return
            user += f"\n\nYour last reply could not be used: {wrong}. Answer this step again."
        raise ValueError(f"the {name} step: {wrong}")

    step("reference", PICK + INDEX, ("entries", "eyes"), lambda found: pick_problem(found, request), .2)
    picked, eyes = picked_entries(notes.pop("reference"), request)
    reference = reference_text(picked, orientation, eyes)
    if eyes:
        # the pose and the motion are worked out knowing whose eyes the camera is
        reference += f"\nThe camera is {eyes}'s eyes."
    step("pose", POSE, ("camera", "people", "seen"), _pose_problem, .3, pictures)
    step("motion", MOTION, ("mover", "part", "direction", "strike", "pace_start", "pace_end", "out", "answer"), _motion_problem, .3)
    step("beats", BEATS, ("beats", "last"), lambda found: _beats_problem(found, speech), .4)

    speakers = {person["name"].lower(): number for number, person in enumerate(notes["pose"]["people"], 1)}
    # only the request's own lines are spoken: a line the beats made up stays out
    spoken = [f'(S{speakers.get(str(beat.get("speaker", "")).lower(), 1)}) <d>{beat["line"]}</d>' for beat in notes["beats"]["beats"] if str(beat.get("line", "")).strip() in speech]
    scale = 1.4 if seconds > 6 else 1.0
    people = len(notes["pose"]["people"])
    opening, written = OPENINGS.get(look, OPENINGS["photo"]), []
    if eyes:
        # whose eyes and how they move the camera are facts of the notes: written out here, so no part can call the camera still
        mover = eyes.lower() in str(notes["motion"]["mover"]).lower()
        opening += f", {eyes}'s point of view, the camera rocking forward and back with each of {eyes}'s strokes" if mover else f", {eyes}'s point of view"
    for name, question, cap in PARTS:
        if name == "camera" and eyes:
            # from someone's eyes the camera is fixed by the notes: whose eyes, how they move it, and what is in frame
            written.append(f"framing {str(notes['pose']['seen']).strip().rstrip('.')}.")
            continue
        cap = int((25 * people if name == "people" else cap) * scale) + (8 * len(spoken) if name == "action" else 0)
        needed = spoken if name == "action" else ()
        user = (f"# Request\n{request}\n\n# Reference\n{reference}\n\n" + "".join(f"# {key}\n{json.dumps(value, ensure_ascii=False)}\n\n" for key, value in notes.items())
                + (f"# Written so far\n{' '.join(written)}\n\n" if written else "") + SKIN + WORDS + "\n\n# Step 5 of 5, part by part\n"
                + question.format(opening=opening, eyes=f" The camera is {eyes}'s eyes: {eyes} gets no face, hair or looks, only the parts of {eyes} that {eyes} sees, such as hands, forearms, belly and thighs." if eyes else "") + (SPEECH.format(lines="; ".join(needed)) if needed else "")
                + f" Reply with only the sentences, no JSON and no heading: at most {cap} words, one paragraph, adding to what is written so far without repeating it.")
        replies = []
        for attempt in range(2):
            text = re.sub(r"\s+", " ", ask(PROSE, user, [], 120 + 4 * cap, .7 + .1 * attempt)).strip().strip('"')
            # the opening words are added by code; a writer that repeats them would have them twice
            text = re.sub(rf"(?i)^{re.escape(opening)},?\s*", "", text)
            if name == "camera":
                # it goes on the opening's sentence
                text = re.sub(r"^[\s.,;:]+", "", text)
                text = text[:1].lower() + text[1:]
            wrong = _part_problem(text, cap, needed)
            if not wrong:
                break
            # a reply that is only too long is kept in case the next one is longer still: length is quality, a missing spoken line is not
            if _part_problem(text, 10**6, needed) == "":
                replies.append(text)
            user += f"\n\nYour last reply could not be used: {wrong}."
        else:
            if not replies:
                raise ValueError(f"the {name} part: {wrong}")
            text = min(replies, key=lambda reply: len(reply.split()))
        # a sentence the writer already wrote, word for word, is said once; one quoting words the request does not have would be voiced, so it goes
        said = {sentence.lower() for part in written for sentence in re.split(r"(?<=[.!?])\s+", part)}
        text = " ".join(sentence for sentence in re.split(r"(?<=[.!?])\s+|(?<=[.!?][\"”])\s+", text) if sentence.lower() not in said
                        and all(quoted.strip(" ,.!?") in " ".join(speech) for quoted in re.findall(r'["“]([^"”]+)["”]', sentence)))
        if text:
            written.append(text if text[-1] in ".!?\"" else text + ".")
    text = f"[Shot 1] {opening}, " + " ".join(written)
    # a name the writer lowercased is written as the request spells it
    for person in notes["pose"]["people"]:
        spelled = re.search(rf"\b{re.escape(person['name'])}\b", request, re.I)
        text = re.sub(rf"\b{re.escape(person['name'])}\b", spelled.group(0), text, flags=re.I) if spelled else text
    return "integrated_multimodal_description:\n" + text, dict(notes, reference=picked)

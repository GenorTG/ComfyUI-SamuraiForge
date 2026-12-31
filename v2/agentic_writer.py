"""The agentic prompt writer: a prompt worked out in steps instead of in one go.

This module holds what every step writer shares (the position lorebook, the JSON replies and their checks) and the writer of
an explicit H3 clip in each of its modes; video_steps plans the other clips with it.

A small writer that gets every rule at once copies the rules it can quote and drops the geometry it would have to work out:
hands on thighs while on all fours, a shaft that shows more as she sinks. Here the writer settles the pose, then the motion,
then the beats, each as one JSON reply that code only checks for form, and then writes the paragraph part by part with those
notes in front of it. Code joins the parts into the one [Shot 1] paragraph H3 reads best.
"""

import json
import re
from pathlib import Path

# positions, acts and camera setups to reason from; the writer picks the entries a request needs from their summaries
LOREBOOK = {entry["name"]: entry for entry in json.loads((Path(__file__).parent.parent / "presets" / "position_lorebook.json").read_text(encoding="utf-8"))["entries"]}

SYSTEM = """You plan and write one explicit sex clip for a video model, one step at a time. Every turn asks for one step.
Answer with only the JSON object that step asks for, on one line, and nothing else: no heading, no comment, no thinking aloud.
Write plainly and physically, in present tense, with the words of everyday speech."""

PROSE = """You write one explicit sex clip for a video model, one part at a time, from the notes you made for it. Every turn asks for one part.
Reply with only the sentences of that part: no heading, no label, no comment. Write no speech of your own and nothing in quotation marks: a spoken line is only ever a piece like (S1) <d>...</d> that a part hands you, copied as it is. Write plainly and physically, in present tense, with the words of everyday speech.
Write only what the camera sees: the outside of the bodies. Describe skin only by its tone and how the light falls on it.
The camera sees one side of each body, the side step 2 turns toward it: a woman on her back shows her face, breasts and belly and never her back or spine; a body seen from behind shows
its back and butt, and its face and eyes only when step 2 turns the head over the shoulder, which is then said in those words. Name no part of the side that is turned away."""

# a fact of the clip the writer reads before every part: light on skin otherwise turns into sweat in a small writer's hands
SKIN = "# Skin\nEveryone's skin is dry and matte from the first frame to the last; light only warms it and shapes it.\n\n"

# the video model draws what a prompt names: a penis whose head or tip is named in a clip of strokes is shown coming out of her
WORDS = ("Words for the body, the ones the video model knows: penis, balls, pussy, pussy lips, clit, ass, butt, "
         "breasts, nipples, hips, thighs, mouth, lips, tongue. Use these for every mention, one word for one thing: \"his head\" is only ever the head on his shoulders. "
         "The head of his penis and its shaft are named only in a clip that is about one event at that part: going in for the first time, pulling out, cumming.\n"
         "Words for strokes that repeat: rock, push, press, slide, short, smooth, close together. The video model plays thrust, drive, slam, pound, thud, slap and any way back "
         "as a long swing that comes out, so those are written only when the clip is one such event.")

SHOT = """Before the steps, the shot. Say what this clip is there to show, so every step after it serves that.
Reply as {"shows": "", "framing": "", "event": "", "stages": []}
Most requests are sex that simply goes on, seen whole. For those the reply is {"shows": "the bodies in their position", "framing": "medium", "event": "repeated", "stages": []}.
Only the request's own words change a field:
- shows: when the request singles one thing out to be seen (a certain part, a certain moment, a face), that thing, in the request's body words.
- framing: "extreme close-up" or "close-up" only when the request says so (close-up, close on, tight, macro, detail, zoomed in, only this in frame) or a given picture is one; "wide" when it asks for the whole room or full bodies from afar.
- event: "once" only when the request says that something happens one time and makes it the point of the clip: he enters her for the first time, he slides in slowly, he pulls out, she takes it into her mouth, a first lick, he cums.
  Sex that is already under way, however slow or fast, is "repeated".
- stages: for "once", three to six stages in order, each one small change the camera can see at this framing, slow enough to watch; what the request has after the event is the last stage. For "repeated": []."""

# the words a request asks for a close framing with; a writer told about close-ups otherwise finds one in every request
_NEAR = re.compile(r"(?i)\bclose|\btight|\bmacro|\bdetail|\bzoom|\bfills? the frame|\bin frame\b")

CLOSE = ("extreme close-up", "close-up")

MOMENT = """Step 3 of 5, the event. This clip is one event that happens once, not a loop of strokes. Work out how it moves.
Reply as {"mover": "", "part": "", "direction": "", "speed": "", "stages": [], "answer": []}
- mover: who moves. part: the body part that moves. direction: its line of travel, in this position's terms.
- speed: how slowly it happens, in plain words with seconds (the head takes two seconds to go in).
- stages: the stages of the shot, each made exact for this pose and camera: what moves how far, and what the camera sees change
  (how much of the shaft still shows, how her lips part and close around it, what a hand, her thighs or her belly do).
- answer: two to four things the other body does while it happens (her thighs open wider, her hand grips the sheet, her belly tightens)."""

CHECK = """A check of the action you just wrote, against the shot and the steps. Reply as {"faults": []}: at most three short faults, each quoting the words that are wrong and saying why; [] when there are none.
Only these are faults:
- a stage or a beat is missing or out of order, or a stage happens all at once instead of slowly;
- an event that happens once is turned into ordinary thrusting before its last stage;
- a body is shown from two sides at once: its back or spine and its face or eyes in one view, with no head turned over the shoulder;
- in a clip of strokes, what is inside comes out, pulls free, retreats or shows its head or tip, or the body that takes the strokes lifts or jerks its own hips at each one, when the request asks for neither;
- the sentences leave the framing of the shot: the camera is farther back or somewhere else, or they describe what that frame cannot hold (a face in a close-up of the join);
- what the shot shows is passed over in a few words while something else gets the sentences."""

# the writer's own check passes its own habits, so the strokes are read once more by an editor that sees nothing but the text
STROKES = """You are an editor who did not write the text below. It is the action of a sex clip in which one movement repeats and the bodies stay joined.
Reply as {"faults": []}: quote each sentence, three at most, in which
- what is inside comes out, pulls back, withdraws, retreats, parts from the other body or shows its head or tip;
- a stroke is called a thrust, a drive, a slam, a pounding, a thud or a slap;
- the body that takes the strokes lifts, raises or jerks its own hips.
[] when there is none."""

PICK = """Step 1 of 5, the reference. Below is a list of positions, acts, poses and camera setups. Pick every entry this request needs: its position, its act or its pose, its moment when it is about one event (a first penetration, pulling out), and its camera when the request names one (a point of view, a side view, a close-up).
A "from his eyes" or "pov" entry only when the request asks for a certain person's point of view (Marco's POV, from her eyes, male POV); otherwise the plain entry.
Reply as {"entries": [], "eyes": ""}: entries are the numbers of one to four entries; an act or pose the list does not have gets the nearest entries, which you adapt.
eyes is the name of the person whose point of view the request asks for, else "".
"""

# a request asks for someone's point of view only by naming whose: "Marco's POV", "POV of Lena", "from his eyes", "male POV".
# A bare "POV" or "point of view" names no one, and the clip is filmed from outside.
_VIEW = r"(?:pov|point[- ]of[- ]view|perspective)"
POV = re.compile(rf"\b(?P<name>[\w-]+)'s (?:own )?{_VIEW}|\b(?:from|through) (?:the )?(?P<eyes>[\w-]+)'s (?:own )?eyes|\b{_VIEW} (?:of|from) (?:the )?(?P<after>[\w-]+)\b"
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

# the pictures an H3 mode is given: what the writer is told about them before every step, and how the prompt cites the first and the last frame
FRAMES = {"i2va": ("The attached picture is the exact first frame of the clip. The camera, the place, the light and every body start exactly as it shows: read them from it.", "<Picture 1>", ""),
          "l2va": ("The attached picture is the exact last frame of the clip. The camera, the place, the light and the position are the ones it shows, and the clip ends exactly as it shows: read them from it.",
                   "", "<Picture 1>"),
          "fl2va": ("Two pictures are attached: the first is the exact first frame of the clip, the second its exact last frame. The camera, the place, the light and every body start as the first shows "
                    "and end as the second shows: read them from the pictures.", "Picture 1", "Picture 2")}

SUBJECT = ('\n- subject: the number of the <Subject N> above that this person is, 0 for a person who is in none of them. '
           "A subject gives that person's face, hair, skin and build only, never clothes, a pose or a place.")

SUMMARY = "Write the summary, one sentence: who has which kind of sex with whom, in which position and where, with every person called by the name of step 2. No camera and no light in it."

# a planner asked what people wear dresses them; in a nude or sex request that contradicts the act
NAKED = '\n- A person the request gives no clothing is naked: "naked" is one of their facts and no garment is named for them.'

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
Reply as {"mover": "", "part": "", "direction": "", "strike": "", "pace_start": 0, "pace_end": 0, "join": "", "answer": []}
- mover: the one person who drives the strokes, as the request or the position gives it. part: the one body part that moves (his hips, her hips, her head, his hand).
  direction: its one line of travel, as the reference gives it for this position and in its words.
- strike: what rests against what on the outside of the bodies at the deep end of a stroke (his pelvis against her butt or thighs, her lips at the base of his penis). No sound and no blow: a thud or a slap is a long swing to the video model.
- pace_start and pace_end: strokes per second as numbers, the same twice when the pace holds.
- join: how the two stay joined through every stroke, in this position's terms: the strokes are short and the bodies stay close, his penis (or the fingers or toy) stays inside
  for the whole clip, and only a short length of it near its base is in view between the bodies. A hard or fast request shows in the pace, never in a longer stroke.
  A tongue or lips stay on the skin.
- answer: two to four things each stroke does to the other body, which stays where the pose put it: it is rocked a little along the line of the stroke and settles back
  in the parts of it the camera sees, and the camera when it is someone's eyes.
  The other body moves its own hips only when the request says so, and nothing parts or comes out between two strokes."""

BEATS = """Step 4 of 5, the beats. Put what the request wants to happen in this clip in order, while the motion of step 3 runs under all of it.
Reply as {"beats": [{"what": "", "speaker": "", "line": ""}], "last": ""}
- two to five beats, each one short sentence of what changes: a look, a grip, a moan, a change of pace. Add no event the request does not have.
  A beat is never a stroke or what a stroke does to a body: those are step 3 and stay there. No hips move in a beat.
- a beat where someone speaks names the speaker and gives the line word for word as the request has it; every other beat leaves both empty.
- last: the very last instant of the clip: the bodies joined at the deep end of a stroke, the act still under way, unless the request ends it."""

PARTS = (("camera", 'Write the camera from step 2: how much is in frame, from which side and height it looks at the bodies, and whether it holds still or moves and how. '
                    'It follows the words "{opening}," so start in lower case.', 30),
         ("place", "Write the place and the light: where they are, the one or two things around them, where the light comes from and how it falls on the bodies.", 30),
         ("people", "Write each person in one sentence: who they are and what they look like as the request gives it, then their pose from step 2 (what carries their weight, hands, legs, facing). "
                    "Naked people wear nothing and no garment is named. The contact and the motion come in later parts.{eyes}{shown}", 50),
         ("contact", "Write the contact as the camera sees it from outside: where the bodies meet (his penis inside her, a mouth, a hand, a tongue), "
                     "what closes around it (her pussy lips, her lips, her fingers), and the join of step 3 when there is one, in the words above.", 30),
         ("action", "Write the action: the motion of step 3 with its direction, join, strike and pace in strokes per second, then each beat of step 4 in order, "
                    "with the motion still running under every beat. Say the strokes once, in these words fitted to the position: the mover \"rocks\" the part \"in short, smooth strokes\", the bodies \"stay close together\", and what is inside \"stays inside for the whole clip\". After that the strokes are only pushes and presses. "
                    "Gasps and moans are described, never written as words.", 130),
         ("last", "Write the last instant from step 4: where every body is, joined, still in the motion.", 30))

ONCE = ("action", "Write the event: every stage of step 3 in order, one or two sentences each, saying what the camera sees change in that stage and how slowly, with what the other body does; "
                  "each beat of step 4 goes with the stage it falls on. It happens once: no stroke is repeated before the last stage and nothing is counted in strokes per second. "
                  "Gasps and moans are described, never written as words.", 150)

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
                                                "pace_start": {"type": "number"}, "pace_end": {"type": "number"}, "join": _TEXT, "answer": _TEXTS}},
    "shot": {"type": "object", "properties": {"shows": _TEXT, "framing": {"type": "string", "enum": ["extreme close-up", "close-up", "medium", "wide"]},
                                              "event": {"type": "string", "enum": ["once", "repeated"]}, "stages": {"type": "array", "items": _TEXT, "maxItems": 6}}},
    "moment": {"type": "object", "properties": {"mover": _TEXT, "part": _TEXT, "direction": _TEXT, "speed": _TEXT, "stages": {"type": "array", "items": _TEXT, "minItems": 2, "maxItems": 6}, "answer": _TEXTS}},
    "check": {"type": "object", "properties": {"faults": {"type": "array", "items": _TEXT, "maxItems": 3}}},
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
    for name in ("mover", "part", "direction", "strike", "join"):
        if not isinstance(motion[name], str) or not motion[name].strip():
            return f'"{name}" is empty'
    if not all(isinstance(motion[name], (int, float)) and .3 <= motion[name] <= 5 for name in ("pace_start", "pace_end")):
        return "pace_start and pace_end are numbers of strokes per second, between 0.3 and 5"
    if not isinstance(motion["answer"], list) or not motion["answer"]:
        return "answer lists what the other body does on every stroke"
    return ""


def _shot_problem(shot, near):
    if not str(shot["shows"]).strip():
        return '"shows" is empty'
    framing = str(shot["framing"]).lower().strip()
    # "close up" and "macro" are close-ups
    shot["framing"] = next((name for name in ("extreme close-up", "close-up", "medium", "wide") if name in framing.replace("close up", "close-up").replace("macro", "extreme close-up")), "")
    if shot["framing"] in CLOSE and not near:
        shot["framing"] = "medium"
    if not shot["framing"]:
        return 'framing is "extreme close-up", "close-up", "medium" or "wide"'
    stages = shot["stages"] = [str(stage) for stage in shot["stages"] if str(stage).strip()] if isinstance(shot["stages"], list) else []
    shot["event"] = "once" if str(shot["event"]).lower().strip() == "once" and len(stages) > 1 else "repeated"
    if shot["event"] == "repeated":
        shot["stages"] = []
    return ""


def _moment_problem(moment):
    for name in ("mover", "part", "direction", "speed"):
        if not isinstance(moment[name], str) or not moment[name].strip():
            return f'"{name}" is empty'
    if not isinstance(moment["stages"], list) or len(moment["stages"]) < 2:
        return "stages lists the stages of the event in order"
    return "" if isinstance(moment["answer"], list) and moment["answer"] else "answer lists what the other body does while it happens"


def _beats_problem(beats, speech):
    found = beats["beats"]
    if not isinstance(found, list) or not 1 <= len(found) <= 5 or not all(isinstance(beat, dict) and str(beat.get("what", "")).strip() for beat in found):
        return 'beats is a list of two to five {"what", "speaker", "line"} objects'
    if not str(beats["last"]).strip():
        return '"last" is empty'
    return ""


# moisture a small writer adds to skin on its own; the video model coats the whole body with it
_MOIST = re.compile(r"(?i)\b(?:sweat\w*|sheen|glisten\w*|damp|dewy|drenched|soaked|dripping|slick with|moist\w*|juices?|wet (?:and|with|skin|body|bodies|hair|face|chest|back|thighs|sheen|heat|walls))\b")
_SENTENCES = re.compile(r"(?<=[.!?])\s+(?![^<]*</d>)|(?<=[.!?][\"”])\s+")


def _voiced(text, spoken):
    """The part with each spoken line in its (Sn) <d>...</d> form: a writer likes to quote the line, put the speaker and a colon before it, or curl its apostrophe."""
    for piece in spoken:
        if piece in text:
            continue
        line = piece.split("<d>")[1][:-len("</d>")].rstrip(" .!?,")
        words = r"\s+".join(re.escape(word).replace("'", "['’]") for word in line.split())
        found = re.search(rf"(?:\(S\d+\)\s*(?:\w+:\s*)?)?(?:<d>\s*)?[\"“]?{words}[.!?,]*[\"”]?(?:\s*</d>)?", text, re.I)
        if found:
            text = text[:found.start()] + piece + text[found.end():]
    # the line's own end mark is inside its tags: the sentence around it still ends
    return re.sub(r"</d>(?=\s+[A-Z])", "</d>.", text)


def _fitted(text, cap, needed):
    """The whole sentences of a part up to its length, so no part is asked for twice; a sentence with a spoken line always stays."""
    kept, count = [], 0
    for sentence in _SENTENCES.split(text):
        words = len(sentence.split())
        if not kept or count + words <= cap * 1.3 or any(piece in sentence for piece in needed):
            kept.append(sentence)
            count += words
    return " ".join(kept)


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
        # the request names whose point of view it is and the writer left it out, or called that person something the request does not ("male" for "the man")
        asked = POV.search(request)
        named = asked and (asked.group("name") or asked.group("eyes") or asked.group("after"))
        if named and named.lower() not in ("his", "her", "their"):
            eyes = found["eyes"] = f"the {named}" if named.lower() in ("man", "woman", "guy", "girl") else named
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


def write(ask, request, look, orientation, speech, seconds, pictures=(), mode="t2va", subjects=()):
    """The description of one explicit clip under its mode's heading (with the summary before it in ref2va), and the notes it was written from.
    `ask(system, user, pictures, max_tokens, retry, schema=None, think=False)` is one writer call; with a schema the reply is JSON of that shape.
    `pictures` are the first and last frames of the modes that have them; `subjects` are the <Subject N> lines of ref2va. Raises ValueError when a step stays unusable."""
    notes, reference = {}, ""
    told, starts, ends = FRAMES[mode] if mode in FRAMES and pictures else ("", "", "")
    pictures = list(pictures) if told else []
    subjects = list(subjects) if mode == "ref2va" else []
    given = (f"# Pictures\n{told}\n\n" if told else "") + ("# People from the reference pictures\n" + "\n".join(subjects) + "\n\n" if subjects else "")
    request = f"{request}\n\n{given}".rstrip() if given else request

    def step(name, question, fields, problem, shown=(), schema=None):
        user = (f"# Request\n{request}\n\n" + (f"# Reference\n{reference}\n\n" if reference else "") + "".join(f"# {key}\n{json.dumps(value, ensure_ascii=False)}\n\n" for key, value in notes.items())
                + f"# Step\n{question}")
        for attempt in range(3):
            found = _json(ask(SYSTEM, user, list(shown), 700, attempt, schema or SCHEMAS[name], think=name in ("pose", "motion")), fields)
            wrong = "the reply is not one JSON object with " + ", ".join(fields) if found is None else problem(found)
            if not wrong:
                notes[name] = found
                return
            user += f"\n\nYour last reply could not be used: {wrong}. Answer this step again."
        raise ValueError(f"the {name} step: {wrong}")

    step("shot", SHOT, ("shows", "framing", "event", "stages"), lambda found: _shot_problem(found, bool(pictures or _NEAR.search(request))), pictures)
    shot = notes["shot"]
    close, once = shot["framing"] in CLOSE, shot["event"] == "once"
    step("reference", PICK + INDEX, ("entries", "eyes"), lambda found: pick_problem(found, request))
    picked, eyes = picked_entries(notes.pop("reference"), request)
    reference = reference_text(picked, orientation, eyes)
    if eyes:
        # the pose and the motion are worked out knowing whose eyes the camera is
        reference += f"\nThe camera is {eyes}'s eyes."
    framed = (f' The shot is settled above: camera.shot is "{shot["framing"]} on" what it shows, and height and side are where that is seen plainly with nothing in the way.'
              + (' "seen" names only what fits in that frame.' if close else ""))
    if subjects:
        person = SCHEMAS["pose"]["properties"]["people"]["items"]
        tied = {**SCHEMAS["pose"], "properties": {**SCHEMAS["pose"]["properties"], "people": {**SCHEMAS["pose"]["properties"]["people"],
                                                                                           "items": {**person, "properties": {**person["properties"], "subject": {"type": "integer"}}}}}}
        step("pose", POSE.replace('"facing": ""', '"facing": "", "subject": 0') + framed + SUBJECT, ("camera", "people", "seen"), _pose_problem, schema=tied)
    else:
        step("pose", POSE + framed, ("camera", "people", "seen"), _pose_problem, pictures)
    if close and "close" not in notes["pose"]["camera"]["shot"].lower() and not eyes:
        notes["pose"]["camera"]["shot"] = f'{shot["framing"]} on {shot["shows"].rstrip(".")}'
    if once:
        step("motion", MOMENT, ("mover", "part", "direction", "speed", "stages", "answer"), _moment_problem, schema=SCHEMAS["moment"])
    else:
        step("motion", MOTION, ("mover", "part", "direction", "strike", "pace_start", "pace_end", "join", "answer"), _motion_problem)
    step("beats", (BEATS.replace("while the motion of step 3 runs under all of it", "beside the stages of step 3, which are the clip: a look, a sound, a spoken line, each at the stage it falls on") if once else BEATS) + (" It is the last frame picture: say what it shows." if ends else ""), ("beats", "last"), lambda found: _beats_problem(found, speech), pictures[-1:] if ends else ())
    # a line is the request's, word for word: one the beats changed a little is put right, one they left out is said in the last beat
    plain = lambda line: re.sub(r"[^\w\s]", "", str(line).replace("’", "'").replace("'", "")).lower().split()
    for beat in notes["beats"]["beats"]:
        beat["line"] = next((line for line in speech if plain(line) == plain(beat.get("line", ""))), beat.get("line", ""))
    for line in speech:
        if line not in [beat["line"] for beat in notes["beats"]["beats"]]:
            notes["beats"]["beats"].append({"what": "the line is spoken", "speaker": notes["pose"]["people"][0]["name"], "line": line})
    # a person is one subject at most, and only one that was given
    labels = {}
    for person in notes["pose"]["people"]:
        number = person.pop("subject", 0)
        # a subject line that names the person is theirs, whatever number the writer gave
        named = next((index for index, line in enumerate(subjects, 1) if re.search(rf"\b{re.escape(person['name'])}\b", line, re.I)), 0)
        number = named or number
        if subjects and isinstance(number, int) and 1 <= number <= len(subjects) and number not in labels.values():
            labels[person["name"]] = number

    # speaker IDs count up from S1 in the order people first speak
    speakers = {}
    for beat in notes["beats"]["beats"]:
        if str(beat.get("line", "")).strip() in speech:
            speakers.setdefault(str(beat.get("speaker", "")).lower(), len(speakers) + 1)
    # only the request's own lines are spoken: a line the beats made up stays out
    voices = {f'(S{speakers.get(str(beat.get("speaker", "")).lower(), 1)}) <d>{beat["line"]}</d>': str(beat.get("speaker") or "A voice").strip()
              for beat in notes["beats"]["beats"] if str(beat.get("line", "")).strip() in speech}
    spoken = list(voices)
    scale = 1.4 if seconds > 6 else 1.0
    people = len(notes["pose"]["people"])
    opening, written, summary, mended = OPENINGS.get(look, OPENINGS["photo"]), [], "", []
    begins = f"The shot begins from {starts}, keeping the people, the pose, the framing, the place and the light it shows." if starts else ""
    if eyes:
        # whose eyes and how they move the camera are facts of the notes: written out here, so no part can call the camera still
        mover = not once and eyes.lower() in str(notes["motion"]["mover"]).lower()
        opening += f", {eyes}'s point of view, the camera rocking forward and back with each of {eyes}'s strokes" if mover else f", {eyes}'s point of view"
    shown = (f' Everyone is in the one picture, {starts or ends}: the first time, name each person as shown in it, "the woman shown in {starts or ends}", "the man shown in {starts or ends}".' if told else
             " Start each person's sentence with their name exactly as step 2 has it. A person with a subject number gets the face, hair, skin and build of that <Subject N> line, in its words." if labels else "")
    # a close-up is about what fills its frame: the camera says so, the people are brief and the contact gets the words
    # before an event that happens once, the contact is how things stand at its start
    before = " The event of step 3 has not begun: write only how things stand at its first stage, and leave every later stage to the next part." if once else ""
    near = {"camera": f' The shot is a {shot["framing"]}: say that first, then what fills the frame from edge to edge, and that everything behind it is out of focus.',
            "people": " This is a close-up: each person in one short clause of who they are, then only the parts of them that are in the frame and where; no face and no hair unless the frame holds them.",
            "contact": " This is what the shot is about, so make it exact as seen from this near: the shapes and edges, what parts, stretches, presses and closes around what."} if close else {}

    def prose(name, question, cap, needed, faults=""):
        user = (f"# Request\n{request}\n\n# Reference\n{reference}\n\n" + "".join(f"# {key}\n{json.dumps(value, ensure_ascii=False)}\n\n" for key, value in notes.items())
                + (f"# Written so far\n{' '.join(written)}\n\n" if written else "") + SKIN + WORDS + "\n\n# Step 5 of 5, part by part\n"
                + (question + near.get(name, "") + (before if name == "contact" else "")).format(opening=opening, shown=shown if name == "people" else "", eyes=f" The camera is {eyes}'s eyes: {eyes} gets no face, hair or looks, only the parts of {eyes} that {eyes} sees, such as hands, forearms, belly and thighs." if eyes else "") + (SPEECH.format(lines="; ".join(needed)) if needed else "")
                + f" Reply with only the sentences, no JSON and no heading: at most {cap} words, one paragraph, adding to what is written so far without repeating it." + faults)
        # a sentence said before, word for word or nearly, is said once
        said = [set(re.findall(r"\w+", sentence.lower())) for part in written for sentence in _SENTENCES.split(part)]
        fresh = lambda sentence: not any(len(words) > 4 and len(words & told) > .7 * len(words | told) for words in [set(re.findall(r"\w+", sentence.lower()))] for told in said)
        for attempt in range(2):
            # the place and its light are in the given frame
            text = re.sub(r"\s+", " ", ask(PROSE, user, pictures[:1] if name == "place" else [], 120 + 4 * cap, attempt)).replace("’", "'").strip().strip('"')
            # the opening words are added by code; a writer that repeats them would have them twice
            text = re.sub(rf"(?i)^{re.escape(opening)},?\s*", "", text)
            if name == "camera":
                # it goes on the opening's sentence
                text = re.sub(r"^[\s.,;:]+", "", text)
                text = text[:1].lower() + text[1:]
            # a sentence the writer already wrote, word for word, is said once; one quoting words the request does not have would be voiced, so it goes
            if name == "summary":
                return text
            text = " ".join(sentence for sentence in _SENTENCES.split(_voiced(text, needed)) if fresh(sentence)
                            and (any(piece in sentence for piece in needed) or not set(map(str.lower, _MOIST.findall(sentence))) - set(map(str.lower, _MOIST.findall(request))))
                            # speech is said once, in the action, in its tags: a quoted line beside them is a second voice
                            and ("<d>" not in sentence or name == "action") and not re.search(r'["“][^"”]+["”]', sentence)
                            and (name == "action" or not re.search(r"(?i)\b(?:says?|asks?|whispers?|tells?|murmurs?|calls?)\b", sentence) or not speech))
            # the same sentence twice in one part is said once
            kept = []
            for sentence in _SENTENCES.split(text):
                if fresh(sentence):
                    kept.append(sentence)
                    said.append(set(re.findall(r"\w+", sentence.lower())))
            text = " ".join(kept)
            text = _fitted(text, cap, needed)
            if text:
                break
        return text

    for name, question, cap in (PARTS[:4] + (ONCE,) + PARTS[5:] if once else PARTS) + ((("summary", SUMMARY, 45),) if subjects else ()):
        if name == "camera" and eyes:
            # from someone's eyes the camera is fixed by the notes: whose eyes, how they move it, and what is in frame
            written.append(f"framing {str(notes['pose']['seen']).strip().rstrip('.')}." + (" " + begins if begins else ""))
            continue
        cap = int((25 * people * (.6 if close else 1) if name == "people" else cap * 2 if close and name == "contact" else cap) * scale) + (8 * len(spoken) if name == "action" else 0)
        needed = spoken if name == "action" else ()
        text = prose(name, question, cap, needed)
        if text and name == "action":
            # the writer reads its own action against the shot and the steps, and writes it once more where it left them
            found = _json(ask(SYSTEM, f"# Request\n{request}\n\n" + "".join(f"# {key}\n{json.dumps(value, ensure_ascii=False)}\n\n" for key, value in notes.items())
                              + f"# The action as written\n{text}\n\n# Step\n{CHECK}", [], 300, 0, SCHEMAS["check"]), ("faults",))
            faults = [str(fault) for fault in found["faults"] if str(fault).strip()][:3] if found and isinstance(found["faults"], list) else []
            if not once:
                read = _json(ask(SYSTEM, f"# Text\n{text}\n\n# Step\n{STROKES}", [], 300, 0, SCHEMAS["check"]), ("faults",))
                faults += [f"{fault}: the strokes are short pushes and presses, the bodies stay joined and the other body's hips rest"
                           for fault in (read["faults"] if read and isinstance(read["faults"], list) else []) if str(fault).strip()][:3]
            if faults:
                mended = faults
                text = prose(name, question, cap, needed, "\n\nA first version had these faults, which this one does not have:\n" + "\n".join(f"- {fault}" for fault in faults)) or text
        if not text and name == "camera":
            camera = notes["pose"]["camera"]
            text = f"{camera['shot']} in frame, the camera at {camera['height']}, {camera['side']}, {camera['moves']}"
        if not text and name == "action":
            raise ValueError("the action part came back empty")
        # a line the writer left out is still said, by the one who says it
        text = " ".join([text, *(f"{voices[piece]} says {piece}." for piece in needed if piece not in text)])
        text = text if not text or text[-1] in ".!?\"" else text + "."
        if name == "summary":
            # one sentence that names the people; anything less is said by code
            summary = _SENTENCES.split(text)[0] if len(text.split()) > 5 else " and ".join(person["name"] for person in notes["pose"]["people"]) + f" have sex: {picked[0]}."
        elif text:
            written.append(text + (" " + begins if begins and name == "camera" else ""))
    if ends:
        written.append(f"The shot settles into the exact arrangement, hand positions, camera angle, light and final composition established by {ends}.")
    # a small writer starts sentences in lower case once its first part did
    text = f"[Shot 1] {opening}, " + re.sub(r"(?<=[.!?] )[a-z]", lambda found: found.group().upper(), " ".join(written))
    # a name the writer lowercased is written as the request spells it
    for person in notes["pose"]["people"]:
        spelled = re.search(rf"\b{re.escape(person['name'])}\b", request, re.I)
        # a person taken from a reference picture goes by that subject's label
        name = f"<Subject {labels[person['name']]}>" if person["name"] in labels else spelled.group(0) if spelled else ""
        if name:
            # a label takes no article: "the woman" becomes <Subject 1>, never "the <Subject 1>"
            article = r"(?:\b(?:the|a)\s+)?" if person["name"] in labels else ""
            text, summary = (re.sub(rf"{article}\b{re.escape(person['name'])}\b", lambda found: name, part, flags=re.I) for part in (text, summary))
    if subjects:
        # a label the writer wrote without its brackets is still that label
        text, summary = (re.sub(r"(?<!<)\bSubject (\d+)\b(?!>)", r"<Subject \1>", part) for part in (text, summary))
    # a subject the writer only ever called "she" is tied to its label once, after the camera
    for name, number in labels.items():
        if f"<Subject {number}>" not in text:
            text = re.sub(r"(?<=[.!?]) ", f" <Subject {number}> is {name if name[:1].isupper() or name.lower().startswith('the ') else 'the ' + name}. ", text, count=1)
    if subjects:
        return f"summary:\n[reference generation] {summary or 'The target video shows the requested action.'}\n\ndetailed_description:\n{text}", dict(notes, reference=picked, faults=mended)
    return "integrated_multimodal_description:\n" + text, dict(notes, reference=picked, faults=mended)

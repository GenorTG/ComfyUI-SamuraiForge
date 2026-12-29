"""A picture planned in steps before it is written.

A small writer handed the whole family template at once keeps the rules it can quote and drops what it would have to work
out: who the picture is about, where the camera stands for this frame, where each hand is. Here the writer settles the
subject, the framing, the pose and the place one step at a time, each as a JSON reply that code only checks for form.
The family template then writes the prompt in its own form from those notes, so every family keeps its own shape.
"""

import json
import re

from . import agentic_writer as agentic

SYSTEM = """You plan one picture for an image model, one step at a time, before its prompt is written. Every turn asks for one step.
Answer with only the JSON object that step asks for, on one line, and nothing else: no heading, no comment, no thinking aloud.
Plan only what the request asks for: every fact of it, word for word, and nothing it does not have beyond what the picture needs to be whole."""

_TEXT = {"type": "string"}
_TEXTS = {"type": "array", "items": _TEXT}

SUBJECT = """Step: the subject. Who and what the picture is of.
Reply as {"main": "", "people": [{"label": "", "facts": []}], "things": []}
- main: the one subject the picture is about, in a few words.
- people: one entry per person in the request, none when there is no one. label: the name the request gives, else a short label that tells them apart (the woman, the taller man).
  facts: every fact the request gives about that person, word for word: age, build, skin, hair, eyes, face, marks, what they wear or that they are naked, what they hold.
- things: every object, animal, sign or lettering the request names, word for word, with where it is."""

FRAME = """Step: the framing, for a {orientation} picture.
Reply as {{"shot": "", "side": "", "height": "", "eyes": "", "layout": "", "cropped": ""}}
- shot: how much is in frame: a close-up of the face, head and shoulders, waist up, thighs up, full body, or wide with the place around.
- side and height: where the camera is on a sphere around the main subject. side is any way round it (in front, behind, either side, a three-quarter angle,
  above the head, between the legs); height is any height (on the ground looking up, low, eye level, high, straight down).
- eyes: the name of the person whose point of view the request asks for (Marco's POV, from her eyes), else "".
- layout: where the main subject and each person sit in the frame ({fill}), so the picture is filled edge to edge.
- cropped: what the frame edges cut, else "nothing". Every person keeps the whole head in frame unless the request crops it.
Take the request's camera when it gives one; else the reference's camera for this frame; else the view that shows the main subject best in this frame."""

FILL = {"portrait": "a tall frame: stack them top to bottom, the subject over most of the height",
        "landscape": "a wide frame: spread them side to side, the subject across most of the width",
        "square": "a square frame: the subject in the middle, filling it"}

POSE = """Step: the pose. Where every body is before anything is written.
Reply as {"people": [{"label": "", "weight_on": [], "hands": "", "legs": "", "facing": "", "gaze": "", "expression": ""}], "contact": ""}
- one entry per person, with the labels of the subject step. weight_on: the parts that carry their weight, from "back", "front", "side", "butt", "knees", "feet", "hands", "forearms".
  Hands or forearms that carry weight are on the floor, the bed or what they lean on. hands: exactly where each hand is and what it holds. legs: where the legs are.
  facing: which way the face and chest point, from the camera's side. gaze: where they look. expression: the face, in plain words. Every limb has one place, possible in this pose.
- contact: where a body touches another body or a thing, and how; "" when nothing does."""

SCENE = """Step: the place and the light.
Reply as {"place": "", "near": "", "far": "", "light": "", "colours": ""}
- place: where the picture is, as the request gives it, else the plainest place that fits.
- near and far: what stands close to the subject and what is behind it, with where in the frame; at most two things each that the request does not name.
- light: where the light comes from, its colour and how it falls on the subject. colours: the few main colours of the picture."""

EDIT = """Step: the edit. Picture 1 is the picture being changed; any other picture is a reference.
Reply as {"base": "", "changes": [], "from_pictures": [{"picture": 2, "gives": ""}], "keeps": []}
- base: what picture 1 shows, in one sentence.
- changes: each change the request asks for, one per item, as the finished state ("her shirt is gone and her chest is bare", "the wall is dark green").
- from_pictures: for every other picture, what the request takes from it; [] when there is only picture 1.
- keeps: everything of picture 1 that stays exactly as it is (face, hair, body, pose, the clothes that do not change, background, light, framing)."""

SCHEMAS = {
    "subject": {"type": "object", "properties": {"main": _TEXT, "people": {"type": "array", "maxItems": 6, "items": {"type": "object", "properties": {"label": _TEXT, "facts": _TEXTS}}},
                                                 "things": _TEXTS}},
    "frame": {"type": "object", "properties": {name: _TEXT for name in ("shot", "side", "height", "eyes", "layout", "cropped")}},
    "pose": {"type": "object", "properties": {
        "people": {"type": "array", "minItems": 1, "maxItems": 6, "items": {"type": "object", "properties": {
            "label": _TEXT, "weight_on": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string", "enum": sorted(agentic.WEIGHT)}},
            **{name: _TEXT for name in ("hands", "legs", "facing", "gaze", "expression")}}}},
        "contact": _TEXT}},
    "scene": {"type": "object", "properties": {name: _TEXT for name in ("place", "near", "far", "light", "colours")}},
    "edit": {"type": "object", "properties": {"base": _TEXT, "changes": {"type": "array", "minItems": 1, "items": _TEXT},
                                              "from_pictures": {"type": "array", "items": {"type": "object", "properties": {"picture": {"type": "integer"}, "gives": _TEXT}}},
                                              "keeps": _TEXTS}},
    "reference": agentic.SCHEMAS["reference"],
}


def _filled(found, names):
    return next((f'"{name}" is empty' for name in names if not isinstance(found.get(name), str) or not found[name].strip()), "")


def _subject_problem(found):
    if not isinstance(found["people"], list) or not isinstance(found["things"], list):
        return "people and things are lists"
    if not all(isinstance(person, dict) and str(person.get("label", "")).strip() and isinstance(person.get("facts"), list) for person in found["people"]):
        return 'every person has a "label" and a list of "facts"'
    return _filled(found, ("main",))


def _pose_problem(found, labels):
    people = found["people"]
    if not isinstance(people, list) or not people:
        return "people needs one entry for each person"
    for person in people:
        if not isinstance(person, dict):
            return "every person is an object"
        weight = person.get("weight_on")
        weight = person["weight_on"] = [weight] if isinstance(weight, str) else weight
        if not isinstance(weight, list) or not weight or not set(weight) <= agentic.WEIGHT:
            return f'{person.get("label")}: weight_on lists parts from {sorted(agentic.WEIGHT)}'
        wrong = _filled(person, ("label", "hands", "legs", "facing", "gaze", "expression"))
        if wrong:
            return f'{person.get("label") or "a person"}: {wrong}'
    missing = [label for label in labels if label.lower() not in {str(person["label"]).lower() for person in people}]
    return "these people have no pose: " + ", ".join(missing) if missing else ""


def _edit_problem(found):
    if not isinstance(found["changes"], list) or not found["changes"] or not all(isinstance(change, str) and change.strip() for change in found["changes"]):
        return "changes lists each change the request asks for"
    if not isinstance(found["keeps"], list) or not isinstance(found["from_pictures"], list):
        return "keeps and from_pictures are lists"
    return _filled(found, ("base",))


def plan(ask, request, orientation, explicit, edit, new_scene, pictures):
    """The notes of one picture as text for the writer that writes its prompt, and the notes themselves.
    `ask(system, user, pictures, max_tokens, temperature, schema=None)` is one writer call. `edit` is an edit of picture 1; `new_scene` an edit that builds a new
    picture around the people of the pictures, which is planned like a new picture. An `explicit` picture, nude or of sex, is planned from the lorebook entries it needs. Raises ValueError when a step stays unusable."""
    notes, reference = {}, ""

    def step(name, question, fields, problem, temperature, shown=()):
        user = (f"# Request\n{request}\n\n" + (f"# Reference\n{reference}\n\n" if reference else "")
                + "".join(f"# {key}\n{json.dumps(value, ensure_ascii=False)}\n\n" for key, value in notes.items()) + f"# Step\n{question}")
        for attempt in range(3):
            found = agentic._json(ask(SYSTEM, user, list(shown), 700, temperature + .2 * attempt, SCHEMAS[name]), fields)
            wrong = "the reply is not one JSON object with " + ", ".join(fields) if found is None else problem(found)
            if not wrong:
                notes[name] = found
                return
            user += f"\n\nYour last reply could not be used: {wrong}. Answer this step again."
        raise ValueError(f"the {name} step: {wrong}")

    if edit:
        step("edit", EDIT, ("base", "changes", "from_pictures", "keeps"), _edit_problem, .2, pictures)
    if not edit or new_scene:
        if explicit:
            step("reference", agentic.PICK + agentic.INDEX, ("entries", "eyes"), lambda found: agentic.pick_problem(found, request), .2)
            picked, eyes = agentic.picked_entries(notes.pop("reference"), request)
            reference = agentic.reference_text(picked, orientation, eyes) + (f"\nThe camera is {eyes}'s eyes." if eyes else "")
        step("subject", SUBJECT + (agentic.NAKED if explicit else ""), ("main", "people", "things"), _subject_problem, .2, pictures)
        step("frame", FRAME.format(orientation=orientation, fill=FILL.get(orientation, FILL["square"])), ("shot", "side", "height", "eyes", "layout", "cropped"),
             lambda found: _filled(found, ("shot", "side", "height", "layout")), .3)
        # a point of view needs the request to name whose
        if notes["frame"]["eyes"].strip() and not agentic._asked_eyes(request, notes["frame"]["eyes"].strip()):
            notes["frame"]["eyes"] = ""
        labels = [person["label"] for person in notes["subject"]["people"]]
        if labels:
            step("pose", POSE, ("people", "contact"), lambda found: _pose_problem(found, labels), .3)
        step("scene", SCENE, ("place", "near", "far", "light", "colours"), lambda found: _filled(found, ("place", "light")), .4)
    return written(notes, reference, orientation), notes


def written(notes, reference, orientation):
    """The notes as the lines the prompt writer reads."""
    lines = []
    if "edit" in notes:
        found = notes["edit"]
        lines += [f"Picture 1 shows: {found['base']}", "Changes, as the finished picture shows them: " + "; ".join(found["changes"])]
        lines += [f"From picture {item.get('picture')}: {item.get('gives')}" for item in found["from_pictures"] if isinstance(item, dict) and str(item.get("gives", "")).strip()]
        if found["keeps"]:
            lines.append("Stays exactly as in picture 1: " + "; ".join(map(str, found["keeps"])))
    if "subject" in notes:
        found = notes["subject"]
        lines.append(f"Main subject: {found['main']}")
        poses = {str(person["label"]).lower(): person for person in notes.get("pose", {}).get("people", [])}
        for person in found["people"]:
            pose = poses.get(str(person["label"]).lower())
            lines.append(f"{person['label']}: " + "; ".join(map(str, person["facts"])) + (
                f". Pose: weight on {' and '.join(pose['weight_on'])}; hands {pose['hands']}; legs {pose['legs']}; facing {pose['facing']}; looking {pose['gaze']}; "
                f"face {pose['expression']}" if pose else ""))
        if notes.get("pose", {}).get("contact", "").strip():
            lines.append(f"Contact: {notes['pose']['contact']}")
        if found["things"]:
            lines.append("Things: " + "; ".join(map(str, found["things"])))
    if "frame" in notes:
        found = notes["frame"]
        lines.append(f"Camera: {found['shot']}, from {found['side']}, {found['height']}" + (f"; it is {found['eyes']}'s point of view" if found["eyes"].strip() else "")
                     + f". In the {orientation} frame: {found['layout']}. Cut by the frame edges: {found['cropped'] or 'nothing'}.")
    if "scene" in notes:
        found = notes["scene"]
        lines.append(f"Place: {found['place']}. Near: {found['near']}. Behind: {found['far']}. Light: {found['light']}. Colours: {found['colours']}.")
    if reference:
        lines.append("Position reference: " + reference)
    return ("# The plan, settled step by step\nWrite the prompt in the form your instructions give, with every fact of this plan in it. "
            "Where the plan and the request differ, the request wins.\n" + "\n".join(lines))


TAGS_SYSTEM = """You turn a request into Danbooru/Gelbooru tags for an anime image model. Answer with only the JSON object, on one line.
Every tag is lowercase, spaces instead of underscores, a few words at most: never a sentence.
A tag keeps together the words that belong together (cherry tree, red scarf, sword in ground, looking at viewer): never one tag per word. The request is all that matters: keep its own words, and never trade one of its facts for another."""

TAGS = """Reply as {"count": [], "character": [], "style": [], "asked": [], "added": []}
- count: the subject count: 1girl, 1boy, 2girls, solo; no humans when there are no people.
- character: names of the characters the request gives, else [].
- style: the show, cartoon, film, game, studio, artist (@name), era and drawing style the request names, each as its own tag and none left out; for an era also the tag year NNNN, old, early, mid or recent. [] when it names none.
- asked: tags for every fact the request states, in its order: looks, body, clothing, pose, action, expression, camera, place, light, style. Use the request's words where they already are tags,
  and beside a word that names a kind or a role give the booru tags that draw it (fox girl: fox girl, fox ears, fox tail; witch: witch, witch hat, robe).
  With two or more people, each one's own facts stay together in one short phrase that says whose they are (tall girl with red scarf, small girl with long black hair).
- added: at most {extra} tags that only make the stated scene drawable (background shapes, light, framing). Nothing that changes the subject, the clothing, the act or the style, never a person, a body feature or a colour of one, and no style, quality or medium tag the request does not name.
Example. Request: a catgirl barista pouring coffee, looks surprised, rainy window behind her
{"count": ["1girl", "solo"], "character": [], "style": [], "asked": ["cat girl", "cat ears", "cat tail", "barista", "apron", "pouring coffee", "holding coffee pot", "surprised", "open mouth", "window behind", "rain on window"], "added": ["cafe", "counter", "indoors", "upper body"]}
The example shows the form only: take nothing from it."""

LOOK_UP = """Reply as {"queries": []}: for each visual fact of the request (pose, hands, face, action, clothing, object, place, camera) one short plain description of what is seen, to look up in the tag list."""

_LOOKS = re.compile(r"(?i)\b(?:hair|eyes|skin|breasts|1girl|1boy)\b")
_TAG_GROUPS = ("count", "character", "style", "asked", "added")


def tags(ask, request, explicit, pictures=(), extra=4, negative="", known=(), spelled=str, search=None):
    """An anime model's tag line, planned as tags so that no writer can answer in prose, and the groups it came in.
    `ask` as in `plan`. Raises ValueError when the reply stays unusable."""
    schema = {"type": "object", "properties": {name: {"type": "array", "maxItems": extra if name == "added" else 60, "items": {"type": "string", "maxLength": 60}} for name in _TAG_GROUPS}}
    question = TAGS.replace("{extra}", str(extra))
    if explicit:
        question += ("\nNudity and sex are written with the plain booru tags (nude, breasts, nipples, pussy, penis, the act's own tag); "
                     "a person the request gives no clothing is nude.")
    if negative:
        question += f"\nNever a tag for: {negative}"
    if known:
        question += ("\nDanbooru has these tags for words of the request. Put into style or character, spelled exactly so, those the request means, "
                     f"and no other of them: {', '.join(known)}")
    if search:
        # one look-up for each thing seen: a small writer handed one long list takes a handful of it
        queries = {"type": "object", "properties": {"queries": {"type": "array", "maxItems": 14, "items": {"type": "string", "maxLength": 80}}}}
        found = agentic._json(ask(TAGS_SYSTEM, f"# Request\n{request}\n\n# Step\n{LOOK_UP}", list(pictures), 700, .2, queries), ("queries",))
        looked = [str(query) for query in (found or {}).get("queries", []) if str(query).strip()] + [request]
        question += ("\nDanbooru tags near each thing of the request, with what each means:\n"
                     + "\n".join(f"{query}:\n  " + "\n  ".join(hits) for query, hits in zip(looked, search(looked)))
                     + "\nThe model knows these tags, not your wording. In asked, for every thing of the request write the listed tag that means it, spelled exactly so, "
                     "in place of your own words (\"hand on own hip\", not \"hand on waist\"), and prefer one tag that says the whole of it. "
                     "Your own words only where no listed tag means the thing; a listed tag that means something else is left out.")
    user = f"# Request\n{request}\n\n# Step\n{question}"
    for attempt in range(3):
        found = agentic._json(ask(TAGS_SYSTEM, user, list(pictures), 1500, .2 + .2 * attempt, schema), _TAG_GROUPS)
        if found is not None and all(isinstance(found[name], list) for name in _TAG_GROUPS) and found["asked"]:
            # looks are the request's to give: an extra one repaints a character the model already knows
            found["added"] = [tag for tag in found["added"] if not _LOOKS.search(str(tag))][:extra]
            line = [str(tag).strip().strip(",.") for name in _TAG_GROUPS for tag in found[name]]
            line = [spelled(tag) for tag in line]
            # the first spelling of a tag is the one kept
            unique = {tag.lower(): tag for tag in reversed(line) if tag}
            return ", ".join(tag for tag in dict.fromkeys(unique.get(tag.lower()) for tag in line) if tag), found
        user += "\n\nYour last reply could not be used: it must be one JSON object with lists of tags, and \"asked\" is not empty."
    raise ValueError("the tag step gave no usable reply")

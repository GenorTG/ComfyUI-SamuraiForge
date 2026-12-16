"""One prompt for a whole video: the writer model splits it into the clips the Director renders, and the page is asked about the split."""
import math
import random
import re

import comfy.model_management
from server import PromptServer

from . import h3_runs
from .prompting import (_AMBIENT_SOURCE, _CUMSHOT, _CUMSHOT_NOTE, _EXPLICIT, _FACT_SYNONYMS, _GARMENT, _POSITION_REFERENCE, _action_text, _drop_clauses, _drop_unasked_liquids, _named_act, _people,
                        _services, _write, negatives_rule, writer_from_pipe)
from ..console import say

SYSTEM = """You are the director of one long video that is filmed as consecutive clips by a video model. You write the shooting script: the user's video prompt split into exactly the number of clips asked for, in order. The model that films a clip reads only that clip's lines, so each clip must be complete and precise, and the clips must read as one continuous film.

What happens:
- Keep every action, person, object, place, line of dialogue and detail the prompt asks for, in the prompt's order, each in the clip where it happens. Leave nothing out, soften nothing, and add nothing that contradicts it or changes where the story goes.
- A short prompt has to be developed: break each requested action into its physical steps (how it starts, what moves, how people react, how it finishes) and spread them over the clips. Do not invent new events, people or places, and never repeat a finished action.
- Give each clip only what fits its length at a natural pace.

Continuity:
- A clip is CONTINUE when it carries straight on from the clip before as the same unbroken shot. Use CUT only when the prompt asks for a cut or the place or time changes.
- Every clip begins exactly where the clip before ended: same people, positions, poses, objects in hands, clothes and camera view. "end" of one clip and "start" of the next describe the same instant.
- Nothing appears, disappears or changes without an action that shows it. Keep track of what each person holds, wears and where they stand, and of how things changed in earlier clips.
- Keep track of every person's posture (standing, sitting, kneeling, lying on the back or front, on all fours). "start" and "end" give each person's posture, and when it changes the action shows that person's own move into the new one. A position named by its name (cowgirl, doggy style, missionary and the like) is spelled out once where it begins: who lies, kneels or sits where, facing which way, and where each person's hands are, as the prompt gives them.
- Pace the video: a move into a new position takes about three seconds and each position needs about five seconds of its own action. Give a clip at most one change of position; when the video prompt holds more changes than the clips can carry this way, start a clip with the change instead of cramming two into one, and give the ending its own seconds.
- The camera only changes by moving: say how it moves and where it stops. After a close view, say what comes back into frame, naming the people, objects and background that were there before.
- Each clip names every person the same way, sex first and then the identifying look ("the grey-haired female baker", never just "the baker" or "she" alone). Everyone keeps their looks and clothes as the prompt gives them.

Reply in exactly this form and nothing else. CHARACTERS, PLACE and LOOK are added to every clip, so they hold only what never changes: no camera, framing or shot size, no actions, poses or momentary positions.
ABOUT: two or three sentences on what happens over the whole video, from beginning to end
CHARACTERS: every person as female or male with face, hair, body and clothes, one sentence or two each; name the reference that shows them
PLACE: the place, its fixed objects and where they stand. A reference picture of a person is only a backdrop: its wall, garden, pool or studio is not the place unless the prompt names it. With no place in the prompt, choose one interior that fits the people and the act
LOOK: the light, colours and visual style of that place
SOUNDSCAPE: the background sound that runs under the whole video, only from things the prompt or PLACE already has
MUSIC: the score, or N/A when the prompt asks for none
REFERENCES:
one line per reference as "name: what it shows, to keep the same", or N/A without references. For a person: woman or man, exact hair colour and cut, eye colour, and the two to four details that set them apart from an average face (teeth and what is worn on them, hairline, forehead, brows, nose, moles, freckles, scars), only as far as the picture clearly shows them
CLIP 1 | CUT
start: the first instant: who is where, in what pose, holding what, and what the camera shows (distance, angle)
action: 3 to 6 sentences, step by step in time order: who does what, how, and what changes, with every spoken line in quotation marks where it is said
camera: what the camera does during this clip, or that it holds still
end: the last instant as a still picture: who is where, in what pose, holding what and what the camera shows. What is finished is written as how things now are ("the kettle stands on the stove"), never as the act again; only a movement still under way is written as moving
sound: what is heard, with any spoken words in quotation marks and who says them
CLIP 2 | CONTINUE
start: the end of clip 1
action: Continuing from that instant, ...
camera: ...
end: ...
sound: ..."""

HEADERS = ("ABOUT", "CHARACTERS", "PLACE", "LOOK", "SOUNDSCAPE", "MUSIC", "REFERENCES")
_HEADER = re.compile(rf"(?ms)^\W{{0,4}}({'|'.join(HEADERS)})\W{{0,3}}:[ \t*]*(.*?)(?=^\W{{0,4}}(?:{'|'.join(HEADERS)})\W{{0,3}}:|^\W{{0,4}}CLIP\s*\d+\b|\Z)")
_CLIP = re.compile(r"(?ims)^\W{0,4}CLIP\s*(\d+)\b([^\n]*)$(.*?)(?=^\W{0,4}CLIP\s*\d+\b|\Z)")
_FIELDS = ("start", "action", "camera", "end", "sound")
_FIELD = re.compile(rf"(?ims)^\W{{0,4}}({'|'.join(_FIELDS)})\W{{0,3}}:[ \t*]*(.*?)(?=^\W{{0,4}}(?:{'|'.join(_FIELDS)})\W{{0,3}}:|\Z)")
# the story goes into every clip, so a view named there would hold the camera in place for the whole video
_VIEW = re.compile(r"(?i)\b(camera|close[- ]?ups?|(wide|medium|full|tracking|establishing) (shot|view|angle)|framing|framed|zoom\w*|dolly\w*|point of view)\b")
# the start and the camera line must agree on the height; a chest-height camera under an overhead start draws both
_HIGH = re.compile(r"(?i)\b(?:overhead|from above|high above|from high|high[- ]angle|top[- ]down|bird'?s[- ]eye|looking down|over (?:his|her|their) head)\b")
_EYE = re.compile(r"(?i)\b(?:chest height|eye[- ]level|at eye level)\b")
_MOTION = re.compile(r"(?i)\b(?:orbit\w*|moving|camera moves?|moves? (?:around|along|with|in)|pans?|tracks?|tracking|arcs?|circles?|drift\w*|follows?|dolly|steadicam)\b")


# a place that changes or time that jumps is the only reason a clip may open on a new shot
# a reference backdrop leaking into PLACE: the prompt has to name it, or the place is invented
_BACKDROP = re.compile(r"(?i)\b(?:pool|garden|outdoors?|backdrop|studio|plain (?:grey |gray )?wall|photo studio|patio|terrace|lawn)\b")
_CUT_ASKED = re.compile(r"(?i)\b(cuts?|later|meanwhile|next (day|morning|evening|night|scene)|new scene|scene \d|elsewhere|switch(es|ing)? to|flashback|montage)\b")

# what a request states, cut to its fact-bearing words: the plan check looks for each in the written clips
_STOP = set("""a an the of to in on at and or with her his hers she he is are be as it its their them they there this that these those by for from but one each also very into over under while which who
then other another keep keeps unchanged change put make makes give gives seen picture image photo video scene shot view hold holds holding wear wears wearing
reference references ref int much than him herself himself""".split())
_CLAUSE = re.compile(r"\s*\n\s*|(?<=[.!?])\s+|(?<=[.!?][\"”])\s+|[,;:]\s+(?![^\"]*\"[^\"]*(?:\"[^\"]*\"[^\"]*)*$)|\s+and\s+(?=(?:a|an|the|she|he|her|his|one|two|three|four|five|six)\b)")
# the headings, list marks and line labels of a structured request organise it and state nothing
_LAYOUT = re.compile(r"(?m)^\s*(?:(?:-|\d+\.)\s+)?(?:[A-Z][A-Za-z ]{0,30}:(?:\s+|$))?")
# a clause that rules something out is no fact the prompt has to state
_RULED_OUT = re.compile(r"(?i)\b(?:no|not|never|nobody|nothing|without|avoid|don't)\b")
# colours, counts and sides: the words a plan most easily swaps
_VALUES = [dict.fromkeys(group.split()) for group in
           ("red orange yellow green blue navy purple pink black white grey gray brown silver gold golden ginger blonde", "two three four five six seven eight nine ten", "left right")]


def _content(text):
    """The words that carry a fact, cut to a rough stem: "pushes slowly" and "slow push" are the same two."""
    return {re.sub(r"(?<=...)(?:ing|ly|es|ed|s)$", "", word)[:5] for word in re.findall(r"[a-z0-9]+", text.lower()) if word not in _STOP}


def _parts(request):
    """The request cut into the clauses that each state something."""
    pieces = (piece.strip(" .") for piece in _CLAUSE.split(_LAYOUT.sub("", request)))
    return [piece for piece in pieces if _content(piece) and not _RULED_OUT.search(piece)]


def clip_lengths(seconds, slice_seconds):
    """The video cut into equal clips no longer than the slice asked for."""
    count = max(1, math.ceil(seconds / slice_seconds - .01))
    return [round(seconds / count, 2)] * count


def without_views(story):
    """The story without the sentences that set a camera view."""
    return " ".join(sentence for sentence in re.split(r"(?<=[.!?])\s+", story) if not _VIEW.search(sentence))


def story_of(planned):
    """What goes into every clip."""
    return "\n".join(planned[name] for name in ("characters", "place", "look") if planned.get(name))


def parse(reply, lengths, cuts=True):
    """(plan, what is wrong with it) of the writer's reply, or None when it did not give one block with an action per clip."""
    found = _CLIP.findall(reply)
    if [int(number) for number, _, _ in found] != list(range(1, len(lengths) + 1)):
        return None
    parts, faults, ending = [], [], ""
    for (number, heading, body), seconds in zip(found, lengths):
        fields = {name.lower(): text.strip() for name, text in _FIELD.findall(body)}
        action = fields.get("action") or (body.strip() if not fields else "")
        if not action:
            return None
        cut = cuts and int(number) > 1 and bool(re.search(r"(?i)\bCUT\b", heading))
        missing = [name for name in ("start", "action", "camera", "end") if not fields.get(name)]
        if missing:
            faults.append(f"clip {number} has no {', '.join(missing)} line")
        if len(action.split()) < 5 * min(seconds, 8):
            faults.append(f"the action of clip {number} is too short; describe it step by step")
        start, camera = fields.get("start", ""), fields.get("camera", "")
        if (_HIGH.search(start) and _EYE.search(camera)) or (_EYE.search(start) and _HIGH.search(camera)):
            faults.append(f"clip {number}: the camera line gives another height than its start")
        # a continued clip opens on the very words the one before ended on, so the two cannot drift apart
        opening = ending if ending and not cut else fields.get("start", "")
        lines = [f"{'First frame, already so and not acted out again' if int(number) > 1 and not cut else 'Opens on'}: {opening}" if opening else "", action,
                 f"Camera: {fields['camera']}" if fields.get("camera") else "", f"Ends on: {fields['end']}" if fields.get("end") else ""]
        part = {"text": "\n".join(line for line in lines if line), "seconds": seconds, "source": "idea"}
        if cut:
            part["new_scene"] = True
        if fields.get("sound"):
            part["sound"] = fields["sound"]
        parts.append(part)
        ending = fields.get("end", "")
    planned = {name.lower(): text.strip() for name, text in _HEADER.findall(reply)}
    missing = [name.upper() for name in ("about", "characters", "place", "look", "soundscape") if not planned.get(name)]
    if missing:
        faults.append(f"{', '.join(missing)} missing")
    if _VIEW.search(story_of(planned)):
        faults.append("CHARACTERS, PLACE or LOOK describe a camera view; keep every view in the clips")
    described = (line.split(":", 1) for line in planned.get("references", "").splitlines() if ":" in line)
    planned["references"] = {name.strip(" -*\"<>").lower(): text.strip() for name, text in described if text.strip()}
    if planned.get("music", "").strip(" .").upper() in ("N/A", "NONE", "NO MUSIC"):
        planned["music"] = "N/A"
    return dict(planned, parts=parts), faults


REVIEW = """You check one shooting plan against the user's video prompt as a director checks their own shot list. Read the prompt first, then the plan, and name what the plan fails to carry: an instruction, action, person, prop, place, spoken line, camera move, look or act the prompt asks for that no clip or story line states.
A natural stage direction added for continuity is not a loss, and a synonym, a tighter wording or a detail placed in the clip where it happens still carries it.
A plan that states the fact in other words carries it, and instructions about which reference picture shows whom or which body part to copy are carried by the CHARACTERS and REFERENCE lines: do not ask for the prompt's exact phrase.
Reply with one line per missing thing, each quoting the prompt's own words; reply NONE only when nothing is lost."""


def _plan_text(planned):
    """The whole plan as the reviewer reads it: story, references, clips and sound."""
    shown = "\n".join(f"{name.upper()}: {planned[name]}" for name in ("about", "characters", "place", "look") if planned.get(name))
    refs = "\n".join(f"REFERENCE {name}: {text}" for name, text in (planned.get("references") or {}).items())
    clips = "\n".join(f"CLIP {number}:\n{part['text']}" + (f"\nsound: {part['sound']}" if part.get("sound") else "")
                      for number, part in enumerate(planned["parts"], 1))
    return f"{shown}\n{refs}\n{clips}\nsoundscape: {planned.get('soundscape', '')}"


def _covered_by(part, text):
    """Share of the clause's words the plan states anywhere, synonyms and shared stems counting as the word."""
    wanted, have = _content(part), _content(text)
    if not wanted:
        return 1.0
    for group in _FACT_SYNONYMS:
        stems = set().union(*(_content(word) for word in group))
        if wanted & stems and have & stems:
            wanted -= stems
    # "over" is carried by "overhead" and "body" by "bodies": five-letter stems share their first three
    stated = {word for word in wanted if word in have or any(word[:3] == other[:3] for other in have)}
    return 1.0 if not wanted else 1 - len(wanted - stated) / len(wanted)


def left_out(script, planned):
    """What of the video prompt the plan does not carry: (spoken lines outside the whole plan, clauses stated by less than half,
    word-level facts that need no judgement)."""
    text = "\n".join(part["text"] for part in planned["parts"]) + "\n" + story_of(planned) + "\n" + planned.get("about", "") + "\n" + planned.get("soundscape", "")
    text += "\n" + "\n".join(f"{name}: {value}" for name, value in (planned.get("references") or {}).items())
    for part in planned["parts"]:
        text += "\n" + part.get("sound", "")
    lines = [line for line in re.findall(r'["\u201c]([^"\u201d\n]{2,})["\u201d]', script) if line.strip(" .,!?").lower() not in text.lower()]
    missing = [part for part in _parts(script) if len(_content(part)) >= 2 and _covered_by(part, text) < .55]
    # word-level facts that drown in a longer clause, and an angle either class names: no model judgement needed
    checked = []
    for group in _VALUES:
        for value in group:
            if re.search(rf"\b{value}", script, re.I) and not re.search(rf"\b{value}", text, re.I):
                checked.append(f'the word "{value}"')
    for pattern, label in ((_HIGH, "overhead or from above"), (_EYE, "chest or eye height")):
        hit = pattern.search(script)
        if hit and not pattern.search(text):
            checked.append(f'the camera "{hit.group(0)}" ({label})')
    motion = _MOTION.search(script)
    if motion and not _MOTION.search(text):
        checked.append(f'the moving camera "{motion.group(0)}"')
    return lines, list(dict.fromkeys(missing)), checked


def confirmed_lost(script, planned, suspects, encoder, service, model, seed, options):
    """What the writer itself still sees missing when it rereads the prompt against its own plan (the code suspects lead the review)."""
    candidates = "\n".join(f"- {part}" for part in suspects[:8])
    question = (f"Video prompt:\n{script}\n\nPlan:\n{_plan_text(planned)}\n"
                + (f"\nThe code already suspects these; check them too:\n{candidates}\n" if candidates else ""))
    # keep the cheap review on the quant the plan just ran on instead of swapping the 9 GB Q8 back in
    reviewed = dict(model, quantization="q4") if model.get("source") == "GGUF" and model.get("quantization") in (None, "", "auto") else model
    answer, _ = _write(encoder, service, reviewed, REVIEW, question, [], None, seed, 600, 0.0, False, .9, 20, 1.05, .4, 512)
    if answer.strip().strip(".!").upper() in ("NONE", "N/A"):
        return []
    kept = [" ".join(line.split()) for line in answer.splitlines() if line.strip(" -*\t") and line.strip().strip(".!").upper() not in ("NONE", "N/A")]
    return (kept or suspects)[:8]


def fix_camera(parts, script):
    """The clip writer follows the part's Camera line: put a height or a move the prompt names back into it, part by part."""
    move = "slow high-angle orbit around the pair" if _HIGH.search(script) else \
           "slow orbit at chest height around the pair" if _EYE.search(script) else "slow continuous orbit around the pair, both bodies fully in frame"
    for part in parts:
        cameras = "\n".join(line for line in part["text"].splitlines() if line.startswith("Camera:"))
        if _MOTION.search(script) and not _MOTION.search(cameras):
            part["text"] = re.sub(r"(?m)^Camera: .*$", f"Camera: {move}.", part["text"])
        elif _HIGH.search(script) and not _HIGH.search(cameras):
            part["text"] = re.sub(r"(?m)^Camera: .*$", "Camera: static high-angle shot from above.", part["text"])
        elif _EYE.search(script) and not _EYE.search(cameras):
            part["text"] = re.sub(r"(?m)^Camera: .*$", "Camera: static shot at chest height.", part["text"])


def _writer(pipe, writer_model):
    """The writer model the Director's settings pick: the wired one, or the one the pipe names, with the API choice over it."""
    model = writer_model or writer_from_pipe(pipe)
    if model is None:
        raise ValueError("Pick a writer model in the Director's settings.")
    choice = pipe["settings"].get("writer_llm") or {}
    model = dict(model)
    model.update({name: choice.get(name, model.get(name)) for name in ("llm_backend", "api_url", "api_key", "api_type", "api_model", "api_model_custom")})
    if model.get("llm_backend") != "api" and not model.get("source"):
        raise ValueError("Pick a writer model in the Director's settings.")
    return model


def describe(pipe, image, instruction, seed, writer_model):
    """One answer of the writer about one picture, such as a character description."""
    model, options, service = _writer(pipe, writer_model), pipe["settings"].get("writer_options", {}), _services()
    encoder = service.SAMURAI_PromptEnhancer()
    encoder.resident = {}
    try:
        reply, _ = _write(encoder, service, model, "You describe pictures exactly as asked, with nothing else in the reply.", instruction, [image], None,
                          seed % (2**32 - 1) or 1, 768, .3, False, options.get("top_p", .95), options.get("top_k", 20),
                          options.get("repetition_penalty", 1.05), options.get("presence_penalty", .4), 0)
    finally:
        encoder.release()
    return " ".join(reply.split()).strip().rstrip(".")


def write(pipe, auto, lengths, assets, seed, rejected, writer_model):
    """The plan from the writer model: asked again until the reply has the right clips."""
    model = _writer(pipe, writer_model)
    options = pipe["settings"].get("writer_options", {})
    request = [f"Clips: {len(lengths)}, each about {lengths[0]:g} seconds, {sum(lengths):g} seconds in all."]
    if pipe["settings"]["parts"].get("story"):
        request.append("Holds for the whole video: " + pipe["settings"]["parts"]["story"])
    if assets:
        request.append("Reference material, call people and things by these names:\n" + "\n".join(assets))
    request.append("Video prompt:\n" + auto["script"].strip())
    avoid = (pipe["settings"].get("prompt", {}).get("avoid") or "").strip()
    if avoid:
        request.append(negatives_rule(avoid))
    # each act the prompt names, in its order: a small writer otherwise stages a blowjob like cunnilingus
    acts = dict.fromkeys(label for clause in re.split(r"(?i)\bthen\b|[.;]", auto["script"]) if (label := _named_act(clause, "h3")))
    if acts:
        request.append(_POSITION_REFERENCE.strip() + "\n" + "\n\n".join(_action_text(f"h3: {label}", ("", "", ""), "", "auto") for label in acts))
    if _CUMSHOT.search(auto["script"]):
        request.append(_CUMSHOT_NOTE.strip())
    if rejected:
        request.append(rejected)
    service = _services()
    images = [image for image in pipe["artifacts"].get("reference_images") or []][:3]
    encoder = service.SAMURAI_PromptEnhancer()
    encoder.resident = {}
    best, wrong = None, ""
    try:
        described = pipe["settings"].get("references", {}).get("descriptions", [])
        people = _people(encoder, service, model, pipe["artifacts"].get("reference_images") or [], described, seed % (2**32 - 1) or 1)
        if people:
            names = {entry["index"]: entry["name"] for entry in described if entry.get("kind") == "image"}
            request.append("How the people in the reference pictures look, checked. Take skin, hair, eyes and marks from here word for word, except where the video prompt says otherwise:\n"
                           + "\n".join(f"{names.get(number, f'Picture {number}')}: {facts}" for number, facts in people.items()))
        for attempt in range(3):
            reply, _ = _write(encoder, service, model, SYSTEM, "\n\n".join(request) + wrong, images, None,
                              (seed + attempt) % (2**32 - 1) or 1, max(options.get("max_tokens", 4096), 450 * len(lengths)), options.get("temperature", .6),
                              options.get("thinking") == "on" and attempt == 0,
                              options.get("top_p", .95), options.get("top_k", 20), options.get("repetition_penalty", 1.05), options.get("presence_penalty", .4),
                              options.get("thinking_tokens", 1024))
            # a small writer marks a cut where the camera only has to move, which is seen as a jump in the video
            planned = parse(reply, lengths, bool(_CUT_ASKED.search(auto["script"])))
            faults = [f"it did not come back as {len(lengths)} clips"]
            if planned:
                lines, suspects, checked = left_out(auto["script"], planned[0])
                backdrop = _BACKDROP.search(planned[0].get("place", ""))
                place_faults = [f'the PLACE "{backdrop.group(0)}" comes from the reference backdrop; the prompt never names it, so set the video in a fitting room'] \
                    if backdrop and not re.search(rf"(?i)\b{re.escape(backdrop.group(0))}", auto["script"]) else []
                try:
                    lost = confirmed_lost(auto["script"], planned[0], suspects, encoder, service, model, (seed + 7919 + attempt) % (2**32 - 1), options)
                except Exception:  # a reviewer that cannot run must not cost the plan
                    lost = suspects
                faults = planned[1] + place_faults + [f'the spoken line "{line}" is in no clip\'s action' for line in lines] + (
                    [f"instruction not carried: {part}" for part in lost] if lost else [])
                # every lost instruction counts, so a plan that loses a whole act never beats one with two small faults;
                # a word-level nit alone never costs a rewrite, it only ties-breaks between plans
                score = len(planned[1]) + len(place_faults) + len(lines) + len(lost) + len(checked)
                if best is None or score < best[2]:
                    best = planned[0], faults, score
                # a rewrite that does not improve on the second attempt will not improve on the third
                elif attempt:
                    break
            if not faults:
                break
            wrong = ("\n\nYour last reply was not usable: " + "; ".join(faults)
                     + ". Check the plan against the video prompt: did you lose any instruction, person, prop, place or line? Keep every one, in the clip where it happens.")
            if attempt < 2:
                say(f"asking the writer for the plan again: {'; '.join(faults)}.")
    finally:
        encoder.release()
    if best:
        planned, script = best[0], auto["script"]
        fix_camera(planned["parts"], script)
        for name in ("characters", "place", "look"):
            planned[name] = without_views(planned.get(name, ""))
        # the clip writer would take sweat or drool from the plan as asked for
        planned["characters"] = _drop_unasked_liquids(planned["characters"], script, False)
        for part in planned["parts"]:
            part["text"] = _drop_unasked_liquids(part["text"], script, False)
        # the clip writer takes the plan as the request, so what the plan invents is cut here
        if _EXPLICIT.search(script) and not _GARMENT.search(script):
            planned["characters"] = _drop_clauses(planned["characters"], _GARMENT)
            for part in planned["parts"]:
                part["text"] = _drop_clauses(part["text"], _GARMENT)
        heard = {word.lower() for word in _AMBIENT_SOURCE.findall(script + " " + planned["place"])}
        invented = {word.lower() for word in _AMBIENT_SOURCE.findall(" ".join([planned.get("soundscape", "")] + [part.get("sound", "") for part in planned["parts"]]))} - heard
        if invented:
            sources = re.compile(r"(?i)\b(?:" + "|".join(map(re.escape, sorted(invented))) + r")\b")
            planned["soundscape"] = _drop_clauses(planned.get("soundscape", ""), sources)
            for part in planned["parts"]:
                if part.get("sound"):
                    part["sound"] = _drop_clauses(part["sound"], sources)
        return planned
    raise ValueError(f"The writer model could not split the video into {len(lengths)} parts. Use fewer clips, a stronger writer, or raise its max_tokens.")


def plan(node_id, pipe, auto, assets, seed, writer_model, progress_text=True):
    """The plan of the whole video, approved on the page when it is asked to be."""
    lengths = clip_lengths(float(auto.get("seconds", 60)), float(auto.get("slice", 8)))
    open_page = node_id is not None and h3_runs.watched()
    asks, checks = auto.get("ask_plan", False) and open_page, auto.get("chat_check", False) and open_page
    sent_back = 0
    seed, rejected = seed % (2**32 - 1), ""
    while True:
        if node_id is not None and progress_text:
            PromptServer.instance.send_progress_text(f"Planning {len(lengths)} parts", node_id)
        planned = write(pipe, auto, lengths, assets, seed, rejected, writer_model)
        if not asks and not checks:
            return planned
        reply = h3_runs.ask(node_id, {"stage": "plan", "ask_user": asks, **planned, **({"check": {"idea": auto["script"], "rewrites": h3_runs.CHAT_REWRITES - sent_back}} if checks else {})},
                            None if asks else {"action": "approve", "plan": planned})
        if reply["action"] == "approve":
            return reply["plan"]
        if reply["action"] != "rewrite":
            raise comfy.model_management.InterruptProcessingException()
        sent_back += reply.get("by") == "chat"
        seed = random.getrandbits(31)
        shown = "\n".join(f"{name.upper()}: {planned[name]}" for name in ("about", "characters", "place", "look") if planned.get(name))
        clips = "\n".join(f"CLIP {number}:\n{part['text']}" for number, part in enumerate(planned["parts"], 1))
        rejected = h3_runs.criticism("plan", f"{shown}\n{clips}", reply.get("change", ""))

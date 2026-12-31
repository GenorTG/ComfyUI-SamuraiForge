"""Action and camera presets of the H3 Idea node (NSFW): a position or solo act with who is who, and a camera angle, become a brief for the prompt writer.

{A} and {B} stand for the two people (a picture such as <Picture 1> in reference mode, or words). Only the arrangement of the bodies is written here; the
prompt writer's video template turns it into a full video prompt, for one clip or spread over the parts.

The presets live in presets/actions/h3_actions.json and in the gitignored h3_actions_extra.json."""

RULES = """# Coherence rules for this video (mandatory, they override the template where they conflict)
1. One continuous shot from the fixed camera. Write exactly one [Shot 1], no other shot labels, no cuts, and no timestamps at all inside the shot: use "then", "after a moment", "as", "meanwhile" instead of 00:0X.
2. Camera: the framing from the camera line, chosen so every subject is fully in frame and every face is visible, except a POV line: a POV is strict, it is the named person's eyes for the whole clip, only their hands, forearms, chest or thighs enter the frame, their face never appears (except in a mirror), and the other person stays in view. At most one slow, small camera move in the whole clip (a slight drift or pan). Never zoom, push in, pull out, rack focus, whip, or cut to a detail. Never end on a close-up or on an empty part of the room.
3. The act is already under way in the first sentence: the bodies are already in the arrangement, the genitals, hands or mouths are already in contact, and the movement starts immediately. No walking in, no undressing, no arranging limbs, except for a striptease.
4. Layout: state where each subject is in the frame (left, right, foreground, background), which way each faces, and which body parts point to the camera. Keep that layout for the whole clip: nobody turns around, swaps places, changes pose or leaves unless the action says so.
5. Motion and contact: name the contact and the rhythm ("his hips thrust into her at a steady pace, about one stroke per second", "her mouth slides up and down the shaft"), then vary the speed and weight while the strokes stay short and the bodies stay joined. One person drives the strokes; the other body is only rocked by them. Describe the motion once, do not repeat it every sentence, and keep it running to the final second. Fill the clip with at least eight changes of movement, reaction, breathing and sound; the detailed description runs long: at least 900 words, more when the clip needs it.
6. Bodies: each person has one head, two arms and two legs. Say where each hand and each leg is (for example "her hands rest on his chest", "his hands hold her hips"). Describe only what the camera can see; parts hidden by the pose are not described. Bodies never pass through each other or through furniture.
7. Contact must be physically possible for the arrangement. Follow the arrangement and subject roles literally; never invent another position or swap the roles. The action names the orifice: keep exactly that one for the whole clip. In a vaginal act the anus is never entered, in an anal act the vagina is never entered; the other hole stays visible and empty. Show the penis held inside the named hole for the whole clip, the grip of the opening, and the wetness or lube. If a reference picture shows the other act, the written action wins.
8. The penis is erect from the first frame, whatever the reference picture shows.
9. Sound is half the clip: every thrust has an audible skin slap and a wet squelch or suction as the shaft moves, the bed or furniture creaks with the rhythm, and breathing, moans and broken words follow the pace. Voices are breathy, interrupted by breath and gasps, never a flat recital. Overall soundscape names, in order: room tone, body impact, wet penetration, breath and voice, and the small sounds of hands, sheets or lube. No music unless asked.
10. No garment from a reference picture is worn in the act: everyone is naked from the first frame. A striptease is the only exception and starts dressed.
11. Write plain present tense with concrete visible facts: no statements about quality, no lines about what is absent, no stage directions."""
from .v2 import action_store

FAMILY = "h3"
ACTION_CATEGORIES = action_store.categories(FAMILY)


PENETRATIVE_PREFIXES = ("Position",)
NON_PENETRATIVE = ("Position - footjob", "Position - intercrural, between the thighs", "Position - standing 69", "Position - scissoring")
PENETRATION_MODES = ("vaginal", "anal")


def penetration_modes(label):
    try:
        forced = action_store.get(FAMILY, label)["penetration"]
    except KeyError:  # the field can carry the brief's text instead of a preset label
        forced = "" if label.startswith("Position - ") else None
        if forced is None:
            return []
    if forced == "none":
        return []
    if forced in PENETRATION_MODES:
        return [forced]
    if label.startswith(PENETRATIVE_PREFIXES) and label not in NON_PENETRATIVE:
        return list(PENETRATION_MODES)
    return []



def with_penetration(text, mode):
    if mode == "anal":
        for old, new in (("vagina", "anus"), ("vaginal", "anal"), ("vulva", "anus")):
            text = text.replace(old, new)
    elif mode == "vaginal":
        for old, new in (("anus", "vagina"), ("anal", "vaginal"), ("anally", "vaginally")):
            text = text.replace(old, new)
    return text


def action_category(label):
    return action_store.get(FAMILY, label)["category"]


CAMERAS = {
    "POV (the viewer is B)": "STRICT POV of {B}: the camera IS {B}'s eyes, at eye height, tilted down along {B}'s own body. {B}'s chest, stomach and hips stay visible across the lower third of the frame, and {B}'s hands, forearms or thighs may enter it. {A} stays at arm's length with the whole torso and hips in frame, the contact visible, and {A}'s whole head and face fully inside the upper part of the frame, with headroom above the crown; never crop the head. {B}'s own genitals stay as they are. Never show {B}'s face (only in a mirror), never cut away from this angle. Keep it medium-wide, not a macro close-up. The viewpoint holder's belly and pubic mound stay low in the foreground and must not hide the join.",
    "POV (the viewer is A)": "STRICT POV of {A}: the camera IS {A}'s eyes, at eye height, tilted down along {A}'s own body. {A}'s chest, stomach and hips stay visible across the lower third of the frame, and {A}'s hands, forearms or thighs may enter it. {B} stays at arm's length with the whole torso and hips in frame, the contact visible, and {B}'s whole head and face fully inside the upper part of the frame, with headroom above the crown; never crop the head. {A}'s own genitals stay as they are. Never show {A}'s face (only in a mirror), never cut away from this angle. Keep it medium-wide, not a macro close-up. The viewpoint holder's belly and pubic mound stay low in the foreground and must not hide the join.",
    "side view, full bodies": "A still camera at chest height, side-on to the people, both bodies in frame.",
    "from behind": "The camera is behind the people, looking at the action from behind.",
    "side view, close on the hips": "A still camera at hip height, side-on to the people and close: the joined hips fill the lower half of the frame so the shaft is seen in profile going into the body, and both faces stay in the upper half.",
    "front view": "A still camera at chest height facing the person or people from the front, the whole body in frame, the face visible.",
    "close-up on the action": "A close-up on the action and the bodies' contact, with faces visible when the camera moves up.",
    "wide shot": "A wide shot of the whole room and both bodies.",
    "high angle, looking down": "A high camera looking down on the people.",
    "low angle, looking up": "A low camera looking up at the people.",
    "over the shoulder": "Over the shoulder of one person, looking at the other.",
    "handheld": "A handheld camera with slight natural movement.",
    "static, locked off": "A static, locked-off camera that does not move.",
    "slow orbit": "The camera moves slowly around the people.",
}

# the scrotum gets drawn with a slit or folds like a vulva when the clip never says what it is
SCROTUM = "His scrotum is a loose rounded pouch of wrinkled skin hanging below the base of the shaft with two testicles inside; it swings back and forth under the shaft with every stroke."
MALE_ANCHOR = "Anatomy anchors: the shaft grows out of his pubic hair at the base of his belly, thick and firm, and moves with his hips. " + SCROTUM
CONTACT_SOLO = ("touching", "masturbat", "toy", "jerking", "female,", "male,")
SOLO_CAMERAS = ("POV (the viewer is B)", "POV (the viewer is A)")
NO_ACTION = "(none)"
ANY_CAMERA = "(writer's choice)"


def roles(label):
    """The role texts of an action, in subject order."""
    return [role["role"] for role in action_store.get(FAMILY, label)["roles"]]


def labels():
    return action_store.labels(FAMILY)


def actions():
    """Every H3 preset, label -> entry."""
    return action_store.merged(FAMILY)


def _role_text(role):
    """The role without the repeated gender prefix, for display next to the gender label."""
    for prefix in ("the first female", "the second female", "the first woman", "the second woman",
                   "the female", "the male", "the woman", "the man", "the person"):
        if role == prefix:
            return "solo"
        if role.startswith(prefix + " "):
            return role[len(prefix) + 1:]
    return role


def role_info(label):
    """The role texts with the gender that decides the subject pickers."""
    return [{"gender": role["gender"], "role": _role_text(role['role'])} for role in action_store.get(FAMILY, label)["roles"]]


def stages_for(label):
    """How many bodies the action needs: 1 (solo) or 2."""
    return len(action_store.get(FAMILY, label)["roles"])


def aspect(label):
    """Recommended frame shape for this arrangement."""
    return action_store.get(FAMILY, label)["aspect"]


def stage(index, total):
    """What this part of a long video shows of the action."""
    if total == 1:
        return ""
    if index == 0:
        return f"This is part {index + 1} of {total} of the action: the lead-in, getting into position and the build-up."
    if index == total - 1:
        return f"This is part {index + 1} of {total} of the action: the peak and the end, then a short calm moment."
    return f"This is part {index + 1} of {total} of the action: the main action, changing the pace and the camera framing from the previous part."


def _role_name(genders, index):
    """A readable name for a subject role, numbered when both roles share a sex."""
    gender = "male" if genders[index] == "male" else "female"
    same = [i for i, candidate in enumerate(genders) if candidate == gender]
    return f"the {('first', 'second', 'third')[same.index(index)]} {gender}" if len(same) > 1 else f"the {gender}"


def subject_names(label):
    """The readable names of an action's subjects, in role order."""
    genders = [role["gender"] for role in action_store.get(FAMILY, label)["roles"]]
    return [_role_name(genders, index) for index in range(len(genders))]


POV_B = "POV (the viewer is B)"
POV_A = "POV (the viewer is A)"
CLOSE = "close-up on the action"
SIDE = "side view, full bodies"
HIPS = "side view, close on the hips"
FRONT = "front view"
LOW = "low angle, looking up"
HIGH = "high angle, looking down"
BEHIND = "from behind"
OVER = "over the shoulder"


def cameras(label):
    """Useful camera picks for this arrangement, clearest first; POV still fully supported."""
    if label.startswith("Solo"):
        return [FRONT, SIDE, LOW, HIGH, CLOSE]
    if label.startswith("Oral"):
        # the POV text looks down one's own body at a partner at arm's length: wrong for someone kneeling to give oral, so it is not the default
        return [SIDE, CLOSE, POV_A, POV_B]
    if "anal" in label.lower():
        return [SIDE, CLOSE, BEHIND, POV_B, HIGH]
    if label.startswith("Hands"):
        return [CLOSE, POV_B, SIDE, FRONT]
    if "from behind" in label.lower() or "doggy" in label.lower() or "spooning" in label.lower():
        return [SIDE, CLOSE, BEHIND, POV_B]
    if "on top" in label.lower() or "cowgirl" in label.lower():
        return [SIDE, LOW, POV_A, POV_B, FRONT]
    return [SIDE, CLOSE, POV_A, POV_B, FRONT]


def default_camera(label):
    """The framing used when the camera is left to the writer: both bodies and faces in one still frame."""
    if stages_for(label) == 1:
        return FRONT
    return cameras(label)[0]


def brief(label, camera, subjects, notes="", penetration="vaginal"):
    """The text the prompt writer gets for one chosen action: who is who, the arrangement and the camera. `subjects` are three descriptions (the third may be empty)."""
    entry = action_store.get(FAMILY, label)
    counts = len(entry["roles"])
    genders = [role["gender"] for role in entry["roles"]]
    names = [_role_name(genders, index) for index in range(counts)]
    a, b = "Subject 1", "Subject 2"
    ratio = aspect(label)
    shape = "portrait" if ratio == "9:16" else "landscape"
    lines = [
        f"Action preset: {label}.",
        f"Action: {with_penetration(entry['brief'], penetration).format(A=a, B=b)}",
    ]
    camera = default_camera(label) if camera == ANY_CAMERA else camera
    if camera in CAMERAS and not (counts == 1 and camera in SOLO_CAMERAS):
        lines.append(f"Camera: {CAMERAS[camera].format(A=a, B=b)}")
        if camera.startswith("POV"):
            lines.append("The POV viewpoint holder's face never appears; their chest, stomach and hips stay in the lower third, their belly and pubic mound stay low enough not to hide the join, the framing stays medium-wide, and the other person's whole head and face stay fully inside the upper part of the frame with clear headroom and no crop.")
        if camera.startswith("POV") and penetration_modes(label):
            target = a if camera == POV_B else b
            join = f"{target}'s anus" if penetration == "anal" else f"{target}'s vulva: the labia part and wrap the shaft at the entry"
            lines.append(f"The shaft is rooted in the viewpoint holder's pubic hair at the bottom edge of the frame and its whole visible length runs straight into {join}, one glans only at the far end.")
            lines.append("In POV the shaft comes in from the bottom edge: angle the hips and lift the shaft so it enters the named hole; the other hole stays empty and beside it.")
    # the join, anatomy and stroke lines describe penetration: only a penetrative action gets them
    penetrative = bool(penetration_modes(label))
    contact = counts == 2 or any(word in label.lower() for word in CONTACT_SOLO)
    # a genital is named only when the action involves it: a listed vulva gets described even in an oral clip
    his = "male" in genders and (penetrative or counts == 1 or any(word in label.lower() for word in ("blowjob", "deepthroat", "handjob", "titfuck", "69", "footjob", "intercrural", "mutual")))
    lines.append("This action is exactly what happens, from the first second to the last; the notes only give the setting, the looks, the nudity and the mood.")
    if contact:
        lines.append("The act is already in progress in the first sentence: the genitals, hands or mouths are already in contact and moving; no setup.")
    if penetrative:
        lines += ["The join is the sharpest, most legible point of the frame: who goes into which hole, with the surrounding skin tight around it.",
            "Anatomy anchors: the base of the shaft leaves his pubic hair and the balls hang under it as two separate ovals, never a second opening; her vulva stays compact and the labia grip the shaft without swelling around it."]
    elif counts == 2:
        lines.append("The contact is the sharpest, most legible point of the frame: who touches or takes what, with the surrounding skin tight around it.")
    if his and not penetrative:
        lines.append(MALE_ANCHOR)
    elif penetrative and "male" in genders:
        lines.append(SCROTUM)
    lines.append(f"Recommended aspect ratio: {ratio} ({shape}). Keep the framing steady for the whole clip.")
    if penetrative:
        lines += ["His hips drive the shaft, they are one piece: the penis is of average length, in proportion to his body, and most of it stays inside her; the stroke is short and her body takes each push. The shaft keeps one fixed length and never floats or bends like a separate object. His scrotum hangs under the shaft against her body, never over her belly. The clip opens with the penis already inside her: there is no approach and no insertion.",
            "Motion: one continuous short stroke at a steady rhythm in that same framing. The penis stays inside the named hole for the whole clip and only a short length near its base shows between the bodies; on every push his pelvis meets hers. One person drives the strokes and the receiving body is rocked a little by each one. Tell each stroke by the push in and the bodies meeting; the way back and the glans are not written."]
    elif contact:
        lines.append("Motion beats: play the clip as three clear beats in that same framing, following this action's own motion at one steady rhythm; hands, mouths and bodies stay attached to their owners.")
    lines.append("Write at least 900 words in the detailed description, one continuous shot covering the whole clip beat by beat.")
    for index, (role, who) in enumerate(zip(entry["roles"], subjects), start=1):
        lines.append(f"Subject {index} is {names[index - 1]} ({_role_text(role['role'])}): {who}")
    lines.append("Only Subject 1 and Subject 2 appear in the video." if counts == 2 else "Only Subject 1 appears in the video.")
    if counts == 2:
        anatomy = []
        text = label.lower()
        her = penetrative or any(word in text for word in ("cunnilingus", "69", "face sitting", "fingering", "scissor", "mutual"))
        for index, gender in enumerate(genders, start=1):
            if gender == "female":
                anatomy.append(f"Subject {index} is female{': vulva, vagina and clitoris' if her else ''}")
            elif gender == "male":
                anatomy.append(f"Subject {index} is male{': erect penis and balls' if his else ''}")
        if anatomy:
            lines.append("; ".join(anatomy) + ".")
        if "female" in genders and "male" in genders:
            woman = genders.index("female") + 1
            man = genders.index("male") + 1
            if penetrative:
                lines.append(f"The penis is Subject {man}\'s and it goes into Subject {woman}.")
            lines.append(f"The penis base stays attached between Subject {man}\'s hips, so the shaft emerges from his body; it is never a separate object, never floats and is never pasted over the bodies.")
    if counts == 1:
        if subjects[1]:
            lines.append(f"Attached reference only, not in the video: Subject 2 ({subjects[1]}). Use it for anatomy and scale only; it is not a separate object.")
        if subjects[2]:
            lines.append(subjects[2] if subjects[2].startswith("The other attached") else f"Attached reference only, not in the video: Subject 3 ({subjects[2]}).")
        lines.append("Subject 1 is the only body in the scene; only Subject 1's genitals are described. The extra reference pictures are anatomy examples, never a second body.")
        if genders[0] == "male":
            lines.append("Subject 1 is male: use his penis and balls. If the reference picture shows a female, describe her with a penis.")
        else:
            lines.append("Subject 1 is female in the reference: use her vulva, labia, clitoris and vagina.")
    elif counts == 2 and subjects[2]:
        if subjects[2].startswith("The other attached"):
            lines.append(subjects[2])
        else:
            lines.append(f"Subject 3 is also in the video, not part of the action: {subjects[2]}")
    if penetration_modes(label) or "Oral" in label or "Hands" in label:
        lines.append("Audio: audible skin slap on each stroke, wet squelch or suction at the point of contact, breathing and broken breathy moans that follow the rhythm; voices are breathy and interrupted by gasps, never flat.")
    if penetration_modes(label):
        rear = camera in (BEHIND, OVER) or any(word in label.lower() for word in ("from behind", "doggy", "prone", "spooning"))
        if penetration == "anal":
            lines.append("PENETRATION: ANAL SEX. The penis is in the anus, not the vagina, for the whole clip. The anus is the lower opening; the shaft rises from the base at his pelvis and its glans disappears into the anus, the ring gripping the shaft. The vulva, labia and clitoris stay visible above, the vagina stays empty, the strokes are slower, short and tight, and the penis stays inside the anus.")
        elif rear:
            lines.append("PENETRATION: VAGINAL SEX. The penis is in the vagina, not the anus, for the whole clip. The vagina is the upper opening, the anus is the lower one; the shaft visibly enters the upper opening, the labia majora and minora grip the shaft, the clitoris stays visible above the join, the anus stays closed and empty below. The strokes are short and the penis stays inside the vagina, a short length near its base in view.")
        else:
            lines.append("PENETRATION: VAGINAL SEX. The penis is in the vagina, not the anus, for the whole clip. The shaft rises from the base at his pelvis and disappears into the vaginal opening; the glans is buried inside her, not resting on the outside. The labia majora and minora wrap the shaft at the entry point and the clitoris stays visible above it. The shaft crosses the gap under her mons and enters below the clitoris; The strokes are short and only a short length near the base of the shaft is in view. Describe the anus only if this angle actually shows it.")
    lines.append("Use the pictures for identity and anatomy only: ignore their clothing, pose, lighting and background.")
    if "nudity" in notes.lower() or "naked" in notes.lower():
        if "striptease" in label.lower():
            lines.append("This is a striptease: Subject 1 starts dressed and ends naked; no clothing from the pictures remains once it is removed.")
        else:
            lines.append("Both subjects are fully naked from the first frame; no clothing from the pictures remains.")
    if notes.strip():
        lines.append(f"Notes: {notes.strip()}")
    return "\n".join(lines)

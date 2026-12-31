"""What the writer agent is told about writing for each picture model: form, content, wording and look, always in that order,
then only what this one request needs. How the agent works and what it owes the request is in `writer_agent.HOW`."""
import re

STOCK = {"krea2": "Krea 2 T2I", "minimax_image": "MiniMax Image T2I", "moss_image": "MOSS Image T2I"}

_FORM = {
    "krea2": """Krea 2 draws what a plain English description tells it. The prompt has five labelled parts, each one full paragraph, with an empty line between them and exactly these labels, no markdown marks:
Subject: who or what, what they do, looks, clothes, pose, hands, gaze, and any act or contact.
Setting & Background: the place and its objects, from near to far.
Lighting & Texture: where the light comes from, its colour and hardness, where it lands, what the surfaces are like.
Camera & Framing: distance, height, angle, what fills the frame, depth of field.
Mood: one or two sentences.
Usually 250 to 450 words. One fact per sentence, short and direct, with at most one comma.""",
    "minimax_image": """MiniMax H3 Image draws what a long, concrete English description tells it, exact lettering included. No labels or headings.
A scene is five paragraphs with an empty line between them: medium and framing; each subject in full; the moment, with every pose, hand and contact; the place from near to far; light and colour. Usually 300 to 500 words.
A designed piece (poster, card, page, packaging, interface) is called by its kind and described block by block from top to bottom, one paragraph per block: position, size, the exact words in double quotes, typeface, colour.
Say left and right as seen on screen, and name each person the same way every time.""",
    "moss_image": """MOSS Image reads long captions and follows the order they are written in. No labels or headings.
Separate paragraphs with an empty line between them, in this order: subject; pose and hands; clothing; act and contact when there is one; place from near to far; light and texture; camera and framing; mood. Usually 300 to 500 words.
A poster or other designed piece is written one paragraph per block from top to bottom, its exact words in double quotes.""",
}

_CONTENT = """- The first sentence that speaks of the subject says who it is, by name if there is one, and what they do.
- What the request leaves open you decide: one definite, fitting choice for face, hair, clothes, objects, place, light and camera. Never "or", "maybe" or "possibly".
- Only what is in the picture is written, never what is not in it.
- A known character or person: the image model knows them by name, and your memory of them may be wrong. Never write their hair, face, colours or usual clothes unless the request does; write what they do, how they feel and where they are.
- The picture has to add up: every object is in one place, once, and nothing in it contradicts anything else or could not be seen from this camera.
- One single picture: no collage, panels or inset, unless the request asks for them.
- Lettering the request quotes is copied exactly, in double quotes."""

_WORDING = """- Present tense, one frozen moment. Every sentence puts something visible in the frame: nouns, places and materials, not feelings about them.
- Write only what is there. The model draws whatever it reads, so "no hat" gives a hat: say what is there instead.
- Keep the request's own word for each person and for their size: flat, small, slim, thick or curvy never becomes something milder.
- No quality words such as "masterpiece" or "8k"."""

_DRY = '\n- Skin is dry and natural. Glossy, dewy, glistening and radiant read as wet skin, so they never describe a person.'

_LOOK = {
    "photo": "A photograph or film still of real people with real skin and hair, in real light. A character who is otherwise drawn is a real person in costume here.",
    "anime": "Drawn in 2D, not photographed. Name the drawing style first: the one the request names, or the one the show or character is known for; with neither, anime with clean linework, cel shading and flat colour. "
             "People, clothes and light are described the way that style draws them: no pores, lens, film grain or real people.",
    "3d": "A 3D render. Name that first, in the style of the game or film if there is one. Surfaces are modelled, textured and lit, not photographed.",
    "painting": "Painted or drawn art. Name the medium the request names first, and describe everything the way that medium shows it.",
}

# the look as a fact the finished prompt is held against; a photograph is what the models draw anyway
LOOK_FACT = {"anime": "a drawing, cartoon or anime style", "3d": "a 3D render: the prompt says so", "painting": "painted or drawn art: the prompt names the medium"}
# a prompt that has one of these words names it, and nobody needs to ask the checker
LOOK_NAMED = {"anime": re.compile(r"(?i)\b(anime|manga|cartoon|comic|drawing|drawn|illustration)\b"), "3d": re.compile(r"(?i)\b(3d|cgi|rendered|render)\b"),
              "painting": re.compile(r"(?i)\b(painting|painted|watercolou?r|oil|gouache|drawing|drawn|illustration)\b")}

_SEX = """- Say plainly who does what to whom, what enters what, and how both bodies are placed: what each rests on, where hands and legs are, which way each faces.
- Exact names: penis, shaft, glans, balls, vulva, labia, clitoris, anus. Only the parts this pose and camera show, each once.
- What is inside is not seen: of a penis in a mouth, vagina or anus only the part outside is described, attached to his body at its base.
- Two separate bodies, one penis for each man. The camera stands where the join and the faces the request wants can be seen."""

_SIZES = """- Keep a stated size visible in every mention, and a difference between two bodies as geometry: whose head reaches where, how much a hand spans, how one covers the other."""

POV = re.compile(r"(?i)\bpov\b|\bpoint[- ]of[- ]view\b|\bfirst[- ]person\b|\bthrough (?:his|her|their|my|the viewer's) (?:own )?eyes\b")
_POV = """- The request asks for POV: the picture is what one person in the scene sees with their own eyes. The first sentence says so, as in "A first-person POV photograph, seen through his eyes:", and the camera paragraph says it again.
- Whose eyes: the person the request gives them to ("POV of a man", "my hands"). When it names nobody, they are an unseen viewer's who faces the people it describes, never the eyes of someone whose looks or clothes it describes: "a woman in a red hat, pov" is that woman, seen by the viewer.
- That person is never shown from outside and has no face in the picture. Only what they see of themselves is in it, coming in from the bottom edge: hands, forearms, legs, front of the body. What they wear shows on those parts: for a green coat write "the green sleeves of his own coat", never "a man in a green coat stands there".
- Everyone else is placed from those eyes: how near, how high, and looking straight into them unless the request says otherwise."""

# the view as a fact the finished prompt is held against: a writer that leaves it out of its list loses it
POV_FACT = "first-person POV: the prompt says the picture is seen through one person's own eyes, and does not show that person from outside"

_CHOOSING = """- Where the request leaves a choice to you ("either A or B", "a random hairstyle"), think of eight options, or go round the ones given, take number {pick}, and write only that one."""

_FRAME = {"landscape": "Wide picture: the subject once, with scenery on either side.", "portrait": "Tall picture: a wide pose is kept inside the width, with space above and below."}


def write(family, look, explicit=False, sex=False, sizes=False, liquid="", negatives="", orientation="", length=0, request="", seed=0, prefix=""):
    """The brief for one request."""
    here = []
    if explicit:
        here.append("- Nudity and sex are written plainly, never softened. Someone the request gives no clothes is naked: say so, and name no garment on them.")
    if sex:
        here.append(_SEX)
    if POV.search(request):
        here.append(_POV)
    if sizes:
        here.append(_SIZES)
    if re.search(r"(?i)\b(?:random\w*|either|surprise me|pick (?:one|between))\b", request):
        here.append(_CHOOSING.format(pick=seed % 8 + 1))
    if liquid:
        here.append("- " + liquid)
    if orientation in _FRAME:
        here.append(f"- {_FRAME[orientation]} Never write the frame size.")
    if length:
        here.append(f"- At most {length} words: the request's facts first.")
    if prefix:
        here.append(f"- The prompt starts with: {prefix}")
    parts = [("Form", _FORM[family]), ("Content", _CONTENT), ("Wording", _WORDING + ("" if liquid else _DRY)), ("Look", _LOOK[look]), ("This request", "\n".join(here))]
    return "\n\n".join([f"## {title}\n{text}" for title, text in parts if text] + ([negatives] if negatives else []))

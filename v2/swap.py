"""Replace people in a picture with reference characters on MiniMax H3 Image: up to three, one colour each.

"colour marks" paints hatching and a contour over each person, the input the multi character swap LoRA
(Alissonerdx, Minimax-H3-ComfyUI, Image Multiple by Color) was trained to read. "words only" leaves the picture
alone and names the people by position, which is how the base model edits with references.
"""
import torch
import torch.nn.functional as F
from comfy_api.latest import io

from .contracts import schema as nodes_schema, PIPE, ensure_pipe, evolve
from .masking import load_sam3, sam3_checkpoints, segment
from .prompting import _store_prompt

Pipe = io.Custom(PIPE)
METHODS = ("colour marks (swap LoRA)", "words only (no LoRA)")
# the mark colours and stripe geometry the LoRA reads
COLOURS = (("red", (235, 40, 40)), ("blue", (35, 110, 235)), ("green", (60, 205, 60)))
POSITIONS = ("leftmost", "second from left", "third from left", "rightmost", "largest", "every match")


def pick(masks, position):
    """The instance(s) of a SAM3 result that sit at `position`, as one mask."""
    found = [mask for mask in masks if mask.sum() > 0.002 * mask.numel()]
    if not found:
        raise ValueError("Character Swap found nobody to replace; change the words, lower the threshold or connect a mask.")
    if position == "every match":
        return torch.stack(found).amax(0)
    if position == "largest":
        return max(found, key=lambda mask: float(mask.sum()))
    across = sorted(found, key=lambda mask: float((mask.sum(0) * torch.arange(mask.shape[1], device=mask.device)).sum() / mask.sum()))
    index = {"leftmost": 0, "second from left": 1, "third from left": 2, "rightmost": len(across) - 1}[position]
    if index >= len(across):
        raise ValueError(f"Character Swap found {len(across)} matches, so there is no '{position}' one.")
    return across[index]


def hatching(mask):
    """Alpha of slanted stripes and an inner contour over a mask; both scale with the size of the marked person."""
    rows, columns = torch.nonzero(mask > 0.5, as_tuple=True)
    scale = max(64, int(min(rows.max() - rows.min(), columns.max() - columns.min())) + 1)
    width = max(2.5, scale * 0.01)
    period = max(width * 7, scale * 0.09)
    y = torch.arange(mask.shape[0], device=mask.device, dtype=torch.float32)[:, None]
    x = torch.arange(mask.shape[1], device=mask.device, dtype=torch.float32)[None, :]
    distance = ((y + 0.29 * x + period) % period - period / 2).abs() / (1 + 0.29 ** 2) ** 0.5
    stripes = (width / 2 + 0.5 - distance).clamp(0, 1)
    solid = (mask > 0.5).float()[None, None]
    reach = round(width)
    inner = -F.max_pool2d(-solid, 2 * reach + 1, stride=1, padding=reach)
    return torch.maximum(stripes, (solid - inner)[0, 0]) * solid[0, 0]


def swap_prompt(colours, notes):
    people = " ".join(f"<Subject {n}> is identified by the {colour} hatching lines and matching {colour} contour in <Picture 1>; "
                      f"its complete appearance comes from <Picture {n + 1}>." for n, colour in enumerate(colours, 1))
    text = ("character_swap: subject_definitions: <Picture 1> is the source image. Coloured hatching lines and matching contours mark the subjects to replace; "
            "the pixels visible between the lines give pose, expression, lighting and scene. " + people +
            " summary: [image editing + reference generation] Replace each marked subject with its assigned reference character and remove all coloured lines and contours. "
            "retention_analysis: Take face, hair, skin, body proportions and the complete outfit from each assigned reference. "
            "Keep the source pose, hand positions, head orientation, gaze, facial expression and held objects, and light each replacement with the source light, shadows and exposure. "
            "Keep every unmarked person, the background and anything in front of the subjects. The marks say who changes; they do not fix the new silhouette.")
    return f"{text} {notes.strip()}".strip()


def words_prompt(people, notes):
    steps = " ".join(f"Replace the {who} in <Picture 1> with the character shown in <Picture {n}>, with that character's face, hair, body and complete outfit."
                     for n, who in enumerate(people, 2))
    text = (f"{steps} Keep the pose, hands, gaze, expression, position and size of every replaced person as in <Picture 1>, "
            "and keep the framing, background, everyone else and the light of <Picture 1>. The result is one photograph.")
    return f"{text} {notes.strip()}".strip()


class CharacterSwap(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        slots = []
        for number, (colour, _) in enumerate(COLOURS, 1):
            slots += [io.Image.Input(f"character_{number}", optional=True, tooltip=f"Reference picture of the new character marked {colour}. A full-body picture works best. Unconnected or disabled: this slot is off."),
                      io.String.Input(f"find_{number}", default="person", tooltip="What SAM3 looks for, such as person, woman or man."),
                      io.Combo.Input(f"which_{number}", options=list(POSITIONS), default=POSITIONS[number - 1], tooltip="Which of the matches this character replaces.")]
        masks = [io.Mask.Input(f"mask_{number}", optional=True, tooltip="A mask painted by hand replaces the automatic one for this slot.") for number in (1, 2, 3)]
        return nodes_schema("IMAGE", "CHARACTER_SWAP", "Character Swap (MiniMax)",
                            [Pipe.Input("pipe"), io.Image.Input("image", tooltip="The picture whose people are replaced."), *slots, *masks,
                             io.Combo.Input("method", options=list(METHODS), default=METHODS[0],
                                            tooltip="colour marks needs the multi character swap LoRA in the LoRA stack. words only works without it."),
                             io.String.Input("notes", default="", multiline=True, tooltip="Optional sentences added to the instruction, for example each person's expression or gaze."),
                             io.Combo.Input("sam3_checkpoint", options=sam3_checkpoints()),
                             io.Float.Input("threshold", default=0.4, min=0.05, max=1.0, step=0.05)],
                            [Pipe.Output(), io.String.Output("prompt"), io.Image.Output("marked")],
                            description="Replace up to three people with characters from reference pictures. Follow it with Format, Encode (task edit) and sampling.")

    @classmethod
    def execute(cls, pipe, image, method, notes, sam3_checkpoint, threshold, find_1="person", which_1=POSITIONS[0], find_2="person", which_2=POSITIONS[1],
                find_3="person", which_3=POSITIONS[2], character_1=None, character_2=None, character_3=None, mask_1=None, mask_2=None, mask_3=None):
        pipe = ensure_pipe(pipe)
        if pipe["family"] != "minimax_image":
            raise ValueError("Character Swap works with the MiniMax H3 Image family.")
        slots = [slot for slot in zip((c for c, _ in COLOURS), (rgb for _, rgb in COLOURS), (character_1, character_2, character_3),
                                      (find_1, find_2, find_3), (which_1, which_2, which_3), (mask_1, mask_2, mask_3)) if slot[2] is not None]
        if not slots:
            raise ValueError("Give Character Swap at least one character picture.")
        source = image[:1, ..., :3]
        marked = source.clone()
        if method == METHODS[0]:
            if any(mask is None for *_, mask in slots) and sam3_checkpoint.startswith("("):
                raise ValueError("Select a SAM3 checkpoint, or connect a mask for every character.")
            sam, results = None, {}
            for colour, rgb, _, find, which, mask in slots:
                if mask is None:
                    if find not in results:
                        sam = sam or load_sam3(sam3_checkpoint)
                        # SAM3 returns one match per phrase unless the phrase asks for more, as in "person:8"
                        results[find] = segment(*sam, source, find if ":" in find else f"{find}:8", threshold, 2, individual=True).cpu()
                    mask = pick(results[find], which)
                else:
                    mask = F.interpolate(mask[:1, None].float(), size=source.shape[1:3], mode="bilinear")[0, 0].cpu()
                    if not (mask > 0.5).any():
                        raise ValueError(f"The mask for the {colour} character is empty.")
                alpha = hatching(mask.to(marked.device))[None, ..., None]
                marked = marked * (1 - alpha) + torch.tensor(rgb, dtype=marked.dtype, device=marked.device) / 255 * alpha
            text = swap_prompt([slot[0] for slot in slots], notes)
        else:
            people = [find if which == "every match" else f"{which.replace(' from left', ' from the left')} {find}" for *_, find, which, _ in slots]
            text = words_prompt(people, notes)
        references = [marked, *(slot[2][:1, ..., :3] for slot in slots)]
        out = _store_prompt(pipe, "raw", text, "")
        out = evolve(out, "swap", {"method": method, "characters": len(slots)}, {"source_image": source, "reference_images": references})
        return io.NodeOutput(out, text, marked)


NODE_CLASS_MAPPINGS = {"SAMURAI_V2_IMAGE_CHARACTER_SWAP": CharacterSwap}
NODE_DISPLAY_NAME_MAPPINGS = {key: node.define_schema().display_name for key, node in NODE_CLASS_MAPPINGS.items()}

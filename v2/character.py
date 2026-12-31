"""One character, picture after picture: the avatar, what happens to its clothes and in which look it is drawn. The node sets
the edit job itself, so nothing on the other nodes has to match it."""
import json

from comfy_api.latest import io

from . import focus, image, image_refs
from .contracts import PIPE, edit_mode, ensure_pipe, evolve
from .contracts import schema as nodes_schema
from ..console import say

Pipe = io.Custom(PIPE)
JOB = "person into scene"
FAMILIES = ("krea2", "moss_image", "minimax_image", "anima")
CLOTHES = ["new, from the prompt", "same as the avatar"]
LOOKS = {"same as the avatar": "", "photo": "a photograph of a real person in a real place", "anime": "an anime illustration: clean line art, flat cel shading, a painted background",
         "3D render": "a 3D animated film render", "painting": "a painting with visible brushwork"}
AVATARS = ["photo", "drawing or 3D"]
# what Krea gets to see of the avatar when the clothes are new, the rest painted grey; the other families are told so in words
HEAD = "head"


def notes(clothes, look, family):
    """What the choices on the node ask of the writer."""
    picture = {"krea2": "the photo", "moss_image": "image 1", "anima": "image 1"}.get(family, "<Picture 1>")
    worn = (f"Clothes: exactly the ones {picture} shows. Name each garment with its colour and material as the picture has it."
            if clothes == CLOTHES[1] else
            f"Clothes: new ones. Nothing worn in {picture} comes along; only what the picture really shows on the head itself stays. Every garment the frame shows is named with colour and material, the top under an open jacket or coat too; what the request leaves open you choose.")
    drawn = LOOKS[look]
    return worn + "\n" + (f"Look: the whole new picture is {drawn}. The character is redrawn in it and stays recognisable." if drawn else
                          f"Look: the same medium as {picture}, for the character and the whole place around it.")


def _pictures(pipe, pictures, masked):
    pipe = image_refs.ImageReferences.execute(pipe=pipe, items=json.dumps(pictures), mask_mode="mask only" if masked else "no mask",
                                            mask_grow=16, mask_feather=4, fill_holes=True, clear_disconnected=True).args[0]
    if not masked:
        return pipe
    # painted with the filled mask: a hole left by a hair clip or glasses would come out grey in the new picture
    found = zip(pipe["artifacts"]["reference_images"], pipe["artifacts"]["reference_masks"])
    return evolve(pipe, artifacts={"reference_images": [picture if mask is None else focus.compose(picture, mask, "grey", False)[0] for picture, mask in found]})


class SameCharacter(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("IMAGE", "CHARACTER", "Same Character",
            description="Draws the character of a picture in a new picture. Put the avatar here and write the new picture in Prompt: pose, clothes, place, framing. "
                        "Takes the place of Image References and, on Krea 2, of Krea Edit Settings. Always start from the original avatar, never from a result.",
            inputs=[Pipe.Input("pipe", optional=True),
                    io.String.Input("items", default="[]", multiline=True),
                    io.Combo.Input("clothes", options=CLOTHES, default=CLOTHES[0],
                                   tooltip="new: the prompt dresses the character and the avatar's clothes stay out. same: the character keeps what the avatar wears."),
                    io.Combo.Input("look", options=list(LOOKS), default="same as the avatar", display_name="style of the new picture",
                                   tooltip="The style of the whole new picture, for the prompt writer. With a raw prompt, write the style yourself. A checkpoint made for that look helps more than words."),
                    io.Combo.Input("avatar", options=AVATARS, default=AVATARS[0], optional=True, display_name="the avatar is a",
                                   tooltip="What the avatar is. For MOSS, with edit_lora on auto: a photo goes through the general edit LoRA, a drawing or a photo redrawn in another look through the character adapter. MOSS keeps drawn characters, but not the face of a photo: use Krea 2 or MiniMax Image for that. The other families read both the same way.")],
            outputs=[Pipe.Output("pipe")])

    @classmethod
    def fingerprint_inputs(cls, items="[]", **kwargs):
        return image_refs.ImageReferences.fingerprint_inputs(items=items)

    @classmethod
    def execute(cls, pipe=None, items="[]", clothes=CLOTHES[0], look="same as the avatar", avatar=AVATARS[0]):
        pipe = ensure_pipe(pipe)
        family = pipe["family"]
        if family not in FAMILIES:
            raise ValueError("Same Character works with Krea 2, MOSS Image, MiniMax H3 Image and Anima; this pipe is for something else.")
        if family == "anima" and look == "photo":
            say("same character: Anima only draws, so the look is anime in place of photo.", "warn")
            look = "anime"
        pictures = [item for item in image_refs.parse(items) if item.get("enabled") is not False]
        if not pictures:
            raise ValueError("Same Character needs a picture of the character: press + Picture, Library or Saved character.")
        models = pipe["settings"].get("models", {})
        if edit_mode(pipe) != JOB:
            pipe = image.with_edit_lora(evolve(pipe, "models", {**models, "edit_model": True, "edit_mode": JOB}), JOB)
        if family == "moss_image" and avatar == AVATARS[0] and look in ("same as the avatar", "photo"):
            pipe = image.with_photo_lora(pipe)
            say("same character: MOSS does not keep the face of a photo in a new picture. For a real-looking person use Krea 2 or MiniMax Image.", "warn")
        masked = family == "krea2" and clothes == CLOTHES[0]
        if masked:
            plain, pictures = pictures, [{**item, "focus": item.get("focus") or HEAD} for item in pictures]
        try:
            pipe = _pictures(pipe, pictures, masked)
        except ValueError as error:
            if not masked:
                raise
            # no SAM3 here, or no head it can find: the whole picture still carries the face
            say(f"same character: the clothes of the avatar may come along ({error})", "warn")
            pipe = _pictures(pipe, plain, False)
        return io.NodeOutput(evolve(pipe, "character", {"clothes": clothes, "look": look, "brief": notes(clothes, look, family)}))


NODE_CLASS_MAPPINGS = {"SAMURAI_V2_IMAGE_CHARACTER": SameCharacter}
NODE_DISPLAY_NAME_MAPPINGS = {"SAMURAI_V2_IMAGE_CHARACTER": "Same Character"}

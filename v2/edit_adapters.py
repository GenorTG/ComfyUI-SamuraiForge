"""Edit adapters: LoRA files that let a model read pictures while it draws, for MOSS Image and Anima (SnapRef, AnimaEdit).
They are no ordinary LoRAs, so Model only notes which one to use and Encode puts it on, once the pictures are there."""
import json

from comfy_extras.nodes_slg import SkipLayerGuidanceDiTSimple
from safetensors import safe_open

import folder_paths

from ..vendor import snapref, snapref_moss
from ..vendor.snapref_moss.core import imaging

# what the files say about themselves, and the family each kind is for
_MARKS = {"snapref": "moss_image", "anima_ref_kv": "anima"}


def _about(name):
    path = folder_paths.get_full_path("loras", name or "")
    if not path or not path.endswith(".safetensors"):
        return {}
    with safe_open(path, "pt") as file:
        return file.metadata() or {}


def family_of(name):
    """The family an edit adapter is for, or "" when the file is an ordinary LoRA."""
    about = _about(name)
    return next((family for mark, family in _MARKS.items() if mark in about), "")


def _modes(name):
    modes = json.loads(_about(name)["anima_ref_kv"]).get("modes", ["cs"])
    # AnimaEdit writes the list as text, SnapRef as a list
    return json.loads(modes) if isinstance(modes, str) else modes


def _moss(model, vae, path, pictures, masks, strength, guided):
    cards = []
    for index, picture in enumerate(pictures, 1):
        rgb = imaging.image_to_pil(picture[0].detach().float().cpu().numpy())
        mask = masks[index - 1] if index <= len(masks) else None
        alpha = None
        if mask is not None and (mask > .5).any():
            alpha, _ = imaging.alpha_from_mask(1 - mask[:1].detach().float().cpu().numpy(), rgb.size)
        if alpha is not None:
            rgb = imaging.whiten_transparent(rgb, alpha)
        cards.append((index, snapref_moss.Picture(rgb, alpha, 1.0, f"image {index}")))
    # without a mask the whole picture is read: the background remover it would fetch by itself is made for drawings only
    background = "auto" if any(card.alpha is not None for _, card in cards) else "keep"
    model = snapref_moss.apply(model, vae, path, cards, strength, 1.0, background, "Character")
    # the adapter's own recipe with CFG: the negative pass skips block 22
    return SkipLayerGuidanceDiTSimple.execute(model, double_layers="", single_layers="22", start_percent=0.0, end_percent=1.0).args[0] if guided else model


def _anima(model, clip, vae, name, path, pictures, strength, guided, look):
    modes = _modes(name)
    model = model.clone()
    images = [picture[:1] for picture in pictures[:3]] + [None] * (3 - len(pictures[:3]))
    # below the 1 MP of the character adapters the edit adapter follows the prompt better; it was trained that small
    area = 1.0 if "char" in modes else 0.55 if len(pictures) == 1 else 0.5
    return snapref.SnapRef().apply(model, clip, vae, images[0], path, "cs" if look or "char" not in modes else "char", guided and "char" not in modes, area, image_2=images[1], image_3=images[2],
                                   weight_1=strength, weight_2=strength, weight_3=strength)[0]


def put_on(family, model, clip, vae, name, pictures, masks=(), strength=1.0, cfg=1.0, look=True):
    """The model reading `pictures` through the adapter; `look` takes the way they are drawn along too, on Anima; MOSS
    takes that from the words, with the same result."""
    path = folder_paths.get_full_path_or_raise("loras", name)
    if family_of(name) != family:
        raise ValueError(f'The edit adapter "{name}" is not made for this model.')
    if family == "moss_image":
        return _moss(model, vae, path, pictures, masks, strength, cfg > 1)
    return _anima(model, clip, vae, name, path, pictures, strength, cfg > 1, look)

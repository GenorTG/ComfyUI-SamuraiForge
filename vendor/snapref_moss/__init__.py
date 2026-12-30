# Changed for Samurai Forge: the node classes, the routes and the file pickers are left out; `apply` takes the adapter's path.
"""SnapRef Moss for MOSS-Image. Up to eight panel cards or four wired pictures.

  SnapRef Moss              pick the pictures in the node itself (upload, paste, drop); Strength, Fidelity and a
                            weight per picture. Everything else as trained.
  SnapRef Moss (Advanced)   the same read with IMAGE / MASK inputs and the background choice.

Both return a MODEL for any sampler. The adapter was evaluated at 28 steps, CFG 4, euler / simple, with skip-layer
guidance on block 22 for the negative pass (SkipLayerGuidanceDiTSimple, single_layers "22").

One scale everywhere: strength and the weights are linear, 1 = as trained, 0 = off."""
from __future__ import annotations

import logging
from collections import namedtuple

import numpy as np
import torch

from .core import adapter as AD
from .core import compat
from .core import imaging as IM
from .core import matting
from .core import runtime as RT

MAX_CARDS = 8
BACKGROUNDS = ("auto", "remove", "keep")
MODES = ("Auto", "Character", "Style", "Character & Style", "Mix")


def _branch_strengths(mode, chars, styles, style_share, character_strength, style_strength):
    if mode not in ("Character & Style", "Mix"):
        return float(bool(chars)), float(bool(styles))
    # API graphs without the newly appended inputs predate the independent controls.
    if style_share is None:
        style_share = 0.5 if character_strength is None and style_strength is None else -1.0
    share = float(style_share)
    if not -1 <= share <= 1:
        raise ValueError("SnapRef Moss: style_share must be between -1 and 1.")
    if share >= 0:
        return (1 - share, share) if chars and styles else (float(bool(chars)), float(bool(styles)))
    c = 1.0 if character_strength is None else float(character_strength)
    s = 1.0 if style_strength is None else float(style_strength)
    if not (0 <= c <= 2 and 0 <= s <= 2):
        raise ValueError("SnapRef Moss: character and style strengths must be between 0 and 2.")
    return c if chars else 0.0, s if styles else 0.0


log = logging.getLogger("snapref_moss")

Picture = namedtuple("Picture", "rgb alpha weight label")     # PIL RGB, alpha uint8 [H, W] or None, float, str

RT.hook_memory_release()
_warned: set = set()


def _warn_once(text: str) -> None:
    if text not in _warned:
        _warned.add(text)
        log.warning("[SnapRef Moss] %s", text)


# ---------------------------------------------------------------------------------------------------------------------
# One picture -> one reference

def _prepare(model, vae, dm, pic: Picture, background: str) -> RT.Reference:
    ref, geom = IM.fit_ref(pic.rgb)                              # at most 0.5 MP, sides multiples of 16
    grid = IM.grid(*ref.size)
    keep, src = None, "every key"
    if background != "keep":
        fg_px = None
        if pic.alpha is not None:                                # transparency (or the MASK input) is the foreground
            fg_px, src = IM.fit_mask(pic.alpha, (geom[0], geom[1]), tuple(geom[2:])), "alpha"
        else:
            try:
                fg_px, src = matting.isnetis_mask(ref), "isnetis"
            except matting.Unavailable as e:
                if background == "remove":
                    raise RuntimeError(f"SnapRef Moss: background 'remove' needs a foreground mask. {e}") from e
                _warn_once(f"background not removed, every key of the picture is read: {e}")
                src = "every key, no background removal"
        if fg_px is not None:
            keep = np.flatnonzero(IM.token_mask_from_pixels(fg_px, IM.MASK_THRESHOLD))
            if not len(keep):                                    # training: no foreground token -> every key
                keep, src = None, src + " found nothing, every key"
    img = torch.from_numpy(IM.pixels(ref))[None]
    raw = vae.encode(img[:, :, :, :3])
    try:
        latent = model.get_model_object("process_latent_in")(raw)
    except Exception:  # noqa: BLE001 - an older ModelPatcher
        latent = model.model.process_latent_in(raw)
    channels = getattr(dm, "latent_channels", None)
    if latent.ndim != 4 or tuple(latent.shape[-2:]) != tuple(grid) or (channels is not None and latent.shape[1] != channels):
        raise RuntimeError(f"SnapRef Moss: the VAE gave a latent of shape {tuple(latent.shape)} for a {ref.size[0]}x{ref.size[1]} "
                           f"picture; MOSS-Image needs {channels or '?'} channels on a {grid[1]}x{grid[0]} grid. "
                           "Connect the VAE that belongs to MOSS-Image.")
    total = grid[0] * grid[1]
    note = f"{pic.label} {ref.size[0]}x{ref.size[1]}, keys {total if keep is None else len(keep)}/{total} ({src}), weight {pic.weight:g}"
    return RT.Reference(latent, None if keep is None else torch.from_numpy(keep), pic.weight, note)


def _roles(text):
    if not text or text == "image":
        return ["char", "style"] + ["char"] * (MAX_CARDS - 2)
    parts = [s.strip() for s in text.split(",")]
    return [parts[i] if i < len(parts) and parts[i] in ("cs", "char", "style")
            else ("style" if i else "char") for i in range(MAX_CARDS)]


def _style_file(meta):
    return meta.get("arm") == "v4_style" and bool((meta.get("branch") or {}).get("base_sha256"))


def apply(model, vae, adapter: str, pictures: list, strength: float, fidelity: float, background: str,
           mode="Auto", style_share=None, mix_roles=None, multi_character=False,
           character_strength=None, style_strength=None):
    slots = {i: p for i, p in pictures if p.weight > 0.0}
    pictures = list(slots.values())
    if not pictures or float(strength) == 0.0:
        log.info("[SnapRef Moss] %s: the model is passed through unchanged",
                 "strength 0" if pictures else "no picture")
        return model
    if background not in BACKGROUNDS:
        raise RuntimeError(f"SnapRef Moss: background must be one of {', '.join(BACKGROUNDS)}")
    try:
        ad = AD.load(adapter)
    except AD.AdapterError as e:
        raise RuntimeError(f"SnapRef Moss: {e}") from e
    dm = model.model.diffusion_model
    compat.check_model(dm, RT.model_token(dm))
    compat.check_adapter_fits(ad, dm)
    if mode == "image":  # old workflows may have stored the upload button in this slot
        mode = "Auto"
    if mode not in MODES:
        raise ValueError(f"SnapRef Moss: unknown mode {mode!r}")
    style = _style_file(ad.meta)
    if mode == "Auto":
        mode = "Style" if style else "Character"
    roles = _roles(mix_roles) if mode == "Mix" else [
        {"Character & Style": "cs", "Style": "style", "Character": "char"}[mode]] * MAX_CARDS
    chars = [p for i,p in slots.items() if roles[i-1] != "style"]
    styles = [p for i,p in slots.items() if roles[i-1] != "char"]
    char_gain, style_gain = _branch_strengths(mode, chars, styles, style_share, character_strength, style_strength)
    if not char_gain and not style_gain:
        return model
    if style_gain and not style:
        raise ValueError("This mode needs a style adapter. Select SnapRef Moss v4.")
    opts = dict(uncond_scale=1.0 - min(1.0, max(0.0, float(fidelity))), base_model=model.model)
    reader = None
    if style_gain:
        refs = [_prepare(model, vae, dm, p, "keep") for p in styles]
        scale = max(p.weight for p in styles) if mix_roles and mix_roles != "image" else 1.
        reader = RT.Reader(ad, refs, strength=float(strength) * style_gain * scale, **opts)
    if char_gain:
        char = ad.character if style else ad
        if multi_character is True and len(chars) > 1 and ad.multi is not None:
            char = ad.multi
        compat.check_adapter_fits(char, dm)
        refs = [_prepare(model, vae, dm, p, background) for p in chars]
        scale = max(p.weight for p in chars) if mix_roles and mix_roles != "image" else 1.
        reader = RT.Reader(char, refs, strength=float(strength) * char_gain * scale, style_reader=reader, **opts)
    log.info("[SnapRef Moss] %s (%s): %d picture(s) [%s], strength %g, fidelity %g", ad.name, "/".join(sorted(ad.stored)),
             len(refs), "; ".join(r.note for r in refs), float(strength), float(fidelity))
    return reader.patch(model)

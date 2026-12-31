"""Image-edit references: ordered pictures with names and descriptions, optional SAM3 focus per picture,
and one shared mask refinement. Krea 2 takes the first two pictures and their masks through its own
Krea Edit Settings; MOSS Image and MiniMax H3 Image read every picture from the pipe."""
import json

import torch
from comfy_api.latest import io

from .contracts import schema as nodes_schema, PIPE, ensure_pipe, evolve, picture_allowance
from . import focus, masking, media
from .h3 import grown

refined = masking.refined

Pipe = io.Custom(PIPE)
# a changed reference changes the conditioning, the latent and the Krea source latents alike
DIRTY = ("positive", "negative", "latent", "images", "audio", "video", "first_pass_audio",
         "krea_source_latents", "krea_references", "krea_text_references", "krea_writer_references", "krea_masks")
# a different set of pictures changes what should be written; typed text stays
DIRTY_PROMPT = (*DIRTY, "text", "writer")
MASK_MODES = ["no mask", "mask only", "crop to mask"]


def parse(items):
    try:
        data = json.loads(items or "[]")
    except ValueError as exc:
        raise ValueError("Reference list is not valid JSON.") from exc
    if not isinstance(data, list):
        raise ValueError("Reference list must be a list.")
    return [item for item in data if isinstance(item, dict)]


def sockets(group):
    """Autogrow values in socket order."""
    return [group[key] for key in sorted(group, key=lambda key: int(key.rsplit("_", 1)[1]))] if group else []


def at(values, index):
    return values[index] if len(values) > index else None


class ImageReferences(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("IMAGE", "REFERENCES", "Image References",
            description="Pictures for an image edit, in order, each with a name and a description: one for a single edit, two for Krea 2 "
                        "multi-reference, up to 4 for MOSS Image, 3 for Anima and 16 for MiniMax H3 Image. Focus (SAM3) and the mask settings are optional; "
                        "the pictures and their descriptions also go into the pipe, so the writer and the encoder see them.",
            inputs=[Pipe.Input("pipe", optional=True),
                    io.String.Input("items", default="[]", multiline=True),
                    grown(io.Image, "extra_images"),
                    io.Combo.Input("mask_mode", options=MASK_MODES, default="no mask",
                                  tooltip="no mask: the pictures go through untouched. mask only: the masks are refined and offered on the mask outputs. "
                                          "crop to mask: each picture is cut to its mask's box as well."),
                    io.Float.Input("crop_padding", default=0.15, min=0.0, max=2.0, step=0.05, tooltip="Margin kept around the mask when cropping, as a share of its size."),
                    io.Int.Input("mask_grow", default=0, min=-128, max=128, tooltip="Widen (or shrink, below 0) the mask, in pixels."),
                    io.Int.Input("mask_feather", default=0, min=0, max=128, tooltip="Soften the mask edge, in pixels."),
                    io.Boolean.Input("fill_holes", default=False, tooltip="Close the holes inside a mask."),
                    io.Boolean.Input("clear_disconnected", default=False, tooltip="Drop small separate islands of a mask."),
                    io.Float.Input("min_island", default=0.5, min=0.0, max=50.0, step=0.1,
                                   tooltip="Clear disconnected: islands below this share of the picture (percent) are dropped; the largest island always stays."),
                    io.Combo.Input("sam3_checkpoint", options=focus.checkpoints(), default="auto", optional=True, tooltip="Used by pictures whose Focus is on.")],
            outputs=[Pipe.Output(), io.Image.Output("image"), io.Image.Output("image_b"), io.Image.Output("image_c"), io.Image.Output("image_d"),
                     io.Mask.Output("mask"), io.Mask.Output("mask_b"), io.Mask.Output("mask_c"), io.Mask.Output("mask_d")])

    @classmethod
    def validate_inputs(cls, **kwargs):
        # a saved SAM3 checkpoint or picture may be gone when an old workflow runs again
        return True

    @classmethod
    def fingerprint_inputs(cls, items="[]", **kwargs):
        stamps = []
        for item in parse(items):
            try:
                stamps.append(media.changed(item.get("file", "")))
            except ValueError:
                stamps.append("missing")
        return "|".join(stamps)

    @classmethod
    def execute(cls, pipe=None, items="[]", extra_images=None, mask_mode="no mask", crop_padding=0.15, mask_grow=0, mask_feather=0,
                fill_holes=False, clear_disconnected=False, min_island=0.5, sam3_checkpoint="auto"):
        pipe = ensure_pipe(pipe)
        if pipe["family"] == "minimax_h3":
            raise ValueError("Image References is for image models; the H3 video path uses the Video Reference List.")
        entries, loaded = [], {}
        listed = [item for item in parse(items) if item.get("enabled") is not False and str(item.get("slot") or "") != "none"]
        # a row can be parked in "none" while still loaded: ten pictures in the list, one or two in the run
        slots = [str(item.get("slot") or "") for item in listed]
        ordered = listed
        if any(slot in ("a", "b") for slot in slots):
            ordered = [item for slot in ("a", "b") for item in listed if str(item.get("slot") or "") == slot]
            if pipe["family"] != "krea2":
                # A and B are Krea's: elsewhere a pick left from a Krea list only says who comes first
                ordered += [item for item in listed if item.get("slot") not in ("a", "b")]
        # a job for one picture gets one: the writer, Krea Edit Settings and the encoder all read what this node passes on
        allowance = picture_allowance(pipe) or None
        ordered = ordered[:allowance]
        for item in ordered:
            file = item.get("file") or ""
            if not file:
                raise ValueError("Every reference needs a file.")
            result = media.LoadImage.execute(pipe=pipe, filename=file, role="reference", index=len(entries) + 1, enabled=True,
                                             description=item.get("description", ""), sam3_checkpoint=sam3_checkpoint, loaded=loaded,
                                             **{name: item[name] for name in focus.DEFAULTS if name in item}).args
            pipe = result[0]
            entries.append({"image": result[1], "mask": result[2], "name": item.get("name") or "", "description": item.get("description", ""),
                            "slot": str(item.get("slot") or ""), "focus": str(item.get("focus") or "").strip(),
                            **{key: item[key] for key in ("mask_mode", "crop_padding", "mask_grow", "mask_feather",
                                                          "fill_holes", "clear_disconnected", "min_island") if key in item}})
        for batch in sockets(extra_images):
            for index in range(batch.shape[0]):
                frame = batch[index:index + 1]
                entries.append({"image": frame, "mask": torch.zeros(frame.shape[:3], device=frame.device), "name": "", "description": "", "focus": ""})
        entries = entries[:allowance]
        descriptions = []
        for number, entry in enumerate(entries, 1):
            entry["name"] = entry["name"] or f"image {number}"
            descriptions.append({"name": entry["name"], "kind": "image", "description": entry["description"], "index": number,
                                 "slot": str(entry.get("slot") or "")})
            if mask_mode == "no mask" or entry["mask"] is None:
                entry["mask"] = None
                continue
            # a row may carry its own mask handling; the node values are the defaults
            mode = str(entry.get("mask_mode") or mask_mode)
            grow = entry.get("mask_grow", mask_grow)
            feather = entry.get("mask_feather", mask_feather)
            fill = entry.get("fill_holes", fill_holes)
            clear = entry.get("clear_disconnected", clear_disconnected)
            island = float(entry.get("min_island", min_island))
            if mode == "no mask":
                entry["mask"] = None
                continue
            mask = refined(entry["mask"], int(grow), int(feather), bool(fill), bool(clear), island / 100)
            if mode == "crop to mask" and (mask > .5).any():
                entry["image"], mask = focus.compose(entry["image"], mask, "keep", True, float(entry.get("crop_padding", crop_padding)))
            # a picture without a focus has an empty mask: kept, it would grey out the whole picture for the text encoder
            entry["mask"] = mask if (mask > .5).any() else None
            if entry["mask"] is not None:
                descriptions[-1]["masked"] = entry["focus"]
        images = [entry["image"] for entry in entries]
        masks = [entry["mask"] for entry in entries]
        refs = dict(pipe["settings"].get("references", {}), selected_names=[entry["name"] for entry in entries], descriptions=descriptions)
        out = evolve(pipe, section="references", settings=refs, invalidate=DIRTY if (pipe["settings"].get("prompt") or {}).get("source") == "raw" else DIRTY_PROMPT,
                     artifacts={"reference_images": images, "reference_masks": masks})
        return io.NodeOutput(out, at(images, 0), at(images, 1), at(images, 2), at(images, 3),
                             at(masks, 0), at(masks, 1), at(masks, 2), at(masks, 3))


NODES = [ImageReferences]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

"""A picture only the prompt writer sees: it never reaches the encoder, an edit or the sampler."""
from pathlib import Path

import folder_paths
import node_helpers
import numpy as np
import torch
from PIL import Image, ImageOps
from comfy_api.latest import io

from .contracts import schema as nodes_schema, PIPE, ensure_pipe, evolve
from .media import input_path

Pipe = io.Custom(PIPE)
# a different writer reference writes a different prompt
INVALIDATE = ("text", "writer", "positive", "negative")
NONE = "(none)"
EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff")


def input_images():
    """Every picture inside ComfyUI's input folder, subfolders included, as the node's picker list."""
    root = Path(folder_paths.get_input_directory())
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*")
                  if path.is_file() and path.suffix.lower() in EXTENSIONS)


class WriterReference(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("PROMPT", "WRITER_REFERENCE", "Picture for the Prompt Writer",
            description="A picture for the prompt writer alone. Wire it in front of the Prompt node: the writer looks at it while it writes, "
                        "and nothing else in the workflow ever sees it. Say in the instructions what to take from it, for example the framing, "
                        "the positions of the people or the mood.",
            inputs=[Pipe.Input("pipe"),
                    # no upload flag: the frontend would draw a second preview under the node's own picker
                    io.Combo.Input("image", options=[NONE, *input_images()], default=NONE,
                                   tooltip="Picture the writer looks at. Never encoded, never edited, never sampled. (none): the writer writes from the text alone."),
                    io.Image.Input("image_in", optional=True, tooltip="Use this picture instead of the file picked above."),
                    io.Boolean.Input("enabled", default=True, tooltip="Off passes the pipe through unchanged."),
                    io.String.Input("instructions", default="", multiline=True,
                                    tooltip="What to take from the picture, in your own words: 'copy the position of the people', 'same framing and light'.")],
            outputs=[Pipe.Output()])

    @classmethod
    def validate_inputs(cls, **kwargs):
        # the picked picture may have been renamed or removed since the workflow was saved
        return True

    @classmethod
    def fingerprint_inputs(cls, image=NONE, enabled=True, **kwargs):
        from .media import changed
        if image in (NONE, ""):
            return (NONE, enabled)
        try:
            return changed(image, enabled)
        except ValueError:
            return "missing"

    @classmethod
    def execute(cls, pipe, image=NONE, image_in=None, enabled=True, instructions=""):
        pipe = ensure_pipe(pipe)
        settings = {"enabled": bool(enabled), "instructions": instructions or ""}
        picture = None
        if enabled:
            if image_in is not None:
                picture = image_in[:1]
            elif image not in (NONE, ""):
                with node_helpers.pillow(Image.open, str(input_path(image))) as opened:
                    frame = node_helpers.pillow(ImageOps.exif_transpose, opened)
                    picture = torch.from_numpy(np.array(frame.convert("RGB"), dtype=np.float32) / 255.0)[None]
        return io.NodeOutput(evolve(pipe, section="writer_reference", settings=settings,
                                    artifacts={"writer_reference_image": picture}, invalidate=INVALIDATE))


NODES = [WriterReference]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

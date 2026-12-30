"""One reference manager: ordered picture, video and voice lanes with names and
descriptions, filled from the node's own panel and handed to the writer/encoder.
"""
import json


from comfy_api.latest import io

from .contracts import schema, PIPE, ensure_pipe, evolve
from . import focus, media, people
from .h3 import DIRTY, grown, video_at_24
from ..console import say

Pipe = io.Custom(PIPE)

KINDS = ("image", "video", "audio")
LANES = {"image": "Pictures", "video": "Videos", "audio": "Voices"}


def parse(items):
    try:
        data = json.loads(items or "[]")
    except ValueError as exc:
        raise ValueError("Reference list is not valid JSON.") from exc
    if not isinstance(data, list):
        raise ValueError("Reference list must be a list.")
    return [item for item in data if isinstance(item, dict)]


def _load(pipe, item, sam3_checkpoint="auto", loaded=None):
    kind = item.get("kind")
    file = item.get("file") or ""
    if kind not in KINDS or not file:
        raise ValueError("Every reference needs a kind and a file.")
    if kind == "image":
        options = {name: item[name] for name in focus.DEFAULTS if name in item}
        try:
            result = media.LoadImage.execute(pipe=pipe, filename=file, role="reference", enabled=True, sam3_checkpoint=sam3_checkpoint, loaded=loaded, **options).args
        except ValueError as error:
            if not options.get("focus"):
                raise
            say(f"reference {item.get('name') or file!r} is used whole: {error}", "warn")
            result = media.LoadImage.execute(pipe=pipe, filename=file, role="reference", enabled=True).args
        return result[0], {"kind": "image", "data": result[1], "mask": result[2]}, None
    if kind == "video":
        result = media.LoadVideo.execute(pipe=pipe, filename=file, role="reference", enabled=True).args
        return result[0], {"kind": "video", "data": result[1], "audio": result[2], "fps": result[3]}, None
    result = media.LoadAudio.execute(pipe=pipe, filename=file, enabled=True).args
    return result[0], {"kind": "audio", "data": result[1]}, None


def _sockets(group):
    """Autogrow values in socket order."""
    return [group[key] for key in sorted(group, key=lambda key: int(key.rsplit("_", 1)[1]))] if group else []


def _pictures_allowed(pipe):
    """How many pictures the current reference mode uses: one for a first frame, two with a last one, up to H3's nine for references."""
    mode = str(pipe["settings"].get("references", {}).get("mode", "t2v")).lower().split(" - ")[0]
    return {"t2v": 0, "l2v": 0, "i2v": 1, "fl2v": 2, "ref2v": 9, "continue": 9}.get(mode, 9)


class ReferenceManager(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("REFERENCES", "MANAGER", "Video Reference List",
                      description="Ordered picture, video and voice references, each with a name and an optional description. Row order sets the <Picture N>/<Video N>/<Audio N> numbering; media from sockets follows the rows.",
                      inputs=[Pipe.Input("pipe", optional=True),
                              io.String.Input("items", default="[]", multiline=True),
                              io.String.Input("names", default="", tooltip="Comma-separated reference names to use this run; empty uses every enabled reference."),
                              io.Float.Input("extra_video_fps", default=24.0, min=0.01, max=1000, tooltip="Frame rate of the videos connected to extra_videos.", step=1.0),
                              grown(io.Image, "extra_images"), grown(io.Image, "extra_videos"), grown(io.Audio, "extra_audios"),
                              io.Combo.Input("sam3_checkpoint", options=focus.checkpoints(), default="auto", optional=True, tooltip="Used by rows whose Focus is on.")],
                      outputs=[Pipe.Output()])

    @classmethod
    def fingerprint_inputs(cls, items="[]", **kwargs):
        stamps = []
        for item in parse(items):
            for file in [item.get("file", ""), *(entry["file"] for entry in people.pictures(item) or [])]:
                try:
                    stamps.append(media.changed(file))
                except (ValueError, OSError):
                    stamps.append("missing")
        return "|".join(stamps)

    @classmethod
    def execute(cls, pipe=None, items="[]", names="", extra_video_fps=24.0, extra_images=None, extra_videos=None, extra_audios=None, sam3_checkpoint="auto"):
        pipe = ensure_pipe(pipe)
        entries = []
        loaded = {}
        # the edit mode says how many pictures this job uses; the rest are left in the row disabled, so nothing
        # downstream sees them and no workflow has to be rewired between modes
        allowance = _pictures_allowed(pipe)
        seen_pictures = 0
        for item in parse(items):
            if item.get("enabled") is False:
                continue
            if allowance and item.get("kind") == "image":
                seen_pictures += 1
                if seen_pictures > allowance:
                    continue

            try:
                pipe, entry, _ = _load(pipe, item, sam3_checkpoint, loaded)
            except (OSError, ValueError) as error:
                # a row can outlive its file (deleted or replaced): skip it instead of failing the whole run
                say(f"reference {item.get('file')!r} skipped: {error}", "warn")
                continue
            entries.append({**entry, "name": item.get("name") or "", "description": item.get("description", ""), **{name: item[name] for name in ("person", "view", "clothes") if item.get(name)}})
        for batch in _sockets(extra_images):
            entries += [{"kind": "image", "data": batch[index:index + 1], "name": "", "description": ""} for index in range(batch.shape[0])]
        entries += [{"kind": "video", "data": frames, "audio": None, "fps": extra_video_fps, "name": "", "description": ""} for frames in _sockets(extra_videos)]
        entries += [{"kind": "audio", "data": audio, "name": "", "description": ""} for audio in _sockets(extra_audios)]
        numbers = dict.fromkeys(KINDS, 0)
        for entry in entries:
            numbers[entry["kind"]] += 1
            label = {"image": "Picture", "video": "Video", "audio": "Audio"}[entry["kind"]]
            entry["name"] = entry["name"] or f"{label} {numbers[entry['kind']]}"
        wanted = [name.strip() for name in names.split(",") if name.strip()]
        if wanted:
            by_name = {entry["name"]: entry for entry in entries}
            missing = [name for name in wanted if name not in by_name]
            if missing:
                raise ValueError("Unknown references: " + ", ".join(missing))
            entries = [by_name[name] for name in wanted]
        numbers = dict.fromkeys(KINDS, 0)
        descriptions = []
        for entry in entries:
            numbers[entry["kind"]] += 1
            descriptions.append({"name": entry["name"], "kind": entry["kind"], "description": entry["description"], "index": numbers[entry["kind"]], **{name: entry[name] for name in ("person", "view", "clothes") if entry.get(name)}})
        images = [entry["data"] for entry in entries if entry["kind"] == "image"]
        image_masks = [entry.get("mask") for entry in entries if entry["kind"] == "image"]
        videos = [entry for entry in entries if entry["kind"] == "video"]
        audios = [entry["data"] for entry in entries if entry["kind"] == "audio"]
        clips = [video_at_24(entry["data"], entry.get("fps", 24)) for entry in videos]
        refs = dict(pipe["settings"].get("references", {}), selected_names=[entry["name"] for entry in entries], descriptions=descriptions)
        return io.NodeOutput(evolve(pipe, section="references", settings=refs, invalidate=DIRTY + ("reference_video", "reference_audio"), artifacts={
            "reference_images": images, "reference_masks": image_masks,
            "reference_videos": clips, "reference_video_audios": [entry.get("audio") for entry in videos],
            "reference_audios": audios, "reference_video": clips[0] if clips else None,
            "reference_video_audio": videos[0].get("audio") if videos else None,
            "reference_audio": audios[0] if audios else None, "reference_video_fps": 24}))


NODES = [ReferenceManager]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

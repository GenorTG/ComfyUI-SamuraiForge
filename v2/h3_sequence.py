"""Inspected multipart plans; execution delegates to the explicit H3 stages."""
import json
import math
import random
import re
import time
import uuid

from . import h3_plan, h3_runs
from .prompting import H3PromptWriter, _h3_sections, free_writer, lora_facts, writer_from_pipe, writer_inputs

import psutil
import torch

import comfy.memory_management
import comfy.model_management
import comfy.nested_tensor
from comfy_api.latest import io
from server import PromptServer
from comfy_extras import nodes_minimax_h3 as core
from .shared import SAVE_FOLDER, expand_tokens
from .contracts import schema as nodes_schema, PIPE, ensure_pipe, evolve, patch_models, require
from .. import frame_buffer, video_save
from ..console import say

Pipe = io.Custom(PIPE)
Writer = io.Custom("SAMURAI_V2_WRITER_MODEL")


def schema(key, title, inputs, outputs=None):
    return nodes_schema("H3", key, title, inputs, outputs)


class H3Parts(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("PARTS", "Video Story Parts", [Pipe.Input("pipe", optional=True),
            io.String.Input("parts_json", default='[{"text":"", "seconds":5}]', multiline=True),
            io.Combo.Input("seed_policy", options=["increment", "fixed", "explicit"], default="increment"),
            io.String.Input("story", default="", multiline=True, optional=True,
                            tooltip="What holds for every part: who is who, the look, the place. Raw parts start with it; the writer is told it for every part.")],
            [Pipe.Output("pipe"), io.String.Output("plan")])

    @classmethod
    def execute(cls, pipe=None, parts_json='[{"text":"", "seconds":5}]', seed_policy="increment", story=""):
        pipe = ensure_pipe(pipe, family="minimax_h3")
        from .h3 import checked
        checked(pipe)
        parts = json.loads(parts_json)
        if not isinstance(parts, list) or not parts:
            raise ValueError("Parts needs a nonempty JSON list of {text, seconds, seed?} objects.")
        plan = []
        prompt = pipe["settings"].get("prompt", {})
        fallback_text = (prompt.get("text") or "").strip()
        for index, part in enumerate(parts):
            if not isinstance(part, dict):
                raise ValueError(f"Part {index + 1} must be an object.")
            text = (part.get("text") or "").strip() or fallback_text
            if not text:
                raise ValueError(f"Part {index + 1} needs explicit, prompt text or an idea/action brief.")
            part = {**part, "text": text}
            seconds = float(part.get("seconds", pipe["settings"].get("format", {}).get("seconds", 5)))
            if not math.isfinite(seconds) or seconds <= 0:
                raise ValueError(f"Part {index + 1} needs a positive finite duration.")
            source = part.get("source", prompt.get("source", "raw"))
            if source not in ("raw", "idea", "action"):
                raise ValueError(f"Part {index + 1} source must be raw, idea or action.")
            item = {"text": text, "seconds": seconds, "source": source}
            if "seed" in part:
                item["seed"] = int(part["seed"]) % 2**64
            # a cut: this part takes nothing from the one before it
            if index and part.get("new_scene"):
                item["new_scene"] = True
            # the part's own sound and camera, its choice of references, and what the Director's timeline pins into it
            item.update({name: part[name] for name in ("sound", "music", "camera", "refs", "guides", "exact") if part.get(name) not in (None, "")})
            if seed_policy == "explicit" and "seed" not in item:
                raise ValueError(f"Part {index + 1} needs an explicit seed.")
            plan.append(item)
        result = evolve(pipe, section="parts", settings={"plan": plan, "seed_policy": seed_policy, "story": story.strip()},
                        invalidate=("sequence_parts", "sequence_next", "sequence_report"))
        return io.NodeOutput(result, json.dumps(plan, ensure_ascii=False, indent=2))


class H3Continuity(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("CONTINUITY", "Video Clip Continuity", [Pipe.Input("pipe", optional=True),
            io.Combo.Input("mode", options=["independent", "last_frame", "continue"], default="continue"),
            io.Int.Input("carried_frames", default=22, min=1, max=124, tooltip="How much of the previous part's ending the next one replays and goes on from. H3 takes 5, 22, 39, 56 and so on; other numbers count as the one below."),
            io.Combo.Input("carry", options=["guide rows", "held in place"], default="guide rows", optional=True,
                           tooltip="How the replayed frames reach the model. guide rows: added beside the part as guides, which the part also makes again, so "
                                   "they cost twice. held in place: written into the part's start and kept there with a noise mask, at half the cost."),
            io.Combo.Input("transition", options=["cut", "crossfade"], default="cut",
                           tooltip="The picture at a join. cut: the new part takes over where its replayed frames end. crossfade blends the replay, which doubles anything that moved."),
            io.Int.Input("overlap_frames", default=0, min=0, max=3600),
            io.Boolean.Input("match_levels", default=True, tooltip="Match each part's brightness, colour and contrast to the end of the previous part."),
            io.Boolean.Input("anchor_color", default=False, optional=True,
                             tooltip="Against drift over many parts: each later part moves half way back to the first part's average colour, at most 6 levels of 255."),
            io.Int.Input("memory_frames", default=0, min=0, max=3, optional=True,
                         tooltip="With references (ref2v): also hand the next part still frames of the part before as extra reference pictures, so it knows the place and layout "
                                 "after a close-up. 1 is its first new frame, 2 adds its last, 3 adds its middle. Each one makes sampling a little slower.")])

    @classmethod
    def execute(cls, pipe=None, mode="continue", carried_frames=22, transition="cut", overlap_frames=0, match_levels=True, anchor_color=False, memory_frames=0, carry="guide rows"):
        pipe = ensure_pipe(pipe, family="minimax_h3")
        from .h3 import checked
        checked(pipe)
        return io.NodeOutput(evolve(pipe, section="continuity", settings={"mode": mode,
            "carried_frames": carried_frames, "carry": carry, "transition": transition, "overlap_frames": overlap_frames, "match_levels": match_levels,
            "anchor_color": anchor_color, **({"memory_frames": memory_frames} if memory_frames else {})}))


def story_note(prompt):
    """(what happens, last shot) of a finished H3 prompt."""
    body = re.split(r"(?m)^(?:overall_soundscape|non_diegetic_music):", prompt)[0]
    summary = re.search(r"(?ms)^summary:\s*(.*?)(?=^[a-z_]+:|\Z)", body)
    shots = re.findall(r"(?s)\[Shot \d+\].*?(?=\[Shot \d+\]|\Z)", body)
    return (summary.group(1) if summary else body).strip()[:400], (shots[-1] if shots else body).strip()[-700:]


_MUSIC = re.compile(r"(?ms)^non_diegetic_music:\s*(.*)\Z")
_SPOKEN = re.compile(r'(?i)\b(?:says?|said|whispers?|shouts?|asks?|replies|answers?|calls?|sings?)\b[^"\u201c.!?\n]{0,40}["\u201c]([^"\u201d\n]{2,})["\u201d]')
# the same with the line first: "How much?" he asks
_SPOKEN_FIRST = re.compile(r'(?i)["\u201c]([^"\u201d\n]{2,})["\u201d],?\s+(?:[\w-]+\s+){0,5}?(?:says?|said|whispers?|shouts?|asks?|replies|answers?|calls?|sings?)\b')
_SOUND = re.compile(r"(?ms)^overall_soundscape:\s*(.*?)(?=^non_diegetic_music:|\Z)")


def same_music(text, previous):
    """A part that carries on keeps the music of the part before: a new score at a join is heard as a cut."""
    before, here = _MUSIC.search(previous), _MUSIC.search(text)
    return text[:here.start(1)] + before.group(1).strip() if before and here else text


def writer_brief(pipe, index, clips, overlap, seen=""):
    """What the writer is told about the whole video before it writes one part; `seen` is how the clip before looks on its last frames."""
    parts = pipe["settings"]["parts"]
    total = len(parts["plan"])
    lines = [f"This is part {index + 1} of {total} of one long video that is generated one part at a time. Write only what this part's request above shows."] if total > 1 else []
    if index + 1 < total and not parts["plan"][index + 1].get("new_scene"):
        # a clip that ends winding down (pulled out, at rest, "no further motion") leaves the next one nothing to continue
        lines.append("The next part goes straight on from this one's last instant, so this part ends in the middle of what is under way: the act still going at full rhythm, "
                     "joined bodies still joined, nobody pulling out, finishing, separating, slowing to a stop or settling, unless this part's request says so. "
                     "The last sentence shows that ongoing motion, never that it ends or that nothing more happens.")
    if parts.get("story"):
        lines.append("Holds for every part: " + parts["story"])
    descriptions = [str(item.get("description", "")) for item in pipe["settings"].get("media", {}).values() if isinstance(item, dict) and item.get("description")]
    part = parts["plan"][index]
    descriptions += [item["description"] for item in pipe["settings"].get("references", {}).get("descriptions", [])
                     if item.get("description") and item.get("name") in part.get("refs", [item.get("name")])]
    if descriptions:
        lines.append("Reference descriptions:\n" + "\n".join(dict.fromkeys(descriptions)))
    new_scene = parts["plan"][index].get("new_scene", False)
    if clips and parts.get("outline"):
        # the plan's request already opens on the last instant of the clip before; its finished prompt here is copied by a small writer, lines and all
        lines.append("The video cuts to a new scene here: open it fresh, with its own first shot, and carry over only what holds for every part." if new_scene else
                     "It goes straight on from the part before: open on the request's first frame, with whatever was moving still moving and the camera where it was, "
                     "and go on into the request's own actions at once. Nothing said or done before is said or done again.")
    elif clips:
        earlier = list(enumerate(clips, 1))[-4:]
        lines.append("Already made, never show these events again:\n" + "\n".join(
            f"- Part {number}: {story_note(clip['artifacts']['text'])[0]}" for number, clip in earlier))
        if new_scene:
            lines.append("The video cuts to a new scene here: open it fresh, with its own first shot, and carry over only what holds for every part.")
        else:
            lines.append("The video so far ended with: " + story_note(clips[-1]["artifacts"]["text"])[1])
            # the join is read as one movement only when this part opens inside it: same cycle depth, rhythm, lean and grip
            lines.append("Open this part on a motion already under way: the first frame continues the same movement at the exact point the last shot ended — same phase of the movement "
                         "(mid pull-back, or driving in), same depth, same rhythm, same body lean and grip. The camera does not reset and the bodies do not settle; "
                         "the movement runs straight through the join at the same speed, so the two clips read as one take. Name that phase in the opening sentence.")
            sound = _SOUND.search(clips[-1]["artifacts"]["text"])
            if sound and not part.get("sound"):
                lines.append("The sound runs on without a break. Keep the same background sounds at the same loudness, named as here, and only add the sounds of the new actions: "
                             + sound.group(1).strip())
    if seen:
        lines.append("Seen on the last frames of the clip before, this is how it really ended. Where anything written says otherwise, this is right, and this part starts from it: " + seen)
    if overlap > 1:
        lines.append(f"The first {overlap / 24:.2f} seconds of this clip are already filmed: they are the end of that last shot, with its action still in progress. "
                     "Begin [Shot 1] by describing that ongoing action itself, every person and object exactly where and how it ended (what is held, filled, open or worn), "
                     f"and let the new action grow out of it after about {overlap / 24:.1f} seconds. It is one unbroken shot with the same camera, framing, place, "
                     "clothes and light: no new shot, no opening and no cut at that moment.")
        remembered = remembered_frames(pipe, clips[-1]) if clips else []
        if remembered or pipe["settings"].get("references", {}).get("mode") != "ref2v":
            lines.append(("The reference picture of the last frame of the clip before" if remembered else "An attached picture") + " is the frame this clip starts from: "
                         "take the camera distance, framing and everyone's positions from it, and reach any other view by moving the camera.")
    for guide in part.get("guides", []):
        at = guide["frame"] / 24
        if guide["note"] and guide["kind"] == "audio":
            lines.append(f"From about {at:.1f} seconds into this clip the sound is: {guide['note']}. Let the action fit it.")
        elif guide["note"]:
            lines.append(f"By about {at:.1f} seconds into this clip the picture is: {guide['note']}. Get there through continuous action, without a cut.")
    if part.get("camera"):
        lines.append("Camera for this part: " + part["camera"])
    # a split of one video prompt: each part has to stop where the next one's share begins
    if parts.get("outline"):
        lines.append("Show every action of this part's request in its order, with each person's sex and clothes as given, and end the clip on the state "
                     "the request ends on. The story only says who and where: take every camera distance and movement from this part's request. "
                     "Unless the request asks for a cut, film it as one unbroken shot: [Shot 1] only, and move the camera where the view has to change.")
        if index + 1 < total:
            lines.append("Later parts film what happens after that state: the description stops there, and its length comes from detail of what this part shows.")
    # asked to "close the video", small writers fade it out, which renders as washed-out colour
    lines.append("This is the final part: the action comes to rest. Light, colour, contrast and sharpness stay as they were to the last frame: no fade, "
                 "dissolve, glow, haze or other ending effect." if index + 1 == total else
                 "More parts follow: end with the action still under way.")
    return "\n".join(lines)


def remembered_frames(pipe, previous):
    """(moment, picture) of the part before that the next one gets as extra references: only with ref2v, and within H3's nine pictures."""
    wanted = pipe["settings"].get("continuity", {}).get("memory_frames", 0)
    if pipe["settings"].get("references", {}).get("mode") != "ref2v":
        return []
    base = len(pipe["artifacts"].get("reference_images") or []) - int(pipe["settings"]["references"].get("memory_count", 0))
    room = 9 - base
    # the last frame says most: it is where this clip starts from; the first shows the layout before the camera moved
    kept = [name for name in ("last", "first", "middle")[:max(0, min(wanted, room))] if name in previous["artifacts"].get("memory", {})]
    return [(name, previous["artifacts"]["memory"][name]) for name in ("first", "middle", "last") if name in kept]


def with_memory(pipe, remembered):
    """The pipe with frames of the part before as further reference pictures.

    Memory frames replace the ones from the part before: carrying them forward
    makes every later part encode more pictures, which grows the encode cost
    and the conditioning until H3's nine-picture limit is reached.
    """
    # the base references are the ones the user chose; memory frames from the
    # previous part were appended last and are dropped before adding this part's
    prior = int(pipe["settings"]["references"].get("memory_count", 0))
    images = list(pipe["artifacts"].get("reference_images") or [])
    described = list(pipe["settings"]["references"].get("descriptions", []))
    if prior:
        images = images[:-prior]
        described = described[:-prior]
    for moment, picture in remembered:
        images.append(picture)
        described.append({"name": f"{moment} frame of the clip before", "kind": "image", "index": len(images), "memory": True,
                          "description": f"the {moment} frame of the clip before this one, from this same video: the same people, place, objects, positions, clothes "
                                         "and light. Not a new person and not a new scene; keep everything it shows where and how it is."})
    return evolve(pipe, section="references",
                  settings=dict(pipe["settings"]["references"], descriptions=described, memory_count=len(remembered)),
                  artifacts={"reference_images": images})


def anchor_color(images, anchor, overlap):
    """Moves a part half way back to the first part's average colour, at most 6 levels, easing in after the replayed frames."""
    shift = ((anchor - images[::4].float().mean((0, 1, 2))) * 0.5).clamp(-6 / 255, 6 / 255)
    weight = ((torch.arange(images.shape[0], device=images.device) - overlap) / 72).clamp(0, 1)
    for start in range(0, images.shape[0], 16):
        part = images[start:start + 16]
        part.add_((weight[start:start + 16, None, None, None] * shift).to(part.dtype)).clamp_(0, 1)
    return images


def lead_frames(pipe):
    """The length of the video the first part goes on from, 0 without one."""
    lead = pipe["artifacts"].get("lead_video")
    if lead is None and pipe["settings"].get("references", {}).get("mode") == "continue":
        lead = pipe["artifacts"].get("reference_video")
    return 0 if lead is None else lead.shape[0]


def layout(pipe, lead=0):
    """(first new frame, new frames, replayed frames) of every planned part. `lead` is the length of a video the first part goes on from.
    A part renders on H3's 17k + 5 grid, so it comes out up to 16 frames longer than asked: the next part asks for that much less.
    Without this a continued part, its replayed frames on top, lands one frame past a grid step and renders a whole step more,
    which sampled about 30% slower for nothing the plan asked for."""
    from . import h3
    continuity = pipe["settings"].get("continuity", {})
    result, start, previous, surplus = [], 0, lead, 0
    for index, part in enumerate(pipe["settings"]["parts"]["plan"]):
        carries = previous > 1 and (index == 0 or continuity.get("mode", "continue") == "continue" and not part.get("new_scene"))
        overlap = h3.carried_count(pipe, previous) if carries else 0
        overlap = max(0, overlap)
        asked = math.ceil(part["seconds"] * 24)
        frames = core.align_frame_count(max(5, asked - surplus + overlap))
        surplus += frames - overlap - asked
        result.append((start, frames - overlap, overlap))
        start, previous = start + frames - overlap, frames
    return result


def choose_references(pipe, names):
    """The pipe with only the named references, numbered anew."""
    kept, banks, numbers = [], {"image": [], "video": [], "audio": []}, dict.fromkeys(("image", "video", "audio"), 0)
    for entry in pipe["settings"]["references"].get("descriptions", []):
        if entry["name"] not in names:
            continue
        kind, old = entry["kind"], entry["index"] - 1
        numbers[kind] += 1
        kept.append(dict(entry, index=numbers[kind]))
        banks[kind].append(old)
    a = pipe["artifacts"]
    videos = [a["reference_videos"][i] for i in banks["video"]]
    soundtracks = [a["reference_video_audios"][i] for i in banks["video"]]
    audios = [a["reference_audios"][i] for i in banks["audio"]]
    return evolve(pipe, section="references", settings=dict(pipe["settings"]["references"], descriptions=kept, selected_names=[entry["name"] for entry in kept]),
                  artifacts={"reference_images": [a["reference_images"][i] for i in banks["image"]], "reference_videos": videos,
                             "reference_video_audios": soundtracks, "reference_audios": audios, "reference_video": videos[0] if videos else None,
                             "reference_video_audio": soundtracks[0] if soundtracks else None, "reference_audio": audios[0] if audios else None})


def part_pipe(pipe, index, previous):
    """(pipe, frames replayed from the previous part) set up to render one part: its length, references and continuity."""
    from . import h3
    plan = pipe["settings"]["parts"]["plan"]
    continuity = pipe["settings"].get("continuity", {})
    how = continuity.get("mode", "continue")
    linked = how != "independent" and len(plan) > 1
    if plan[index].get("new_scene"):
        how = "independent"
    base = pipe["settings"].get("references", {}).get("mode", "t2v")
    refs = dict(pipe["settings"].get("references", {}))
    artifacts = {"text": plan[index]["text"]}
    # a last frame ends the video, not its first part
    if linked and base in ("l2v", "fl2v"):
        if index == 0 or plan[index].get("new_scene"):
            refs["mode"] = "i2v" if base == "fl2v" and index == 0 else "t2v"
        if index == len(plan) - 1:
            artifacts["end_frame"] = require(pipe, "last_frame")
    if previous is not None and how != "independent":
        if base == "ref2v":
            # the references keep applying; the previous ending is anchored on top of them
            images = require(previous, "images")
            if how == "last_frame":
                artifacts["carried_video"] = images[-1:].clone()
            else:
                artifacts.update(carried_video=images, carried_audio=require(previous, "audio"))
        elif how == "last_frame":
            refs["mode"] = "i2v"
            artifacts["first_frame"] = require(previous, "images")[-1:].clone()
        else:
            refs["mode"] = "continue"
            artifacts.update(reference_video=require(previous, "images"), reference_audio=require(previous, "audio"),
                             reference_video_fps=24, continue_fps=24)
    # the video the Director's timeline starts from
    if index == 0 and previous is None and pipe["artifacts"].get("lead_video") is not None:
        lead, sound = pipe["artifacts"]["lead_video"], pipe["artifacts"].get("lead_audio")
        if base == "ref2v":
            artifacts.update(carried_video=lead, carried_audio=sound)
        else:
            refs["mode"] = "continue"
            artifacts.update(reference_video=lead, reference_audio=sound, reference_video_fps=24, continue_fps=24)
    source = artifacts.get("carried_video")
    if source is None and refs.get("mode") == "continue":
        source = artifacts.get("reference_video")
        if source is None:
            source = h3.video_at_24(require(pipe, "reference_video"), pipe["artifacts"].get("reference_video_fps", pipe["artifacts"].get("continue_fps", 24)))
    overlap = h3.carried_count(pipe, source.shape[0]) if source is not None and source.shape[0] > 1 else 0
    # the replayed frames come on top of the new ones the layout gives this part
    frames = layout(pipe, lead_frames(pipe))[index][1] + overlap
    guides = []
    for guide in plan[index].get("guides", []):
        held = pipe["artifacts"]["timeline_media"][guide["media"]]
        frame = min(guide["frame"], frames - overlap - 1)
        # a picture on a part's first or last frame is that frame wherever the model can be given one
        first, last = frame <= 1, frame >= frames - overlap - 2
        if guide["kind"] == "picture" and (first or last) and refs.get("mode", "t2v") in ("t2v", "i2v", "l2v", "fl2v"):
            artifacts["first_frame" if first else "last_frame"] = held["image"]
            had = refs.get("mode", "t2v")
            opens, ends = first or had in ("i2v", "fl2v"), last or had in ("l2v", "fl2v")
            refs["mode"] = "fl2v" if opens and ends else "i2v" if opens else "l2v"
            continue
        guides.append((overlap + frame, held.get("image"), held.get("audio")))
    if guides:
        artifacts["guides"] = guides
    if base == "ref2v":
        if "refs" in plan[index]:
            pipe = choose_references(pipe, plan[index]["refs"])
        if previous is not None and how != "independent":
            pipe = with_memory(pipe, remembered_frames(pipe, previous))
        refs = pipe["settings"]["references"]
    working = evolve(pipe, section="format", settings=dict(pipe["settings"]["format"], frames=frames, seconds=frames / 24),
                     artifacts=artifacts, invalidate=h3.DIRTY)
    return evolve(working, section="references", settings=refs), overlap


def written(working, part, brief, writer_model, seed):
    """The part's pipe with its prompt: raw text in the H3 sections, or the writer's."""
    prompt = dict(working["settings"].get("prompt", {}))
    if part["text"] != prompt.get("text"):
        # an Idea Advanced prompt's spoken lines belong to its own text, not to every part
        for name in ("origin", "speech"):
            prompt.pop(name, None)
    prompt.update(text=part["text"], source=part.get("source", "raw"))
    prompt.update({key: part[name] for name, key in (("sound", "soundscape"), ("music", "music")) if part.get(name)})
    prompt.pop("brief", None)
    prompt["drafted"] = "ends" in part
    prompt.pop("exact", None)
    # words quoted as speech have to reach the written prompt, or nobody says them
    spoken = list(dict.fromkeys(sorted(_SPOKEN.findall(part["text"]) + _SPOKEN_FIRST.findall(part["text"]), key=part["text"].find)))
    if spoken and prompt["source"] != "raw" and not prompt.get("speech"):
        prompt["speech"] = spoken
    if prompt["source"] == "raw":
        working = evolve(working, section="prompt", settings=dict(prompt, exact=bool(part.get("exact"))), invalidate=("writer",))
        text = part["text"]
        # a finished prompt, section headings included, or a LoRA's own template is used as written
        if not part.get("exact") and not re.search(r"(?m)^overall_soundscape:", text):
            story = working["settings"]["parts"].get("story", "")
            if story:
                text = (text if "[Shot 1]" in text else "[Shot 1] " + text).replace("[Shot 1]", f"[Shot 1] {story}\n", 1)
            text = _h3_sections(working, text, prompt.get("soundscape", ""), prompt.get("music", "N/A"))
        return evolve(working, artifacts={"text": text, "writer": {"status": "raw", "attempts": [], "validation": []}})
    writer_pipe = working
    if working["settings"]["references"].get("mode") == "continue":
        # Writer vision uses the last frame; the full AV tail remains on the generation pipe.
        writer_pipe = evolve(writer_pipe, section="references",
            settings=dict(working["settings"]["references"], mode="i2v"),
            artifacts={"first_frame": require(working, "reference_video")[-1:].clone(), "reference_images": []},
            invalidate=("last_frame", "reference_video", "reference_audio"))
    writer_pipe = evolve(writer_pipe, section="prompt", settings=dict(prompt, brief=brief),
                         invalidate=("writer",))
    # the Director's model and API pick go along: left out, the writer node falls back to its own default, the local model
    llm = writer_inputs(working["settings"]["writer_llm"]) if working["settings"].get("writer_llm") else {}
    writer_pipe = H3PromptWriter.execute(writer_pipe, writer_model=writer_model, seed=seed % 2**32, **llm, **working["settings"].get("writer_options", {})).args[0]
    if working["settings"].get("writer_llm", {}).get("llm_backend") != "api":
        comfy.model_management.unload_all_models()
        comfy.model_management.soft_empty_cache()
    # the LoRAs the writer added load on this part's models, in both passes
    picked = {name: writer_pipe["artifacts"][name] for name in ("model", "second_pass", "clip", "lora_triggers", "lora_report")
              if writer_pipe["artifacts"]["writer"].get("auto_loras") and name in writer_pipe["artifacts"]}
    if picked:
        working = evolve(working, section="auto_loras", settings=writer_pipe["settings"]["auto_loras"], artifacts=picked)
    return evolve(working, section="prompt", settings=prompt, artifacts={"text": require(writer_pipe, "text"),
                  "writer": writer_pipe["artifacts"]["writer"]})


def save_first_pass(working, node_id, index):
    """Saves a part's first pass as a video before the second pass starts, so there is something to show if that one fails."""
    from . import h3
    first = h3.decode(working, **working["settings"].get("decode", {}))["artifacts"]
    saved = video_save.SAMURAI_SaveVideo().save(first["images"], 24, expand_tokens(f"{SAVE_FOLDER}/first_pass_part{index + 1}", working), "h264 (cpu x264)", "fast",
        "quality", 20, 40, "8", True, False, False, audio=first["audio"], audio_bitrate_kbps=192)["ui"]["images"][0]
    say(f"Part {index + 1}: first pass saved as {saved['filename']}.", "done")
    if node_id is not None and PromptServer.instance.client_id is not None:
        PromptServer.instance.send_sync("samuraiforge.v2.clip", {"node": str(node_id), "index": index, "video": saved, "prompt_id": PromptServer.instance.last_prompt_id}, PromptServer.instance.client_id)


def own_seed(pipe, name, index):
    """The seed the Director gives the writer or the second pass apart from the video seed, counted up per part like it; None without one."""
    seed = pipe["settings"].get("seeds", {}).get(name)
    return None if seed is None else (seed + (index if pipe["settings"]["parts"]["seed_policy"] == "increment" else 0)) % 2**64


def second_seed(pipe, seed, index):
    """The second pass's seed: its own, or the first pass's plus 7."""
    own = own_seed(pipe, "second_pass", index)
    return (seed + 7) % 2**64 if own is None else own


def render(pipe, working, seed, keep_first_pass, node_id=None, label="", index=0, first_pass_file=False):
    """Encodes and samples one part: its latents by name."""
    from . import h3
    sampling = pipe["settings"]["sampling"]
    free_writer()
    t0 = time.perf_counter()
    working = h3.retry_unloaded("encoding", lambda: h3.encode(working))
    t_encode = time.perf_counter() - t0
    # the live preview is built in: the sampler sends frames to the node running the
    # sequence (the Director), at the preview settings on the pipe
    preview = pipe["settings"].get("preview") or {}
    if node_id is not None and preview.get("enabled", True):
        from .. import preview_override, preview_decoder
        frames = int(preview.get("preview_frames", 0))
        working = evolve(working, artifacts=patch_models(working, lambda model: preview_override.apply(model, node_id, label="Director",
                                         max_resolution=int(preview.get("max_resolution", 512)),
                                         quality=int(preview.get("preview_quality", 80)),
                                         suppress_default=bool(preview.get("override_default_preview", True)),
                                         frames=frames if frames > 0 else 4096,  # 0 = every frame
                                         fps=int(preview.get("preview_fps", 12)),
                                         tiny_vae=preview.get("tiny_vae") or preview_decoder.default_decoder())))
    # the text encoder is the biggest resident model; drop it before sampling/decode
    working = evolve(working, invalidate=("clip",))
    comfy.model_management.unload_all_models()
    comfy.model_management.soft_empty_cache(force=True)
    t1 = time.perf_counter()
    working = h3.sample(working, **dict(sampling["first"], seed=seed))
    t_sample = time.perf_counter() - t1
    tensors = {}
    t_refine = 0.0
    if pipe["settings"].get("upscale", {}).get("enabled", False):
        # the first pass's sound is always kept: the refine pass rebuilds it in a few steps, and the soundtrack comes from it by default
        first_video, tensors["first_audio"] = (value.cpu() for value in working["artifacts"]["latent"]["samples"].unbind())
        if keep_first_pass:
            tensors["first_video"] = first_video
        if first_pass_file:
            save_first_pass(working, node_id, index)
        working = h3.H3LatentUpscale.execute(working).args[0]
        t2 = time.perf_counter()
        working = h3.refine_sample(working, **dict(sampling["refine"], seed=second_seed(pipe, seed, index)))
        t_refine = time.perf_counter() - t2
    tensors["video"], tensors["audio"] = (value.cpu() for value in working["artifacts"]["latent"]["samples"].unbind())
    say(f"{label + ' ' if label else ''}render: encode {t_encode:.1f}s, first pass {t_sample:.1f}s" + (f", refine {t_refine:.1f}s" if t_refine else ""), "done")
    return working, tensors


def restore(working, record, tensors, name="video"):
    """The part's pipe holding one of a take's latents, ready to decode."""
    prefix = "first_" if name == "first_video" else ""
    latent = {"samples": comfy.nested_tensor.NestedTensor((tensors[prefix + "video"], tensors[prefix + "audio"]))}
    artifacts = {"latent": latent, "text": record["text"], "writer": record["writer"]}
    if not prefix and "first_audio" in tensors:
        artifacts["first_pass_audio"] = tensors["first_audio"]
    return evolve(working, section="format", settings=dict(working["settings"]["format"], width=record["width"], height=record["height"]),
                  artifacts=artifacts)


def preview_file(previous, current, overlap, transition, level):
    """A temporary video of the join and the new part, for the review panel."""
    from . import h3
    if previous is not None:
        count = min(previous["artifacts"]["images"].shape[0], max(48, overlap + 24))
        audio = previous["artifacts"]["audio"]
        tail = evolve(previous, artifacts={"images": previous["artifacts"]["images"][-count:],
                      "audio": dict(audio, waveform=audio["waveform"][..., -round(count / 24 * audio["sample_rate"]):])})
        current = h3.join(tail, current, overlap, transition, level)
    saved = video_save.SAMURAI_SaveVideo().save(current["artifacts"]["images"], 24, "SamuraiForge_review", "h264 (cpu x264)", "fast",
        "quality", 20, 40, "8", False, False, False, audio=current["artifacts"]["audio"], audio_bitrate_kbps=192)
    return saved["ui"]["images"][0]


def jumps(images, overlap):
    """Whether the picture jumps to another view where the replayed frames end, which the join would show as a cut."""
    small = images[:, ::8, ::8].float()
    steps = (small[1:] - small[:-1]).abs().mean((1, 2, 3))
    return bool(steps[overlap - 1:overlap + 8].max() > max(.07, 5 * float(steps.median())))


def ask_prompt(node_id, working, index, total, beat, prompted, can_rewrite, ask_user=True, check=None):
    """The answer to a written prompt shown before it renders, with an edited text already checked."""
    from . import h3
    notice = ""
    while True:
        reply = h3_runs.ask(node_id, {"stage": "prompt", "index": index, "total": total, "beat": beat, "text": prompted["artifacts"]["text"],
                                      "notice": notice, "can_rewrite": can_rewrite, "ask_user": ask_user, **({"check": check} if check else {})},
                            None if ask_user else {"action": "render", "text": prompted["artifacts"]["text"]})
        if reply["action"] not in ("render", "render_all") or not ask_user and reply["text"] == prompted["artifacts"]["text"]:
            return reply
        try:
            mode = working["settings"]["references"].get("mode", "t2v")
            h3.check_syntax(h3.repaired(reply["text"], working, mode), mode)
            return reply
        except ValueError as error:
            notice = str(error)


def run_sequence(node_id, pipe, max_parts, save_first_pass, resume, writer_model, run_name, review, review_prompts=False, progress_text=True, chat_check="", joined=None,
                 first_pass_files=False, first_pass_decoder=None):
    """Renders, reviews and joins the parts planned on the pipe, for the node `node_id`.

    `chat_check` is the video idea the page's chat compares each prompt with; empty leaves the chat out.
    `joined` is what the caller does to the finished video, so a change of only that does not count as asking for a new one."""
    pipe = ensure_pipe(pipe, family="minimax_h3")
    if not pipe["settings"].get("parts"):
        raise ValueError("Connect Parts before Sequence.")
    from . import h3
    h3.checked(pipe)
    continuity = pipe["settings"].get("continuity", {})
    say(f"continuity: {continuity.get('mode')} carried {continuity.get('carried_frames')} {continuity.get('transition')} overlap {continuity.get('overlap_frames')} match {continuity.get('match_levels')} memory {continuity.get('memory_frames', 0)} frames")
    plan = pipe["settings"]["parts"]["plan"]
    policy = pipe["settings"]["parts"]["seed_policy"]
    sampling = pipe["settings"]["sampling"]
    continuity = pipe["settings"].get("continuity", {})
    fmt = pipe["settings"]["format"]
    if writer_model is None and any(part.get("source", "raw") != "raw" for part in plan):
        writer_model = writer_from_pipe(pipe)
        if writer_model is None:
            raise ValueError("Writing ideas or actions needs a writer model: put a Prompt Writer node before Parts and pick the model there.")
    if (review or review_prompts or chat_check) and (node_id is None or not h3_runs.watched()):
        say("no open ComfyUI page queued this run (API or headless): every review is accepted.")
        review = review_prompts = False
        chat_check = ""
    if resume is not None:
        h3.checked(resume)
        if resume["artifacts"].get("sequence_format") != fmt:
            raise ValueError("Resume pipe has different source format settings.")
        if any(resume["settings"].get(key) != pipe["settings"].get(key) for key in ("parts", "models", "sampling", "continuity", "upscale")):
            raise ValueError("Resume pipe has different plan, models, sampling or continuity settings.")
    clips = list(resume["artifacts"].get("sequence_parts", [])) if resume is not None else []
    assembled = resume if clips else None
    first_pass = resume["artifacts"].get("sequence_first_pass") if clips else None
    report = list(resume["artifacts"].get("sequence_report", [])) if clips else []
    second_pass = pipe["settings"].get("upscale", {}).get("enabled", False)
    keep_first = second_pass and save_first_pass
    runs = h3_runs.folder(run_name)
    seeds = [part.get("seed", (sampling["first"]["seed"] + (index if policy == "increment" else 0)) % 2**64) for index, part in enumerate(plan)]
    if runs:
        asked = h3_runs.whole(pipe, joined)
        # own writer and second pass seeds make another video as much as the video seed does
        made_with = [*seeds, *(f"{name} {value}" for name, value in sorted(pipe["settings"].get("seeds", {}).items()))]
        round_id = h3_runs.round_of(runs, asked, made_with)
    rendered, abandoned = 0, False
    # a planned clip is written out when its turn comes, from how the clip before it really ended
    drafting, before = pipe["settings"]["parts"].get("drafting"), {}
    # the joined video is written into one file the length of the whole plan: it does not grow in RAM with every part,
    # and the parts before are not copied again at each join
    capacity = sum(round(entry["seconds"] * fmt["fps"]) + 128 for entry in plan)
    video_out = first_out = None

    def status(message):
        say(f"{message}")
        if node_id is not None and progress_text:
            PromptServer.instance.send_progress_text(message, node_id)

    # ComfyUI keeps the last run's frames until RAM runs out, and a long video then renders from swap: let go of everything this run does not reuse
    comfy.memory_management.extra_ram_release(psutil.virtual_memory().total)
    dtype = None
    for index in range(len(clips), len(plan)):
        comfy.model_management.throw_exception_if_processing_interrupted()
        # ComfyUI pins model weights from the previous part; release them before the
        # next encode so the encoder is not reading through accumulated RAM pressure
        if index:
            comfy.memory_management.extra_ram_release(psutil.virtual_memory().total)
        part = plan[index]
        previous = clips[-1] if clips else None
        cut = part.get("new_scene", False)
        working, overlap = part_pipe(pipe, index, previous)
        seed = seeds[index]
        linked = previous is not None and not cut and continuity.get("mode", "continue") != "independent"
        key = None
        if runs:
            key = h3_runs.fingerprint(pipe, part, previous["artifacts"].get("take") if linked else None,
                                      working["artifacts"].get("end_frame") is not None, round_id)
        saved = h3_runs.load(runs, index, key) if runs else None
        if saved is None and max_parts and rendered >= max_parts:
            break
        sent_back = 0
        written_with = own_seed(pipe, "writer", index)
        edited, writer_seed, stop, change, abandoned, retried = None, seed if written_with is None else written_with, False, "", False, False
        while True:
            if saved is None:
                status(f"Part {index + 1}/{len(plan)}: rendering")
                if edited is None:
                    if linked and part.get("source", "raw") != "raw" and "seen" not in before:
                        status(f"Part {index + 1}/{len(plan)}: looking at how the part before ended")
                        before["seen"] = h3_plan.seen_end(pipe, previous["artifacts"]["images"], writer_seed, writer_model)
                        before["ends"] = before["seen"] or before.get("ends", "")
                    if drafting and "ends" not in part:
                        status(f"Part {index + 1}/{len(plan)}: writing the clip out from the plan")
                        part = h3_plan.draft(pipe, part, index, before, writer_model, writer_seed)
                    brief = writer_brief(pipe, index, clips, overlap, before.get("seen", "") if linked else "") + (f"\n{change}" if change else "")
                    prompted = written(working, part, brief, writer_model, writer_seed)
                    # the LoRAs the writer picked show on the node at once, also when none fit
                    if part.get("source", "raw") != "raw" and working["settings"].get("writer_options", {}).get("auto_loras"):
                        picked = [{"name": entry["name"], "strength": entry["strength"], "why": entry.get("why", "")} for entry in prompted["artifacts"]["writer"].get("auto_loras") or []]
                        status(f"Part {index + 1}/{len(plan)}: auto LoRAs: " + (", ".join(f"{entry['name']} {entry['strength']}" for entry in picked) or "none fit this part"))
                        if node_id is not None and PromptServer.instance.client_id is not None:
                            PromptServer.instance.send_sync("samuraiforge.v2.loras", {"node": str(node_id), "index": index, "loras": picked, "prompt_id": PromptServer.instance.last_prompt_id}, PromptServer.instance.client_id)
                    if linked and part.get("source", "raw") != "raw" and not part.get("music"):
                        prompted = evolve(prompted, artifacts={"text": same_music(prompted["artifacts"]["text"], previous["artifacts"]["text"])})
                    if review_prompts or chat_check:
                        status(f"Part {index + 1}/{len(plan)}: waiting for {'the chat to check' if chat_check else 'you to approve'} the prompt")
                        rewrites = part.get("source", "raw") != "raw" and writer_model is not None
                        reply = ask_prompt(node_id, working, index, len(plan), part["text"], prompted, rewrites, review_prompts,
                                           {"idea": chat_check, "loras": lora_facts(working), "seconds": round(working["settings"]["format"]["seconds"], 2), "carried": round(overlap / 24, 2), "rewrites": h3_runs.CHAT_REWRITES - sent_back if rewrites else 0} if chat_check else None)
                        if reply["action"] == "rewrite":
                            sent_back += reply.get("by") == "chat"
                            writer_seed, change = random.getrandbits(32), h3_runs.criticism("prompt", prompted["artifacts"]["text"], reply.get("change", ""))
                            continue
                        if reply["action"] not in ("render", "render_all"):
                            abandoned = True
                            break
                        review_prompts = review_prompts and reply["action"] == "render"
                        prompted = evolve(prompted, artifacts={"text": reply["text"]})
                else:
                    prompted = evolve(working, section="prompt", settings=dict(working["settings"].get("prompt", {}), source="raw"),
                                      artifacts={"text": edited[0], "writer": edited[1]})
                # the prompt as it goes to the model, readable on the page while the part renders, whoever approved it
                if node_id is not None and PromptServer.instance.client_id is not None:
                    PromptServer.instance.send_sync("samuraiforge.v2.prompt", {"node": str(node_id), "index": index, "text": prompted["artifacts"]["text"], "prompt_id": PromptServer.instance.last_prompt_id},
                                                    PromptServer.instance.client_id)
                sampled, tensors = render(pipe, prompted, seed, keep_first, node_id, label=f"Part {index + 1}/{len(plan)}", index=index, first_pass_file=first_pass_files)
                record = {"take": uuid.uuid4().hex, "seed": seed, "seeds": {"writer": writer_seed, **({"second pass": second_seed(pipe, seed, index)} if second_pass else {})}, "text": prompted["artifacts"]["text"],
                          "writer": prompted["artifacts"]["writer"], "approved": not review,
                          "width": sampled["settings"]["format"]["width"], "height": sampled["settings"]["format"]["height"]}
                if runs:
                    h3_runs.save(runs, index, key, record, tensors)
                del sampled
                fresh = True
            else:
                status(f"Part {index + 1}/{len(plan)}: loading the saved take")
                record, tensors = saved
                seed, fresh = record["seed"], False
            before = {"ends": part.get("ends", ""), "filmed": record["text"]}
            t_dec = time.perf_counter()
            decoded = h3.decode(restore(working, record, tensors), **{"audio_from": pipe["settings"].get("upscale", {}).get("audio_from", "first pass"), **pipe["settings"].get("decode", {})})
            say(f"Part {index + 1}/{len(plan)} decode: {time.perf_counter() - t_dec:.1f}s")
            # Only decoded clips are retained for resume and continuity: a retained model patcher's refcount would pin
            # staged weights in VRAM, and two decoded clips on the card OOM a 16 GB GPU
            images = decoded["artifacts"]["images"]
            # the joined video is copied whole at every join: in float32 a long one pushes the model weights out of RAM
            dtype = dtype or frame_buffer.video_dtype(sum(entry["seconds"] for entry in plan) * fmt["fps"] * images[0].numel())
            decoded = evolve(decoded, artifacts={"images": images.to("cpu", dtype), "take": record["take"]},
                             invalidate=("model", "clip", "vae", "audio_vae", "decode_vae", "latent", "positive", "negative", "first_pass_audio"))
            comfy.model_management.unload_all_models()
            comfy.model_management.soft_empty_cache()
            # the LoRAs the writer added to this part, shown under its clip and in the report
            picked = [{"name": entry["name"], "strength": entry["strength"], "why": entry.get("why", "")} for entry in (record.get("writer") or {}).get("auto_loras") or []]
            # a finished part is shown as it decodes: the user watches the clip while the next one is written and sampled
            if node_id is not None and PromptServer.instance.client_id is not None:
                video = preview_file(None, decoded, 0, "cut", False)
                PromptServer.instance.send_sync("samuraiforge.v2.clip", {"node": str(node_id), "index": index, "video": video, "prompt_id": PromptServer.instance.last_prompt_id},
                                                PromptServer.instance.client_id)
            # a new scene is a plain cut: nothing overlaps and its colours are its own
            join_overlap = 0 if cut else overlap or continuity.get("overlap_frames", 0)
            transition = "cut" if cut else continuity.get("transition", "crossfade")
            level = not cut and continuity.get("match_levels", True)
            jumped = fresh and not cut and overlap > 1 and jumps(decoded["artifacts"]["images"], overlap)
            # a continued part that jumps away from the ending it was given gets one more try, written anew
            if jumped and not retried and edited is None:
                status(f"Part {index + 1}/{len(plan)}: it jumped to another view at the join; trying once more")
                retried, saved, seed, writer_seed = True, None, random.getrandbits(32), random.getrandbits(32)
                change = "the last try cut to another view where this clip begins; open on exactly the view and positions the video ended with"
                continue
            if continuity.get("anchor_color", False) and clips and not cut:
                anchor_color(decoded["artifacts"]["images"], clips[-1]["artifacts"]["scene_color"], overlap)
            if not review or (not fresh and record["approved"]):
                break
            notice = "This clip jumps to another view where it begins. Another seed or a new prompt may join better." if jumped else ""
            while True:
                status(f"Part {index + 1}/{len(plan)}: waiting for your review")
                reply = h3_runs.ask(node_id, {"index": index, "total": len(plan), "text": record["text"], "seed": str(record["seed"]),
                    "video": preview_file(previous, decoded, join_overlap, transition, level), "notice": notice,
                    "can_rewrite": part.get("source", "raw") != "raw" and writer_model is not None})
                if reply["action"] != "render":
                    break
                try:
                    new_seed = int(reply["seed"]) % 2**64
                    mode = working["settings"]["references"].get("mode", "t2v")
                    h3.check_syntax(h3.repaired(reply["text"], working, mode), mode)
                    break
                except ValueError as error:
                    notice = str(error)
            if reply["action"] in ("render", "rewrite"):
                saved = None
                if reply["action"] == "render":
                    seed = new_seed
                    edited = (reply["text"], dict(record["writer"], status="raw"))
                else:
                    edited, writer_seed = None, random.getrandbits(32)
                    change = h3_runs.criticism("prompt", record["text"], reply.get("change", ""))
                continue
            if reply["action"] not in ("approve", "approve_all", "stop"):
                raise ValueError(f"Unknown review answer: {reply['action']}")
            if runs:
                h3_runs.approve(runs, index, key, record)
            review = reply["action"] != "approve_all"
            review_prompts = review_prompts and review
            stop = reply["action"] == "stop"
            break
        # stopped at a prompt: this part does not go into the video
        if abandoned:
            break
        rendered += fresh
        if keep_first and "first_video" in tensors and (index == 0 or first_pass is not None):
            first = h3.decode(restore(working, record, tensors, "first_video"), **{**pipe["settings"].get("decode", {}), **({"decode_with": first_pass_decoder} if first_pass_decoder else {})})
            first = {**first, "artifacts": {"images": first["artifacts"]["images"].to("cpu"), "audio": first["artifacts"]["audio"]}}
            if first_pass is not None and first_out is None:
                first_out = frame_buffer.on_disk((capacity, *first_pass["artifacts"]["images"].shape[1:]), first_pass["artifacts"]["images"].dtype)
            first_pass = h3.join(first_pass, first, join_overlap, transition, level, first_out) if first_pass is not None else first
            del first
        else:
            first_pass = None
        if assembled is not None and video_out is None:
            video_out = frame_buffer.on_disk((capacity, *assembled["artifacts"]["images"].shape[1:]), assembled["artifacts"]["images"].dtype)
        assembled = h3.join(assembled, decoded, join_overlap, transition, level, video_out) if assembled is not None else decoded
        scene_color = decoded["artifacts"]["images"][::4].float().mean((0, 1, 2)) if cut or not clips else clips[-1]["artifacts"]["scene_color"]
        # only the ending is needed again, to go on from and to preview the join: whole parts held twice push a long video into swap
        ending = decoded["artifacts"]["images"][-(continuity.get("carried_frames", 22) + 48):].clone()
        new = decoded["artifacts"]["images"][overlap:]
        memory = {name: new[at:at + 1].clone() for name, at in (("first", 0), ("middle", new.shape[0] // 2), ("last", new.shape[0] - 1))}
        clips.append({**decoded, "artifacts": {**{name: decoded["artifacts"][name] for name in ("audio", "text", "writer", "take")},
                                               "images": ending, "memory": memory, "scene_color": scene_color}})
        source = "rendered" if fresh else "saved take"
        report.append(f"Part {index + 1}/{len(plan)}: {'new scene, ' if cut else ''}{source}, {part.get('source', 'raw')}, seed {record['seed']}"
                      + "".join(f", {name} seed {value}" for name, value in record.get("seeds", {}).items()) + ", "
                      f"{decoded['artifacts']['images'].shape[0] - overlap} new frames"
                      + ("; auto LoRAs: " + ", ".join(f"{entry['name']} {entry['strength']}" for entry in picked) if picked else ""))
        if stop:
            break
    if assembled is None:
        if abandoned:
            raise comfy.model_management.InterruptProcessingException()
        raise ValueError("Sequence has no completed parts.")
    if runs:
        report.append(f"Takes: {runs}")
    if len(clips) < len(plan):
        h3_runs.unfinished[run_name.strip()] = uuid.uuid4().hex
        report.append(f"Stopped after part {len(clips)} of {len(plan)}; queue again to go on.")
    elif runs:
        h3_runs.finish(runs, round_id, asked, made_with)
        if not rendered:
            report.append(f"Every part came from the saved takes of run '{run_name.strip()}'. For new ones change the seed.")
    status(report[-1])
    assembled = evolve(assembled, section="sampling", settings=sampling)
    result = evolve(assembled, artifacts={"sequence_parts": clips, "sequence_next": len(clips), "sequence_report": report, "sequence_format": dict(fmt),
                                          **({"sequence_first_pass": first_pass} if first_pass is not None else {})})
    return io.NodeOutput(result, *require(result, "images", "audio"), "\n".join(report))


class H3Sequence(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("H3", "SEQUENCE", "Generate Video Parts", [Pipe.Input("pipe", optional=True),
            io.Int.Input("max_parts", default=0, min=0, max=10000, tooltip="0 runs all remaining parts; a limit renders that many new parts and stops, and the next run goes on."),
            io.Boolean.Input("save_first_pass", default=True, tooltip="Keep each part's decoded first pass, joined like the result, for Video First Pass Preview. Only kept when a second pass runs."),
            io.Boolean.Input("prompts_only", default=False, optional=True, tooltip="Write every part's prompt and stop before sampling: a fast test of the writer and the templates."),
            Pipe.Input("resume", optional=True), Writer.Input("writer_model", optional=True),
            io.String.Input("run_name", default="", optional=True,
                            tooltip="Name it to keep every part in ComfyUI's temp/samuraiforge_runs (cleared when ComfyUI starts). Queue again after a stop, crash or edit: unchanged parts are loaded, "
                                    "the first changed part and those after it render. A finished run queued again with a new seed and no other change makes a new video."),
            io.Boolean.Input("first_pass_files", default=False, optional=True, display_name="save first passes mid-run",
                             tooltip="Decode and save each part's first pass as its own video before its second pass starts, so a failed second pass still leaves something. "
                                     "Off saves a decode and an encode per part."),
            io.Boolean.Input("review", default=False, optional=True, label_on="ask after each part", label_off="run through",
                             tooltip="Wait after each part: approve it, change its prompt or seed and render it again, have it rewritten, or stop there. Needs the ComfyUI page.")],
            [Pipe.Output("pipe"), io.Image.Output("images"), io.Audio.Output("audio"), io.String.Output("report")],
            hidden=[io.Hidden.unique_id])

    @classmethod
    def fingerprint_inputs(cls, run_name="", **kwargs):
        return h3_runs.unfinished.get((run_name or "").strip(), "")

    @classmethod
    def execute(cls, pipe=None, max_parts=0, save_first_pass=True, resume=None, writer_model=None, run_name="", review=False, first_pass_files=False):
        return run_sequence(cls.hidden.unique_id if cls.hidden else None, pipe, max_parts, save_first_pass, resume, writer_model, run_name, review,
                            first_pass_files=first_pass_files)

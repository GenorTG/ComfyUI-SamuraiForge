"""The Video Director: a long video laid out on a timeline.

Parts are its prompt track, one render each. Pictures, videos and sounds are assets: a reference applies to the whole video,
a clip on a track is pinned to its moment. It runs the same stages a multipart chain does, so a part renders and resumes the same way.
"""
import json

import comfy.audio
import folder_paths
import torch
from aiohttp import web
from comfy_api.latest import InputImpl, io
from server import PromptServer

from .contracts import schema, PIPE, ensure_pipe, evolve
from .h3 import H3References, H3SamplingSettings, H3UpscaleSettings, checked, video_at_24, _frame_format, format_video
from .h3_sequence import H3Continuity, H3Parts, H3Sequence, layout, own_seed, part_pipe, run_sequence, writer_brief, written
from .image import ImageFormat
from .performance import H3Speedup, Performance, PreviewSettings
from .prompting import NEGATIVE_TARGETS, WRITER_OPTIONS, H3Prompt, H3PromptWriter, _store_prompt, _writer_choice, writer_held
from .refs import ReferenceManager, parse, _load
from . import edit_loras, focus, h3_plan, h3_runs, media, people, randomize
from .. import frame_buffer, lora_loader
from ..console import say

Pipe = io.Custom(PIPE)
Writer = io.Custom("SAMURAI_V2_WRITER_MODEL")

# what a scene makes; the page shows only the inputs its mode reads
MODES = ("t2v", "i2v", "fl2v", "l2v", "continue", "edit", "ref2v")
# the most references MiniMax H3 takes at once (MiniMaxH3ReferenceToVideo)
LIMITS = {"image": 9, "video": 3, "audio": 3}
# the panel's settings come from these nodes, most of which are not on the node list: their fields are served from here
SECTIONS = {"format": ImageFormat, "references": H3References, "sampling": H3SamplingSettings, "upscale": H3UpscaleSettings,
            "continuity": H3Continuity, "run": H3Sequence, "parts": H3Parts, "writer": H3PromptWriter, "notes": H3Prompt,
            "performance": Performance, "speedup": H3Speedup, "preview": PreviewSettings}

# Edit video: the swap LoRAs of Alissonerdx/Minimax-H3-ComfyUI. The picture is <Picture 1>, the video is a guide from frame 0,
# both at strength 1. The Director picks the file; the LoRA picker does not offer them.
SWAPS = lora_loader.SWAPS
# fetched from that repo when this machine has no swap LoRA of the kind
SWAP_FILES = {"character": "loras/minimax_h3_character_swap_v1.1_ref2va_fro.safetensors", "head": "loras/minimax_h3_head_swap_v1.0_r32.safetensors",
              "vfx": "loras/minimax_h3_vfx_edit_v1.0_r128.safetensors", "style": "loras/minimax_h3_style_transfer_v1.0_r64.safetensors"}
# the trigger each edit LoRA was trained on; the user's words follow it unchanged
EDIT_TRIGGERS = {"vfx": "vfx_edit:", "style": "style_transfer:"}
# the writer watches frames from the whole video and words the user's request the way each edit LoRA was trained
EDIT_WORDS = {
    "vfx": ("These are frames from the start to the end of a video that will be edited. The user asks: {words}\n"
            "Write the one instruction the video edit model gets, in plain English, 40 to 90 words. First the change as a command with a plain verb, "
            "naming who or what changes by what the frames show (\"the bald man in the grey sweater\"). Then how the changed part looks once it is done: "
            "garments, colours, materials, bare skin, lasting through the whole video. Then what stays the same: identity, face, pose, motion, framing, camera, "
            "lighting and background. A request that takes clothes off without naming which takes off every garment the frames show: name each as gone and "
            "say the body is bare; only a garment the request keeps stays on. Bare body parts are named plainly. Keep everything the user asked for and add "
            "nothing they did not ask for; do not describe the rest of the scene. Only the instruction."),
    "style": ("These are frames from the start to the end of a video that will be restyled. The user asks: {words}\n"
              "Write the one instruction the video restyle model gets, in plain English, 40 to 90 words. First the new look as a command, told by what the "
              "eye sees: lines, colours, texture, light. Then what stays the same, naming the people and things the frames show: identity, pose, motion, "
              "framing and camera. Keep everything the user asked for and add nothing they did not ask for. Only the instruction."),
}
CHARACTER_SWAP = ("body_swap: subject_definitions: <Subject 1> is the {details} shown in <Picture 1>, whose identity, face, head, hair or fur, skin, body shape, proportions and clothing define the character in the target video. "
                  "The guide video provides the scene and the performance: its background, environment, lighting, camera, framing, body pose, hand and arm movement, head rotation, gaze direction, lip movement and facial expression, frame by frame; "
                  "only the main subject of the guide video is replaced: its face, hair, body and clothing become <Subject 1>.  summary: [video generation + reference] Replace the guide subject with <Subject 1>, keeping the scene, camera and the complete motion and performance of the guide video.  "
                  "detailed_description: [Shot 1] <Subject 1> takes the exact place of the guide subject and moves with the same timing, body pose, gestures, head motion, gaze, speech and facial expressions, while keeping the complete identity from <Picture 1>: "
                  "facial structure, hair or fur, skin, body shape and clothing stay stable in every frame. The background, lighting, colors and camera of the guide video are preserved. Prevent identity drift, clothing changes, texture crawling and flicker.")
HEAD_SWAP = """head_swap:

subject_definitions:

<Subject 1> is the reference head identity from <Picture 1>, including the complete head, facial identity, facial structure, head shape, hairstyle, hairline, skin appearance, proportions, and all distinctive visual features.

Facial details of <Subject 1>:
{details}

<Subject 2> is the original person in <Video 1>, whose body, neck, clothing, pose, physical proportions below the head, actions, motion, timing, and interaction with the environment must remain unchanged.

<Video 1> is the source video for the target video edit, providing the original body performance, motion, camera movement, framing, timing, lighting, environment, scene composition, and temporal structure.

summary:

[video editing + reference generation]

The target video is an edited version of <Video 1>. Replace only the entire head of <Subject 2> with the reference head identity defined by <Subject 1> from <Picture 1>. Preserve the source video's body, clothing, performance, motion, camera behavior, environment, lighting, timing, and composition.

retention_analysis:

<Subject 1> (appears throughout the target video): attribute_transfer - the complete head identity from <Picture 1>, including facial identity, facial structure, hairstyle, head shape, proportions, skin appearance, and distinctive features, is transferred consistently onto the body of <Subject 2>.

<Subject 2> (appears throughout the target video): partially_preserved - the original body, neck position, clothing, pose, motion, gestures, actions, and physical performance are preserved, while only the original head is replaced.

<Video 1> (entire target timeline): partially_preserved - the original video timing, body motion, camera movement, framing, lighting, background, environment, scene composition, and temporal structure are preserved; only the subject's head appearance is modified.

detailed_description:

Preserve <Video 1> as the complete temporal and compositional foundation of the target video. <Subject 2> retains the exact original body, clothing, pose, body proportions, movement, gestures, actions, speed, timing, and interaction with the environment.

Replace only the entire original head of <Subject 2> with <Subject 1>, the reference head identity from <Picture 1>. Preserve the complete recognizable identity of <Subject 1>, including facial structure, skull and head shape, hairstyle, hairline, skin appearance, facial proportions, eyes, eyebrows, nose, mouth, jawline, ears, and distinctive identifying features.

The transferred head follows the original head motion and performance of <Subject 2> throughout <Video 1>, including head rotation, tilt, pitch, yaw, natural translation, facial orientation, gaze direction, and perspective changes. Maintain anatomically correct head scale and a seamless connection between the transferred head and the original neck.

Preserve the lighting conditions of <Video 1> on the transferred head. The head naturally responds to changes in illumination, shadows, highlights, color temperature, exposure, depth of field, motion blur, occlusion, camera angle, and perspective while continuously maintaining the identity established by <Picture 1>.

Maintain strong temporal consistency across every frame. The identity, facial geometry, hairstyle, head size, skin appearance, and distinguishing features of <Subject 1> remain stable during motion and viewpoint changes. Prevent identity drift, facial morphing, hairstyle changes, head-size fluctuations, geometry instability, texture crawling, temporal flickering, frame-to-frame inconsistency, or sudden changes in facial appearance.

Do not alter the body, clothing, hands, pose, gestures, action, background, objects, environment, camera trajectory, framing, lens behavior, scene timing, or composition inherited from <Video 1>. The final result should appear as though <Subject 1>'s head naturally belonged to <Subject 2>'s body during the original recorded performance.

overall_soundscape:

Preserve the original audiovisual timing and visible action structure of <Video 1>. No visual modifications are made outside the head replacement.

non_diegetic_music:
N/A"""
DESCRIBE = ("Describe the character in this reference picture as one comma-separated English attribute list, from head to toe, in this order: gender, apparent height, body type, physique, shoulders, waist and proportions; "
            "head and face shape, jawline, skin tone, eye color, distinctive facial features (teeth gaps, dental braces, moles, freckles); hair color, style, length, texture and facial hair; upper-body clothing (garments, exact colors, fit, fabric, collars, sleeves, buttons, zippers, pockets, logos, patterns, layers); "
            "lower-body clothing (garments, colors, materials, fit, details); footwear (type, colors, materials, style); visible accessories (hats, glasses, earrings, necklaces, chains, watches, bracelets, rings, belts, bags, scarves, piercings); tattoos, scars, wrinkles, makeup. "
            "Only what is clearly visible; skip what cannot be seen. Never the background, camera, lighting or pose. Start with the gender (\"Male, ...\" or \"Female, ...\"), no article, no full stop. Only the list.")
DESCRIBE_HEAD = ("Describe the head and face in this reference picture as one comma-separated English attribute list: gender, face shape, head size and jawline, skin tone, eye color, eyebrows, nose, mouth, "
                 "teeth gaps, dental braces, moles, freckles, hair color, style, length and hairline, facial hair, glasses, jewelry and other distinctive features. Only what is clearly visible. Start with the gender (\"Male, ...\" or \"Female, ...\"), no article, no full stop. Only the list.")


@PromptServer.instance.routes.get("/samuraiforge/director/fields")
async def director_fields(request):
    return web.json_response({key: node.GET_NODE_INFO_V1()["input"] for key, node in SECTIONS.items()})


def swap_loras(kind):
    """The swap LoRA files on this machine for one kind of swap."""
    return [name for name in folder_paths.get_filename_list("loras") if lora_loader.managed(name) and SWAPS[kind] in name]


def with_swap_lora(pipe, kind, seed):
    """The pipe's models with the swap LoRA on, in both passes."""
    found = swap_loras(kind) or [edit_loras.fetch("Alissonerdx/Minimax-H3-ComfyUI", SWAP_FILES[kind], "MiniMax H3/concept")]
    stack = json.dumps({"filter": "all", "items": [{"name": found[0], "on": True, "model": 1.0, "clip": None, "part": "all", "layers": "all",
                                                    "rank": 0, "random": False, "min": 1, "max": 1}]})
    loader, model = lora_loader.SAMURAI_LoraLoader(), pipe["artifacts"]["model"]
    patched, clip, _, report = loader.load(model, stack, seed, True, clip=pipe["artifacts"].get("clip"))
    artifacts = {"model": patched, "clip": clip, "edit_lora": found[0], "edit_lora_by": "the Director (Edit a video)", "lora_report": "\n".join(filter(None, (pipe["artifacts"].get("lora_report"), report)))}
    pair = pipe["artifacts"].get("second_pass")
    if pair and pair[0] is model:
        artifacts["second_pass"] = (patched, loader.load(pair[1], stack, seed, True, second_pass=True)[0])
    say(f"Director edit video: {found[0]} at 1.0.")
    return evolve(pipe, artifacts=artifacts)


def chat_checked(node_id, auto, kind, text, idea):
    """The edit's words after the page's chat compared them with the video, when the Director's chat check is on."""
    if not auto.get("chat_check") or node_id is None or not h3_runs.watched():
        return text
    reply = h3_runs.ask(node_id, {"stage": "edit", "kind": kind, "text": text, "ask_user": False, "check": {"idea": idea, "rewrites": 0}},
                        {"action": "render", "text": text})
    return reply.get("text", "").strip() or text


def edit_share(frames, count, carried):
    """The longest part, in seconds, that cuts an edited video into `count` parts; a part after the first repeats the carried frames.
    No part gets longer than 14 seconds or shorter than 3, so a count that does not fit ends at the nearest that does."""
    carried = max(5, carried) - (max(5, carried) - 5) % 17
    count = max(1, min(count, frames // 72))
    longest = -(-(frames + (count - 1) * carried) // count)
    return min(336, longest + (5 - longest) % 17) / 24


def edit_lengths(frames, slice_seconds, carried):
    """New frames of each part of an edited video, so every part renders exactly the guide frames it has: the first on
    H3's 17k + 5 grid, the next ones in steps of 17 on top of the carried 17k + 5. A last sliver under 17 frames is dropped."""
    grid = lambda count: count - (count - 5) % 17  # noqa: E731
    carried = grid(max(5, carried))
    longest = grid(max(5, round(slice_seconds * 24)))
    lengths = [min(grid(frames), longest)]
    left = frames - lengths[0]
    while left >= 17 and longest > carried:
        lengths.append(min(left, longest - carried) // 17 * 17)
        left -= lengths[-1]
    return lengths


def load_stretches(item):
    """(video at 24 fps, sound) of every stretch the user keeps of a video to edit. Only those are read, so a long file costs no memory."""
    pieces = []
    for start, end in item["keep"]:
        # a little more than the stretch: H3 renders only some lengths, so its last part runs on and is cut again at the end
        piece = InputImpl.VideoFromFile(str(media.input_path(item["file"])), start_time=start, duration=end - start + 1).get_components()
        pieces.append((video_at_24(piece.images, float(piece.frame_rate)), piece.audio))
    return pieces


def rendered_frames(seconds):
    """The frames H3 has to render for a stretch: the next length on its 17k + 5 grid."""
    wanted = max(5, round(seconds * 24))
    return wanted + (5 - wanted) % 17


def stretch_lengths(frames, auto, carried):
    """The part lengths of every stretch of an edited video, `frames` long each. Each stretch is a scene of its own, so it has at least one part."""
    seconds = edit_share(sum(frames), int(auto["edit_clips"]), carried) if auto.get("edit_clips") else float(auto.get("slice", 8))
    lengths = [edit_lengths(count, seconds, carried) for count in frames]
    # the stretches' own ends cut off more parts than the count asked for: longer parts, as far as H3 goes
    while auto.get("edit_clips") and len(frames) > 1 and seconds < 14 and sum(map(len, lengths)) > max(int(auto["edit_clips"]), len(frames)):
        seconds = min(14, seconds + 17 / 24)
        lengths = [edit_lengths(count, seconds, carried) for count in frames]
    return lengths


def joined(pieces, lengths):
    """The stretches behind one another, each as long as its parts, so every part finds its own frames and sound."""
    counts = [sum(part) for part in lengths]
    # at the end of the file the last picture stands still; those frames are cut again
    video = torch.cat([torch.cat([frames[:count], frames[-1:].expand(max(0, count - frames.shape[0]), -1, -1, -1)]) for (frames, _), count in zip(pieces, counts)])
    sounds = [sound for _, sound in pieces]
    if any(sound is None for sound in sounds):
        return video, None
    rate = sounds[0]["sample_rate"]
    waves = [torch.nn.functional.pad(wave, (0, max(0, size - wave.shape[-1])))[..., :size]
             for wave, size in ((sound["waveform"], round(count / 24 * rate)) for sound, count in zip(sounds, counts))]
    return video, dict(sounds[0], waveform=torch.cat(waves, -1))


def cut_to(pipe, keep, lengths):
    """The finished video without what was rendered past the end of each stretch."""
    images, audio = pipe["artifacts"]["images"], pipe["artifacts"]["audio"]
    rate, spans, begin = audio["sample_rate"], [], 0
    for (start, end), parts in zip(keep, lengths):
        spans.append((begin, min(images.shape[0], begin + round((end - start) * 24))))
        begin += sum(parts)
    # a run that stopped early has not reached every stretch
    spans = [(low, high) for low, high in spans if low < high]
    waves = [audio["waveform"][..., round(low / 24 * rate):round(high / 24 * rate)] for low, high in spans]
    return evolve(pipe, artifacts={"images": torch.cat([images[low:high] for low, high in spans], out=frame_buffer.empty(
        (sum(high - low for low, high in spans), *images.shape[1:]), images.dtype, images.device)), "audio": dict(audio, waveform=torch.cat(waves, -1))})


def capped(items):
    """The references the model can take at once, in their order: more than that would fail in the encoder."""
    counts, kept = {}, []
    for item in items:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
        if counts[item["kind"]] <= LIMITS.get(item["kind"], 0):
            kept.append(item)
    if len(kept) < len(items):
        say(f"Director: MiniMax H3 takes at most {LIMITS['image']} pictures, {LIMITS['video']} videos and {LIMITS['audio']} sounds; the rest were left out.")
    return kept


def settings_for(node, values):
    """The node's own defaults with the values saved on the Director over them; the seed is the Director's."""
    kwargs = {}
    for item in node.define_schema().inputs:
        default = getattr(item, "default", None)
        if default is None and isinstance(item, io.Combo.Input):
            default = item.options[0]
        if item.id != "seed" and (item.id in values or default is not None):
            kwargs[item.id] = values.get(item.id, default)
    return kwargs


def timeline_clips(clips, assets):
    """The track clips whose asset still exists and is switched on."""
    return [(clip, assets[clip["asset"]]) for clip in clips if clip.get("asset") in assets and assets[clip["asset"]].get("enabled", True)]


def load_asset(item, sam3_checkpoint, loaded, cache):
    """(picture, video at 24 fps or sound; the video's soundtrack) of an asset, loaded once."""
    if item["id"] not in cache:
        # a picture that is a frame of the video stays whole: only references are cut to their subject
        if item.get("role") != "identity":
            item = {name: value for name, value in item.items() if not name.startswith("focus")}
        entry = _load(ensure_pipe(None), item, sam3_checkpoint, loaded)[1]
        if entry["kind"] == "video":
            cache[item["id"]] = (video_at_24(entry["data"], entry["fps"]), entry["audio"])
        else:
            cache[item["id"]] = (entry["data"], None)
    return cache[item["id"]]


def cut_sound(audio, start, seconds):
    rate = audio["sample_rate"]
    wave = audio["waveform"][..., round(start * rate):round((start + seconds) * rate)]
    return dict(audio, waveform=wave.clone()) if wave.shape[-1] >= rate // 10 else None


def pin_clips(pipe, clips, lead, load, extra):
    """The plan with every track clip pinned into the parts it falls in, and the media those pins read."""
    plan = [dict(part) for part in pipe["settings"]["parts"]["plan"]]
    spans = layout(pipe, lead)
    total = sum(span[1] for span in spans)
    held = {}

    def pin(index, kind, frame, key, note, stamp, **data):
        held[key] = data
        plan[index].setdefault("guides", []).append({"kind": kind, "frame": frame, "media": key, "note": note, "stamp": stamp})

    for clip, item in clips:
        track = clip["track"]
        if clip.get("use") == "continue":
            continue
        note = item.get("description", "").strip()
        stamp = [item["file"], media.changed(item["file"]), {name: item[name] for name in (*focus.DEFAULTS, "keep") if name in item}]
        begin = max(0, min(total - 1, round(clip["start"] * 24)))
        end = total if track == "picture" else min(total, begin + max(1, round(clip["length"] * 24)))
        for index, (start, frames, _) in enumerate(spans):
            low, high = max(begin, start), min(end, start + frames)
            if track == "picture":
                if start <= begin < start + frames:
                    pin(index, "picture", begin - start, f"{clip['id']}:{index}", note, stamp, image=load(item)[0][:1])
                continue
            if high <= low:
                continue
            offset = clip.get("trim", 0) + (low - begin) / 24
            data = {}
            if track == "video":
                video, sound = load(item)
                frames_here = video[round(offset * 24):round(offset * 24) + high - low]
                if not frames_here.shape[0]:
                    continue
                data["image"] = frames_here.clone()
                if clip.get("sound", True) and sound is not None:
                    data["audio"] = cut_sound(sound, offset, (high - low) / 24)
            else:
                data["audio"] = cut_sound(load(item)[0], offset, (high - low) / 24)
                if data["audio"] is None:
                    continue
            pin(index, track, low - start, f"{clip['id']}:{index}", note, stamp + [offset, high - low], **data)
    # pictures wired into the node open and end the video
    for name, index, frame in (("first_frame", 0, 0), ("last_frame", len(plan) - 1, spans[-1][1] - 1)):
        if extra.get(name) is not None:
            pin(index, "picture", frame, name, "", name, image=extra[name][:1])
    return plan, held


def lay_over(audio, clips, load, lead):
    """The finished soundtrack with every clip set to play as it is put over what the model made."""
    rate = audio["sample_rate"]
    wave = audio["waveform"].clone()
    for clip, item in clips:
        if clip["track"] != "audio" or clip.get("use") != "exact":
            continue
        source = load(item)[0]
        part = cut_sound(source, clip.get("trim", 0), clip["length"])
        start = round((lead / 24 + clip["start"]) * rate)
        if part is None or start >= wave.shape[-1]:
            continue
        new = comfy.audio.resample(part["waveform"], part["sample_rate"], rate).to(wave)[..., :wave.shape[-1] - start]
        if new.shape[1] != wave.shape[1]:
            new = new.mean(1, keepdim=True).expand(-1, wave.shape[1], -1)
        weight = wave.new_ones(new.shape[-1])
        edge = min(round(.03 * rate), new.shape[-1] // 2)
        weight[:edge] = wave.new_tensor(range(edge)) / max(1, edge)
        weight[new.shape[-1] - edge:] = weight[:edge].flip(0)
        span = wave[..., start:start + new.shape[-1]]
        span.copy_(span * (1 - weight) + new * weight)
    return dict(audio, waveform=wave)


def fill_blanks(pipe, referenced, planned):
    """The pipe with the plan's sound, music and reference descriptions where the user left them empty."""
    prompt = dict(pipe["settings"]["prompt"])
    for name in ("soundscape", "music"):
        if prompt.get(name, "") in ("", "N/A") and planned.get(name, "") not in ("", "N/A"):
            prompt[name] = planned[name]
    pipe = evolve(pipe, section="prompt", settings=prompt)
    found = planned.get("references", {})
    names = {item["name"]: found[item["name"].lower()] for item in referenced if not item.get("description", "").strip() and found.get(item["name"].lower())}
    if names:
        references = pipe["settings"]["references"]
        described = [dict(entry, description=names.get(entry["name"], entry["description"])) for entry in references["descriptions"]]
        pipe = evolve(pipe, section="references", settings=dict(references, descriptions=described))
    return pipe


class H3Director(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return schema("H3", "DIRECTOR", "Video Director",
                      description="A long MiniMax H3 video on a timeline: parts with their prompts, reference assets, pictures, videos and sounds pinned to moments, "
                                  "and every setting for rendering, joining, writing and review.",
                      inputs=[Pipe.Input("pipe", optional=True),
                              io.Int.Input("seed", default=0, min=0, max=0xffffffffffffffff, control_after_generate=True,
                                           tooltip="The video seed: noise of the first pass, and the writer's and second pass's seed too unless the Seeds bar gives them their own. Later parts count up from it."),
                              io.String.Input("parts_json", default='[{"text":"", "seconds":5}]', multiline=True, tooltip="Not read any more: every run plans its own clips. Kept so that saved workflows load."),
                              io.String.Input("story", default="", multiline=True, tooltip="What holds for every part: who is who, the look, the place."),
                              io.String.Input("settings", default="{}", multiline=True, tooltip="The timeline's clips and every setting the node's panel shows, as JSON."),
                              io.String.Input("notes", default="{}", multiline=True, tooltip="Negative prompt, soundscape and music, as JSON."),
                              io.String.Input("items", default="[]", multiline=True, tooltip="The assets, as JSON."),
                              io.Combo.Input("sam3_checkpoint", options=focus.checkpoints(), default="auto", tooltip="Used by assets whose Focus is on."),
                              Writer.Input("writer_model", optional=True),
                              io.Image.Input("first_frame", optional=True), io.Image.Input("last_frame", optional=True),
                              io.Image.Input("source_video", optional=True, tooltip="24 fps frames the first part goes on from."), io.Audio.Input("source_audio", optional=True),
                              Pipe.Input("resume", optional=True)],
                      outputs=[Pipe.Output("pipe"), io.Image.Output("images"), io.Audio.Output("audio"), io.String.Output("report")],
                      hidden=[io.Hidden.unique_id, io.Hidden.prompt])

    @classmethod
    def fingerprint_inputs(cls, settings="{}", items="[]", **kwargs):
        run_name = json.loads(settings).get("run", {}).get("run_name", "")
        return f"{H3Sequence.fingerprint_inputs(run_name)}|{ReferenceManager.fingerprint_inputs(items)}"

    @classmethod
    @writer_held()
    def execute(cls, pipe=None, seed=0, parts_json='[{"text":"", "seconds":5}]', story="", settings="{}", notes="{}", items="[]",
                sam3_checkpoint="auto", writer_model=None, first_frame=None, last_frame=None, source_video=None, source_audio=None, resume=None):
        saved, notes = json.loads(settings), json.loads(notes)
        # kept as text: a 64-bit seed does not survive a browser number
        own_seeds = {name: int(value) % 2**64 for name, value in saved.get("seeds", {}).items() if str(value).strip()}
        writer_seed = own_seeds.get("writer", seed)
        pipe = checked(ensure_pipe(pipe, family="minimax_h3"))
        # the Director owns every generation setting: its saved sections always win over anything upstream
        if saved.get("performance"):
            pipe = Performance.execute(pipe, **settings_for(Performance, saved["performance"])).args[0]
        if saved.get("speedup"):
            speedup = saved["speedup"]
            # sparse attention drops the picture and guide tokens an edit LoRA works from: the video comes back unedited
            if saved.get("scene", {}).get("mode") == "edit":
                speedup = dict(speedup, sol_attention=False)
            pipe = H3Speedup.execute(pipe, **settings_for(H3Speedup, speedup)).args[0]
        # one preview only: an upstream Live Preview Settings node has already patched the sampler, so the
        # Director's saved copy must not patch it again (two decoders drawing two different frame sets)
        if saved.get("preview") and not pipe["settings"].get("preview"):
            pipe = PreviewSettings.execute(pipe, **settings_for(PreviewSettings, saved["preview"])).args[0]
        entries = parse(items)
        scene = saved.get("scene", {})
        cache, loaded = {}, {}

        def load(item):
            return load_asset(item, sam3_checkpoint, loaded, cache)

        def role(name):
            return next((item for item in entries if item.get("role") == name and item.get("enabled", True)), None)

        # roles hold the inputs a mode reads (first and last frame, the video to continue or edit, the character); the rest are references
        free = [item for item in entries if item.get("enabled", True) and not item.get("role")]
        # a workflow saved before scenes had no mode: what it holds says which one it was
        mode = scene.get("mode") or ("ref2v" if any(item.get("ref", True) for item in free) else "t2v")
        if mode not in MODES:
            raise ValueError(f"Unknown Director mode {mode}.")
        clips = timeline_clips(saved.get("timeline", {}).get("clips", []), {item["id"]: item for item in entries if "id" in item})
        # an asset is a reference for the whole video unless it was only put on a track
        referenced = capped([item for item in free if item.get("ref", True) and people.pictures(item) != []]) if mode == "ref2v" else []
        if first_frame is None and mode in ("i2v", "fl2v") and role("first"):
            first_frame = load(role("first"))[0][:1]
        if last_frame is None and mode in ("fl2v", "l2v") and role("last"):
            last_frame = load(role("last"))[0][:1]
        if mode in ("i2v", "fl2v") and first_frame is None:
            raise ValueError("Add the first frame picture to the scene.")
        if mode in ("fl2v", "l2v") and last_frame is None:
            raise ValueError("Add the last frame picture to the scene.")
        edit_source = None
        if mode == "edit":
            character, edit_source = role("identity"), role("source")
            if edit_source is None:
                raise ValueError("Add the video to edit to the scene.")
            kind = scene.get("swap", "character")
            if character is None and kind in ("character", "head"):
                raise ValueError("A swap needs the picture of the new character.")
            # the standard VFX Edit LoRA was trained without a picture; for a restyle the picture is the style
            referenced = [dict(character, ref=True)] if character is not None and kind != "vfx" else []
            # the source runs the whole length as a guide from frame 0, its sound with it
            auto, carried = saved.get("auto", {}), saved.get("continuity", {}).get("carried_frames", 5)
            pieces = load_stretches(edit_source) if edit_source.get("keep") else [load(edit_source)]
            parts_of = stretch_lengths([rendered_frames(end - start) for start, end in edit_source["keep"]] if edit_source.get("keep") else [pieces[0][0].shape[0]], auto, carried)
            if edit_source.get("keep"):
                cache[edit_source["id"]] = joined(pieces, parts_of)
            del pieces
            frames = load(edit_source)[0].shape[0]
            clips = [({"id": "edit-source", "asset": edit_source["id"], "track": "video", "start": 0, "length": frames / 24, "trim": 0, "use": "guide", "sound": True}, edit_source)]
        if mode == "continue" and source_video is None and role("continue"):
            source_video, source_audio = load(role("continue"))
        if mode == "continue" and source_video is None and not any(clip.get("use") == "continue" for clip, _ in clips):
            raise ValueError("Add the video to continue to the scene.")

        writer = settings_for(H3PromptWriter, saved.get("writer", {}))
        pipe = evolve(pipe, section="writer_llm", settings=_writer_choice(
            *(writer.get(name) for name in ("writer_llm", "llm_quantization", "llm_context_size", "llm_local_path", "llm_mmproj_path",
                                            "llm_backend", "api_url", "api_key", "api_type", "api_model", "api_model_custom",
                                            "api_profile", "api_fallback", "api_reasoning", "api_step_reasoning"))))
        pipe = evolve(pipe, section="writer_options", settings={name: writer[name] for name in WRITER_OPTIONS if name in writer})

        spread = referenced
        if referenced:
            # a set of pictures of one person takes the places the single pictures and the remembered frames leave
            places = LIMITS["image"] - int(saved.get("continuity", {}).get("memory_frames") or 0)
            spread = h3_plan.spread_people(pipe, referenced, places, saved.get("auto", {}).get("script", ""), writer_seed, writer_model, load) if any(people.pictures(item) for item in referenced) else referenced
            pipe = ReferenceManager.execute(pipe, items=json.dumps(spread), sam3_checkpoint=sam3_checkpoint).args[0]
        opening = first_frame
        if opening is None and edit_source is not None:
            opening = load(edit_source)[0][:1]
        if opening is None:
            opening = next((load(item)[0][:1] for clip, item in clips if clip["track"] == "picture" and clip["start"] < .05), None)
        saved_format = {name: value for name, value in saved.get("format", {}).items()
                        if name in ("sizing", "preset", "aspect", "megapixels", "orientation", "width", "height", "divisible_by")}
        pipe = format_video(pipe, image=opening, seed=seed % 2**32, **saved_format).args[0]
        references = settings_for(H3References, saved.get("references", {}))
        references["mode"] = "ref2v" if referenced else "t2v"
        pipe = H3References.execute(pipe, **references).args[0]
        fmt = pipe["settings"]["format"]
        # an edited video keeps the source's shape; a given frame sets it unless a ratio was picked over it
        fitted = last_frame if mode == "l2v" else opening
        if (edit_source is not None or not referenced and fitted is not None and references["frame_fit"] == "match first frame") and not fmt.get("closest"):
            pipe = _frame_format(pipe, fitted)

        lead, lead_sound = source_video, source_audio
        for clip, item in clips:
            if clip.get("use") == "continue" and lead is None:
                video, sound = load(item)
                start = clip.get("trim", 0)
                lead = video[round(start * 24):round((start + clip["length"]) * 24)].clone()
                lead_sound = cut_sound(sound, start, lead.shape[0] / 24) if sound is not None else None
        if lead is not None:
            pipe = evolve(pipe, artifacts={"lead_video": lead, "lead_audio": lead_sound})

        negative, target = notes.get("negative", ""), notes.get("negative_goes_to", NEGATIVE_TARGETS[0])
        pipe = _store_prompt(pipe, "idea", "", "" if target == "writer only" else negative,
                             "" if target == "encoder only" else negative, soundscape=notes.get("soundscape", ""), music=notes.get("music", "N/A"))

        pipe = evolve(pipe, section="seeds", settings=own_seeds)
        pipe = H3SamplingSettings.execute(pipe, seed=seed, **settings_for(H3SamplingSettings, saved.get("sampling", {}))).args[0]
        upscale = settings_for(H3UpscaleSettings, saved.get("upscale", {}))
        if pipe["settings"]["format"].get("single_pass"):
            upscale["enabled"] = False
        pipe = H3UpscaleSettings.execute(pipe, **upscale).args[0]
        node_id = cls.hidden.unique_id if cls.hidden else None
        if node_id is not None:
            # the model the Director picks for its chat check, else its own writer
            h3_runs.checkers[str(node_id)] = (saved.get("auto", {}).get("check_model") or
                                              (f"api: {writer['api_profile']}" if writer.get("llm_backend") == "api" and writer.get("api_profile") else writer.get("writer_llm") or ""))
            # the page shows live frames only from the runs this Director announced
            PromptServer.instance.send_sync("samuraiforge.v2.director_run", {"node": str(node_id), "pictures": people.used(spread), "prompt_id": PromptServer.instance.last_prompt_id},
                                            PromptServer.instance.client_id)
        run = settings_for(H3Sequence, saved.get("run", {}))
        auto = saved.get("auto", {})
        if edit_source is not None:
            # one prompt for every part, sent as written: a swap LoRA's own template, or the user's edit after its LoRA's trigger
            script = auto.get("script", "").strip()
            if kind in ("character", "head"):
                details = script.rstrip(".") or h3_plan.describe(pipe, load(character)[0][:1], DESCRIBE if kind == "character" else DESCRIBE_HEAD, writer_seed, writer_model)
                details = chat_checked(node_id, auto, kind, details, script)
                text = (CHARACTER_SWAP if kind == "character" else HEAD_SWAP).replace("{details}", details)
            elif not script:
                raise ValueError("Write what the edit changes in the Director's prompt.")
            else:
                words = script
                if auto.get("edit_writer", True):
                    words = h3_plan.describe(pipe, None, EDIT_WORDS[kind].format(words=json.dumps(script)), writer_seed, writer_model, video=load(edit_source)[0])
                    say(f"Director edit: the writer worded the edit from 16 frames of the video: {len(words.split())} words.")
                text = f"{EDIT_TRIGGERS[kind]} {chat_checked(node_id, auto, kind, words, script)}"
            pipe = with_swap_lora(pipe, kind, seed)
            parts_json = json.dumps([{"text": text, "source": "raw", "exact": True, "seconds": (frames - .5) / 24, **({"new_scene": True} if stretch and not index else {})}
                                     for stretch, lengths in enumerate(parts_of) for index, frames in enumerate(lengths)])
            story = ""
        # one prompt for the whole video, planned into clips by the writer; the review step can still change each clip
        automatic = edit_source is None
        if automatic:
            script = auto.get("script", "").strip()
            if not script:
                raise ValueError("Write the video prompt in the Director first.")
            script, picked = h3_plan.randomized(pipe, script, writer_seed, writer_model)
            if picked:
                auto = dict(auto, script=script)
                # the picks are the user's own words: under the node, never in the console
                h3_runs.tell(node_id, f"Director: filled {len(picked)} random slot{'s' if len(picked) > 1 else ''} of the prompt.", shown_only=" " + randomize.shown(picked))
            run["review"] = saved.get("run", {}).get("review", False)
            about = [f"{item['name']}: {item.get('description', '')}" for item in referenced]
            about += [f"at {clip['start']:.1f} s the {clip['track']} shows: {item.get('description') or item['name']}" for clip, item in clips]
            typed = evolve(pipe, section="parts", settings={"story": story.strip()},
                           artifacts={name: frame for name, frame in (("opening_frame", first_frame), ("closing_frame", last_frame)) if frame is not None})
            # one clip is planned too, unless the user has it written straight from their words
            alone = h3_plan.clip_lengths(float(auto.get("seconds", 60)), float(auto.get("slice", 8)))
            if auto.get("raw") and len(alone) > 1:
                raise ValueError("Your words can go to the video model as they are for one clip only: shorten the video to one clip, or untick 'One clip: my exact words'.")
            planned = ({"parts": [{"text": script, "seconds": alone[0], "source": "raw", "exact": True}]} if auto.get("raw") else
                       {"parts": [{"text": script, "seconds": alone[0], "source": "idea"}]} if len(alone) == 1 and auto.get("skip_single", False) else
                       h3_plan.plan(node_id, typed, auto, about, writer_seed, writer_model))
            plan_story, parts_json = h3_plan.story_of(planned), json.dumps(planned["parts"])
            pipe = fill_blanks(pipe, referenced, planned)
            if node_id is not None:
                PromptServer.instance.send_sync("samuraiforge.v2.plan", {"node": str(node_id), "parts": planned["parts"], "plan_story": plan_story, "soundscape": planned.get("soundscape", ""), "music": planned.get("music", ""), "prompt_id": PromptServer.instance.last_prompt_id}, PromptServer.instance.client_id)
            story = "\n".join(text for text in (story.strip(), plan_story) if text)
        pipe = H3Parts.execute(pipe, parts_json, saved.get("parts", {}).get("seed_policy", "increment"), story).args[0]
        if automatic:
            drafting = planned.get("drafting")
            # a plan whose clips were added or removed on the page has no outline for them: its clips are written as they stand
            drafting = drafting if drafting and len(drafting["clips"]) == len(pipe["settings"]["parts"]["plan"]) else None
            pipe = evolve(pipe, section="parts", settings=dict(pipe["settings"]["parts"], outline=len(pipe["settings"]["parts"]["plan"]) > 1 or bool(plan_story), drafting=drafting))
        pipe = H3Continuity.execute(pipe, **settings_for(H3Continuity, {"memory_frames": 3, "carried_frames": 5, **saved.get("continuity", {})})).args[0]
        lead_frames = 0 if lead is None else lead.shape[0]
        plan, held = pin_clips(pipe, clips, lead_frames, load, {"first_frame": first_frame, "last_frame": last_frame})
        pipe = evolve(pipe, section="parts", settings=dict(pipe["settings"]["parts"], plan=plan), artifacts={"timeline_media": held})
        replayed = layout(pipe, lead_frames)[0][2]
        if run.get("prompts_only"):
            report, prompts, before = [], [], {}
            for index, part in enumerate(plan):
                working, overlap = part_pipe(pipe, index, None)
                seed = own_seed(pipe, "writer", index)
                if seed is None:
                    seed = part.get("seed", (pipe["settings"]["sampling"]["first"]["seed"] + index) % 2**64)
                if pipe["settings"]["parts"].get("drafting"):
                    part = h3_plan.draft(pipe, part, index, before, writer_model, seed)
                prompted = written(working, part, writer_brief(pipe, index, prompts, overlap), writer_model, seed)
                text = prompted["artifacts"]["text"]
                before = {"ends": part.get("ends", ""), "filmed": text}
                report.append(f"Part {index + 1}/{len(plan)}:\n{text}")
                prompts.append({"artifacts": {"text": text, "writer": prompted["artifacts"].get("writer")}})
            return io.NodeOutput(evolve(pipe, artifacts={"sequence_report": report}), None, None, "\n\n".join(report),
                                 ui={"samuraiforge_prompts": [entry["artifacts"]["text"] for entry in prompts]})
        # the first pass is decoded and kept only when a Video First Pass Preview node is there to show it
        shown = next((entry["inputs"] for entry in (cls.hidden.prompt if cls.hidden and cls.hidden.prompt else {}).values()
                      if entry.get("class_type") == "SAMURAI_V2_H3_FIRST_PASS_PREVIEW" and entry["inputs"].get("enabled", True)), None)
        result, images, audio, report = run_sequence(node_id, pipe, run["max_parts"], shown is not None, resume, writer_model, run["run_name"],
                                                     run["review"], automatic and auto.get("ask_prompts", False), progress_text=False,
                                                     chat_check=auto["script"].strip() if automatic and auto.get("chat_check") else "", joined=clips,
                                                     first_pass_files=run.get("first_pass_files", False),
                                                     first_pass_decoder=shown and shown.get("decode_with")).args
        audio = lay_over(audio, clips, load, replayed)
        result = evolve(result, artifacts={"audio": audio})
        if edit_source is not None and edit_source.get("keep"):
            result = cut_to(result, edit_source["keep"], parts_of)
            if result["artifacts"].get("sequence_first_pass"):
                result = evolve(result, artifacts={"sequence_first_pass": cut_to(result["artifacts"]["sequence_first_pass"], edit_source["keep"], parts_of)})
            images, audio = result["artifacts"]["images"], result["artifacts"]["audio"]
        prompts = [part["artifacts"]["text"] for part in result["artifacts"]["sequence_parts"]]
        return io.NodeOutput(result, images, audio, report, ui={"samuraiforge_prompts": prompts})


NODES = [H3Director]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

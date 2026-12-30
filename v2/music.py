"""Songs from an idea: one model node, a small director for each song model, and a player that saves.

A director works from a song sheet: style, lyrics, speed, key, metre, language and length. Every part of it is typed by hand or
left on auto, and the songwriter (song_writer.py) writes what was left open. The models are ComfyUI's own, but for HeartMuLa (heartmula.py)."""
import asyncio
import json
import os
import re
import shutil
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import folder_paths
import nodes
import yaml
from aiohttp import web
from huggingface_hub import hf_hub_download
from server import PromptServer

import comfy.model_management
import comfy.samplers
import comfy.sd
from comfy.cli_args import args as comfy_args
import node_helpers
from comfy.ldm.modules.attention import ComfyAttention, attention_pytorch
from comfy.text_encoders.ace_music_flash import SAMPLING_DEFAULTS
from comfy_api.latest import io, ui
from comfy_extras import nodes_ace, nodes_audio, nodes_minimax_music, nodes_model_advanced, nodes_yue2

from ..console import say
from . import heartmula, prompting, song_audio, song_writer
from .contracts import PIPE, ensure_pipe, evolve, new_pipe, require
from .contracts import schema as nodes_schema
from .shared import SAVE_FOLDER, expand_tokens

Pipe = io.Custom(PIPE)
AUTO = "auto"
ENGLISH_FIRST = [AUTO, *(f"{name} ({code})" for code, name in song_writer.LANGUAGES.items())]

_STYLE = """# Style
{form}
In this order: genre and subgenre; the voice, woman or man first, then register and manner ("raspy female alto, fast rapped flow"); the lead instruments by name, drums and groove; the mood and how it changes; the production{speed}.
- Words for what is heard: "palm-muted guitars", "brushed snare", "warm Rhodes", "sub-heavy 808". Empty praise (epic, amazing, beautiful) says nothing.
- One clear direction. Two styles that fight each other are written as a change: "starts as a piano ballad, turns into punk at the first chorus".
- The story of the song stays out of it; that is what the lyrics are for.
{more}"""


@dataclass(frozen=True)
class File:
    folder: str  # ComfyUI's folder key
    name: str
    repo: str
    path: str  # in the repo
    gigabytes: float
    others: str = ""  # a pattern of other names that do the same job, best first where several are on disk
    parts: tuple = ()  # the files in the repo, or (repo, file), this one is made from
    pack: object = None  # called with the downloaded parts and the path to write


@dataclass(frozen=True)
class Song:
    key: str
    label: str
    model: File
    clips: tuple
    vae: File | None
    clip_type: str
    brief: str
    limits: dict
    hints: bool = False  # whether its section tags may say how the section sounds


_ACE = "Comfy-Org/ACE-Step-1.5"
_MM = "Comfy-Org/MiniMax-Music-3"
_HEART = "HeartMuLa/HeartMuLa-oss-3B-happy-new-year"
SONGS = {song.key: song for song in (
    Song("ace_step", "ACE-Step 1.5",
         File("diffusion_models", "acestep_v1.5_turbo.safetensors", _ACE, "split_files/diffusion_models/acestep_v1.5_turbo.safetensors", 4.8, r"ace.?step.*1\.?5"),
         (File("text_encoders", "qwen_0.6b_ace15.safetensors", _ACE, "split_files/text_encoders/qwen_0.6b_ace15.safetensors", 1.2),
          File("text_encoders", "qwen_1.7b_ace15.safetensors", _ACE, "split_files/text_encoders/qwen_1.7b_ace15.safetensors", 3.7, r"qwen_(4|1\.7)b_ace15")),
         File("vae", "ace_1.5_vae.safetensors", _ACE, "split_files/vae/ace_1.5_vae.safetensors", 0.34), "ACE",
         _STYLE.format(form="Comma-separated descriptors or short dense phrases, 200 to 450 characters.", speed="",
                       more='- Speed in BPM, key, metre and length stay out of it: they have their own fields. A word such as "fast-paced" or "laid-back" that agrees with them helps.\n'
                            "- 6 to 10 syllables a line sing best, and what a tag says agrees with the style."),
         {"style": 512, "lyrics": 4096, "seconds": 600}, hints=True),
    Song("ace_flash", "ACE Music Flash",
         File("checkpoints", "ace_music_v1_flash_int8_convrot.safetensors", "Comfy-Org/ACE-Music-V1-Flash", "checkpoints/ace_music_v1_flash_int8_convrot.safetensors", 6.9, r"ace.?music.*flash"),
         (), None, "",
         _STYLE.format(form="One paragraph of plain sentences or a list of descriptors, 250 to 600 characters.", speed="; the speed in BPM",
                       more='- A song in another language than English names it: "Polish-language vocals".\n- The tags in the lyrics shape each section best: [Chorus - full band, stacked harmonies], [Verse 1 - whispered, piano only].'),
         {"style": 1200, "lyrics": 2800, "seconds": 600}, hints=True),
    Song("yue2", "YuE2",
         File("checkpoints", "yue2_3b_int8_convrot.safetensors", "Comfy-Org/YuE2", "checkpoints/yue2_3b_int8_convrot.safetensors", 4.0, r"yue2"),
         (), None, "",
         """# Style
One line of descriptors with commas, 100 to 350 characters, in this order: the sung language, the voice (woman or man first, then its manner), the genre, the speed in BPM, three to five instruments by name, one or two words on mood or production.
Such as: English, warm female vocal, contemporary pop, 96 BPM, piano, rounded electric bass, restrained drums, clear diction
- For rap the voice says so: "fast female rap vocal".
- The story of the song stays out of it, and so do key and metre.""",
         {"style": 1000, "lyrics": 5000, "seconds": 900}),
    Song("minimax_music", "MiniMax Music 3",
         File("diffusion_models", "minimax_music3_dit_int8_convrot.safetensors", _MM, "diffusion_models/minimax_music3_dit_int8_convrot.safetensors", 2.5, r"minimax_music"),
         (File("text_encoders", "minimax_music3_text_encoder_pruned_int8_convrot.safetensors", _MM, "text_encoders/minimax_music3_text_encoder_pruned_int8_convrot.safetensors", 9.2, r"minimax_music3_text_encoder"),),
         File("vae", "minimax_music3_dav.safetensors", _MM, "vae/minimax_music3_dav.safetensors", 0.22), "MINIMAX",
         """# Style
The music model was taught on descriptions of one fixed form. Write this form in English, 350 to 550 words, every label as it stands here, each on a line of its own:
Global Metadata
Basic Attributes: bpm is 150. key is E, and scale is minor. Hip-Hop / Trap.
Global Emotional Progression: the mood at the start, in the verses, in the chorus and at the end, and how the energy moves.
Application Scenarios & Imagery: two or three scenes this music would fit.
Sonics & Production Profile: width, loudness, low and high end, texture.
Vocal Details
Vocal Gender & Timbre: Singer A (Female). The vocalist possesses ... register and timbre. A second voice is Singer B (Male), with the part each one has. For an instrumental: Instrumental, no vocals; and which instrument leads.
Vocal Style: how the words are delivered in the verses and in the chorus. For rap: a rapid-fire, rhythmic rap flow with precise articulation; and that the verses are rapped.
Harmony/Backing Vocals: who doubles or answers the lead, and where.
Vocal FX: reverb, compression, saturation, delay.
Arrangement
Instrument Lifecycle Description (Primary/Secondary Layering):
Primary: the instrument that carries the song, and from where to where.
Secondary: the others, and in which section each enters, changes and leaves.
Groove & Foundation Progression: drums and bass, the feel of the beat, and how it develops from section to section.
Embellishments, Textures & Spatial FX: fills, risers, transitions, what sits wide and what in the middle.
- The facts of this song replace the ones above: bpm, key, genre and singer are those of your sheet.
- Every line pulls the same way. For a fast song each line that touches on energy, delivery or groove says fast; for a rapped one no line says sung or melodic, unless the request wants a sung chorus.
- Words for what is heard: "palm-muted guitars", "brushed snare", "warm Rhodes". No line of the lyrics and nothing of their story stands in it.""",
         {"style": 6000, "lyrics": 5000, "seconds": 360}),
    Song("heartmula", "HeartMuLa",
         File("diffusion_models", "heartmula_3b_happy_new_year_bf16.safetensors", _HEART, "", 15.8, r"heartmula",
              (*(f"model-0000{index}-of-00004.safetensors" for index in range(1, 5)), ("HeartMuLa/HeartMuLaGen", "tokenizer.json")), lambda parts, target: heartmula.pack_model(parts[:4], parts[4], target)),
         (), File("vae", "heartcodec_20260123.safetensors", "HeartMuLa/HeartCodec-oss-20260123", "", 6.6, r"heartcodec", tuple(f"model-0000{index}-of-00002.safetensors" for index in (1, 2)), heartmula.pack_codec), "",
         """# Style
Five to eight short tags, lower case, with a comma and no space between them: rap,powerful,female,energetic,drum machine,synthesizer,workout
Every tag is an English word, for a song in any language; the language itself is no tag.
The kinds of tag the model was taught on, in this order, the most used first:
1. the genre, one: pop, rock, metal, rap, hip-hop, r&b, electronic, dance, house, folk, country, jazz, soul, ballad
2. the timbre, one: soft, warm, clear, bright, deep, raspy, powerful, breathy
3. the voice: exactly the word male or female, never man, woman, boy or young man; how the singer sounds is the timbre tag
4. the mood, one or two: energetic, aggressive, dark, happy, sad, romantic, calm, hopeful, confident
5. the instruments, one or two, by their plain names: piano, drums, electric guitar, acoustic guitar, synthesizer, drum machine, bass, strings
6. the scene, one, which also carries the speed: workout, driving, party or club for a fast song; cafe, study, night or meditation for a slow one
- Each tag is one common word or two. No sentences, no BPM, no key, no production terms: the model does not know them.
- The sections of the lyrics are called [Intro], [Verse], [Prechorus], [Chorus], [Bridge] and [Outro], without numbers.""",
         {"style": 200, "lyrics": 4000, "seconds": 360, "tags": 8}),
)}
_BY_LABEL = {song.label: song for song in SONGS.values()}


# ---- files ----

def _rank(name):
    """The order of several files that do one job: the merge of turbo and sft first, then turbo, then the slow ones."""
    low = name.lower()
    return ("sft" in low and "turbo" in low, "turbo" in low, "4b" in low, "xl" not in low, "int8" in low)


def on_disk(file):
    """The name this machine has the file under, or ""."""
    listed = folder_paths.get_filename_list(file.folder)
    exact = [name for name in listed if Path(name).name == file.name]
    near = [name for name in listed if file.others and re.search(file.others, Path(name).name, re.I) and name.endswith(".safetensors")]
    return max(near, key=_rank) if near else exact[0] if exact else ""


def files_of(song):
    return [file for file in (song.model, *song.clips, song.vae) if file]


def missing(song):
    return [file for file in files_of(song) if not on_disk(file)]


def _picked(file, pick, what):
    name = on_disk(file) if pick in ("", AUTO, None) else pick
    if not name:
        raise ValueError(f"The {what} {file.name} ({file.gigabytes:g} GB) is not on this machine. Press Download on the Load Song Model node, or get it from huggingface.co/{file.repo}.")
    return folder_paths.get_full_path_or_raise(file.folder, name), name


_downloads = {}  # song key -> what is being done, or the error it ended with


def _download(song):
    try:
        for file in missing(song):
            _downloads[song.key] = {"busy": True, "text": f"downloading {file.name} ({file.gigabytes:g} GB)"}
            say(f"downloading {file.name} ({file.gigabytes:g} GB) from huggingface.co/{file.repo}.")
            folder = Path(folder_paths.get_folder_paths(file.folder)[0])
            staging = folder / ".samuraiforge_download"
            wanted = [part if isinstance(part, tuple) else (file.repo, part) for part in file.parts or (file.path,)]
            paths = [hf_hub_download(repo_id=repo, filename=name, local_dir=staging / repo.split("/")[-1]) for repo, name in wanted]
            if file.pack:
                _downloads[song.key] = {"busy": True, "text": f"packing {file.name}"}
                file.pack(paths, staging / file.name)
                paths = [staging / file.name]
            os.replace(paths[0], folder / file.name)
            shutil.rmtree(staging, ignore_errors=True)
            folder_paths.cache_helper.clear()
        _downloads.pop(song.key, None)
    except Exception as error:  # the page shows it; the thread has nobody else to tell
        say(f"the download for {song.label} failed: {error}", "warn")
        _downloads[song.key] = {"busy": False, "text": f"The download failed: {error}"}


def _state(song):
    return {"files": [{"name": on_disk(file) or file.name, "present": bool(on_disk(file)), "gigabytes": file.gigabytes} for file in files_of(song)],
            **_downloads.get(song.key, {"busy": False, "text": ""})}


routes = PromptServer.instance.routes


@routes.get("/samuraiforge/v2/music-files")
async def _files(request):
    song = _BY_LABEL.get(request.query.get("song", ""))
    return web.json_response(await asyncio.to_thread(_state, song)) if song else web.json_response({"error": "No such song model."}, status=404)


@routes.post("/samuraiforge/v2/music-files")
async def _get_files(request):
    song = _BY_LABEL.get((await request.json()).get("song", ""))
    if not song:
        return web.json_response({"error": "No such song model."}, status=404)
    if not _downloads.get(song.key, {}).get("busy"):
        _downloads[song.key] = {"busy": True, "text": "starting the download"}
        threading.Thread(target=_download, args=(song,), daemon=True).start()
    return web.json_response(await asyncio.to_thread(_state, song))


# ---- nodes ----

def _musical(*folders):
    """The files of these folders, those of song models first."""
    names = [name for folder in folders for name in folder_paths.get_filename_list(folder)]
    known = re.compile("|".join(file.others or re.escape(file.name) for song in SONGS.values() for file in files_of(song)), re.I)
    return [AUTO, *sorted(names, key=lambda name: (not known.search(Path(name).name), name.lower()))]


def _writer_inputs():
    """The writer model's own inputs, as on the Prompt Writer."""
    wanted = {"writer_llm", "llm_quantization", "llm_context_size", "llm_local_path", "llm_mmproj_path", "clip", "llm_backend", "api_url", "api_key", "api_type", "api_model",
              "api_model_custom", "api_profile", "api_fallback", "api_reasoning"}
    inputs = [entry for entry in prompting.ImagePromptWriter.define_schema().inputs if entry.id in wanted]
    model = next(entry for entry in inputs if entry.id == "writer_llm")
    # tested on lyrics: Gemma rhymes and knows its endings in Polish where the 9B Qwen makes words up
    model.default = next((option for option in model.options if "[LOCAL]" in option and "gemma 4 12b" in option.lower()), model.default)
    model.tooltip = "The language model that writes the songs. Gemma 4 12B writes the best lyrics, above all in other languages than English."
    return inputs


class MusicModel(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("MUSIC", "MODEL", "Load Song Model", inputs=[
            io.Combo.Input("song_model", options=list(_BY_LABEL), default="ACE Music Flash",
                           tooltip="Which model makes the song. The director behind it has to be the one of the same name."),
            io.Combo.Input("model_file", options=_musical("diffusion_models", "checkpoints"), default=AUTO, tooltip="auto finds the file of the song model by its name."),
            io.Combo.Input("text_encoder", options=_musical("text_encoders"), default=AUTO,
                           tooltip="ACE-Step: the language model that composes (4B is the best, 1.7B the smaller one). MiniMax Music 3: its text encoder. The others carry their own."),
            io.Combo.Input("vae", options=_musical("vae"), default=AUTO),
            *_writer_inputs()], outputs=[Pipe.Output("pipe"), io.Model.Output("model"), io.Clip.Output(display_name="clip"), io.Vae.Output(display_name="vae")])

    @classmethod
    def validate_inputs(cls, **kwargs):
        return True

    @classmethod
    def execute(cls, song_model, model_file=AUTO, text_encoder=AUTO, vae=AUTO, writer_llm=None, llm_quantization="auto", llm_context_size=0, llm_local_path="", llm_mmproj_path="", clip=None,
                llm_backend=False, api_url="", api_key="", api_type="auto", api_model="auto", api_model_custom="", api_profile="", api_fallback=True, api_reasoning="provider default"):
        song = _BY_LABEL[song_model]
        path, name = _picked(song.model, model_file, "model")
        embeddings = folder_paths.get_folder_paths("embeddings")
        if song.key == "heartmula":
            model, decoder = heartmula.load(path, _picked(song.vae, vae, "codec")[0])
            encoder = None
        elif song.vae is None:
            model, encoder, decoder = comfy.sd.load_checkpoint_guess_config(path, embedding_directory=embeddings)[:3]
        else:
            clips = [_picked(file, text_encoder if file is song.clips[-1] else AUTO, "text encoder")[0] for file in song.clips]
            decoder = nodes.VAELoader().load_vae(_picked(song.vae, vae, "VAE")[1])[0]
            model = comfy.sd.load_diffusion_model(path)
            encoder = comfy.sd.load_clip(clips, embedding_directory=embeddings, clip_type=getattr(comfy.sd.CLIPType, song.clip_type))
        choice = prompting._writer_choice(writer_llm, llm_quantization, llm_context_size, llm_local_path, llm_mmproj_path, llm_backend, api_url, api_key, api_type, api_model,
                                          api_model_custom, api_profile, api_fallback, api_reasoning, api_reasoning)
        pipe = evolve(new_pipe(song.key), "models", {"model": name, "song_model": song.label}, {"model": model, "clip": encoder, "vae": decoder})
        pipe = evolve(pipe, "writer_llm", choice, {"writer_clip": clip} if clip is not None else None)
        # the sockets are for ComfyUI's own nodes, which cannot use HeartMuLa's parts
        return io.NodeOutput(pipe, *((None, None, None) if song.key == "heartmula" else (model, encoder, decoder)))


_SHEETS = OrderedDict()  # the last written sheets, so a new take of a song does not write it again


def written_sheet(pipe, song, request, fixed, instrumental, seed, creativity, thinking, checks):
    """The sheet with every open part written, and what the writer did."""
    config = prompting.writer_from_pipe(pipe)
    if not config:
        raise ValueError("No writer model is picked on the Load Song Model node. Pick one, or switch the director's writer off.")
    key = json.dumps([song.key, request, fixed, instrumental, seed, creativity, thinking, checks, {name: value for name, value in config.items() if isinstance(value, (str, int, float))}], sort_keys=True, default=str)
    if key in _SHEETS:
        _SHEETS.move_to_end(key)
        return _SHEETS[key]
    service = prompting._services()
    encoder = prompting.open_writer()
    say(f"songwriter: at work for {song.label}.")

    def turn(messages, tools):
        return prompting.agent_turn(encoder, service, config, messages, tools, [], seed, 6144, creativity, thinking)

    def ask(system, user, shape):
        return prompting._step_write(encoder, service, config, system, user, [], seed, 3072, "low", "", shape, False)

    def unchecked(system, user, shape):
        return '{"facts": [], "faults": []}'

    try:
        found = song_writer.write(turn, ask if checks else unchecked, request, fixed, song.brief, song.limits, instrumental, song.hints)
    finally:
        encoder.release()
    _SHEETS[key] = found
    while len(_SHEETS) > 16:
        _SHEETS.popitem(last=False)
    return found


def with_facts(style, sheet):
    """The style with the speed, key and language a model has no field for, where the text does not give them already."""
    low = style.lower()
    facts = [f"{sheet['bpm']} BPM"] if sheet.get("bpm") and not re.search(rf"\b{sheet['bpm']}\s*bpm|\bbpm is {sheet['bpm']}\b", low) else []
    facts += [sheet[name] for name in ("key", "meter") if sheet.get(name) and sheet[name].lower() not in low.replace(", and scale is", "")]
    language = song_writer.LANGUAGES.get(sheet.get("language"), "")
    if language and song_writer.sung_lines(sheet.get("lyrics", "")) and language.lower() not in low:
        facts.append(f"sung in {language}")
    return ", ".join([style.strip().rstrip(".,"), *facts]) if facts else style.strip()


def unclipped(audio):
    """The models come out louder than a file can hold; turned down as a whole, so the drums stay clean."""
    peak = audio["waveform"].abs().max().item()
    return {**audio, "waveform": audio["waveform"] * (0.97 / peak)} if peak > 0.97 else audio


def zeroed(conditioning):
    return nodes.ConditioningZeroOut().zero_out(conditioning)[0]


class SongDirector(io.ComfyNode):
    SONG = ""
    TITLE = ""
    SAMPLING = (0, 0.0, "euler", "simple")

    @classmethod
    def own_inputs(cls):
        return []

    @classmethod
    def sampler_inputs(cls):
        return [io.Int.Input("steps", default=0, min=0, max=200, tooltip="0 takes the number that fits the model file."),
                io.Float.Input("cfg", default=0.0, min=0.0, max=20.0, step=0.1, tooltip="0 takes the value that fits the model file."),
                io.Combo.Input("sampler_name", options=[AUTO, *comfy.samplers.KSampler.SAMPLERS], default=AUTO),
                io.Combo.Input("scheduler", options=[AUTO, *comfy.samplers.KSampler.SCHEDULERS], default=AUTO)]

    @classmethod
    def define_schema(cls):
        song = SONGS[cls.SONG]
        return nodes_schema("MUSIC", f"{cls.SONG.upper()}_DIRECTOR", f"{song.label} Song Director", description=cls.TITLE, inputs=[
            Pipe.Input("pipe"),
            io.String.Input("idea", default="", multiline=True, tooltip="What the song is about, who sings it, how it sounds, how fast, in which language. Everything you leave on auto below is written from this."),
            io.String.Input("style", default="", multiline=True, tooltip=f"How the song sounds: genre, instruments, voice, production. Empty: written from the idea. {song.label} reads up to {song.limits['style']} characters."),
            io.String.Input("lyrics", default="", multiline=True, tooltip="The words, with section tags such as [Verse 1] and [Chorus]. Empty: written from the idea."),
            io.String.Input("singer", default="", multiline=True, tooltip="Who sings and how, such as: raspy older man, or two women in harmony. Empty: written from the idea."),
            io.Combo.Input("vocals", options=[AUTO, "sung", "instrumental"], default=AUTO),
            io.Combo.Input("language", options=ENGLISH_FIRST, default=AUTO, tooltip="The language that is sung. auto takes it from the idea."),
            io.Int.Input("bpm", default=0, min=0, max=300, tooltip="Beats per minute. 0 is auto."),
            io.Combo.Input("key", options=[AUTO, *song_writer.KEYS], default=AUTO),
            io.Combo.Input("meter", options=[AUTO, *song_writer.METERS], default=AUTO),
            io.Int.Input("seconds", default=0, min=0, max=song.limits["seconds"], tooltip="Length of the song. 0 is auto."),
            io.Int.Input("seed", default=1, min=0, max=2**32 - 1, control_after_generate=True, tooltip="Another seed is another take of the same song."),
            io.Boolean.Input("writer", default=True, tooltip="On: what you left open is written by the prompt helper picked on the Load Song Model node. Off: only what you typed is used."),
            io.Int.Input("writer_seed", default=1, min=0, max=2**32 - 1, tooltip="Another number writes another song from the same idea."),
            io.Combo.Input("creativity", options=["low", "normal", "high"], default="low", tooltip="low keeps grammar and rhymes clean, above all in other languages than English. writer_seed gives another song at any setting."),
            io.Boolean.Input("thinking", default=True, tooltip="Lets the writer think briefly before each step."),
            io.Boolean.Input("checks", default=True, tooltip="A second look compares the written song with your idea and has mistakes put right."),
            io.Boolean.Input("sheet_only", default=False, tooltip="On: only write the song sheet, make no sound. Change what you want, then switch this off."),
            *cls.own_inputs(),
            *cls.sampler_inputs(),
        ], outputs=[Pipe.Output("pipe"), io.Audio.Output("audio"), io.String.Output(display_name="style"), io.String.Output(display_name="lyrics")])

    @classmethod
    def sampling(cls, pipe):
        return cls.SAMPLING

    @classmethod
    def execute(cls, pipe, idea="", style="", lyrics="", singer="", vocals=AUTO, language=AUTO, bpm=0, key=AUTO, meter=AUTO, seconds=0, seed=1, writer=True, writer_seed=1,
                creativity="low", thinking=True, checks=True, sheet_only=False, steps=0, cfg=0.0, sampler_name=AUTO, scheduler=AUTO, **own):
        song = SONGS[cls.SONG]
        ensure_pipe(pipe)
        if pipe["family"] != song.key:
            raise ValueError(f"This is the {song.label} Song Director. Pick {song.label} on the Load Song Model node, or use the director of the model picked there.")
        instrumental = None if vocals == AUTO else vocals == "instrumental"
        fixed = {name: value for name, value in {
            "language": "" if language == AUTO else language.rsplit("(", 1)[-1].rstrip(")"), "bpm": bpm, "key": "" if key == AUTO else key, "meter": "" if meter == AUTO else meter,
            "singer": singer.strip(), "style": style.strip(), "lyrics": lyrics.strip(), "seconds": seconds}.items() if value}
        idea = idea.strip()
        if not (idea or fixed.get("style") or fixed.get("lyrics")):
            raise ValueError("Write an idea for the song, or its style or lyrics.")
        steps_taken, open_fields = [], [name for name in song_writer.FIELDS if name not in fixed and not (name == "singer" and instrumental)]
        if writer and set(open_fields) - {"title", "singer"}:
            request = idea or ("A song for the finished lyrics." if fixed.get("lyrics") else "A song in the finished style.")
            sheet, steps_taken = written_sheet(pipe, song, request, fixed, instrumental, int(writer_seed) % (2**32 - 1) or 1, creativity, thinking, checks)
        else:
            open_fields = []
            if not fixed.get("style"):
                raise ValueError("The writer is off, so the style has to be typed.")
            sheet = fixed
        sheet = {"title": "", "lyrics": "", "singer": "", **sheet}
        if not song_writer.sung_lines(sheet["lyrics"]) and "singer" in open_fields:
            sheet["singer"] = ""
        if not song_writer.sung_lines(sheet["lyrics"]) and vocals == "sung":
            raise ValueError("The song should be sung but has no words. Type lyrics or switch the writer on.")
        shown = {**sheet, "written": open_fields, "seed": str(seed), "writer_seed": str(writer_seed), "writing": steps_taken}
        pipe = evolve(pipe, "song", shown, {"text": song_writer.text(sheet), "song_steps": steps_taken}, invalidate=("audio",))
        if sheet_only:
            return io.NodeOutput(pipe, None, sheet["style"], sheet["lyrics"], ui={"song": [shown]})
        # a LoRA that was taught a word needs it in the style, as in the picture models
        words = [word.strip() for word in (pipe["artifacts"].get("lora_triggers") or "").split(",") if word.strip() and word.strip().lower() not in sheet["style"].lower()]
        # the models hear of the singer through the style alone: one you typed knows nothing of the singer field
        voice = [sheet["singer"]] if fixed.get("style") and sheet["singer"] and sheet["singer"].lower() not in sheet["style"].lower() else []
        audio, extra = cls.play(pipe, {**sheet, "style": ", ".join([*words, sheet["style"], *voice])}, int(seed), steps, cfg, sampler_name, scheduler, own)
        audio = unclipped(audio)
        shown.update(extra, length=round(audio["waveform"].shape[-1] / audio["sample_rate"], 1))
        pipe = evolve(pipe, "song", shown, {"audio": audio})
        return io.NodeOutput(pipe, audio, sheet["style"], sheet["lyrics"], ui={"song": [shown]})

    @classmethod
    def play(cls, pipe, sheet, seed, steps, cfg, sampler_name, scheduler, own):
        """The sound of a finished sheet, and what else is worth noting about it."""
        own_steps, own_cfg, own_sampler, own_scheduler = cls.sampling(pipe)
        run = {"steps": steps or own_steps, "cfg": cfg or own_cfg, "sampler_name": own_sampler if sampler_name == AUTO else sampler_name, "scheduler": own_scheduler if scheduler == AUTO else scheduler}
        model, positive, latent, extra = cls.compose(pipe, sheet, seed, **own)
        latent = nodes.common_ksampler(model, seed, run["steps"], run["cfg"], run["sampler_name"], run["scheduler"], positive, zeroed(positive), latent)[0]
        return nodes_audio.vae_decode_audio(require(pipe, "vae"), latent), {**extra, **run}


class AceStepDirector(SongDirector):
    SONG = "ace_step"
    TITLE = "Makes a song with ACE-Step 1.5 from an idea. Style, lyrics, speed, key and length are typed by hand or written for you. Takes ACE-Step LoRAs."

    @classmethod
    def own_inputs(cls):
        return [
            io.Boolean.Input("composer", default=True, tooltip="On: ACE-Step's own language model composes the song before it is played. Off is faster and looser."),
            io.Float.Input("composer_cfg", default=2.0, min=0.0, max=20.0, step=0.1, advanced=True, tooltip="How closely the composer follows style and lyrics."),
            io.Float.Input("composer_temperature", default=0.85, min=0.0, max=2.0, step=0.01, advanced=True),
            io.Float.Input("composer_top_p", default=0.9, min=0.0, max=1.0, step=0.01, advanced=True),
            io.Float.Input("shift", default=3.0, min=0.5, max=10.0, step=0.1, advanced=True, tooltip="Higher spends more steps on structure, lower on detail."),
            io.Audio.Input("timbre", optional=True, tooltip="A recording whose sound and voice colour the song takes on."),
        ]

    @classmethod
    def sampling(cls, pipe):
        name = Path(pipe["settings"]["models"]["model"]).name.lower()
        if "turbo" not in name:
            return 50, 7.0, "euler", "simple"
        return (20, 1.0, "er_sde", "beta") if re.search(r"sft|base|merge", name) else (8, 1.0, "euler", "simple")

    @classmethod
    def compose(cls, pipe, sheet, seed, composer=True, composer_cfg=2.0, composer_temperature=0.85, composer_top_p=0.9, shift=3.0, timbre=None):
        model, clip, vae = require(pipe, "model", "clip", "vae")
        seconds = float(sheet.get("seconds") or 120)
        meter = sheet.get("meter")
        tokens = clip.tokenize(sheet["style"], lyrics=sheet["lyrics"] or "[Instrumental]", bpm=sheet.get("bpm") or "unspecified", duration=seconds,
                               timesignature=int(meter.split("/")[0]) if meter else "unspecified", language=sheet.get("language") or "unknown", keyscale=sheet.get("key") or "unspecified", seed=seed,
                               generate_audio_codes=composer, cfg_scale=composer_cfg, temperature=composer_temperature, top_p=composer_top_p, top_k=0, min_p=0.0)
        positive = clip.encode_from_tokens_scheduled(tokens)
        if timbre is not None:
            positive = node_helpers.conditioning_set_values(positive, {"reference_audio_timbre_latents": [nodes_audio.VAEEncodeAudio.execute(vae, timbre).args[0]["samples"]]}, append=True)
        if shift != 3.0:
            model = nodes_model_advanced.ModelSamplingAuraFlow().patch_aura(model, shift)[0]
        return _torch_attention(model), positive, nodes_ace.EmptyAceStep15LatentAudio.execute(seconds, 1).args[0], {}


def _torch_attention(model):
    """ACE-Step masks its attention, and xformers has no masked kernel for RTX 50 cards."""
    if not comfy.model_management.xformers_enabled():
        return model
    model = model.clone()
    for name, module in model.model.diffusion_model.named_modules():
        if hasattr(module, "comfy_attention"):
            attention = ComfyAttention()
            attention.function = attention_pytorch
            model.add_object_patch(f"diffusion_model.{name}.comfy_attention", attention)
    return model


def _language_model_inputs(top_p=0.95, top_k=100):
    return [io.Float.Input("music_temperature", default=1.0, min=0.05, max=2.0, step=0.05, advanced=True, tooltip="Lower is safer and repeats more, higher is more varied and makes more mistakes."),
            *([io.Float.Input("music_top_p", default=top_p, min=0.01, max=1.0, step=0.01, advanced=True)] if top_p else []),
            io.Int.Input("music_top_k", default=top_k, min=1, max=1000, advanced=True)]


_ABC = "A score in ABC notation to play from, such as one you edited or the melody of another song (SheetSage2 Audio to ABC). Empty: the model writes its own."


class AceFlashDirector(SongDirector):
    SONG = "ace_flash"
    TITLE = "Makes a song with ACE Music V1 Flash from an idea, in 30 languages, Polish included. Style, lyrics, speed, key and length are typed by hand or written for you."
    SAMPLING = (15, 1.0, "ab3", "simple")

    @classmethod
    def own_inputs(cls):
        return [io.Boolean.Input("score_first", default=True, tooltip="On: the model writes melody and chords down before it plays. The words come out a little clearer. Off is faster."),
                io.String.Input("abc", default="", multiline=True, optional=True, tooltip=_ABC), *_language_model_inputs()]

    @classmethod
    def compose(cls, pipe, sheet, seed, score_first=True, abc="", music_temperature=1.0, music_top_p=0.95, music_top_k=100):
        model, clip = require(pipe, "model", "clip")
        seconds = float(sheet.get("seconds") or 120)
        plan = ""
        if all(sheet.get(name) for name in ("bpm", "key", "meter", "language")):
            plan = yaml.safe_dump({"bpm": sheet["bpm"], "caption": sheet["style"], "duration": seconds, "keyscale": re.sub(r"^([A-G])b", "\\1\u266d", sheet["key"]),
                                   "language": sheet["language"], "timesignature": sheet["meter"]}, allow_unicode=True)
        style = sheet["style"] if plan else with_facts(sheet["style"], sheet)
        sampling = {"music": SAMPLING_DEFAULTS["music"]._replace(temperature=music_temperature, top_p=music_top_p, top_k=music_top_k)}
        common = {"lyrics": sheet["lyrics"], "duration": seconds, "seed": seed, "sampling": sampling}
        if score_first and not abc.strip():
            score = SAMPLING_DEFAULTS["abc"]
            ids = clip.generate(clip.tokenize(style, plan=plan, **common), max_length=8192, temperature=score.temperature, top_k=score.top_k, top_p=score.top_p, repetition_penalty=score.repetition_penalty, seed=seed)
            plan, abc = clip.decode(ids, skip_special_tokens=False).split("</think>\n<abc>\n", 1)
            plan, abc = plan.removeprefix("<think>").strip(), abc.removesuffix("</abc>")
        positive = clip.encode_from_tokens_scheduled(clip.tokenize(style, plan=plan, use_abc=False, abc=abc, **common))
        played = positive[0][1]["audio_codes"].shape[-1] / nodes_ace.FRAMES_PER_SECOND
        return model, positive, nodes_ace.EmptyAceMusicFlashLatentAudio.execute(played, 1).args[0], {"abc": abc, "plan": plan}


class Yue2Director(SongDirector):
    SONG = "yue2"
    TITLE = "Makes a song with YuE2 from an idea: made for English and Chinese. Style, lyrics, speed and key are typed by hand or written for you."
    SAMPLING = (32, 1.0, "dpm_2", "sgm_uniform")

    @classmethod
    def own_inputs(cls):
        return [io.Combo.Input("score", options=["melody and chords", "melody", "none"], default="melody and chords", tooltip="What the model writes down before it plays. none is faster and looser."),
                io.String.Input("abc", default="", multiline=True, optional=True, tooltip=_ABC), *_language_model_inputs()]

    @classmethod
    def compose(cls, pipe, sheet, seed, score="melody and chords", abc="", music_temperature=1.0, music_top_p=0.95, music_top_k=100):
        model, clip = require(pipe, "model", "clip")
        style, mode = with_facts(sheet["style"], sheet), "melody" if score == "melody" else "full"
        if score != "none" and not abc.strip():
            abc = nodes_yue2.YuE2GenerateABC.execute(clip, style, sheet["lyrics"], seed, mode, 8192).args[0]
        # the song ends by itself; the writer's length only sets a ceiling well above it
        ceiling = float(sheet["seconds"]) if "seconds" not in pipe["settings"]["song"]["written"] and sheet.get("seconds") else 360.0
        positive, played = nodes_yue2.YuE2GenerateMusic.execute(clip, style, sheet["lyrics"], seed, mode, ceiling, music_temperature, music_top_p, music_top_k, 1.2, abc=abc).args
        return model, positive, nodes_yue2.EmptyYuE2LatentAudio.execute(played, 1).args[0], {"abc": abc}


class MiniMaxMusicDirector(SongDirector):
    SONG = "minimax_music"
    TITLE = "Makes a song of up to six minutes with MiniMax Music 3 from an idea. Style, lyrics, speed and key are typed by hand or written for you."
    SAMPLING = (30, 1.7, "euler", "simple")

    @classmethod
    def sampler_inputs(cls):
        return [*super().sampler_inputs(), io.Boolean.Input("even_stereo", default=True, tooltip="MiniMax often puts an instrument far on one side. On: it is moved toward the middle. Off: the song stays as the model made it.")]

    @classmethod
    def play(cls, pipe, sheet, seed, steps, cfg, sampler_name, scheduler, own):
        even = own.pop("even_stereo")
        audio, extra = super().play(pipe, sheet, seed, steps, cfg, sampler_name, scheduler, own)
        return song_audio.even_stereo(audio) if even else audio, extra

    @classmethod
    def own_inputs(cls):
        return [io.Float.Input("composer_cfg", default=1.7, min=0.0, max=20.0, step=0.1, advanced=True, tooltip="How closely the composer follows style and lyrics."),
                io.Int.Input("composer_top_k", default=50, min=1, max=1000, advanced=True)]

    @classmethod
    def compose(cls, pipe, sheet, seed, composer_cfg=1.7, composer_top_k=50):
        model, clip = require(pipe, "model", "clip")
        ceiling = float(sheet["seconds"]) if "seconds" not in pipe["settings"]["song"]["written"] and sheet.get("seconds") else 300.0
        positive, played = nodes_minimax_music.MiniMaxMusic3TextEncode.execute(clip, with_facts(sheet["style"], sheet), sheet["lyrics"], seed, ceiling, composer_cfg, composer_top_k).args
        return model, positive, nodes_minimax_music.EmptyMiniMaxMusic3LatentAudio.execute(played, 1).args[0], {}


class HeartMuLaDirector(SongDirector):
    SONG = "heartmula"
    TITLE = "Makes a song with HeartMuLa from an idea, in many languages. Style tags and lyrics are typed by hand or written for you. The song finds its own speed, key and end."

    @classmethod
    def own_inputs(cls):
        return _language_model_inputs(0.0, 50)

    @classmethod
    def sampler_inputs(cls):
        return [io.Int.Input("steps", default=10, min=1, max=100, tooltip="Steps of the codec that turns the written song into sound."),
                io.Float.Input("cfg", default=1.5, min=1.0, max=10.0, step=0.1, tooltip="How closely the song follows style and lyrics.")]

    @classmethod
    def play(cls, pipe, sheet, seed, steps, cfg, sampler_name, scheduler, own):
        model, codec = require(pipe, "model", "vae")
        ceiling = float(sheet["seconds"]) if "seconds" not in pipe["settings"]["song"]["written"] and sheet.get("seconds") else 240.0
        tags = ",".join(tag.strip() for tag in sheet["style"].split(",") if tag.strip())
        return heartmula.sing(model, codec, tags, sheet["lyrics"], ceiling, seed, cfg, own["music_temperature"], own["music_top_k"], steps), {"steps": steps, "cfg": cfg}


FORMATS = {"mp3 320k": ("mp3", "320k"), "mp3 V0": ("mp3", "V0"), "flac": ("flac", ""), "opus 192k": ("opus", "192k")}


class SaveSong(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("MUSIC", "SAVE", "Save Song", output=True, inputs=[
            Pipe.Input("pipe", optional=True), io.Audio.Input("audio", optional=True),
            io.String.Input("filename_prefix", default=f"{SAVE_FOLDER}/%title%", tooltip="%title% is the song's name; the date and seed tokens of the other save nodes work too."),
            io.Combo.Input("format", options=list(FORMATS), default="mp3 320k"),
            io.Boolean.Input("save_sheet", default=True, tooltip="Writes title, style, lyrics and settings into the song file, where music players show them.")],
            outputs=[Pipe.Output("pipe"), io.Audio.Output("audio")])

    @classmethod
    def execute(cls, pipe=None, audio=None, filename_prefix=f"{SAVE_FOLDER}/%title%", format="mp3 320k", save_sheet=True):
        pipe = ensure_pipe(pipe)
        audio = audio if audio is not None else pipe["artifacts"].get("audio")
        if audio is None:
            # the director only wrote the sheet
            return io.NodeOutput(pipe, None)
        song = pipe["settings"].get("song") or {}
        title = re.sub(r"[^\w .()-]+", "_", song.get("title") or "song").strip(" ._") or "song"
        prefix = expand_tokens(filename_prefix.replace("%title%", title[:80]).replace("%seed%", str(song.get("seed", ""))), pipe)
        kind, quality = FORMATS[format]
        saved = ui.AudioSaveHelper.save_audio(audio, prefix, io.FolderType.output, cls, kind, quality or "128k")
        if save_sheet and song.get("style") and not comfy_args.disable_metadata:
            path = Path(folder_paths.get_output_directory()) / saved[0]["subfolder"] / saved[0]["filename"]
            notes = ", ".join(f"{name}: {song[name]}" for name in ("singer", "language", "bpm", "key", "meter", "seed", "writer_seed") if song.get(name))
            song_audio.write_tags(path, song.get("title") or "song", song["style"], song.get("lyrics", ""), notes)
        return io.NodeOutput(pipe, audio, ui={"song_files": [dict(entry) for entry in saved], "song_title": [song.get("title", "")]})


# by name: the writer inputs of the model node need the whole pack, which is still loading here
NODE_CLASS_MAPPINGS = {
    "SAMURAI_V2_MUSIC_MODEL": MusicModel,
    "SAMURAI_V2_MUSIC_ACE_FLASH_DIRECTOR": AceFlashDirector,
    "SAMURAI_V2_MUSIC_ACE_STEP_DIRECTOR": AceStepDirector,
    "SAMURAI_V2_MUSIC_HEARTMULA_DIRECTOR": HeartMuLaDirector,
    "SAMURAI_V2_MUSIC_MINIMAX_MUSIC_DIRECTOR": MiniMaxMusicDirector,
    "SAMURAI_V2_MUSIC_YUE2_DIRECTOR": Yue2Director,
    "SAMURAI_V2_MUSIC_SAVE": SaveSong,
}
NODE_DISPLAY_NAME_MAPPINGS = {"SAMURAI_V2_MUSIC_MODEL": "Load Song Model", "SAMURAI_V2_MUSIC_SAVE": "Save Song",
                              **{f"SAMURAI_V2_MUSIC_{key.upper()}_DIRECTOR": f"{song.label} Song Director" for key, song in SONGS.items()}}

"""Final Prompt Report and Run Report & Versions: one markdown report of what the model was given and why.

Final Prompt Report sits after the writer and shows what is on the pipe there; Run Report & Versions sits at the end and adds the settings
the run used. The page draws the markdown as one white-on-black report.
"""
import json
import re

from comfy_api.latest import io, ui

from .contracts import schema as nodes_schema, PIPE, edit_mode, ensure_pipe, evolve, metadata, require
from .prompting import validation_issues
from . import song_writer, versions
from ..console import say

Pipe = io.Custom(PIPE)
SECRET = re.compile(r"key|token|secret|password|url|profile", re.I)
# shown in sections of their own, or text that does not belong in a settings list
NOT_SETTINGS = {"text", "negative", "avoid", "brief", "plan", "story", "descriptions", "loras", "items", "speech", "facts", "context", "soundscape", "music",
                "subject_1", "subject_2", "subject_3", "notes", "idea_advanced", "origin", "style", "lyrics", "singer", "title", "abc"}


def _short(name):
    return str(name).replace("\\", "/").split("/")[-1].removesuffix(".safetensors")


def _fence(text):
    return ["```text", str(text).strip().replace("```", "'''"), "```"]


def _tokens(pipe, text):
    counts, clip = {}, pipe["artifacts"].get("clip")
    if clip is not None:
        tokens = clip.tokenize(text)
        if isinstance(tokens, dict):
            for name, chunks in tokens.items():
                if isinstance(chunks, list) and all(isinstance(chunk, list) for chunk in chunks):
                    counts[name] = sum(len(chunk) for chunk in chunks)
    return counts


def _loras(pipe, writer):
    lines = []
    items = [item for item in ((pipe["settings"].get("loras") or {}).get("loras") or {}).get("items", []) if item.get("on", True)]
    edit = pipe["artifacts"].get("edit_lora")
    models = pipe["settings"].get("models") or {}
    if models.get("turbo_lora"):
        lines.append(f"- **{_short(models['turbo_lora'])}** · strength {models['turbo_strength']} · turbo LoRA, put on by the Load Image Model node")
    for item in items:
        role = f"edit LoRA for `{edit_mode(pipe)}`" if item.get("name") == edit else "LoRA stack"
        lines.append(f"- **{_short(item.get('name'))}** · strength {item.get('model', 1)} · {role}")
    if edit and not any(item.get("name") == edit for item in items):
        lines.append(f"- **{_short(edit)}** · strength 1 · edit LoRA, put on by {pipe['artifacts'].get('edit_lora_by', 'the edit stage')}")
    if not edit and pipe["family"] == "krea2" and edit_mode(pipe) != "off":
        lines.append("- Edit LoRA: chosen on **Krea Edit Settings**, which runs after this point; **Run Report & Versions** at the end names it.")
    for entry in writer.get("auto_loras") or []:
        lines.append(f"- **{_short(entry.get('name'))}** · strength {entry.get('strength')} · picked by the writer: {entry.get('why') or 'no reason given'}")
    triggers = str(pipe["artifacts"].get("lora_triggers") or "").strip()
    if triggers:
        lines.append(f"- Trigger words added to the prompt: `{triggers}`")
    return lines or ["- None."]


def _settings(pipe):
    lines = []
    for section, values in metadata(pipe)["settings"].items():
        if not isinstance(values, dict):
            continue
        shown = [f"{name.replace('_', ' ')} {json.dumps(value, ensure_ascii=False) if not isinstance(value, str) else value}"
                 for name, value in values.items()
                 if name not in NOT_SETTINGS and not SECRET.search(name) and isinstance(value, (str, int, float, bool)) and len(str(value)) <= 80 and value != ""]
        if shown:
            lines.append(f"- **{section.replace('_', ' ')}**: " + " · ".join(shown))
    return lines


def _song(song):
    """The song sheet, which parts of it were written, and what the writer had to put right."""
    written = [name for name in song.get("written") or [] if song.get(name)]
    facts = [f"**{name}** {song[key]}{' s' if key == 'length' else ''}" for name, key in (("Language", "language"), ("BPM", "bpm"), ("Key", "key"), ("Meter", "meter"), ("Length", "length"), ("Seed", "seed"), ("Writer seed", "writer_seed")) if song.get(key)]
    lines = [f"## {song.get('title') or 'Untitled song'}", " · ".join(facts), "", "## Singer", song.get("singer") or ("Not named." if song_writer.sung_lines(song.get("lyrics", "")) else "None: an instrumental."), "",
             "## Style", *_fence(song.get("style", "")), "", "## Lyrics", *_fence(song.get("lyrics") or "none"), ""]
    if song.get("abc"):
        lines += ["## Score", *_fence(song["abc"]), ""]
    lines += ["## How the song was written", f"Written from the idea: {', '.join(written)}." if written else "Everything was typed by hand.", ""]
    drafts = [step for step in song.get("writing") or [] if "submit" in step]
    for number, step in enumerate(drafts, 1):
        lines += [f"### Draft {number} of {len(drafts)}", *([f"- {fault}" for fault in step.get("faults") or []] or ["Accepted without a fault."]), ""]
    return lines


def markdown(pipe, title, settings=False):
    song = pipe["settings"].get("song")
    if song:
        lines = [f"# {title}", f"**Model** {(pipe['settings'].get('models') or {}).get('song_model') or pipe['family']}", "", *_song(song), "## LoRAs", *_loras(pipe, {}), ""]
        return "\n".join(lines + (["## Settings of this run", *_settings(pipe)] if settings else [])).strip()
    text = pipe["artifacts"].get("text")
    writer = pipe["artifacts"].get("writer") or {}
    prompt = pipe["settings"].get("prompt") or {}
    head = [f"**Family** {pipe['family']}"]
    if edit_mode(pipe) != "off":
        head.append(f"**Edit** {edit_mode(pipe)}")
    fmt = pipe["settings"].get("format") or {}
    if fmt.get("width"):
        head.append(f"**Size** {fmt['width']}×{fmt['height']}")
    lines = [f"# {title}", " · ".join(head), ""]
    if text:
        lines += ["## Prompt sent to the model", *_fence(text), ""]
    if prompt.get("negative"):
        lines += ["## Negative prompt (encoder)", *_fence(prompt["negative"]), ""]
    if prompt.get("avoid"):
        lines += ["## Kept out by the writer", f"The writer wrote around these instead of naming them: {prompt['avoid']}", ""]
    lines += ["## LoRAs", *_loras(pipe, writer), ""]
    if writer:
        status = {"valid": "passed its checks", "unchecked": "used without passing every check", "raw": "your own text, not written by the writer"}.get(writer.get("status"), writer.get("status") or "-")
        lines += ["## How the prompt was written",
                  " · ".join(filter(None, (f"**Writer** {writer['model']}" if writer.get("model") else "", f"**Template** {writer['preset']}" if writer.get("preset") else "",
                                           f"**Result** {status}"))), ""]
        if writer.get("picked"):
            lines += ["## Random picks", *(f"- {slot} → **{pick}**" for slot, pick in writer["picked"]), ""]
        if writer.get("seen"):
            names = {entry.get("index"): entry.get("name") for entry in (pipe["settings"].get("references") or {}).get("descriptions") or [] if entry.get("kind") == "image"}
            lines += ["## What the writer saw in the references",
                      *(f"- **Picture {number}{f' · {names[number]}' if names.get(number) else ''}**: {facts}" for number, facts in writer["seen"].items()), ""]
        attempts = writer.get("attempts") or []
        for number, record in enumerate(attempts, 1):
            lines.append(f"### Attempt {number} of {len(attempts)} · seed {record.get('seed')}")
            thought = str(record.get("thinking") or "").strip()
            lines += [thought[:6000] if thought else "_No reasoning text: thinking was off._", ""]
            if record.get("validation"):
                lines += ["Problems found in this attempt:", *(f"- {issue}" for issue in record["validation"]), ""]
        if attempts and attempts[-1].get("request"):
            lines += ["### What the writer was asked", *_fence(attempts[-1]["request"]), ""]
        if writer.get("preset_mismatch"):
            lines += [f"_Template note: {writer['preset_mismatch']}_", ""]
    if text:
        issues = validation_issues(text, pipe["family"])
        lines += ["## Checks", *([f"- {issue}" for issue in issues] if issues else ["No problems found."]), ""]
        counts = _tokens(pipe, text)
        if counts:
            lines += ["## Tokens", " · ".join(f"{name}: {count}" for name, count in counts.items()) + " (the generation model's text encoder, padding included)", ""]
    if settings:
        lines += ["## Settings of this run", *_settings(pipe), ""]
    return "\n".join(lines).strip()


class PromptInspect(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("PROMPT", "INSPECT", "Final Prompt Report",
                            inputs=[Pipe.Input("pipe", optional=True), io.String.Input("text", optional=True, force_input=True)],
                            outputs=[Pipe.Output("pipe"), io.String.Output("report")], output=True)

    @classmethod
    def execute(cls, pipe=None, text=None):
        pipe = ensure_pipe(pipe, family="image")
        if text:
            pipe = evolve(pipe, artifacts={"text": text})
        require(pipe, "text")
        report = markdown(pipe, "Prompt report")
        return io.NodeOutput(pipe, report, ui=ui.PreviewText(report))


class RunInspect(io.ComfyNode):
    @classmethod
    def define_schema(cls):
        return nodes_schema("RUN", "INSPECT", "Run Report & Versions", output=True, inputs=[Pipe.Input("pipe", optional=True)], outputs=[Pipe.Output(), io.String.Output(display_name="report")],
                            hidden=[io.Hidden.extra_pnginfo])

    @classmethod
    def execute(cls, pipe=None):
        pipe = ensure_pipe(pipe)
        report = markdown(pipe, "Run report", settings=True)
        workflow = (cls.hidden.extra_pnginfo or {}).get("workflow") if cls.hidden else None
        if workflow:
            try:
                versions.record(pipe, report, workflow)
            except OSError as error:
                # the picture is made; a full disk must not turn the run into a failed one
                say(f"this run could not be kept as a version: {error}", "warn")
        return io.NodeOutput(pipe, report, ui=ui.PreviewText(report))


NODES = [PromptInspect, RunInspect]
NODE_CLASS_MAPPINGS = {node.define_schema().node_id: node for node in NODES}
NODE_DISPLAY_NAME_MAPPINGS = {node.define_schema().node_id: node.define_schema().display_name for node in NODES}

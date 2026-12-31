#!/usr/bin/env python3
"""Look at, update and rearrange ComfyUI workflows without showing what is written in them.

Made so a helper (a person or a coding agent) can maintain your workflows. It prints node types, numbers, switches
and a short list of technical settings. Prompts, notes, titles you typed, file names, LoRA picks and every other
text stay hidden, and what it does not know is hidden too. Changed workflows are backed up first.

    python tools/workflows.py list                        your workflows, by id
    python tools/workflows.py find "some words"           ids of the workflows whose file name has these words
    python tools/workflows.py show ID                     nodes, safe settings and wiring
    python tools/workflows.py upgrade ID                  give older Samurai Forge nodes their new settings
    python tools/workflows.py order ID                    put an image pipe line in the one order (Model > LoRAs > References > Format > Prompt > ...)
    python tools/workflows.py director ID                 merge a multipart H3 chain into one Director node and arrange the workflow around it
    python tools/workflows.py apply ID plan.json          edit: set, director, mode, move, size, title, add, connect, disconnect, remove
    python tools/workflows.py tidy ID                     grow nodes to the height their settings need, push overlapping nodes apart and grow groups around them
    python tools/workflows.py layout ID --like ID         copy node places and sizes from another workflow
    python tools/workflows.py guide ID                    add or refresh the how-to notes beside the parts of a Samurai Forge workflow
    python tools/workflows.py widen ID [--type T --width N]  make a node type wider and move what lies to its right over
    python tools/workflows.py template ID out.json        a blank template with your layout and technical settings
    python tools/workflows.py restore ID                  put the last backup back

ID is an id from `list`, or the path of a template shipped with this pack. Node definitions are read from a running
ComfyUI (--server) or a saved /object_info file (--object-info). Reload the page in ComfyUI after a change.
"""
import argparse
import copy
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

PACK = Path(__file__).resolve().parents[1]
TEMPLATES = PACK / "example_workflows"
PRIMITIVES = ("INT", "FLOAT", "STRING", "BOOLEAN", "COMBO")
CONTROL = ("fixed", "increment", "decrement", "randomize")
# combo settings whose choices are technical; a value is shown only when the node's own definition lists it
SAFE = {"sampler_name", "scheduler", "refine_sampler", "refine_scheduler", "mode", "transition", "seed_policy", "source",
        "orientation", "aspect", "codec", "speed", "rate_control", "bit_depth", "encoder_preset", "weight_dtype",
        "optimize_for", "family", "ref_image_size", "frame_fit", "retries", "checks", "thinking", "decode_with",
        "audio_from", "output_device", "quantization", "layer_controls", "upscale_method", "kv_cache_type", "flash_attn",
        "clip_device", "sizing", "generation", "task", "method", "role", "focus_background", "fit_mode", "position", "position_a",
        "position_b", "crop", "attention", "attention_backend", "denoise_quality", "deblur_quality"}
# choices that only say "no pick of my own"
SENTINELS = {"auto", "same", "none", "(none)", "default", "as loaded", "N/A"}
MODES = {"on": 0, "mute": 2, "bypass": 4}
FILE_NAME = re.compile(r"\.(safetensors|gguf|ckpt|pt|pth|bin|png|jpe?g|webp|mp4|webm|mov|wav|mp3|flac|json|txt)$", re.I)
TITLE_HEIGHT, GAP = 30, 20

# ---- what a shown workflow hides ----
# Only what you wrote as a prompt, the pictures/movies/sounds you feed in, and what you wrote about those.
# Settings, switches, model and LoRA picks, names of technical things and all wiring stay readable.
HIDDEN_TEXT = {"text", "negative", "idea", "request", "instructions", "description", "descriptions", "prompt",
               "prompt_text", "story", "plan", "plan_story", "notes", "soundscape", "music", "lyrics", "dialogue",
               "caption", "subject_1", "subject_2", "subject_3", "writer_reference", "remembered", "memory", "script", "plan_about", "sound"}
HIDDEN_MEDIA = re.compile(r"\.(png|jpe?g|webp|gif|bmp|tiff?|mp4|webm|mov|m4v|mkv|avi|wav|mp3|flac|ogg|m4a)$", re.I)
SECRET_NAME = re.compile(r"(key|token|secret|password)", re.I)


def visible(name, value):
    """'yes' shown, 'no' hidden, 'blob' shown field by field."""
    if not isinstance(value, str):
        return "yes"
    if SECRET_NAME.search(name):
        return "no"
    if name.split(".")[0] in HIDDEN_TEXT or HIDDEN_MEDIA.search(value):
        return "no"
    return "blob" if value.strip()[:1] in "{[" else "yes"


def shown(value, name=""):
    """A value as the tool prints it: hidden parts folded, everything else as it is."""
    if isinstance(value, str) and value.strip()[:1] in "{[":
        try:
            return json.dumps(folded(json.loads(value), name), ensure_ascii=False)
        except ValueError:
            pass
    return json.dumps(value, ensure_ascii=False)


def folded(part, name=""):
    """Saved settings inside a value: a field not known to be text still hides any long string, and LoRA picks stay hidden."""
    if isinstance(part, dict):
        return {key: ("<hidden>" if visible(key, value) == "no" else folded(value, name if "lora" in name.lower() else key)) for key, value in part.items()}
    if isinstance(part, list):
        return [folded(item, name) for item in part]
    if isinstance(part, str) and (len(part) > 48 or "lora" in name.lower()):
        return "<hidden>"
    return part


class Refused(Exception):
    """A message of this tool's own, safe to print."""


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path, data):
    partial = Path(f"{path}.part")
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(partial, path)


# ---- node definitions ----

class Catalogue:
    def __init__(self, info):
        self.info = info
        titles = set()
        for path in TEMPLATES.rglob("*.json"):
            data = read(path)
            if isinstance(data, dict) and isinstance(data.get("nodes"), list):
                titles.update(node.get("title") for node in data["nodes"])
                titles.update(group.get("title") for group in data.get("groups", []))
        self.shipped_titles = titles - {None}

    def inputs(self, kind):
        spec = self.info.get(kind, {})
        order = spec.get("input_order", {})
        for part in ("required", "optional"):
            entries = spec.get("input", {}).get(part, {})
            for name in order.get(part, entries):
                if name in entries:
                    yield name, entries[name]

    def widgets(self, kind):
        """The widgets of a node in the order widgets_values holds them: (name, type, options)."""
        result = []
        for name, entry in self.inputs(kind):
            first, options = entry[0], (entry[1] if len(entry) > 1 else {})
            if options.get("forceInput"):
                continue
            if isinstance(first, list):
                result.append((name, "COMBO", dict(options, options=first)))
            elif first in PRIMITIVES:
                result.append((name, first, options))
            else:
                continue
            if options.get("control_after_generate") or (first == "INT" and name in ("seed", "noise_seed")):
                result.append(("control_after_generate", "COMBO", {"options": list(CONTROL)}))
        return result

    def mapped(self, node):
        """[(name, type, options, value)] when the saved values line up with the definition, else None."""
        values = node.get("widgets_values", [])
        widgets = self.widgets(node.get("type"))
        if not isinstance(values, list):
            return None
        # panels a node draws on the page can save an empty or text value after the defined ones
        if any(not isinstance(value, (str, type(None))) for value in values[len(widgets):]):
            return None
        for (name, kind, options), value in zip(widgets, values):
            number = isinstance(value, (int, float)) and not isinstance(value, bool)
            if kind in ("INT", "FLOAT") and not number or kind == "BOOLEAN" and not isinstance(value, bool) or kind == "STRING" and not isinstance(value, str):
                return None
        return [(*widget, value) for widget, value in zip(widgets, values)]

    def default(self, kind, options):
        if "default" in options:
            return options["default"]
        if kind == "COMBO":
            choices = options.get("options") or [""]
            return choices[0]
        return {"INT": 0, "FLOAT": 0.0, "BOOLEAN": False, "STRING": ""}[kind]


def safe_value(name, kind, options, value):
    """Whether a saved value may be shown or carried into a template."""
    if isinstance(value, (bool, int, float)) or value is None:
        return True
    if kind != "COMBO" or not isinstance(value, str) or FILE_NAME.search(value):
        return False
    if name == "control_after_generate":
        return value in CONTROL
    return (name in SAFE or value in SENTINELS or value == options.get("default")) and value in (options.get("options") or [])


def masked(value):
    return "<empty>" if value == "" else "<hidden>"


def node_type(node):
    kind = str(node.get("type", ""))
    return kind if re.fullmatch(r"[\w .:+()\[\]|/·&'-]{1,90}", kind) else "<unnamed type>"


def title_of(catalogue, node):
    title = node.get("title")
    if title is None:
        return ""
    own = catalogue.info.get(node.get("type"), {}).get("display_name")
    return title if title == own or title in catalogue.shipped_titles else str(title)


def socket_name(catalogue, node, direction, index):
    """A socket's name as the node defines it; names stored in the file may be ones you typed."""
    entry = node.get(direction, [])[index]
    name = str(entry.get("name", ""))
    spec = catalogue.info.get(node.get("type"), {})
    if direction == "inputs":
        known = [key for key, _ in catalogue.inputs(node.get("type"))]
        return name if name.split(".")[0] in known and re.fullmatch(r"[\w.]+", name) else f"#{index}"
    names = spec.get("output_name") or []
    return str(names[index]) if index < len(names) else f"#{index}"


# ---- workflows ----

def checked(data):
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        raise Refused("That file is not a workflow saved by the ComfyUI page (API files are not edited).")
    return data


def workflow_id(path):
    return hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:8]


def workflow_files(root):
    # a folder or file starting with a dot is the sync tool's (older versions of a file), not a workflow
    return sorted(path for path in root.rglob("*.json") if not any(part.startswith(".") for part in path.relative_to(root).parts))


def locate(args, ref):
    path = Path(ref)
    if path.suffix == ".json" and path.is_file() and TEMPLATES in path.resolve().parents:
        return path.resolve()
    matches = [file for file in workflow_files(args.dir) if workflow_id(file) == ref]
    if not matches:
        raise Refused("No workflow has that id. Run `list` or `find`.")
    return matches[0]


def backup_folder(args):
    return args.dir.parent / "samuraiforge_workflow_backups"


def store(args, path, data):
    folder = backup_folder(args)
    folder.mkdir(parents=True, exist_ok=True)
    backup = folder / f"{workflow_id(path)}-{time.time_ns()}.json"
    shutil.copy2(path, backup)
    write(path, data)
    print(f"Saved. Backup: {backup}")


def summary(path, templates):
    data = read(path)
    if not isinstance(data, dict) or not isinstance(data.get("nodes"), list):
        return None
    types = Counter(str(node.get("type")) for node in data["nodes"])
    def likeness(other):
        return sum((types & other).values()) / max(1, sum((types | other).values()))
    best = max(templates, key=lambda item: likeness(item[1]), default=None)
    close = f", {likeness(best[1]):.0%} like {best[0]}" if best and likeness(best[1]) > 0.4 else ""
    pack = sum(count for kind, count in types.items() if kind.startswith("SAMURAI"))
    return f"{sum(types.values())} nodes ({pack} Samurai Forge){close}"


def listing(args, words=""):
    templates = []
    for path in sorted(TEMPLATES.glob("V2_*.json")):
        templates.append((path.stem, Counter(node["type"] for node in read(path)["nodes"])))
    names = {name for name, _ in templates}
    for path in workflow_files(args.dir):
        if words and not all(word in str(path.relative_to(args.dir)).lower() for word in words.lower().split()):
            continue
        try:
            text = summary(path, templates)
        except (ValueError, OSError):
            text = "unreadable"
        if text:
            shown = path.stem if path.stem in names else "(your file)"
            print(f"{workflow_id(path)}  {time.strftime('%Y-%m-%d %H:%M', time.localtime(path.stat().st_mtime))}  {shown}  {text}")


def show(catalogue, data):
    for node in sorted(data["nodes"], key=lambda node: node.get("order", 0)):
        mode = {value: name for name, value in MODES.items()}.get(node.get("mode", 0), "other")
        pos, size = (list(node[key].values()) if isinstance(node.get(key), dict) else node.get(key) for key in ("pos", "size"))
        missing = "" if node.get("type") in catalogue.info else "  (no definition here)"
        print(f"[{node['id']}] {node_type(node)}  {title_of(catalogue, node)}  {mode}  at {[round(v) for v in pos]} size {[round(v) for v in size]}{missing}")
        mapped = catalogue.mapped(node)
        if mapped is not None:
            for name, kind, options, value in mapped:
                print(f"    {name} = {shown(value, name) if visible(name, value) != 'no' else masked(value)}")
            added = [name for name, _, _ in catalogue.widgets(node.get("type"))[len(mapped):]]
            if added:
                print(f"    not saved yet: {', '.join(added)}")
        elif node.get("widgets_values"):
            values = node["widgets_values"]
            values = values.values() if isinstance(values, dict) else values
            print("    unmatched values:", [value if isinstance(value, (bool, int, float)) or visible(f"#{index}", value) != "no" else "<hidden>"
                                            for index, value in enumerate(values)])
    for link in data.get("links", []):
        source, target = (next((node for node in data["nodes"] if node["id"] == link[index]), None) for index in (1, 3))
        if source and target:
            print(f"  {link[1]}.{socket_name(catalogue, source, 'outputs', link[2])} -> {link[3]}.{socket_name(catalogue, target, 'inputs', link[4])}")
    for number, group in enumerate(data.get("groups", []), 1):
        title = group.get("title") if group.get("title") in catalogue.shipped_titles else f"<group {number}>"
        print(f"  group {title}: {[round(v) for v in group.get('bounding', [])]}")
    subgraphs = len(data.get("definitions", {}).get("subgraphs", []))
    if subgraphs:
        print(f"  {subgraphs} subgraphs (their insides are not shown or edited)")


WRITER_PICKER = {"model": "writer_llm", "quantization": "llm_quantization", "context_size": "llm_context_size",
                 "local_model_path": "llm_local_path", "mmproj_path": "llm_mmproj_path"}


def retire_writer_model(catalogue, data):
    """The writer model is picked on the Prompt Writer now: move each Writer Model node's choice there and remove the node."""
    changes, editor = [], Editor(catalogue, data)
    for node in [node for node in data["nodes"] if node.get("type") == "SAMURAI_V2_WRITER_MODEL"]:
        links = [link for link in data.get("links", []) if link[1] == node["id"]]
        targets = [next(other for other in data["nodes"] if other["id"] == link[3]) for link in links]
        writers = [target for target in targets if str(target.get("type")).endswith("PROMPT_WRITER")]
        mapped = catalogue.mapped(node)
        if mapped is None or not writers or any(target not in writers and not str(target.get("type")).endswith("H3_SEQUENCE") for target in targets):
            changes.append(f"[{node['id']}] Writer Model: kept, it feeds something other than Prompt Writers")
            continue
        saved = copy.deepcopy(data)
        try:
            for writer in writers:
                for name, _, _, value in mapped:
                    if name in WRITER_PICKER:
                        # a model list differs from machine to machine, so the value is carried as it is
                        editor.set(writer["id"], WRITER_PICKER[name], value, replace=True, offered=False)
            clip = next((entry.get("link") for entry in node.get("inputs", []) if entry.get("name") == "clip"), None)
            source = next((link for link in data.get("links", []) if link[0] == clip), None) if clip is not None else None
            for writer in writers:
                if source is not None:
                    editor.connect([source[1], source[2]], [writer["id"], "clip"])
            for link in links:
                target = next(other for other in data["nodes"] if other["id"] == link[3])
                editor.disconnect(target["id"], target["inputs"][link[4]]["name"])
            editor.remove(node["id"])
        except Refused as error:
            data.clear()
            data.update(saved)
            changes.append(f"[{node['id']}] Writer Model: kept ({error})")
            continue
        changes.append(f"[{node['id']}] Writer Model: retired into {len(writers)} Prompt Writer node(s)")
    return changes


def fit_slots(data):
    """The page saves one value for every widget of a node that it saves at all, the text panels it draws included. A node whose
    values are one short of that is read with a value dropped, so it gets the empty slot of its panel. A node with one widget the
    page does not save keeps no spare slot."""
    if "layout" not in FRONTEND:
        file = PACK / "tools" / "frontend_widgets.json"
        FRONTEND["layout"] = json.loads(file.read_text()) if file.is_file() else {"widgets": {}, "one_unsaved": []}
    layout = FRONTEND["layout"]
    fixed = 0
    for node in data["nodes"]:
        names, values = layout["widgets"].get(node.get("type")), node.get("widgets_values")
        if not names or not isinstance(values, list):
            continue
        if len(values) == len(names) - 1:
            values.append("")
            fixed += 1
        elif node["type"] in layout["one_unsaved"] and len(values) == len(names) + 1 and values[-1] == "":
            values.pop()
            fixed += 1
    return fixed


FRONTEND = {}
# titles the pack gave its nodes before every name said what the node does; one of these is replaced by the node's present name
OLD_TITLES = {
    "IMAGE_MODEL": ("Model", "Image Model"), "IMAGE_FORMAT": ("Format", "Image Format"), "IMAGE_SAMPLING_SETTINGS": ("Sampling First", "Sampling Settings"),
    "IMAGE_ENCODE": ("Encode",), "IMAGE_SAMPLE": ("Sample First", "Sample"), "IMAGE_LATENT_UPSCALE": ("Second Stage: Upscale and Refine", "Latent Upscale"),
    "IMAGE_REFINE": ("Refine",), "IMAGE_DECODE": ("Decode",), "IMAGE_SAVE": ("Save",), "IMAGE_PROMPT": ("Prompt",), "IMAGE_PROMPT_WRITER": ("Prompt Writer",),
    "IMAGE_CHARACTER": (), "IMAGE_REFERENCES": ("References",), "IMAGE_RESULT": ("Image Result",), "KREA_EDIT_PREPARE": ("Edit Prepare", "Krea Edit Prepare"),
    "H3_MODEL": ("Model", "Video Model"), "H3_REFERENCES": ("References",), "H3_REFERENCES_MANAGER": ("Reference Manager", "References"), "H3_PARTS": ("Parts",),
    "H3_CONTINUITY": ("Continuity",), "H3_ENCODE": ("Encode",), "H3_SAMPLING_SETTINGS": ("Sampling Settings",), "H3_SAMPLE": ("Sample First Pass",),
    "H3_UPSCALE_SETTINGS": ("Upscale Settings",), "H3_LATENT_UPSCALE": ("Latent Upscale",), "H3_REFINE": ("Refine",), "H3_DECODE": ("Decode",),
    "H3_SOURCE_CLIP": ("Source Clip",), "H3_JOIN": ("Join",), "H3_SEQUENCE": ("Sequence",), "H3_DIRECTOR": ("Director",), "H3_PREVIEW_SAVE": ("Preview / Save",),
    "H3_FIRST_PASS_PREVIEW": ("First Pass Preview",), "H3_SPEEDUP": ("Experimental Speedup",), "H3_PROMPT": ("H3 Prompt", "Prompt"), "H3_PROMPT_WRITER": ("H3 Prompt Writer", "Prompt Writer"),
    "MUSIC_MODEL": ("Song Model",), "MUSIC_ACE_FLASH_DIRECTOR": ("ACE Music Flash Director",), "MUSIC_ACE_STEP_DIRECTOR": ("ACE-Step 1.5 Director",),
    "MUSIC_HEARTMULA_DIRECTOR": ("HeartMuLa Director",), "MUSIC_MINIMAX_MUSIC_DIRECTOR": ("MiniMax Music 3 Director",), "MUSIC_YUE2_DIRECTOR": ("YuE2 Director",), "MUSIC_SAVE": (),
    "LORA_STACK": ("Loras",), "PRESETS": ("Presets", "Workflow Presets"), "PREVIEW": ("Preview",), "RUN_INSPECT": ("Run Inspect",), "PROMPT_INSPECT": ("Prompt Review", "Prompt Inspect"),
    "PROMPT_WRITER_REFERENCE": ("Writer Reference",), "PERFORMANCE": ("Performance",), "PREVIEW_SETTINGS": ("Live Preview",), "MASK_PREPARE": ("Mask Prepare",),
    "FRAME_INTERPOLATE": ("Optional Rife", "Frame Interpolate"), "VIDEO_CLEANUP": ("Optional Cleanup",)}


def add_refine_nodes(catalogue, data):
    """The image second stage is Latent Upscale then Refine, as in MiniMax. A Latent Upscale that still sampled itself gets a Refine
    node below it, and whatever read the upscale's outputs reads the Refine's."""
    added = []
    if "SAMURAI_V2_IMAGE_REFINE" not in catalogue.info:
        return added
    editor = Editor(catalogue, data)
    for upscale in [node for node in data["nodes"] if node.get("type") == "SAMURAI_V2_IMAGE_LATENT_UPSCALE"]:
        later = [link for link in data.get("links", []) if link[1] == upscale["id"]]
        wired = {node["id"] for node in data["nodes"] if node.get("type") == "SAMURAI_V2_IMAGE_REFINE"
                 and any(link[3] == node["id"] and link[1] == upscale["id"] for link in data.get("links", []))}
        if wired:
            continue
        x, y = list(upscale["pos"].values()) if isinstance(upscale["pos"], dict) else upscale["pos"]
        height = upscale["size"][1] if not isinstance(upscale["size"], dict) else upscale["size"]["1"]
        editor.add("SAMURAI_V2_IMAGE_REFINE", [x, y + height + GAP + TITLE_HEIGHT], name="refine", size=(372, 90))
        refine = editor.node("refine")
        refine["outputs"][0]["links"], refine["outputs"][1]["links"] = [], []
        for link in later:
            link[1] = refine["id"]
            refine["outputs"][link[2]]["links"].append(link[0])
        for output in upscale.get("outputs", []):
            output["links"] = []
        editor.connect([upscale["id"], 0], [refine["id"], "pipe"])
        editor.connect([upscale["id"], 1], [refine["id"], "latent"])
        added.append(f"[{refine['id']}] Refine added after [{upscale['id']}] Latent Upscale")
    return added


def place_refine(data):
    """An Image Second Pass node is as big as the Generate Image node, so the preview of its sampling has the same room, and stands to the right of
    its Latent Upscale on the same line. Whatever lay to the right moves over, Decode and the like stay under the upscale."""
    moved = 0
    samples = [node for node in data["nodes"] if node.get("type") == "SAMURAI_V2_IMAGE_SAMPLE" and not isinstance(node["size"], dict)]
    for refine in [node for node in data["nodes"] if node.get("type") == "SAMURAI_V2_IMAGE_REFINE"]:
        link = next((link for link in data.get("links", []) if link[3] == refine["id"]), None)
        upscale = next((node for node in data["nodes"] if link and node["id"] == link[1]), None)
        if not samples or upscale is None or isinstance(upscale["pos"], dict) or isinstance(refine["pos"], dict):
            continue
        width, height = min(samples, key=lambda node: abs(node["pos"][1] - upscale["pos"][1]))["size"]
        left, top = upscale["pos"][0] + upscale["size"][0] + GAP, upscale["pos"][1]
        if refine["pos"] == [left, top] and refine["size"] == [width, height]:
            continue
        old_right = upscale["pos"][0] + upscale["size"][0]
        for other in data["nodes"]:
            if other is not refine and not isinstance(other["pos"], dict) and other["pos"][0] >= old_right - 10:
                other["pos"] = [other["pos"][0] + width + GAP, other["pos"][1]]
        for group in data.get("groups", []):
            gleft, gtop, span, tall = group["bounding"]
            if gleft >= old_right - 10:
                group["bounding"] = [gleft + width + GAP, gtop, span, tall]
            elif gleft <= upscale["pos"][0] and gleft + span >= old_right - 10:
                group["bounding"] = [gleft, gtop, span + width + GAP, max(tall, top + height + GAP - gtop)]
        refine["pos"], refine["size"] = [left, top], [width, height]
        for later in data.get("links", []):
            node = next(node for node in data["nodes"] if node["id"] == later[3]) if later[1] == refine["id"] else None
            if node and not isinstance(node["pos"], dict) and abs(node["pos"][0] - upscale["pos"][0]) < 400:
                node["pos"] = [node["pos"][0], upscale["pos"][1] + upscale["size"][1] + GAP + TITLE_HEIGHT]
        moved += 1
    return moved


def colour_refine(data):
    """Refine has the colours of the Latent Upscale it follows: both belong to the second stage."""
    done = 0
    for refine in [node for node in data["nodes"] if node.get("type") == "SAMURAI_V2_IMAGE_REFINE"]:
        link = next((link for link in data.get("links", []) if link[3] == refine["id"]), None)
        upscale = next((node for node in data["nodes"] if link and node["id"] == link[1]), None)
        colours = (upscale or {}).get("color"), (upscale or {}).get("bgcolor")
        if upscale is not None and colours[0] and (refine.get("color"), refine.get("bgcolor")) != colours:
            refine["color"], refine["bgcolor"] = colours
            done += 1
    return done


def fit_groups(data):
    """Each node belongs to the smallest group around its middle and every group is cut to its own nodes, so a group reaching down over
    the next stage shrinks back. An Intent group without reference nodes is not called a references group."""
    groups = data.get("groups", [])
    own = {id(group): [] for group in groups}
    for node in data["nodes"]:
        x0, y0, x1, y1 = box(node)
        around = [group for group in groups if group["bounding"][0] <= (x0 + x1) / 2 <= group["bounding"][0] + group["bounding"][2]
                  and group["bounding"][1] <= (y0 + y1) / 2 <= group["bounding"][1] + group["bounding"][3]]
        if around:
            own[id(min(around, key=lambda group: group["bounding"][2] * group["bounding"][3]))].append(node)
    done = 0
    for group in groups:
        nodes = own[id(group)]
        if not nodes or isinstance(group["bounding"], dict):
            continue
        boxes = [box(node) for node in nodes]
        left, top = min(group["bounding"][0], min(b[0] for b in boxes) - GAP), min(group["bounding"][1], min(b[1] for b in boxes) - 2 * GAP)
        fitted = [left, top, max(b[2] for b in boxes) + GAP - left, max(b[3] for b in boxes) + GAP - top]
        if fitted != group["bounding"]:
            group["bounding"] = fitted
            done += 1
        kinds = {node.get("type", "") for node in nodes}
        if group.get("title") == "02 Intent & References" and not any(kind.endswith(("LOAD_IMAGE", "LOAD_VIDEO", "LOAD_AUDIO", "REFERENCES_MANAGER", "H3_REFERENCES", "SUBJECT_MASK")) for kind in kinds):
            group["title"] = "02 Intent"
            done += 1
    return done


def retitle(catalogue, data):
    """Gives nodes under a title of the pack their present name; a title you typed stays."""
    done = 0
    for node in data["nodes"]:
        kind, title = str(node.get("type")), str(node.get("title", ""))
        name = catalogue.info.get(kind, {}).get("display_name")
        # nodes added by hand carried their family after a dot
        if name and title != name and title.split(" · ")[0] in (*OLD_TITLES.get(kind.removeprefix("SAMURAI_V2_"), ()), name) and kind.removeprefix("SAMURAI_V2_") in OLD_TITLES:
            node["title"] = name
            done += 1
    return done


def fit_heights(data):
    """The page grows a node to the height its widgets need when it loads, over whatever lies below it. A node saved shorter
    than that (widgets were added since) gets the height, and tidy then moves what it now covers."""
    fit_slots({"nodes": []})
    needed, grown = FRONTEND["layout"].get("heights", {}), 0
    for node in data["nodes"]:
        size, height = node.get("size"), needed.get(node.get("type"))
        if not height or isinstance(size, dict) or node.get("flags", {}).get("collapsed") or size[1] >= height:
            continue
        size[1] = height
        grown += 1
    return grown


NEGATIVE_TARGETS = ("writer and encoder", "encoder only", "writer only")


def place_negative_setting(data):
    """negative_goes_to sits among the Prompt nodes' required widgets, before idea_advanced. Older files hold it after, or not at all."""
    fit_slots({"nodes": []})
    names = FRONTEND["layout"]["widgets"]
    fixed = 0
    for node in data["nodes"]:
        layout, values = names.get(node.get("type")), node.get("widgets_values")
        if not layout or "negative_goes_to" not in layout or not isinstance(values, list):
            continue
        at = layout.index("negative_goes_to")
        if len(values) > at and values[at] in NEGATIVE_TARGETS:
            continue
        if len(values) > at + 1 and values[at + 1] in NEGATIVE_TARGETS:
            values[at], values[at + 1] = values[at + 1], values[at]
        elif len(values) >= at:
            values.insert(at, NEGATIVE_TARGETS[0])
        else:
            continue
        fixed += 1
    return fixed


def retire_upscale_switch(catalogue, data):
    """The second stage switch is in Sampling Settings now: the old Latent Upscale `enabled` value moves there."""
    enabled = None
    for node in data["nodes"]:
        values = node.get("widgets_values")
        if node.get("type") == "SAMURAI_V2_IMAGE_LATENT_UPSCALE" and isinstance(values, list) and len(values) >= 3 and isinstance(values[2], bool):
            enabled = bool(values.pop(2)) or bool(enabled)
    if enabled is None:
        return []
    return [("second_stage", enabled)]


def drop_old_panel_slot(catalogue, data):
    """Nodes saved before a setting was added end in the empty slot of their text panel, where the newer definition has a number or a
    switch. When everything before that slot lines up with the first settings, the slot goes and the upgrade adds the new defaults."""
    fixed = 0
    for node in data["nodes"]:
        values, widgets = node.get("widgets_values"), catalogue.widgets(node.get("type")) if str(node.get("type", "")).startswith("SAMURAI") else []
        if not isinstance(values, list) or not widgets or catalogue.mapped(node) is not None or values[-1:] != [""] or len(values) > len(widgets):
            continue
        if catalogue.mapped(dict(node, widgets_values=values[:-1])) is not None:
            values.pop()
            fixed += 1
    return fixed


def upgrade(catalogue, data):
    """Appends the defaults of settings added to Samurai Forge nodes since the workflow was saved."""
    changes = []
    if drop_old_panel_slot(catalogue, data):
        changes.append("old panel slot dropped")
    if place_negative_setting(data):
        changes.append("negative_goes_to moved into place")
    switch = retire_upscale_switch(catalogue, data)
    for node in data["nodes"]:
        kind = node.get("type", "")
        if not kind.startswith("SAMURAI"):
            continue
        if kind not in catalogue.info:
            changes.append(f"[{node['id']}] {node_type(node)}: not installed here, left alone")
            continue
        mapped = catalogue.mapped(node)
        if mapped is None:
            changes.append(f"[{node['id']}] {kind}: saved values do not match the definition, left alone")
            continue
        # a choice saved empty where the node has no empty choice (an extra value from an older page) takes the default
        for index, (name, wkind, options, value) in enumerate(mapped):
            if wkind == "COMBO" and value == "" and "" not in (options.get("options") or [""]):
                node["widgets_values"][index] = catalogue.default(wkind, options)
                changes.append(f"[{node['id']}] {kind}: {name} was empty, set to its default")
        added = catalogue.widgets(kind)[len(mapped):]
        if not added:
            continue
        node["widgets_values"] = node.get("widgets_values", []) + [catalogue.default(wkind, options) for _, wkind, options in added]
        if kind == "SAMURAI_V2_IMAGE_LATENT_UPSCALE" and any(name == "mode" for name, _, _ in added):
            # a scale somebody set keeps working: the new default mode is a percentage
            names = [name for name, _, _ in catalogue.widgets(kind)]
            if abs(float(node["widgets_values"][names.index("scale")]) - 1.41) > 0.005:
                node["widgets_values"][names.index("mode")] = "scale per side"
        named = node.get("properties", {}).get("samuraiforge_v2_widget_values")
        if isinstance(named, dict):
            named.update({name: catalogue.default(wkind, options) for name, wkind, options in added})
        changes.append(f"[{node['id']}] {kind}: added {', '.join(name for name, _, _ in added)}")
    if switch:
        for node in [node for node in data["nodes"] if node.get("type") == "SAMURAI_V2_IMAGE_SAMPLING_SETTINGS"]:
            Editor(catalogue, data).set(node["id"], "second_stage", switch[0][1])
            changes.append(f"[{node['id']}] second stage switch moved here from Latent Upscale")
    if "writer_llm" in {name for name, _, _ in catalogue.widgets("SAMURAI_V2_IMAGE_PROMPT_WRITER")}:
        changes += retire_writer_model(catalogue, data)
    if fit_slots(data):
        changes.append("empty panel slots added so the page reads every value")
    changes += add_refine_nodes(catalogue, data)
    if retitle(catalogue, data):
        changes.append("nodes given their present names")
    if place_refine(data) | fit_heights(data):
        changes.append(f"{tidy(data)} nodes moved to make room for taller ones")
    if colour_refine(data) | fit_groups(data):
        changes.append("second stage colours and groups fitted")
    return changes


# ---- edits ----

class Editor:
    def __init__(self, catalogue, data):
        self.catalogue, self.data, self.names = catalogue, data, {}

    def node(self, ref):
        wanted = self.names.get(ref, ref)
        for node in self.data["nodes"]:
            if node["id"] == wanted:
                return node
        raise Refused(f"There is no node {ref!r}.")

    def widget(self, node, name):
        mapped = self.catalogue.mapped(node)
        if mapped is None:
            raise Refused(f"Node {node['id']}: its saved values do not match its definition, so none is set.")
        widgets = self.catalogue.widgets(node["type"])
        names = [widget[0] for widget in widgets]
        if name not in names:
            raise Refused(f"Node {node['id']} has no setting {name!r}.")
        index = names.index(name)
        values = node.setdefault("widgets_values", [])
        while len(values) <= index:
            values.append(self.catalogue.default(*widgets[len(values)][1:]))
        return index, widgets[index]

    def set(self, node, widget, value, replace=False, offered=True):
        node = self.node(node)
        index, (name, kind, options) = self.widget(node, widget)
        old = node["widgets_values"][index]
        if kind == "STRING" and old not in ("", options.get("default")) and not replace:
            raise Refused(f"Node {node['id']} {name} holds text of yours. Add \"replace\": true to overwrite it.")
        if offered and kind == "COMBO" and options.get("options") and value not in options["options"]:
            raise Refused(f"Node {node['id']} {name} does not offer that value.")
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if kind in ("INT", "FLOAT") and not number or kind == "BOOLEAN" and not isinstance(value, bool) or kind == "STRING" and not isinstance(value, str):
            raise Refused(f"Node {node['id']} {name} takes a {kind} value.")
        node["widgets_values"][index] = value
        # the page restores from the named copies first, so all three must agree
        for named in (node.get("widgets_values_named"), node.get("properties", {}).get("samuraiforge_v2_widget_values")):
            if isinstance(named, dict):
                named[name] = value

    def director(self, node, section, key, value):
        """One technical setting saved on a Director, the rest of what it saved left as it is."""
        node = self.node(node)
        if node.get("type") != DIRECTOR:
            raise Refused(f"Node {node['id']} is not a Director.")
        index, _ = self.widget(node, "settings")
        saved = json.loads(node["widgets_values"][index] or "{}")
        saved.setdefault(section, {})[key] = value
        self.set(node["id"], "settings", json.dumps(saved, ensure_ascii=False), replace=True)

    def mode(self, node, mode):
        self.node(node)["mode"] = MODES[mode]

    def move(self, node, pos):
        self.node(node)["pos"] = pos

    def size(self, node, size):
        self.node(node)["size"] = size

    def title(self, node, title):
        self.node(node)["title"] = title

    def add(self, type, pos, name=None, size=(400, 200), title=None):
        spec = self.catalogue.info.get(type)
        if spec is None:
            raise Refused(f"No definition for node type {type!r}.")
        number = self.data.get("last_node_id", max((node["id"] for node in self.data["nodes"]), default=0)) + 1
        self.data["last_node_id"] = number
        widgets = self.catalogue.widgets(type)
        names = {widget[0] for widget in widgets}
        sockets = [{"name": key, "type": entry[0] if isinstance(entry[0], str) else "COMBO", "link": None}
                   for key, entry in self.catalogue.inputs(type) if key not in names]
        outputs = [{"name": output, "type": kind, "links": []} for output, kind in zip(spec.get("output_name", []), spec.get("output", []))]
        node = {"id": number, "type": type, "pos": pos, "size": list(size), "flags": {}, "order": len(self.data["nodes"]), "mode": 0,
                "inputs": sockets, "outputs": outputs, "title": title or spec.get("display_name", type), "properties": {"Node name for S&R": type},
                "widgets_values": [self.catalogue.default(kind, options) for _, kind, options in widgets]}
        self.data["nodes"].append(node)
        if name:
            self.names[name] = number

    def connect(self, source, target):
        """source: [node, output name or number]; target: [node, input name]."""
        origin, destination = self.node(source[0]), self.node(target[0])
        outputs = origin.get("outputs", [])
        slot = source[1]
        if isinstance(slot, str):
            slot = next((i for i in range(len(outputs)) if socket_name(self.catalogue, origin, "outputs", i) == source[1]), None)
        if slot is None or slot >= len(outputs):
            raise Refused(f"Node {origin['id']} has no output {source[1]!r}.")
        inputs = destination.setdefault("inputs", [])
        index = next((i for i, entry in enumerate(inputs) if entry.get("name") == target[1]), None)
        if index is None:
            definition = dict(self.catalogue.inputs(destination["type"]))
            if target[1] not in definition:
                raise Refused(f"Node {destination['id']} has no input {target[1]!r}.")
            kind = definition[target[1]][0]
            kind = kind if isinstance(kind, str) else "COMBO"
            inputs.append({"name": target[1], "type": kind, "widget": {"name": target[1]}, "link": None})
            index = len(inputs) - 1
        self.unlink(destination, index)
        number = self.data.get("last_link_id", max((link[0] for link in self.data.get("links", [])), default=0)) + 1
        self.data["last_link_id"] = number
        self.data.setdefault("links", []).append([number, origin["id"], slot, destination["id"], index, outputs[slot]["type"]])
        outputs[slot]["links"] = (outputs[slot].get("links") or []) + [number]
        inputs[index]["link"] = number

    def unlink(self, node, index):
        number = node["inputs"][index].get("link")
        if number is None:
            return
        node["inputs"][index]["link"] = None
        self.data["links"] = [link for link in self.data["links"] if link[0] != number]
        for other in self.data["nodes"]:
            for output in other.get("outputs", []):
                if output.get("links") and number in output["links"]:
                    output["links"].remove(number)

    def disconnect(self, node, input):
        node = self.node(node)
        index = next((i for i, entry in enumerate(node.get("inputs", [])) if entry.get("name") == input), None)
        if index is None:
            raise Refused(f"Node {node['id']} has no input {input!r}.")
        self.unlink(node, index)

    def remove(self, node):
        node = self.node(node)
        for index in range(len(node.get("inputs", []))):
            self.unlink(node, index)
        for link in [link for link in self.data.get("links", []) if link[1] == node["id"]]:
            self.unlink(self.node(link[3]), link[4])
        self.data["nodes"].remove(node)

    def run(self, plan):
        for step, operation in enumerate(plan, 1):
            arguments = dict(operation)
            name = arguments.pop("op", None)
            if name not in ("set", "director", "mode", "move", "size", "title", "add", "connect", "disconnect", "remove"):
                raise Refused(f"Step {step}: unknown op.")
            if name == "add" and "as" in arguments:
                arguments["name"] = arguments.pop("as")
            if name == "connect":
                arguments = {"source": arguments["from"], "target": arguments["to"]}
            getattr(self, name)(**arguments)


# ---- layout ----

# the one order of an image pipe line: each stage only decides what it can already see on the pipe.
# Model (family, edit job) > LoRAs > the pictures > Format (the frame; "closest to input" fits picture A) > the text > sampling
PIPE_ORDER = ["SAMURAI_V2_IMAGE_MODEL", "SAMURAI_V2_MUSIC_MODEL", "SAMURAI_V2_LORA_STACK", "SAMURAI_V2_IMAGE_REFERENCES", "SAMURAI_V2_IMAGE_CHARACTER", "SAMURAI_V2_IMAGE_FORMAT",
              "SAMURAI_V2_PROMPT_WRITER_REFERENCE", "SAMURAI_V2_IMAGE_PROMPT", "SAMURAI_V2_IMAGE_PROMPT_WRITER", "SAMURAI_V2_PROMPT_INSPECT",
              "SAMURAI_V2_IMAGE_SAMPLING_SETTINGS", "SAMURAI_V2_KREA_EDIT_PREPARE", "SAMURAI_V2_IMAGE_ENCODE", "SAMURAI_V2_IMAGE_SAMPLE",
              "SAMURAI_V2_IMAGE_LATENT_UPSCALE", "SAMURAI_V2_IMAGE_REFINE", "SAMURAI_V2_IMAGE_DECODE", "SAMURAI_V2_IMAGE_SAVE",
              "SAMURAI_V2_MUSIC_ACE_FLASH_DIRECTOR", "SAMURAI_V2_MUSIC_ACE_STEP_DIRECTOR", "SAMURAI_V2_MUSIC_HEARTMULA_DIRECTOR", "SAMURAI_V2_MUSIC_MINIMAX_MUSIC_DIRECTOR",
              "SAMURAI_V2_MUSIC_YUE2_DIRECTOR", "SAMURAI_V2_MUSIC_SAVE", "SAMURAI_V2_PREVIEW", "SAMURAI_V2_PRESETS", "SAMURAI_V2_RUN_INSPECT"]


def saved_value(node, name):
    """A setting as saved by name, without the definition (for settings a node no longer has)."""
    for named in (node.get("widgets_values_named"), node.get("properties", {}).get("samuraiforge_v2_widget_values")):
        if isinstance(named, dict) and name in named:
            return named[name]
    return None


def pipe_line(data):
    """Every node joined to the longest pipe line through pipe links, side branches included: (nodes in line order, forked)."""
    links = {link[0]: link for link in data.get("links", [])}
    nodes = {node["id"]: node for node in data["nodes"]}
    parent, children = {}, {}
    for node in data["nodes"]:
        for entry in node.get("inputs") or []:
            if entry.get("name") == "pipe" and entry.get("link") in links:
                parent[node["id"]] = links[entry["link"]][1]
                children.setdefault(links[entry["link"]][1], []).append(node["id"])
    best = []
    for start in nodes:
        line, current = [], start
        while current is not None and current not in line:
            line.append(current)
            current = parent.get(current)
        best = max(best, line, key=len)
    best.reverse()
    joined, stack = list(best), list(best)
    while stack:
        for other in children.get(stack.pop(), []):
            if other not in joined:
                joined.append(other)
                stack.append(other)
    return [nodes[key] for key in joined], any(len(kids) > 1 for kids in children.values())


def put_in_order(catalogue, data):
    """Edit job onto the Model, fit reference onto Format, and the pipe line in PIPE_ORDER."""
    editor, notes = Editor(catalogue, data), []
    line, forked = pipe_line(data)
    kinds = {node["type"]: node for node in line}
    model, prompt, fmt = (kinds.get(f"SAMURAI_V2_IMAGE_{name}") for name in ("MODEL", "PROMPT", "FORMAT"))
    if model and saved_value(model, "edit_model"):
        job = saved_value(prompt, "edit_mode") if prompt else None
        if job and job != saved_value(model, "edit_mode"):
            editor.set(model["id"], "edit_mode", job)
            notes.append(f"Edit job {job!r} now set on the Load Image Model node.")
        if fmt and (saved_value(prompt, "edit_frame") if prompt else None) != "custom size" and saved_value(model, "edit_frame") != "custom size":
            editor.set(fmt["id"], "sizing", "megapixels")
            editor.set(fmt["id"], "aspect", "closest to input")
            notes.append("Format fits the reference (closest to input).")
    unknown = [node["type"] for node in line if node["type"] not in PIPE_ORDER]
    if unknown:
        raise Refused(f"The pipe line holds nodes without a place in the order: {', '.join(sorted(set(unknown)))}.")
    wanted = sorted(line, key=lambda node: PIPE_ORDER.index(node["type"]))
    if not forked and [node["id"] for node in wanted] == [node["id"] for node in line]:
        return notes + ["The pipe line was already in order."]
    slots = [list(node["pos"]) for node in line]
    for node in line[1:]:
        editor.disconnect(node["id"], "pipe")
    for before, after in zip(wanted, wanted[1:]):
        slot = next(index for index, entry in enumerate(before["outputs"]) if entry.get("type") == "SAMURAI_V2_PIPE")
        editor.connect([before["id"], slot], [after["id"], "pipe"])
    # each node takes the place on the canvas of the one that stood at its position in the line
    for node, slot in zip(wanted, slots):
        node["pos"] = slot
    notes.append("Pipe line: " + " > ".join(node["type"].replace("SAMURAI_V2_", "") for node in wanted))
    return notes


def box(node):
    pos, size = (list(node[key].values()) if isinstance(node[key], dict) else node[key] for key in ("pos", "size"))
    height = 0 if node.get("flags", {}).get("collapsed") else size[1]
    return [pos[0], pos[1] - TITLE_HEIGHT, pos[0] + size[0], pos[1] + height]


def members(group, nodes):
    left, top, width, height = group["bounding"]
    result = []
    for node in nodes:
        x0, y0, x1, y1 = box(node)
        if left <= (x0 + x1) / 2 <= left + width and top <= (y0 + y1) / 2 <= top + height:
            result.append(node)
    return result


def tidy(data):
    """Keeps your arrangement: a node covering another moves down just far enough, then groups stretch around their nodes."""
    grouped = [(group, members(group, data["nodes"])) for group in data.get("groups", [])]
    placed, moved = [], 0
    for node in sorted(data["nodes"], key=lambda node: (box(node)[1], box(node)[0])):
        shifted = False
        while True:
            x0, y0, x1, y1 = box(node)
            covered = [other for other in placed if x0 < other[2] and other[0] < x1 and y0 < other[3] + GAP and other[1] < y1 + GAP
                       and not (y0 >= other[3] or y1 <= other[1])]
            if not covered:
                break
            x, y = box(node)[0], max(other[3] for other in covered) + GAP + TITLE_HEIGHT
            node["pos"] = [x, y]
            shifted = True
        moved += shifted
        placed.append(box(node))
    for group, nodes in grouped:
        if nodes:
            boxes = [box(node) for node in nodes]
            left, top, width, height = group["bounding"]
            right = max(left + width, max(b[2] for b in boxes) + GAP)
            bottom = max(top + height, max(b[3] for b in boxes) + GAP)
            left, top = min(left, min(b[0] for b in boxes) - GAP), min(top, min(b[1] for b in boxes) - 2 * GAP)
            group["bounding"] = [left, top, right - left, bottom - top]
    return moved


def widen(data, kind, width):
    """Makes every node of a type at least `width` wide; whatever lies to its right, groups included, moves over by the same amount."""
    done = 0
    for node in [node for node in data["nodes"] if node.get("type") == kind]:
        size = node["size"]
        wide = size[0] if not isinstance(size, dict) else size["0"]
        if wide >= width:
            continue
        pos = node["pos"] if not isinstance(node["pos"], dict) else list(node["pos"].values())
        old_right, delta = pos[0] + wide, width - wide
        node["size"] = [width, size[1]] if not isinstance(size, dict) else {"0": width, "1": size["1"]}
        for other in data["nodes"]:
            where = other["pos"]
            if other is not node and not isinstance(where, dict) and where[0] >= old_right - 10:
                other["pos"] = [where[0] + delta, where[1]]
        for group in data.get("groups", []):
            left, top, span, height = group["bounding"]
            if left >= old_right - 10:
                group["bounding"] = [left + delta, top, span, height]
            elif left <= pos[0] and left + span >= old_right - 10:
                group["bounding"] = [left, top, span + delta, height]
        done += 1
    return done


# ---- the Video Director ----

DIRECTOR = "SAMURAI_V2_H3_DIRECTOR"
# multipart node -> the section of the Director's settings its values go to; None carries nothing there
MERGED = {"H3_FORMAT": "format", "H3_REFERENCES": "references", "REFERENCES_MANAGER": None, "H3_PROMPT": None, "H3_PROMPT_WRITER": "writer",
          "PROMPT_INSPECT": None, "H3_SAMPLING_SETTINGS": "sampling", "H3_UPSCALE_SETTINGS": "upscale", "H3_PARTS": "parts",
          "H3_CONTINUITY": "continuity", "H3_SEQUENCE": "run", "PERFORMANCE": "performance", "H3_SPEEDUP": "speedup"}
WRITER_SETTINGS = ("writer_llm", "llm_quantization", "llm_context_size", "llm_local_path", "llm_mmproj_path", "writer_preset", "style_prefix",
                   "max_tokens", "creativity", "thinking", "checks", "retries",
                   "length_words", "thinking_tokens")
# wires into a merged node that the Director has a socket for
DIRECTOR_SOCKETS = {("H3_REFERENCES", "first_frame"): "first_frame", ("H3_REFERENCES", "last_frame"): "last_frame",
                    ("H3_REFERENCES", "reference_video"): "source_video", ("H3_REFERENCES", "reference_audio"): "source_audio",
                    ("H3_SEQUENCE", "resume"): "resume", ("H3_PROMPT_WRITER", "writer_model"): "writer_model",
                    ("H3_SEQUENCE", "writer_model"): "writer_model"}
DIRECTOR_GROUPS = (("01 Models & LoRAs", "#2a4a6b"), ("02 Director", "#27564f"), ("07 First Pass & Finishing", "#5a2f6b"),
                   ("09 Save & Inspect", "#2f5a6b"))


def short(node):
    return str(node.get("type")).removeprefix("SAMURAI_V2_")


def merge_director(catalogue, data):
    """Replaces the nodes of a multipart chain with one Director holding their values, wired and arranged in their place."""
    if DIRECTOR not in catalogue.info:
        raise Refused("This ComfyUI has no Video Director. Restart it after updating the pack.")
    editor = Editor(catalogue, data)
    ends = [node for node in data["nodes"] if node.get("type") == "SAMURAI_V2_H3_SEQUENCE"]
    if len(ends) != 1:
        raise Refused("This needs a workflow with exactly one H3 Sequence node.")

    def feed(node, name):
        """The link into a node's input, or None."""
        number = next((entry.get("link") for entry in node.get("inputs", []) if entry.get("name") == name), None)
        return next((link for link in data["links"] if link[0] == number), None) if number is not None else None

    chain = [ends[0]]
    while (link := feed(chain[0], "pipe")) is not None:
        chain.insert(0, editor.node(link[1]))
    merged = {short(node): node for node in chain if short(node) in MERGED}
    if "H3_PARTS" not in merged or len(merged) != sum(short(node) in MERGED for node in chain):
        raise Refused("The chain needs one H3 Parts node and no stage twice.")
    gone = {node["id"] for node in merged.values()}
    values = {}
    for kind, node in merged.items():
        mapped = catalogue.mapped(node)
        if mapped is None:
            raise Refused(f"Node {node['id']}: its saved values do not match its definition. Run `upgrade` first.")
        values[kind] = {name: value for name, _, _, value in mapped}

    wires = {}
    for kind, node in merged.items():
        for entry in node.get("inputs", []):
            link = feed(node, entry.get("name"))
            if link is None or entry.get("name") == "pipe" or link[1] in gone:
                continue
            target = DIRECTOR_SOCKETS.get((kind, entry.get("name")))
            if target is None:
                raise Refused(f"Node {node['id']} has a wire the Director has no input for.")
            wires[target] = link[1:3]
    outward = []
    for link in data["links"]:
        if link[1] not in gone or link[3] in gone:
            continue
        if link[1] == ends[0]["id"]:
            outward.append((link[2], link[3], editor.node(link[3])["inputs"][link[4]]["name"]))
        elif editor.node(link[3]) not in chain:
            raise Refused(f"Node {link[3]} reads from a node the Director replaces.")

    def active(kind):
        return kind in merged and merged[kind].get("mode", 0) == 0

    settings = {}
    for kind, section in MERGED.items():
        if section is None or kind not in merged or kind in ("PERFORMANCE", "H3_SPEEDUP") and not active(kind):
            continue
        wanted = WRITER_SETTINGS if section == "writer" else ("seed_policy",) if section == "parts" else None
        settings[section] = {name: value for name, value in values[kind].items()
                             if name not in ("seed", "control_after_generate", "parts_json", "story") and (wanted is None or name in wanted)}
    if "H3_UPSCALE_SETTINGS" in merged and not active("H3_UPSCALE_SETTINGS"):
        settings["upscale"]["enabled"] = False

    prompt = values.get("H3_PROMPT", {})
    source = prompt.get("source", "raw")
    notes = {name: prompt[name] for name in ("negative", "soundscape", "music", "negative_goes_to") if name in prompt}
    parts_json = values["H3_PARTS"]["parts_json"]
    parts = json.loads(parts_json)
    empty = [part for part in parts if not str(part.get("text") or "").strip()]
    wired_text = "H3_PROMPT" in merged and feed(merged["H3_PROMPT"], "text_in") is not None
    # an empty part used the Prompt node's text; it gets that text on its own card
    if empty and (source in ("action", "advanced") or wired_text):
        raise Refused("Some parts are empty and take their text from the Prompt node's action, additions or wire. Write those parts first.")
    if empty and str(prompt.get("text") or "").strip():
        for part in empty:
            part["text"] = prompt["text"]
        parts_json = json.dumps(parts, ensure_ascii=False)

    sampling = values.get("H3_SAMPLING_SETTINGS", {})
    board = values.get("REFERENCES_MANAGER", {}) if active("REFERENCES_MANAGER") else {}
    editor.add(DIRECTOR, [0, 0], name="director", size=DIRECTOR_SIZE)
    director = editor.node("director")
    director["properties"]["samuraiforge_role"] = "director"
    director["color"], director["bgcolor"] = "#2a6b5f", "#1b403a"
    for name, value in (("seed", sampling.get("seed", 0)), ("control_after_generate", sampling.get("control_after_generate", "randomize")),
                        ("parts_json", parts_json), ("story", values["H3_PARTS"].get("story", "")),
                        ("settings", json.dumps(settings, ensure_ascii=False)), ("notes", json.dumps(notes, ensure_ascii=False)),
                        ("items", board.get("items") or "[]"), ("sam3_checkpoint", board.get("sam3_checkpoint") or "auto")):
        editor.set("director", name, value, replace=True, offered=False)

    kept = [node for node in chain if node["id"] not in gone]
    for node in kept:
        if feed(node, "pipe") is not None:
            editor.disconnect(node["id"], "pipe")

    def pipe_of(node):
        return [node["id"], next(i for i, output in enumerate(node["outputs"]) if output["type"] == "SAMURAI_V2_PIPE")]

    for before, node in zip(kept, [*kept[1:], director]):
        editor.connect(pipe_of(before), [node["id"], "pipe"])
    for target, origin in wires.items():
        editor.connect(origin, [director["id"], target])
    for slot, node, name in outward:
        editor.connect([director["id"], slot], [node, name])
    for number in gone:
        editor.remove(number)
    arrange_director(data, director)
    fit_slots(data)
    for order, node in enumerate(sorted(data["nodes"], key=lambda node: node.get("order", 0))):
        node["order"] = order
    return [f"{len(gone)} nodes merged into the Director [{director['id']}]"]


DIRECTOR_SIZE = (1720, 1120)


def arrange_director(data, director):
    """Models on the left, the Director in the middle, previews, saving and inspection on the right."""
    after, pending = set(), [director["id"]]
    while pending:
        current = pending.pop()
        for link in data["links"]:
            if link[1] == current and link[3] not in after:
                after.add(link[3])
                pending.append(link[3])
    for node in data["nodes"]:
        for key in ("pos", "size"):
            if isinstance(node[key], dict):
                node[key] = list(node[key].values())
    guide = [node for node in data["nodes"] if node.get("properties", {}).get("samuraiforge_guide")]
    notes = [node for node in data["nodes"] if node.get("type") in ("Note", "MarkdownNote") and node not in guide]
    others = [node for node in data["nodes"] if node is not director and node not in notes and node not in guide]
    inputs = [node for node in others if node["id"] not in after]
    order = ("FIRST_PASS_PREVIEW", "FRAME_INTERPOLATE", "VIDEO_CLEANUP", "PREVIEW_SAVE", "PRESETS", "RUN_INSPECT", "")
    finishing = {kind: [] for kind in order}
    for node in others:
        if node["id"] in after:
            finishing[next(kind for kind in order if short(node).endswith(kind))].append(node)

    top = 2 * TITLE_HEIGHT + 16
    groups = [[], [director], [], []]

    def stack(nodes, x, y, width=None):
        for node in nodes:
            if width:
                node["size"] = [width, node["size"][1]]
            node["pos"] = [x, y]
            y += node["size"][1] + GAP + TITLE_HEIGHT
        return y

    # the model and the small stages side by side, anything wide (the LoRA stack) under them
    narrow = sorted((node for node in inputs if node["size"][0] < 600), key=lambda node: not short(node).endswith("MODEL"))
    wide = [node for node in inputs if node["size"][0] >= 600]
    left, x, below = 16, 16, top
    for column in (narrow[:1], narrow[1:]):
        if column:
            below = max(below, stack(column, x, top))
            x += max(node["size"][0] for node in column) + GAP
    below = stack(wide, left, below)
    groups[0] = inputs
    column_a = max([x - GAP, *[left + node["size"][0] for node in wide], 400]) + 16
    director["pos"], director["size"] = [column_a + GAP + 16, top], list(DIRECTOR_SIZE)
    x = director["pos"][0] + DIRECTOR_SIZE[0] + GAP + 32
    for number, (kinds, width) in enumerate(((order[:3], 620), (order[3:4], 760), (order[4:], 440))):
        nodes = [node for kind in kinds for node in finishing[kind]]
        if not nodes:
            continue
        stack(nodes, x, top, width)
        groups[2 if number == 0 else 3] += nodes
        x += width + (GAP + 32 if number == 0 else GAP)
    bottom = max(box(node)[3] for node in [director, *others])
    stack(notes, 16, bottom + GAP + 2 * TITLE_HEIGHT)
    data["groups"] = []
    for (title, colour), nodes in zip(DIRECTOR_GROUPS, groups):
        if nodes:
            boxes = [box(node) for node in nodes]
            x0, y0 = min(b[0] for b in boxes) - 16, min(b[1] for b in boxes) - 46
            data["groups"].append({"title": title, "bounding": [x0, y0, max(b[2] for b in boxes) + 16 - x0, max(b[3] for b in boxes) + 16 - y0],
                                   "color": colour, "font_size": 24, "flags": {}})


# ---- the how-to notes ----

GUIDES = PACK / "presets" / "workflow_guides.md"
GUIDE_WIDTH, GUIDE_LEAST, GUIDE_LEFT = 900, 450, 560
GUIDE_CHARS = .165   # characters per pixel of a note


def guide_height(text, width):
    """How tall a note this wide has to be to show this Markdown without scrolling, at ComfyUI's default text size."""
    chars = int(width * GUIDE_CHARS)
    height, previous = 34, None
    # a link shows its text only
    for line in filter(None, (re.sub(r"\]\([^)]*\)", "]", line) for line in text.splitlines())):
        kind = "title" if line.startswith("# ") else "heading" if line.startswith("## ") else "row" if line.startswith("|") else \
               "item" if re.match(r"(-|\d+\.) ", line) else "text"
        if kind == "row" and not line.strip("|-: "):
            continue
        if previous and not (kind == previous and kind in ("row", "item")):
            height += 13 if previous == "title" else 10
        height += {"title": 24, "heading": 19}.get(kind) or math.ceil(len(line) / chars) * 12 + {"row": 11, "item": 1}.get(kind, 0)
        previous = kind
    return height


def guide_parts(catalogue, data):
    """The notes a workflow gets, told from its node types, family and job: [(the nodes a note stands above, its title, its sections of the guide file)].
    The first one, without nodes, stands left of everything."""
    kinds = {str(node.get("type")).removeprefix("SAMURAI_V2_") for node in data["nodes"] if str(node.get("type")).startswith("SAMURAI_V2_")}

    def setting(kind, name):
        for node in data["nodes"]:
            if node.get("type") == f"SAMURAI_V2_{kind}":
                return next((value for key, _, _, value in catalogue.mapped(node) or [] if key == name), None)

    if any(kind.startswith("H3_") for kind in kinds):
        return [((), "Start here", ["start_h3"]), (("H3_MODEL",), "Models", ["model_h3"]), (("H3_DIRECTOR",), "Director", ["director_h3"]),
                (("VIDEO_CLEANUP", "FRAME_INTERPOLATE", "H3_PREVIEW_SAVE"), "Finish and save", ["finish_h3"]), (("PREVIEW",), "Watch", ["watch_h3"])]
    if "MUSIC_MODEL" in kinds:
        song = next((kind for kind in kinds if kind.startswith("MUSIC_") and kind.endswith("_DIRECTOR")), "")
        return [((), "Start here", ["start_song"]), (("MUSIC_MODEL",), "Model", ["model_song"]),
                ((song,), "Song", ["direct_song", song.removeprefix("MUSIC_").removesuffix("_DIRECTOR").lower()]), (("MUSIC_SAVE",), "Listen and keep", ["save_song"])]
    if "IMAGE_MODEL" not in kinds:
        raise Refused("This is not a Samurai Forge generation workflow.")
    family = setting("IMAGE_MODEL", "family")
    job = "t2i" if not setting("IMAGE_MODEL", "edit_model") else "character" if "IMAGE_CHARACTER" in kinds or setting("IMAGE_MODEL", "edit_mode") == "person into scene" else "edit"
    task = {"krea2": "krea", "anima": "anima", "moss_image": "moss", "minimax_image": "minimax"}.get(family) + f"_{job}"
    pictures = [f"size_{family}"] if job == "t2i" else [f"pictures_{task}", f"size{'edit' if job == 'edit' else 'char'}_{family}"]
    return [((), "Start here", [f"start_{task}"]),
            (("IMAGE_MODEL",), "Model", [f"model_{family}", *([f"editlora_{family}"] if job != "t2i" else []), "loras"]),
            (("IMAGE_REFERENCES", "IMAGE_CHARACTER", "IMAGE_FORMAT"), "Pictures and size" if job != "t2i" else "Size", pictures),
            (("IMAGE_PROMPT",), "Prompt", [f"prompt_{task}", "writer"]),
            (("IMAGE_SAMPLING_SETTINGS",), "Settings", [f"render_{family}"]),
            (("IMAGE_SAVE",), "Results", ["output"])]


def add_guide(catalogue, data):
    """A note above each part of the workflow, and a short one on the left. Only the notes this tool made are rewritten; notes of yours are not touched."""
    parts = re.split(r"^=== (\w+)\n", GUIDES.read_text(encoding="utf-8"), flags=re.M)
    sections = dict(zip(parts[1::2], parts[2::2]))
    old = [node for node in data["nodes"] if node.get("properties", {}).get("samuraiforge_guide")]
    data["nodes"] = [node for node in data["nodes"] if node not in old]
    groups = [[x, y, x + width, y + height] for x, y, width, height in (group["bounding"] for group in data.get("groups", []))]
    boxes = [box(node) for node in data["nodes"]] + groups
    ids = sorted(node["id"] for node in old)
    for anchors, title, keys in guide_parts(catalogue, data):
        text = "\n\n".join(sections[key].strip() for key in keys)
        if anchors:
            node = next((node for kind in anchors for node in data["nodes"] if node.get("type") == f"SAMURAI_V2_{kind}"), None)
            if node is None:
                continue
            own = box(node)
            around = next((group for group in groups if group[0] <= own[0] < group[2] and group[1] <= own[1] < group[3]), own)
            width = min(max(around[2] - around[0] - (60 if around is not own else 0), GUIDE_LEAST), GUIDE_WIDTH)
            height, left = guide_height(text, width), own[0]
            bottom = around[1] - GAP
            # something of yours stands there: above it
            while hit := [b for b in boxes if b[0] < left + width and b[2] > left and b[1] < bottom and b[3] > bottom - height - TITLE_HEIGHT]:
                bottom = min(b[1] for b in hit) - GAP
            pos = [left, bottom - height]
        else:
            width = GUIDE_LEFT
            height = guide_height(text, width)
            pos = [min(b[0] for b in boxes) - width - 2 * GAP, min(b[1] for b in boxes) + TITLE_HEIGHT]
        if not ids:
            data["last_node_id"] = max(data.get("last_node_id", 0), *(node["id"] for node in data["nodes"])) + 1
            ids = [data["last_node_id"]]
        # the page takes the named copy over the list
        data["nodes"].append({"id": ids.pop(0), "type": "MarkdownNote", "pos": pos, "size": [width, height], "flags": {}, "order": len(data["nodes"]), "mode": 0,
                              "inputs": [], "outputs": [], "title": title, "properties": {"samuraiforge_guide": True},
                              "widgets_values": [text], "widgets_values_named": {"text": text}, "color": "#432", "bgcolor": "#653"})
        boxes.append(box(data["nodes"][-1]))


def keyed(data):
    """Nodes by what they are for: the Samurai Forge role when saved, else the type and its place among that type."""
    seen, result = Counter(), {}
    for node in sorted(data["nodes"], key=lambda node: node["id"]):
        role = node.get("properties", {}).get("samuraiforge_role")
        seen[node["type"]] += 1
        result[(node["type"], role or seen[node["type"]])] = node
    return result


def copy_layout(target, like):
    source = keyed(like)
    matched = 0
    for key, node in keyed(target).items():
        other = source.get(key)
        if other is None:
            same = [candidate for candidate in source.values() if candidate["type"] == node["type"]]
            if len(same) != 1 or sum(candidate["type"] == node["type"] for candidate in target["nodes"]) != 1:
                continue
            other = same[0]
        node["pos"], node["size"] = copy.deepcopy(other["pos"]), copy.deepcopy(other["size"])
        matched += 1
    if matched == len(target["nodes"]):
        target["groups"] = [dict(group, title=group.get("title", "Group")) for group in copy.deepcopy(like.get("groups", []))]
    return matched


# ---- repair ----

def socket_shape(catalogue, kind):
    """The inputs and outputs a node draws, in order: [(name, type)]."""
    def stype(entry):
        first = entry[0]
        return "COMBO" if isinstance(first, list) else str(first)
    ins = [(name, stype(entry)) for name, entry in catalogue.inputs(kind)]
    spec = catalogue.info.get(kind, {})
    outs = list(spec.get("output") or [])
    names = list(spec.get("output_name") or outs)
    return ins, [(str(name), str(outs[i]) if i < len(outs) else "") for i, name in enumerate(names)]


def fits(link_type, socket_type):
    return link_type in ("", "*") or socket_type in ("", "*") or link_type == socket_type


def repaired_values(catalogue, node, notes):
    """widgets_values as the node's own definition orders them, every value taken by name."""
    widgets = catalogue.widgets(node.get("type"))
    named = node.get("widgets_values_named")
    values = dict(named) if isinstance(named, dict) else {}
    pos = node.get("widgets_values") or []
    if not isinstance(pos, list):
        return node.get("widgets_values")
    # the control-after-generate choice is saved but not named; it sat right after the seed
    old = list(values)
    for anchor in ("seed", "noise_seed"):
        if anchor in old:
            old.insert(old.index(anchor) + 1, "control_after_generate")
            break
    if len(old) == len(pos):
        was = dict(zip(old, pos))
        slipped = [name for name in values if name in was and json.dumps(was[name], sort_keys=True) != json.dumps(values[name], sort_keys=True)]
        if slipped:
            notes.append(f"{node.get('type')} #{node['id']}: named and saved values disagree on {', '.join(slipped[:4])}; the named ones won")
        for name, value in was.items():
            values.setdefault(name, value)
    elif named is not None and pos:
        notes.append(f"{node.get('type')} #{node['id']}: {len(pos)} saved values for {len(old)} known widgets; taken by name only")
    return [values.get(name, catalogue.default(kind, options)) for name, kind, options in widgets]


def repair(catalogue, data):
    """Put sockets, links and widget values back where the node's own definition says they belong.

    Link ends are found by socket name and type, never by their place in the file, because a reordered
    array silently moves every link to its neighbour. What cannot be settled is reported, not guessed."""
    notes = []
    shape = {node["id"]: socket_shape(catalogue, node.get("type")) for node in data["nodes"] if node.get("type") in catalogue.info}
    for node in data["nodes"]:
        if node.get("type") not in catalogue.info:
            notes.append(f"#{node['id']} {node_type(node)}: no definition here, left as it is")
    claims = {}
    for node in data["nodes"]:
        for entry in node.get("inputs") or []:
            if entry.get("link") is not None:
                claims.setdefault(entry["link"], []).append((node["id"], str(entry.get("name"))))

    fixed, gone = {}, []
    for link in list(data.get("links") or []):
        lid, onode, oslot, tnode, tslot, ltype = link[:6]
        tins, _ = shape.get(tnode, ([], []))
        _, outs = shape.get(onode, ([], []))
        candidates = [name for name, t in tins if fits(ltype, t)]
        claimed = [name for nid, name in claims.get(lid, []) if nid == tnode]
        target = next((name for name in claimed if name in candidates), None)
        if target is None and len(candidates) == 1:
            target = candidates[0]
        if target is None:
            guess = outs[oslot][0] if oslot < len(outs) else None
            target = next((name for name in candidates if name == guess), None)
        if target is None:
            taken = {name for other, _, _, node_id, name, _ in fixed.values() if node_id == tnode}
            target = next((name for name in candidates if name not in taken), None)
        origin = outs[oslot][0] if oslot < len(outs) and fits(ltype, outs[oslot][1]) else None
        if origin is None:
            same = [name for name, t in outs if fits(ltype, t)]
            origin = target if target in same else (same[0] if len(same) == 1 else None)
        if target is None or origin is None:
            gone.append(f"link {lid} (a {ltype} line) had no certain socket to land on and was dropped")
            continue
        fixed[lid] = (onode, origin, tnode, target, ltype)

    for node in data["nodes"]:
        ins, outs = shape.get(node["id"], (None, None))
        if ins is None:
            continue
        to_input = {}
        to_output = {}
        for lid, (onode, origin, tnode, target, ltype) in fixed.items():
            if tnode == node["id"]:
                to_input[target] = lid
            if onode == node["id"]:
                to_output.setdefault(origin, []).append(lid)
        node["inputs"] = [{"name": name, "type": kind, "link": to_input.get(name)} for name, kind in ins]
        node["outputs"] = [{"name": name, "type": kind, "links": to_output.get(name, [])} for name, kind in outs]
        node["widgets_values"] = repaired_values(catalogue, node, notes)
        # the page loads the named copies first: they must hold the same settings, and no retired ones
        names = [name for name, _, _ in catalogue.widgets(node.get("type"))]
        for key in ("widgets_values_named",):
            if isinstance(node.get(key), dict):
                node[key] = {name: value for name, value in zip(names, node["widgets_values"]) if name != "control_after_generate"}
        snapshot = node.get("properties", {}).get("samuraiforge_v2_widget_values")
        if isinstance(snapshot, dict):
            node["properties"]["samuraiforge_v2_widget_values"] = {**{name: value for name, value in snapshot.items() if name in names or name == "control_after_generate"},
                                                                  **dict(zip(names, node["widgets_values"]))}

    data["links"] = [[lid, onode, dict((name, i) for i, (name, _) in enumerate(shape[onode][1]))[origin],
                      tnode, dict((name, i) for i, (name, _) in enumerate(shape[tnode][0]))[target], ltype]
                     for lid, (onode, origin, tnode, target, ltype) in sorted(fixed.items())]
    return notes + gone


def adopt(catalogue, template, data):
    """The template's nodes, links, groups and layout, holding the user's own settings: every node takes the values
    (and bypass state) of the user's node of the same type, the n-th of a type matched to the n-th. Values are moved,
    never read out. Returns the types of user nodes the template has no place for."""
    result = copy.deepcopy(template)
    result["id"] = data.get("id", result.get("id"))
    mine = {}
    for node in sorted(data["nodes"], key=lambda node: node["id"]):
        mine.setdefault(node.get("type"), []).append(node)
    for node in sorted(result["nodes"], key=lambda node: node["id"]):
        if node.get("type") == "MarkdownNote" or not mine.get(node.get("type")):
            continue
        own = mine[node["type"]].pop(0)
        node["mode"] = own.get("mode", 0)
        if node["type"] not in catalogue.info:
            node["widgets_values"] = copy.deepcopy(own.get("widgets_values"))
            continue
        named = own.get("widgets_values_named") if isinstance(own.get("widgets_values_named"), dict) else {}
        mapped = {name: value for name, _, _, value in catalogue.mapped(own) or []}
        widgets = catalogue.widgets(node["type"])
        values = repaired_values(catalogue, node, [])
        for index, (name, _, _) in enumerate(widgets):
            if name in named:
                values[index] = copy.deepcopy(named[name])
            elif name in mapped:
                values[index] = copy.deepcopy(mapped[name])
        # panels a node draws on the page save their state after the defined values
        tail = own.get("widgets_values", [])[len(widgets):] if isinstance(own.get("widgets_values"), list) else []
        node["widgets_values"] = values + copy.deepcopy(tail)
        names = [name for name, _, _ in widgets]
        node["widgets_values_named"] = {name: value for name, value in zip(names, values) if name != "control_after_generate"}
        node["properties"] = {**node.get("properties", {}), **{key: copy.deepcopy(value) for key, value in own.get("properties", {}).items() if key != "Node name for S&R"},
                              "samuraiforge_v2_widget_values": dict(zip(names, values))}
    dropped = sorted({node_type(node) for nodes in mine.values() for node in nodes if node.get("type") != "MarkdownNote"})
    data.clear()
    data.update(result)
    return dropped


def load_catalogue(args):
    if args.object_info:
        return Catalogue(read(args.object_info))
    try:
        with urllib.request.urlopen(args.server.rstrip("/") + "/object_info", timeout=60) as response:
            return Catalogue(json.load(response))
    except OSError:
        raise Refused(f"ComfyUI did not answer at {args.server}. Start it, or pass --server or --object-info.") from None


def run(args):
    if args.command in ("list", "find"):
        return listing(args, args.ref or "")
    if not args.ref:
        raise Refused("Give a workflow id.")
    path = locate(args, args.ref)
    if args.command == "restore":
        backups = sorted(backup_folder(args).glob(f"{workflow_id(path)}-*.json"))
        if not backups:
            raise Refused("There is no backup of that workflow.")
        os.replace(backups[-1], path)
        return print("Restored the last backup.")
    data = checked(read(path))
    if args.command == "layout":
        if not args.like:
            raise Refused("layout needs --like ID.")
        print(f"Placed {copy_layout(data, checked(read(locate(args, args.like))))} of {len(data['nodes'])} nodes.")
    elif args.command == "tidy":
        print(f"Grew {fit_heights(data)} nodes to the height their settings need.")
        print(f"Moved {tidy(data)} nodes.")
    elif args.command == "slots":
        fixed = fit_slots(data)
        print(f"Fixed {fixed} nodes.")
        if not fixed:
            return
    elif args.command == "widen":
        changed = widen(data, args.type, args.width)
        print(f"Widened {changed} nodes.")
        if not changed:
            return
    else:
        catalogue = load_catalogue(args)
        if args.command == "show":
            return show(catalogue, data)
        if args.command == "repair":
            print("\n".join(repair(catalogue, data)) or "Sockets, links and values already agree with the definitions.")
        elif args.command == "guide":
            add_guide(catalogue, data)
            print("How-to notes written.")
        elif args.command == "sync":
            if not args.like:
                raise Refused("sync needs --like TEMPLATE.json.")
            dropped = adopt(catalogue, checked(read(locate(args, args.like))), data)
            print("Rebuilt from the template, with your settings." + (f" Not in the template, so left out: {', '.join(dropped)}." if dropped else ""))
        elif args.command == "order":
            print("\n".join(put_in_order(catalogue, data)))
        elif args.command == "director":
            print("\n".join(merge_director(catalogue, data)))
            add_guide(catalogue, data)
        elif args.command == "upgrade":
            changes = upgrade(catalogue, data)
            print("\n".join(changes) or "Nothing to upgrade.")
            if not any(word in change for change in changes for word in (": added ", "was empty", "retired into", "Refine added", "Compare added", "panel slots", "moved into place", "switch moved", "slot dropped", "retitled", "make room", "groups fitted")):
                return
        else:
            if not args.out:
                raise Refused("apply needs a plan file.")
            Editor(catalogue, data).run(read(args.out))
    if args.dry_run:
        return print("Dry run: nothing saved.")
    store(args, path, data)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["list", "find", "show", "repair", "upgrade", "apply", "tidy", "layout", "restore", "widen", "slots", "guide", "director", "order", "sync"])
    parser.add_argument("ref", nargs="?")
    parser.add_argument("out", nargs="?", help="plan file for apply, output file for template")
    parser.add_argument("--like")
    parser.add_argument("--type", default="SAMURAI_V2_LORA_STACK", help="widen: the node type")
    parser.add_argument("--width", type=int, default=959, help="widen: the width every node of that type gets at least")
    parser.add_argument("--dir", type=Path, default=PACK.parents[1] / "user" / "default" / "workflows")
    parser.add_argument("--server", default=os.environ.get("COMFYUI_URL", "http://127.0.0.1:8188"))
    parser.add_argument("--object-info")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    try:
        run(args)
    except Refused as error:
        print(error)
        return 1
    except Exception as error:
        # the message of an unexpected error can quote the file, so only its kind is printed
        print(f"Failed ({type(error).__name__}); nothing more is shown to keep the file private.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

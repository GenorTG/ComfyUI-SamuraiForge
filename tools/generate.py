#!/usr/bin/env python3
"""Make pictures with the Samurai Forge workflows from a terminal, a script or an AI agent. Needs a running ComfyUI and nothing else.

    python tools/generate.py families                                    which families this ComfyUI has the files for
    python tools/generate.py character --family krea --picture me.png --prompt "She reads in a cafe, waist up"
    python tools/generate.py edit --family moss --picture me.png --prompt "change her jacket to red leather"
    python tools/generate.py picture --family anima --prompt "1girl, adult woman, silver hair, reading"
    python tools/generate.py people                                      the characters saved in the pack

`character` draws the person of --picture in a new picture; `edit` changes the picture itself. Repeat --picture for more
pictures, or use --person NAME for a saved character. The answer is one JSON object: files, seeds, the prompt that ran, the
models used. Exit code 0 is a finished picture, 1 a failed run, 2 a wrong request.
"""
import argparse
import json
import mimetypes
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workflows import TEMPLATES, Catalogue, read  # noqa: E402

FAMILIES = {"krea": "krea2", "moss": "moss_image", "minimax": "minimax_image", "anima": "anima"}
# where the files of a family are kept, for a machine that has another checkpoint than the template names
FOLDERS = {"krea": "krea", "moss": "moss", "minimax": "minimax h3 image", "anima": "anima"}
TASKS = {"character": "character", "edit": "edit", "picture": "t2i"}
NODE = "SAMURAI_V2_"
# the choices of the Same Character node
CLOTHES = {"new": "new, from the prompt", "same": "same as the avatar"}
LOOKS = ["same as the avatar", "photo", "anime", "3D render", "painting"]


class Refused(Exception):
    pass


class Comfy:
    def __init__(self, url):
        self.url = url.rstrip("/")

    def open(self, path, body=None, kind="application/json", timeout=120):
        request = urllib.request.Request(self.url + path, body, {"Content-Type": kind} if body is not None else {})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                return answer.read()
        except urllib.error.HTTPError as error:
            raise Refused(f"ComfyUI refused {path.split('?')[0]}: {_reason(error.read().decode(errors='replace'))}") from None
        except (urllib.error.URLError, OSError) as error:
            raise Refused(f"No answer from ComfyUI at {self.url} ({error}). Start it, or give its address with --url.") from None

    def json(self, path, data=None):
        return json.loads(self.open(path, None if data is None else json.dumps(data).encode()))

    def upload(self, path):
        """Puts a picture in ComfyUI's input folder; returns the name the nodes know it by."""
        path = Path(path).expanduser()
        if not path.is_file():
            raise Refused(f"There is no picture {path}.")
        mark = uuid.uuid4().hex
        kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        head = (f'--{mark}\r\nContent-Disposition: form-data; name="subfolder"\r\n\r\ngenerate\r\n--{mark}\r\n'
                f'Content-Disposition: form-data; name="image"; filename="{path.name}"\r\nContent-Type: {kind}\r\n\r\n')
        kept = json.loads(self.open("/upload/image", head.encode() + path.read_bytes() + f"\r\n--{mark}--\r\n".encode(), f"multipart/form-data; boundary={mark}"))
        return "/".join(filter(None, (kept.get("subfolder"), kept["name"])))


def _reason(text):
    try:
        data = json.loads(text)
    except ValueError:
        return text[:400]
    found = [data["error"].get("message", "") if isinstance(data.get("error"), dict) else str(data.get("error", ""))]
    found += [f"{node.get('class_type')}: {error.get('details') or error.get('message')}" for node in (data.get("node_errors") or {}).values() for error in node.get("errors", [])]
    return "; ".join(filter(None, found))[:800]


def to_api(data, catalogue):
    """A saved workflow as ComfyUI's /prompt takes it, the way the page exports it: bypassed nodes hand their pipe on, notes are left out."""
    nodes = {node["id"]: node for node in data["nodes"]}
    links = {link[0]: (link[1], link[2], link[5]) for link in data["links"]}

    def source(link):
        while link in links:
            origin, slot, kind = links[link]
            node = nodes[origin]
            if node.get("mode") != 4:
                return None if node.get("mode") == 2 else [str(origin), slot]
            link = next((entry.get("link") for entry in node.get("inputs", []) if entry.get("type") == kind and entry.get("link") is not None), None)
        return None

    prompt = {}
    for node in nodes.values():
        kind = node["type"]
        if kind not in catalogue.info or node.get("mode") in (2, 4):
            continue
        saved = node.get("widgets_values_named") or {name: value for name, _, _, value in catalogue.mapped(node) or []}
        inputs = {name: saved.get(name, catalogue.default(form, options)) for name, form, options in catalogue.widgets(kind) if name != "control_after_generate"}
        inputs.update({entry["name"]: came for entry in node.get("inputs", []) if entry.get("link") is not None and (came := source(entry["link"]))})
        prompt[str(node["id"])] = {"class_type": kind, "inputs": inputs}
    return prompt


def node(prompt, kind):
    return next((entry["inputs"] for entry in prompt.values() if entry["class_type"] == NODE + kind), None)


def leave_out(prompt, kind):
    """Takes a node off the pipe line; what came after it gets the pipe it was given."""
    for key in [key for key, entry in prompt.items() if entry["class_type"] == kind]:
        before = prompt.pop(key)["inputs"].get("pipe")
        for entry in prompt.values():
            entry["inputs"].update({name: before for name, value in entry["inputs"].items() if value == [key, 0]})


def fit_files(prompt, catalogue, family, wanted=""):
    """Points Model at files this ComfyUI has. Returns what is missing."""
    model, missing = node(prompt, "IMAGE_MODEL"), []
    offered = {name: options.get("options") or [] for name, _, options in catalogue.widgets(NODE + "IMAGE_MODEL")}

    def base(value):
        return value.replace("\\", "/").rsplit("/", 1)[-1].split("] ")[-1].lower()
    for name in ("model", "clip", "vae"):
        choices, value = offered[name], model[name]
        if name == "model" and wanted:
            found = [choice for choice in choices if wanted.lower() in choice.lower()]
            if not found:
                raise Refused(f'No model file has "{wanted}" in its name.')
            model[name] = found[0]
        elif value not in choices:
            found = [choice for choice in choices if base(choice) == base(value)]
            if not found and name == "model":
                found = [choice for choice in choices if FOLDERS[family] in choice.lower() and not choice.startswith("[te]")]
            if found:
                model[name] = found[0]
            else:
                missing.append(base(value))
    return missing


def template(family, task):
    path = TEMPLATES / f"V2_{family}_{task}.json"
    if not path.is_file():
        raise Refused(f"{family} has no {task} workflow. It has: " + ", ".join(sorted(path.stem.split("_", 2)[2] for path in TEMPLATES.glob(f"V2_{family}_*.json"))) + ".")
    return read(path)


def loras_of(names, catalogue):
    offered = next(options["options"] for name, _, options in catalogue.widgets(NODE + "IMAGE_MODEL") if name == "turbo_lora")
    items = []
    for entry in names:
        name, _, strength = entry.partition("@")
        found = [choice for choice in offered if name.lower() in choice.lower()]
        if not found:
            raise Refused(f'No LoRA file has "{name}" in its name.')
        items.append({"name": found[0], "enabled": True, "model_strength": float(strength or 1), "part": "all", "layers": "all"})
    return items


def build(args, comfy, catalogue):
    prompt = to_api(template(args.family, TASKS[args.command]), catalogue)
    missing = fit_files(prompt, catalogue, args.family, args.model)
    if missing:
        raise Refused(f"ComfyUI does not have {', '.join(missing)}. Where to get the files: docs/guide/{ {'minimax': 'minimax-image'}.get(args.family, args.family)}.md")
    pictures = [{"file": comfy.upload(path)} for path in getattr(args, "picture", None) or []]
    if getattr(args, "person", ""):
        person = next((entry for entry in comfy.json("/samuraiforge/v2/people")["people"] if entry["name"].lower() == args.person.lower()), None)
        if person is None:
            raise Refused(f"There is no saved person {args.person}. `people` lists them.")
        pictures += [{"file": entry["file"], "description": entry["note"]} for entry in sorted(person["pictures"], key=lambda entry: not entry["pin"])]
    if args.command != "picture":
        if not pictures:
            raise Refused("Give the character's picture with --picture or --person.")
        board = node(prompt, "IMAGE_CHARACTER") or node(prompt, "IMAGE_REFERENCES")
        if args.command == "character" and "clothes" in board:
            board.update(clothes=CLOTHES[args.clothes], look=args.look, avatar={"photo": "photo", "drawing": "drawing or 3D"}[args.avatar])
        elif args.command == "character" and (args.clothes != "new" or args.look != "same as the avatar"):
            raise Refused("--clothes and --look need the Same Character node, which this workflow does not have.")
        board["items"] = json.dumps([{"kind": "image", "name": "", "description": "", "enabled": True, "focus": args.focus, **entry} for entry in pictures[:args.pictures]])
    node(prompt, "IMAGE_PROMPT").update(text=args.prompt, source="raw" if args.raw else "idea")
    shape = node(prompt, "IMAGE_FORMAT")
    if args.shape:
        wide, high = (int(side) for side in args.shape.split(":"))
        choices = next(options["options"] for name, _, options in catalogue.widgets(NODE + "IMAGE_FORMAT") if name == "aspect")
        aspect = f"{max(wide, high)}:{min(wide, high)}"
        if aspect not in choices:
            raise Refused(f"--shape is one of {', '.join(choice for choice in choices if ':' in choice)}, or any of them turned around.")
        shape.update(sizing="megapixels", aspect=aspect, orientation="landscape" if wide > high else "portrait")
    if args.megapixels:
        shape.update(sizing="megapixels", megapixels=args.megapixels)
    if args.lora:
        stack = node(prompt, "LORA_STACK")
        stack["loras"] = json.dumps({**json.loads(stack["loras"]), "items": loras_of(args.lora, catalogue)})
    for change in args.set:
        place, _, value = change.partition("=")
        kind, _, field = place.partition(".")
        inputs = node(prompt, kind.upper())
        if inputs is None or field not in inputs:
            raise Refused(f"--set {place}: no such setting in this workflow. docs/NODES.md lists them, for example IMAGE_SAMPLING_SETTINGS.steps=8.")
        old = inputs[field]
        inputs[field] = value.lower() in ("true", "1", "on") if isinstance(old, bool) else type(old)(value) if isinstance(old, (int, float)) else value
    if not node(prompt, "IMAGE_SAMPLING_SETTINGS")["second_stage"]:
        for kind in ("IMAGE_LATENT_UPSCALE", "IMAGE_REFINE"):
            leave_out(prompt, NODE + kind)
    return prompt


def run(prompt, comfy, seed, out, wait):
    node(prompt, "IMAGE_SAMPLING_SETTINGS")["seed"] = seed
    writer = node(prompt, "IMAGE_PROMPT_WRITER")
    if writer:
        writer["seed"] = seed % 2**32
    number, started = comfy.json("/prompt", {"prompt": prompt})["prompt_id"], time.time()
    while not (past := comfy.json(f"/history/{number}")):
        if time.time() - started > wait:
            raise Refused(f"Still running after {wait} s. The run goes on in ComfyUI; its id is {number}.")
        time.sleep(1)
    past = past[number]
    result = {"seed": seed, "seconds": round(time.time() - started), "files": [], "prompt": ""}
    failed = next((message[1] for message in past["status"]["messages"] if message[0] == "execution_error"), None)
    if failed:
        return {**result, "error": f"{failed.get('node_type')}: {failed.get('exception_message', '').strip()}"}
    for key, output in past["outputs"].items():
        kind = prompt.get(key, {}).get("class_type", "")
        if kind == NODE + "PROMPT_INSPECT":
            result["prompt"] = "\n".join(map(str, output.get("text", [])))
        if kind != NODE + "IMAGE_SAVE":
            continue
        for image in output.get("images", []):
            name = image["filename"]
            if out:
                out.mkdir(parents=True, exist_ok=True)
                target = out / name
                while target.exists():
                    target = target.with_stem(target.stem + "_")
                target.write_bytes(comfy.open("/view?" + urllib.parse.urlencode({key: image[key] for key in ("filename", "subfolder", "type")})))
                result["files"].append(str(target.resolve()))
            else:
                result["files"].append("/".join(filter(None, ("output", image["subfolder"], name))))
    return result


def families(comfy, catalogue):
    found = {}
    for family in FAMILIES:
        tasks = sorted(path.stem.split("_", 2)[2] for path in TEMPLATES.glob(f"V2_{family}_*.json"))
        prompt = to_api(template(family, "t2i"), catalogue)
        missing = fit_files(prompt, catalogue, family)
        model = node(prompt, "IMAGE_MODEL")
        found[family] = {"ready": not missing, "tasks": [name for name, task in TASKS.items() if task in tasks], **({"missing": missing} if missing else {"model": model["model"]})}
    return found


def main(words=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("families", "people", *TASKS):
        command = commands.add_parser(name)
        command.add_argument("--url", default="http://127.0.0.1:8188", help="where ComfyUI runs")
        if name not in TASKS:
            continue
        command.add_argument("--family", required=True, choices=list(FAMILIES))
        command.add_argument("--prompt", required=True, help="what to draw, in plain words")
        command.add_argument("--raw", action="store_true", help="the prompt goes to the model as typed, without the prompt writer")
        if name != "picture":
            command.add_argument("--picture", action="append", metavar="FILE", help="a picture of the character, or the one to edit; the first one counts most")
            command.add_argument("--person", default="", help="a character saved in the pack, in place of --picture")
            command.add_argument("--focus", default="", help='keep only this of each picture, such as "face, hair, neck": the old clothes stay out')
            command.add_argument("--pictures", type=int, default=4, help="how many of them the model gets at most (Krea takes one)")
        if name == "character":
            command.add_argument("--clothes", choices=list(CLOTHES), default="new", help="new: the prompt dresses the character; same: it keeps what the picture shows")
            command.add_argument("--avatar", choices=["photo", "drawing"], default="photo", help="what the picture is; drawing for anime, drawings and 3D (MOSS reads the two in different ways)")
            command.add_argument("--look", choices=LOOKS, default=LOOKS[0], help="the style of the whole new picture")
        command.add_argument("--shape", default="", help="3:4, 1:1, 16:9 ...")
        command.add_argument("--megapixels", type=float, default=0)
        command.add_argument("--seed", type=int, default=None, help="random when left out")
        command.add_argument("--count", type=int, default=1, help="how many pictures, each with the next seed")
        command.add_argument("--model", default="", help="part of a checkpoint's file name")
        command.add_argument("--lora", action="append", default=[], metavar="NAME[@STRENGTH]", help="part of a LoRA's file name")
        command.add_argument("--set", action="append", default=[], metavar="NODE.FIELD=VALUE", help="any other setting")
        command.add_argument("--out", type=Path, default=None, help="folder to copy the pictures to; without it they stay in ComfyUI's output folder")
        command.add_argument("--wait", type=int, default=1800, help="seconds to wait for one picture")
    args = parser.parse_args(words)
    comfy = Comfy(args.url)
    try:
        if args.command == "people":
            answer = {"people": [{**entry, "pictures": len(entry["pictures"])} for entry in comfy.json("/samuraiforge/v2/people")["people"]]}
        else:
            catalogue = Catalogue(comfy.json("/object_info"))
            if NODE + "IMAGE_MODEL" not in catalogue.info:
                raise Refused("This ComfyUI does not have the Samurai Forge nodes loaded.")
            if args.command == "families":
                answer = families(comfy, catalogue)
            else:
                prompt = build(args, comfy, catalogue)
                seed = random.randrange(2**32) if args.seed is None else args.seed
                runs = [run(prompt, comfy, seed + step, args.out, args.wait) for step in range(args.count)]
                model = node(prompt, "IMAGE_MODEL")
                answer = {"family": args.family, "model": model["model"], "runs": runs, "ok": all(entry["files"] for entry in runs)}
    except Refused as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(answer, ensure_ascii=False, indent=1))
    return 0 if answer.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())

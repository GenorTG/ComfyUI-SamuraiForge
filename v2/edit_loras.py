"""The edit LoRAs an edit mode cannot run without, and where to get them on a fresh install.

Only LoRAs the modes *require* live here. Anything optional (anatomy, style, detail) stays the user's own choice and is
never auto-added. A missing file is fetched from HuggingFace into the lora folder under the name the stack expects.
"""
import asyncio
import os
import re
import shutil
import urllib.request
from pathlib import Path

import folder_paths
from aiohttp import web
from huggingface_hub import hf_hub_download
from safetensors import safe_open
from server import PromptServer
from ..console import say

# the name the stack uses -> (HuggingFace repo or the address of the file, its file name, folder inside models/loras); the file keeps its own name
REQUIRED = {
    "Krea 2/tool/krea2_identity_edit_v2.safetensors": ("conradlocke/krea2-identity-edit", "krea2_identity_edit_v2.safetensors", "Krea 2/tool"),
    "Krea 2/tool/krea2_general_edit_v2.safetensors": ("conradlocke/krea2-identity-edit", "krea2_general_edit_v2.safetensors", "Krea 2/tool"),
    "MOSS Image/tool/moss_image_edit_lora_bf16.safetensors": ("PedroMarinhoDev/Moss-Image-Edit-ComfyUI", "moss_image_edit_lora_bf16.safetensors", "MOSS Image/tool"),
    "MOSS Image/tool/snapref_moss_v4_fp8.safetensors": ("0ppxnhximxr/SnapRef-Moss-v4", "snapref_moss_v4_fp8.safetensors", "MOSS Image/tool"),
    "Anima/edit/AnimaEdit_v4_pre2.safetensors": ("https://civitai.com/api/download/models/3534198?fileId=3456373", "AnimaEdit_v4_pre2.safetensors", "Anima/edit"),
    "Anima/edit/snapref_v3_fp8.safetensors": ("0ppxnhximxr/snapref-v3", "snapref_v3_fp8.safetensors", "Anima/edit"),
    "MiniMax H3 Image/edit/H3_Image_Fidelity_E10.safetensors": ("banyenbkk/H3_Image_Reference_Fidelity", "H3_Image_Fidelity_E10.safetensors", "MiniMax H3 Image/edit"),
}
# turbo LoRAs the templates run with, fetched the same way
TURBO = {"MOSS Image/speed/Turbo 8 steps DMD - MOSS SFT.safetensors": (
    "https://huggingface.co/lodestones/MOSS-Image-SFT-8-steps-dmd/resolve/main/lora_latest.safetensors", "Turbo 8 steps DMD - MOSS SFT.safetensors", "MOSS Image/speed")}
# where each family's own edit LoRAs are kept
FOLDERS = {"krea2": "Krea 2/tool/", "moss_image": "MOSS Image/tool/", "minimax_image": "MiniMax H3 Image/edit/", "anima": "Anima/edit/"}
# the same LoRA saved under another name by an earlier download: a file already here is used, not fetched again
ALIASES = {"MOSS Image/tool/moss_image_edit_lora_bf16.safetensors": ("MOSS Image/tool/moss_image_edit_lora_rank_64_bf16.safetensors",),
           "MOSS Image/speed/Turbo 8 steps DMD - MOSS SFT.safetensors": ("MOSS Image/speed/MOSS_Image_SFT_8_steps_dmd_Latest.safetensors",),
           "MiniMax H3 Image/edit/H3_Image_Fidelity_E10.safetensors": ("MiniMax H3 Image/edit/Reference fidelity - E10.safetensors",)}
# what each edit mode needs to exist at all
MODE_LORAS = {
    "krea2": {"in-place": ("Krea 2/tool/krea2_general_edit_v2.safetensors",),
              "add object": ("Krea 2/tool/krea2_general_edit_v2.safetensors",),
              "remove object": ("Krea 2/tool/krea2_general_edit_v2.safetensors",),
              "swap background": ("Krea 2/tool/krea2_general_edit_v2.safetensors",),
              "restyle": ("Krea 2/tool/krea2_general_edit_v2.safetensors",),
              "person into scene": ("Krea 2/tool/krea2_identity_edit_v2.safetensors",),
              "two people": ("Krea 2/tool/krea2_identity_edit_v2.safetensors",),
              "two references": ("Krea 2/tool/krea2_general_edit_v2.safetensors",)},
    "moss_image": {"in-place": ("MOSS Image/tool/moss_image_edit_lora_bf16.safetensors",),
                   "person into scene": ("MOSS Image/tool/snapref_moss_v4_fp8.safetensors",)},
    "anima": {"in-place": ("Anima/edit/AnimaEdit_v4_pre2.safetensors",),
              "person into scene": ("Anima/edit/snapref_v3_fp8.safetensors",)},
    # the model edits without a LoRA too; this one keeps faces, clothes and colours closer to the pictures
    "minimax_image": {mode: ("MiniMax H3 Image/edit/H3_Image_Fidelity_E10.safetensors",) for mode in ("in-place", "person into scene", "combine references", "place or prop")},
}


def lora_for(family, mode, wanted=""):
    """The single LoRA to run: the family's edit LoRAs, picked by `wanted` when one is asked for."""
    folder = FOLDERS.get(family, "")
    family_loras = tuple(name for name in REQUIRED if folder and name.startswith(folder))
    names = needed(family, mode) or family_loras
    if wanted == "identity":
        names = tuple(name for name in family_loras if "identity" in name.lower()) or names
    elif wanted == "general":
        names = tuple(name for name in family_loras if "general" in name.lower()) or names
    return present(names[0]) or names[0] if names else ""


def present(name):
    """The name this machine has the LoRA under, or "" when it has none of them."""
    known = (name, *ALIASES.get(name, ()))
    here = next((each for each in known if folder_paths.get_full_path("loras", each) is not None), "")
    if here:
        return here
    # sorted into another folder by its owner
    files = {Path(each).name for each in known}
    return next((each for each in folder_paths.get_filename_list("loras") if Path(each.replace("\\", "/")).name in files), "")


def same(name, other):
    """Whether two names are one LoRA, wherever it is kept and whichever of its known names it has."""
    def names(value):
        base = Path(str(value or "")).name
        return next(({Path(each).name for each in (main, *others)} for main, others in ALIASES.items() if base in {Path(each).name for each in (main, *others)}), {base})
    return names(name) == names(other)


def needed(family, mode):
    return MODE_LORAS.get(family, {}).get(mode, ())


def missing(family, mode):
    return [name for name in needed(family, mode) if not present(name)]


def fetch(repo, filename, subfolder):
    """Download one LoRA into models/loras/<subfolder> under its own name; returns the name the stack uses."""
    target = Path(folder_paths.get_folder_paths("loras")[0]) / subfolder
    target.mkdir(parents=True, exist_ok=True)
    say(f"downloading the LoRA {Path(filename).name} from {repo.split('?')[0]}, needed for this run.")
    if repo.startswith("https://"):
        part = target / (filename + ".part")
        with urllib.request.urlopen(urllib.request.Request(repo, headers={"User-Agent": "Mozilla/5.0"}), timeout=60) as answer, part.open("wb") as file:
            if "text/html" in answer.headers.get("Content-Type", ""):
                raise OSError("the site sent a login page; download the file in the browser and put it into models/loras")
            shutil.copyfileobj(answer, file, 1 << 20)
        os.replace(part, target / filename)
        folder_paths.cache_helper.clear()
        return f"{subfolder}/{filename}"
    path = Path(hf_hub_download(repo_id=repo, filename=filename, local_dir=target))
    if path.parent != target:
        # a file in a repo folder lands in that folder; the stack looks for it directly in the subfolder
        os.replace(path, target / path.name)
        path.parent.rmdir()
    # the downloader's lock and metadata files are of no use once the file is there
    shutil.rmtree(target / ".cache", ignore_errors=True)
    folder_paths.cache_helper.clear()
    return f"{subfolder}/{path.name}"


def turbo(name):
    """The turbo LoRA under the name it has here, fetched when it is one the templates use; "" when it cannot be had."""
    if folder_paths.get_full_path("loras", name) is not None:
        return name
    if name not in TURBO:
        return ""
    if not present(name):
        try:
            fetch(*TURBO[name])
        except OSError as error:
            say(f"could not fetch {name}: {error}", "warn")
    return present(name)


def shift_of(name):
    """The noise shift a turbo LoRA was trained with, when its file says so ("settings": "8 steps, euler / simple, CFG 3.5, shift 9"); else 0."""
    with safe_open(folder_paths.get_full_path_or_raise("loras", name), "pt") as file:
        found = re.search(r"\bshift (\d+(?:\.\d+)?)", (file.metadata() or {}).get("settings", ""))
    return float(found[1]) if found else 0


def ensure(family, mode):
    """Make sure every LoRA this mode needs is on disk; returns the names that could not be fetched."""
    broken = []
    for name in missing(family, mode):
        try:
            fetch(*REQUIRED[name])
        except Exception as error:
            say(f"could not fetch {name}: {error}", "warn")
            broken.append(name)
            continue
        if not present(name):
            broken.append(name)
    return broken


routes = PromptServer.instance.routes


def _state(family, mode):
    name = lora_for(family, mode if needed(family, mode) else "in-place")
    return {"name": name, "present": bool(name and present(name))}


@routes.get("/samuraiforge/v2/edit-lora")
async def _edit_lora(request):
    return web.json_response(_state(request.query.get("family", ""), request.query.get("mode", "")))


@routes.post("/samuraiforge/v2/edit-lora")
async def _download_edit_lora(request):
    body = await request.json()
    family, mode = body.get("family", ""), body.get("mode", "")
    broken = await asyncio.to_thread(ensure, family, mode if needed(family, mode) else "in-place")
    if broken:
        return web.json_response({"error": "The download failed, see the console."}, status=502)
    return web.json_response(_state(family, mode))

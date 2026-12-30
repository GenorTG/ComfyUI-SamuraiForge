"""The edit LoRAs an edit mode cannot run without, and where to get them on a fresh install.

Only LoRAs the modes *require* live here. Anything optional (anatomy, style, detail) stays the user's own choice and is
never auto-added. A missing file is fetched from HuggingFace into the lora folder under the name the stack expects.
"""
import asyncio
import os
import shutil
from pathlib import Path

import folder_paths
from aiohttp import web
from huggingface_hub import hf_hub_download
from server import PromptServer
from ..console import say

# the name the stack uses -> (HuggingFace repo, file in that repo, folder inside models/loras); the file keeps its own name
REQUIRED = {
    "Krea 2/tool/krea2_identity_edit_v2.safetensors": ("conradlocke/krea2-identity-edit", "krea2_identity_edit_v2.safetensors", "Krea 2/tool"),
    "Krea 2/tool/krea2_general_edit_v2.safetensors": ("conradlocke/krea2-identity-edit", "krea2_general_edit_v2.safetensors", "Krea 2/tool"),
    "MOSS Image/tool/moss_image_edit_lora_bf16.safetensors": ("PedroMarinhoDev/Moss-Image-Edit-ComfyUI", "moss_image_edit_lora_bf16.safetensors", "MOSS Image/tool"),
}
# the same LoRA saved under another name by an earlier download: a file already here is used, not fetched again
ALIASES = {"MOSS Image/tool/moss_image_edit_lora_bf16.safetensors": ("MOSS Image/tool/moss_image_edit_lora_rank_64_bf16.safetensors",)}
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
    "moss_image": {"in-place": ("MOSS Image/tool/moss_image_edit_lora_bf16.safetensors",)},
}


def lora_for(family, mode, wanted=""):
    """The single LoRA to run: the family's edit LoRAs, picked by `wanted` when one is asked for."""
    folder = {"krea2": "Krea 2/tool/", "moss_image": "MOSS Image/tool/"}.get(family, "")
    family_loras = tuple(name for name in REQUIRED if folder and name.startswith(folder))
    names = needed(family, mode) or family_loras
    if wanted == "identity":
        names = tuple(name for name in family_loras if "identity" in name.lower()) or names
    elif wanted == "general":
        names = tuple(name for name in family_loras if "general" in name.lower()) or names
    return present(names[0]) or names[0] if names else ""


def present(name):
    """The name this machine has the LoRA under, or "" when it has none of them."""
    return next((each for each in (name, *ALIASES.get(name, ())) if folder_paths.get_full_path("loras", each) is not None), "")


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
    say(f"downloading the LoRA {Path(filename).name} from HuggingFace ({repo}), needed for this edit.")
    path = Path(hf_hub_download(repo_id=repo, filename=filename, local_dir=target))
    if path.parent != target:
        # a file in a repo folder lands in that folder; the stack looks for it directly in the subfolder
        os.replace(path, target / path.name)
        path.parent.rmdir()
    # the downloader's lock and metadata files are of no use once the file is there
    shutil.rmtree(target / ".cache", ignore_errors=True)
    folder_paths.cache_helper.clear()
    return f"{subfolder}/{path.name}"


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


def _state(family):
    name = lora_for(family, "in-place")
    return {"name": name, "present": bool(name and present(name))}


@routes.get("/samuraiforge/v2/edit-lora")
async def _edit_lora(request):
    return web.json_response(_state(request.query.get("family", "")))


@routes.post("/samuraiforge/v2/edit-lora")
async def _download_edit_lora(request):
    family = (await request.json()).get("family", "")
    broken = await asyncio.to_thread(ensure, family, "in-place")
    if broken:
        return web.json_response({"error": "The download failed, see the console."}, status=502)
    return web.json_response(_state(family))

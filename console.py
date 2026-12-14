"""The pack's console lines: a red badge, the part of the pack that speaks, and the message coloured by how much it matters.

    侍 SAMURAI FORGE  writer   plan written in 12.3 s

Colour is left out when NO_COLOR is set (https://no-color.org).
"""
import os
import sys

COLOUR = not os.environ.get("NO_COLOR")
BADGE = "\x1b[1;97;41m 侍 SAMURAI FORGE \x1b[0m" if COLOUR else "[Samurai Forge]"
LEVELS = {"info": "\x1b[0m", "done": "\x1b[32m", "warn": "\x1b[33m", "error": "\x1b[1;31m", "detail": "\x1b[2m"}
# the module that speaks, named for the part of the pack it belongs to
AREAS = {"prompting": "writer", "h3_plan": "planner", "agent": "writer", "writer_reference": "writer", "lorebook": "writer",
         "h3_director": "director", "h3_sequence": "director", "h3_runs": "director", "h3": "video", "minimax_decode": "video",
         "video_save": "save", "frame_interpolation": "rife", "rtx": "rtx", "image": "image", "krea": "krea", "upscale": "upscale",
         "steppe_upscale": "upscale", "shared": "loras", "lora_loader": "loras", "auto_loras": "loras", "edit_loras": "loras",
         "unified_loader": "loader", "live": "preview", "preview_override": "preview", "preview_decoder": "preview"}


def say(text, level="info"):
    """One console line from the pack. `level`: info, done, warn, error or detail."""
    # ComfyUI names the pack's root module after its folder path; that module is the prompt writer engine
    name = sys._getframe(1).f_globals.get("__name__", "").replace("\\", "/").rsplit("/", 1)[-1].rsplit(".", 1)[-1]
    area = AREAS.get(name, "writer" if name in ("", "__init__", "ComfyUI-SamuraiForge") else name)
    if COLOUR:
        print(f"{BADGE} \x1b[1;36m{area:<9}\x1b[0m {LEVELS.get(level, '')}{text}\x1b[0m", flush=True)
    else:
        print(f"{BADGE} {area}: {text}", flush=True)

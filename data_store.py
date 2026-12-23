"""What the user adds to Samurai Forge lives in one folder inside ComfyUI's models directory, so it travels with the models.

Shipped presets and templates stay in the pack; everything the user saves or imports (their own profiles, presets, action
entries, saved prompts, ideas, image descriptions and tags, caches) is read from and written to `models/SamuraiForge`.
A store that has not been moved yet is still read from its old place.
"""
import json
import os
import uuid
from pathlib import Path

import folder_paths

from .console import say

ROOT = Path(folder_paths.models_dir) / "SamuraiForge"


def path(*parts):
    """A path inside the Samurai Forge data folder; nothing is created."""
    return ROOT.joinpath(*parts)


def folder(*parts):
    """The folder for these parts, created."""
    target = ROOT.joinpath(*parts)
    target.mkdir(parents=True, exist_ok=True)
    return target


def read_json(target, legacy=None, default=None):
    """The JSON at `target`, or the one at `legacy` while it has not been moved yet."""
    for candidate in (target, legacy):
        if candidate is None:
            continue
        try:
            return json.loads(Path(candidate).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {} if default is None else default


def write_text(target, text, mode=0o600):
    """Written aside and swapped in: a crash or a full disk mid-write leaves the file as it was before."""
    # a linked file stays a link
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.{uuid.uuid4().hex[:8]}.part")
    try:
        partial.write_bytes(text.encode("utf-8"))
        try:
            partial.chmod(mode)
        except OSError:
            pass
        os.replace(partial, target)
    finally:
        partial.unlink(missing_ok=True)


def write_json(target, data):
    target = Path(target)
    if target.is_file():
        try:
            json.loads(target.read_text(encoding="utf-8"))
        except ValueError:
            # it read back as empty, so `data` lacks what it held: a slip in a hand edit can still be mended
            kept = target.with_name(target.name + ".damaged")
            os.replace(target, kept)
            say(f"{target.name} could not be read; it was kept as {kept.name} and a new one started.", "warn")
    write_text(target, json.dumps(data, indent=1, ensure_ascii=False))


def folder_or_legacy(target, legacy):
    """The folder to read from: the new one when it exists, the old one until it has been moved."""
    target, legacy = Path(target), Path(legacy)
    return target if target.is_dir() or not legacy.is_dir() else legacy

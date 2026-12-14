"""What the user adds to Samurai Forge lives in one folder inside ComfyUI's models directory, so it travels with the models.

Shipped presets and templates stay in the pack; everything the user saves or imports (their own profiles, presets, action
entries, lorebooks, saved prompts, ideas, image descriptions and tags, caches) is read from and written to `models/SamuraiForge`.
A store that has not been moved yet is still read from its old place.
"""
import json
import os
from pathlib import Path

import folder_paths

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


def write_json(target, data):
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    # written aside and swapped in: a crash mid-write must not leave a half file that reads back as empty
    partial = target.with_name(target.name + ".part")
    partial.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    try:
        partial.chmod(0o600)
    except OSError:
        pass
    os.replace(partial, target)


def folder_or_legacy(target, legacy):
    """The folder to read from: the new one when it exists, the old one until it has been moved."""
    target, legacy = Path(target), Path(legacy)
    return target if target.is_dir() or not legacy.is_dir() else legacy

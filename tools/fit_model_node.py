#!/usr/bin/env python3
"""Make room for the turbo settings of the Load Image Model node in saved workflows, and give the previews room of their own.

    python tools/fit_model_node.py BACKUP_DIR WORKFLOW.json [WORKFLOW.json ...]

The node is drawn taller than workflows saved before turbo have room for. It gets its height, whatever lies below it in its
group moves down (groups further down too), and the turbo settings are written, off, where a file does not have them yet.
Every node that shows a result stands alone in a tall column at the right end.
A second run changes nothing. Each changed file is copied to BACKUP_DIR first. Only counts are printed.
"""
import argparse
import json
import shutil
import time
from pathlib import Path

from workflows import GAP, PACK, TITLE_HEIGHT, box, members, read, write

MODEL = "SAMURAI_V2_IMAGE_MODEL"
TURBO = {"turbo": False, "turbo_lora": "(none)", "turbo_strength": 1.0}
# the settings a file saved just before turbo holds, by position
BEFORE = 10


def add_settings(node):
    """The three copies a file keeps of a node's values; the page reads the named one first."""
    changed = False
    for named in (node.get("widgets_values_named"), (node.get("properties") or {}).get("samuraiforge_v2_widget_values")):
        if isinstance(named, dict) and "turbo" not in named:
            named.update(TURBO)
            changed = True
    values = node.get("widgets_values")
    if isinstance(values, list) and len(values) == BEFORE:
        values.extend(TURBO.values())
        changed = True
    return changed


def shift(item, key, delta):
    axis = "1" if isinstance(item[key], dict) else 1
    item[key][axis] += delta


def make_room(graph, model, height):
    """(whether the node grew, how many nodes moved)."""
    axis = "1" if isinstance(model["size"], dict) else 1
    grew = model["size"][axis] < height
    if grew:
        model["size"][axis] = height
    left, top, right, bottom = box(model)
    others = [node for node in graph["nodes"] if node is not model]
    below = [box(node)[1] for node in others if box(node)[0] < right and left < box(node)[2] and box(node)[1] > top]
    if (model.get("flags") or {}).get("collapsed") or not below or min(below) >= bottom + GAP:
        return grew, 0
    start, delta = min(below), bottom + GAP + 10 - min(below)
    groups = graph.get("groups") or []
    home = [group["bounding"] for group in groups if group["bounding"][0] <= left and right <= group["bounding"][0] + group["bounding"][2]
            and group["bounding"][1] <= top <= group["bounding"][1] + group["bounding"][3]]
    left, right = min([left, *(area[0] for area in home)]), max([right, *(area[0] + area[2] for area in home)])
    moved = [node for node in others if box(node)[1] >= start and box(node)[0] < right and left < box(node)[2]]
    for group in groups:
        x, y, width, tall = group["bounding"]
        if not (x < right and left < x + width):
            continue
        if y >= start - TITLE_HEIGHT:
            group["bounding"] = [x, y + delta, width, tall]
        elif y + tall > start:
            group["bounding"] = [x, y, width, tall + delta]
    for node in moved:
        shift(node, "pos", delta)
    return grew, len(moved)


# the columns of the output end, left to right: small nodes share the first, every node that shows something has one of its own
SMALL = ("SAMURAI_V2_VIDEO_CLEANUP", "SAMURAI_V2_FRAME_INTERPOLATE", "SAMURAI_V2_H3_PREVIEW_SAVE", "SAMURAI_V2_IMAGE_SAVE", "SAMURAI_V2_PRESETS",
         "SAMURAI_V2_H3_FIRST_PASS_PREVIEW")
SHOWN = {"SAMURAI_V2_PREVIEW": 1600, "SAMURAI_V2_RUN_INSPECT": 1000}
TALL, TOP = 1720, 86


def show_results(graph):
    """How many nodes of the output end were placed or resized."""
    nodes = [node for node in graph["nodes"] if node.get("type") in (*SMALL, *SHOWN)]
    kinds = [node["type"] for node in nodes]
    if "SAMURAI_V2_PREVIEW" not in kinds or len(set(kinds)) != len(kinds):
        return 0
    by_kind = dict(zip(kinds, nodes))
    owned = [(group, members(group, graph["nodes"])) for group in graph.get("groups") or []]
    ends = [group for group, inside in owned if inside and all(node in nodes for node in inside)]
    rest = [group["bounding"] for group, _ in owned if group not in ends]
    if not ends or not rest:
        return 0
    left = max(area[0] + area[2] for area in rest) + 100
    before = json.dumps([[node["pos"], node["size"]] for node in nodes])
    x, y, tops = left + GAP, TOP, []
    for kind in SMALL:
        if kind in by_kind:
            node = by_kind[kind]
            node["size"] = [640, box(node)[3] - box(node)[1] - TITLE_HEIGHT]
            node["pos"] = [x, y]
            y += node["size"][1] + GAP + TITLE_HEIGHT
    x += 640 + 2 * GAP
    for kind, width in SHOWN.items():
        if kind in by_kind:
            by_kind[kind].update(pos=[x, TOP], size=[width, TALL])
            tops.append((kind, x))
            x += width + 2 * GAP
    # a video workflow has a second group, which begins at its Preview
    split = next(at for kind, at in tops if kind == "SAMURAI_V2_PREVIEW") - GAP if len(ends) > 1 else x
    ends.sort(key=lambda group: group["bounding"][0])
    bottom = max(TOP + TALL, y - GAP - TITLE_HEIGHT) + GAP
    ends[0]["bounding"] = [left, 0, (split - 2 * GAP if len(ends) > 1 else x - GAP) - left, bottom]
    if len(ends) > 1:
        ends[1]["bounding"] = [split, 0, x - GAP - split, bottom]
    return len(nodes) if json.dumps([[node["pos"], node["size"]] for node in nodes]) != before else 0


def fit(data, height):
    """(nodes grown, nodes moved, nodes given the settings, result nodes laid out) over the workflow and its subgraphs."""
    grown = moved = added = shown = 0
    for graph in (data, *((data.get("definitions") or {}).get("subgraphs") or [])):
        for node in [node for node in graph["nodes"] if node.get("type") == MODEL]:
            added += add_settings(node)
            grew, count = make_room(graph, node, height)
            grown += grew
            moved += count
        shown += show_results(graph)
    return grown, moved, added, shown


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("backup", type=Path)
    parser.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    height = json.loads((PACK / "tools" / "frontend_widgets.json").read_text())["heights"][MODEL]
    totals, changed, skipped = [0, 0, 0, 0], 0, 0
    for number, path in enumerate(args.files):
        try:
            data = read(path)
            counts = fit(data, height) if isinstance(data.get("nodes"), list) else (0, 0, 0, 0)
        except Exception:
            # an error can quote the file, so it is only counted
            skipped += 1
            continue
        if not any(counts):
            continue
        args.backup.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, args.backup / f"{time.time_ns()}-{number}-{path.name}")
        write(path, data)
        changed += 1
        totals = [total + count for total, count in zip(totals, counts)]
    print(f"{len(args.files)} files: {changed} changed, {skipped} unreadable. {totals[0]} model nodes grown, {totals[1]} nodes moved, {totals[2]} given the turbo settings, {totals[3]} result nodes laid out.")


if __name__ == "__main__":
    main()

"""Queue-time warning for pack nodes ComfyUI would silently skip.

The pipe is plain data on links: a node only sees what was linked before it, and a node that does not lead to an
output never runs. A Format or LoRA Stack left on a dead-end branch then loses its settings without a word.
"""

import nodes
from server import PromptServer
from ..console import say


def _is_output(class_type):
    node = nodes.NODE_CLASS_MAPPINGS.get(class_type)
    if node is None:
        return False
    if hasattr(node, "define_schema"):
        return bool(node.define_schema().is_output_node)
    return bool(getattr(node, "OUTPUT_NODE", False))


def skipped(prompt, is_output=_is_output):
    """Ids of pack nodes in an API prompt that no output depends on, so ComfyUI never runs them."""
    needed, stack = set(), [key for key, entry in prompt.items() if is_output(entry.get("class_type", ""))]
    while stack:
        key = stack.pop()
        if key in needed or key not in prompt:
            continue
        needed.add(key)
        stack.extend(str(value[0]) for value in prompt[key].get("inputs", {}).values() if isinstance(value, list) and len(value) == 2)
    return [key for key, entry in prompt.items() if key not in needed and str(entry.get("class_type", "")).startswith("SAMURAI")]


def _warn(json_data):
    prompt = json_data.get("prompt") or {}
    lost = skipped(prompt)
    if lost:
        names = [f"{prompt[key].get('_meta', {}).get('title') or prompt[key]['class_type']} (#{key})" for key in lost]
        say("these nodes lead to no output and will not run; their settings are ignored: " + ", ".join(names), "warn")
        PromptServer.instance.send_sync("samuraiforge.skipped", {"nodes": names}, json_data.get("client_id"))
    return json_data


PromptServer.instance.add_on_prompt_handler(_warn)

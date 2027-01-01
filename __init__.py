"""ComfyUI Samurai Forge - a full model workflow suite: load, encode, generate, save.

  - Loaders for models, LoRAs, images, video and audio
  - Samurai Forge Model / Enhancer: model-aware loading settings, and prompt writing
    with a per-family preset catalog, optional images / video frames, and cleanup
  - Edit encoders, action libraries, sampler, latent, upscale and save nodes
  - Samurai Forge Config Finder: reports the planned settings for local models
"""

import base64
import ctypes
import glob
import http.client
import io
import json
import gc
import importlib.util
import inspect
import functools
import os
import re
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

from .v2 import api_profiles as _api_profiles
from .v2.net_guard import require_secure_url

import comfy.model_management
import psutil
import torch
from tqdm import tqdm
import torch.nn.functional as F


def _preload_nvrtc_builtins():
    """PyTorch compiles a few CUDA kernels (for example an int64 prod) at run time with NVRTC, which opens its builtins library by name; a pip install puts it
    where the loader does not look, and the kernel fails with "failed to open libnvrtc-builtins". Loading it by path makes the name resolve."""
    nvidia = importlib.util.find_spec("nvidia")
    for folder in (nvidia.submodule_search_locations if nvidia else None) or []:
        for path in glob.glob(os.path.join(folder, "*", "lib", "libnvrtc-builtins.so.*")):
            if ".alt." not in path:
                ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL)


if os.name == "posix":
    _preload_nvrtc_builtins()

from .frame_interpolation import NODE_CLASS_MAPPINGS as VFI_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as VFI_DISPLAY_NAMES
from .video_save import NODE_CLASS_MAPPINGS as SAVE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as SAVE_DISPLAY_NAMES
from .lora_loader import NODE_CLASS_MAPPINGS as LORA_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as LORA_DISPLAY_NAMES
from .unified_loader import NODE_CLASS_MAPPINGS as LOADER_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as LOADER_DISPLAY_NAMES
from .minimax_decode import NODE_CLASS_MAPPINGS as DECODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as DECODE_DISPLAY_NAMES
from .h3_packed_vae import install as _install_packed_h3_vae

_install_packed_h3_vae()
from . import image_library, image_actions, h3_actions  # noqa: F401  (register their routes)
from .preview_override import NODE_CLASS_MAPPINGS as PREVIEW_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as PREVIEW_DISPLAY_NAMES
from .load_image import NODE_CLASS_MAPPINGS as IMAGE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as IMAGE_DISPLAY_NAMES
from huggingface_hub import HfApi, hf_hub_download
import transformers
from transformers import AutoModelForCausalLM, AutoProcessor, AutoTokenizer, BitsAndBytesConfig
from transformers import LogitsProcessor, LogitsProcessorList, StoppingCriteria, StoppingCriteriaList
from transformers.utils.chat_template_utils import render_jinja_template
from .console import say
from . import data_store, sampling, tool_calls

try:
    from transformers import AutoModelForImageTextToText as AutoVision
except Exception:  # fallback for older transformers naming
    from transformers import AutoModelForVision2Seq as AutoVision

try:
    import folder_paths
except Exception:  # ComfyUI injects this module; keep a safe fallback
    folder_paths = None

PACK_DIR = Path(__file__).resolve().parent
PRESETS_PATH = PACK_DIR / "presets" / "samuraiforge_presets.json"
MODELS_PATH = PACK_DIR / "catalog" / "models.json"

with open(PRESETS_PATH, "r", encoding="utf-8") as _f:
    SAMURAI_PRESETS = json.load(_f).get("presets") or {}

with open(MODELS_PATH, "r", encoding="utf-8") as _f:
    SAMURAI_MODELS = json.load(_f) or {}

OUTPUT_GUARD = (
    "Output rules that override all style preferences: return only the final usable prompt text. "
    "Do not include analysis, planning, bullet points, headings, markdown, JSON, explanations, alternatives, "
    "self-corrections, notes, apologies, or messages to the user. Do not write phrases such as Final Plan, Final Check, "
    "Wait, Okay, First, Next, Then, I will, or I need. "
    "Never write in first person and never comment on your own work: do not say you followed the instructions, "
    "did a good job, respected the rules, avoided something, or met the request. Never add a closing note, "
    "self-assessment, or summary about what you wrote. Start directly with the required prompt text. "
    "Never repeat, quote, paraphrase, or answer any instruction, rule, constraint, policy, or note from this system prompt; "
    "the output must contain only the prompt text for the target model."
)

_CHAT_MARKER_RE = re.compile(
    r"<\|(?:im_start|im_end|endoftext|begin_of_text|start_header_id|end_header_id|eot_id|end|system|user|assistant|model|think|/think)\|>\s*(?:system|user|assistant|model)?\s*>?",
    re.I,
)
_CHAT_TAG_RE = re.compile(
    r"</?(?:start_of_turn|end_of_turn|bos|eos|pad|unk|s)>|\[/?INST\]|<<?/?SYS>>|<\|?/?channel\|?>",
    re.I,
)
_ROLE_LINE_RE = re.compile(r"^(system|user|assistant|model)\s*:\s*", re.I)


def _extract_last_turn(text):
    """Keep only the final assistant/model turn when template markers are present."""
    patterns = (
        (r"<\|im_start\|>\s*(system|user|assistant|model)\s*>?", r"<\|im_end\|>", ("assistant", "model")),
        (r"<start_of_turn>\s*(system|user|model|assistant)\s*>?", r"<end_of_turn>", ("model", "assistant")),
        (r"<\|start_header_id\|>\s*(system|user|assistant)\s*<\|end_header_id\|>[ \t]*", r"<\|eot_id\|>", ("assistant",)),
    )
    for start_pattern, end_pattern, roles in patterns:
        matches = list(re.finditer(start_pattern, text, re.I))
        if not matches:
            continue
        for match in reversed(matches):
            if match.group(1).lower() in roles:
                tail = text[match.end():]
                end = re.search(end_pattern, tail)
                return tail[:end.start()] if end else tail
        return ""
    return text


def _strip_chat_tokens(text):
    """Remove ChatML/Gemma/Llama role markers and keep the assistant answer."""
    text = _extract_last_turn(text or "")
    text = _CHAT_MARKER_RE.sub("", text)
    text = _CHAT_TAG_RE.sub("", text)
    lines = text.splitlines()
    role_positions = []
    assistant_positions = []
    for index, line in enumerate(lines):
        role = line.strip().lower().rstrip(":")
        if role in ("system", "user", "assistant", "model"):
            role_positions.append(index)
            if role in ("assistant", "model"):
                assistant_positions.append(index)
    if role_positions:
        if not assistant_positions:
            return ""
        lines = lines[assistant_positions[-1] + 1:]
    kept_lines = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            kept_lines.append("")
            continue
        if stripped.lower().rstrip(":") in ("system", "user", "assistant", "model"):
            continue
        kept_lines.append(_ROLE_LINE_RE.sub("", stripped))
    cleaned = "\n".join(kept_lines)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()

_NEGATIVE_PROMPT_TERMS = (
    "blur", "blurry", "watermark", "logo", "extra fingers", "extra limbs",
    "bad anatomy", "low quality", "worst quality", "deformed", "sweat",
    "wetness", "moisture", "droplets",
)
_NEGATIVE_PROMPT_RE = re.compile(
    r"\b(no|without|avoid|free of|don't|do not|must not|should not)\b[^.!?]{0,50}\b("
    + "|".join(re.escape(term) for term in _NEGATIVE_PROMPT_TERMS)
    + r")\b",
    re.I,
)


def _clean_prompt_output(text):
    """Remove leaked instructions, reasoning and self-commentary while keeping the prompt."""
    text = _strip_chat_tokens(text)
    kept_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            kept_lines.append("")
            continue
        if re.match(r"^negative prompt\s*[:\-]", stripped, re.I):
            continue
        stripped = re.sub(r"^(?:enhanced prompt|positive prompt|prompt)\s*[:\-]\s*", "", stripped, flags=re.I)
        stripped = re.sub(r"^(?:okay|ok|sure|certainly|alright|absolutely|great|perfect)\s*[,!:.]\s*", "", stripped, flags=re.I)
        stripped = re.sub(r"^(?:here is|here's|below is)\s+(?:the|your|an?)\s+(?:enhanced|final|generated|resulting)?\s*(?:prompt|output|response)\s*[:\-]?\s*", "", stripped, flags=re.I)
        if not stripped:
            continue
        kept_lines.append(stripped)
    cleaned = "\n".join(kept_lines)
    cleaned = "\n".join(line for line in cleaned.splitlines() if not line.strip() or re.search(r"[A-Za-z0-9]", line))
    cleaned = cleaned.replace("**", "").replace("__", "")
    cleaned = re.sub(r"^\s*[-*•]\s+", "", cleaned, flags=re.M)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if not re.search(r"[A-Za-z0-9]", cleaned):
        return ""
    return cleaned.strip('"').strip("`").strip()

THINK_TAGS = (
    ("\u27e8think\u27e9", "\u27e8/think\u27e9"),
    ("<think>", "</think>"),
    ("<thinking>", "</thinking>"),
)

REFUSAL_MARKERS = (
    "i cannot fulfill", "i can't fulfill", "i cannot comply", "i can't comply",
    "i cannot assist", "i can't assist", "i cannot help", "i can't help",
    "i cannot create", "i can't create", "i cannot generate", "i can't generate",
    "cannot provide", "can't provide", "unable to comply", "unable to help",
    "i must decline", "i have to decline", "i won't", "i will not",
    "as an ai", "against my guidelines", "violates my", "not able to help",
    "not appropriate", "inappropriate content", "sorry, but i can",
    "i'm sorry, but", "i am sorry, but", "i apologize, but",
)


def _writer_console(stage):
    """The writer's live count in the console. A reply has no known length, so it shows tokens and speed instead of a percentage."""
    return tqdm(desc=f"[Samurai Forge] writer {stage}", unit=" tok", mininterval=1.0, bar_format="{desc}: {n_fmt} tokens, {elapsed} ({rate_fmt})")


def _hard_loop(text):
    """Only the unmistakable loops, used to stop a running sampler without cutting good text: a song writes its chorus out every time,
    so a loop is text that repeats and brings nothing new any more."""
    normalized = re.sub(r"\s+", " ", text.lower()).strip()[-6000:]
    words = re.findall(r"\w+", normalized)
    if len(words) < 80:
        return False
    grams = [" ".join(words[i:i + 12]) for i in range(len(words) - 11)]
    counts = Counter(grams)
    recent = grams[-120:]
    return max(counts.values()) >= 4 and sum(counts[gram] > 1 for gram in recent) > 0.9 * len(recent)


def _is_repetitive_text(text):
    """True for degenerate loops; structured prompts that reuse a few phrases are fine."""
    if not text or len(text) < 60:
        return False
    normalized = re.sub(r"\s+", " ", text.lower()).strip()[:8000]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", normalized) if len(s.strip()) >= 30]
    if sentences:
        counts = Counter(sentences)
        # a long prompt may reuse a sentence or two; a loop is mostly copies
        if max(counts.values()) >= 5 or sum(len(s) * (c - 1) for s, c in counts.items()) > 0.3 * len(normalized):
            return True
    words = re.findall(r"\w+", normalized)
    for size, min_count, share in ((8, 3, 0.5), (5, 4, 0.75)):
        if len(words) < size * 4:
            continue
        grams = [" ".join(words[i:i + size]) for i in range(len(words) - size + 1)]
        counts = Counter(grams)
        covered = set()
        for i, gram in enumerate(grams):
            if counts[gram] >= min_count:
                covered.update(range(i, i + size))
        if len(covered) > share * len(words):
            return True
    lines = [line.strip().lower() for line in text.splitlines() if len(line.strip()) >= 30]
    if lines:
        counts = Counter(lines)
        if max(counts.values()) >= 5 or sum(len(l) * (c - 1) for l, c in counts.items()) > 0.3 * len(text):
            return True
    return False


def _dedupe_repeats(text):
    """Drop repeated sentences and lines, keeping the first occurrence."""
    seen = set()
    lines = []
    for line in text.splitlines():
        kept = []
        for sentence in re.split(r"(?<=[.!?])\s+", line.strip()):
            key = re.sub(r"\s+", " ", sentence.lower()).strip()
            if len(key) >= 30:
                if key in seen:
                    continue
                seen.add(key)
            kept.append(sentence)
        lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _next_seed(seed):
    return (int(seed) + 1) % (2 ** 32 - 1) or 1


_TOP_P_WARNED = False


def _clip_top_p_supported():
    try:
        major, minor = (int(part) for part in str(torch.__version__).split("+")[0].split(".")[:2])
        return (major, minor) < (2, 13)
    except Exception:
        return True


_REASONING_OPENER_RE = re.compile(
    r"^\W*(?:okay|ok|alright|let me|let's|first,|the user (?:wants|asked|is asking|provided)|i need to|we need to|i should|"
    r"breaking (?:this|it) down|to (?:start|begin) with|so,? the)\b",
    re.I,
)


def _bad_output_reason(text, min_chars=20):
    """Return a short reason when output is empty, short, degenerate, leaked reasoning or a refusal."""
    answer, _ = _split_thinking(text or "")
    if _REASONING_OPENER_RE.match(answer):
        return "reasoning leak"
    clean = _clean_prompt_output(answer)
    if len(clean) < min_chars:
        return "too short"
    if _is_repetitive_text(clean):
        return "repetitive"
    if _NEGATIVE_PROMPT_RE.search(clean):
        return "negative-prompt wording"
    if re.search(r"(.)\1{15,}", clean):
        return "runaway repeat"
    if len(clean) > 200 and len(set(clean)) < 8:
        return "low variety"
    words = re.findall(r"\w+", clean.lower())
    if len(words) > 30:
        if Counter(words).most_common(1)[0][1] / len(words) > 0.45:
            return "repeated words"
    lines = [line.strip() for line in clean.splitlines() if line.strip()]
    if len(lines) >= 4:
        if Counter(lines).most_common(1)[0][1] >= 4:
            return "repeated lines"
    lowered = clean.lower()
    if len(clean) < 600 and any(marker in lowered for marker in REFUSAL_MARKERS):
        return "refusal"
    if any(lowered.startswith(marker) for marker in REFUSAL_MARKERS):
        return "refusal"
    return ""


_MINIMAX_SECTIONS = {
    "ref2va": ("subject_definitions", "summary", "retention_analysis", "detailed_description", "overall_soundscape", "non_diegetic_music"),
    "fl2va": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
    "i2va": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
    "l2va": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
    "t2va": ("integrated_multimodal_description", "overall_soundscape", "non_diegetic_music"),
}


def _CAMERAS(h3=False):
    """Camera choices offered by the prompt node: the family's own list, never free text."""
    return h3_actions.CAMERAS if h3 else image_actions.CAMERAS


def _generate_checked(attempt, seed, min_chars, auto_retry, tries=3):
    """Run attempt(seed) until the output passes the checks, up to `tries` seeds; keep the best on failure."""
    texts = []
    for index in range(tries if auto_retry else 1):
        text = attempt(seed)
        reason = _bad_output_reason(_split_thinking(text)[0], min_chars)
        if not reason:
            return text
        texts.append(text)
        seed = _next_seed(seed)
        if index + 1 < tries and auto_retry:
            say(f"output rejected ({reason}); retrying with a new seed ({index + 2}/{tries}).")
    if reason == "repetitive":
        return _dedupe_repeats(max(texts, key=len))
    return texts[-1]


def _fits_schema(value, schema):
    """Whether parsed JSON has the keys, types and list sizes the schema asks for."""
    kind = schema.get("type")
    if kind == "object":
        required = schema.get("required", schema["properties"])
        return isinstance(value, dict) and all(_fits_schema(value[name], part) if name in value else name not in required for name, part in schema["properties"].items())
    if kind == "array":
        return (isinstance(value, list) and schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value))
                and all(_fits_schema(item, schema["items"]) for item in value))
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "integer":
        return isinstance(value, int)
    if kind == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, str) and value in schema.get("enum", [value])


def _all_required(schema):
    """The schema with every field required where it names none, as `_fits_schema` reads it: a grammar takes such fields as optional."""
    if schema.get("type") == "object":
        fields = {name: _all_required(part) for name, part in schema["properties"].items()}
        return {**schema, "properties": fields, "required": schema.get("required", list(fields))}
    return {**schema, "items": _all_required(schema["items"])} if schema.get("type") == "array" else schema


def _read_reply(reply, schema):
    """The reply's object when it fits the schema, else None. Slips of form that lose nothing are accepted."""
    reply = re.sub(r"(?s)<think>.*?</think>", "", reply).strip()
    if "<think>" in reply:
        return None
    fields = schema["properties"]
    texts = all(part.get("type") == "string" and "enum" not in part for part in fields.values())
    found = re.search(r"(?s)\{.*\}", reply)
    data = None
    if found:
        try:
            # a writer leaves line breaks inside strings
            data = json.loads(found.group(0), strict=False)
        except ValueError:
            pass
    if data is None and texts and reply.endswith("}") == reply.startswith("{"):
        # only text is asked for: take what follows each field name, with or without its quotes, or a lone field's bare text
        pieces = re.split(rf'(?m)(?:^|[{{,])\s*"?({"|".join(fields)})"?\s*:', reply)
        data = {name: text.strip().rstrip("}").strip().rstrip(",").strip().strip('"').strip() for name, text in zip(pieces[1::2], pieces[2::2])}
        if not data and len(fields) == 1 and not reply.startswith("{"):
            data = {next(iter(fields)): reply}
        data = data if all(data.values()) else None
    if isinstance(data, dict):
        for name, part in fields.items():
            if part.get("type") != "array":
                continue
            if name not in data and not part.get("minItems"):
                data[name] = []
            elif isinstance(data.get(name), str) and part["items"].get("type") == "string":
                # a tag list sent as one line
                data[name] = [item.strip() for item in data[name].split(",") if item.strip()][:part.get("maxItems")]
    return data if data and _fits_schema(data, schema) else None


FAMILY_PRESETS = {  # family -> (text-to-image preset, edit preset when an image is connected)
    "krea2": ("Krea 2 T2I", "Krea 2 Edit"),
    "moss_image": ("MOSS Image T2I", "MOSS Image Edit"),
    "minimax_image": ("MiniMax Image T2I", "MiniMax Image Edit"),
    "qwen_image": ("Qwen Image T2I", "Qwen Image Edit"),
    "anima": ("Anima Tags", None),
    "ace": ("ACE-Step 1.5", None),
}


def _family_preset(family, has_images, has_video):
    """Preset for a model family when the preset is on auto; MiniMax H3 follows the connected media."""
    if family == "minimax_h3":
        return "MiniMax H3 Ref2VA" if has_images or has_video else "MiniMax H3 T2VA"
    text, edit = FAMILY_PRESETS.get(family, (DEFAULT_PRESET, None))
    return edit if edit and has_images else text


def _tokens_text(clip, tokens):
    batch = next(iter(tokens.values())) if isinstance(tokens, dict) else tokens
    return clip.decode([t[0] for row in batch for t in row if isinstance(t[0], int)], skip_special_tokens=False)


def _tokens_have_images(tokens):
    if isinstance(tokens, dict):
        if tokens.get("type") == "image":
            return True
        return any(_tokens_have_images(value) for value in tokens.values())
    if isinstance(tokens, (list, tuple)):
        return any(_tokens_have_images(value) for value in tokens)
    return False


def _split_thinking(text):
    """Remove reasoning blocks from model output and return (answer, thinking).

    The opening think tag can come from the prompt template rather than the
    generated text, so a stray closing tag also splits reasoning from answer.
    """
    answer = text or ""
    thoughts = []
    channel_thought = re.findall(
        r"(?is)<\|channel>\s*thought\b(.*?)(?=<\|channel>\s*final\b|<channel\|>|$)", answer
    )
    thoughts.extend(part.strip() for part in channel_thought if part.strip())
    answer = re.sub(
        r"(?is)<\|channel>\s*thought\b.*?(?=<\|channel>\s*final\b|<channel\|>|$)", "", answer
    )
    channel_final = re.search(r"(?is)<\|channel>\s*final\b(.*?)(?:<channel\|>|$)", answer)
    if channel_final:
        answer = channel_final.group(1)
    answer = answer.replace("<|channel>", "").replace("<channel|>", "")
    for open_tag, close_tag in THINK_TAGS:
        pattern = r"(?is)" + re.escape(open_tag) + r".*?" + re.escape(close_tag)
        for match in re.finditer(pattern, answer):
            inner = match.group(0).replace(open_tag, "").replace(close_tag, "").strip()
            if inner:
                thoughts.append(inner)
        answer = re.sub(pattern, "", answer)

    lowered = answer.lower()
    split_idx = -1
    split_len = 0
    for _, close_tag in THINK_TAGS:
        idx = lowered.rfind(close_tag.lower())
        if idx > split_idx:
            split_idx, split_len = idx, len(close_tag)
    if split_idx != -1:
        head = answer[:split_idx].strip()
        if head:
            thoughts.append(head)
        answer = answer[split_idx + split_len:]
    else:
        open_idx = -1
        open_len = 0
        for open_tag, _ in THINK_TAGS:
            idx = lowered.rfind(open_tag.lower())
            if idx > open_idx:
                open_idx, open_len = idx, len(open_tag)
        if open_idx != -1:
            tail = answer[open_idx + open_len:].strip()
            if tail:
                thoughts.append(tail)
            answer = answer[:open_idx]
    return answer.strip(), "\n\n".join(thoughts).strip()


DEFAULT_PRESET = "Enhance"

# writer models the user added from a Hugging Face repo; kept per user beside their other Samurai Forge data
USER_MODELS_PATH = data_store.path("writer_models.json")
USER_MODELS = data_store.read_json(USER_MODELS_PATH, default={"heretic_hf_models": [], "gguf_models": []})
HERETIC_MODELS = (SAMURAI_MODELS.get("heretic_hf_models") or []) + USER_MODELS.get("heretic_hf_models", [])


def _per_quant(items):
    """One picker entry per GGUF file: the quant is part of the model choice, not a separate setting."""
    for item in items:
        for quant, filename in (item.get("quant_files") or {}).items():
            label = item["label"].replace("{quant}", quant.upper()) + (" (recommended)" if item.get("recommended") == quant else "")
            yield {**item, "key": f"{item['key']}_{quant}" if "{quant}" in item["label"] else item["key"], "label": label, "quant_files": {quant: filename}}


GGUF_MODELS = list(_per_quant((SAMURAI_MODELS.get("gguf_models") or []) + USER_MODELS.get("gguf_models", [])))
# workflows saved while one entry held every quant name the model without one: they get its recommended quant
_ONE_ENTRY_LABELS = {item["label"].replace("{quant}", "GGUF"): next(
    (entry["label"] for entry in GGUF_MODELS if entry["key"] == f"{item['key']}_{item.get('recommended', 'q4')}"), None)
    for item in SAMURAI_MODELS.get("gguf_models") or []}
LOCAL_SCAN_DIRS = SAMURAI_MODELS.get("local_scan_dirs") or []

def _safetensors_is_decoder(path):
    """True when a single safetensors file holds a decoder LLM (has token embeddings)."""
    try:
        with open(path, "rb") as f:
            header = json.loads(f.read(struct.unpack("<Q", f.read(8))[0]))
    except (OSError, ValueError, struct.error):
        return False
    return any(key.endswith("embed_tokens.weight") for key in header)


def _scan_roots():
    """Directories to scan: every registered text_encoders folder plus the catalog subdirs of models_dir."""
    roots = []
    if folder_paths is not None:
        for folder in folder_paths.get_folder_paths("text_encoders"):
            roots.append(Path(folder))
        models_dir = Path(folder_paths.models_dir)
        roots.extend(models_dir / sub for sub in LOCAL_SCAN_DIRS)
    seen = set()
    unique = []
    for root in roots:
        if root.is_dir() and str(root) not in seen:
            seen.add(str(root))
            unique.append(root)
    return unique


def _scan_local_text_models():
    """Scan ComfyUI text-model directories for local LLM / text encoder models.

    Multi-part checkpoints collapse to their containing HF directory, mmproj
    vision sidecars and non-generative encoders (CLIP, T5, projections) are
    skipped. The picker option is the path relative to models_dir so a
    workflow saved on one machine resolves on another with the same layout.
    """
    found = []
    seen_paths = set()
    models_dir = Path(folder_paths.models_dir) if folder_paths is not None else None
    for root in _scan_roots():
        for p in sorted(root.rglob("*")):
            if not p.is_file() or p.suffix.lower() not in (".safetensors", ".gguf", ".bin"):
                continue
            if p.suffix.lower() == ".gguf" and "mmproj" in p.name.lower():
                continue
            # a split GGUF is opened by its first part; llama.cpp finds the others beside it
            if p.suffix.lower() == ".gguf" and re.search(r"-0000[2-9]-of-\d{5}\.gguf$", p.name):
                continue
            if p.suffix.lower() in (".safetensors", ".bin") and (p.parent / "config.json").is_file():
                model_path = p.parent
            elif p.suffix.lower() == ".safetensors" and not _safetensors_is_decoder(p):
                continue
            else:
                model_path = p
            key = str(model_path)
            if key in seen_paths:
                continue
            seen_paths.add(key)
            option = key
            if models_dir is not None and model_path.is_relative_to(models_dir):
                option = str(model_path.relative_to(models_dir))
            found.append({"path": key, "option": option, "name": model_path.name, "kind": "gguf" if p.suffix.lower() == ".gguf" else "safetensors"})
    return found


LOCAL_TEXT_MODELS = _scan_local_text_models()
_SCANNED_GGUF_NAMES = {Path(m.get("path") or "").name for m in LOCAL_TEXT_MODELS if str(m.get("path") or "").lower().endswith(".gguf")}

def _catalog_entry(item, kind):
    return {
        "option": item.get("label") or item.get("name") or item.get("key"),
        "kind": kind,
        "key": item.get("key"),
        "params_b": item.get("params_b"),
        "avail_match": item.get("avail_match") or [],
        "repo_id": item.get("repo_id"),
        "base_dir": item.get("base_dir"),
        "quant_files": item.get("quant_files") or {},
        "mmproj_file": item.get("mmproj_file"),
        "local_path": item.get("local_path") or "",
    }


HERETIC_MODEL_ENTRIES = (
    [_catalog_entry(item, "hf") for item in HERETIC_MODELS]
    + [_catalog_entry(item, "gguf") for item in GGUF_MODELS]
)


def _models_dir():
    return Path(folder_paths.models_dir) if folder_paths is not None else Path(".")


def _entry_dir(entry):
    """Where an entry's files sit in the ComfyUI models folder, downloaded or not. Not created."""
    return _models_dir() / ((entry or {}).get("base_dir") or ("LLM/GGUF" if (entry or {}).get("kind") == "gguf" else "LLM"))


def _download_dir(entry):
    """Exact folder an entry downloads into: quants and their mmproj beside each other, a repository in its own folder."""
    base = _entry_dir(entry)
    repo = (entry or {}).get("repo_id") or ""
    return base / Path(repo).name if (entry or {}).get("kind") == "hf" and repo else base


def _model_dir(entry):
    """`_download_dir` for writing: the folder is created on demand."""
    path = _download_dir(entry)
    path.mkdir(parents=True, exist_ok=True)
    return path


def _gguf_is_local(entry):
    filename = next(iter((entry.get("quant_files") or {}).values()), "")
    return bool(filename) and ((_entry_dir(entry) / filename).is_file() or filename in _SCANNED_GGUF_NAMES)


def _entry_local_path(entry):
    direct = entry.get("local_path") or ""
    if direct and Path(direct).exists():
        return direct
    matches = entry.get("avail_match") or []
    if isinstance(matches, str):
        matches = [matches]
    matches = [m.lower() for m in matches if m]
    if not matches:
        return ""
    for m in LOCAL_TEXT_MODELS:
        name = (m.get("name") or "").lower()
        if not all(token in name for token in matches):
            continue
        path = m.get("path") or ""
        if entry.get("kind") == "hf" and path.lower().endswith(".gguf"):
            continue
        if entry.get("kind") == "gguf" and not path.lower().endswith(".gguf"):
            continue
        return path
    return ""


def _vision_tag(entry):
    """Picker tag: does this GGUF have a matching vision projector, locally or in the catalog?"""
    local = _entry_local_path(entry)
    if local and any(Path(local).parent.glob("*mmproj*.gguf")):
        return " [VISION]"
    mmproj = entry.get("mmproj_file")
    if mmproj and (_entry_dir(entry) / mmproj).is_file():
        return " [VISION]"
    return " [VISION dl]" if mmproj else " [TEXT]"


def _entry_label(entry):
    """(picker label, is_local): [LOCAL ...] for models on disk or in the HF cache, [DOWNLOAD] for the rest."""
    label = entry["option"]
    if entry.get("kind") == "gguf":
        tag = _vision_tag(entry)
        if _gguf_is_local(entry):
            return f"[LOCAL]{tag} {label}", True
        return f"[DOWNLOAD]{tag} {label}", False
    if _entry_local_path(entry) or (_download_dir(entry) / "config.json").is_file():
        return f"[LOCAL] {label}", True
    return f"[DOWNLOAD] {label}", False


def _source_options(kind):
    """Picker labels for one source, the curated and user-added models on disk first, then those fetched on first use.
    Other files on disk are reached through the writer model path field, not listed: most text encoders cannot write."""
    labelled = [_entry_label(e) for e in HERETIC_MODEL_ENTRIES if e["kind"] == kind]
    return [label for label, is_local in labelled if is_local], [label for label, is_local in labelled if not is_local]


LOCAL_SAFETENSORS_OPTIONS, REMOTE_SAFETENSORS_OPTIONS = _source_options("hf")
LOCAL_GGUF_OPTIONS, REMOTE_GGUF_OPTIONS = _source_options("gguf")



# safetensors only: fp16 loads in full, q8 / q4 are converted on load to save VRAM; a GGUF file is its own quant
QUANT_OPTIONS = ["auto", "fp16", "q8", "q4"]
_STATUS_PREFIX_RE = re.compile(r"^\[(?:AVAILABLE|LOCAL|DOWNLOAD)[^\]]*\]\s*", re.I)


def _bare_option(option):
    text = _STATUS_PREFIX_RE.sub("", str(option or ""))
    return re.sub(r"^\[(?:VISION(?: dl)?|TEXT)\]\s*", "", text, flags=re.I)


def _resolve_model_entry(option):
    """Map a friendly model option to a runtime descriptor; the '[LOCAL ...] ' prefix is stripped first."""
    if not option or option == "auto":
        # never fall back to a remote repository: a writer needs a model the user picked or a local file
        return None
    label = _bare_option(option)
    label = _ONE_ENTRY_LABELS.get(label) or label
    for e in HERETIC_MODEL_ENTRIES:
        if e["option"] == label:
            if e["kind"] == "hf":
                ent = next((m for m in HERETIC_MODELS if m.get("key") == e["key"]), {})
                return {"kind": "hf", "key": e["key"], "params_b": e["params_b"], "repo_id": ent.get("repo_id"), "local_path": _entry_local_path(e)}
            ent = next((g for g in GGUF_MODELS if g.get("key") == e["key"]), {})
            return {"kind": "gguf", "key": e["key"], "params_b": e["params_b"], "entry": ent}
    return None


def _local_model_option(option):
    """Return the absolute path when the picker option is a scanned local model (relative label or old absolute path)."""
    opt = _bare_option(option)
    if not opt or opt == "auto":
        return ""
    for e in LOCAL_TEXT_MODELS:
        if opt in (e["option"], e["path"]):
            return e["path"]
    return ""


def _hf_dtype_kwargs(dtype):
    """transformers 4.56+ renamed `torch_dtype` to `dtype` on from_pretrained."""
    try:
        major, minor = (int(part) for part in transformers.__version__.split(".")[:2])
        if (major, minor) >= (4, 56):
            return {"dtype": dtype}
    except Exception:
        pass
    return {"torch_dtype": dtype}


def _hf_compute_dtype():
    """bf16 where the GPU supports it; Gemma/Qwen logits overflow in fp16."""
    if torch.cuda.is_available() and torch.cuda.is_bf16_supported():
        return torch.bfloat16
    return torch.float16


def _hf_max_memory(reserve=3 * 1024 ** 3):
    """GPU budget for device_map='auto', leaving headroom for activations and KV cache."""
    try:
        free_bytes = torch.cuda.mem_get_info()[0]
    except Exception:
        return None
    budget = max(int(free_bytes) - reserve, 768 * 1024 ** 2)
    return {torch.cuda.current_device(): budget, "cpu": psutil.virtual_memory().available}


def _vision_size(width, height, max_pixels=1024 * 1024):
    """Target (w, h) for references above ~1 megapixel, else None. Vision encoders cost about 1k tokens per megapixel, and every token also slows each generated token."""
    if width * height <= max_pixels:
        return None
    scale = (max_pixels / (width * height)) ** 0.5
    return max(32, round(width * scale)), max(32, round(height * scale))


def _free_vram(keep=None, needed=10 ** 30):
    """Unload ComfyUI's models (least recently used first) until `needed` bytes are free."""
    try:
        import comfy.model_management as model_management
        import comfy.model_prefetch
        # ComfyUI drops its sampling buffers only between nodes; a node that renders and then writes would keep gigabytes of them
        comfy.model_prefetch.cleanup_prefetch_queues()
        model_management.reset_cast_buffers()
        keep_loaded = []
        if keep is not None:
            keep_loaded = [m for m in model_management.current_loaded_models if m.model is keep]
        model_management.free_memory(needed, model_management.get_torch_device(), keep_loaded=keep_loaded)
        if needed >= 10 ** 30:
            model_management.free_memory(needed, torch.device("cpu"))
        model_management.soft_empty_cache()
    except Exception:
        pass
    gc.collect()
    try:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


_GGUF_VALUE_SIZE = {0: 1, 1: 1, 2: 2, 3: 2, 4: 4, 5: 4, 6: 4, 7: 1, 10: 8, 11: 8, 12: 8}


def _gguf_skip(f, vtype):
    if vtype == 8:
        f.seek(struct.unpack("<Q", f.read(8))[0], 1)
    elif vtype == 9:
        elem = struct.unpack("<I", f.read(4))[0]
        count = struct.unpack("<Q", f.read(8))[0]
        if elem == 8:
            for _ in range(count):
                f.seek(struct.unpack("<Q", f.read(8))[0], 1)
        else:
            f.seek(_GGUF_VALUE_SIZE[elem] * count, 1)
    else:
        f.seek(_GGUF_VALUE_SIZE[vtype], 1)


def _gguf_read(f, vtype):
    if vtype == 8:
        return f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")
    if vtype == 9:
        elem = struct.unpack("<I", f.read(4))[0]
        return [_gguf_read(f, elem) for _ in range(struct.unpack("<Q", f.read(8))[0])]
    fmt = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}[vtype]
    return struct.unpack(fmt, f.read(struct.calcsize(fmt)))[0]


def _gguf_metadata(path):
    """Read GGUF metadata without mapping the tensor data."""
    stat = os.stat(path)
    return _read_gguf_metadata(str(path), stat.st_mtime_ns, stat.st_size)


@functools.lru_cache(maxsize=16)
def _read_gguf_metadata(path, _changed, _size):
    meta = {}
    needed = None
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            return meta
        f.read(4)
        f.read(8)
        count = struct.unpack("<Q", f.read(8))[0]
        for _ in range(count):
            key = f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")
            vtype = struct.unpack("<I", f.read(4))[0]
            if needed is not None and key not in needed:
                _gguf_skip(f, vtype)
                continue
            value = _gguf_read(f, vtype)
            meta[key] = value
            if key == "general.architecture":
                needed = {f"{value}.{k}" for k in (
                    "block_count", "attention.head_count", "attention.head_count_kv",
                    "embedding_length", "attention.key_length", "attention.value_length",
                    "attention.sliding_window", "nextn_predict_layers",
                )}
                needed.add("tokenizer.chat_template")
            if needed is not None and needed <= meta.keys():
                break
    return meta


def _gguf_expert_bytes(path):
    """Bytes of the MoE expert weights in each layer of a GGUF, in layer order; empty for a dense model."""
    with open(path, "rb") as f:
        if f.read(4) != b"GGUF":
            return []
        f.read(4)
        tensors, count = struct.unpack("<QQ", f.read(16))
        alignment = 32
        for _ in range(count):
            key = f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")
            vtype = struct.unpack("<I", f.read(4))[0]
            if key == "general.alignment":
                alignment = _gguf_read(f, vtype)
            else:
                _gguf_skip(f, vtype)
        infos = []
        for _ in range(tensors):
            name = f.read(struct.unpack("<Q", f.read(8))[0]).decode("utf-8", "replace")
            dims = struct.unpack("<I", f.read(4))[0]
            f.seek(8 * dims + 4, 1)
            infos.append((struct.unpack("<Q", f.read(8))[0], name))
        data = -(-f.tell() // alignment) * alignment
    infos.sort()
    # a tensor runs to where the next one starts
    ends = [offset for offset, _ in infos[1:]] + [path.stat().st_size - data]
    layers = {}
    for (offset, name), end in zip(infos, ends):
        found = re.match(r"blk\.(\d+)\.ffn_(?:up|down|gate|gate_up)_(?:ch|)exps", name)
        if found:
            layers[int(found.group(1))] = layers.get(int(found.group(1)), 0) + end - offset
    return [layers.get(index, 0) for index in range(max(layers) + 1)] if layers else []


def _gguf_kv_profile(path):
    """Return (layers, kv bytes per token, swa window or None) from GGUF metadata."""
    try:
        meta = _gguf_metadata(path)
        prefix = f"{meta['general.architecture']}."
        swa = meta.get(f"{prefix}attention.sliding_window")
        n_layers = int(meta[f"{prefix}block_count"])
        n_heads = int(meta[f"{prefix}attention.head_count"])
        kv_heads = meta[f"{prefix}attention.head_count_kv"]
        embd = int(meta[f"{prefix}embedding_length"])
        key_len = meta.get(f"{prefix}attention.key_length", embd // n_heads)
        value_len = meta.get(f"{prefix}attention.value_length", embd // n_heads)
        def per_layer(value):
            if isinstance(value, list):
                return [int(v) for v in value] if len(value) == n_layers else None
            return [int(value)] * n_layers
        kv_heads_l = per_layer(kv_heads)
        key_l = per_layer(key_len)
        value_l = per_layer(value_len)
        if kv_heads_l is None or key_l is None or value_l is None:
            return None
        # hybrid models (qwen35) keep a KV cache only in every interval-th layer; the others are recurrent
        interval = int(meta.get(f"{prefix}full_attention_interval", 1))
        kv_bytes = sum(kv_heads_l[i] * (key_l[i] + value_l[i]) * 2 for i in range(n_layers) if (i + 1) % interval == 0)
        return n_layers, kv_bytes, int(swa) if swa is not None else None
    except Exception:
        return None


# working buffers of llama.cpp's image encoder beyond the mmproj weights. The model itself takes the rest: with all
# layers loaded, the room the reserve leaves behind is what the encoder actually gets.
_VISION_COMPUTE = int(2.5 * 1024 ** 3)
# small VRAM the loader keeps spare; only the safety margin, so a fit one layer short still takes every layer
_VRAM_SPARE = int(512 * 1024 ** 2)


# how much room the context cache takes in each type, against f16
_KV_SCALES = {"f16": 1.0, "q8_0": 0.5, "q4_0": 0.28}


def _gguf_memory_estimate(path, n_ctx, layers, mmproj_path=None, kv="f16"):
    """Approximate VRAM needed for the GPU-resident part of a GGUF model."""
    weights = path.stat().st_size
    extra = mmproj_path.stat().st_size + _VISION_COMPUTE if mmproj_path is not None else 0
    profile = _gguf_kv_profile(path)
    if profile is None:
        return weights + extra + _VRAM_SPARE
    n_layers, kv_per_token, swa = profile
    if swa is not None:
        kv_bytes = kv_per_token * (min(n_ctx, swa) * 0.95 + n_ctx * 0.05)
    else:
        kv_bytes = kv_per_token * n_ctx
    kv_bytes *= _KV_SCALES.get(kv, 1.0)
    if layers == 0:
        return extra + _VRAM_SPARE
    fraction = 1.0 if layers < 0 else min(1.0, max(0.0, layers / n_layers))
    return (weights + kv_bytes) * fraction + extra + _VRAM_SPARE


def _gguf_layers_that_fit(path, n_ctx, mmproj_path=None, kv="f16"):
    """The most layers of a GGUF that fit the free VRAM, the rest running on the CPU; 0 when not even the vision file and one layer fit."""
    profile = _gguf_kv_profile(path)
    try:
        free = torch.cuda.mem_get_info()[0]
    except Exception:
        return 0
    if profile is None:
        return 0
    n_layers = profile[0]
    return next((layers for layers in range(n_layers, 0, -1) if _gguf_memory_estimate(path, n_ctx, layers, mmproj_path, kv) <= free), 0)


def _gpu_budget_bytes():
    try:
        total = torch.cuda.get_device_properties(0).total_memory
    except Exception:
        return 0
    return max(int(total) - 2 * 1024 ** 3, 1024 ** 3)


def _auto_batch(budget):
    if budget >= 12 * 1024 ** 3:
        return 2048, 512
    if budget >= 8 * 1024 ** 3:
        return 1024, 256
    return 512, 128


def _auto_gguf_fit(path, mmproj_path, budget):
    profile = _gguf_kv_profile(path)
    if profile is None:
        return None
    _, kv_per_token, swa = profile
    weights = path.stat().st_size
    extra = mmproj_path.stat().st_size if mmproj_path is not None else 0
    # the most context that keeps everything on the card: pictures and long requests then need no reload to fit. Above 16k it
    # must also leave the image encoder its working room and the desktop its share, or layers would spill to the CPU
    reserve = (_VISION_COMPUTE if mmproj_path is not None else 0) + 1024 ** 3
    for ctx in (32768, 24576, 16384, 12288, 8192, 6144, 4096):
        for kind in ("f16", "q8_0", "q4_0"):
            kv = kv_per_token * (min(ctx, swa) * 0.95 + ctx * 0.05) if swa is not None else kv_per_token * ctx
            if weights + kv * _KV_SCALES[kind] + extra + (reserve if ctx > 16384 else 0) <= budget:
                return {"context_size": ctx, "gpu_layers": -1, "kv_cache_type": kind, "offload_kqv": True}
    return None


def _auto_gguf_settings(entry, mmproj_path=None):
    budget = _gpu_budget_bytes()
    path = _find_gguf(entry, download=False)
    fit = _auto_gguf_fit(path, mmproj_path, budget) if path is not None and budget > 0 else None
    if fit is None:
        return {}
    batch, ubatch = _auto_batch(budget)
    return {"batch_size": batch, "ubatch_size": ubatch, "swa_full": False, "flash_attn": "auto", **fit}


def _auto_gguf_path_settings(path, mmproj=None):
    budget = _gpu_budget_bytes()
    batch, ubatch = _auto_batch(budget)
    return {"batch_size": batch, "ubatch_size": ubatch, "swa_full": False, "flash_attn": "auto", **(_auto_gguf_fit(path, mmproj, budget) or {})}


def _dir_params_b(path):
    """Parameter count in billions from the safetensors bytes of an HF model directory (bf16 weights)."""
    path = Path(str(path or ""))
    if not path.is_dir():
        return None
    total = sum(f.stat().st_size for f in path.glob("*.safetensors") if "mtp" not in f.name.lower())
    return round(total / 2 / 1e9, 1) if total else None


def _safetensors_params_b(resolved, src=""):
    return (resolved or {}).get("params_b") or _dir_params_b((resolved or {}).get("local_path") or src)


def _auto_safetensors_settings(resolved, src=""):
    budget = _gpu_budget_bytes()
    params_b = _safetensors_params_b(resolved, src)
    if not params_b or budget <= 0:
        return {}
    if params_b * 2.0 * 1024 ** 3 <= budget * 0.85:
        return {"quantization": "auto"}
    if params_b * 1.35 * 1024 ** 3 + 2 * 1024 ** 3 <= budget * 0.95:
        return {"quantization": "q8"}
    return {"quantization": "q4"}


def _gguf_vision_handler(name):
    low = (name or "").lower()
    if "gemma-4" in low or "gemma4" in low:
        return "Gemma4ChatHandler"
    if "gemma-3" in low or "gemma3" in low:
        return "Gemma3ChatHandler"
    if "qwen2.5" in low or "qwen25" in low:
        return "Qwen25VLChatHandler"
    if "qwen3.5" in low or "qwen3.6" in low or "qwen35" in low:
        return "Qwen35ChatHandler"
    # Mistral's vision models render their own chat template
    if "ministral" in low or "mistral" in low or "pixtral" in low:
        return "GenericMTMDChatHandler"
    return "Qwen3VLChatHandler"


def _vision_options(handler_name):
    """llama.cpp asks for at least 1024 tokens per picture with the Qwen-VL family, and warns on every load without them.
    The generic handler takes the model's own chat template when given none."""
    if handler_name == "GenericMTMDChatHandler":
        return {"chat_format": None}
    return {"image_min_tokens": 1024} if handler_name.startswith("Qwen") else {}


def _gguf_chat_format(name):
    low = (name or "").lower()
    if "gemma" in low:
        return "gemma"
    if "llama" in low:
        return "llama-3"
    if "ministral" in low or "mistral" in low:
        return "mistral-instruct"
    if "qwen" in low or "heretic" in low or "phi" in low:
        return "chatml"
    return None


def _gguf_no_room(path, reason):
    """A writer GGUF that does not fit stops the run: a slower or smaller stand-in would hide the cause."""
    message = (f"[Samurai Forge] the writer {path.name} does not fit: {reason}. Free VRAM (close other GPU programs or unload models), "
               "lower the writer context size, or pick a smaller model or quant such as the Q4 or the 4B.")
    say(message, "error")
    raise RuntimeError(message)


def _scanned_ggufs():
    return [m["path"] for m in LOCAL_TEXT_MODELS if (m.get("path") or "").lower().endswith(".gguf")]


def _find_gguf(entry, download=True):
    """The entry's GGUF file: on disk, or downloaded on first use."""
    filename = next(iter(((entry or {}).get("quant_files") or {}).values()), "")
    if not filename:
        return None
    base_dir = _entry_dir(entry)
    if (base_dir / filename).is_file():
        return base_dir / filename
    found = next((Path(path) for path in _scanned_ggufs() if Path(path).name == filename), None)
    if found is not None or not download or not entry.get("repo_id"):
        return found
    say(f"downloading {filename} into {base_dir} (first use).")
    return Path(hf_hub_download(repo_id=entry["repo_id"], filename=filename, local_dir=_model_dir(entry)))


def _paired_mmproj(directory, gguf_path):
    """The mmproj in a folder that shares the longest name start with the model, so models side by side each get their own."""
    model = gguf_path.name.lower()
    shared = lambda candidate: len(os.path.commonprefix([model, candidate.name.lower().removeprefix("mmproj-")]))
    return max(sorted(directory.glob("*mmproj*.gguf")), key=shared, default=None)


def _find_mmproj(gguf_path, entry):
    names = []
    if (entry or {}).get("mmproj_file"):
        names.append(entry["mmproj_file"])
    dirs = [gguf_path.parent]
    for path in _scanned_ggufs():
        parent = Path(path).parent
        if parent not in dirs:
            dirs.append(parent)
    for directory in dirs:
        for name in names:
            candidate = directory / name
            if candidate.is_file():
                return candidate
        if (candidate := _paired_mmproj(directory, gguf_path)) is not None:
            return candidate
    return None


def _local_mmproj(gguf_path, entry):
    name = (entry or {}).get("mmproj_file")
    if name:
        candidate = gguf_path.parent / name
        if candidate.is_file():
            return candidate
    return _paired_mmproj(gguf_path.parent, gguf_path)


def _resolve_mmproj(gguf_path, entry, override=""):
    """Pick the mmproj for a vision GGUF: override, matching catalog file, HF download, then any local."""
    if override:
        path = Path(override)
        if not path.is_file():
            raise ValueError(f"[Samurai Forge] mmproj_path does not exist: {path}")
        return path
    name = (entry or {}).get("mmproj_file")
    if name:
        candidate = gguf_path.parent / name
        if candidate.is_file():
            return candidate
    repo_id = (entry or {}).get("repo_id")
    if repo_id and name:
        try:
            return Path(hf_hub_download(repo_id=repo_id, filename=name, local_dir=gguf_path.parent))
        except Exception as exc:
            raise ValueError(f"[Samurai Forge] Could not download mmproj '{name}' from {repo_id}: {exc}") from exc
    return _find_mmproj(gguf_path, entry)


def _gguf_target(option):
    """(catalog entry, gguf path) for a picker option: scanned local file (relative label or absolute path) or catalog model."""
    text = str(option or "")
    local = _local_model_option(text) or (text if text.lower().endswith(".gguf") and Path(text).is_file() else "")
    if local:
        return None, Path(local)
    resolved = _resolve_model_entry(text)
    entry = resolved.get("entry") if resolved else None
    path = _find_gguf(entry, download=False) if entry else None
    return entry, path


def _option_for_key(key):
    for entry in HERETIC_MODEL_ENTRIES:
        if entry.get("key") == key:
            return entry.get("option")
    return None


LOCAL_HEADER = "────── local models (on disk, ready) ──────"
REMOTE_HEADER = "────── not downloaded (fetched on first use) ──────"
MODEL_OPTIONS = (
    ["connected clip", LOCAL_HEADER]
    + [f"[gguf] {option}" for option in LOCAL_GGUF_OPTIONS]
    + [f"[safetensors] {option}" for option in LOCAL_SAFETENSORS_OPTIONS]
    + [REMOTE_HEADER]
    + [f"[gguf] {option}" for option in REMOTE_GGUF_OPTIONS]
    + [f"[safetensors] {option}" for option in REMOTE_SAFETENSORS_OPTIONS]
)
say(
    f"{len(LOCAL_GGUF_OPTIONS)} local GGUF and {len(LOCAL_SAFETENSORS_OPTIONS)} local safetensors models ready; "
    f"{len(REMOTE_GGUF_OPTIONS) + len(REMOTE_SAFETENSORS_OPTIONS)} catalog models would download on first use."
)


def _check_not_header(option):
    if option in (LOCAL_HEADER, REMOTE_HEADER):
        raise ValueError("[Samurai Forge] that picker entry is a section header; choose a model below it.")


def _default_model_option():
    """The recommended writer, the 9B GGUF, local or fetched on first use; the 9B safetensors without llama.cpp."""
    key = "gguf_qwen38_9b_distill_heretic_q4" if importlib.util.find_spec("llama_cpp") is not None else "hf_qwen38_9b_distill_heretic"
    label = _option_for_key(key)
    return next((option for option in MODEL_OPTIONS if _bare_option(option.split("] ", 1)[-1]) == label), MODEL_OPTIONS[0])


_DEFAULT_MODEL = _default_model_option()


def _parse_model_option(option):
    text = str(option or "")
    if text == "connected clip":
        return "connected clip", "auto", "auto"
    if text.startswith("[safetensors] "):
        return "safetensors", text[len("[safetensors] "):], "auto"
    if text.startswith("[gguf] "):
        return "GGUF", "auto", text[len("[gguf] "):]
    return "safetensors", text, "auto"


_KV_TYPE_VALUES = {"f16": 1, "q8_0": 8, "q5_1": 7, "q5_0": 6, "q4_1": 3, "q4_0": 2}


def _kv_type_value(name):
    return _KV_TYPE_VALUES.get(str(name).lower(), 1)


def _display_model(name, source):
    """Re-check local availability at run time so the report never shows a stale widget label."""
    bare = _bare_option(name)
    if _local_model_option(bare) or Path(bare).exists():
        return f"[LOCAL] {bare}"
    resolved = _resolve_model_entry(bare)
    if source == "GGUF":
        entry = resolved.get("entry") if resolved else None
        return f"[LOCAL] {bare}" if entry and _gguf_is_local(entry) else f"[DOWNLOAD] {bare}"
    local = (resolved or {}).get("local_path") or ""
    repo = (resolved or {}).get("repo_id") or ""
    if local or (repo and (_download_dir(resolved) / "config.json").is_file()):
        return f"[LOCAL] {bare}"
    return f"[DOWNLOAD] {bare}"


def _settings_report(settings):
    source = settings.get("source", "safetensors")
    if source == "GGUF":
        return (
            f"GGUF {_display_model(settings.get('gguf_model'), 'GGUF')} | "
            f"ctx {settings.get('context_size')} | gpu_layers {settings.get('gpu_layers')} | "
            f"kv {settings.get('kv_cache_type')} | batch {settings.get('batch_size')}/{settings.get('ubatch_size')}"
        )
    if source == "safetensors":
        return f"safetensors {_display_model(settings.get('safetensors_model'), 'safetensors')} | quant {settings.get('quantization')}"
    return "connected clip | no model loaded"


def _recommend_settings(data):
    _check_not_header(data.get("model", ""))
    source, safetensors_model, gguf_model = _parse_model_option(data.get("model", ""))
    quantization = data.get("quantization", "auto")
    settings = {
        "source": source, "safetensors_model": safetensors_model, "gguf_model": gguf_model,
        "quantization": quantization,
    }
    if source == "GGUF":
        entry, path = _gguf_target(gguf_model)
        mmproj = _local_mmproj(path, entry) if path is not None else None
        if entry is None and path is not None:
            settings.update(_auto_gguf_path_settings(path, mmproj))
        elif entry is not None:
            settings.update(_auto_gguf_settings(entry, mmproj))
    elif source == "safetensors":
        settings.update(_auto_safetensors_settings(_resolve_model_entry(safetensors_model), _local_model_option(safetensors_model)))
    for key, value in (
        ("context_size", 16384), ("gpu_layers", -1), ("batch_size", 2048), ("ubatch_size", 512),
        ("kv_cache_type", "f16"), ("offload_kqv", True), ("swa_full", False), ("flash_attn", "auto"),
    ):
        settings.setdefault(key, value)
    return settings


def _test_settings(data):
    _check_not_header(data.get("model", ""))
    source, safetensors_model, gguf_model = _parse_model_option(data.get("model", ""))
    quantization = data.get("quantization", "auto")
    if source == "connected clip":
        return {"ok": True, "message": "connected clip is verified when the Load Image Model node runs.", "settings": {}}
    if source == "GGUF":
        return _test_gguf(gguf_model)
    return _test_safetensors(safetensors_model, quantization)


def _test_gguf(option):
    entry, path = _gguf_target(option)
    if path is None:
        return {"ok": False, "message": "model is not downloaded yet; run it once, then test."}
    mmproj = _local_mmproj(path, entry)
    plan = _auto_gguf_path_settings(path, mmproj) if entry is None else _auto_gguf_settings(entry, mmproj)
    ctx = int(plan.get("context_size", 16384))
    kv = plan.get("kv_cache_type", "f16")
    layers = int(plan.get("gpu_layers", -1))
    batch = int(plan.get("batch_size", 2048))
    ubatch = int(plan.get("ubatch_size", 512))
    candidates = [(ctx, kv)]
    for fallback_ctx in (12288, 8192, 6144, 4096):
        if fallback_ctx < ctx:
            candidates.append((fallback_ctx, kv))
    for fallback_kv in ("q8_0", "q4_0"):
        if fallback_kv != kv:
            candidates.append((ctx, fallback_kv))
    handler = None
    if mmproj is not None:
        try:
            from llama_cpp import llama_chat_format
            handler_name = _gguf_vision_handler(f"{path.name} {(entry or {}).get('name', '')}")
            handler_cls = getattr(llama_chat_format, handler_name, None)
            if handler_cls is not None:
                handler = handler_cls(mmproj_path=str(mmproj), verbose=False, **_vision_options(handler_name))
        except Exception:
            handler = None
    from llama_cpp import Llama
    _free_vram()
    last_error = ""
    for test_ctx, test_kv in candidates[:4]:
        kwargs = {
            "model_path": str(path),
            "n_ctx": test_ctx,
            "n_batch": min(batch, test_ctx),
            "n_ubatch": min(ubatch, min(batch, test_ctx)),
            "n_gpu_layers": layers,
            "offload_kqv": True,
            "swa_full": False,
            "type_k": _kv_type_value(test_kv),
            "type_v": _kv_type_value(test_kv),
            "use_mmap": True,
            "verbose": False,
        }
        if handler is not None:
            kwargs["chat_handler"] = handler
        try:
            llm = Llama(**kwargs)
            llm.close()
            return {
                "ok": True,
                "message": f"loaded {path.name} at {test_ctx} tokens, kv {test_kv}, gpu_layers {layers}.",
                "settings": {
                    "context_size": test_ctx, "kv_cache_type": test_kv, "gpu_layers": layers,
                    "batch_size": batch, "ubatch_size": ubatch, "offload_kqv": True,
                    "swa_full": False, "flash_attn": "auto",
                },
            }
        except Exception as exc:
            last_error = str(exc)
            gc.collect()
    return {"ok": False, "message": last_error or "context creation failed"}


def _load_hf_model(src, load_kwargs):
    """Load with the vision class when the config has one (text-only prompts work there too), else as a causal LM."""
    try:
        return AutoVision.from_pretrained(src, **load_kwargs)
    except ValueError as exc:
        if "Unrecognized configuration class" not in str(exc):
            raise
    return AutoModelForCausalLM.from_pretrained(src, **load_kwargs)


def _test_safetensors(option, quantization):
    resolved = _resolve_model_entry(option)
    src = (resolved or {}).get("local_path") or (resolved or {}).get("repo_id") or _local_model_option(option)
    path = Path(src) if src else None
    if path is None or not path.exists():
        return {"ok": False, "message": "model is not downloaded yet; run it once, then test."}
    if not path.is_dir():
        return {"ok": False, "message": "single-file encoders are verified on first generation."}
    plan = _auto_safetensors_settings(resolved, src)
    quant = plan.get("quantization") or ("q4" if quantization in ("auto", "fp16", "") else quantization)
    dtype = _hf_compute_dtype()
    quant_cfg = None
    if quant in ("q8", "q4"):
        quant_cfg = BitsAndBytesConfig(
            load_in_8bit=(quant == "q8"),
            load_in_4bit=(quant == "q4"),
            bnb_4bit_quant_type="nf4",
            bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=dtype,
            llm_int8_enable_fp32_cpu_offload=True,
        )
    kwargs = {"quantization_config": quant_cfg, "device_map": "auto", **_hf_dtype_kwargs(dtype)}
    max_memory = _hf_max_memory()
    if max_memory is not None:
        kwargs["max_memory"] = max_memory
    _free_vram()
    try:
        model = _load_hf_model(str(path), kwargs)
        del model
        gc.collect()
        torch.cuda.empty_cache()
        return {"ok": True, "message": f"loaded {path.name} in {quant}.", "settings": {"quantization": quant}}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def _scan_configs(data):
    scope = data.get("scope", "all local")
    configs = {}
    lines = []
    if scope == "all local":
        for entry in GGUF_MODELS:
            path = _find_gguf(entry, download=False)
            if path is None:
                continue
            key = entry.get("key") or path.stem
            mmproj = _local_mmproj(path, entry)
            cfg = _auto_gguf_settings(entry, mmproj)
            cfg.update({"source": "GGUF", "gguf_model": _option_for_key(key) or key, "safetensors_model": "auto"})
            configs[key] = cfg
            lines.append(f"{key}: {_settings_report(cfg)}")
        for option in LOCAL_SAFETENSORS_OPTIONS:
            local = _local_model_option(option)
            if local and not Path(local).is_dir():
                continue
            cfg = _auto_safetensors_settings(_resolve_model_entry(option), local)
            cfg.update({"source": "safetensors", "safetensors_model": option, "gguf_model": "auto"})
            key = _bare_option(option)
            configs[key] = cfg
            lines.append(f"{key}: {_settings_report(cfg)}")
        lines.append(f"not downloaded: {len(REMOTE_GGUF_OPTIONS)} GGUF, {len(REMOTE_SAFETENSORS_OPTIONS)} safetensors catalog models (they fetch on first use).")
    else:
        cfg = _recommend_settings(data)
        configs[cfg["source"]] = cfg
        lines.append(_settings_report(cfg))
    if not lines:
        lines.append("No local models found. Download a model first or use 'selected'.")
    return {"report": "\n".join(lines), "configs": configs}


class SAMURAI_Model:
    CATEGORY = "🔮 Samurai Forge/Prompts"
    RETURN_TYPES = ("SAMURAI_MODEL", "STRING")
    RETURN_NAMES = ("MODEL", "REPORT")
    FUNCTION = "build"
    DESCRIPTION = "Samurai Forge model and runtime settings. One picker for clip / safetensors / GGUF; everything else is configured for the current GPU automatically."

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "model": (MODEL_OPTIONS, {"default": _DEFAULT_MODEL, "tooltip": "What to run. The list is split into local models (on disk or in the HF cache, ready to use; [LOCAL Q4/Q8] names the GGUF quants present) and [DOWNLOAD] catalog models that fetch on first use."}),
                "quantization": (QUANT_OPTIONS, {"default": "auto", "tooltip": "Quantization. auto picks the best local option for this GPU."}),
                "context_size": ("INT", {"default": 0, "min": 0, "max": 262144, "step": 512, "tooltip": "GGUF context length. 0 = auto (largest that fits, 16k first)."}),
                "local_model_path": ("STRING", {"default": "", "multiline": True, "tooltip": "Optional local safetensors dir/file or GGUF file; overrides the picker."}),
                "mmproj_path": ("STRING", {"default": "", "tooltip": "Optional mmproj (.gguf) for GGUF image/video mode."}),
            },
            "optional": {
                "clip": ("CLIP", {"tooltip": "Connected ComfyUI text encoder. Required when model is 'connected clip'."}),
            },
        }

    def build(self, model, quantization, context_size, local_model_path, mmproj_path, clip=None, **kwargs):
        _check_not_header(model)
        source, safetensors_model, gguf_model = _parse_model_option(model)
        local = (local_model_path or "").strip()
        if local:
            if not Path(local).exists():
                raise ValueError(f"[Samurai Forge] local_model_path does not exist on this machine: {local}")
            source = "GGUF" if local.lower().endswith(".gguf") else "safetensors"
            if source == "GGUF":
                gguf_model = local
            else:
                safetensors_model = local
        settings = {
            "source": source,
            "safetensors_model": safetensors_model,
            "gguf_model": gguf_model,
            "quantization": quantization,
            "local_model_path": local_model_path,
            "mmproj_path": mmproj_path,
            "clip": clip,
        }
        if source == "GGUF":
            entry, path = _gguf_target(gguf_model)
            mmproj = _local_mmproj(path, entry) if path is not None else None
            if entry is None and path is not None:
                settings.update(_auto_gguf_path_settings(path, mmproj))
            elif entry is not None:
                settings.update(_auto_gguf_settings(entry, mmproj))
        elif source == "safetensors":
            settings.update(_auto_safetensors_settings(_resolve_model_entry(safetensors_model), _local_model_option(safetensors_model) or local))
        for key, value in (
            ("context_size", 16384), ("gpu_layers", -1), ("batch_size", 2048), ("ubatch_size", 512),
            ("kv_cache_type", "f16"), ("offload_kqv", True), ("swa_full", False), ("flash_attn", "auto"),
        ):
            settings.setdefault(key, value)
        if int(context_size) > 0:
            settings["context_size"] = int(context_size)
        if source == "GGUF":
            entry, path = _gguf_target(gguf_model)
            if entry is not None and path is None:
                say(f"{gguf_model} is not local; it will download on first use.")
        elif source == "safetensors":
            resolved = _resolve_model_entry(safetensors_model)
            repo = (resolved or {}).get("repo_id") or ""
            local = (resolved or {}).get("local_path") or ""
            if repo and not local and not (_download_dir(resolved) / "config.json").is_file():
                say(f"{safetensors_model} is not local; it will download on first use.")
        if source == "connected clip":
            if clip is None:
                raise ValueError("[Samurai Forge] model is 'connected clip' but no CLIP input is connected.")
            try:
                clip.tokenize("test")
            except Exception as exc:
                raise ValueError(f"[Samurai Forge] connected CLIP failed to tokenize: {exc}") from exc
        report = _settings_report(settings)
        say(f"model: {report}")
        return (settings, report)


try:
    import asyncio
    from aiohttp import web
    from server import PromptServer

    @PromptServer.instance.routes.post("/samuraiforge/test")
    async def _samuraiforge_test(request):
        data = await request.json()
        return web.json_response(await asyncio.to_thread(_test_settings, data))

    @PromptServer.instance.routes.post("/samuraiforge/scan")
    async def _samuraiforge_scan(request):
        data = await request.json()
        return web.json_response(await asyncio.to_thread(_scan_configs, data))

    @PromptServer.instance.routes.get("/samuraiforge/writer_models/repo")
    async def _samuraiforge_writer_repo(request):
        try:
            repo = _repo_id(request.query.get("repo", ""))
            files = await asyncio.to_thread(lambda: HfApi().list_repo_files(repo))
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=400)
        ggufs = [name for name in files if name.endswith(".gguf")]
        return web.json_response({"repo": repo, "quants": [name for name in ggufs if "mmproj" not in name.lower()],
                                  "mmproj": [name for name in ggufs if "mmproj" in name.lower()],
                                  "safetensors": any(name.endswith(".safetensors") for name in files) and "config.json" in files})

    @PromptServer.instance.routes.post("/samuraiforge/writer_models/add")
    async def _samuraiforge_writer_add(request):
        data = await request.json()
        try:
            option = _add_user_model(_repo_id(data.get("repo", "")), data.get("file", ""), data.get("mmproj", ""))
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"option": option, "options": MODEL_OPTIONS})
except Exception:
    pass


def _repo_id(text):
    """owner/name from a repo id or a huggingface.co link."""
    repo = re.sub(r"^https?://(?:www\.)?huggingface\.co/", "", text.strip()).split("/tree/")[0].split("/blob/")[0].strip("/")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError("[Samurai Forge] give a Hugging Face repo as owner/name or its huggingface.co link.")
    return repo


def _add_user_model(repo, file, mmproj):
    """Save a picked GGUF quant (with its vision file) or a safetensors repo as a writer model of this user, and list it."""
    name = Path(file).name
    if file and not (name.endswith(".gguf") and "/" not in file):
        raise ValueError("[Samurai Forge] pick one .gguf file from the top of the repo.")
    found = re.search(r"(?i)\b(q[4-8])", name)
    quant = found[1].lower() if found else "q8"
    item = {"key": f"user_{re.sub(r'[^a-z0-9]+', '_', (repo + ('/' + name if file else '')).lower())}", "repo_id": repo,
            "label": f"{name.removesuffix('.gguf') if file else repo.split('/')[1]} [your model]"}
    kind = "gguf" if file else "hf"
    if file:
        item.update(base_dir="LLM/GGUF", quant_files={quant: name}, avail_match=[name.removesuffix(".gguf")],
                    **({"mmproj_file": Path(mmproj).name} if mmproj else {}))
    section = "gguf_models" if file else "heretic_hf_models"
    if all(entry["key"] != item["key"] for entry in USER_MODELS.setdefault(section, [])):
        USER_MODELS[section].append(item)
        data_store.folder()
        data_store.write_json(USER_MODELS_PATH, USER_MODELS)
        (GGUF_MODELS if file else HERETIC_MODELS).append(item)
        entry = _catalog_entry(item, kind)
        HERETIC_MODEL_ENTRIES.append(entry)
        label, is_local = _entry_label(entry)
        option = f"[{'gguf' if file else 'safetensors'}] {label}"
        # the widget lists share this list, so the pick shows without a restart
        MODEL_OPTIONS.insert(MODEL_OPTIONS.index(REMOTE_HEADER) if is_local else len(MODEL_OPTIONS), option)
    return next(option for option in MODEL_OPTIONS if _bare_option(option.split("] ", 1)[-1]) == item["label"])


_REASONING_OPENER = re.compile(r"(?i)^(?:the user|let me|we need|we should|okay|hmm|wait|first,|key facts|request:|"
                               r"this is|the request|so,|alright|breakdown|analy[sz]e|looking at)")


_NOTES = re.compile(r"(?i)\b(the user|let me|i (?:see|only|need|will|should|can)|we (?:need|should)|key facts|the request|hmm|wait|actually|so,|okay,)\b")


def _drop_reasoning(text):
    """A chat model that thinks into the answer opens with its notes; drop those until the scene starts."""
    text = (text or "").strip()
    if not _REASONING_OPENER.match(text):
        return text
    sentences = re.split(r"(?<=[.!?])\s+", text)
    while sentences and len(sentences) > 1 and _NOTES.search(sentences[0]):
        sentences.pop(0)
    out = " ".join(sentences).strip()
    return out if out != text else text


def _api_kind(url, kind):
    return "anthropic" if kind == "anthropic" or kind == "auto" and "anthropic" in (url or "").lower() else "chat completions"


def _api_endpoint(url, kind, target):
    base = (url or "").strip().rstrip("/")
    if not base:
        raise ValueError("[Samurai Forge] set the API endpoint URL.")
    for suffix in ("/chat/completions", "/messages", "/models"):
        if base.endswith(suffix):
            base = base[:-len(suffix)]
            break
    return base + ("/" if base.endswith("/v1") else "/v1/") + target


def _api_headers(kind, key):
    headers = {"Content-Type": "application/json"}
    if kind == "anthropic":
        if key:
            headers["x-api-key"] = key
        headers["anthropic-version"] = "2023-06-01"
    elif key:
        headers["Authorization"] = f"Bearer {key}"
    return headers


class ApiBusy(ValueError):
    """The server answered that it cannot serve right now: starting, stopping or overloaded."""


class ApiUnreachable(ValueError):
    """The endpoint did not answer at all: refused, reset, timed out, dropped mid-answer."""


class _SameHostRedirects(urllib.request.HTTPRedirectHandler):
    """Follows a redirect on the same host only: another server gets neither the key nor a request."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        old, new = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(newurl)
        if old.hostname != new.hostname or (old.scheme, new.scheme) == ("https", "http"):
            raise ValueError("[Samurai Forge] the API endpoint redirects to another address; enter that address itself if you trust it.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_api_open = urllib.request.build_opener(_SameHostRedirects).open


def _https_address(url, timeout=10):
    """The https address an http endpoint sends its callers to, when it is on the same host; asked without the key."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "http":
        return ""
    connection = http.client.HTTPConnection(parts.hostname, parts.port, timeout=timeout)
    try:
        connection.request("POST", parts.path, b"{}", {"Content-Type": "application/json"})
        answer = connection.getresponse()
        target = urllib.parse.urljoin(url, answer.getheader("Location") or "") if answer.status in (301, 302, 307, 308) else ""
    except (OSError, http.client.HTTPException):
        return ""
    finally:
        connection.close()
    moved = urllib.parse.urlsplit(target)
    return target if moved.scheme == "https" and moved.hostname == parts.hostname else ""


def _streamed(response, heard=None):
    """A streamed chat completion put together into the shape of a whole one; the console is told how much has come in, never what.
    `heard(thinking, text)` gets each piece as it comes and ends the answer by returning True."""
    content, reasoning, refusal, ended = [], [], [], None
    told = time.monotonic()
    for raw in response:
        if heard is None and time.monotonic() - told >= 15:
            told = time.monotonic()
            say(f"API writer: {len(''.join(reasoning).split())} words of thinking and {len(''.join(content).split())} of answer so far.")
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:") or line == "data: [DONE]":
            continue
        chunk = json.loads(line[5:])
        if chunk.get("error"):
            return chunk
        choice = (chunk.get("choices") or [{}])[0]
        delta = choice.get("delta") or {}
        content.append(delta.get("content") or "")
        reasoning.append(delta.get("reasoning_content") or delta.get("reasoning") or "")
        refusal.append(delta.get("refusal") or "")
        ended = choice.get("finish_reason") or ended
        if heard and (reasoning[-1] or content[-1]) and heard(reasoning[-1], content[-1]):
            break
    return {"choices": [{"finish_reason": ended, "message": {"content": "".join(content), "reasoning_content": "".join(reasoning), "refusal": "".join(refusal)}}]}


def _api_detail(exc):
    """The API's own error message; any other reply is not repeated, so the endpoint cannot be used to read pages."""
    try:
        data = json.loads(exc.read().decode("utf-8", "replace"))
    except ValueError:
        return "the reply is not an API error"
    data = data if isinstance(data, dict) else {}
    error = data.get("error") or data.get("message") or data.get("detail") or "no message"
    # a validation error says what was wrong in a list beside its title (Venice) or in place of it (FastAPI)
    listed = error if isinstance(error, list) else data.get("issues")
    reasons = [str(entry.get("message") or entry.get("msg")) for entry in listed if isinstance(entry, dict) and (entry.get("message") or entry.get("msg"))] if isinstance(listed, list) else []
    title = [] if isinstance(error, list) else [str(error.get("message") or "no message" if isinstance(error, dict) else error)]
    return ": ".join(title + ["; ".join(reasons)] if reasons else title or ["no message"])[:1200]


def _api_post(url, kind, key, payload, timeout=900, heard=None):
    """The endpoint's answer. A streamed request gives up after `timeout` seconds without a byte; a whole one only gets its answer at the end."""
    require_secure_url(url, key)
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=_api_headers(kind, key), method="POST")
    try:
        with _api_open(request, timeout=timeout) as response:
            if payload.get("stream") and "text/event-stream" in (response.headers.get("Content-Type") or ""):
                data = _streamed(response, heard)
                if data.get("error"):
                    error = data["error"]
                    raise ValueError(f"[Samurai Forge] API error: {error.get('message') if isinstance(error, dict) else error}")
                return data
            body = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        # urllib follows a redirect for a GET only
        target = _https_address(url) if exc.code in (301, 302, 307, 308) else ""
        if target:
            return _api_post(target, kind, key, payload, timeout, heard)
        # the server answered, so the endpoint is alive: the request or the key is wrong
        detail = _api_detail(exc)
        raise (ApiBusy if exc.code in (429, 502, 503, 504) else ValueError)(f"[Samurai Forge] API request failed ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        # a server that redirects hangs up on a large request before its answer can be read
        target = _https_address(url) if isinstance(exc.reason, ConnectionError) else ""
        if target:
            return _api_post(target, kind, key, payload, timeout, heard)
        raise ApiUnreachable(f"[Samurai Forge] cannot reach the API endpoint: {exc.reason}") from exc
    except (ConnectionError, TimeoutError, OSError) as exc:
        raise ApiUnreachable(f"[Samurai Forge] the API endpoint dropped the connection: {exc}") from exc
    try:
        data = json.loads(body)
    except ValueError as exc:
        raise ValueError("[Samurai Forge] the endpoint did not return JSON; check the address.") from exc
    if isinstance(data, dict) and data.get("error"):
        error = data["error"]
        message = error.get("message") if isinstance(error, dict) else error
        raise ValueError(f"[Samurai Forge] API error: {message}")
    return data


# a server that swaps models or restarts is asked again for about a minute
API_PAUSES = (3, 6, 10, 15, 25)


def _api_waiting(post, stop):
    """`post()` on a thread of its own, so `stop()` can raise while the answer is awaited; a request left behind times out by itself."""
    done = {}

    def run():
        try:
            done["data"] = post()
        except Exception as error:
            done["error"] = error
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    began = told = time.monotonic()
    while worker.is_alive():
        worker.join(.5)
        stop()
        if time.monotonic() - told >= 60:
            told = time.monotonic()
            say(f"still waiting for the API writer's answer ({told - began:.0f} s); Stop ends the wait.")
    if "error" in done:
        raise done["error"]
    return done["data"]


def _api_ask(url, kind, key, payload, pause, stop=lambda: None, timeout=900, heard=None):
    """`_api_post` for a server that may be busy; `pause(seconds)` waits between the tries and may raise to stop,
    and `stop()` is called while an answer is awaited and may raise to stop too."""
    for seconds in API_PAUSES:
        try:
            return _api_waiting(lambda: _api_post(url, kind, key, payload, timeout, heard), stop)
        except ApiBusy as error:
            say(f"the API server is busy or restarting, asking again in {seconds} s.", "warn")
            pause(seconds, error)
    return _api_waiting(lambda: _api_post(url, kind, key, payload, timeout, heard), stop)


def _reasoning_fields(kind, level):
    """What to add to a request for this reasoning level, best first; a server that rejects one gets the next, then none."""
    if level in (None, "", "provider default"):
        return []
    if kind == "anthropic":
        return [{"thinking": {"type": "disabled"}}] if level == "off" else [{"thinking": {"type": "adaptive"}, "output_config": {"effort": level}}]
    if level != "off":
        return [{"reasoning_effort": level}]
    # local servers switch thinking off through the chat template, hosted ones through the effort
    return [{"reasoning_effort": "none", "chat_template_kwargs": {"enable_thinking": False}}, {"reasoning_effort": "none"}]


def _ask_with_reasoning(url, kind, key, payload, level):
    for fields in [*_reasoning_fields(kind, level), {}]:
        try:
            return _api_ask(url, kind, key, {**payload, **fields}, _pause_run, comfy.model_management.throw_exception_if_processing_interrupted,
                            180 if payload["stream"] else 900)
        except ValueError as error:
            if not fields or not re.search(r"\((400|422)\)", str(error)):
                raise
            say(f"the API did not take reasoning {level}: {error}", "warn")


def _pause_run(seconds, _error):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        comfy.model_management.throw_exception_if_processing_interrupted()
        time.sleep(.5)


def _api_models(url, key, kind):
    require_secure_url(url, key)
    kind = _api_kind(url, kind)
    # a model list is a plain GET
    endpoint = _api_endpoint(url, kind, "models")
    request = urllib.request.Request(endpoint, headers=_api_headers(kind, key), method="GET")
    try:
        with _api_open(request, timeout=60) as response:
            data = json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        detail = _api_detail(exc)
        raise ValueError(f"[Samurai Forge] could not load models ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise ValueError(f"[Samurai Forge] cannot reach the API endpoint: {exc.reason}") from exc
    items = data.get("data") if isinstance(data, dict) else data
    if isinstance(items, dict):
        items = items.get("data") or items.get("models") or []
    models = []
    for item in items if isinstance(items, list) else []:
        name = item.get("id") or item.get("name") or item.get("model") if isinstance(item, dict) else item
        if name and name not in models:
            models.append(str(name))
    return sorted(models), kind


try:
    @PromptServer.instance.routes.post("/samuraiforge/api/models")
    async def _samuraiforge_api_models(request):
        data = await request.json()
        try:
            url = data.get("url", "")
            stored = _api_profiles.env_key(url, _api_profiles.is_loopback(request)) if data.get("from_env") else _api_profiles.key_for_url(data.get("profile", ""), url)
            models, kind = await asyncio.to_thread(_api_models, url, data.get("key", "") or stored, data.get("type", "auto"))
        except Exception as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"models": models, "kind": kind})
except Exception:
    pass


class SAMURAI_PromptEnhancer:
    # a dict keeps the loaded writer between calls (one writer run makes several); None unloads it after every call
    resident = None
    # the writer several jobs of one run share (a Director's plan, prompts and checks); None outside such a run
    held = None





    # ------------------------------------------------------------------ #
    # Model lifecycle: unload after the prompt has been generated
    # ------------------------------------------------------------------ #
    def _release(self, llm=None):
        if llm is not None:
            try:
                llm.close()
            except Exception:
                pass
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()

    # ------------------------------------------------------------------ #
    # Generation dispatch
    # ------------------------------------------------------------------ #
    def _generate(self, full_prompt, system_prompt, user_prompt, mode, engine, model_name, quantization, context_size, gpu_layers, batch_size, ubatch_size, kv_cache_type, offload_kqv, swa_full, flash_attn, max_tokens, creativity, num_beams, image, image2, image3, video, frame_count, seed, clip, local_model_path, mmproj_path, disable_thinking, auto_retry, min_chars=20, thinking_budget=0, converse=None, api=None):
        if api and api.get("llm_backend") == "api":
            return self._generate_api(system_prompt=system_prompt, user_prompt=user_prompt, mode=mode, image=image, image2=image2,
                                      image3=image3, video=video, frame_count=frame_count, max_tokens=max_tokens,
                                      creativity=creativity, api=api)
        # max_tokens caps the whole reply; thinking_budget is the share of it the reasoning may take, the answer keeps a quarter
        thinking_budget = 0 if disable_thinking else min(int(thinking_budget), int(max_tokens) * 3 // 4)
        try:
            if engine == "gguf":
                return self._generate_gguf(
                    full_prompt=full_prompt, system_prompt=system_prompt, user_prompt=user_prompt,
                    mode=mode, model_name=model_name, quantization=quantization,
                    context_size=context_size, gpu_layers=gpu_layers, batch_size=batch_size, ubatch_size=ubatch_size,
                    kv_cache_type=kv_cache_type, offload_kqv=offload_kqv, swa_full=swa_full,
                    flash_attn=flash_attn,
                    max_tokens=max_tokens, creativity=creativity, num_beams=num_beams, seed=seed,
                    image=image, image2=image2, image3=image3, video=video, frame_count=frame_count,
                    local_model_path=local_model_path, mmproj_path=mmproj_path,
                    disable_thinking=disable_thinking, auto_retry=auto_retry, min_chars=min_chars, thinking_budget=thinking_budget, converse=converse,
                )
            return self._generate_text_encoder(
                full_prompt=full_prompt, system_prompt=system_prompt, user_prompt=user_prompt,
                mode=mode, model_name=model_name, quantization=quantization,
                max_tokens=max_tokens, creativity=creativity, num_beams=num_beams,
                image=image, image2=image2, image3=image3, video=video, frame_count=frame_count,
                seed=seed, clip=clip, local_model_path=local_model_path,
                disable_thinking=disable_thinking, auto_retry=auto_retry, min_chars=min_chars, thinking_budget=thinking_budget,
            )
        finally:
            # with the writer still open there is nothing to give back, and a collection takes a third of a second in a full ComfyUI
            if not self.resident:
                gc.collect()
                if torch.cuda.is_available():
                    torch.cuda.empty_cache()

    def _generate_api(self, system_prompt, user_prompt, mode, image, image2, image3, video, frame_count,
                      max_tokens, creativity, api):
        model = (api.get("api_model_custom") or "").strip() or (api.get("api_model") or "").strip()
        if not model or model == "auto":
            raise ValueError("[Samurai Forge] pick a model from the API list or enter a custom model name.")
        url, key = api.get("api_url", ""), api.get("api_key", "")
        kind = _api_kind(url, api.get("api_type", "auto"))
        images = self._mode_images(mode, image, image2, image3, video, frame_count) if mode != "text_only" else []
        data_urls = [self._pil_data_url(im) for im in images]
        user_prompt = (user_prompt or "").rstrip() + "\n\nAnswer now with the final prompt text only, no preamble, no analysis."
        # streamed, so an endpoint that sends nothing for three minutes counts as gone instead of holding the run
        payload = {"model": model, "stream": kind != "anthropic"}
        if creativity != "normal":
            payload["temperature"] = sampling.API_TEMPERATURE[creativity]
        if kind == "anthropic":
            # Anthropic needs an answer limit and thinks only when asked; an OpenAI-style server keeps its own limit, which
            # a reasoning model's thinking does not run out of
            payload["max_tokens"] = int(max_tokens)
            payload["system"] = system_prompt
            payload["messages"] = [{"role": "user", "content": [{"type": "text", "text": user_prompt}] +
                                    [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": data_url.split(",", 1)[1]}}
                                     for data_url in data_urls]}]
        else:
            payload["messages"] = [{"role": "system", "content": system_prompt},
                                   {"role": "user", "content": user_prompt if not data_urls else
                                    [{"type": "text", "text": user_prompt}] +
                                    [{"type": "image_url", "image_url": {"url": data_url}} for data_url in data_urls]}]
        say(f"external writer: {kind} model {model}" + (f" with {len(images)} image(s)" if images else ""))
        data = _ask_with_reasoning(_api_endpoint(url, kind, "messages" if kind == "anthropic" else "chat/completions"), kind, key, payload,
                                   api.get("api_reasoning"))
        if kind == "anthropic":
            parts = data.get("content") or []
            text = _drop_reasoning("".join(part.get("text", "") for part in parts if isinstance(part, dict) and part.get("type") == "text").strip())
            ended = data.get("stop_reason")
        else:
            choice = (data.get("choices") or [{}])[0]
            message, ended = choice.get("message") or {}, choice.get("finish_reason")
            content = message.get("content")
            if message.get("refusal"):
                raise ValueError(f"[Samurai Forge] the API model refused: {str(message['refusal'])[:300]}")
            text = (_drop_reasoning("".join(part.get("text", "") for part in content if isinstance(part, dict)).strip()) if isinstance(content, list)
                    else _drop_reasoning((content or "").strip()) or (message.get("reasoning_content") or "").strip())
        # an empty or refused answer fails the run here instead of passing on as a prompt
        if not text:
            raise ValueError(f"[Samurai Forge] the API model returned no text (stop reason: {ended or 'none given'}).")
        if any(text.lower().startswith(marker) for marker in REFUSAL_MARKERS):
            raise ValueError(f"[Samurai Forge] the API model refused: {text[:300]}")
        return text

    # ------------------------------------------------------------------ #
    # GGUF / llama.cpp engine
    # ------------------------------------------------------------------ #
    def _generate_gguf(self, full_prompt, system_prompt, user_prompt, mode, model_name, quantization, context_size, gpu_layers, batch_size, ubatch_size, kv_cache_type, offload_kqv, swa_full, flash_attn, max_tokens, creativity, num_beams, seed, image, image2, image3, video, frame_count, local_model_path, mmproj_path, disable_thinking, auto_retry, min_chars=20, thinking_budget=0, converse=None):
        entry = None
        gguf_path = None
        eff_local = (local_model_path or "").strip() or _local_model_option(model_name)
        if not eff_local and str(model_name).lower().endswith(".gguf") and Path(str(model_name)).is_file():
            eff_local = str(model_name)
        if eff_local and str(eff_local).lower().endswith(".gguf"):
            gguf_path = Path(str(eff_local))
        if gguf_path is None and str(model_name).lower() in ("", "auto"):
            # nothing chosen: use a GGUF that is already on disk, never a repository
            local = [path for path in _scanned_ggufs() if path]
            preferred = next((path for path in local if "distill" in path.lower()), local[0] if local else "")
            if preferred:
                gguf_path = Path(preferred)
        if gguf_path is not None:
            # a catalog model picked by its file on disk still gets what belongs to it, such as its vision file
            entry = next((item for item in GGUF_MODELS if gguf_path.name in (item.get("quant_files") or {}).values()), None)
        if gguf_path is None:
            resolved = _resolve_model_entry(model_name) if (model_name and model_name != "auto") else None
            if resolved is None:
                raise ValueError(f"[Samurai Forge] GGUF model '{model_name}' is not in the catalog and was not found in the model folders on this machine.")
            entry = resolved.get("entry") if resolved.get("kind") == "gguf" else None
            if entry is None:
                raise ValueError(f"[Samurai Forge] '{model_name}' is a safetensors catalog entry; pick a [gguf] option for the GGUF engine.")
            gguf_path = _find_gguf(entry)
        if gguf_path is None:
            raise ValueError("[Samurai Forge] No GGUF model selected / available. Put the .gguf in a scanned models dir (text_encoders / LLM / gguf) or set local_model_path.")

        images = self._mode_images(mode, image, image2, image3, video, frame_count) if mode != "text_only" else []
        mmproj = _resolve_mmproj(gguf_path, entry, mmproj_path) if images else None
        if images and mmproj is None:
            raise ValueError("[Samurai Forge] Vision GGUF needs an mmproj file next to the model (e.g. mmproj-F16.gguf). Put one in the same folder, set mmproj_path, or switch mode to text_only.")

        from llama_cpp import Llama
        from llama_cpp import _logger as llama_log

        # llama.cpp warns about a '</s>' token typed wrong in some GGUF vocabularies and fixes it itself, and prints a find_slot line
        # for every batch of drafted tokens it takes back; both bury the progress of the writer
        llama_log.add_log_filters(["control-looking token", "find_slot: non-consecutive token position"])

        n_ctx = max(512, int(context_size))
        # three characters per token over-counts English, so the real request always fits the context it gets
        estimated = len(full_prompt) // 3 + len(images) * 1100 + int(max_tokens) + 512
        if estimated > n_ctx:
            n_ctx = -(-estimated // 1024) * 1024
            say(f"this request needs about {estimated} tokens; context raised from {int(context_size)} to {n_ctx} so nothing is cut off.")

        kv_type = _kv_type_value(kv_cache_type)
        flash_types = {"auto": -1, "on": 1, "off": 0}
        flash_type = flash_types.get(flash_attn, flash_types["auto"])
        n_batch = min(max(64, int(batch_size)), n_ctx)
        n_ubatch = max(32, min(int(ubatch_size), n_batch))

        llama_kwargs = {
            "model_path": str(gguf_path),
            "n_ctx": n_ctx,
            "n_batch": n_batch,
            "n_ubatch": n_ubatch,
            "n_gpu_layers": int(gpu_layers),
            "offload_kqv": bool(offload_kqv),
            "swa_full": bool(swa_full),
            "type_k": kv_type,
            "type_v": kv_type,
            "use_mmap": True,
            "verbose": False,
        }
        llama_parameters = inspect.signature(Llama.__init__).parameters
        supports_flash = "flash_attn_type" in llama_parameters
        if supports_flash:
            llama_kwargs["flash_attn_type"] = flash_type
        metadata = _gguf_metadata(gguf_path)
        architecture = str(metadata.get("general.architecture", ""))
        if metadata.get(f"{architecture}.nextn_predict_layers") and "speculative" in llama_parameters:
            # llama.cpp drafts with the file's multi-token-prediction head and checks every drafted token: the same sampling,
            # written faster (the 9B on a 3080 Laptop: 49 -> 72 tok/s)
            from llama_cpp.llama_speculative import SpecConfig, SpeculativeType
            llama_kwargs["speculative"] = SpecConfig(spec_type=SpeculativeType.DRAFT_MTP, draft_n_max=2)
        # a writer kept open for several calls loads its vision file with it: the first picture call then never reloads the model to make room
        if not images and isinstance(self.resident, dict) and "tokenizer.chat_template" in metadata:
            mmproj = Path(mmproj_path) if mmproj_path and Path(mmproj_path).is_file() else _find_mmproj(gguf_path, entry)
        vision = None
        if mmproj is not None:
            from llama_cpp import llama_chat_format
            model_name_lower = f"{gguf_path.name} {(entry or {}).get('name', '')}".lower()
            handler_name = _gguf_vision_handler(model_name_lower)
            # newer Qwen releases keep the 3.5 architecture under other names; only its handler opens a reasoning block, or closes it
            # up front with thinking off. Any other leaves the choice to the model, which can then reason for a thousand tokens.
            if architecture.startswith("qwen35"):
                handler_name = "Qwen35ChatHandler"
            handler_cls = getattr(llama_chat_format, handler_name, None)
            if handler_cls is None and images:
                raise ValueError(f"[Samurai Forge] this llama-cpp-python build has no {handler_name}; upgrade llama-cpp-python for this vision architecture.")
            switch = {"enable_thinking": not disable_thinking} if handler_name in ("Qwen35ChatHandler", "Gemma4ChatHandler") else {}
            vision = (str(mmproj), bool(disable_thinking)) if handler_cls is not None else None
        elif "tokenizer.chat_template" not in metadata:
            chat_format = _gguf_chat_format(f"{gguf_path.name} {(entry or {}).get('name', '')}")
            if chat_format:
                llama_kwargs["chat_format"] = chat_format
        # one writer job (a plan, a part's prompt) asks several times: the same model with the same settings stays open between its calls.
        # A model with its own chat template answers text calls without the vision file, so that one is added when the first pictures come.
        kept = self.resident.get("gguf") if isinstance(self.resident, dict) else None
        key = (str(gguf_path), int(gpu_layers), bool(offload_kqv), bool(swa_full), kv_type, flash_type, n_batch, n_ubatch,
               None if "tokenizer.chat_template" in metadata else bool(images), llama_kwargs.get("chat_format"))
        # a model whose context was cut to fit the card stays as long as this request still fits it: loading again would cut it the same
        llm = kept[2] if kept and kept[0] == key and kept[1] >= (estimated if getattr(kept[2], "samuraiforge_cut", False) else n_ctx) else None
        attached = getattr(llm, "samuraiforge_vision", None)
        if images and llm is not None and (attached or ("",))[0] != vision[0] and llama_kwargs["n_gpu_layers"] != 0 and torch.cuda.is_available() \
                and torch.cuda.mem_get_info()[0] < mmproj.stat().st_size + _VISION_COMPUTE:
            llm = None
        if kept and llm is None:
            self._release(llm=self.resident.pop("gguf")[2])
        if llm is None:
            cut = False
            if llama_kwargs["n_gpu_layers"] != 0:
                try:
                    free_bytes = torch.cuda.mem_get_info()[0]
                except Exception:
                    free_bytes = 0
                required = _gguf_memory_estimate(gguf_path, n_ctx, llama_kwargs["n_gpu_layers"], mmproj, kv_cache_type)
                if free_bytes < required:
                    # ComfyUI counts its own cache as free and then unloads too little: when that is not enough, everything goes
                    for needed in (int(required), 10 ** 30):
                        _free_vram(needed=needed)
                        try:
                            free_bytes = torch.cuda.mem_get_info()[0]
                        except Exception:
                            free_bytes = 0
                        if free_bytes >= required:
                            break
                    # the context cache gives way before any layer does: a layer on the CPU slows the writer far more than a
                    # smaller or 8-bit cache does
                    if free_bytes < required and llama_kwargs["n_gpu_layers"] < 0:
                        for ctx in (n_ctx, 24576, 16384, 12288):
                            if not estimated <= ctx <= n_ctx:
                                continue
                            need = _gguf_memory_estimate(gguf_path, ctx, -1, mmproj, "q8_0")
                            if need <= free_bytes:
                                n_ctx, required, kv_cache_type, cut = ctx, need, "q8_0", True
                                llama_kwargs.update(n_ctx=ctx, n_batch=min(n_batch, ctx), type_k=_kv_type_value("q8_0"), type_v=_kv_type_value("q8_0"))
                                say(f"{free_bytes / 2**30:.1f} GB of VRAM is free: the context cache is {ctx} tokens in 8 bit so every layer stays on the GPU.")
                                break
                    experts = _gguf_expert_bytes(gguf_path) if free_bytes < required and llama_kwargs["n_gpu_layers"] < 0 else []
                    if experts and "n_cpu_moe" in llama_parameters:
                        # a MoE writer keeps only the expert weights of its first layers in RAM: each token reads just the few experts
                        # it routes to, so it stays fast while attention and the KV cache stay on the GPU
                        moved = 0
                        while moved < len(experts) and required - sum(experts[:moved]) > free_bytes:
                            moved += 1
                        llama_kwargs["n_cpu_moe"] = moved
                        say(f"{gguf_path.name} needs about {required / 2**30:.1f} GB and {free_bytes / 2**30:.1f} GB is free: "
                            f"the experts of {moved} of its {len(experts)} layers stay in system RAM.")
                    elif free_bytes < required:
                        # a writer a little too big keeps its last layers in system RAM: slower, same text
                        layers = _gguf_layers_that_fit(gguf_path, n_ctx, mmproj, kv_cache_type) if llama_kwargs["n_gpu_layers"] < 0 else 0
                        if not layers:
                            _gguf_no_room(gguf_path, f"it needs about {required / 2**30:.1f} GB of VRAM and {free_bytes / 2**30:.1f} GB is free")
                        llama_kwargs["n_gpu_layers"] = layers
                        say(f"{gguf_path.name} needs about {required / 2**30:.1f} GB and {free_bytes / 2**30:.1f} GB is free: {layers} of its layers run on the GPU, the rest on the CPU.", "warn")

            say(f"loading {gguf_path.name} ({gguf_path.stat().st_size / 1024 ** 3:.1f} GB){' with its vision file' if vision else ''}...")
            loading = time.time()
            try:
                llm = Llama(**llama_kwargs)
            except (RuntimeError, ValueError) as exc:
                _gguf_no_room(gguf_path, f"llama.cpp could not load it with a {n_ctx}-token context ({exc})")
            say(f"GGUF ready in {time.time() - loading:.1f}s: ctx {n_ctx}, gpu_layers {llama_kwargs['n_gpu_layers']}, kv {kv_cache_type}.")
            if llm.metadata.get("tokenizer.ggml.model") == "llama":
                # llama-cpp-python drops the space in front of every streamed word of these vocabularies (Bielik, Mistral, Llama 2)
                vocabulary = llm._model
                llm.tokenizer_.detokenize = lambda tokens, prev_tokens=None, special=False: b"".join(vocabulary.token_to_piece(token, special) for token in tokens)
            llm.samuraiforge_cut = cut
            attached = None
            if isinstance(self.resident, dict):
                self.resident["gguf"] = (key, n_ctx, llm)
        if vision and (attached != vision if images else attached is None):
            if llm.chat_handler is not None:
                llm.chat_handler.close()
            llm.chat_handler = handler_cls(mmproj_path=str(mmproj), verbose=False, **_vision_options(handler_name), **switch)
            llm.samuraiforge_vision = vision
        if bool(images) != getattr(llm, "samuraiforge_pictures", bool(images)):
            # what the last call left in the context holds pictures and this one does not, or the other way round
            llm.reset()
        llm.samuraiforge_pictures = bool(images)

        model_label_lower = f"{gguf_path.name} {(entry or {}).get('name', '')}".lower()
        gemma4 = "gemma-4" in model_label_lower or "gemma4" in model_label_lower
        chat_template = llm.metadata.get("tokenizer.chat_template") if not images else None
        user_text_value = user_prompt or full_prompt
        if images and gemma4:
            # the vision chat handler renders its own template: fold the system turn into the user turn and ask for no thought channel
            if (system_prompt or "").strip():
                user_text_value = f"{system_prompt.strip()}\n\n{user_text_value}".strip()
            if disable_thinking:
                user_text_value += "\n\nIMPORTANT: Return the final prompt directly. Do not use a thought channel. Do not write reasoning."
        if images:
            content = [{"type": "text", "text": user_text_value}]
            content.extend({"type": "image_url", "image_url": {"url": self._pil_data_url(p)}} for p in images)
        else:
            content = user_text_value
        messages = []
        if (system_prompt or "").strip() and not (images and gemma4):
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": content})
        if converse is not None:
            try:
                return converse(self._json_turn(llm, chat_template, max_tokens))
            finally:
                # a writer kept open for the whole write (its steps) stays open, as for a plain call
                if not (isinstance(self.resident, dict) and self.resident.get("gguf", (None, 0, None))[2] is llm):
                    self._release(llm=llm)
        completion_kwargs = {"max_tokens": max_tokens, "seed": seed, **sampling.llama(gguf_path.name, not disable_thinking, creativity)}
        # older llama-cpp-python builds lack reasoning_budget
        supported = inspect.signature(llm.create_completion if chat_template else llm.create_chat_completion).parameters
        if chat_template:
            # The model's own template with thinking disabled (empty think block / primed thought channel) is the
            # reliable non-thinking mode; llama.cpp adds BOS itself, so the template gets an empty bos_token.
            prompt_text = render_jinja_template(
                [messages], chat_template=chat_template, add_generation_prompt=True, bos_token="", eos_token="",
                enable_thinking=not disable_thinking,
            )[0][0]
            completion_kwargs["prompt"] = prompt_text
            used = len(llm.tokenize(prompt_text.encode("utf-8"), add_bos=True, special=True))
            # on a small context a long reply limit gives way, as long as a full prompt still fits
            room = n_ctx - used
            if min(int(max_tokens), 2048) <= room < int(max_tokens):
                max_tokens = completion_kwargs["max_tokens"] = room
                thinking_budget = min(thinking_budget, room * 3 // 4)
            if used + int(max_tokens) > n_ctx:
                raise ValueError(f"[Samurai Forge] the request is {used} tokens and the reply may need {int(max_tokens)} more, but the context is {n_ctx}. "
                                 "Raise context_size, lower max_tokens, or shorten the request; the writer must see all of it.")
            completion_kwargs["stop"] = ["<|im_end|>", "<turn|>", "<end_of_turn>", "<|eot_id|>", "<|end|>"]
        else:
            completion_kwargs["messages"] = messages
            if disable_thinking and "reasoning_budget" in supported:
                completion_kwargs["reasoning_budget"] = 0

        if thinking_budget and "reasoning_budget" in supported:
            template = llm.metadata.get("tokenizer.chat_template") or ""
            tags = ("<think>", "</think>") if "<think>" in template else ("<|channel>thought", "<channel|>") if "<|channel>" in template else None
            if tags:
                # llama.cpp closes the reasoning block itself once the budget is spent, and the answer follows
                completion_kwargs.update(reasoning_budget=thinking_budget, reasoning_start=tags[0], reasoning_end=tags[1],
                                         reasoning_budget_message="\nThat is enough planning. Now the finished answer.\n",
                                         # the Qwen vision handler renders the prompt itself and opens the block there
                                         reasoning_start_in_prompt=completion_kwargs["prompt"].rstrip().endswith(tags[0]) if chat_template
                                         else bool(images) and handler_name == "Qwen35ChatHandler")

        def attempt(seed_value):
            import comfy.utils as comfy_utils
            kwargs = dict(completion_kwargs)
            kwargs["seed"] = seed_value
            kwargs["stream"] = True
            started = time.time()
            progress = comfy_utils.ProgressBar(max_tokens)
            parts, tokens = [], 0
            if chat_template:
                stream = llm.create_completion(**kwargs)
            else:
                stream = llm.create_chat_completion(**kwargs)
            say(f"GGUF reading the request{', pictures included' if images else ''}...")
            with _writer_console("reasoning" if not disable_thinking else "writing") as console:
                for chunk in stream:
                    choice = (chunk.get("choices") or [{}])[0]
                    if chat_template:
                        piece = choice.get("text") or ""
                    else:
                        piece = (choice.get("delta") or {}).get("content") or ""
                    if piece:
                        parts.append(piece)
                        tokens += 1
                        console.update(1)
                        if "</think>" in piece or "<channel|>" in piece:
                            console.set_description("[Samurai Forge] writer writing", refresh=False)
                        if tokens % 8 == 0:
                            progress.update_absolute(min(tokens, max_tokens), max_tokens)
                    used = (chunk.get("usage") or {}).get("completion_tokens")
                    if used:
                        tokens = used
            progress.update_absolute(max_tokens, max_tokens)
            elapsed = time.time() - started
            say(f"GGUF generated {tokens} tokens in {elapsed:.1f}s ({tokens / max(elapsed, 0.01):.1f} tok/s, reading included).")
            # a template that opens the reasoning block in the prompt leaves the reply without its opening tag: an unclosed one is all thought
            opened = chat_template and completion_kwargs["prompt"].rstrip().endswith("<think>")
            return ("<think>" if opened else "") + "".join(parts).strip()

        try:
            enhanced = _generate_checked(attempt, seed, min_chars, auto_retry)
        except ValueError as exc:
            if images and "mmproj" in str(exc).lower():
                expected = (entry or {}).get("mmproj_file") or "mmproj-*.gguf"
                raise ValueError(f"[Samurai Forge] Vision GGUF could not load mmproj '{mmproj}'. It must match the text model {gguf_path.name}. Download {expected} next to the model or set mmproj_path.") from exc
            raise
        finally:
            if not (isinstance(self.resident, dict) and self.resident.get("gguf", (None, 0, None))[2] is llm):
                self._release(llm=llm)
        return enhanced

    def _json_turn(self, llm, chat_template, max_tokens):
        """turn(messages, schema, seed) on a loaded model: the next reply, without reasoning, as JSON that fits the schema; without one, as written."""
        from llama_cpp import LlamaGrammar
        import comfy.utils as comfy_utils
        stops = ["<|im_end|>", "<turn|>", "<end_of_turn>", "<|eot_id|>", "<|end|>"]
        # a reply is far shorter than this; a looping one must not run on, grammar sampling is slow
        limit = min(max_tokens, 3072)

        def generate(call, budget, loops=True, **kwargs):
            # streamed so the progress bar moves and cancelling the queue stops the writer
            progress = comfy_utils.ProgressBar(budget)
            parts, finish, started = [], None, time.time()
            with _writer_console("revising") as console:
                for count, chunk in enumerate(call(max_tokens=budget, stream=True, **kwargs), 1):
                    choice = chunk["choices"][0]
                    parts.append(choice.get("text") or choice.get("delta", {}).get("content") or "")
                    finish = choice.get("finish_reason") or finish
                    progress.update_absolute(min(count, budget), budget)
                    console.update(1)
                    if loops and not count % 64 and _hard_loop("".join(parts)):
                        finish = "loop"
                        break
            say(f"writer pass: {len(parts)} tokens in {time.time() - started:.1f}s.")
            return "".join(parts), finish

        def turn(messages, schema, seed, think=0, creativity="normal", tools=None):
            """`think` tokens of reasoning come first when the model has a chat template; the answer after them is held to the schema.
            With `tools` it is the model's next tool call, in its own format where it has one."""
            # JSON repeats its field names: under a presence penalty a writer drops them
            kwargs = {**sampling.llama(llm.model_path, bool(think), creativity), **({"presence_penalty": 0.0} if schema or tools else {}), "seed": seed}
            native = bool(tools) and tool_calls.native(chat_template)
            if tools and not native:
                messages = tool_calls.plain(messages, tools)
            if chat_template:
                prompt = render_jinja_template([messages], tools=tools if native else None, chat_template=chat_template, add_generation_prompt=True, bos_token="", eos_token="",
                                               enable_thinking=bool(think), reasoning_effort="low" if think else "none")[0][0]
                if think:
                    # Gemma thinks between tags of its own; closed with another model's it goes on thinking in the reply
                    begin, end, gap = ("<|channel>thought", "<channel|>", "") if "<|channel>" in chat_template else ("<think>", "</think>", "\n\n")
                    prompt = prompt if prompt.rstrip().endswith(begin) else prompt + begin + "\n"
                    thought, _ = generate(llm.create_completion, think, prompt=prompt, stop=[end, *stops], **kwargs)
                    prompt += thought.rstrip() + "\n" + end + gap
                call, request = llm.create_completion, {"prompt": prompt, "stop": [*stops, *tool_calls.STOPS] if native else stops}
            else:
                call, request = llm.create_chat_completion, {"messages": messages}
            # grammar sampling writes about a third as fast, so the first try is free text; one that does not fit is written
            # again under the grammar. A reply that repeats itself is dropped and written again with another seed.
            for attempt in range(3):
                held = {"grammar": LlamaGrammar.from_json_schema(json.dumps(_all_required(schema)))} if attempt and schema else {}
                # a JSON reply repeats by its nature (four clips of one pose are twelve times the same sentence): only its length ends it
                reply, finish = generate(call, limit, not schema, **held, **request,
                                         **{**kwargs, "seed": seed + 7919 * attempt})
                if not schema and reply.strip() and finish not in ("length", "loop"):
                    return reply.strip()
                data = None if not schema or finish in ("length", "loop") else _read_reply(reply, schema)
                if data is not None:
                    return json.dumps(data, ensure_ascii=False)
                say(f"writer reply {'looped' if finish in ('length', 'loop') else 'did not fit the format'} (try {attempt + 1} of 3).")
            raise ValueError("[Samurai Forge] the writer failed one turn three times.")

        # the chat streams its replies from the same loaded model
        turn.llm, turn.chat_template = llm, chat_template
        return turn

    # ------------------------------------------------------------------ #
    # Text encoder engines (native ComfyUI CLIP route / bitsandbytes route)
    # ------------------------------------------------------------------ #
    def _generate_text_encoder(self, full_prompt, system_prompt, user_prompt, mode, model_name, quantization, max_tokens, creativity, num_beams, image, image2, image3, video, frame_count, seed, clip, local_model_path, disable_thinking, auto_retry, min_chars=20, thinking_budget=0):
        if clip is not None:
            enhanced = self._generate_with_clip(
                system_prompt=system_prompt, user_prompt=user_prompt or full_prompt, mode=mode, max_tokens=max_tokens,
                values=sampling.official(local_model_path or model_name, not disable_thinking, creativity),
                seed=seed, image=image, image2=image2, image3=image3, video=video, frame_count=frame_count,
                clip=clip, disable_thinking=disable_thinking, auto_retry=auto_retry, min_chars=min_chars,
            )
            return enhanced

        eff_local = (local_model_path or "").strip() or _local_model_option(model_name)
        if not eff_local and Path(str(model_name)).exists():
            eff_local = str(model_name)
        src = eff_local or ""
        resolved = _resolve_model_entry(model_name) if (model_name and model_name != "auto") else _resolve_model_entry("auto")
        if not src and resolved is not None and resolved.get("kind") == "hf":
            src = resolved.get("local_path") or resolved.get("repo_id") or ""
        if not src:
            raise ValueError(f"[Samurai Forge] safetensors model '{model_name}' is not in the catalog and was not found in the model folders on this machine.")
        params_b = _safetensors_params_b(resolved, src)

        quant = {"8bit": "q8", "4bit": "q4"}.get(quantization or "auto", quantization or "auto")
        if quant == "q8" and params_b and torch.cuda.is_available():
            try:
                vram = torch.cuda.get_device_properties(0).total_memory
            except Exception:
                vram = 0
            if vram and float(params_b) * 1.15 * 1024 ** 3 > vram * 0.85:
                say("q8 does not fit this GPU; using q4 instead.")
                quant = "q4"
        src_path = Path(src)
        if not src_path.exists():
            from huggingface_hub import snapshot_download
            src = snapshot_download(repo_id=src, local_dir=_model_dir(resolved))
            src_path = Path(src)

        if quant in ("q8", "q4") and not src_path.is_dir():
            say(f"{quant} quantization needs an HF model directory; loading this single file in fp16 instead.")
            quant = "auto"

        if src_path.is_dir():
            if torch.cuda.is_available():
                _free_vram()
            if (src_path / "config.json").is_file() and "qwen3_5" in (src_path / "config.json").read_text(encoding="utf-8") and importlib.util.find_spec("fla") is None:
                say("this Qwen3.5 folder runs on slow fallback kernels (3x slower than the single-file or GGUF versions). pip install flash-linear-attention in ComfyUI's environment makes it much faster.")
            if any(src_path.glob("*mtp*.safetensors")):
                say("this folder has a multi-token-prediction head: Samurai Forge Quantize Text Encoder makes a single file from it that writes about twice as fast.")
            hf_dtype = torch.float16 if quant == "fp16" else _hf_compute_dtype()
            if quant in ("auto", "q8") and params_b:
                try:
                    free_bytes = torch.cuda.mem_get_info()[0]
                except Exception:
                    free_bytes = 0
                per_param = 2.0 if quant == "auto" else 1.35
                if free_bytes and float(params_b) * per_param * 1024 ** 3 + 1.5 * 1024 ** 3 > free_bytes:
                    say(f"{'bf16' if quant == 'auto' else quant} does not fit the free VRAM; using q4 instead.")
                    quant = "q4"
            quant_cfg = None
            if quant in ("q8", "q4"):
                quant_cfg = BitsAndBytesConfig(
                    load_in_8bit=(quant == "q8"),
                    load_in_4bit=(quant == "q4"),
                    bnb_4bit_quant_type="nf4",
                    bnb_4bit_use_double_quant=True,
                    bnb_4bit_compute_dtype=hf_dtype,
                    llm_int8_enable_fp32_cpu_offload=True,
                )
            device_map = "auto"
            if quant in ("q8", "q4") and torch.cuda.is_available():
                device_map = {"": torch.cuda.current_device()}
            load_kwargs = {
                "quantization_config": quant_cfg,
                "device_map": device_map,
                "attn_implementation": "sdpa",
                **_hf_dtype_kwargs(hf_dtype),
            }
            if torch.cuda.is_available() and device_map == "auto":
                max_memory = _hf_max_memory()
                if max_memory is not None:
                    load_kwargs["max_memory"] = max_memory
            model = processor = tokenizer = None

            def _load():
                try:
                    return _load_hf_model(src, load_kwargs)
                except (TypeError, ValueError) as exc:
                    message = str(exc).lower()
                    if "attn_implementation" in message or "sdpa" in message:
                        load_kwargs.pop("attn_implementation", None)
                        return _load_hf_model(src, load_kwargs)
                    raise

            try:
                model = _load()
                device_map = getattr(model, "hf_device_map", None) or {}
                if any(str(device) in ("cpu", "disk") for device in device_map.values()):
                    say("model is partly on CPU/disk; generation will be slower (use q4 or a smaller model).")
                if not src or src == "auto":
                    raise ValueError("[Samurai Forge] Pick a writer model on the writer node or install a local GGUF; nothing is downloaded automatically.")
                processor = AutoProcessor.from_pretrained(src)
                tokenizer = AutoTokenizer.from_pretrained(src)
                conversation = []
                if (system_prompt or "").strip():
                    conversation.append({"role": "system", "content": system_prompt})
                refs = self._mode_images(mode, image, image2, image3, video, frame_count)
                if refs and getattr(processor, "image_processor", None) is None:
                    raise ValueError("[Samurai Forge] The selected safetensors model has no image processor; image/video mode needs a vision-capable model.")
                user_content = user_prompt or full_prompt
                if refs:
                    user_content = [{"type": "image", "image": r} for r in refs if r is not None]
                    user_content.append({"type": "text", "text": user_prompt or full_prompt})
                conversation.append({"role": "user", "content": user_content})
                chat = processor.apply_chat_template(conversation, tokenize=False, add_generation_prompt=True, enable_thinking=not disable_thinking)
                processed = processor(text=chat, images=[r for r in refs if r is not None] or None, return_tensors="pt")
                try:
                    model_device = model.get_input_embeddings().weight.device
                except Exception:
                    model_device = next(
                        (param.device for param in model.parameters() if param.device.type != "meta"),
                        torch.device("cuda" if torch.cuda.is_available() else "cpu"),
                    )
                if model_device.type == "meta":
                    model_device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
                allowed_inputs = set(inspect.signature(model.forward).parameters)
                prepare = getattr(model, "prepare_inputs_for_generation", None)
                if prepare is not None:
                    allowed_inputs |= set(inspect.signature(prepare).parameters)
                allowed_inputs.discard("kwargs")
                allowed_inputs.discard("model_kwargs")
                model_inputs = {
                    k: (v.to(model_device, non_blocking=True) if torch.is_tensor(v) else v)
                    for k, v in processed.items()
                    if k in allowed_inputs
                }
                stop_tokens = [tokenizer.eos_token_id]
                if getattr(tokenizer, "eot_id", None) is not None:
                    stop_tokens.append(tokenizer.eot_id)
                kwargs = {
                    "max_new_tokens": max_tokens,
                    "num_beams": num_beams,
                    "eos_token_id": stop_tokens,
                    "pad_token_id": tokenizer.pad_token_id,
                }
                if num_beams == 1:
                    values = sampling.official(local_model_path or model_name, not disable_thinking, creativity)
                    if "presence_penalty" not in inspect.signature(model.generate).parameters:
                        del values["presence_penalty"]
                    kwargs.update(do_sample=True, **values)

                input_len = model_inputs["input_ids"].shape[-1]

                class _FiniteLogits(LogitsProcessor):
                    def __call__(self, input_ids, scores):
                        return torch.nan_to_num(scores, nan=-1e4, posinf=1e4, neginf=-1e4)

                class _LoopStop(StoppingCriteria):
                    def __init__(self):
                        self.step = 0

                    def __call__(self, input_ids, scores, **kw):
                        self.step += 1
                        if self.step < 64 or self.step % 64:
                            return False
                        text = tokenizer.decode(input_ids[0, input_len:], skip_special_tokens=True)
                        return len(text) > 900 and _hard_loop(text)

                # the chat template may open the reasoning block itself, so the reply alone does not show it
                opened = chat.rstrip().endswith("<think>")
                close_ids = tokenizer.encode("</think>", add_special_tokens=False)

                class _ThinkingBudget(LogitsProcessor):
                    def __call__(self, input_ids, scores):
                        written = input_ids[0, input_len:]
                        if len(written) >= thinking_budget and not (written == close_ids[0]).any():
                            scores = torch.full_like(scores, -torch.inf)
                            scores[:, close_ids[0]] = 0
                        return scores

                kwargs["stopping_criteria"] = StoppingCriteriaList([_LoopStop()])
                kwargs["logits_processor"] = LogitsProcessorList([_FiniteLogits()])
                if thinking_budget and opened and len(close_ids) == 1:
                    kwargs["logits_processor"].append(_ThinkingBudget())

                def attempt(seed_value):
                    torch.manual_seed(seed_value)
                    started = time.time()
                    outputs = model.generate(**model_inputs, **kwargs)
                    tokens = outputs.shape[-1] - input_len
                    if tokens:
                        say(f"safetensors generated {tokens} tokens in {time.time() - started:.1f}s.")
                    return ("<think>" if opened else "") + tokenizer.decode(outputs[0, input_len:], skip_special_tokens=True)

                return _generate_checked(attempt, seed, min_chars, auto_retry)
            except RuntimeError as exc:
                if "out of memory" in str(exc).lower():
                    raise ValueError(
                        "[Samurai Forge] not enough free VRAM for this safetensors quantization. "
                        "Use q4, a smaller model, or the GGUF version."
                    ) from exc
                raise
            finally:
                del model, processor, tokenizer

        import comfy.sd
        clip_obj = None if self.resident is None else self.resident.get(src)
        if clip_obj is None and torch.cuda.is_available() and src_path.stat().st_size > torch.cuda.mem_get_info()[0] - 1.5 * 1024 ** 3:
            say(f"this writer file is {src_path.stat().st_size / 1024 ** 3:.1f} GB and only {torch.cuda.mem_get_info()[0] / 1024 ** 3:.1f} GB of VRAM is free: it streams from RAM and writes slowly. A smaller file (NVFP4, about 9 GB) or a GGUF is much faster.")
        if clip_obj is None:
            try:
                clip_obj = comfy.sd.load_clip(ckpt_paths=[src])
            except Exception as exc:
                raise ValueError(f"[Samurai Forge] ComfyUI could not load this text encoder: {exc}") from exc
            if self.resident is not None:
                self.resident[src] = clip_obj
        try:
            enhanced = self._generate_with_clip(
                system_prompt=system_prompt, user_prompt=user_prompt or full_prompt, mode=mode, max_tokens=max_tokens,
                values=sampling.official(local_model_path or model_name, not disable_thinking, creativity),
                seed=seed, image=image, image2=image2, image3=image3, video=video, frame_count=frame_count,
                clip=clip_obj, disable_thinking=disable_thinking, auto_retry=auto_retry, min_chars=min_chars,
            )
        finally:
            if self.resident is None:
                del clip_obj
                self.release()
        return enhanced

    def release(self):
        """Drop the writer: a finished writer left staged in system RAM makes the next load stream slowly."""
        import comfy.model_management
        if self.resident is not None and self.resident is SAMURAI_PromptEnhancer.held:
            return
        kept = (self.resident or {}).get("gguf")
        if kept:
            self._release(llm=kept[2])
        self.resident = None if self.resident is None else {}
        gc.collect()
        comfy.model_management.unload_all_models()
        comfy.model_management.cleanup_models()
        comfy.model_management.soft_empty_cache()

    # ------------------------------------------------------------------ #
    # Native ComfyUI CLIP generation (connected clip or locally loaded clip)
    # ------------------------------------------------------------------ #
    def _generate_with_clip(self, system_prompt, user_prompt, mode, max_tokens, values, seed, image, image2, image3, video, frame_count, clip, disable_thinking, auto_retry, min_chars=20):
        global _TOP_P_WARNED
        images = self._clip_images(mode, image, image2, image3, video, frame_count)
        # Gemma/LTX tokenizers take one [B, H, W, C] batch as `image`; Qwen tokenizers also accept an `images` list.
        tokenize_kwargs = {"min_length": 1, "thinking": not disable_thinking, "system_prompt": system_prompt or ""}
        if images:
            if all(t.shape == images[0].shape for t in images):
                tokenize_kwargs["image"] = torch.cat(images, dim=0)
            else:
                tokenize_kwargs["images"] = images
        tokens = clip.tokenize(user_prompt, **tokenize_kwargs)
        if system_prompt and system_prompt[:40] not in _tokens_text(clip, tokens):
            # this encoder's tokenizer has no chat template (Anima / ACE Qwen encoders): wrap the turns in ChatML ourselves
            chat = f"<|im_start|>system\n{system_prompt}<|im_end|>\n<|im_start|>user\n{user_prompt}<|im_end|>\n<|im_start|>assistant\n"
            if disable_thinking:
                chat += "<think>\n\n</think>\n\n"
            tokens = clip.tokenize(chat, **tokenize_kwargs)
        if images and not _tokens_have_images(tokens):
            raise ValueError("[Samurai Forge] The selected text encoder has no vision support; the provided image/video would be ignored. Connect a vision-capable encoder or use text_only.")

        effective_top_p = top_p = values["top_p"]
        if top_p < 1.0 and not _clip_top_p_supported():
            effective_top_p = 1.0
            if not _TOP_P_WARNED:
                say("ComfyUI's CLIP sampler top_p is incompatible with this torch build; using top_p=1.0 (temperature, top_k, repetition and seed still apply).")
                _TOP_P_WARNED = True

        if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] < 2 * 1024 ** 3:
            _free_vram(getattr(clip, "patcher", None))

        def run(top_p_value, seed_value):
            return clip.generate(
                tokens,
                do_sample=True,
                max_length=max_tokens,
                temperature=values["temperature"],
                top_k=values["top_k"],
                top_p=top_p_value,
                min_p=0.0,
                repetition_penalty=1.0,
                seed=seed_value,
                presence_penalty=values["presence_penalty"],
            )

        # Qwen encoders open the reasoning block in the prompt; without the tag an unfinished thought would read as the answer
        opened = "<think>" if not disable_thinking and _tokens_text(clip, tokens).rstrip().endswith("<think>") else ""

        def attempt(seed_value):
            try:
                return opened + clip.decode(run(effective_top_p, seed_value), skip_special_tokens=True)
            except AttributeError as exc:
                raise ValueError("[Samurai Forge] this text encoder cannot generate text (CLIP/T5-style encoder). Use a Qwen / Gemma LLM encoder, or a safetensors/GGUF model.") from exc
            except RuntimeError as exc:
                if effective_top_p < 1.0 and "single memory location" in str(exc):
                    say("ComfyUI's CLIP sampler hit a torch overlap error on top_p; retrying with top_p=1.0 (temperature, top_k, repetition and seed still apply).", "warn")
                    return opened + clip.decode(run(1.0, seed_value), skip_special_tokens=True)
                raise

        return _generate_checked(attempt, seed, min_chars, auto_retry)

    # ------------------------------------------------------------------ #
    # Input adapters
    # ------------------------------------------------------------------ #
    def _clip_images(self, mode, image, image2, image3, video, frame_count):
        """Build the [1, H, W, C] tensor list ComfyUI multimodal tokenizers expect."""
        if mode == "text_only":
            return []
        images = []
        for tensor in (image, image2, image3):
            if torch.is_tensor(tensor) and tensor.ndim == 4:
                images.append(tensor[:1])
            elif torch.is_tensor(tensor) and tensor.ndim == 3:
                images.append(tensor.unsqueeze(0))
        if torch.is_tensor(video) and video.ndim == 4 and video.shape[0] > 0:
            steps = min(max(1, frame_count), video.shape[0])
            idx = torch.linspace(0, video.shape[0] - 1, steps=steps).round().long()
            images.extend(video[i:i + 1] for i in idx)
        fitted = []
        for t in images:
            t = t.detach().float().cpu().clamp(0.0, 1.0)
            size = _vision_size(t.shape[2], t.shape[1])
            if size is not None:
                t = F.interpolate(t.permute(0, 3, 1, 2), size=(size[1], size[0]), mode="area").permute(0, 2, 3, 1)
            fitted.append(t)
        return fitted




    def _mode_images(self, mode, image, image2, image3, video, frame_count):
        if mode == "text_only":
            return []
        images = [self._pil_from_input(image), self._pil_from_input(image2), self._pil_from_input(image3)]
        images = [p for p in images if p is not None]
        if video is not None:
            images.extend(self._frames_from_input(video, frame_count))
        return [self._fit_for_vision(p) for p in images]

    def _fit_for_vision(self, im):
        size = _vision_size(im.width, im.height)
        if size is None:
            return im
        from PIL import Image
        return im.resize(size, Image.LANCZOS)

    def _pil_from_input(self, img):
        from PIL import Image
        if img is None:
            return None
        if isinstance(img, Image.Image):
            return img
        if torch.is_tensor(img):
            img = img.detach().float().cpu()
            if img.ndim == 4:
                img = img[0]
            arr = img.clamp(0.0, 1.0).mul(255.0).round().to(torch.uint8).numpy()
        else:
            import numpy as np
            arr = np.asarray(img)
            if arr.ndim == 4:
                arr = arr[0]
            if arr.dtype != np.uint8:
                arr = (np.clip(arr, 0.0, 1.0) * 255.0).round().astype(np.uint8)
        if arr.ndim == 2:
            arr = arr[:, :, None]
        im = Image.fromarray(arr)
        if im.mode != "RGB":
            im = im.convert("RGB")
        return im

    def _pil_data_url(self, image, max_edge=1024):
        # a full-resolution reference can be tens of megabytes as base64 and some endpoints drop the connection
        if max(image.size) > max_edge:
            image = image.copy()
            image.thumbnail((max_edge, max_edge))
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG", quality=88)
        return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")

    def _frames_from_input(self, video, frame_count):
        from PIL import Image
        frames = []
        if video is None:
            return frames
        if isinstance(video, list) and all(isinstance(f, Image.Image) for f in video):
            frames = list(video)
        elif torch.is_tensor(video) and video.ndim == 4:
            steps = min(max(1, frame_count), video.shape[0])
            idx = torch.linspace(0, video.shape[0] - 1, steps=steps).round().long()
            frames = [self._pil_from_input(video[i]) for i in idx]
        return [f for f in frames if f is not None][: max(1, frame_count)]


NODE_CLASS_MAPPINGS = {
    "SAMURAI_Model": SAMURAI_Model,
    **VFI_CLASS_MAPPINGS,
    **SAVE_CLASS_MAPPINGS,
    **LORA_CLASS_MAPPINGS,
    **LOADER_CLASS_MAPPINGS,
    **DECODE_CLASS_MAPPINGS,
    **IMAGE_CLASS_MAPPINGS,
    **PREVIEW_CLASS_MAPPINGS,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "SAMURAI_Model": "Samurai Forge Prompt Model",
    **VFI_DISPLAY_NAMES,
    **SAVE_DISPLAY_NAMES,
    **LORA_DISPLAY_NAMES,
    **LOADER_DISPLAY_NAMES,
    **DECODE_DISPLAY_NAMES,
    **IMAGE_DISPLAY_NAMES,
    **PREVIEW_DISPLAY_NAMES,
}

from .v2 import NODE_CLASS_MAPPINGS as V2_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS as V2_DISPLAY_NAMES

NODE_CLASS_MAPPINGS.update(V2_CLASS_MAPPINGS)
NODE_DISPLAY_NAME_MAPPINGS.update(V2_DISPLAY_NAMES)

# Nodes no shipped or user workflow uses, and their PROMPTFORGE aliases, are not registered any more:
# the picker only offers what the pack's pipelines actually build. The classes stay importable for the
# code paths that use them internally (the LoRA loader, the mask helper, the writer model).
_UNUSED_NODES = {
    "SAMURAI_EditLora",
    "SAMURAI_EmptyLatent",
    "SAMURAI_FrameInterpolate",
    "SAMURAI_H3Action",
    "SAMURAI_H3ContinueFrom",
    "SAMURAI_H3Continuity",
    "SAMURAI_H3Format",
    "SAMURAI_H3Generate",
    "SAMURAI_H3Idea",
    "SAMURAI_H3Modes",
    "SAMURAI_H3Parts",
    "SAMURAI_H3Performance",
    "SAMURAI_H3Preview",
    "SAMURAI_H3References",
    "SAMURAI_H3Sampling",
    "SAMURAI_H3SecondStage",
    "SAMURAI_H3Writer",
    "SAMURAI_ImageScale",
    "SAMURAI_KreaEditEncode",
    "SAMURAI_KreaEditModelPatch",
    "SAMURAI_KreaNAG",
    "SAMURAI_LoadAudio",
    "SAMURAI_LoadImage",
    "SAMURAI_LoadVideo",
    "SAMURAI_Loader",
    "SAMURAI_LoraLoader",
    "SAMURAI_MiniMaxDecode",
    "SAMURAI_Model",
    "SAMURAI_MossEditEncode",
    "SAMURAI_PreviewOverride",
    "SAMURAI_PromptLibrary",
    "SAMURAI_QuantizeModel",
    "SAMURAI_QuantizeTextEncoder",
    "SAMURAI_Sampler",
    "SAMURAI_SaveImage",
    "SAMURAI_SaveVideo",
    "SAMURAI_SkipLayerGuidance",
    "SAMURAI_TextEncode",
    "SAMURAI_TwoStageSampler",
    "SAMURAI_VAEDecode",
    # video runs through the Director, which uses these stages inside it
    "SAMURAI_V2_H3_CONTINUITY",
    "SAMURAI_V2_H3_DECODE",
    "SAMURAI_V2_H3_ENCODE",
    "SAMURAI_V2_H3_JOIN",
    "SAMURAI_V2_H3_LATENT_UPSCALE",
    "SAMURAI_V2_H3_PROMPT",
    "SAMURAI_V2_H3_PROMPT_WRITER",
    "SAMURAI_V2_H3_REFERENCES",
    "SAMURAI_V2_H3_REFINE",
    "SAMURAI_V2_H3_SAMPLE",
    "SAMURAI_V2_H3_SOURCE_CLIP",
    "SAMURAI_V2_REFERENCES_MANAGER",
    "SAMURAI_V2_H3_PARTS",
    "SAMURAI_V2_H3_SEQUENCE",
    "SAMURAI_V2_IMAGE_CHARACTER_SWAP",
    "SAMURAI_V2_IMAGE_COMPOSITE",
    "SAMURAI_V2_IMAGE_RESULT",
    "SAMURAI_V2_IMAGE_SCALE",
    "SAMURAI_V2_LOAD_AUDIO",
    "SAMURAI_V2_MASK_PREPARE",
    "SAMURAI_V2_PROMPT_LIBRARY",
    "SAMURAI_V2_SAVE_METADATA",
    "SAMURAI_V2_SHOW_TEXT",
    "SAMURAI_V2_SUBJECT_MASK",
    "SAMURAI_V2_WRITER_MODEL"}
for _key in _UNUSED_NODES:
    NODE_CLASS_MAPPINGS.pop(_key, None)
    NODE_DISPLAY_NAME_MAPPINGS.pop(_key, None)

def _report_missing_dependencies():
    """Say once, in plain words, which optional packages are missing and how to install them."""
    import importlib.util
    needed = {"llama_cpp": "the local prompt writer (llama-cpp-python)", "gguf": "GGUF text encoders (gguf)",
              "av": "video writing (av)", "transformers": "the writer and some encoders (transformers)",
              "bitsandbytes": "quantized models (bitsandbytes)"}
    missing = [text for module, text in needed.items() if importlib.util.find_spec(module) is None]
    if missing:
        say("missing optional packages: " + "; ".join(missing), "warn")
        say("install them with: pip install -r " + str(Path(__file__).resolve().parent / "requirements.txt"), "warn")


_report_missing_dependencies()

WEB_DIRECTORY = "./web"

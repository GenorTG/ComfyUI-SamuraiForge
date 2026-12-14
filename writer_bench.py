"""Drive the v2 writer directly: preset + prompt + sampling profile, print and record the result."""
import importlib.util
import json
import pathlib
import sys
import time

ROOT = pathlib.Path("/home/genortg/ComfyUI/ComfyUI")
sys.path.insert(0, str(ROOT))
import server


class Routes:
    def _d(self, method):
        def decorator(func):
            return func
        return decorator

    get = post = delete = _d


class S:
    routes = Routes()
    client_id = None


server.PromptServer.instance = S()
target = ROOT / "custom_nodes" / "samurai-forge" / "__init__.py"
spec = importlib.util.spec_from_file_location("samurai-forge", target, submodule_search_locations=[str(target.parent)])
module = importlib.util.module_from_spec(spec)
sys.modules["samurai-forge"] = module
spec.loader.exec_module(module)
from importlib import import_module

prompting = import_module("ComfyUI-SamuraiForge.v2.prompting")

MODEL = "/home/genortg/ComfyUI/ComfyUI/models/LLM/GGUF/Qwen3.8-9B-Distill-uncensored-heretic.Q4_K_M.gguf"
MMPROJ = "/home/genortg/ComfyUI/ComfyUI/models/LLM/GGUF/Qwen3.8-9B-Distill-uncensored-heretic.mmproj-Q8_0.gguf"
OUT = pathlib.Path("/tmp/opencode/writer_runs.jsonl")

PROFILES = {
    "A": dict(temperature=.55, top_p=.9, top_k=40, repetition_penalty=1.05, presence_penalty=.4),
    "B": dict(temperature=.7, top_p=.95, top_k=20, repetition_penalty=1.05, presence_penalty=.5),
    "C": dict(temperature=.85, top_p=.95, top_k=40, repetition_penalty=1.1, presence_penalty=.8),
    "D": dict(temperature=.75, top_p=.9, top_k=30, repetition_penalty=1.05, presence_penalty=.6),
    "E": dict(temperature=1.0, top_p=1.0, top_k=0, repetition_penalty=1.05, presence_penalty=1.0),
}

PRESET = sys.argv[1]
PROMPT = sys.argv[2]
PROFILE = sys.argv[3]
SEED = int(sys.argv[4]) if len(sys.argv) > 4 else 7
MIN_P = float(sys.argv[5]) if len(sys.argv) > 5 else 0.0
images = int(sys.argv[6]) if len(sys.argv) > 6 else 0
video = bool(int(sys.argv[7])) if len(sys.argv) > 7 else False

service = prompting._services()
context = {"family": "krea2", "mode": "inputs" if images or video else "text_only", "writer_mode": "t2i",
           "orientation": "portrait", "width": 1024, "height": 1536, "duration": 5, "fps": 24,
           "references": [f"Picture {i}: reference" for i in range(1, images + 1)] + (["Video 1: reference video"] if video else []),
           "picture_count": images, "video_count": 1 if video else 0, "contact_sheet": images > 3,
           "audio": [], "descriptions": [], "audio_semantics": "no audio reference", "continuity": {}, "writer_reference": "", "media": {}}
length = module._output_cap(PRESET, 5)
system = prompting._system_text(service, PRESET, context, length=length)

encoder = service.SAMURAI_PromptEnhancer()
config = {"source": "GGUF", "local_model_path": MODEL, "mmproj_path": MMPROJ, "context_size": 16384,
          "gpu_layers": -1, "batch_size": 2048, "ubatch_size": 512, "kv_cache_type": "f16",
          "offload_kqv": True, "swa_full": False, "flash_attn": "auto", "quantization": "auto", "llm_backend": "local"}
if MIN_P:
    module.MIN_P = MIN_P

started = time.time()
answer, thought = prompting._write(encoder, service, config, system, PROMPT, [], None, SEED, 4096,
                                   temperature=PROFILES[PROFILE]["temperature"], thinking=True,
                                   top_p=PROFILES[PROFILE]["top_p"], top_k=PROFILES[PROFILE]["top_k"],
                                   repetition_penalty=PROFILES[PROFILE]["repetition_penalty"],
                                   presence_penalty=PROFILES[PROFILE]["presence_penalty"], thinking_tokens=1200,
                                   min_p=MIN_P)
row = {"preset": PRESET, "profile": PROFILE, "min_p": MIN_P, "seed": SEED, "prompt": PROMPT,
       "seconds": round(time.time() - started, 1), "words": len(answer.split()),
       "thought_chars": len(thought), "answer": answer, "thinking": thought[:1500]}
OUT.write_text(OUT.read_text() + json.dumps(row, ensure_ascii=False) + "\n" if OUT.is_file() else json.dumps(row, ensure_ascii=False) + "\n")
print(f"== {PRESET} / {PROFILE} / min_p {MIN_P} / seed {SEED} in {row['seconds']}s, {row['words']} words, {len(thought)} thinking chars")
print(answer)

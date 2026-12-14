# Samurai Forge for ComfyUI

Samurai Forge is a set of pipe-based workflow nodes for image and video generation in ComfyUI. Each stage
(model, LoRAs, references, format, prompt, prompt writer, encode, sampling, upscale, refine, decode, save) is
its own node, and the stages pass one `SAMURAI_V2_PIPE` link between them. A local or API-based prompt
writer turns a short idea into a model-specific prompt.

Supported model families:

- **Images:** Krea 2, MOSS Image, MiniMax H3 Image and Anima (text-to-image, plus edit for Krea 2, MOSS and MiniMax H3 Image)
- **Video:** MiniMax H3, through the **Director** node (text, image, first/last frame, reference and continue modes, long videos in parts)

MIT licensed, see `LICENSE`. Vendored code in `gguf_native/`, `nn_latent_upscale/` and `steppe/` keeps
its upstream license.

## Install

**ComfyUI Manager / Comfy registry.** Search for *SamuraiForge* in ComfyUI Manager and restart ComfyUI. The
registry id is `ComfyUI-PromptForge` (the pack's old name, kept so updates keep working), so with the CLI:

```
comfy node install ComfyUI-PromptForge
```

**git clone.**

```
cd ComfyUI/custom_nodes
git clone https://github.com/GenorTG/ComfyUI-SamuraiForge
python -m pip install -r ComfyUI-SamuraiForge/requirements.txt
```

Run pip with the Python that runs ComfyUI (`python_embeded\python.exe` on the Windows portable build), then
restart ComfyUI. On startup the pack prints any missing optional package and the install command.

## Requirements

- A current ComfyUI with native support for the model you use (Krea 2, MOSS Image, MiniMax H3, Anima) and
  the V3 node API. The pack calls ComfyUI's own loaders, samplers and model code.
- Python packages from `requirements.txt`. What needs what:

| Package | Needed for |
|---|---|
| `transformers`, `accelerate` | the safetensors prompt writer models; `transformers` is imported at startup |
| `llama-cpp-python` | the local GGUF prompt writer; not needed when you always write through an API |
| `gguf` | GGUF diffusion models, text encoders and writer models |
| `bitsandbytes` | quantized writer models |
| `av` | video encoding with sound, mp4 live previews |
| `flash-linear-attention` | some Anima builds |

`llama-cpp-python` compiles on install. If that fails, use a prebuilt wheel, for example
`pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu`
(replace `cpu` with your CUDA tag such as `cu124` to match your torch build).

## Nodes

All nodes are under **Samurai Forge V2** in the node menu. A full reference with every input is in
[docs/NODES.md](docs/NODES.md).

- **Image pipeline:** Model, Image References, Format, Image Prompt, Image Prompt Writer, Encode, Sampling
  Settings, Sample, Latent Upscale, Refine, Decode, Save, Compare, and Krea 2 Edit Prepare.
- **MiniMax H3 video:** Video Model, Director, Sampling Settings, Upscale Settings, First Pass Preview,
  Preview / Save, Experimental Speedup. The Director lays a long video out on a timeline of parts and runs
  the prompt, encode, sample, upscale, refine, decode and join stages for each part.
- **Shared:** LoRA Stack, Single LoRA, Load Reference Image, Load Reference Video, Workflow Presets, Live
  Preview, Performance, Frame Interpolate, Video Cleanup, Prompt Inspect, Run Inspect, Writer Reference.

The pack also adds a sidebar with input/output browsers, the workflow templates, saved prompts and a live
preview of the running sampler.

## Example workflows

`example_workflows/` holds the templates for the current release; they also appear in the sidebar's
templates list:

| File | Family | Mode |
|---|---|---|
| `V2_krea_t2i.json`, `V2_krea_edit.json` | Krea 2 | text-to-image, edit |
| `V2_moss_t2i.json`, `V2_moss_edit.json` | MOSS Image | text-to-image, edit |
| `V2_minimax_t2i.json`, `V2_minimax_edit.json` | MiniMax H3 Image | text-to-image, edit |
| `V2_anima_t2i.json` | Anima | text-to-image |
| `V2_h3_long_video.json` | MiniMax H3 video | Director (every video mode) |

The templates ship blank: no prompt, no LoRAs, and the model dropdowns need your files. Use the templates
from the same release as the installed pack; older templates can reference nodes or inputs that changed.

## Where models go

The pack uses ComfyUI's normal model folders (and `extra_model_paths.yaml`):

| Folder | Contents |
|---|---|
| `checkpoints/`, `diffusion_models/` | image and video models; `.gguf` diffusion models are listed from `diffusion_models/` too |
| `text_encoders/` | text encoders (`.gguf` included) and local prompt writer models |
| `vae/` | image, video and audio VAEs |
| `loras/` | LoRAs, including the edit LoRAs the edit modes use |
| `vae_approx/` | tiny preview decoders (for example `taeh3` for MiniMax H3 live previews) |
| `latent_upscale_models/` | learned latent upscalers (Steppe, SesquiLSR) |
| `frame_interpolation/` | frame interpolation models |
| `sam3/` or `checkpoints/` | a SAM3 checkpoint for reference focus and subject masks |

The edit LoRAs an edit mode needs, the Director's swap LoRAs, the prompt writer and the Steppe upscalers are
downloaded from Hugging Face only when a run needs them. Each shipped workflow's note links its model, text
encoder and VAE files.

Your own data (writer presets, model profiles, API profiles, saved prompts, image descriptions) is stored in
`models/SamuraiForge/`. Outputs go to ComfyUI's output folder.

## Prompt writer backends

- **Local:** a GGUF model through `llama-cpp-python`, or a safetensors model through `transformers`. The picker
  lists the curated models in `catalog/models.json`, one entry per GGUF quant: Qwen3.8-9B Distill Heretic Q4
  (the default) and Q8, and Qwen3.8-4B Distill Heretic Q4 and Q8, plus both as safetensors. **Add Hugging Face
  model…** on the writer adds any other repo for this ComfyUI (saved in `models/SamuraiForge/writer_models.json`).
  The quantization setting applies to safetensors models only. A GGUF that does not fit in VRAM stops with an
  error instead of running slowly on the CPU.
- **API:** any OpenAI-compatible or Anthropic endpoint, set up as an API profile on the writer node. Keys
  are kept in `models/SamuraiForge/` and only sent to the endpoint they were saved with. See
  [SECURITY.md](SECURITY.md).

## Documentation

- [docs/NODES.md](docs/NODES.md): every node and input
- [docs/PIPE.md](docs/PIPE.md): what the pipe carries and when stages rerun
- [docs/V2.md](docs/V2.md): the V2 suite
- [docs/REGISTRY.md](docs/REGISTRY.md): registry version statuses and flags
- [docs/RELEASING.md](docs/RELEASING.md): how a version is published

## Renamed from PromptForge

The pack used to be called PromptForge. The old `PROMPTFORGE_*` node ids and the legacy 1.x nodes are no
longer registered, so a workflow saved with them shows missing nodes. Start from a current template instead.

# Samurai Forge for ComfyUI

Samurai Forge is a set of pipe-based workflow nodes for image and video generation in ComfyUI. Each stage
(model, LoRAs, references, format, prompt, prompt writer, encode, sampling, upscale, refine, decode, save) is
its own node, and the stages pass one `SAMURAI_V2_PIPE` link between them. A local or API prompt writer turns
a short idea into a prompt written for the model you use, and can look at your reference pictures.

- **Images:** Krea 2, MOSS Image, MiniMax H3 Image and Anima. Text to image for all four, edit for Krea 2,
  MOSS Image and MiniMax H3 Image.
- **Video:** MiniMax H3 through the **Director**: text, references, image to video, first and last frame,
  last frame, continue a video and edit a video. Long videos are planned and rendered in parts that join
  into one take.

MIT licensed, see `LICENSE`. Vendored code in `gguf_native/`, `nn_latent_upscale/` and `steppe/` keeps
its upstream license.

## Quick start

1. **Install the pack** (see [Install](#install)) and restart ComfyUI.
2. **Open a template:** the **Templates** list in the Samurai Forge sidebar, or ComfyUI's template browser
   under Samurai Forge. Pick the workflow you want (see [Workflows](#workflows)).
3. **Get the models.** Every template opens with a note on the left listing its model, text encoder and VAE,
   the folder each goes in and a download link. The model pickers are preset to those file names.
   Put the files in place, then press **R** in ComfyUI to refresh the lists.
4. **Write a prompt and queue.** The **Preview** node shows the sampling live, then the result. The first
   run downloads the prompt writer (about 6 GB for the default) and any edit LoRA the job needs.

Workflows are laid out left to right in coloured groups: **Model & LoRAs**, **References & Format**,
**Prompt**, **Render**, **Output**. Inside a group the nodes run top to bottom.

## Install

**git clone** (recommended: always the current release).

```
cd ComfyUI/custom_nodes
git clone https://github.com/GenorTG/ComfyUI-SamuraiForge
python -m pip install -r ComfyUI-SamuraiForge/requirements.txt
```

Run pip with the Python that runs ComfyUI (`python_embeded\python.exe` on the Windows portable build), then
restart ComfyUI. On startup the pack prints any missing optional package with its install command.

**ComfyUI Manager / Comfy registry.** Search for *SamuraiForge* in ComfyUI Manager, install, and restart
ComfyUI. The registry id is `ComfyUI-PromptForge` (the pack's old name, kept so updates keep working), so
with the CLI:

```
comfy node install ComfyUI-PromptForge
```
The registry's security scan holds newer versions back, so Manager may offer a much older one; pick the
version by number, or use git.

**Update** with `git pull` in the pack folder (or through ComfyUI Manager), then restart. Load the templates again
after an update: templates from an older release can reference inputs that changed.

## Requirements

- A current ComfyUI with native support for the model you use and the V3 node API. The pack calls
  ComfyUI's own loaders, samplers and model code.
- An NVIDIA GPU is the tested setup; 16 GB of VRAM runs every workflow.
- Python packages from `requirements.txt`:

| Package | Needed for |
|---|---|
| `transformers`, `accelerate` | safetensors prompt writer models; `transformers` is imported at startup |
| `llama-cpp-python` | the local GGUF prompt writer (the default); not needed when you always write through an API |
| `gguf` | GGUF diffusion models, text encoders and writer models |
| `bitsandbytes` | quantized safetensors writer models |
| `av` | video encoding with sound, mp4 previews |
| `flash-linear-attention` | some Anima builds |

`llama-cpp-python` compiles on install and needs a CUDA build to run on the GPU. If the build fails, use a
prebuilt wheel, for example
`pip install llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124`
(pick the tag that matches your CUDA version, or `cpu`).

## Workflows

`example_workflows/` holds one template per workflow. Each one's note lists the exact model files with
links and the settings it was tuned for; below is the short version.

### Krea 2: text to image (`V2_krea_t2i.json`)

Fast photographic pictures. Type what you want in **Prompt** and queue. 8 steps, CFG 1, `euler` / `simple`,
then a 4-step refine at 0.25 on a 2× upscale. Start at 1–1.5 MP.

Models: Krea 2 photographic turbo (`diffusion_models`, [Civitai](https://civitai.com/models/3016926?modelVersionId=3458084)),
Huihui Qwen3-VL 4B Q8 GGUF text encoder (`text_encoders`, [Hugging Face](https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF)),
`qwen_image_vae` (`vae`, [Hugging Face](https://huggingface.co/Comfy-Org/Krea-2/blob/main/vae/qwen_image_vae.safetensors)).

### Krea 2: edit (`V2_krea_edit.json`)

Change a picture you give it. Pick the job in the **Edit** row of **Prompt** (`in-place`, `add object`,
`person into scene`, `two people` and more), put the picture on **References** as Picture A (and B for
two-picture jobs), say what changes and queue. **Edit Prepare** picks the edit LoRA and how strongly each
picture is kept; its **preset** list at the bottom sets the job, LoRA, strengths and masks together, for example
for two people in a new scene, and keeps your own presets. Same models as Krea 2 text to image; the edit LoRAs download by themselves.

### MOSS Image: text to image and edit (`V2_moss_t2i.json`, `V2_moss_edit.json`)

Detailed pictures with strong prompt following. 50 steps, CFG 3.5, `er_sde` / `simple`, one sampling run
straight at full size (2 MP): MOSS does worse with a split low-size run and refine, so the template has **Sampling
Settings** `second stage` off. For edits, put the picture on **References** and say what changes; the MOSS edit LoRA downloads by
itself.

Models: SNOFS Moss 1.1a SFT for photos (`diffusion_models`, [Civitai](https://civitai.com/models/3057904?modelVersionId=3517531))
or Hassaku MOSS v0.3 for anime ([Civitai](https://civitai.com/models/3042737?modelVersionId=3519053): 48 steps, CFG 5, `euler` /
`sgm_uniform`, 1 MP, prompt starting with `masterpiece`; picking it on **Model** sets the sampler values),
Qwen3.5 9B text encoder (`text_encoders`, [Hugging Face](https://huggingface.co/rockerBOO/Qwen3.5-9B-heretic-ara-v1-nvfp4-convrot-int8)),
`flux2-vae` (`vae`, [Hugging Face](https://huggingface.co/Comfy-Org/MOSS-Image/blob/main/vae/flux2-vae.safetensors)).

### MiniMax H3 Image: text to image and edit (`V2_minimax_t2i.json`, `V2_minimax_edit.json`)

High resolution pictures and multi-picture edits. 6 steps, CFG 1, `lcm` / `simple`, refine 3 steps at 0.50;
start at 4 MP. For edits, put the picture to change first on **References**, then the pictures it takes
people, clothes or objects from, and name them in the prompt as `<Picture 1>`, `<Picture 2>`, …

Models: an H3 image model such as binyuan H3image edit (`diffusion_models`, [Civitai](https://civitai.com/models/3053265?modelVersionId=3489707)),
Qwen3-VL 32B text encoder (`text_encoders`, [Hugging Face](https://huggingface.co/Momoking/Qwen3-VL-32B-Heretic-MiniMax-H3-NVFP4)),
`minimax_h3_image_vae_fp16` (`vae`, [Hugging Face](https://huggingface.co/Comfy-Org/MiniMax-H3-Image/blob/main/vae/minimax_h3_image_vae_fp16.safetensors)).

### Anima: text to image (`V2_anima_t2i.json`)

Anime and illustration. Type tags or a plain description; with `source` on `idea` the writer turns a
description into Anima tags. 40 steps, CFG 3.5, `er_sde` / `simple`, one sampling run straight at full size
(2 MP): Anima does worse with a split low-size run and refine, so the template has **Sampling Settings** `second stage` off.

Models: an Anima model such as AnimaIka (`diffusion_models`, [Civitai](https://civitai.com/models/2426265?modelVersionId=3491574)),
`qwen_0.6b_ace15` (`text_encoders`, [Hugging Face](https://huggingface.co/Comfy-Org/ACE-Step-1.5/blob/main/split_files/text_encoders/qwen_0.6b_ace15.safetensors)),
`wan_2.1_vae` (`vae`, [Hugging Face](https://huggingface.co/Comfy-Org/Wan-2.1/blob/main/split_files/vae/wan_2.1_vae.safetensors)).

### MiniMax H3 video: the Director (`V2_h3_long_video.json`)

Video with sound, from a few seconds to minutes.

1. Pick the mode on the right of the Director's top bar: text to video, references, image to video, first
   and last frame, last frame, continue or edit a video. Only the inputs that mode uses are shown.
2. Write the **whole video**: what happens in order, who, where, what is said and heard.
3. Set **Video length**, **Clips** (how many equal clips it is cut into, 3 to 14 s each) and a size preset (0.5 → 1 MP is quick, 1 → 2 MP is the full look).
4. **Generate video.** The writer splits the video into parts and shows **the plan**: edit it, accept it,
   or have it split again.
5. Before each part you see its prompt; after it renders you judge it. Each part goes on from the end of
   the one before, so motion, light and sound carry across the joins.

**Replace** on a reference or frame puts another file there and keeps its name, description, place and clips.
**From your results…** picks a picture you already made. A given first or last frame is also read by the
planner, so the parts follow from what it shows.

**Scenes** in the top bar save everything (prompt, media, timeline, settings) by name. The **Settings** tab is
grouped into video, sampling, speed and memory, joining parts, prompt writer, and run and preview, and shows
only the fields that count for your choices. The second pass uses the first pass's sampler and scheduler and
starts at sigma 0.9035 in the shipped profiles. **Sparse attention** is either Sol, for any H3
model, or video sparse attention, for checkpoints trained for it. *Edit a video* swaps a character or a head;
its swap LoRA downloads by itself.

With **auto LoRAs** on in the writer settings, the writer picks LoRAs for each part; they show under the node and in
the plan as soon as the part is written. With the **chat check** on, a model reads the plan and every prompt before it renders: an API
profile, a local model (loaded while the run waits, closed before it goes on) or the Director's own writer; the check chat says what it corrected and why, old → new.

Models: an H3 checkpoint such as 10Eros Max (`checkpoints`, [Hugging Face](https://huggingface.co/TenStrip/10Eros-Max)),
the Qwen3-VL 32B text encoder above, the H3 video and audio VAEs (`vae`, [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3)).
For the full quality also: the 2× decode VAE ([Hugging Face](https://huggingface.co/speach1sdef178/MiniMax-H3-X2-Detail-VAE);
ComfyUI cannot load it by itself, the pack adds that),
the H3 latent upscaler (`latent_upscale_models`, [Hugging Face](https://huggingface.co/Asirus/Minimax-H3-Latent-Upscaler-BF16-MAXQUALITY))
and RIFE 4.26 (`frame_interpolation`, [Hugging Face](https://huggingface.co/Comfy-Org/Frame-Interpolation)).

## The prompt writer

`source` on the **Prompt** node decides who writes: `raw` uses your words as they are, `idea` and `action`
are written by the writer. **Prompt Inspect** shows exactly what gets encoded. **Writer Reference** gives the
writer a picture that nothing else in the workflow sees; **Clear** takes it away again.

- **Local** (default): the picker lists Qwen3.8-9B Distill Heretic Q4 (the default for every task) and Q8,
  Gemma 4 E4B Ultra Heretic Q4 and Q8, which keeps closest to the request, Qwen3.8-4B Distill Heretic Q4 and Q8
  for 8–12 GB cards, and both Qwen models as safetensors. GGUF models run through
  `llama-cpp-python`, safetensors through `transformers` (the quantization setting applies to those only).
  The model and its vision file download the first time they are used. **Add Hugging Face model…** adds any
  other repo. A GGUF that does not fit in VRAM stops with an error saying what to free or pick instead.
- **Writer presets** set model and sampling together. The 9B has a tested daily preset (thinking, 2k thinking cap) and
  alternatives: cool (steadiest edits and likeness), cool with light DRY, dynamic temperature, narrow dynamic
  temperature, DRY, and dynamic temperature with DRY for text only. DRY breaks Anima's comma tags.
- **Auto LoRAs:** the writer reads the notes of your 12 LoRAs closest to the prompt (the number is in the sidebar's
  **Settings** tab), picks the ones that fit with a strength, and adds only the trigger words the prompt still needs.
- **API:** any OpenAI-compatible or Anthropic endpoint, set up once in the sidebar's **API** tab and picked by name in the writer, the Director and the chat. Keys are encrypted,
  kept in `models/SamuraiForge/` and only sent to the endpoint they were saved with. See [SECURITY.md](SECURITY.md).
  **api reasoning** and **api reasoning for steps** (on the writer node, or in the Director under **Writer on an
  API**) set how hard a thinking model works; `low` or `off` for the steps saves the most time. A server that
  rejects the setting is asked without it, and the log says so.
- **Agentic writing (in steps)**, on by default, plans the subjects, framing, poses and setting before writing,
  with the local writer and with an API.

## Nodes

All nodes are under **🔮 Samurai Forge** in the node menu. Every input is described in [docs/NODES.md](docs/NODES.md).

- **Image:** Model, Image References, Format, Image Prompt, Image Prompt Writer, Sampling Settings, Encode,
  Sample, Latent Upscale, Refine, Decode, Save; **Krea 2:** Edit Prepare.
- **MiniMax H3:** Video Model, Director, Sampling Settings, Upscale Settings, First Pass Preview,
  Preview / Save, Experimental Speedup.
- **Prompts:** Prompt Inspect, Writer Reference.
- **Shared:** LoRA Stack, Single LoRA, Load Reference Image, Load Reference Video, Preview, Live Preview,
  Workflow Presets, Run Inspect, Frame Interpolate, Video Cleanup; **Performance:** Performance.

The pack also adds a system readout in the top bar (CPU, RAM, GPU, VRAM, disk; switch meters off in ComfyUI's
settings), two buttons beside Run (see [Free memory](#free-memory)) and a sidebar with input and output browsers
(hover a file for its size, date and how long its run took; click it for a large preview with arrows), the templates, versions of your workflow (one per finished run), a live view of the running sampler, a chat,
the API profiles and **Settings**: how many LoRAs auto LoRAs offers the writer, the model for Director checks and
the model new chats start on.

### Chat

The **Chat** tab talks to any model from the writer's list or to an API profile, with pictures if the model can see.
Each chat has a task: **Just talk**, **Work on my workflow** or **Organize LoRAs**.
With **Work on my workflow**, it can start new scenes, works and workflows and fill them in by itself (see [docs/V2.md](docs/V2.md)), and change the Samurai Forge nodes of the open workflow: prompts, size,
references with their descriptions and masks, edit presets, LoRAs and the Director's parts. Every change can be
undone, and it runs the workflow only when you ask; the model then unloads to free the GPU. Gemma 4 E4B Q8 is the
default because it follows the workflow best. **Retry** answers your last message again, after a failure or when you
do not like the reply; what the old reply changed in the workflow is taken back first. With **Ask me first** on, it tells
you its plan and asks what is unclear before it changes anything. It looks at the references before it writes and says what
it sees in them; for videos the run report also lists what the Prompt Writer saw. It knows which kind of workflow is open,
its model, mode, shape, sizes, sampling and passes, and speaks of references only where the workflow works from them.
Ask it for help with the prompt and it reads the Prompt Writer's rules for the open model and job first. With source **idea** it
works out an idea for the writer to expand; with **raw** it writes the finished prompt in the model's own form.
With **Refine by itself** on, the chat runs what it set up, looks at the result, corrects what is clearly wrong and you did not ask for
(prompt, negative, references, settings) and runs it again, up to the number of runs beside the switch; it stops early when nothing is
clearly wrong, and unticking it stops it after the run that is going. **Check result** is a switch: the next message you send also shows it the workflow's newest finished picture or video with the prompt it
was made from, and it says what to fix, with your own words taken into account. An API profile says what its model can see (pictures and videos unless you change it); other models get four frames of a video. Each chat
stands alone: the model gets its messages, the instructions and the open workflow, nothing of another chat. The chat never
switches by itself when you open another workflow; a line under the model says which workflow it is about, with **Open its chat**
when the open one has its own. A chat remembers which reference pictures its model has seen, so an unchanged reference is not
looked at again. Chats are stored encrypted in `models/SamuraiForge/chats`.

**Organize LoRAs:** **Find unsorted LoRAs** lists every LoRA that is not under `<model>/<category>/` or has no auto-LoRA notes
(new downloads, for example). The chat's model sorts each from its metadata and Civitai info: category folder, a clear name,
what it does, when it fits, triggers, strength and whether the writer may add it by itself. Then it compares the plan with your
other LoRAs of the same model (by meaning, and exact copies by file hash) and asks you about overlaps: keep both and how they
differ, offer only one to the writer, or remove one. Change rows by hand or by answering. **Move and save notes** moves and
renames through the LoRA Manager, saves the notes, rewrites the paths in your workflows, scenes and works (backups in
`models/SamuraiForge/backups/lora-tidy`), and moves removed LoRAs to `lora_backup_removed` beside ComfyUI. Nothing moves
while a run is queued. The LoRAs the pack loads by name are never touched.

## Free memory

**Free VRAM** and **Free VRAM+RAM**, beside Run, unload the models without restarting ComfyUI. The second also
drops cached results, so the next run does everything again. During a run they act once it finishes.

## Where models go

The pack uses ComfyUI's normal model folders (and `extra_model_paths.yaml`):

| Folder | Contents |
|---|---|
| `checkpoints/`, `diffusion_models/` | image and video models; `.gguf` diffusion models are listed from `diffusion_models/` too |
| `text_encoders/` | text encoders, `.gguf` included |
| `vae/` | image, video and audio VAEs |
| `loras/` | your LoRAs, and the edit and swap LoRAs the pack downloads |
| `LLM/` | the prompt writer models the pack downloads |
| `vae_approx/` | tiny preview decoders (for example `taeh3` for MiniMax H3 live previews) |
| `latent_upscale_models/` | learned latent upscalers |
| `frame_interpolation/` | frame interpolation models |
| `sam3/` or `checkpoints/` | a SAM3 checkpoint for reference focus and subject masks |

Only the prompt writer, the edit LoRAs, the Director's swap LoRAs and the Steppe upscalers download by
themselves, from Hugging Face, when a run needs them. Models, text encoders and VAEs you download yourself
(many are behind a Civitai login).

Your own data (works, versions, Director scenes, chats, edit presets, writer presets, model profiles, API profiles, saved prompts, image descriptions) is stored in
`models/SamuraiForge/`. Outputs go to ComfyUI's output folder.

## Speed

ComfyUI launch options that helped on an RTX 3080 Laptop GPU:

- **`--use-ck-attention`** (Comfy Kitchen int8 attention): about 30% faster attention than PyTorch, which
  shows most in the Director's video parts. `--use-sage-attention` is close behind.
- **`--cache-ram 16`**: ComfyUI keeps models in RAM between runs; this keeps 16 GB free, so a long session
  does not push them into swap and slow every step.
- **Laptops:** let the GPU use its full power. On Linux, `sudo systemctl enable --now nvidia-powerd` turns on
  NVIDIA Dynamic Boost; on the 3080 Laptop that raised the limit from 80 W to 95 W and cut step times by about
  a fifth.

## Documentation

- [docs/MODELS.md](docs/MODELS.md): settings per model and checkpoint, edit jobs and their presets
- [docs/AUTOMATION.md](docs/AUTOMATION.md): queueing the workflows and the Director from another app or agent
- [docs/NODES.md](docs/NODES.md): every node and input
- [docs/PIPE.md](docs/PIPE.md): what the pipe carries and when stages rerun
- [docs/V2.md](docs/V2.md): the V2 suite
- [docs/REGISTRY.md](docs/REGISTRY.md): registry version statuses and flags
- [docs/RELEASING.md](docs/RELEASING.md): how a version is published

## Renamed from PromptForge

The pack used to be called PromptForge. The old `PROMPTFORGE_*` node ids and the legacy 1.x nodes are no
longer registered, so a workflow saved with them shows missing nodes. Start from a current template instead.

<p align="center"><img src="docs/images/hero.jpg" alt="Samurai Forge: image and video workflows for ComfyUI"></p>

<p align="center">
  <a href="https://github.com/GenorTG/ComfyUI-SamuraiForge/releases/latest"><img src="https://img.shields.io/github/v/release/GenorTG/ComfyUI-SamuraiForge?color=8a5cf6" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea44f" alt="MIT license"></a>
  <img src="https://img.shields.io/badge/ComfyUI-custom%20nodes-1f6feb" alt="ComfyUI custom nodes">
  <a href="https://github.com/GenorTG/ComfyUI-SamuraiForge/stargazers"><img src="https://img.shields.io/github/stars/GenorTG/ComfyUI-SamuraiForge?style=social" alt="Stars"></a>
</p>

**Type a short idea. A local AI turns it into a proper prompt. Ready-made workflows make the picture or the video.**

Samurai Forge is a ComfyUI node pack for people who want results without wiring graphs: one tidy workflow per model
family, settings already tuned, and everything running on your own GPU. The writer models are uncensored and the pack is
adult-capable; what you make with it is your responsibility.

<p align="center"><img src="docs/images/samples/h3_video.webp" width="720" alt="A 5 second video made from one sentence"><br>
<em>One sentence in, a video with sound out.</em></p>

## Why you might want it

- 🎬 **A video director on one node.** Write the whole video; it is planned, written and rendered clip by clip into one take.
- ✍️ **An AI prompt writer** that knows each model's prompt style, can look at your reference pictures, and plans in steps.
- 🖼️ **Four image families** with text to image and editing: swap clothes, add people, change the scene.
- 🧍 **The same character, picture after picture:** give it an avatar, photo, anime or 3D, and put it anywhere.
- 💬 **A chat that runs your workflow:** "make it night, portrait, and run it".
- 🔌 **Local or your own API:** any OpenAI-compatible or Anthropic endpoint.
- ⚙️ **Settings that follow the model:** pick a checkpoint, get its steps, CFG and sampler.
- 🧰 **The comforts:** file browsers, live preview, saved scenes and works, LoRA management, one-click VRAM cleanup.

## Workflows

| | Family | Good at | Models on disk | Guide |
| --- | --- | --- | --- | --- |
| <img src="docs/images/samples/krea.jpg" width="90" alt=""> | **Krea 2** | fast photographic pictures, edits | ~18 GB | [open](docs/guide/krea.md) |
| <img src="docs/images/samples/moss.jpg" width="90" alt=""> | **MOSS Image** | rich detail, long prompts, edits | ~16 GB | [open](docs/guide/moss.md) |
| <img src="docs/images/samples/anima.jpg" width="90" alt=""> | **Anima** | anime and illustration | ~6 GB | [open](docs/guide/anima.md) |
| <img src="docs/images/samples/minimax.jpg" width="90" alt=""> | **MiniMax H3 Image** | very large pictures, multi-picture edits | ~38 GB | [open](docs/guide/minimax-image.md) |
| <img src="docs/images/samples/prompt_idea.jpg" width="90" alt=""> | **MiniMax H3 video** | long video with sound | ~46 GB | [open](docs/guide/video.md) |
| | **Songs** (ACE Music Flash, ACE-Step 1.5, HeartMuLa, MiniMax Music 3, YuE2) | full songs with lyrics from an idea, English and Polish tested | 4-14 GB each | [open](docs/guide/music.md) |

Templates: `V2_krea_t2i`, `V2_krea_edit`, `V2_krea_character`, `V2_moss_t2i`, `V2_moss_edit`, `V2_moss_character`,
`V2_anima_t2i`, `V2_anima_edit`, `V2_anima_character`, `V2_minimax_t2i`, `V2_minimax_edit`, `V2_minimax_character`, `V2_h3_long_video`, `V2_ace_flash_song`, `V2_ace_step_song`, `V2_heartmula_song`, `V2_minimax_song`, `V2_yue2_song` in `example_workflows/`.

![The Krea 2 workflow](docs/images/ui/wf_krea_t2i.jpg)

## Quick start

**You need:** a current ComfyUI, an NVIDIA GPU (16 GB of VRAM is the tested setup) and git.
[Full requirements](docs/guide/install.md).

```
cd ComfyUI/custom_nodes
git clone https://github.com/GenorTG/ComfyUI-SamuraiForge
python -m pip install -r ComfyUI-SamuraiForge/requirements.txt
```

Use the Python that runs ComfyUI, then restart it.

1. Sidebar **Samurai Forge → Templates**, open **Krea 2 → Text to Image**.
2. Download the files listed in the note on the left, press **R**.
3. Type a prompt and press **Run**.

[First picture, step by step](docs/guide/first-run.md)

## The Director

<p align="center"><img src="docs/images/ui/director.jpg" width="800" alt="The Director: prompt, clip timeline and media tracks"></p>

Text to video, image to video, first and last frame, continue a video, edit a video, or references: people, places and
voices. [How to use it](docs/guide/video.md)

## The same character, every time

<p align="center"><img src="docs/images/samples/same_character.jpg" width="820" alt="Three avatars, a photo, an anime girl and a 3D man, each in new pictures from Krea 2, MOSS, MiniMax Image and Anima"></p>

*Left: the avatar. The rest: new pictures of it, one try each.*

Open **Templates → Krea 2 → Same Character**, drop your avatar in, write what it does. [Guide: which model to pick and how to
keep a character](docs/guide/characters.md)

**Have an AI do it.** Point your assistant at this repository: [AGENTS.md](AGENTS.md) tells it how, with one command:

```
python tools/generate.py character --family krea --picture avatar.png --prompt "She reads in a cafe window, waist up, in a green coat over a white shirt."
```

## Raw prompt or idea

| *Raw:* your words as typed | *Idea:* the writer fills it in |
| --- | --- |
| <img src="docs/images/samples/prompt_raw.jpg" width="340" alt="Raw prompt result"> | <img src="docs/images/samples/prompt_idea.jpg" width="340" alt="Idea result"> |

Both from *"an old sailor and his dog on a morning ferry"*. [Which to use](docs/guide/prompting.md)

## Guides

| Start | Use | Fine tune |
| --- | --- | --- |
| [Install](docs/guide/install.md) | [Prompting](docs/guide/prompting.md) | [Settings and profiles](docs/guide/settings.md) |
| [First picture](docs/guide/first-run.md) | [Prompt writer](docs/guide/writer.md) | [LoRAs](docs/guide/loras.md) |
| [Troubleshooting](docs/guide/troubleshooting.md) | [Your own API](docs/guide/api.md) | [Memory and speed](docs/guide/performance.md) |
| [All guides](docs/guide/README.md) | [Chat](docs/guide/chat.md) · [Sidebar](docs/guide/sidebar.md) | [Every node](docs/NODES.md) · [Per checkpoint](docs/MODELS.md) |

## Known issues

| Issue | What to do |
| --- | --- |
| ComfyUI Manager offers an old version (registry scan hold) | install with git |
| `llama-cpp-python` fails to build | [use a prebuilt wheel](docs/guide/install.md#the-local-prompt-writer-on-your-gpu) |
| Writer does not fit in VRAM or is slow | **Free VRAM**, or pick the Q4 / 4B writer |
| Old workflows miss inputs after an update | open the template again |
| AMD and Apple GPUs | untested; reports welcome |

[More fixes](docs/guide/troubleshooting.md)

## Nodes

All nodes are under **🔮 Samurai Forge**; each input is described in [docs/NODES.md](docs/NODES.md).

- **Image:** Load Image Model, Same Character, Image References, Image & Video Size, Image Prompt, Image Prompt Writer,
  Image Sampling Settings, Encode Image Prompt, Generate Image, Upscale Before Image Second Pass, Image Second Pass, Decode Image,
  Save Image; **Krea 2:** Krea Edit Settings.
- **MiniMax H3 video:** Load Video Model, Video Director, Video Sampling Settings, Video Upscale Settings, Video First Pass Preview,
  Save Video, Video Speedups (Experimental).
- **Songs:** Load Song Model, one Song Director for each song model, Save Song.
- **For every workflow:** LoRA Stack, Single LoRA, Load Reference Image, Load Reference Video, Picture for the Prompt Writer,
  Final Prompt Report, Result Preview, Live Preview Settings, Saved Prompts & Settings, Run Report & Versions, Frame Interpolation,
  Video Cleanup, Speed & Memory Settings.

## More

- [Queueing from another app](docs/AUTOMATION.md) · [the pipe](docs/PIPE.md) · [the V2 suite](docs/V2.md)
- [Security](SECURITY.md): encrypted API keys, no telemetry
- [Releasing](docs/RELEASING.md) · [registry statuses](docs/REGISTRY.md)

The pack used to be called PromptForge; its old node ids are gone, so start from a current template.

## License

MIT, see [LICENSE](LICENSE). Vendored code in `vendor/` ([SnapRef](https://github.com/ArcAnima/SnapRef), Apache 2.0), `gguf_native/`, `nn_latent_upscale/` and `steppe/` keeps its upstream
license.

---

<p align="center">If it saves you time, <a href="https://github.com/GenorTG/ComfyUI-SamuraiForge/stargazers">give it a ⭐</a>. It helps others find it.<br>
Bugs and ideas: <a href="https://github.com/GenorTG/ComfyUI-SamuraiForge/issues">open an issue</a>.</p>

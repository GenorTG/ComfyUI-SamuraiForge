# MiniMax H3 video: the Director

Video with sound, from a few seconds to minutes, on one node (`V2_h3_long_video`).

![A 5 second clip made from one sentence](../images/samples/h3_video.webp)

*Made from one sentence: "A red fox walks through a snowy pine forest at sunrise, stops, lifts its head and looks into
the camera, then shakes the snow from its fur."*

## Models

| Part | File | Folder |
| --- | --- | --- |
| Checkpoint (23 GB) | [10Eros Max 8-step Turbo](https://huggingface.co/TenStrip/10Eros-Max/blob/main/10Eros_Max_8stepTurbo_v1.0_hybrid-int8_HQ.safetensors) | `checkpoints` |
| Text encoder (16 GB) | [Qwen3-VL 32B](https://huggingface.co/Momoking/Qwen3-VL-32B-Heretic-MiniMax-H3-NVFP4) | `text_encoders` |
| Video VAE (3 GB) | [`minimax_h3_video_vae_int8_convrot`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_video_vae_int8_convrot.safetensors) | `vae` |
| Audio VAE | [`minimax_h3_audio_vae_fp32`](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_audio_vae_fp32.safetensors) | `vae` |
| 2× decode VAE (3 GB) | [MiniMax-H3 X2 Detail](https://huggingface.co/speach1sdef178/MiniMax-H3-X2-Detail-VAE) | `vae` |
| Latent upscaler | [`minimax_h3_bf16_CONSERVATIVE_v5`](https://huggingface.co/Asirus/Minimax-H3-Latent-Upscaler-BF16-MAXQUALITY) | `latent_upscale_models` |
| Frame interpolation | [`rife_v4.26`](https://huggingface.co/Comfy-Org/Frame-Interpolation) | `frame_interpolation` |

## Make a video

**1. Start a scene.** Name it and pick what it makes.

<img src="../images/ui/director_start.jpg" width="800" alt="Starting a scene">

| Mode | You give |
| --- | --- |
| Text to video | words |
| Image to video | a first picture |
| First and last frame | a start and an end picture |
| Last frame | the picture it ends on |
| Continue a video | a video to go on from |
| Edit a video | a video plus a new character, head, change or style |
| References | people, places, voices: up to 9 pictures, 3 videos, 3 sounds |

**2. Write the whole video** in your words: what happens in order, who, where, what is said and heard.
Set **Video length** and **Clips** (each clip is 3 to 14 s).

<img src="../images/ui/director.jpg" width="800" alt="The Director with its prompt and timeline">

**3. Generate.** The writer splits the video into clips. The **Ask me about** boxes decide where the run stops for you:
the plan, each prompt, each finished clip. Untick them to let it run through.

## The timeline

Drag a clip's edge to change its length, drag it to reorder. Drop pictures, videos or sound on the tracks to pin them to
a moment. **Replace** swaps the file behind a reference or frame and keeps its name, description and place.

## One person from many pictures

In **References**, **+ Person** makes one named person out of as many pictures as you like. Drop them in, name the person, and
use that name in your prompt.

- MiniMax H3 takes **9 pictures** in all. Single pictures and remembered frames (**Joining parts**) come first; people share
  the places that are left.
- **+ Person** opens your saved people. **Use** drops one in with every picture. **Only for this scene** picks pictures
  without saving anybody.
- Put in as many pictures as you like. **Picture slots** says how many of them a run uses: an even share, a random share, or
  a number. **Which pictures** is the best for the video, or random each run. ★ pictures are always used. The same seed
  draws the same pictures.
- With more pictures than places, the writer looks at each one and picks for this video: a clear face first, then the other
  angles, the full body and the clothes your prompt asks for. Its pictures are looked at once and remembered until a restart.
- After a run, the pictures it used are outlined in the person's list, with their number. **Run** > **Pictures used**
  shows all of them, with what the writer saw in each.
- Click a picture to leave it out. Type under one to say yourself what it shows.
- 4 to 8 different views do more than 20 alike ones. More pictures also make each step slower.

**Saved people** live in `input/people/<name>`, outside your workflows. Open them from **+ Person** or from **People** in the
sidebar's Inputs tab: upload or drop a whole batch, add tags and a description. Tagging again keeps their name and tags, and
**Organize** never moves their pictures. Pictures you copy into the folder by hand count too.

## Settings

| Tab | What is in it | Template |
| --- | --- | --- |
| Video | aspect, size preset, second pass, upscaler | 0.5 → 1 MP |
| Sampling | first and second pass | 8 steps, CFG 1, `lcm` / `simple`, shift 12 / 3; second pass 3 steps from sigma 0.9035 |
| Speed and memory | sparse attention, backend, chunks | video sparse attention 10%, `comfy kitchen int8` |
| Joining parts | how one clip runs into the next | continue, 22 replayed frames |
| Prompt writer | model, sampling, API | local 9B, thinking, agentic writing |
| Run and preview | seeds, live preview | |

<p><img src="../images/ui/director_video.jpg" width="400" alt="Video settings"> <img src="../images/ui/director_sampling.jpg" width="400" alt="Sampling settings"></p>
<p><img src="../images/ui/director_speed.jpg" width="400" alt="Speed settings"> <img src="../images/ui/director_joining.jpg" width="400" alt="Joining settings"></p>

**Profile**, at the top of the Director, sets all of this in one pick: sampler and scheduler, steps, one or two passes, sigma shifts, where
the sound comes from and the speed-ups. The menu is grouped by sampler and is the same for every MiniMax H3 model:

- 8 + 3, 10 + 4 and 12 steps are for turbo models, 20 + 8 and 28 for models without turbo. 12 steps or more is better for voices.
- Each comes without sparse attention, with 10% video sparse attention (VSA) and with Sol. VSA at 10% is made for models trained with it
  (Eros Turbo); on others the picture may break up. Use *keep it* on the video seed while you compare.
- **Make this model's default** sets what this model starts with. Other models keep theirs.

The bar says what you changed by hand since, and **Put back** undoes that. Save your own with **Save as…** on the **Load Video Model** node: every
H3 model can use it. Tick **turbo LoRA** on the bar (the same switch as **turbo** on that node) for a model without turbo: it puts the 8 step LoRA on and lists the turbo profiles. Untick it and the profile from before is back.

**Seeds**, beside it, shows the seed of the writer, the first pass and the second pass.

| You want | Do |
| --- | --- |
| the same video again | **Lock this run** |
| the same prompts, another take | **Writer** on *its own*, video seed on *new one each run* |
| new prompts, the same noise | **Writer** on *its own* with another number, video seed on *keep it* |

`0.5 → 1 MP` is quick; `1 → 2 MP` is the full look. The second pass uses the first pass's sampler and scheduler unless
you pick others.

## Edit a video

Pick the video and what to do. The matching LoRA downloads by itself. **Trim…** edits only the stretches you choose.

| Kind | You write |
| --- | --- |
| Whole character | the new person head to toe, starting with the gender |
| Head only | the new head |
| Any change you describe | the change in plain words |
| Restyle the video | the style in plain words |

## The workflow around it

![The video workflow](../images/ui/wf_h3_video.jpg)

After the Director: first pass preview, optional cleanup, RIFE (24 → 48 fps) and **Save Video**.

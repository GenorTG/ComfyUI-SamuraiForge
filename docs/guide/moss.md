# MOSS Image

Detailed pictures that follow long prompts closely, and in-place edits.

<p><img src="../images/samples/moss.jpg" width="330" alt="MOSS sample"> <img src="../images/samples/moss_edit_after.jpg" width="330" alt="The same picture with a red lamp"></p>

*Left: text to image. Right: edited with "change the green lamp shade to a deep red lamp shade".*

## Models

| Part | File | Folder |
| --- | --- | --- |
| Model, photos (5 GB) | [SNOFS Moss 1.1a SFT](https://civitai.com/models/3057904?modelVersionId=3517531) | `diffusion_models` |
| Model, anime | [Hassaku MOSS v0.3](https://civitai.com/models/3042737?modelVersionId=3519053) | `diffusion_models` |
| Text encoder (10 GB) | [Qwen3.5 9B](https://huggingface.co/rockerBOO/Qwen3.5-9B-heretic-ara-v1-nvfp4-convrot-int8) | `text_encoders` |
| VAE | [`flux2-vae`](https://huggingface.co/Comfy-Org/MOSS-Image/blob/main/vae/flux2-vae.safetensors) | `vae` |

## Text to image (`V2_moss_t2i`)

![MOSS text to image workflow](../images/ui/wf_moss_t2i.jpg)

| Setting | SNOFS (template) | Hassaku (anime) |
| --- | --- | --- |
| Steps / CFG | 50 / 3.5 | 48 / 5 |
| Sampler / scheduler | `er_sde` / `simple` | `euler` / `sgm_uniform` |
| Size | 2 MP | 1 MP |

Picking a model on **Load Image Model** sets its sampler values for you. MOSS does best in one run straight at full size, so the
template has no second stage. For Hassaku, start the prompt with `masterpiece`.

**Turbo:** put [moss_sft_4step_chk60000_rank_64_lora_comfyui](https://civitai.com/models/3006599?modelVersionId=3501275) (SNOFS) or
[MOSS_Image_SFT_8_steps_dmd_Latest](https://civitai.com/models/3006599?modelVersionId=3478963) (Hassaku) in `loras` and switch
**turbo** on **Load Image Model** on. Both models have a turbo profile (8 steps, CFG 1) that sets the LoRA, its strength and the sampler. On SNOFS 1.2 the strength is 0.8, because
its maker advises against full strength.

## Edit (`V2_moss_edit`)

1. Put the picture on **Image References**.
2. Say what changes in plain words, such as *change her skirt to yellow*, and run. The writer makes the full instruction.
   The edit LoRA has its own row on **Load Image Model**, apart from the LoRA list. On `auto` it is always on and downloads by itself
   the first time, or press **Download** there.
3. To take something from another picture, add it after the first one and name it: *put the jacket from image 2 on her*.
   Picture 1 is always the one being edited; later pictures keep their own shape.

Recolouring, new clothes, new places and taking things off work. A small thing that is swapped for another (a bow tie for a necktie) can stay beside the new
one; Krea 2 and MiniMax do that better.

![MOSS edit workflow](../images/ui/wf_moss_edit.jpg)

Template values: 2 MP in the shape of your picture, the DMD turbo LoRA at 0.7 with 8 steps, CFG 1, `euler` / `sgm_uniform`, prompt as an
idea for the writer. Turbo downloads by itself. Without it, use 30 steps, CFG 5 and 1 MP: at 2 MP that redraws the photo. Set `source` to `raw` to pass your instruction on exactly, and call the pictures `image 1`, `image 2`.

## The same character again (`V2_moss_character`)

Put the avatar on **Same Character**, write the new picture in **Image Prompt**, run. It reads up to 4 pictures of the same character. Set **the avatar is a** to what the picture is: a *photo* goes through the general MOSS edit LoRA with a prompt written as a command, a *drawing or 3D* picture through the character adapter (SnapRef v4), which knows drawings only. The **Edit LoRA** row on **Load Image Model** shows which one runs; a LoRA you pick there yourself is always used. **For a photo of a person use Krea 2 or MiniMax Image instead:** in our tests MOSS gave the person another face in a new pose with every LoRA and setting, turbo or not. Drawn characters hold well, and so does a photo you change in place.
[How to keep a character, and which model to pick](characters.md)

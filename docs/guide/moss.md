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
| Second stage | off | off |

Picking a model on **Model** sets its sampler values for you. MOSS does best in one run straight at full size; if you
switch the second stage on anyway, use a high denoise (0.5). For Hassaku, start the prompt with `masterpiece`.

**Turbo:** put [moss_sft_4step_chk60000_rank_64_lora_comfyui](https://civitai.com/models/3006599?modelVersionId=3501275) (SNOFS) or
[MOSS_Image_SFT_8_steps_dmd_Latest](https://civitai.com/models/3006599?modelVersionId=3478963) (Hassaku) in `loras` and switch
**turbo** on **Model** on. Both models have a turbo profile (8 steps, CFG 1) that sets the LoRA, its strength and the sampler.

## Edit (`V2_moss_edit`)

1. Put the picture on **Image References**.
2. Say what changes in plain words, such as *change her skirt to yellow*, and run. The writer makes the full instruction.
   The edit LoRA has its own row on **Model**, apart from the LoRA list. On `auto` it is always on and downloads by itself
   the first time, or press **Download** there.
3. To take something from another picture, add it after the first one and name it: *put the jacket from image 2 on her*.
   Picture 1 is always the one being edited; later pictures keep their own shape.

![MOSS edit workflow](../images/ui/wf_moss_edit.jpg)

Template values: 1 MP in the shape of your picture, 30 steps, CFG 5, `euler` / `simple` (the *edit* profile of SNOFS), prompt
as an idea for the writer. Set `source` to `raw` to pass your instruction on exactly, and call the pictures `image 1`, `image 2`.

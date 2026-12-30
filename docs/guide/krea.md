# Krea 2

Fast photographic pictures, and edits of pictures you give it.

<p><img src="../images/samples/krea.jpg" width="330" alt="Krea 2 sample"> <img src="../images/samples/krea_edit_after.jpg" width="330" alt="The same picture after an edit"></p>

*Left: text to image. Right: the same picture edited with "change the denim apron to a dark green apron".*

## Models

| Part | File | Folder |
| --- | --- | --- |
| Model (13 GB) | [`krea2_photographic_turbo_fp8_scaled`](https://civitai.com/models/3016926?modelVersionId=3458084) | `diffusion_models` |
| Text encoder (4 GB) | [`Huihui-Qwen3-VL-4B-Instruct-abliterated-Q8_0.gguf`](https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF) | `text_encoders` |
| VAE | [`qwen_image_vae`](https://huggingface.co/Comfy-Org/Krea-2/blob/main/vae/qwen_image_vae.safetensors) | `vae` |

## Text to image (`V2_krea_t2i`)

![Krea 2 text to image workflow](../images/ui/wf_krea_t2i.jpg)

| Setting | Template value |
| --- | --- |
| Steps / CFG | 8 / 1 |
| Sampler / scheduler | `euler` / `simple` |
| Size | 1.5 MP, 4:3 portrait |
| Second stage | on: SesquiLSR upscale to twice the pixels, then 4 steps at 0.25 |
| Prompt | raw |

## Edit (`V2_krea_edit`)

1. Put the picture on **Image References** (**+ Picture** or **Library**). A second picture is used by two-picture jobs.
2. Pick the job in the **Edit** row of **Image Prompt**: in-place, add object, remove object, swap background, restyle,
   person into scene, two people, two references.
3. Say what changes and run. The edit LoRA for the job downloads by itself.

![Krea 2 edit workflow](../images/ui/wf_krea_edit.jpg)

**Krea Edit Settings** decides how strongly each picture is kept. Its **preset** list sets job, LoRA, strengths and masks
together, and you can save your own.

| Preset | Use it for |
| --- | --- |
| Two people · new scene, new outfits | two people placed together; the prompt decides clothes |
| Two people · faces only, fastest | the same, about 20% faster |
| Two people · keep their clothes | clothes come along from the photos |
| One person · new scene | one person somewhere new |
| Change something in the picture | in-place edits, add or remove, restyle, background |

Template values: 1 MP in the shape of your picture, 8 steps, CFG 1, second stage on in `two stage` mode, prompt as an
idea for the writer.

## The same character again (`V2_krea_character`)

Put the avatar on **Same Character**, write the new picture in **Image Prompt**, run. With new clothes Krea is shown the head only, so the old outfit stays out.
[How to keep a character, and which model to pick](characters.md)

## Tips

- 1 to 1.5 MP first pass is the sweet spot; the second stage makes it bigger and sharper.
- A restyle comes from a styled checkpoint or style LoRA more than from words.

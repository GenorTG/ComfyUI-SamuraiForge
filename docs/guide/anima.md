# Anima

Anime and illustration from tags or plain words.

<img src="../images/samples/anima.jpg" width="360" alt="Anima sample">

## Models

| Part | File | Folder |
| --- | --- | --- |
| Model (4 GB) | [AnimaIka](https://civitai.com/models/2426265?modelVersionId=3491574) | `diffusion_models` |
| Text encoder (1 GB) | [`qwen_0.6b_ace15`](https://huggingface.co/Comfy-Org/ACE-Step-1.5/blob/main/split_files/text_encoders/qwen_0.6b_ace15.safetensors) | `text_encoders` |
| VAE | [`wan_2.1_vae`](https://huggingface.co/Comfy-Org/Wan-2.1/blob/main/split_files/vae/wan_2.1_vae.safetensors) | `vae` |

## Text to image (`V2_anima_t2i`)

![Anima workflow](../images/ui/wf_anima_t2i.jpg)

| Setting | Template value |
| --- | --- |
| Steps / CFG | 40 / 3.5 |
| Sampler / scheduler | `er_sde` / `simple` |
| Size | 2 MP, 4:3 portrait |
| Prompt | raw |

## Edit (`V2_anima_edit`)

Drop a drawing on **Image References**, say what changes (*change her blazer to a yellow raincoat*, *put her on a rainy street at night*,
*make it an anime drawing* for a photo) and run. The edit adapter is on `auto` and downloads by itself. The picture is drawn anew, so a head tilt
or a smile can shift. Turbo LoRAs were not tested with it.

## The same character again (`V2_anima_character`)

Put the avatar on **Image References**, write the new picture with every garment in **Image Prompt**, run.
[How to keep a character, and which model to pick](characters.md)

## The tag list

On the first idea run the pack fetches Danbooru's public tag list and the tag definitions (about two minutes, once), so
that "pulling down his eyelid" becomes `akanbe`. Nothing of yours is sent. **Sidebar → Settings → Update tag list**
fetches newer tags. A tag helps only if your checkpoint learned it.

## Prompting

- **Raw prompt:** tags as usual, for example
  `masterpiece, best quality, 1girl, adult woman, fennec ears, knit sweater, cozy cafe, window seat, soft light`
- **Idea for writer:** describe the scene in a sentence. The writer looks each thing up in Danbooru's tag list, writes the
  tags, and a check holds each one against your words. Name the show, character, `@artist`,
  era or style you want.

40 steps matter: fewer can stretch limbs.

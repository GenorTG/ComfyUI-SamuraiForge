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
or a smile can shift.

**More pictures:** up to 3. Image 1 is edited, the others lend a thing: *she wears the scarf from image 2*.

**Leave turbo off for edits.** 40 steps keep the pose and small things; turbo draws more of the picture anew. Name what must not get lost: *keep her glasses and the book*.

**Edit LoRA:** leave it on `auto`. It takes AnimaEdit v4 to change a picture and SnapRef v3 for the same character in a new one. AnimeEdit v2 is made for another node and cannot read pictures here.

## The same character again (`V2_anima_character`)

Put the avatar on **Image References**, write the new picture with every garment in **Image Prompt**, run. Up to 3 pictures: more sides
of one character, or two characters in one scene (*the woman from image 1 and the man from image 2 share an umbrella, she wears a blue
dress, he wears a grey suit*).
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

## Turbo

The **turbo** switch on **Load Image Model** makes a 2 MP picture in 12 steps, about 6 seconds in place of 40 on an RTX 5080.

| Profile | LoRA | Settings, strength 1 |
| --- | --- | --- |
| 12 steps (default), 8 steps | [Turbo-ANIMA MIX](https://civitai.com/models/2619830) | CFG 1, `er_sde` / `simple` |
| official | [Anima Turbo v0.2](https://civitai.com/models/2560840) | 12 steps, CFG 1, `euler` / `simple` |
| with a negative prompt | [HaDeS Faithful](https://huggingface.co/DeVilDoNia/HaDeS-Anima-Turbo) | 8 steps, CFG 3.5, `euler` / `simple`, its shift is set by itself |

MIX kept closest to the look of the checkpoint in our tests. At 8 steps one of two people can go missing. Civitai asks for a login, so
download MIX in the browser and put it into `models/loras`. Without turbo 40 steps matter: fewer can stretch limbs.

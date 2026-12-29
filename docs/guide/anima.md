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
| Second stage | off |
| Prompt | raw |

## The tag list

On the first idea run the pack fetches Danbooru's public tag list and the tag definitions (about two minutes, once), so
that "pulling down his eyelid" becomes `akanbe`. Nothing of yours is sent. **Sidebar → Settings → Update tag list**
fetches newer tags. A tag helps only if your checkpoint learned it.

## Prompting

- **Raw prompt:** tags as usual, for example
  `masterpiece, best quality, 1girl, adult woman, fennec ears, knit sweater, cozy cafe, window seat, soft light`
- **Idea for writer:** describe the scene in a sentence. The writer looks each thing up in Danbooru's tag list, writes the
  tags, and your own sentence is added after them, so nothing you said is dropped. Name the show, character, `@artist`,
  era or style you want.

40 steps matter: fewer can stretch limbs. Do not use the DRY writer presets here, they break comma tags.

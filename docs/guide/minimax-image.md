# MiniMax H3 Image

Very large pictures (4 to 20 megapixels) and edits that combine several pictures.

<img src="../images/samples/minimax.jpg" width="360" alt="MiniMax H3 Image sample">

## Models

| Part | File | Folder |
| --- | --- | --- |
| Model (about 21 GB) | an H3 image checkpoint, such as [binyuan H3image edit](https://civitai.com/models/3053265?modelVersionId=3489707) | `diffusion_models` |
| Text encoder (16 GB) | [Qwen3-VL 32B](https://huggingface.co/Momoking/Qwen3-VL-32B-Heretic-MiniMax-H3-NVFP4) | `text_encoders` |
| VAE | [`minimax_h3_image_vae_fp16`](https://huggingface.co/Comfy-Org/MiniMax-H3-Image/blob/main/vae/minimax_h3_image_vae_fp16.safetensors) | `vae` |

## Settings

| Setting | Template value |
| --- | --- |
| Steps / CFG | 6 / 1 |
| Sampler / scheduler | `lcm` / `simple` |
| Size | 16 MP, in one run |

The **Image & Video Size** list starts with one-pass and two-pass recipes (for example *Two pass 4 → 16 MP*) that set size, passes
and decode together.

> The template has no second stage. The checkpoint has six fixed sigma steps: if you add a refine, use **3 steps at 0.50** or **2 at 0.333**. Other values
> fall between them and smear.

## Text to image (`V2_minimax_t2i`)

![MiniMax text to image workflow](../images/ui/wf_minimax_t2i.jpg)

## Edit (`V2_minimax_edit`)

1. The picture to change goes first on **Image References**, then the pictures it takes people, clothes or objects from.
2. Say what is taken from each: *she wears the jacket from picture 2*. In a raw prompt the tags are `<Picture 1>`, `<Picture 2>`.
3. When replacing a person, name what stays, for example: *"Replace the man on the left in &lt;Picture 1&gt; with the
   character from &lt;Picture 2&gt;. Take only face, hair, body and clothing. He keeps the seated pose and still holds
   the paper cup."*

![MiniMax edit workflow](../images/ui/wf_minimax_edit.jpg)

Plain words are enough (*change her skirt to yellow*): the writer makes the full edit prompt. Set `source` to `raw` to pass your
own text on exactly.

## The same character again (`V2_minimax_character`)

Put the avatar on **Same Character**, write the new picture in **Image Prompt**, run. Several pictures of the character help: front, side, full body.
[How to keep a character, and which model to pick](characters.md)

## Edit LoRAs

The **Edit LoRA** row on **Load Image Model** shows while editing. MiniMax edits without one too.

| LoRA | For |
| --- | --- |
| Reference fidelity (`auto`) | made to keep faces, clothes and colours closer; in our tests the model did as well without it |
| Outpaint | makes a picture larger past its edges; pad it with flat gray first |
| Multi character swap by color (BFS) | replaces two or three people at once, with **Character Swap** |

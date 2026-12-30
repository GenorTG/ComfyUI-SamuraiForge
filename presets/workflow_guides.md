=== krea_t2i
# Krea 2: text to image
1. Type what you want in **Image Prompt**.
2. Queue. **Result Preview** shows the sampling live, then the result.

=== krea_edit
# Krea 2: edit
1. Pick the job in the **Edit** row of **Image Prompt**: `in-place`, `add object`, `person into scene`, `two people` and more.
2. Put the picture to edit on **Image References** as Picture A. Two-picture jobs take Picture B too.
3. Say what changes in **Image Prompt** and queue. **Image & Video Size** `closest to input` keeps picture A's shape.

**Krea Edit Settings** picks the edit LoRA and how strongly each picture is copied (`ref_boost` 2 is a good start). The edit LoRAs download by themselves the first time a job needs them.

**Two people in a new scene:** pick the preset at the bottom of **Krea Edit Settings**. `new scene, new outfits` masks face and hair, so the prompt decides the clothes. `keep their clothes` masks the whole person. Name each outfit in the prompt and say how much of the body shows.

=== anima_t2i
# Anima: text to image
1. Type tags or a plain description in **Image Prompt**. With `source` on `idea`, the writer turns a description into Anima tags.
2. Queue.

=== moss_t2i
# MOSS Image: text to image
1. Type what you want in **Image Prompt**.
2. Queue.

=== krea_character
# Krea 2: the same character in new pictures
1. Put the avatar on **Same Character**: **+ Picture**, or **Saved character…**. Krea reads one picture, the first.
2. **clothes**: *new, from the prompt*, or *same as the avatar*. **look**: leave it, or turn the character into a photo, anime, 3D or a painting.
3. In **Image Prompt** write the *new picture*: what they do, how much of the body shows and from which side, the clothes, the place, the light. Not the face: the avatar carries that.
4. Pick the shape on **Image & Video Size** (`3:4` for a portrait, `2:3` for a full body) and press **Run**.

Example: `She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left.`

**Next picture:** change the prompt and run again. Always keep the original avatar: with a result as the next avatar small errors add up and the person drifts.

This node does the work of **Krea Edit Settings**: identity LoRA, reference strength and placement are set for you. With new clothes it shows Krea the head only (needs a SAM3 checkpoint; without one the whole avatar is used).

**Anime avatars:** pick an anime Krea checkpoint on **Load Image Model**. The photographic one keeps the face and draws the rest as a photo.

| You see | Try |
|---|---|
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | a closer crop, a sharper avatar with the face large, another seed |
| The style changed | set **look**, and use a checkpoint made for that style |


=== moss_edit
# MOSS Image: edit a picture
**The short way:** drop your picture on **Image References**, type what changes in **Image Prompt**, press **Run**. The writer looks at the picture and turns your words into the full edit instruction. The edit LoRA is set on **Load Image Model** (`auto`), not in the LoRA list, and downloads by itself the first time.

## What to type
Plain words are enough. One or two changes at a time work best.
- `change her skirt to yellow`
- `make her wear a red headband that says "hi"`
- `remove the man in the background`
- `make it night, street lamps on`
- `turn this into a watercolor painting`

Put lettering in "quotes". Say *which* one when there are several: `the woman on the left`. What you don't mention stays.

## Using more pictures
1. **Picture 1 is always the one being edited.** Drag the cards on **Image References** to change the order.
2. Add the others after it with **+** or **Library…**, or drop them in. The switch on a card turns it off without removing it. Up to 4.
3. Say what comes from which: `put the jacket from image 2 on her`, `dress the woman in image 1 in the dress from image 2`.

A clear picture of just the thing works best. If it shows a person too, set **focus** on its card to the thing you want, such as `jacket`, so only that is used. The edit LoRA was mainly trained on one picture, so a second one is less certain than a plain edit.

## When it goes wrong
| You see | Try |
|---|---|
| Nothing changed | another seed, or say it more directly: `replace the blue skirt with a yellow skirt` |
| It changed too much | one change per run, then edit the result again |
| The new thing stands beside the old one | `remove the dog` first, then add the cat in a second run |
| Wrong letters | fewer words, another seed. MiniMax H3 Image is better at lettering |
| A new pose is ignored | this LoRA hardly moves people; use MiniMax H3 Image or Krea |

**Final Prompt Report** shows the instruction that was really used. To write it yourself, set `source` on **Image Prompt** to `raw` and call the pictures `image 1`, `image 2`.

=== anima_edit
# Anima: edit a picture
**The short way:** drop your picture on **Image References**, type what changes in **Image Prompt**, press **Run**. The writer turns your words into the edit instruction. The edit adapter is set on **Load Image Model** (`auto`) and downloads by itself the first time.

- `change her skirt to yellow`
- `give him round glasses`
- `put her on a rainy street at night`

Picture 1 is the one being edited. Up to 2 more can lend a thing: `she wears the scarf from image 2`. This adapter draws the picture anew while it reads yours, so small things nobody named can shift a little. Anime and drawings only; for photos use Krea 2 or MOSS.

=== anima_character
# Anima: the same character in new pictures
1. Put the avatar on **Image References**: **+ Picture**, **Library** or **Saved character…**. Up to 3 pictures of the same character.
2. In **Image Prompt**, write the new picture: what the character does, how much of the body shows, every garment, the place and the light.
3. Press **Run**. **Load Image Model** is set to *person into scene* with the SnapRef adapter, which downloads by itself the first time.

- `she walks along a mountain ridge in a red rain jacket and grey trousers, full body`
- `he reads in a small cafe, waist up, in a green coat over a white shirt`

Name every garment: what you leave out can come from the avatar. Always start from the original avatar, never from a result. The picture is always drawn; for a photo of a real person use Krea 2 or MiniMax. For a richer background, set **edit_lora** on Model to AnimaEdit.

=== minimax_t2i
# MiniMax H3 Image: text to image
1. Type what you want in **Image Prompt**. Long, concrete descriptions work best; put any lettering in quotes.
2. Queue.

=== moss_character
# MOSS Image: the same character in new pictures
1. Put the avatar on **Same Character**: **+ Picture**, or **Saved character…**. Up to 4 pictures of the same character.
2. **clothes**: *new, from the prompt*, or *same as the avatar*. **look**: leave it, or turn the character into a photo, anime, 3D or a painting.
3. In **Image Prompt** write the *new picture*: what they do, how much of the body shows and from which side, the clothes, the place, the light. Not the face: the avatar carries that.
4. Pick the shape on **Image & Video Size** (`3:4` for a portrait, `2:3` for a full body) and press **Run**.

Example: `She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left.`

**Next picture:** change the prompt and run again. Always keep the original avatar: with a result as the next avatar small errors add up and the person drifts.

| You see | Try |
|---|---|
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | a closer crop, a sharper avatar with the face large, another seed |
| The style changed | set **look**, and use a checkpoint made for that style |


=== minimax_edit
# MiniMax H3 Image: edit a picture
**The short way:** drop your picture on **Image References**, type what changes in **Image Prompt**, press **Run**. The writer looks at the picture and writes the full edit prompt this model wants.

## What to type
Plain words are enough, several changes at once are fine.
- `change her skirt to yellow`
- `make her wear a red headband that says "hi"`
- `she sits on the bench now and holds a coffee`
- `take the headphones off the man on the left`

Put lettering in "quotes"; this model is good at it. Say *which* one when there are several people. What you don't mention stays.

## Using more pictures
1. **Picture 1 is always the one being edited.** Drag the cards on **Image References** to change the order.
2. Add the others after it with **+** or **Library…**, or drop them in. The switch on a card turns it off without removing it. Up to 16.
3. Say what comes from which: `she wears the jacket from picture 2`, `put the lamp from picture 3 on the table`.
4. Pick the job in the **Edit** row of **Image Prompt**:

| Edit | Use it to |
|---|---|
| `in-place` | change things in picture 1, with or without other pictures (start here) |
| `combine references` | build one new picture from several: a person, a place, an outfit |
| `character swap` | replace a person in picture 1 with the one from picture 2 |
| `place or prop` | put something into a place from another picture |

The **description** on a card tells the writer what to take from it: `only the jacket`. **focus** on a card cuts that thing out, so nothing else of the picture is used.

## When it goes wrong
| You see | Try |
|---|---|
| Too much changed | say what stays: `keep her pose and the background` |
| The wrong thing was taken from picture 2 | fill in its **description** or **focus** |
| A swapped person looks mixed | `character swap`, and name what they keep: `he still sits and holds the cup` |
| Too slow or out of memory | a smaller size in **Image & Video Size**; 4 MP is the smallest it likes |

**Final Prompt Report** shows the prompt that was really used. To write it yourself, set `source` on **Image Prompt** to `raw` and call the pictures `<Picture 1>`, `<Picture 2>`.

=== minimax_character
# MiniMax H3 Image: the same character in new pictures
1. Put the avatar on **Same Character**: **+ Picture**, or **Saved character…**. More pictures of the same character help: front, side, full body.
2. **clothes**: *new, from the prompt*, or *same as the avatar*. **look**: leave it, or turn the character into a photo, anime, 3D or a painting.
3. In **Image Prompt** write the *new picture*: what they do, how much of the body shows and from which side, the clothes, the place, the light. Not the face: the avatar carries that.
4. Pick the shape on **Image & Video Size** (`3:4` for a portrait, `2:3` for a full body) and press **Run**.

Example: `She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left.`

**Next picture:** change the prompt and run again. Always keep the original avatar: with a result as the next avatar small errors add up and the person drifts.

Start at 4 MP. Faces get less exact far above 9 MP.

| You see | Try |
|---|---|
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | a closer crop, a sharper avatar with the face large, another seed |
| The style changed | set **look**, and use a checkpoint made for that style |


=== krea2
## Models
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | krea2_photographic_turbo_fp8_scaled | diffusion_models | [Civitai](https://civitai.com/models/3016926?modelVersionId=3458084) |
| Text encoder | Huihui-Qwen3-VL-4B-Instruct-abliterated-Q8_0.gguf | text_encoders | [Hugging Face](https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF/blob/main/Huihui-Qwen3-VL-4B-Instruct-abliterated-Q8_0.gguf) |
| VAE | qwen_image_vae | vae | [Hugging Face](https://huggingface.co/Comfy-Org/Krea-2/blob/main/vae/qwen_image_vae.safetensors) |

Other Krea 2 models, encoders and VAEs: [Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2).

## Settings
8 steps, CFG 1, `euler` / `simple`. Refine: 4 steps at 0.25. Start near 1–1.5 MP; the second stage doubles it.

=== anima
## Models
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | AnimaIka_v52 | diffusion_models | [Civitai](https://civitai.com/models/2426265?modelVersionId=3491574) |
| Text encoder | qwen_0.6b_ace15 | text_encoders | [Hugging Face](https://huggingface.co/Comfy-Org/ACE-Step-1.5/blob/main/split_files/text_encoders/qwen_0.6b_ace15.safetensors) |
| VAE | wan_2.1_vae | vae | [Hugging Face](https://huggingface.co/Comfy-Org/Wan-2.1/blob/main/split_files/vae/wan_2.1_vae.safetensors) |

The base model is [circlestone-labs/Anima](https://huggingface.co/circlestone-labs/Anima).

## Settings
40 steps, CFG 3.5, `er_sde` / `simple`, in one run straight at full size: Anima does worse with a split low-size run and refine, so this workflow has no second stage.

=== moss_image
## Models
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | snofsMossV1_1a_SFT | diffusion_models | [Civitai](https://civitai.com/models/3057904?modelVersionId=3517531) |
| Model, anime | hassakuMoss3 | diffusion_models | [Civitai](https://civitai.com/models/3042737?modelVersionId=3519053) |
| Text encoder | qwen3.5-9b-heretic-ara-v1_nvfp4_convrot_int8 | text_encoders | [Hugging Face](https://huggingface.co/rockerBOO/Qwen3.5-9B-heretic-ara-v1-nvfp4-convrot-int8) |
| VAE | flux2-vae | vae | [Hugging Face](https://huggingface.co/Comfy-Org/MOSS-Image/blob/main/vae/flux2-vae.safetensors) |
| Turbo LoRA for SNOFS and edits (optional) | moss_sft_4step_chk60000_rank_64_lora_comfyui | loras | [Civitai](https://civitai.com/models/3006599?modelVersionId=3501275) |
| Turbo LoRA for Hassaku (optional) | MOSS_Image_SFT_8_steps_dmd_Latest | loras | [Civitai](https://civitai.com/models/3006599?modelVersionId=3478963) |

Base models and other encoders: [Comfy-Org/MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image).

## Settings
SNOFS Moss: 50 steps, CFG 3.5, `er_sde` / `simple`, 2 MP or more, plain sentences. In one run straight at full size: MOSS does worse with a split low-size run and refine, so this workflow has no second stage.

Edits: 30 steps, CFG 5, `euler` / `simple`, 2 MP; that is the `edit` profile of SNOFS.

Hassaku MOSS (anime): 48 steps, CFG 5, `euler` / `sgm_uniform`, 1 MP (832x1216). Start the prompt with `masterpiece`, as tags or sentences; negative `worst quality, jpeg artifacts, blurry`. Picking a model on **Load Image Model** sets its sampler values.

## Turbo
Switch **turbo** on **Load Image Model** on for 8 steps in place of 30 to 50: about ten times faster, a little less fine detail. It brings its LoRA and its settings; switching it off brings the normal ones back. It works for edits too.

- SNOFS and edits: the 4-step v3 LoRA at strength 1, run with 8 steps, CFG 1, `euler` / `normal`. Its maker, [lvladikov](https://huggingface.co/lvladikov/MOSS-SFT-Distill-4step-LoRA), trained it for 4, 6 and 8 steps up to 1824x1024; 4 is the fastest. Keep the strength at 1: more doubles the edges. Above 2 MP write long prompts.
- Hassaku: the 8-step LoRA by [lodestones](https://huggingface.co/lodestones/MOSS-Image-SFT-8-steps-dmd) at strength 0.7, 8 steps, CFG 1, `euler` / `sgm_uniform`.

=== minimax_image
## Models
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | binyuan_H3image_edit_V2.0 | diffusion_models | [Civitai](https://civitai.com/models/3053265?modelVersionId=3489707) |
| Text encoder | qwen3vl_32b_heretic_minimax_h3_nvfp4 | text_encoders | [Hugging Face](https://huggingface.co/Momoking/Qwen3-VL-32B-Heretic-MiniMax-H3-NVFP4) |
| VAE | minimax_h3_image_vae_fp16 | vae | [Hugging Face](https://huggingface.co/Comfy-Org/MiniMax-H3-Image/blob/main/vae/minimax_h3_image_vae_fp16.safetensors) |

Base model: [Comfy-Org/MiniMax-H3-Image](https://huggingface.co/Comfy-Org/MiniMax-H3-Image).

## Settings
6 steps, CFG 1, `lcm` / `simple`, in one run straight at 16 MP. Out of memory: pick a smaller size on **Image & Video Size**.

=== image_common
## How the workflow runs
The nodes always run in this order: **Load Image Model** > **LoRA Stack** > **Image References** > **Image & Video Size** > **Image Prompt** > **Image Prompt Writer** > **Image Sampling Settings** > **Encode Image Prompt** > **Generate Image** > **Upscale Before Image Second Pass** > **Image Second Pass** > **Decode Image** > **Save Image** > **Result Preview**. The page warns when a node is off this line.

- **Image & Video Size**: pick a size at the bottom, or set `aspect` and `megapixels`.
- **Image Sampling Settings**: `second stage` turns the upscale and refine on or off (Krea 2 only).
- **Result Preview**: live sampling, then the first pass and the final. Pick one, pick another under "compare with…", and move the mouse to wipe between them.

=== h3_director
# MiniMax H3: the Director
1. Pick what to make on the right of the top bar: text to video, references, image to video, first and last frame, last frame, continue or edit a video. Only the inputs that mode uses are shown.
2. Write the **whole video** in the box: what happens, in order, who, where, what is said and heard.
3. Set **Video length**, **Clips** (how many equal clips it is cut into, 3 to 14 s each) and a size preset (0.5 → 1 MP is quick, 1 → 2 MP is the full look).
4. **Generate video**. The writer splits the video into parts and shows **the plan**. Edit it, accept it, or have it split again.
5. Before each part you see **its prompt**; after it renders you **judge the part**. Untick what you do not want to be asked.

- **Scenes**: the top bar saves everything (prompt, media, timeline, settings) by name. **Save on every run** keeps it current.
- **Edit a video**: pick the video and the new character's picture, then whole character or head only. The swap LoRA downloads by itself if it is missing.
- **Timeline**: shows how the video is cut and the plan of the last run. Every run plans anew from its seed; the same seed keeps its plan. Pictures, videos and sounds can be pinned to a moment.
- **Settings** tab: size, sampling, second pass, speed and the prompt writer.

=== h3
## Models
| Part | File | Folder | Get it |
|---|---|---|---|
| Checkpoint | 10Eros_Max_8stepTurbo_v1.0_hybrid-int8_HQ | checkpoints | [Hugging Face](https://huggingface.co/TenStrip/10Eros-Max/blob/main/10Eros_Max_8stepTurbo_v1.0_hybrid-int8_HQ.safetensors) |
| Text encoder | qwen3vl_32b_heretic_minimax_h3_nvfp4 | text_encoders | [Hugging Face](https://huggingface.co/Momoking/Qwen3-VL-32B-Heretic-MiniMax-H3-NVFP4) |
| Video VAE | minimax_h3_video_vae_int8_convrot | vae | [Hugging Face](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_video_vae_int8_convrot.safetensors) |
| Audio VAE | minimax_h3_audio_vae_fp32 | vae | [Hugging Face](https://huggingface.co/Comfy-Org/MiniMax-H3/blob/main/vae/minimax_h3_audio_vae_fp32.safetensors) |
| 2x decode VAE | MiniMax-H3-X2-Detail-v1_int8_convrot | vae | [Hugging Face](https://huggingface.co/speach1sdef178/MiniMax-H3-X2-Detail-VAE/blob/main/MiniMax-H3-X2-Detail-v1_int8_convrot.safetensors) |
| Latent upscaler | minimax_h3_bf16_CONSERVATIVE_v5 | latent_upscale_models | [Hugging Face](https://huggingface.co/Asirus/Minimax-H3-Latent-Upscaler-BF16-MAXQUALITY/blob/main/minimax_h3_bf16_CONSERVATIVE_v5.safetensors) |
| Frame interpolation | rife_v4.26 | frame_interpolation | [Hugging Face](https://huggingface.co/Comfy-Org/Frame-Interpolation/blob/main/frame_interpolation/rife_v4.26.safetensors) |

Base models, encoders and VAEs: [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3). Swap LoRAs and more: [Alissonerdx/Minimax-H3-ComfyUI](https://huggingface.co/Alissonerdx/Minimax-H3-ComfyUI).

## Settings
8 steps, CFG 1, `lcm` / `simple`, shift video 12 / audio 3. Second pass: 3 steps, `lcm` / `simple`, start sigma 0.9035 (with video shift 12 this is what a denoise of about 0.4 starts at; a sigma of 0.4 would barely change the enlarged video). **Speed**: Sol attention on the first pass only, attention `comfy kitchen int8`.

The 2x decode VAE makes the final 4× the refine area. RIFE then doubles the frame rate to 48 fps. **Save Video** with `visually lossless (auto)` keeps every detail and plays everywhere; `downscaled_copy` adds a sharper half-size copy.

=== writer
## Prompt writer
`source` on **Prompt**: `raw` uses your words as they are; `idea` and `action` are written by the local writer. **Final Prompt Report** shows exactly what is encoded.

| Writer | Use | Get it |
|---|---|---|
| Qwen3.8-9B Distill Heretic Q4 (default) | every task, with or without pictures | [GGUF](https://huggingface.co/mradermacher/Qwen3.8-9B-Distill-uncensored-heretic-GGUF) |
| Qwen3.8-9B Distill Heretic Q8 | best wording, more VRAM | same repo |
| Gemma 4 E4B Ultra Heretic Q4 / Q8 | keeps closest to the request, with or without pictures | [GGUF](https://huggingface.co/llmfan46/gemma-4-E4B-it-ultra-uncensored-heretic-GGUF) |
| Qwen3.8-4B Distill Heretic Q4 / Q8 | 8–12 GB cards | [GGUF](https://huggingface.co/mradermacher/Qwen3.8-4B-Distill-heretic-GGUF) |

The writer downloads itself, with its vision file, the first time it is used. Each model gets its maker's own sampling values; **creativity** makes it stick closer to your words or invent more. **Add Hugging Face model…** on the writer adds any other GGUF or safetensors repo.

## LoRAs and presets
- **LoRA Stack**: the `▸2` button gives a LoRA its own switch and strength for the second pass.
- **Saved Prompts & Settings** keeps your works: **New** clears the prompt and pictures and keeps the settings, a click on a saved work opens it, and the open one is saved on every run. **Run Report & Versions** lists what ran.
- **Chat** in the Samurai Forge sidebar can write prompts and fill in this workflow when **Work on my workflow** is on.

=== song
# A song from an idea
1. Write the song you want in **idea**: what it is about, who sings, the style, the speed, the language.
2. Queue. The prompt helper writes singer, style, lyrics, speed and key, then the song is made and plays on **Save Song**.

**By hand, or half and half:** whatever you type or set yourself is kept as it is; only what stays empty, 0 or `auto` is written for you. `Put it all into the fields` copies the written song up, so you can change a line and queue again. `Everything back to auto` empties the fields.

- **Another take** of the same song: change `seed`. **Another song** from the same idea: change `writer_seed`.
- **Who sings:** leave **singer** empty and the writer picks a voice from the idea, shown in grey in the field; or type it: `raspy older man`.
- **Switch between songs and settings:** **Saved Prompts & Settings** keeps each song under a name, with its idea, lyrics, model settings and seeds. **New** starts an empty one. **Run Report & Versions** lists what was written and used, and keeps every run in the sidebar's Versions tab.
- **Read before you listen:** switch `sheet_only` on. The words are written, no sound is made.
- **Your lyrics:** put section tags in square brackets on their own line: `[Verse 1]`, `[Chorus]`, `[Bridge]`, `[Outro]`. (Round brackets) are backing vocals.
- **No writer at all:** switch `writer` off and type style and lyrics.
- **Load Song Model** shows which files are missing and downloads them. The writer model is picked there too; Gemma 4 12B writes the best lyrics.

=== ace_flash

**ACE Music Flash** sings 30 languages, English and Polish among them, up to 10 minutes.
- The section tags may carry a hint: `[Chorus - full band, stacked harmonies]`, `[Verse 1 - whispered, piano only]`.
- `score_first` writes melody and chords before it plays. Off is faster.
- `abc` takes a score you edited or one read from another song.

=== ace_step

**ACE-Step 1.5** sings more than 50 languages, Polish among them, and takes ACE-Step LoRAs on **LoRA Stack**.
- `seconds` is exact here: long lyrics in a short song get rushed.
- `composer` plans the song before it is played. Off is faster and looser.
- **timbre** takes a recording whose sound the song should have.
- Steps, CFG, sampler and scheduler on 0 and `auto` follow the model file: turbo, SFT or a merge of both.

=== heartmula

**HeartMuLa** writes a song as one long take: vocals and band come out of the same model. Free for any use.
- The style is five to ten short tags, such as `rap,male,dark,trumpet,drums`. It does not read sentences.
- It finds speed, key and end by itself; `bpm`, `key` and `meter` only guide the lyrics. `seconds` sets the longest it may get.
- `cfg` higher follows style and words more closely.

=== minimax_music

**MiniMax Music 3** makes songs up to 6 minutes. It is the slowest and needs about 16 GB of VRAM.
- It likes a long style text in three parts: Global Metadata, Vocal Details, Arrangement. The writer writes it that way.
- The song ends by itself. `seconds` only sets the longest it may get.

=== yue2

**YuE2** is made for English and Chinese songs. Its licence does not allow commercial use.
- `score` `melody and chords` keeps the song together. `none` is faster and looser.
- `abc` takes a score you edited or one read from another song.
- The song ends by itself. `seconds` only sets the longest it may get.

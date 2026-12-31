=== start_krea_t2i
# Krea 2: a picture from words
1. **02** pick a shape on **Image & Video Size**.
2. **03** type what you want in **Image Prompt**.
3. Press **Run**. **05** shows it being made, then the result.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

=== start_anima_t2i
# Anima: a picture from words
1. **02** pick a shape on **Image & Video Size**.
2. **03** type what you want in **Image Prompt**.
3. Press **Run**. **05** shows it being made, then the result.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

=== start_moss_t2i
# MOSS Image: a picture from words
1. **02** pick a shape on **Image & Video Size**.
2. **03** type what you want in **Image Prompt**.
3. Press **Run**. **05** shows it being made, then the result.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

=== start_minimax_t2i
# MiniMax H3 Image: a picture from words
1. **02** pick a shape on **Image & Video Size**.
2. **03** type what you want in **Image Prompt**.
3. Press **Run**. **05** shows it being made, then the result.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

=== start_krea_edit
# Krea 2: change a picture
1. **02** put the picture on **Image References** as *image A*.
2. **03** pick the job in the **Edit** row of **Image Prompt**, and say what changes.
3. Press **Run**.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Good at:** photos, faces, two people into one new scene. **Weaker at:** drawings, unless you load an anime checkpoint.

=== start_moss_edit
# MOSS Image: change a picture
1. **02** put the picture on **Image References**.
2. **03** type the change: `change her skirt to yellow`.
3. Press **Run**.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Good at:** quick, exact changes that leave the rest alone. **Weaker at:** new poses; use MiniMax or Krea for those.

=== start_minimax_edit
# MiniMax H3 Image: change a picture
1. **02** put the picture on **Image References**.
2. **03** type the change, several at once are fine.
3. Press **Run**.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Good at:** many pictures at once, new poses, lettering, very large pictures. **Costs:** the largest files and the most memory.

=== start_anima_edit
# Anima: change a drawing
1. **02** put the drawing on **Image References**.
2. **03** type the change: `give him round glasses`.
3. Press **Run**.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Good at:** anime and drawings. It draws the picture anew while it reads yours, so small things nobody named can shift. For photos use Krea 2 or MOSS.

=== start_krea_character
# Krea 2: the same character in new pictures
1. **02** put the avatar on **Same Character**.
2. **03** describe the *new picture* in **Image Prompt**: pose, clothes, place, light.
3. Press **Run**. For the next picture change only the words.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Always start from the original avatar.** With a result as the next avatar small errors add up and the person drifts.

=== start_moss_character
# MOSS Image: the same character in new pictures
1. **02** put the avatar on **Same Character**. Set **the avatar is a** to *photo* or *drawing or 3D*, whichever it is. For a photo of a person take the Krea 2 or MiniMax workflow: MOSS keeps drawn characters, not the face of a photo.
2. **03** describe the *new picture* in **Image Prompt**: pose, clothes, place, light.
3. Press **Run**. For the next picture change only the words.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Always start from the original avatar.** With a result as the next avatar small errors add up and the person drifts.

=== start_minimax_character
# MiniMax H3 Image: the same character in new pictures
1. **02** put the avatar on **Same Character**.
2. **03** describe the *new picture* in **Image Prompt**: pose, clothes, place, light.
3. Press **Run**. For the next picture change only the words.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Always start from the original avatar.** With a result as the next avatar small errors add up and the person drifts.

=== start_anima_character
# Anima: the same character in new pictures
1. **02** put the avatar on **Same Character**.
2. **03** describe the *new picture* in **Image Prompt**: pose, clothes, place, light.
3. Press **Run**. For the next picture change only the words.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why. On a finished setup you only touch two things: the pictures (02) and the words (03).

**Always start from the original avatar.** With a result as the next avatar small errors add up and the person drifts.

=== model_krea2
# 01 · Model
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | krea2_photographic_turbo_fp8_scaled | diffusion_models | [Civitai](https://civitai.com/models/3016926?modelVersionId=3458084) |
| Text encoder | Huihui-Qwen3-VL-4B-Instruct-abliterated-Q8_0.gguf | text_encoders | [Hugging Face](https://huggingface.co/noctrex/Huihui-Qwen3-VL-4B-Instruct-abliterated-GGUF/blob/main/Huihui-Qwen3-VL-4B-Instruct-abliterated-Q8_0.gguf) |
| VAE | qwen_image_vae | vae | [Hugging Face](https://huggingface.co/Comfy-Org/Krea-2/blob/main/vae/qwen_image_vae.safetensors) |

Other Krea 2 models, encoders and VAEs: [Comfy-Org/Krea-2](https://huggingface.co/Comfy-Org/Krea-2).

The list at the bottom of **Load Image Model** holds the sampling **profiles** for this family of models; each checkpoint starts with its own default (`★`). Click one to use it. What you change by hand afterwards is listed there: **Revert to profile** undoes it, **Save changes** or **Save as…** keeps it. When a newer version of your checkpoint is in the folder, a button offers to switch; your profiles come along.

Leave the **Turbo** button off: these Krea 2 checkpoints are fast ones already (8 steps).

=== model_anima
# 01 · Model
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | AnimaIka_v52 | diffusion_models | [Civitai](https://civitai.com/models/2426265?modelVersionId=3491574) |
| Text encoder | qwen_0.6b_ace15 | text_encoders | [Hugging Face](https://huggingface.co/Comfy-Org/ACE-Step-1.5/blob/main/split_files/text_encoders/qwen_0.6b_ace15.safetensors) |
| VAE | wan_2.1_vae | vae | [Hugging Face](https://huggingface.co/Comfy-Org/Wan-2.1/blob/main/split_files/vae/wan_2.1_vae.safetensors) |

The base model is [circlestone-labs/Anima](https://huggingface.co/circlestone-labs/Anima).

The list at the bottom of **Load Image Model** holds the sampling **profiles** for this family of models; each checkpoint starts with its own default (`★`). Click one to use it. What you change by hand afterwards is listed there: **Revert to profile** undoes it, **Save changes** or **Save as…** keeps it. When a newer version of your checkpoint is in the folder, a button offers to switch; your profiles come along.

## Turbo: 12 steps in place of 40
The **Turbo** button on **Load Image Model** switches to the turbo profile: a speed LoRA with its settings, about 6 seconds in place of 40 for 2 MP. Press it again for the normal profile. The list holds both kinds, and picking one sets the button to match. The turbo ones:

| Profile | LoRA | Settings | For |
|---|---|---|---|
| 12 steps, MIX (default) | [Turbo-ANIMA MIX](https://civitai.com/models/2619830) | CFG 1, `er_sde` / `simple` | closest to the look of your checkpoint |
| 8 steps, MIX | the same | CFG 1 | fastest; with two people one can go missing |
| 12 steps, official | [Anima Turbo v0.2](https://civitai.com/models/2560840) | CFG 1, `euler` / `simple` | the one by Anima's makers |
| 8 steps with CFG | [HaDeS Faithful](https://huggingface.co/DeVilDoNia/HaDeS-Anima-Turbo) | CFG 3.5, `euler` / `simple` | when you need a negative prompt |

**For changing a picture leave turbo off:** 40 steps keep the pose and small things, turbo draws more of it anew. For new pictures and the same character it is fine.

All at strength 1. At CFG 1 a negative prompt does nothing. Put the files into `loras`, any subfolder; Civitai asks for a login, so the pack cannot fetch MIX for you.

=== model_moss_image
# 01 · Model
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | snofsMossV1_2_SFT | diffusion_models | [Civitai](https://civitai.com/models/3057904?modelVersionId=3538835) |
| Model, anime | hassakuMoss3 | diffusion_models | [Civitai](https://civitai.com/models/3042737?modelVersionId=3519053) |
| Text encoder | qwen3.5-9b-heretic-ara-v1_nvfp4_convrot_int8 | text_encoders | [Hugging Face](https://huggingface.co/rockerBOO/Qwen3.5-9B-heretic-ara-v1-nvfp4-convrot-int8) |
| VAE | flux2-vae | vae | [Hugging Face](https://huggingface.co/Comfy-Org/MOSS-Image/blob/main/vae/flux2-vae.safetensors) |
| Turbo LoRA for SNOFS and edits (optional) | moss_sft_4step_chk60000_rank_64_lora_comfyui | loras | [Civitai](https://civitai.com/models/3006599?modelVersionId=3501275) |
| Turbo LoRA for Hassaku and same character (optional) | MOSS_Image_SFT_8_steps_dmd_Latest | loras | [Civitai](https://civitai.com/models/3006599?modelVersionId=3478963) |

Base models and other encoders: [Comfy-Org/MOSS-Image](https://huggingface.co/Comfy-Org/MOSS-Image).

The list at the bottom of **Load Image Model** holds the sampling **profiles** for this family of models; each checkpoint starts with its own default (`★`). Click one to use it. What you change by hand afterwards is listed there: **Revert to profile** undoes it, **Save changes** or **Save as…** keeps it. When a newer version of your checkpoint is in the folder, a button offers to switch; your profiles come along.

## Turbo: 8 steps in place of 30 to 50
The **Turbo** button on **Load Image Model** switches to the turbo profile: a speed LoRA with its settings, about 10 seconds for 2 MP. Press it again for the normal profile. The list holds both kinds, and picking one sets the button to match.

- **SNOFS 1.2:** the 4-step LoRA at strength **0.8**, 8 steps, CFG 1, `euler` / `normal`. The maker of the checkpoint asks for less than full strength; at 1 skin and light turn hard. The menu has *full strength* too.
- **SNOFS 1.1a:** the same LoRA at strength 1.
- **Hassaku (anime):** the 8-step DMD LoRA at 0.7, the value its maker gives.

The strength is the **turbo_strength** field under **turbo_lora**; the profile sets it for you and shows it in its name.

=== model_minimax_image
# 01 · Model
| Part | File | Folder | Get it |
|---|---|---|---|
| Model | binyuan_H3image_edit_V2.0 | diffusion_models | [Civitai](https://civitai.com/models/3053265?modelVersionId=3489707) |
| Text encoder | qwen3vl_32b_heretic_minimax_h3_nvfp4 | text_encoders | [Hugging Face](https://huggingface.co/Momoking/Qwen3-VL-32B-Heretic-MiniMax-H3-NVFP4) |
| VAE | minimax_h3_image_vae_fp16 | vae | [Hugging Face](https://huggingface.co/Comfy-Org/MiniMax-H3-Image/blob/main/vae/minimax_h3_image_vae_fp16.safetensors) |

Base model: [Comfy-Org/MiniMax-H3-Image](https://huggingface.co/Comfy-Org/MiniMax-H3-Image).

The list at the bottom of **Load Image Model** holds the sampling **profiles** for this family of models; each checkpoint starts with its own default (`★`). Click one to use it. What you change by hand afterwards is listed there: **Revert to profile** undoes it, **Save changes** or **Save as…** keeps it. When a newer version of your checkpoint is in the folder, a button offers to switch; your profiles come along.

Leave the **Turbo** button off: this model runs in 6 steps already.

=== editlora_krea2
## Edit LoRA: nothing to pick here
Krea's edit LoRAs follow the job you pick on **Image Prompt** and download by themselves:

| LoRA | Runs for |
|---|---|
| general edit v2 | in-place, add or remove an object, background, restyle |
| identity edit v2 | same character, two people |

=== editlora_moss_image
## Edit LoRA: leave it on `auto`
| LoRA | `auto` takes it for | Why |
|---|---|---|
| MOSS image edit | changing a picture (*in-place*) | keeps everything you do not name |
| SnapRef v4 | *same character, new picture*, **the avatar is a** on *drawing or 3D* | carries a drawn person, not the picture; a *photo* gets the general edit LoRA |
| armV5 | never | an older one; only recolouring worked in our tests |

They are not interchangeable: the first one hardly changes a drawing for a new scene, the second gives a photo another face and does not leave the rest of a picture alone. MOSS cannot edit with it `off`. The right file downloads by itself.

=== editlora_anima
## Edit LoRA: leave it on `auto`
| LoRA | `auto` takes it for | Why |
|---|---|---|
| AnimaEdit v4 | changing a picture (*in-place*) | trained on before and after pairs |
| SnapRef v3 | *same character, new picture* | carries a character into a new drawing |
| AnimeEdit v2 | never | made for another node (Cosmos Reference); it cannot read pictures here |

One reason to pick by hand: for a same character picture with a richer background, choose AnimaEdit; clothes and marks then hold less tightly.

=== editlora_minimax_image
## Edit LoRA: leave it on `auto`
`auto` puts **Reference fidelity E10** on for every job; it keeps faces, clothes and colours closer to your pictures. The model can edit with it `off` too, a little less exact. Other MiniMax edit LoRAs (outpaint, swap by colour) are for special jobs: pick one here only when you do that job.

=== loras
## LoRA Stack
Your own style and character LoRAs. Speed and edit LoRAs do **not** belong here: they have their own places on **Load Image Model**.

=== size_krea2
# 02 · Size
Pick a size at the bottom of **Image & Video Size**, or set `aspect` and `megapixels`. Start at 1 to 1.5 MP; the second pass doubles it.

=== sizeedit_krea2
## Size
**Image & Video Size** on `closest to input` keeps the shape of the picture being edited. Start at 1 to 1.5 MP; the second pass doubles it.

=== sizechar_krea2
## Size
`3:4` for a portrait, `2:3` for a full body: the larger the figure, the better the face. Start at 1 to 1.5 MP; the second pass doubles it.

=== size_anima
# 02 · Size
Pick a size at the bottom of **Image & Video Size**, or set `aspect` and `megapixels`. 2 MP, straight at full size.

=== sizeedit_anima
## Size
**Image & Video Size** on `closest to input` keeps the shape of the picture being edited. 2 MP, straight at full size.

=== sizechar_anima
## Size
`3:4` for a portrait, `2:3` for a full body: the larger the figure, the better the face. 2 MP, straight at full size.

=== size_moss_image
# 02 · Size
Pick a size at the bottom of **Image & Video Size**, or set `aspect` and `megapixels`. 2 MP or more, straight at full size.

=== sizeedit_moss_image
## Size
**Image & Video Size** on `closest to input` keeps the shape of the picture being edited. 2 MP or more, straight at full size.

=== sizechar_moss_image
## Size
`3:4` for a portrait, `2:3` for a full body: the larger the figure, the better the face. 2 MP or more, straight at full size.

=== size_minimax_image
# 02 · Size
Pick a size at the bottom of **Image & Video Size**, or set `aspect` and `megapixels`. 4 to 16 MP, straight at full size. Out of memory: go down to 4.

=== sizeedit_minimax_image
## Size
**Image & Video Size** on `closest to input` keeps the shape of the picture being edited. 4 to 16 MP, straight at full size. Out of memory: go down to 4.

=== sizechar_minimax_image
## Size
`3:4` for a portrait, `2:3` for a full body: the larger the figure, the better the face. 4 to 16 MP, straight at full size. Out of memory: go down to 4.

=== pictures_krea_edit
# 02 · Your pictures
**Image A** is the picture being edited. **Image B** lends something and is used by the two-picture jobs only. Set A or B on the card.

| Job | A | B |
|---|---|---|
| in-place, add, remove, restyle | the picture | – |
| swap background | the person | the new place |
| two people into new scene | first person | second person |
| two references | the picture | what it takes over |

**Krea Edit Settings** says how strongly each picture is copied: `ref_boost` 2 is a good start, higher copies more. **Two people:** its presets at the bottom choose between *new outfits* (only face and hair are taken) and *keep their clothes*.

=== pictures_moss_edit
# 02 · Your pictures
**Image 1 is the one being edited.** Up to 3 more can lend a thing. Drag cards to change the order, switch a card off to leave it out; each card says what it is used for.

- Name the source in the prompt: `put the jacket from image 2 on her`.
- A picture of just the thing works best. If it shows a person too, write `jacket` in **focus** on its card, so only that is cut out.
- The edit LoRA learned mostly from single pictures, so a second one is less certain than a plain change.

=== pictures_minimax_edit
# 02 · Your pictures
**Picture 1 is the one being edited.** Up to 15 more can lend a person, a thing or a place; no other model here takes so many. Drag cards to change the order; each card says what it is used for.

- Name the source in the prompt: `she wears the jacket from picture 2`.
- **description** on a card tells the writer what to take: `only the jacket`.
- **focus** cuts that thing out, so nothing else of the picture is used.

=== pictures_anima_edit
# 02 · Your pictures
**Image 1 is the one being edited.** Up to 2 more can lend a thing; a fourth is not read. Drag cards to change the order; each card says what it is used for.

- Name the source in the prompt: `she wears the scarf from image 2`.
- **focus** on a card cuts one thing out of a busy picture.

=== pictures_krea_character
# 02 · The character
Krea reads **one** picture, the first.

- **clothes**: *new, from the prompt*, or *same as the avatar* for a fixed costume.
- **style of the new picture**: leave it to keep the avatar's style, or redraw the character as a photo, anime, 3D or a painting.

**A good avatar:** one person, sharp, the face large and evenly lit, from the front or slightly turned, marks you care about in view. **Saved character…** brings one you keep under **People** in the sidebar.

The node also sets the identity LoRA, the strength and the placement for you. With new clothes it shows Krea the head only.

=== pictures_moss_character
# 02 · The character
Up to **4** pictures of the same character: front first, then a side view and a full body.

- **clothes**: *new, from the prompt*, or *same as the avatar* for a fixed costume.
- **style of the new picture**: leave it to keep the avatar's style, or redraw the character as a photo, anime, 3D or a painting.

**A good avatar:** one person, sharp, the face large and evenly lit, from the front or slightly turned, marks you care about in view. **Saved character…** brings one you keep under **People** in the sidebar.

=== pictures_minimax_character
# 02 · The character
Several pictures of the same character help: front first, then a side view and a full body.

- **clothes**: *new, from the prompt*, or *same as the avatar* for a fixed costume.
- **style of the new picture**: leave it to keep the avatar's style, or redraw the character as a photo, anime, 3D or a painting.

**A good avatar:** one person, sharp, the face large and evenly lit, from the front or slightly turned, marks you care about in view. **Saved character…** brings one you keep under **People** in the sidebar.

=== pictures_anima_character
# 02 · The character
Up to **3** pictures, in one of two ways:

- **One character from more sides:** front first, then a side view or a full body.
- **Two characters in one scene:** one picture each. Say who does what: `the woman from image 1 and the man from image 2 share an umbrella, she wears a blue dress, he wears a grey suit`. Give each one their own clothes, or they get mixed.

- **clothes**: *new, from the prompt*, or *same as the avatar* for a fixed costume.
- **style of the new picture**: leave it to keep the avatar's style, or redraw the character as anime, 3D or a painting.

**A good avatar:** one person, sharp, the face large and evenly lit, from the front or slightly turned, marks you care about in view. **Saved character…** brings one you keep under **People** in the sidebar.

=== writer
## The prompt writer
The buttons on **Image Prompt**: **Idea for writer** lets the writer turn your words into the form this model likes; it looks at your pictures too. **Raw prompt** sends your words unchanged. **Final Prompt Report** shows what the model really got: read it when a picture surprises you.

Default writer: [Qwen3.8-9B Distill Heretic](https://huggingface.co/mradermacher/Qwen3.8-9B-Distill-uncensored-heretic-GGUF) (Q4); [Gemma 4 E4B](https://huggingface.co/llmfan46/gemma-4-E4B-it-ultra-uncensored-heretic-GGUF) keeps closest to your words; the 4B fits 8 to 12 GB cards. They download by themselves. Lower **creativity** when it adds too much.

=== prompt_krea_t2i
# 03 · What you want
Plain sentences: who, doing what, wearing what, where, in which light, and the kind of picture (photo, drawing, film still).

=== prompt_moss_t2i
# 03 · What you want
Plain sentences: who, doing what, wearing what, where, in which light, and the kind of picture (photo, drawing, film still). For Hassaku start with `masterpiece`; tags work too.

=== prompt_minimax_t2i
# 03 · What you want
Plain sentences: who, doing what, wearing what, where, in which light, and the kind of picture (photo, drawing, film still). Long, concrete descriptions work best; put lettering in "quotes".

=== prompt_anima_t2i
# 03 · What you want
Tags, or a plain description: with **Idea for writer** the writer turns it into Anima tags. Name the show, the character, the `@artist` or the era when you want one.

=== prompt_krea_edit
# 03 · What changes
Say only the change; what you do not mention stays. The **Edit** row picks the job.

- `change her skirt to yellow`
- `make her wear a red headband that says "hi"`
- `remove the man in the background`
- `make it night, street lamps on`

Say which one when there are several: `the woman on the left`.

| You see | Try |
|---|---|
| Nothing changed | another seed, or say it more directly: `replace the blue skirt with a yellow one` |
| Too much changed | one change per run; a higher `ref_boost` on image A |
| Faces of two people get mixed | name each one's place and outfit: `on the left the woman with red hair, in a black coat` |

=== prompt_moss_edit
# 03 · What changes
Say only the change; what you do not mention stays. The **Edit** row picks the job.

- `change her skirt to yellow`
- `make her wear a red headband that says "hi"`
- `remove the man in the background`
- `make it night, street lamps on`

Say which one when there are several: `the woman on the left`.

| You see | Try |
|---|---|
| Nothing changed | another seed, or say it more directly: `replace the blue skirt with a yellow one` |
| Too much changed | one change per run, then edit the result again |
| The new thing stands beside the old one | `remove the dog` first, then add the cat in a second run |
| Wrong letters, or a new pose is ignored | use MiniMax H3 Image |

With **Raw prompt**, call the pictures `image 1`, `image 2`.

=== prompt_minimax_edit
# 03 · What changes
Say only the change; what you do not mention stays. The **Edit** row picks the job.

- `change her skirt to yellow`
- `make her wear a red headband that says "hi"`
- `remove the man in the background`
- `make it night, street lamps on`

Say which one when there are several: `the woman on the left`.

| Edit | Use it to |
|---|---|
| in-place | change things in picture 1, with or without other pictures (start here) |
| combine references | build one new picture from several: a person, a place, an outfit |
| character swap | replace a person in picture 1 with the one from picture 2 |
| place or prop | put something into a place from another picture |

| You see | Try |
|---|---|
| Too much changed | say what stays: `keep her pose and the background` |
| The wrong thing came from picture 2 | fill in its **description** or **focus** |
| A swapped person looks mixed | name what they keep: `he still sits and holds the cup` |

With **Raw prompt**, call the pictures `<Picture 1>`, `<Picture 2>`.

=== prompt_anima_edit
# 03 · What changes
Say only the change; what you do not mention stays. The **Edit** row picks the job.

- `change her skirt to yellow`
- `give him round glasses`
- `remove the man in the background`
- `make it night, street lamps on`

Say which one when there are several: `the woman on the left`.

| You see | Try |
|---|---|
| Pose moved, or glasses or a held thing went missing | turn the **Turbo** button off, and name them: `keep her glasses and the book` |
| Only half of it changed | another seed |
| The time of day hardly changes | press **Raw prompt** and write just that: `Make it night outside the window` |

With **Raw prompt**, call the pictures `image 1`, `image 2`.

=== prompt_krea_character
# 03 · The new picture
Describe the picture, not the person: the avatar carries the face. In this order: what they do, how much of the body shows and from which side, **every garment**, the place, the light.

`She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left.`

| You see | Try |
|---|---|
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | a closer crop (`waist up`), a sharper avatar, another seed |
| A drawn avatar in a photographic world | an anime Krea checkpoint on **Load Image Model** |

=== prompt_moss_character
# 03 · The new picture
Describe the picture, not the person: the avatar carries the face. In this order: what they do, how much of the body shows and from which side, **every garment**, the place, the light.

`She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left.`

| You see | Try |
|---|---|
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | a closer crop (`waist up`), a sharper avatar, another seed |
| The style changed | set **style of the new picture**, and use a checkpoint made for that style |

=== prompt_minimax_character
# 03 · The new picture
Describe the picture, not the person: the avatar carries the face. In this order: what they do, how much of the body shows and from which side, **every garment**, the place, the light.

`She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left.`

| You see | Try |
|---|---|
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | a closer crop (`waist up`), a sharper avatar, another seed |
| The style changed | set **style of the new picture**. Faces get less exact far above 9 MP |

=== prompt_anima_character
# 03 · The new picture
Describe the picture, not the person: the avatar carries the face. In this order: what they do, how much of the body shows and from which side, **every garment**, the place, the light.

`She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left.`

| You see | Try |
|---|---|
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | a closer crop (`waist up`), a sharper avatar, another seed |
| It should be a photo | Anima always draws: use Krea 2 or MiniMax |

=== render_krea2
# 04 · Making it
8 steps, CFG 1, `euler` / `simple`. Then the **second pass**: the picture is enlarged and finished in 4 steps at 0.25. That is what gives Krea its detail; `second stage` on **Image Sampling Settings** turns it off for quick tries.

Another picture from the same words: change the `seed`.

=== render_anima
# 04 · Making it
40 steps, CFG 3.5, `er_sde` / `simple` (keep these for edits); with turbo 12 steps, CFG 1. The model's **profile** sets these. One pass at full size: a second pass makes Anima worse.

Another picture from the same words: change the `seed`.

=== render_moss_image
# 04 · Making it
The model's **profile** sets steps, CFG and sampler: 50 / 3.5 for pictures, 30 / 5 for edits, 8 / 1 with turbo. One pass at full size: a second pass makes MOSS worse.

Another picture from the same words: change the `seed`.

=== render_minimax_image
# 04 · Making it
6 steps, CFG 1, `lcm` / `simple`, one pass at full size.

Another picture from the same words: change the `seed`.

=== output
# 05 · Results, and keeping your setups
- **Result Preview** shows the sampling live, then the result. Pick a second picture under "compare with…" and move the mouse to wipe between them. *Previous result* is one tab away.
- **Save Image** sorts files by family, model and day.
- **Saved Prompts & Settings** keeps a work under a name. **New** clears prompt and pictures and keeps the settings; the open one is saved on every run.
- **Run Report & Versions** lists what ran, so you can go back to an earlier version.

=== start_h3
# MiniMax H3: the video Director
1. **02** pick what to make in the top bar, write the whole video, set length and clips.
2. Press **Generate video**, look over the plan and the prompts.
3. **04** shows each part, then the whole film.

**Read the notes from left to right.** Each part of the workflow has its own note above it: what it does, what to set and why.

=== model_h3
# 01 · Models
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

The **profile** list holds whole setups: steps, passes, sound and speed-ups. Click one to use it; what you change by hand is listed there, to revert or to save. Character and style LoRAs go on **LoRA Stack**; its `▸2` button gives a LoRA its own strength in the second pass.

=== director_h3
# 02 · The Director
1. Pick what to make on the right of the top bar: text to video, references, image to video, first and last frame, last frame, continue or edit a video. Only the inputs that mode uses are shown.
2. Write the **whole video** in the box: what happens, in order, who, where, what is said and heard.
3. Set **Video length**, **Clips** (how many equal clips it is cut into, 3 to 14 s each) and a size preset (0.5 → 1 MP is quick, 1 → 2 MP is the full look).
4. **Generate video**. The writer splits the video into parts and shows **the plan**. Edit it, accept it, or have it split again.
5. Before each part you see **its prompt**; after it renders you **judge the part**. Untick what you do not want to be asked.

- **Scenes**: the top bar saves everything (prompt, media, timeline, settings) by name. **Save on every run** keeps it current.
- **Edit a video**: pick the video and the new character's picture, then whole character or head only. The swap LoRA downloads by itself if it is missing.
- **Timeline**: shows how the video is cut and the plan of the last run. Every run plans anew from its seed; the same seed keeps its plan. Pictures, videos and sounds can be pinned to a moment.
- **Settings** tab: size, sampling, second pass, speed and the prompt writer.

**Default sampling:** 8 steps, CFG 1, `lcm` / `simple`, shift video 12 / audio 3; second pass 3 steps from sigma 0.9035. Writer: the 9B downloads by itself; **Settings** has the others.

=== finish_h3
# 03 · Finish and save
- **Video Cleanup** and **Frame Interpolation** (RIFE, 24 to 48 fps) run on the finished film.
- **Save Video**: `visually lossless (auto)` keeps every detail and plays everywhere; `downscaled_copy` adds a sharper half-size copy.
- **Saved Prompts & Settings** keeps works by name.

=== watch_h3
# 04 · Watch
**Result Preview** shows the part being made, then the film; pick a second one under "compare with…" to wipe between them. **Run Report & Versions** lists the prompts and settings of every run.

=== start_song
# A song from an idea
1. Write the song you want in **idea** on the Director: what it is about, who sings, the style, the speed, the language.
2. Queue. The writer fills in singer, style, lyrics, speed and key; the song plays on **Save Song**.

Each part has its own note above it.

=== model_song
# 1 · Model
**Load Song Model** shows which files are missing and downloads them. The writer model is picked there too; Gemma 4 12B writes the best lyrics.

=== direct_song
# 2 · The song
**By hand, or half and half:** whatever you type or set yourself is kept as it is; only what stays empty, 0 or `auto` is written for you. `Put it all into the fields` copies the written song up, so you can change a line and queue again. `Everything back to auto` empties the fields.

- **Another take** of the same song: change `seed`. **Another song** from the same idea: change `writer_seed`.
- **Who sings:** leave **singer** empty and the writer picks a voice from the idea, shown in grey in the field; or type it: `raspy older man`.
- **Read before you listen:** switch `sheet_only` on. The words are written, no sound is made.
- **Your lyrics:** put section tags in square brackets on their own line: `[Verse 1]`, `[Chorus]`, `[Bridge]`, `[Outro]`. (Round brackets) are backing vocals.
- **No writer at all:** switch `writer` off and type style and lyrics.

=== save_song
# 3 · Listen and keep
**Save Song** plays the result; lyrics and settings are stored inside the file.

**Switch between songs and settings:** **Saved Prompts & Settings** keeps each song under a name, with its idea, lyrics, model settings and seeds. **New** starts an empty one. **Run Report & Versions** lists what was written and used, and keeps every run in the sidebar's Versions tab.

=== ace_flash
## This model
**ACE Music Flash** sings 30 languages, English and Polish among them, up to 10 minutes.
- The section tags may carry a hint: `[Chorus - full band, stacked harmonies]`, `[Verse 1 - whispered, piano only]`.
- `score_first` writes melody and chords before it plays. Off is faster.
- `abc` takes a score you edited or one read from another song.

=== ace_step
## This model
**ACE-Step 1.5** sings more than 50 languages, Polish among them, and takes ACE-Step LoRAs on **LoRA Stack**.
- `seconds` is exact here: long lyrics in a short song get rushed.
- `composer` plans the song before it is played. Off is faster and looser.
- **timbre** takes a recording whose sound the song should have.
- Steps, CFG, sampler and scheduler on 0 and `auto` follow the model file: turbo, SFT or a merge of both.

=== heartmula
## This model
**HeartMuLa** writes a song as one long take: vocals and band come out of the same model. Free for any use.
- The style is five to ten short tags, such as `rap,male,dark,trumpet,drums`. It does not read sentences.
- It finds speed, key and end by itself; `bpm`, `key` and `meter` only guide the lyrics. `seconds` sets the longest it may get.
- `cfg` higher follows style and words more closely.

=== minimax_music
## This model
**MiniMax Music 3** makes songs up to 6 minutes. It is the slowest and needs about 16 GB of VRAM.
- It likes a long style text in three parts: Global Metadata, Vocal Details, Arrangement. The writer writes it that way.
- The song ends by itself. `seconds` only sets the longest it may get.

=== yue2
## This model
**YuE2** is made for English and Chinese songs. Its licence does not allow commercial use.
- `score` `melody and chords` keeps the song together. `none` is faster and looser.
- `abc` takes a score you edited or one read from another song.
- The song ends by itself. `seconds` only sets the longest it may get.

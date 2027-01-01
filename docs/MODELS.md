# Models and settings

What each model family runs with in Samurai Forge, which edit jobs it offers and what those jobs set. The numbers are the
ones shipped in `presets/model_profiles.json` and the example workflows; "tested" means judged on our own runs, "assumed"
means the maker gave no numbers and the family's defaults are used. Picking a checkpoint on the **Load Image Model** node writes its
profile into **Image Sampling Settings** (see [V2.md, Model profiles](V2.md#model-profiles)).

## Families at a glance

| Family | Workflows | Edit jobs | First pass | Second stage (refine) | Start size |
| --- | --- | --- | --- | --- | --- |
| Krea 2 (Turbo merges) | `V2_krea_t2i`, `V2_krea_edit`, `V2_krea_character` | in-place, add object, remove object, swap background, restyle, person into scene, two people, two references | 8 steps, CFG 1, `euler` / `simple` | 4 steps at 0.25 | 1-1.5 MP, refine at 2× |
| MOSS Image | `V2_moss_t2i`, `V2_moss_edit`, `V2_moss_character` | in-place, person into scene | 50 steps, CFG 3.5, `er_sde` / `simple`; edits 8 steps, CFG 1 with the DMD turbo LoRA | none | 2 MP |
| Anima | `V2_anima_t2i`, `V2_anima_edit`, `V2_anima_character` | in-place, person into scene | 40 steps, CFG 3.5, `er_sde` / `simple` | none | 2 MP |
| MiniMax H3 Image | `V2_minimax_t2i`, `V2_minimax_edit`, `V2_minimax_character` | in-place, person into scene, combine references, character swap, place or prop | 6 steps, CFG 1, `lcm` / `simple` | none | 16 MP |
| MiniMax H3 video | `V2_h3_long_video` (the Director) | edit a video: whole character, head, any change (VFX), restyle | 8 steps, CFG 1, `lcm` / `simple`, shift video 12 / audio 3 | 3 steps `lcm` / `simple` from sigma 0.9035 | 0.5 → 1 MP quick, 1 → 2 MP full |

Songs have no second stage; the directors set these when steps, CFG, sampler and scheduler are left on 0 and `auto`:

| Song model | Steps | CFG | Sampler / scheduler | Source |
| --- | --- | --- | --- | --- |
| ACE Music Flash | 15 | 1 | ab3 / simple | ComfyUI's template |
| ACE-Step 1.5 Turbo | 8 | 1 | euler / simple, shift 3 | model card |
| ACE-Step 1.5 SFT, base | 50 | 7 | euler / simple, shift 3 | model card |
| ACE-Step 1.5 merge of SFT and Turbo | 20 | 1 | er_sde / beta | tested |
| YuE2 | 32 | 1 | dpm_2 / sgm_uniform | ComfyUI's template |
| HeartMuLa | 10 (codec) | 1.5 | temperature 1, top k 50 | the authors' code |
| MiniMax Music 3 | 30 | 1.7 | euler / simple | ComfyUI's template |

## Checkpoint profiles

What each checkpoint starts with. Every profile of a family can be picked for every model of it.

| Checkpoint | Steps | CFG | Sampler / scheduler | Refine | Source |
| --- | --- | --- | --- | --- | --- |
| Krea 2 Turbo, Krea 2 Turbo anime, SNOFS Krea 2 Turbo v1.6 | 8 | 1 | euler / simple | 4 at 0.25 | model cards and maker's page; refine tested on Turbo |
| Krea 2 Realism Fusion (photographic turbo), FinePorn V6.1 | 8 | 1 | euler / simple | 4 at 0.25 | assumed (Turbo merges) |
| FinePorn V7 | 8 | 1 | lcm / simple | 8 at 0.25, lcm / simple | tested |
| Muse by Stable Yogi V4.0 Extended | 16 | 2 | er_sde / beta | 4 at 0.3 | maker's guide (8-20 steps, CFG 1-2.5) |
| SNOFS Moss 1.1a and 1.2 SFT | 50 | 3.5 | er_sde / simple | 10 at 0.5 | maker's page (sampler, 2 MP or more, plain sentences) and showcase pictures (steps, CFG) |
| Hassaku MOSS v0.3 (anime) | 48 | 5 | euler / sgm_uniform | 10 at 0.5 | maker's page (40-50 steps, CFG 3-5, 832x1216, `masterpiece` first, negative `worst quality, jpeg artifacts, blurry`) and showcase pictures (sampler) |
| Dirty-Moss V2 / V3 | 25 | 2.5 | er_sde / simple, shift 5 | 10 at 0.5 | maker's page |
| Jib Mix Moss V3 B | 25 | 3 | er_sde / simple | 10 at 0.5 | assumed |
| AnimaIka v51 / v52 | 40 | 3.5 | er_sde / simple | 5 at 0.3 | 40 steps tested: fixes stretched limbs |
| mistoon Anima | 40 | 4.5 | er_sde / simple | 5 at 0.3 | assumed |
| MiniMax H3 Image (INT4, INT8, BF16) | 6 | 1 | lcm / simple | 3 at 0.5 | model page; lcm tested over euler |
| Eros Max 8-step Turbo v1.0 (video) | 8 | 1 | lcm / simple, shift 12 / 3, 10% video sparse attention | 3, lcm / simple | maker's notes; second pass assumed |
| Singularity V3 x Eros, TurboFusion (video) | 8 | 1 | euler / beta57, shift 12 / 3 | 3, euler / beta57 | maker's card; scheduler and second pass assumed |
| the same with the speed-up *Sol fast* | 8 | 1 | euler / beta57, Sol attention at sparseness 2.0 from 20% on both passes | 3, euler / beta57 | tested on an RTX 5080: sampling a third faster, the same video by eye; steps *6 + 2* on top halve it and are a little softer |
| Singularity V3 x Eros, no turbo (video) | 20 | 1 | euler / simple, shift 12 / 3 | 8, euler / simple | makers of its merges and quants; second pass assumed |
| the same with the LightX2V + Silver turbo LoRA | 8 | 1 | euler / simple, shift 10 / 3, strength 1 | 3, euler / simple | LoRA maker's page; second pass assumed |
| Eros Max raw (video) | 20 | 1 | res_multistep / simple, shift 12 / 3 | 8, res_multistep / simple | assumed (official H3 workflow) |
| DaSiWa MiniMax H3 Turbo (video) | 8 | 1 | euler / simple, shift 10 / 4 | 3, euler | maker's page |
| SenseNova Realita x TriPRISM (video) | 8 | 1 | euler / beta57 | 3, euler / beta57 from sigma 0.9035 | maker's page |
| PRISM DMAD (video) | 8 | 1 | euler / beta57 | 3, er_sde / linear from start | pack defaults |

Things that matter more than they look:
- **MiniMax H3 Image** carries six fixed sigma steps. Refine values other than 3 at 0.50 or 2 at 0.333 fall between them and
  smear. Resolution decides small detail, not the quantisation; its VAE works on 16-pixel cells.
- **MOSS, Anima and MiniMax H3 Image** run once, straight at full size: their templates have no Latent Upscale and no Refine.
  Only **Krea 2** draws in two passes. The nodes stay in the pack; when MOSS is refined anyway, it needs the high 0.50 denoise.
- **Sound of MiniMax H3 video.** Take it from the first pass: the second starts it again from about 70% noise with 3 steps. Speech wants
  12 steps or more (ComfyUI's H3 guide), so each video checkpoint has a *best sound* profile. Never put a turbo LoRA on a file that has turbo baked in.
- **Eros Max v1.0** can flicker without sparse attention: **Speed & Memory Settings** `sparse_attention` on, `keep_percent` 10.
- **Size grid:** `divisible_by` (default 32) rounds every size; the video Format offers 32 and 64.

## Edit jobs

The **Load Image Model** node's `edit_model` switch turns a workflow into an edit, and the Prompt's `edit_mode` picks the job. The job
picks the edit LoRA (downloaded on first use), where each picture is placed and the writer's template.

### Krea 2

`general edit` LoRA: in-place, add object, remove object, swap background, restyle, two references. `identity edit` LoRA:
person into scene, two people. Picture A is the one edited; two-picture jobs take Picture B. **Krea Edit Settings** sets how
strongly each picture is copied and offers these presets:

| Preset | Jobs | Mask (A, B) | ref_boost A / B | Position A / B | Notes |
| --- | --- | --- | --- | --- | --- |
| Two people · new scene, new outfits | two people | face, hair, neck | 2 / 2 | beside / beside | grounding 1024 px; the prompt decides clothes. Cleanest in tests |
| Two people · faces only, fastest | two people | face, hair, neck, cropped | 2 / 2 | beside / beside | 768 px, about 20% faster; bodies from the prompt |
| Two people · keep their clothes | two people | person, cropped | 2 / 2 | beside / beside | photo clothes come along |
| One person · new scene | person into scene | face, hair, neck | 2 | beside | prompt decides clothes, pose and place |
| Scene picture A + person B | two references | none | 1 / 2.5 | aligned / beside | the LoRA author's settings |
| Portrait · same framing | person into scene | none | 1.5 | aligned | the LoRA author's settings |
| Change something in the picture | in-place, add/remove object, restyle, swap background | none | 4 | aligned | the LoRA author's settings |

With two photos the writer opens with one identity sentence per photo, in photo order ("The man from the first photo: ..."),
then the request in the user's words. Restyle comes from a styled checkpoint or style LoRA, not the prompt.

### MOSS Image

`in-place` and `person into scene` (the same character in a new picture), with the MOSS edit LoRA (downloaded on first edit) in the `Moss-Image-Edit` layout. Format
`closest to input` keeps the picture's shape.

### MiniMax H3 Image

`<Picture 1>` is the picture edited; further pictures are `<Picture 2>`, `<Picture 3>`, … and the prompt says what each
gives. Replacing a whole person works best with `source` `raw` and an instruction that names what is held, for example:
"Replace the man on the left in <Picture 1> with the whole character from <Picture 2>. Take only face, hair, body and
clothing from <Picture 2>." Character swap chooses people by SAM3 phrase and position or a painted mask; `colour marks`
needs the multi-character swap LoRA.

### MiniMax H3 video (Director, mode `edit`)

| Kind | LoRA (auto-downloaded from Alissonerdx/Minimax-H3-ComfyUI) | What the idea holds |
| --- | --- | --- |
| Whole character | character swap v1.1 | the new person head to toe, one comma list starting with the gender |
| Head only | head swap v1.0 | the new head, same form |
| Any change you describe | VFX edit v1.0 (trigger `vfx_edit:`) | the change in plain words |
| Restyle the video | style transfer v1.0 (trigger `style_transfer:`) | the style in plain words |

The picture is `<Picture 1>`, the video guides from frame 0, both at strength 1. The result is as long as the source video.

## MiniMax H3 video speed and negatives

- **Speedup** node: Sol attention on the first pass only is the tested default; attention backend `comfy kitchen int8`.
  Sol is put on each pass when it samples, on top of that pass's LoRAs and preview.
- **Negative**: H3 runs at CFG 1, so the encoded negative does nothing; the Director's negative works through the
  planner and the writer, which keep it out of what they write.
- Output: the 2× decode VAE makes the final 4× the refine area, RIFE doubles 24 to 48 fps.

## Prompt writer

`source` on the Prompt node: `raw` encodes the text as written, `idea` has the local writer write it, `advanced` builds it
from subjects, camera and style fields. The default writer is Qwen3.8-9B Distill Heretic Q4 (the maker's own sampling,
thinking on); see [V2.md](V2.md#prompts) for the rest. The writer
first reads the request (explicit or not, who is present, the sex act, the look: photo, anime, 3D, …) and writes to that.
Skin stays dry unless the request asks for wetness. `checks` has a fresh-context pass of the writer re-read the prompt for
dropped or invented details; `chat_check` adds a look from an API model.

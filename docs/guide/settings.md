# Settings, profiles and presets

## Sampling Settings

<img src="../images/ui/node_sampling_settings.jpg" width="260" alt="Image Sampling Settings node">

One node holds steps, CFG, sampler, scheduler and the **second stage**: sample small, upscale the latent, sample again.
You get a bigger picture in less time and keep the first pass's composition.

| Refine denoise | Effect |
| --- | --- |
| 0.2 to 0.3 | adds real texture, keeps the picture |
| about 0.45 | starts to change faces and small objects |
| 0.6 | adds new things |

Exceptions: MOSS and MiniMax Image have their own values ([MOSS](moss.md), [MiniMax](minimax-image.md)).

## Model profiles

The **Load Image Model** node remembers settings per checkpoint. Picking a model writes its profile into Image Sampling Settings; prompts
and LoRAs stay as they are.

<img src="../images/ui/node_model.jpg" width="320" alt="Load Image Model node with its profile menu">

- **Save as…** keeps your current values as your profile for this model.
- **Set default** chooses which profile is applied; **Delete** removes one of yours.
- Untick **auto** to stop it changing your settings. **Apply** applies on demand.

Shipped values per checkpoint: [MODELS.md](../MODELS.md).

### Turbo

For a model you run with a speed LoRA some of the time. Off by default; turbo profiles are yours to make, none are shipped.

1. On **Load Image Model**, switch **turbo** on and pick **turbo_lora** and **turbo_strength**.
2. Set steps, CFG, sampler and the rest on **Image Sampling Settings**.
3. Press **Save as…**. While turbo is on this saves a turbo profile, LoRA and strength included; your normal profiles stay as they are.

- Switching **turbo** brings the matching profile: the turbo one with its LoRA, or your normal one. Without a saved normal
  profile you get back the values you had before. The **profile** menu, **Set default** and **Delete** act on the side that is on.
- **turbo by default** is remembered per model: picking that model turns turbo on, picking one without the tick turns it off. This works with **auto** off too.
- The LoRA goes on before the LoRA Stack, and on **second_model** too. Do not also switch it on in the stack, or it counts twice.
- With turbo off the LoRA is not loaded. Switching turbo loads the model again.

Workflows saved before turbo open with it off. `tools/fit_model_node.py BACKUP_DIR FILE...` moves the nodes below the taller Load Image Model node down
(in the GitHub repository, not in the registry package).

## Picture size

Pick a named size at the bottom of **Image & Video Size**, or set aspect and megapixels. `closest to input` follows your reference
picture.

## Saved works and presets

| Thing | Keeps | Where |
| --- | --- | --- |
| **Saved Prompts & Settings** node | your works: prompt, pictures or song, and settings; **New** clears prompt, pictures and song, keeps settings | each image and song workflow |
| Edit preset | job, LoRA, strengths, masks | Krea Edit Settings |
| Scene | a whole video project | Director top bar |
| Versions | your workflow, one per finished run | sidebar |

Your data is in `ComfyUI/models/SamuraiForge/`. Back up that folder to keep it.

## Where files are saved

Every save node sorts by family, model and day: `output/MOSS Image/<model file>/2026-12-30/t2i_<seed>_00001_.png`. Change it in
**filename_prefix**. These words are filled in on each run: `%family_name%`, `%model%`, `%date:yyyy-MM-dd%`, `%mode%`, `%seed%`,
`%source%`, `%category%`, `%action%`, and `%title%` on **Save Song**.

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

The **Load Image Model** node has one list of profiles per model family, and each checkpoint remembers which one it starts with. Picking a model writes its profile into Image Sampling Settings; prompts
and LoRAs stay as they are.

<img src="../images/ui/node_model.jpg" width="320" alt="Load Image Model node with its profile menu">

- **Save** updates the profile in the menu with the values as they are now. On a profile that came with the pack it makes your own copy.
- **Save as…** keeps your current values as a new profile that every model of the family can use.
- **Make this model's default** pins the profile in the menu to this checkpoint; other models keep theirs. **Delete** removes one of yours for the whole family.
- **A newer version of a checkpoint** (V1_1a to V1_2): your profiles and the shipped one carry over by name. When the file of a workflow is
  gone or a later version is in the folder, a button on the node switches to it and brings its settings.
- Untick **auto** to stop it changing your settings. **Apply** applies on demand.

Shipped values per checkpoint: [MODELS.md](../MODELS.md).

### Turbo

For a model you run with a speed LoRA some of the time. Off by default. MOSS and Anima checkpoints come with turbo profiles; for others make your own:

1. On **Load Image Model**, press **Turbo** and pick **turbo_lora** and **turbo_strength**.
2. Set steps, CFG, sampler and the rest on **Image Sampling Settings**.
3. Press **Save as…**. While turbo is on this saves a turbo profile, LoRA and strength included; your normal profiles stay as they are.

- The **profile** menu lists normal and turbo profiles together, turbo ones start with *turbo:*. Picking one switches **Turbo** on or off to match.
- **Turbo** on brings this model's turbo default, off its normal default. **Make this model's turbo default** sets the first one.
- Picking another model keeps **Turbo** as it is, unless that model has turbo built in or no turbo profile: then it goes off.
- **Edit**, beside it, turns the workflow into an edit. Your profile stays.
- The LoRA goes on before the LoRA Stack, and on **second_model** too. Do not also switch it on in the stack, or it counts twice.
- **turbo_strength** sits under **turbo_lora**; a turbo profile sets it and shows it in its name. 1 is what these LoRAs are made for. Another value is used only
  where a maker says so: 0.8 on SNOFS MOSS 1.2, 0.7 for the MOSS DMD LoRA.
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

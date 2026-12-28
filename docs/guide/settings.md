# Settings, profiles and presets

## Sampling Settings

<img src="../images/ui/node_sampling_settings.jpg" width="260" alt="Sampling Settings node">

One node holds steps, CFG, sampler, scheduler and the **second stage**: sample small, upscale the latent, sample again.
You get a bigger picture in less time and keep the first pass's composition.

| Refine denoise | Effect |
| --- | --- |
| 0.2 to 0.3 | adds real texture, keeps the picture |
| about 0.45 | starts to change faces and small objects |
| 0.6 | adds new things |

Exceptions: MOSS and MiniMax Image have their own values ([MOSS](moss.md), [MiniMax](minimax-image.md)).

## Model profiles

The **Model** node remembers settings per checkpoint. Picking a model writes its profile into Sampling Settings; prompts
and LoRAs stay as they are.

<img src="../images/ui/node_model.jpg" width="320" alt="Model node with its profile menu">

- **Save as…** keeps your current values as your profile for this model.
- **Set default** chooses which profile is applied; **Delete** removes one of yours.
- Untick **auto** to stop it changing your settings. **Apply** applies on demand.

Shipped values per checkpoint: [MODELS.md](../MODELS.md).

## Format

Pick a named size at the bottom of **Format**, or set aspect and megapixels. `closest to input` follows your reference
picture.

## Saved works and presets

| Thing | Keeps | Where |
| --- | --- | --- |
| **Presets** node | your works: prompt, pictures and settings; **New** clears prompt and pictures, keeps settings | each image and video workflow |
| Writer preset | writer model and sampling | Prompt Writer |
| Edit preset | job, LoRA, strengths, masks | Krea Edit Prepare |
| Scene | a whole video project | Director top bar |
| Versions | your workflow, one per finished run | sidebar |

Your data is in `ComfyUI/models/SamuraiForge/`. Back up that folder to keep it.

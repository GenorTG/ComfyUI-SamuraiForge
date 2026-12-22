# Samurai Forge node reference

Every node the pack registers, grouped as in the node menu. **Required** inputs are always shown; optional ones
are shown too and may be left unconnected. Outputs list what the node passes on.

`SAMURAI_V2_PIPE` is the pack's own wire type: it carries the model, conditioning and settings from one stage to
the next. Core ComfyUI types (`MODEL`, `CLIP`, `VAE`, `LATENT`, `IMAGE`, `MASK`, `AUDIO`) pass through unchanged.

## Image pipeline

### `SAMURAI_V2_IMAGE_DECODE` — Samurai Forge V2 · Image · Decode

Decodes the latent to images with the workflow VAE.

**Optional:** `pipe`, `vae`, `latent`, `output_scale`  
**Outputs:** `pipe`, `images`

### `SAMURAI_V2_IMAGE_ENCODE` — Samurai Forge V2 · Image · Encode

Encodes prompt text and reference images into positive/negative conditioning and the latent.

**Required:** `task`, `clip_skip`, `pipe_format`, `width`, `height`, `batch_size`  
**Optional:** `pipe`, `model`, `text`, `clip`, `vae`, `latent`, `moss_edit_format`  
**Outputs:** `pipe`, `positive`, `negative`, `latent`

### `SAMURAI_V2_IMAGE_FORMAT` — Samurai Forge V2 · Image · Format

Chooses the latent size from a preset, aspect and megapixels and makes the empty latent.

**Required:** `sizing`, `preset`, `aspect`, `megapixels`, `orientation`, `width`, `height`, `batch_size`  
**Optional:** `pipe`, `model`, `seconds`, `image`, `mask`, `seed`, `divisible_by`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_LATENT_UPSCALE` — Samurai Forge V2 · Image · Latent Upscale

Upscales an image latent before decoding, by scale, percent or target megapixels.

**Required:** `method`, `scale`  
**Optional:** `pipe`, `latent`, `mode`, `percent`, `megapixels`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_MODEL` — Samurai Forge V2 · Image · Model

Loads the image model family (Krea 2, MOSS, MiniMax image) and its clip/VAE, with dtype and optimization controls.

**Required:** `family`, `model`, `clip`, `vae`, `weight_dtype`, `optimize_for`, `clip_device`  
**Optional:** `second_model`, `edit_model`, `edit_mode`  
**Outputs:** `pipe`, `model`, `clip`, `vae`, `info`

### `SAMURAI_V2_IMAGE_PROMPT` — Samurai Forge V2 · Image · Image Prompt

Builds the prompt for image workflows from idea, subjects, camera, style and optional references.

**Required:** `source`, `text`, `negative`, `subject_1`, `subject_2`, `subject_3`, `camera`, `shot`, `angle`, `notes`, `soundscape`, `music`, `generation`, `negative_goes_to`  
**Optional:** `pipe`, `text_in`, `idea_advanced`, `style`  
**Outputs:** `pipe`, `text`

### `SAMURAI_V2_IMAGE_PROMPT_WRITER` — Samurai Forge V2 · Image · Image Prompt Writer

Writes or rewrites the image prompt locally or through an external API, with preset, sampling and retry controls.

**Required:** `writer_preset`, `seed`, `max_tokens`, `style_prefix`, `temperature`, `top_p`, `top_k`, `repetition_penalty`, `presence_penalty`, `thinking`, `checks`, `retries`  
**Optional:** `pipe`, `writer_model`, `text`, `min_p`, `dynatemp_range`, `dry_multiplier`, `length_words`, `thinking_tokens`, `writer_llm`, `llm_quantization`, `llm_context_size`, `llm_local_path`, `llm_mmproj_path`, `clip`, `llm_backend`, `api_url`, `api_key`, `api_type`, `api_model`, `api_model_custom`, `api_sampling`, `api_profile`, `api_fallback`, `auto_loras`, `chat_check`  
**Outputs:** `pipe`, `text`

### `SAMURAI_V2_IMAGE_REFERENCES` — Samurai Forge V2 · Image · Image References

Pictures for an image edit, in order, each with a name and a description: one for a single edit, two for Krea 2 multi-reference, more for MOSS Image and MiniMax H3 Image. Focus (SAM3) and the mask settings are optional; the pictures and their descriptions also go into the pipe, so the writer and the encoder see them.

**Required:** `items`, `mask_mode`, `crop_padding`, `mask_grow`, `mask_feather`, `fill_holes`, `clear_disconnected`, `min_island`  
**Optional:** `pipe`, `extra_images`, `sam3_checkpoint`  
**Outputs:** `SAMURAI_V2_PIPE`, `image`, `image_b`, `image_c`, `image_d`, `mask`, `mask_b`, `mask_c`, `mask_d`

### `SAMURAI_V2_IMAGE_REFINE` — Samurai Forge V2 · Image · Refine

Runs a second-pass refine on the latent with a refine model for more detail.

**Optional:** `pipe`, `model`, `refine_model`, `latent`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_SAMPLE` — Samurai Forge V2 · Image · Sample

Runs the sampler on the conditioning and latent to produce the image latent.

**Optional:** `pipe`, `positive`, `negative`, `latent`, `model`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_SAMPLING_SETTINGS` — Samurai Forge V2 · Image · Sampling Settings

Collects the sampling settings for the image pipeline: seed, steps, cfg, sampler, refine stage and caches.

**Required:** `seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `refine_denoise`, `refine_steps`, `use_nag`, `nag_phi`, `nag_tau`, `nag_alpha`  
**Optional:** `pipe`, `model`, `easycache`, `easycache_threshold`, `second_stage`, `refine_sampler`, `refine_scheduler`, `refine_cfg`, `refine_seed_mode`, `refine_seed`, `refine_mode`, `stage2_start`, `refine_noise_correct`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_IMAGE_SAVE` — Samurai Forge V2 · Image · Save

Saves images with a filename prefix and optional metadata.

**Required:** `filename_prefix`  
**Optional:** `pipe`, `images`, `save`  
**Outputs:** `pipe`, `images`

## Krea 2 edit

### `SAMURAI_V2_KREA_EDIT_PREPARE` — Samurai Forge V2 · Krea 2 · Edit Prepare

Prepares Krea 2 edit inputs: grounding crop, fit mode, reference boost and masks.

**Required:** `grounding_px`, `crop_to_mask`, `fit_mode`, `edit_lora`, `position_a`, `position_b`, `ref_boost_a`, `ref_boost_b`, `mask_boost_a`, `mask_boost_b`  
**Optional:** `pipe`, `image`, `image_b`, `mask`, `mask_b`  
**Outputs:** `pipe`

## MiniMax H3 video

### `SAMURAI_V2_H3_DIRECTOR` — Samurai Forge V2 · MiniMax H3 · Director

A long MiniMax H3 video on a timeline: parts with their prompts, reference assets, pictures, videos and sounds pinned to moments, and every setting for rendering, joining, writing and review.

**Required:** `seed`, `parts_json`, `story`, `settings`, `notes`, `items`, `sam3_checkpoint`  
**Optional:** `pipe`, `writer_model`, `first_frame`, `last_frame`, `source_video`, `source_audio`, `resume`  
**Outputs:** `pipe`, `images`, `audio`, `report`

### `SAMURAI_V2_H3_FIRST_PASS_PREVIEW` — Samurai Forge V2 · MiniMax H3 · First Pass Preview

Optionally decodes and saves the first pass before the refine pass.

**Required:** `enabled`, `save`, `filename_prefix`  
**Optional:** `pipe`, `decode_with`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_MODEL` — Samurai Forge V2 · MiniMax H3 · Video Model

Loads the MiniMax H3 video model with its clip, video VAE, audio VAE and decode VAE.

**Required:** `model_name`, `clip_name`, `vae_name`, `audio_vae_name`, `decode_vae_name`, `weight_dtype`, `optimize_for`  
**Optional:** `pipe`, `family`  
**Outputs:** `pipe`, `model`, `clip`, `vae`, `audio_vae`, `decode_vae`

### `SAMURAI_V2_H3_PREVIEW_SAVE` — Samurai Forge V2 · MiniMax H3 · Preview / Save

Encodes and saves the video, with codec, quality, grain, ping-pong and preview controls. After a second pass, the preview also offers the same video with the other pass's soundtrack. Switch to it in the preview. `save_other_sound` saves that copy too.

**Required:** `save`, `filename_prefix`, `encoder_preset`, `codec`, `speed`, `rate_control`, `quality`, `bitrate_mbit`, `bit_depth`, `audio_bitrate_kbps`, `film_grain`, `pingpong`, `save_metadata`, `show_preview`, `loop_preview`, `autoplay_preview`  
**Optional:** `pipe`, `images`, `audio`, `playback`, `audio_preset`, `downscaled_copy`, `downscaled_megapixels`, `downscaled_sharpen`, `save_downscaled`, `downscale_method`, `downscale_model`, `save_other_sound`  
**Outputs:** `pipe`, `video`

### `SAMURAI_V2_H3_SAMPLING_SETTINGS` — Samurai Forge V2 · MiniMax H3 · Sampling Settings

Collects the H3 sampling settings, including the first-pass/refine split and sigma start.

**Required:** `seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `shift_video`, `shift_audio`, `refine_steps`, `refine_cfg`, `refine_sampler`, `refine_scheduler`, `start_sigma`  
**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_SPEEDUP` — Samurai Forge V2 · MiniMax H3 · Experimental Speedup

Optional MiniMax H3 speedups, all off by default. Place it after Performance and Live Preview and before Encode, with no model wire into Encode, Sample or Refine. Compare the same seed with it bypassed. Sol is put on each pass when it samples, on top of that pass's LoRAs and preview.

**Required:** `sol_attention`, `sol_when`, `sol_tau`, `sol_start_percent`, `sol_end_percent`, `sol_extra_tokens`, `attention_backend`, `keep_models_for_first_pass`, `log_to_console`  
**Optional:** `pipe`, `model`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`

### `SAMURAI_V2_H3_UPSCALE_SETTINGS` — Samurai Forge V2 · MiniMax H3 · Upscale Settings

Chooses the H3 second-pass upscale model and size (percent or megapixels).

**Required:** `upscale_model`, `enabled`, `mode`, `percent`, `megapixels`  
**Optional:** `pipe`, `audio_from`  
**Outputs:** `SAMURAI_V2_PIPE`

## Prompts

### `SAMURAI_V2_PROMPT_INSPECT` — Samurai Forge V2 · Prompts · Prompt Inspect

Prints the prompt text travelling on the pipe and reports its length and structure.

**Optional:** `pipe`, `text`  
**Outputs:** `pipe`, `report`

### `SAMURAI_V2_PROMPT_WRITER_REFERENCE` — Samurai Forge V2 · Prompts · Writer Reference

A picture for the prompt writer alone. Wire it in front of the Prompt node: the writer looks at it while it writes, and nothing else in the workflow ever sees it. Say in the instructions what to take from it, for example the framing, the positions of the people or the mood.

**Required:** `pipe`, `image`, `enabled`, `instructions`  
**Optional:** `image_in`  
**Outputs:** `SAMURAI_V2_PIPE`

## Shared

### `SAMURAI_V2_FRAME_INTERPOLATE` — Samurai Forge V2 · Shared · Frame Interpolate

Interpolates frames to a higher frame rate, optionally with a frame-interpolation model.

**Required:** `enabled`, `multiplier`, `model_name`, `batch_size`, `overlap`, `scale`  
**Optional:** `pipe`, `auto`  
**Outputs:** `SAMURAI_V2_PIPE`, `frames`, `fps`

### `SAMURAI_V2_LOAD_IMAGE` — Samurai Forge V2 · Shared · Load Reference Image

Loads a reference image from the input folder, with an optional role/description and SAM3 focus masking.

**Required:** `filename`, `role`, `index`, `enabled`, `description`  
**Optional:** `pipe`, `focus`, `focus_crop`, `focus_background`, `focus_padding`, `focus_threshold`, `focus_grow`, `focus_feather`, `sam3_checkpoint`  
**Outputs:** `SAMURAI_V2_PIPE`, `IMAGE`, `MASK`

### `SAMURAI_V2_LOAD_VIDEO` — Samurai Forge V2 · Shared · Load Reference Video

Loads a reference video as frames plus its audio, with start/duration trim.

**Required:** `filename`, `role`, `start_seconds`, `duration`, `enabled`, `description`  
**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`, `frames`, `AUDIO`, `fps`

### `SAMURAI_V2_LORA_STACK` — Samurai Forge V2 · Shared · LoRA Stack

Loads a stack of LoRAs onto the model/clip from the pipe, with per-LoRA strength, per-layer targeting and optional rank limits.

**Required:** `loras`, `layer_controls`, `seed`, `skip_mismatched`, `balance`, `balance_floor`  
**Optional:** `pipe`, `model`, `clip`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`, `clip`, `triggers`, `report`

### `SAMURAI_V2_PRESETS` — Samurai Forge V2 · Shared · Workflow Presets

Capture and restore upstream pipe-node settings before queueing. Execution passes the pipe unchanged.

**Required:** `preset_name`, `presets`, `include_text`  
**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_PREVIEW` — Samurai Forge V2 · Shared · Preview

The workflow's one viewer: the sampling live while it runs, then each saved pass (first pass, final) with a wipe to compare two, videos playing in step. With it in the workflow the samplers show no preview of their own.

**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_PREVIEW_SETTINGS` — Samurai Forge V2 · Shared · Live Preview

Live sampling preview override. For MiniMax H3, select taeh3 from models/vae_approx to watch a decoded video preview while sampling.

**Required:** `enabled`, `override_default_preview`, `max_resolution`, `preview_frames`, `preview_fps`, `preview_quality`, `tiny_vae`  
**Optional:** `pipe`, `model`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_RUN_INSPECT` — Samurai Forge V2 · Shared · Run Inspect

Reports the prompt, LoRAs and settings of the run, and keeps the whole workflow as a version for the sidebar.

**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`, `report`

### `SAMURAI_V2_SINGLE_LORA` — Samurai Forge V2 · Shared · Single LoRA

Loads one LoRA with separate model and clip strengths, optional MLP-only and max-rank handling.

**Required:** `lora_name`, `enabled`, `model_strength`, `clip_strength`  
**Optional:** `pipe`, `model`, `clip`, `mlp_only`, `max_rank`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`, `clip`

### `SAMURAI_V2_VIDEO_CLEANUP` — Samurai Forge V2 · Shared · Video Cleanup

Optional same-size NVIDIA RTX passes for the finished clip: deblur restores skin and contact detail, denoise removes decode grain. Run it after interpolation.

**Required:** `enabled`, `denoise`, `denoise_quality`, `deblur`, `deblur_quality`  
**Optional:** `pipe`, `images`  
**Outputs:** `SAMURAI_V2_PIPE`, `frames`

## Performance

### `SAMURAI_V2_PERFORMANCE` — Samurai Forge V2 · Performance · Performance

Applies the performance patch stack to a model: attention backend, FFN chunking, sparse attention and SLG layers.

**Required:** `attention`, `ffn_chunks`, `sparse_attention`, `keep_percent`, `use_slg`, `slg_layers`, `slg_start`, `slg_end`  
**Optional:** `pipe`, `model`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`

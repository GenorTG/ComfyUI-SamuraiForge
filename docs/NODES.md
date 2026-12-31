# Samurai Forge node reference

Every node the pack registers, grouped as in the node menu. **Required** inputs are always shown; optional ones
are shown too and may be left unconnected. Outputs list what the node passes on.

`SAMURAI_V2_PIPE` is the pack's own wire type: it carries the model, conditioning and settings from one stage to
the next. Core ComfyUI types (`MODEL`, `CLIP`, `VAE`, `LATENT`, `IMAGE`, `MASK`, `AUDIO`) pass through unchanged.

## Image pipeline

### `SAMURAI_V2_IMAGE_CHARACTER` — Same Character

Draws the character of a picture in a new picture: Krea 2, MOSS Image, MiniMax H3 Image and Anima. It takes the place of Image References and,
on Krea 2, of Krea Edit Settings: the edit job, the edit LoRA, the masks and the reference strength are set by the node.
`clothes`: `new, from the prompt` or `same as the avatar`. `look`: `same as the avatar`, `photo`, `anime`, `3D render`, `painting`.
`avatar`: `photo` or `drawing or 3D`, what the avatar is (MOSS uses another edit LoRA for each).
`items`: a JSON list of pictures, `[{"kind": "image", "file": "name in ComfyUI's input folder"}]`.

**Required:** `items`, `clothes`, `look`  
**Optional:** `pipe`, `avatar`  
**Outputs:** `pipe`

### `SAMURAI_V2_IMAGE_DECODE` — Decode Image

Decodes the latent to images with the workflow VAE.

**Optional:** `pipe`, `vae`, `latent`, `output_scale`  
**Outputs:** `pipe`, `images`

### `SAMURAI_V2_IMAGE_ENCODE` — Encode Image Prompt

Encodes prompt text and reference images into positive/negative conditioning and the latent.

**Required:** `task`, `clip_skip`, `pipe_format`, `width`, `height`, `batch_size`  
**Optional:** `pipe`, `model`, `text`, `clip`, `vae`, `latent`, `moss_edit_format`  
**Outputs:** `pipe`, `positive`, `negative`, `latent`

### `SAMURAI_V2_IMAGE_FORMAT` — Image & Video Size

Chooses the latent size from a preset, aspect and megapixels and makes the empty latent.

**Required:** `sizing`, `preset`, `aspect`, `megapixels`, `orientation`, `width`, `height`, `batch_size`  
**Optional:** `pipe`, `model`, `seconds`, `image`, `mask`, `seed`, `divisible_by`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_LATENT_UPSCALE` — Upscale Before Image Second Pass

Upscales an image latent before decoding, by scale, percent or target megapixels.

**Required:** `method`, `scale`  
**Optional:** `pipe`, `latent`, `mode`, `percent`, `megapixels`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_MODEL` — Load Image Model

Loads the image model family (Krea 2, MOSS, MiniMax image) and its clip/VAE, with dtype and optimization controls.

**Required:** `family`, `model`, `clip`, `vae`, `weight_dtype`, `optimize_for`, `clip_device`  
**Optional:** `second_model`, `edit_model`, `edit_mode`, `turbo`, `turbo_lora`, `turbo_strength`, `edit_lora`  
**Outputs:** `pipe`, `model`, `clip`, `vae`, `info`

With `turbo` on, `turbo_lora` goes on the model (and on `second_model`) at `turbo_strength`, before the LoRA Stack. Off loads nothing of it.
See [Turbo](guide/settings.md#turbo).

`edit_lora` is for edits with MOSS, MiniMax H3 Image and Anima (on Anima and for MOSS *person into scene*, `auto` is an adapter that reads your pictures). For MOSS edits: `auto` puts the stock edit LoRA on the model and downloads it when it is missing. Pick a file there to
edit with another one. The LoRA Stack has no part in it.

### `SAMURAI_V2_IMAGE_PROMPT` — Image Prompt

Builds the prompt for image workflows from idea, subjects, camera, style and optional references.

**Required:** `source`, `text`, `negative`, `subject_1`, `subject_2`, `subject_3`, `camera`, `shot`, `angle`, `notes`, `soundscape`, `music`, `generation`, `negative_goes_to`  
**Optional:** `pipe`, `text_in`, `idea_advanced`, `style`  
**Outputs:** `pipe`, `text`

### `SAMURAI_V2_IMAGE_PROMPT_WRITER` — Image Prompt Writer

Writes or rewrites the image prompt locally or through an external API, with preset, sampling and retry controls.

**Required:** `writer_preset`, `seed`, `max_tokens`, `style_prefix`, `creativity`, `thinking`, `checks`, `retries`  
**Optional:** `pipe`, `writer_model`, `text`, `length_words`, `thinking_tokens`, `writer_llm`, `llm_quantization`, `llm_context_size`, `llm_local_path`, `llm_mmproj_path`, `clip`, `llm_backend`, `api_url`, `api_key`, `api_type`, `api_model`, `api_model_custom`, `api_profile`, `api_fallback`, `auto_loras`, `plan_steps`, `chat_check`, `api_reasoning`, `api_step_reasoning`  
**Outputs:** `pipe`, `text`

### `SAMURAI_V2_IMAGE_REFERENCES` — Image References

Pictures for an image edit, in order, each with a name and a description: one for a single edit, two for Krea 2 multi-reference, more for MOSS Image and MiniMax H3 Image. Focus (SAM3) and the mask settings are optional; the pictures and their descriptions also go into the pipe, so the writer and the encoder see them.

**Required:** `items`, `mask_mode`, `crop_padding`, `mask_grow`, `mask_feather`, `fill_holes`, `clear_disconnected`, `min_island`  
**Optional:** `pipe`, `extra_images`, `sam3_checkpoint`  
**Outputs:** `SAMURAI_V2_PIPE`, `image`, `image_b`, `image_c`, `image_d`, `mask`, `mask_b`, `mask_c`, `mask_d`

### `SAMURAI_V2_IMAGE_REFINE` — Image Second Pass

Runs a second-pass refine on the latent with a refine model for more detail.

**Optional:** `pipe`, `model`, `refine_model`, `latent`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_SAMPLE` — Generate Image

Runs the sampler on the conditioning and latent to produce the image latent.

**Optional:** `pipe`, `positive`, `negative`, `latent`, `model`  
**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_SAMPLING_SETTINGS` — Image Sampling Settings

Collects the sampling settings for the image pipeline: seed, steps, cfg, sampler, refine stage and caches.

**Required:** `seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `denoise`, `refine_denoise`, `refine_steps`, `use_nag`, `nag_phi`, `nag_tau`, `nag_alpha`  
**Optional:** `pipe`, `model`, `easycache`, `easycache_threshold`, `second_stage`, `refine_sampler`, `refine_scheduler`, `refine_cfg`, `refine_seed_mode`, `refine_seed`, `refine_mode`, `stage2_start`, `refine_noise_correct`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_IMAGE_SAVE` — Save Image

Saves images with a filename prefix and optional metadata.

**Required:** `filename_prefix`  
**Optional:** `pipe`, `images`, `save`  
**Outputs:** `pipe`, `images`

## Krea 2 edit

### `SAMURAI_V2_KREA_EDIT_PREPARE` — Krea Edit Settings

Prepares Krea 2 edit inputs: grounding crop, fit mode, reference boost and masks.

**Required:** `grounding_px`, `crop_to_mask`, `fit_mode`, `edit_lora`, `position_a`, `position_b`, `ref_boost_a`, `ref_boost_b`, `mask_boost_a`, `mask_boost_b`  
**Optional:** `pipe`, `image`, `image_b`, `mask`, `mask_b`  
**Outputs:** `pipe`

## MiniMax H3 video

### `SAMURAI_V2_H3_DIRECTOR` — Video Director

A long MiniMax H3 video on a timeline: parts with their prompts, reference assets, pictures, videos and sounds pinned to moments, and every setting for rendering, joining, writing and review.

**Required:** `seed`, `parts_json`, `story`, `settings`, `notes`, `items`, `sam3_checkpoint`  
**Optional:** `pipe`, `writer_model`, `first_frame`, `last_frame`, `source_video`, `source_audio`, `resume`  
**Outputs:** `pipe`, `images`, `audio`, `report`

### `SAMURAI_V2_H3_FIRST_PASS_PREVIEW` — Video First Pass Preview

Optionally decodes and saves the first pass before the refine pass.

**Required:** `enabled`, `save`, `filename_prefix`  
**Optional:** `pipe`, `decode_with`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_MODEL` — Load Video Model

Loads the MiniMax H3 video model with its clip, video VAE, audio VAE and decode VAE.

**Required:** `model_name`, `clip_name`, `vae_name`, `audio_vae_name`, `decode_vae_name`, `weight_dtype`, `optimize_for`  
**Optional:** `pipe`, `family`, `turbo`, `turbo_lora`, `turbo_strength`  
**Outputs:** `pipe`, `model`, `clip`, `vae`, `audio_vae`, `decode_vae`

### `SAMURAI_V2_H3_PREVIEW_SAVE` — Save Video

Encodes and saves the video, with codec, quality, grain, ping-pong and preview controls. After a second pass, the preview also offers the same video with the other pass's soundtrack. Switch to it in the preview. `save_other_sound` saves that copy too.

**Required:** `save`, `filename_prefix`, `encoder_preset`, `codec`, `speed`, `rate_control`, `quality`, `bitrate_mbit`, `bit_depth`, `audio_bitrate_kbps`, `film_grain`, `pingpong`, `save_metadata`, `show_preview`, `loop_preview`, `autoplay_preview`  
**Optional:** `pipe`, `images`, `audio`, `playback`, `audio_preset`, `downscaled_copy`, `downscaled_megapixels`, `downscaled_sharpen`, `save_downscaled`, `downscale_method`, `downscale_model`, `save_other_sound`  
**Outputs:** `pipe`, `video`

### `SAMURAI_V2_H3_SAMPLING_SETTINGS` — Video Sampling Settings

Collects the H3 sampling settings, including the first-pass/refine split and sigma start.

**Required:** `seed`, `steps`, `cfg`, `sampler_name`, `scheduler`, `shift_video`, `shift_audio`, `refine_steps`, `refine_cfg`, `refine_sampler`, `refine_scheduler`, `start_sigma`  
**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_SPEEDUP` — Video Speedups (Experimental)

Optional MiniMax H3 speedups, all off by default. Place it after Speed & Memory Settings and Live Preview Settings and before Encode Video Prompt, with no model wire into the encode, first pass or second pass nodes. Compare the same seed with it bypassed. Sol is put on each pass when it samples, on top of that pass's LoRAs and preview.

**Required:** `sol_attention`, `sol_when`, `sol_tau`, `sol_start_percent`, `sol_end_percent`, `sol_extra_tokens`, `attention_backend`, `keep_models_for_first_pass`, `log_to_console`  
**Optional:** `pipe`, `model`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`

### `SAMURAI_V2_H3_UPSCALE_SETTINGS` — Video Upscale Settings

Chooses the H3 second-pass upscale model and size (percent or megapixels).

**Required:** `upscale_model`, `enabled`, `mode`, `percent`, `megapixels`  
**Optional:** `pipe`, `audio_from`  
**Outputs:** `SAMURAI_V2_PIPE`

## Music

### `SAMURAI_V2_MUSIC_MODEL` — Load Song Model

Loads a song model (ACE Music Flash, ACE-Step 1.5, HeartMuLa, MiniMax Music 3 or YuE2) with all its files, and picks the model that writes the songs.

**Required:** `song_model`, `model_file`, `text_encoder`, `vae`  
**Optional:** `writer_llm`, `llm_quantization`, `llm_context_size`, `llm_local_path`, `llm_mmproj_path`, `clip`, `llm_backend`, `api_url`, `api_key`, `api_type`, `api_model`, `api_model_custom`, `api_profile`, `api_fallback`, `api_reasoning`  
**Outputs:** `pipe`, `model`, `clip`, `vae`

### `SAMURAI_V2_MUSIC_ACE_FLASH_DIRECTOR` — ACE Music Flash Song Director

Makes a song with ACE Music V1 Flash from an idea, in 30 languages, Polish included. Style, lyrics, speed, key and length are typed by hand or written for you.

**Required:** `pipe`, `idea`, `style`, `lyrics`, `singer`, `vocals`, `language`, `bpm`, `key`, `meter`, `seconds`, `seed`, `writer`, `writer_seed`, `creativity`, `thinking`, `checks`, `sheet_only`, `score_first`, `music_temperature`, `music_top_p`, `music_top_k`, `steps`, `cfg`, `sampler_name`, `scheduler`  
**Optional:** `abc`  
**Outputs:** `pipe`, `audio`, `style`, `lyrics`

### `SAMURAI_V2_MUSIC_ACE_STEP_DIRECTOR` — ACE-Step 1.5 Song Director

Makes a song with ACE-Step 1.5 from an idea. Style, lyrics, speed, key and length are typed by hand or written for you. Takes ACE-Step LoRAs.

**Required:** `pipe`, `idea`, `style`, `lyrics`, `singer`, `vocals`, `language`, `bpm`, `key`, `meter`, `seconds`, `seed`, `writer`, `writer_seed`, `creativity`, `thinking`, `checks`, `sheet_only`, `composer`, `composer_cfg`, `composer_temperature`, `composer_top_p`, `shift`, `steps`, `cfg`, `sampler_name`, `scheduler`  
**Optional:** `timbre`  
**Outputs:** `pipe`, `audio`, `style`, `lyrics`

### `SAMURAI_V2_MUSIC_HEARTMULA_DIRECTOR` — HeartMuLa Song Director

Makes a song with HeartMuLa from an idea, in many languages. Style tags and lyrics are typed by hand or written for you. The song finds its own speed, key and end.

**Required:** `pipe`, `idea`, `style`, `lyrics`, `singer`, `vocals`, `language`, `bpm`, `key`, `meter`, `seconds`, `seed`, `writer`, `writer_seed`, `creativity`, `thinking`, `checks`, `sheet_only`, `music_temperature`, `music_top_k`, `steps`, `cfg`  
**Outputs:** `pipe`, `audio`, `style`, `lyrics`

### `SAMURAI_V2_MUSIC_MINIMAX_MUSIC_DIRECTOR` — MiniMax Music 3 Song Director

Makes a song of up to six minutes with MiniMax Music 3 from an idea. Style, lyrics, speed and key are typed by hand or written for you.

**Required:** `pipe`, `idea`, `style`, `lyrics`, `singer`, `vocals`, `language`, `bpm`, `key`, `meter`, `seconds`, `seed`, `writer`, `writer_seed`, `creativity`, `thinking`, `checks`, `sheet_only`, `composer_cfg`, `composer_top_k`, `steps`, `cfg`, `sampler_name`, `scheduler`, `even_stereo`  
**Outputs:** `pipe`, `audio`, `style`, `lyrics`

### `SAMURAI_V2_MUSIC_YUE2_DIRECTOR` — YuE2 Song Director

Makes a song with YuE2 from an idea: made for English and Chinese. Style, lyrics, speed and key are typed by hand or written for you.

**Required:** `pipe`, `idea`, `style`, `lyrics`, `singer`, `vocals`, `language`, `bpm`, `key`, `meter`, `seconds`, `seed`, `writer`, `writer_seed`, `creativity`, `thinking`, `checks`, `sheet_only`, `score`, `music_temperature`, `music_top_p`, `music_top_k`, `steps`, `cfg`, `sampler_name`, `scheduler`  
**Optional:** `abc`  
**Outputs:** `pipe`, `audio`, `style`, `lyrics`

### `SAMURAI_V2_MUSIC_SAVE` — Save Song

Plays the song and saves it as mp3, flac or opus, with its style and lyrics beside it.

**Required:** `filename_prefix`, `format`, `save_sheet`  
**Optional:** `pipe`, `audio`  
**Outputs:** `pipe`, `audio`

## Prompts

### `SAMURAI_V2_PROMPT_INSPECT` — Final Prompt Report

Prints the prompt text travelling on the pipe and reports its length and structure.

**Optional:** `pipe`, `text`  
**Outputs:** `pipe`, `report`

### `SAMURAI_V2_PROMPT_WRITER_REFERENCE` — Picture for the Prompt Writer

A picture for the prompt writer alone. Wire it in front of the Prompt node: the writer looks at it while it writes, and nothing else in the workflow ever sees it. Say in the instructions what to take from it, for example the framing, the positions of the people or the mood.

**Required:** `pipe`, `image`, `enabled`, `instructions`  
**Optional:** `image_in`  
**Outputs:** `SAMURAI_V2_PIPE`

## Shared

### `SAMURAI_V2_FRAME_INTERPOLATE` — Frame Interpolation

Interpolates frames to a higher frame rate, optionally with a frame-interpolation model.

**Required:** `enabled`, `multiplier`, `model_name`, `batch_size`, `overlap`, `scale`  
**Optional:** `pipe`, `auto`  
**Outputs:** `SAMURAI_V2_PIPE`, `frames`, `fps`

### `SAMURAI_V2_LOAD_IMAGE` — Load Reference Image

Loads a reference image from the input folder, with an optional role/description and SAM3 focus masking.

**Required:** `filename`, `role`, `index`, `enabled`, `description`  
**Optional:** `pipe`, `focus`, `focus_crop`, `focus_background`, `focus_padding`, `focus_threshold`, `focus_grow`, `focus_feather`, `sam3_checkpoint`  
**Outputs:** `SAMURAI_V2_PIPE`, `IMAGE`, `MASK`

### `SAMURAI_V2_LOAD_VIDEO` — Load Reference Video

Loads a reference video as frames plus its audio, with start/duration trim.

**Required:** `filename`, `role`, `start_seconds`, `duration`, `enabled`, `description`  
**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`, `frames`, `AUDIO`, `fps`

### `SAMURAI_V2_LORA_STACK` — LoRA Stack

Loads a stack of LoRAs onto the model/clip from the pipe, with per-LoRA strength, per-layer targeting and optional rank limits.

**Required:** `loras`, `layer_controls`, `seed`, `skip_mismatched`, `balance`, `balance_floor`  
**Optional:** `pipe`, `model`, `clip`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`, `clip`, `triggers`, `report`

### `SAMURAI_V2_PRESETS` — Saved Prompts & Settings

Capture and restore upstream pipe-node settings before queueing. Execution passes the pipe unchanged.

**Required:** `preset_name`, `presets`, `include_text`  
**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_PREVIEW` — Result Preview

The workflow's one viewer: the sampling live while it runs, then each saved pass (first pass, final) with a wipe to compare two, videos playing in step. With it in the workflow the samplers show no preview of their own.

**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_PREVIEW_SETTINGS` — Live Preview Settings

Live sampling preview override. For MiniMax H3, select taeh3 from models/vae_approx to watch a decoded video preview while sampling.

**Required:** `enabled`, `override_default_preview`, `max_resolution`, `preview_frames`, `preview_fps`, `preview_quality`, `tiny_vae`  
**Optional:** `pipe`, `model`  
**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_RUN_INSPECT` — Run Report & Versions

Reports the prompt, LoRAs and settings of the run, and keeps the whole workflow as a version for the sidebar.

**Optional:** `pipe`  
**Outputs:** `SAMURAI_V2_PIPE`, `report`

### `SAMURAI_V2_SINGLE_LORA` — Single LoRA

Loads one LoRA with separate model and clip strengths, optional MLP-only and max-rank handling.

**Required:** `lora_name`, `enabled`, `model_strength`, `clip_strength`  
**Optional:** `pipe`, `model`, `clip`, `mlp_only`, `max_rank`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`, `clip`

### `SAMURAI_V2_VIDEO_CLEANUP` — Video Cleanup

Optional same-size NVIDIA RTX passes for the finished clip: deblur restores skin and contact detail, denoise removes decode grain. Run it after interpolation.

**Required:** `enabled`, `denoise`, `denoise_quality`, `deblur`, `deblur_quality`  
**Optional:** `pipe`, `images`  
**Outputs:** `SAMURAI_V2_PIPE`, `frames`

## Performance

### `SAMURAI_V2_PERFORMANCE` — Speed & Memory Settings

Applies the performance patch stack to a model: attention backend, FFN chunking, sparse attention and SLG layers.

**Required:** `attention`, `ffn_chunks`, `sparse_attention`, `keep_percent`, `use_slg`, `slg_layers`, `slg_start`, `slg_end`  
**Optional:** `pipe`, `model`, `vsa_start`, `vsa_end`, `vsa_min_tokens`, `vsa_dense_blocks`, `vsa_conditioning`  
**Outputs:** `SAMURAI_V2_PIPE`, `model`

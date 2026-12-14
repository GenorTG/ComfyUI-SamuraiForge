# Samurai Forge node reference

Every node registered by the pack, grouped by pipeline. Inputs marked **required** are the ones ComfyUI always shows;
optional inputs appear when you add them with the node's `+` button. Outputs list what the node passes on.

`SAMURAI_V2_PIPE` (image/video) and `SAMURAI_PIPE` (legacy) are the pack's own wire types: they carry the
model, conditioning and settings from one stage to the next. Core ComfyUI types (`MODEL`, `CLIP`, `VAE`,
`LATENT`, `IMAGE`, `MASK`, `AUDIO`) pass through unchanged.

## Image pipeline (V2)

### `SAMURAI_V2_IMAGE_COMPARE` — Samurai Forge V2 · Image · Compare

Shows reference and result images side by side in the graph.


**Optional:** `pipe`

**Outputs:** `pipe`

### `SAMURAI_V2_IMAGE_DECODE` — Samurai Forge V2 · Image · Decode

Decodes the latent to images with the workflow VAE.


**Optional:** `pipe`, `vae`, `latent`, `output_scale`

**Outputs:** `pipe`, `images`

### `SAMURAI_V2_IMAGE_ENCODE` — Samurai Forge V2 · Image · Encode

Encodes prompt text and reference images into positive/negative conditioning and

**Inputs:** `task` (COMBO), `clip_skip` (INT = -1), `pipe_format` (BOOLEAN = True), `width` (INT = 1024), `height` (INT = 1024), `batch_size` (INT = 1)

**Optional:** `pipe`, `model`, `text`, `clip`, `vae`, `latent`, `moss_edit_format`

**Outputs:** `pipe`, `positive`, `negative`, `latent`

### `SAMURAI_V2_IMAGE_FORMAT` — Samurai Forge V2 · Image · Format

Chooses the latent size from a preset, aspect and megapixels and makes the empty

**Inputs:** `sizing` (COMBO = megapixels), `preset` (COMBO = krea square 1024x1024), `aspect` (COMBO = 1:1), `megapixels` (FLOAT = 1.0), `orientation` (COMBO), `width` (INT = 1024), `height` (INT = 1024), `batch_size` (INT = 1)

**Optional:** `pipe`, `model`, `seconds`, `image`, `mask`, `seed`, `divisible_by`

**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_LATENT_UPSCALE` — Samurai Forge V2 · Image · Latent Upscale

Upscales an image latent before decoding, by scale, percent or target megapixels

**Inputs:** `method` (COMBO = auto), `scale` (FLOAT = 1.41)

**Optional:** `pipe`, `latent`, `mode`, `percent`, `megapixels`

**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_IMAGE_MODEL` — Samurai Forge V2 · Image · Model

Loads the image model family (Krea 2, MOSS, MiniMax image) and its clip/VAE, wit

**Inputs:** `family` (COMBO), `model` (COMBO), `clip` (COMBO), `vae` (COMBO), `weight_dtype` (COMBO = auto), `optimize_for` (COMBO), `clip_device` (COMBO)

**Optional:** `second_model`, `edit_model`, `edit_frame`, `edit_lora`, `edit_mode`

**Outputs:** `pipe`, `model`, `clip`, `vae`, `info`

### `SAMURAI_V2_IMAGE_PROMPT` — Samurai Forge V2 · Image · Image Prompt

Builds the prompt for image workflows from idea, subjects, camera, style and opt

**Inputs:** `source` (COMBO = raw), `text` (STRING), `negative` (STRING), `subject_1` (STRING), `subject_2` (STRING), `subject_3` (STRING), `camera` (COMBO = auto), `shot` (COMBO = auto), `angle` (COMBO = auto), `notes` (STRING), `soundscape` (STRING), `music` (STRING = N/A), `generation` (COMBO = image), `negative_goes_to` (COMBO = writer and encoder)

**Optional:** `pipe`, `text_in`, `idea_advanced`, `style`, `edit_mode`, `edit_frame`

**Outputs:** `pipe`, `text`

### `SAMURAI_V2_IMAGE_PROMPT_WRITER` — Samurai Forge V2 · Image · Image Prompt Writer

Writes or rewrites the image prompt locally or through an external API, with pre

**Inputs:** `writer_preset` (COMBO = auto), `seed` (INT = 1), `max_tokens` (INT = 4096), `style_prefix` (STRING), `temperature` (FLOAT = 0.7), `top_p` (FLOAT = 0.9), `top_k` (INT = 30), `repetition_penalty` (FLOAT = 1.05), `presence_penalty` (FLOAT = 0.5), `thinking` (BOOLEAN = True), `checks` (BOOLEAN = True), `retries` (COMBO = 1)

**Optional:** `pipe`, `writer_model`, `text`, `min_p`, `length_words`, `thinking_tokens`, `writer_llm`, `llm_quantization`, `llm_context_size`, `llm_local_path`, `llm_mmproj_path`, `clip`, `llm_backend`, `api_url`, `api_key`, `api_type`, `api_model`, `api_model_custom`, `api_sampling`, `api_profile`, `api_fallback`, `auto_loras`

**Outputs:** `pipe`, `text`

### `SAMURAI_V2_IMAGE_REFERENCES` — Samurai Forge V2 · Image · Image References

Pictures for an image edit, in order, each with a name and a description: one fo

**Inputs:** `items` (STRING = []), `mask_mode` (COMBO = no mask), `crop_padding` (FLOAT = 0.15), `mask_grow` (INT = 0), `mask_feather` (INT = 0), `fill_holes` (BOOLEAN = False), `clear_disconnected` (BOOLEAN = False), `min_island` (FLOAT = 0.5)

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

Collects the sampling settings for the image pipeline: seed, steps, cfg, sampler

**Inputs:** `seed` (INT = 0), `steps` (INT = 10), `cfg` (FLOAT = 1.0), `sampler_name` (COMBO = euler), `scheduler` (COMBO = simple), `denoise` (FLOAT = 1.0), `refine_denoise` (FLOAT = 0.25), `refine_steps` (INT = 4), `use_nag` (BOOLEAN = False), `nag_phi` (FLOAT = 4.0), `nag_tau` (FLOAT = 2.5), `nag_alpha` (FLOAT = 0.25)

**Optional:** `pipe`, `model`, `easycache`, `easycache_threshold`, `second_stage`, `refine_sampler`, `refine_scheduler`, `refine_cfg`, `refine_seed_mode`, `refine_seed`, `refine_mode`, `stage2_start`, `refine_noise_correct`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_IMAGE_SAVE` — Samurai Forge V2 · Image · Save

Saves images with a filename prefix and optional metadata.

**Inputs:** `filename_prefix` (STRING = SamuraiForgeV2)

**Optional:** `pipe`, `images`, `save`

**Outputs:** `pipe`, `images`

## Krea 2 edit (V2)

### `SAMURAI_V2_KREA_EDIT_PREPARE` — Samurai Forge V2 · Krea 2 · Edit Prepare

Prepares Krea 2 edit inputs: grounding crop, fit mode, reference boost and masks

**Inputs:** `grounding_px` (INT = 768), `crop_to_mask` (BOOLEAN = False), `fit_mode` (COMBO = fit), `edit_lora` (COMBO = auto), `position_a` (COMBO = aligned), `position_b` (COMBO = aligned), `ref_boost_a` (FLOAT = 1.0), `ref_boost_b` (FLOAT = 1.0), `mask_boost_a` (FLOAT = 1.0), `mask_boost_b` (FLOAT = 1.0)

**Optional:** `pipe`, `image`, `image_b`, `mask`, `mask_b`

**Outputs:** `pipe`

## MiniMax H3 video (V2)

### `SAMURAI_V2_H3_CONTINUITY` — Samurai Forge V2 · MiniMax H3 · Continuity

Controls how parts carry over: frames, transition, overlap, levels and memory fr

**Inputs:** `mode` (COMBO = continue), `carried_frames` (INT = 22), `transition` (COMBO = cut), `overlap_frames` (INT = 0), `match_levels` (BOOLEAN = True)

**Optional:** `pipe`, `anchor_color`, `memory_frames`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_DECODE` — Samurai Forge V2 · MiniMax H3 · Decode

Decodes H3 latents to frames and audio, with tiling and device controls.

**Inputs:** `tile_size` (INT = 256), `frames_per_pass` (INT = 0), `output_device` (COMBO = auto), `audio_normalize` (BOOLEAN = False), `audio_gain_db` (FLOAT = 0.0)

**Optional:** `pipe`, `vae`, `latent`, `audio_from`, `decode_with`

**Outputs:** `pipe`, `images`, `audio`

### `SAMURAI_V2_H3_DIRECTOR` — Samurai Forge V2 · MiniMax H3 · Director

A long MiniMax H3 video on a timeline: parts with their prompts, reference asset

**Inputs:** `seed` (INT = 0), `parts_json` (STRING = [{"text":"", "seconds":5}]), `story` (STRING), `settings` (STRING = {}), `notes` (STRING = {}), `items` (STRING = []), `sam3_checkpoint` (COMBO = auto)

**Optional:** `pipe`, `writer_model`, `first_frame`, `last_frame`, `source_video`, `source_audio`, `resume`

**Outputs:** `pipe`, `images`, `audio`, `report`

### `SAMURAI_V2_H3_ENCODE` — Samurai Forge V2 · MiniMax H3 · Encode

Encodes the H3 prompt and reference conditioning into the video latent.

**Inputs:** `clip_skip` (INT = -1)

**Optional:** `pipe`, `model`, `text`, `clip`, `vae`, `latent`, `seconds`

**Outputs:** `pipe`, `positive`, `negative`, `latent`

### `SAMURAI_V2_H3_FIRST_PASS_PREVIEW` — Samurai Forge V2 · MiniMax H3 · First Pass Preview

Optionally decodes and saves the first pass before the refine pass.

**Inputs:** `enabled` (BOOLEAN = True), `save` (BOOLEAN = True), `filename_prefix` (STRING = video/SamuraiForge_H3_first_pass)

**Optional:** `pipe`, `decode_with`, `show_preview`, `loop_preview`, `autoplay_preview`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_JOIN` — Samurai Forge V2 · MiniMax H3 · Join

Joins the previous clip with the new one using overlap and transition settings.

**Inputs:** `use_source` (BOOLEAN = False), `overlap_frames` (INT = 0), `transition` (COMBO = crossfade), `match_levels` (BOOLEAN = True)

**Optional:** `pipe`, `previous`, `images`, `audio`

**Outputs:** `pipe`, `images`, `audio`

### `SAMURAI_V2_H3_LATENT_UPSCALE` — Samurai Forge V2 · MiniMax H3 · Latent Upscale

Applies the chosen H3 latent upscale to the first-pass latent.

**Inputs:** `enabled` (BOOLEAN = True)

**Optional:** `pipe`, `latent`

**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_H3_MODEL` — Samurai Forge V2 · MiniMax H3 · Video Model

Loads the MiniMax H3 video model with its clip, video VAE, audio VAE and decode 

**Inputs:** `model_name` (COMBO), `clip_name` (COMBO), `vae_name` (COMBO), `audio_vae_name` (COMBO), `decode_vae_name` (COMBO = same), `weight_dtype` (COMBO = default), `optimize_for` (COMBO = balanced)

**Optional:** `pipe`, `family`

**Outputs:** `pipe`, `model`, `clip`, `vae`, `audio_vae`, `decode_vae`

### `SAMURAI_V2_H3_PREVIEW_SAVE` — Samurai Forge V2 · MiniMax H3 · Preview / Save

Encodes and saves the video, with codec, quality, grain, ping-pong and preview c

**Inputs:** `save` (BOOLEAN = False), `filename_prefix` (STRING = video/SamuraiForge_H3), `encoder_preset` (COMBO = auto by size), `codec` (COMBO = h265 (cpu x265)), `speed` (COMBO = slow), `rate_control` (COMBO = quality), `quality` (INT = 17), `bitrate_mbit` (INT = 40), `bit_depth` (COMBO = 10), `audio_bitrate_kbps` (INT = 320), `film_grain` (FLOAT = 0.0), `pingpong` (BOOLEAN = False), `save_metadata` (BOOLEAN = True), `show_preview` (BOOLEAN = True), `loop_preview` (BOOLEAN = True), `autoplay_preview` (BOOLEAN = True)

**Optional:** `pipe`, `images`, `audio`, `playback`, `audio_preset`

**Outputs:** `pipe`, `video`

### `SAMURAI_V2_H3_PROMPT` — Samurai Forge V2 · MiniMax H3 · H3 Prompt

Builds the prompt for MiniMax H3 video from idea, subjects, camera, sound and st

**Inputs:** `source` (COMBO = raw), `text` (STRING), `negative` (STRING), `subject_1` (STRING), `subject_2` (STRING), `subject_3` (STRING), `camera` (COMBO = auto), `shot` (COMBO = auto), `angle` (COMBO = auto), `notes` (STRING), `soundscape` (STRING), `music` (STRING = N/A), `generation` (COMBO = minimax), `negative_goes_to` (COMBO = writer and encoder)

**Optional:** `pipe`, `text_in`, `idea_advanced`, `style`, `edit_mode`, `edit_frame`

**Outputs:** `pipe`, `text`

### `SAMURAI_V2_H3_PROMPT_WRITER` — Samurai Forge V2 · MiniMax H3 · H3 Prompt Writer

Writes or rewrites the H3 video prompt locally or through an external API.

**Inputs:** `writer_preset` (COMBO = auto), `seed` (INT = 1), `max_tokens` (INT = 4096), `style_prefix` (STRING), `temperature` (FLOAT = 0.7), `top_p` (FLOAT = 0.9), `top_k` (INT = 30), `repetition_penalty` (FLOAT = 1.05), `presence_penalty` (FLOAT = 0.5), `thinking` (BOOLEAN = True), `checks` (BOOLEAN = True), `retries` (COMBO = 1)

**Optional:** `pipe`, `writer_model`, `text`, `min_p`, `length_words`, `thinking_tokens`, `writer_llm`, `llm_quantization`, `llm_context_size`, `llm_local_path`, `llm_mmproj_path`, `clip`, `llm_backend`, `api_url`, `api_key`, `api_type`, `api_model`, `api_model_custom`, `api_sampling`, `api_profile`, `api_fallback`, `auto_loras`

**Outputs:** `pipe`, `text`

### `SAMURAI_V2_H3_REFERENCES` — Samurai Forge V2 · MiniMax H3 · References

Selects the H3 input mode and reference images/video/audio for the generation.

**Inputs:** `mode` (COMBO = t2v), `ref_image_size` (COMBO = match), `frame_fit` (COMBO = match first frame)

**Optional:** `pipe`, `first_frame`, `last_frame`, `reference_video`, `reference_audio`, `reference_images`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_REFINE` — Samurai Forge V2 · MiniMax H3 · Refine

Runs the H3 refine pass that sharpens the upscaled latent.

**Inputs:** `enabled` (BOOLEAN = True)

**Optional:** `pipe`, `model`, `latent`

**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_H3_SAMPLE` — Samurai Forge V2 · MiniMax H3 · Sample First Pass

Runs the first denoising pass for a MiniMax H3 clip.

**Inputs:** `pipe_settings` (BOOLEAN = True), `steps` (INT = 8), `cfg` (FLOAT = 1.0), `sampler_name` (COMBO = euler), `scheduler` (COMBO = beta57), `shift_video` (FLOAT = 0.0), `shift_audio` (FLOAT = 0.0)

**Optional:** `pipe`, `model`, `positive`, `negative`, `latent`, `seed`

**Outputs:** `pipe`, `latent`

### `SAMURAI_V2_H3_SAMPLING_SETTINGS` — Samurai Forge V2 · MiniMax H3 · Sampling Settings

Collects the H3 sampling settings, including the first-pass/refine split and sig

**Inputs:** `seed` (INT = 0), `steps` (INT = 8), `cfg` (FLOAT = 1.0), `sampler_name` (COMBO = euler), `scheduler` (COMBO = beta57), `shift_video` (FLOAT = 0.0), `shift_audio` (FLOAT = 0.0), `refine_steps` (INT = 3), `refine_cfg` (FLOAT = 1.0), `refine_sampler` (COMBO = er_sde), `refine_scheduler` (COMBO = linear from start), `start_sigma` (FLOAT = 0.9035)

**Optional:** `pipe`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_H3_SOURCE_CLIP` — Samurai Forge V2 · MiniMax H3 · Source Clip

Passes the source clip (frames and audio) through for continue/reference jobs.


**Optional:** `pipe`

**Outputs:** `pipe`, `images`, `audio`

### `SAMURAI_V2_H3_SPEEDUP` — Samurai Forge V2 · MiniMax H3 · Experimental Speedup

Optional MiniMax H3 speedups, all off by default. Place it after Performance and

**Inputs:** `sol_attention` (BOOLEAN = False), `sol_when` (COMBO = both passes), `sol_tau` (FLOAT = 1.3), `sol_start_percent` (FLOAT = 0.2), `sol_end_percent` (FLOAT = 1.0), `sol_extra_tokens` (INT = 256), `attention_backend` (COMBO = as loaded), `keep_models_for_first_pass` (BOOLEAN = False), `log_to_console` (BOOLEAN = True)

**Optional:** `pipe`, `model`

**Outputs:** `SAMURAI_V2_PIPE`, `model`

### `SAMURAI_V2_H3_UPSCALE_SETTINGS` — Samurai Forge V2 · MiniMax H3 · Upscale Settings

Chooses the H3 second-pass upscale model and size (percent or megapixels).

**Inputs:** `upscale_model` (COMBO = minimax_h3_latent_upscaler_3d_conv_v1_fp32.pth), `enabled` (BOOLEAN = False), `mode` (COMBO = megapixels), `percent` (FLOAT = 200.0), `megapixels` (FLOAT = 1.0)

**Optional:** `pipe`

**Outputs:** `SAMURAI_V2_PIPE`

## Shared and prompting (V2)

### `SAMURAI_V2_FRAME_INTERPOLATE` — Samurai Forge V2 · Shared · Frame Interpolate

Interpolates frames to a higher frame rate, optionally with a frame-interpolatio

**Inputs:** `enabled` (BOOLEAN = False), `multiplier` (INT = 2), `model_name` (COMBO), `batch_size` (INT = 0), `overlap` (INT = 2), `scale` (FLOAT = 1.0)

**Optional:** `pipe`, `auto`

**Outputs:** `SAMURAI_V2_PIPE`, `frames`, `fps`

### `SAMURAI_V2_LOAD_IMAGE` — Samurai Forge V2 · Shared · Load Reference Image

Loads a reference image from the input folder, with an optional role/description

**Inputs:** `filename` (STRING), `role` (COMBO), `index` (INT = 1), `enabled` (BOOLEAN = True), `description` (STRING)

**Optional:** `pipe`, `focus`, `focus_crop`, `focus_background`, `focus_padding`, `focus_threshold`, `focus_grow`, `focus_feather`, `sam3_checkpoint`

**Outputs:** `SAMURAI_V2_PIPE`, `IMAGE`, `MASK`

### `SAMURAI_V2_LOAD_VIDEO` — Samurai Forge V2 · Shared · Load Reference Video

Loads a reference video as frames plus its audio, with start/duration trim.

**Inputs:** `filename` (STRING), `role` (COMBO), `start_seconds` (FLOAT = 0.0), `duration` (FLOAT = 0.0), `enabled` (BOOLEAN = True), `description` (STRING)

**Optional:** `pipe`

**Outputs:** `SAMURAI_V2_PIPE`, `frames`, `AUDIO`, `fps`

### `SAMURAI_V2_LORA_STACK` — Samurai Forge V2 · Shared · LoRA Stack

Loads a stack of LoRAs onto the model/clip from the pipe, with per-LoRA strength

**Inputs:** `loras` (STRING = {"filter":"all","items":[]}), `layer_controls` (COMBO = auto), `seed` (INT = 0), `skip_mismatched` (BOOLEAN = True), `balance` (BOOLEAN = False), `balance_floor` (FLOAT = 0.0)

**Optional:** `pipe`, `model`, `clip`

**Outputs:** `SAMURAI_V2_PIPE`, `model`, `clip`, `triggers`, `report`

### `SAMURAI_V2_PERFORMANCE` — Samurai Forge V2 · Performance · Performance

Applies the performance patch stack to a model: attention backend, FFN chunking,

**Inputs:** `attention` (COMBO), `ffn_chunks` (INT = 2), `sparse_attention` (BOOLEAN = False), `keep_percent` (FLOAT = 10.0), `use_slg` (BOOLEAN = False), `slg_layers` (STRING = 22), `slg_start` (FLOAT = 0.0), `slg_end` (FLOAT = 0.5)

**Optional:** `pipe`, `model`

**Outputs:** `SAMURAI_V2_PIPE`, `model`

### `SAMURAI_V2_PRESETS` — Samurai Forge V2 · Shared · Workflow Presets

Capture and restore upstream pipe-node settings before queueing. Execution passe

**Inputs:** `preset_name` (STRING), `presets` (STRING = {"schema_version":2,"presets":{}}), `include_text` (BOOLEAN = False)

**Optional:** `pipe`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_PREVIEW_SETTINGS` — Samurai Forge V2 · Shared · Live Preview

Live sampling preview override. For MiniMax H3, select taeh3 from models/vae_app

**Inputs:** `enabled` (BOOLEAN = False), `override_default_preview` (BOOLEAN = True), `max_resolution` (INT = 512), `preview_frames` (INT = 4096), `preview_fps` (INT = 12), `preview_quality` (INT = 80), `tiny_vae` (COMBO = taeh3-approx.safetensors)

**Optional:** `pipe`, `model`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_PROMPT_INSPECT` — Samurai Forge V2 · Prompts · Prompt Inspect

Prints the prompt text travelling on the pipe and reports its length and structu


**Optional:** `pipe`, `text`

**Outputs:** `pipe`, `report`

### `SAMURAI_V2_PROMPT_WRITER_REFERENCE` — Samurai Forge V2 · Prompts · Writer Reference

A picture for the prompt writer alone. Wire it in front of the Prompt node: the 

**Inputs:** `pipe` (SAMURAI_V2_PIPE), `image` (COMBO), `enabled` (BOOLEAN = True), `instructions` (STRING)

**Optional:** `image_in`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_REFERENCES_MANAGER` — Samurai Forge V2 · Shared · Reference Manager

Ordered picture, video and voice references, each with a name and an optional de

**Inputs:** `items` (STRING = []), `names` (STRING), `extra_video_fps` (FLOAT = 24.0)

**Optional:** `pipe`, `extra_images`, `extra_videos`, `extra_audios`, `sam3_checkpoint`

**Outputs:** `SAMURAI_V2_PIPE`

### `SAMURAI_V2_RUN_INSPECT` — Samurai Forge V2 · Shared · Run Inspect

Collects per-node timings and tensor info from the last run and emits a text rep


**Optional:** `pipe`

**Outputs:** `SAMURAI_V2_PIPE`, `report`

### `SAMURAI_V2_SINGLE_LORA` — Samurai Forge V2 · Shared · Single LoRA

Loads one LoRA with separate model and clip strengths, optional MLP-only and max

**Inputs:** `lora_name` (COMBO), `enabled` (BOOLEAN = True), `model_strength` (FLOAT = 1.0), `clip_strength` (FLOAT = 1.0)

**Optional:** `pipe`, `model`, `clip`, `mlp_only`, `max_rank`

**Outputs:** `SAMURAI_V2_PIPE`, `model`, `clip`

### `SAMURAI_V2_VIDEO_CLEANUP` — Samurai Forge V2 · Shared · Video Cleanup

Optional same-size NVIDIA RTX passes for the finished clip: deblur restores skin

**Inputs:** `enabled` (BOOLEAN = False), `denoise` (BOOLEAN = False), `denoise_quality` (COMBO = Ultra), `deblur` (BOOLEAN = False), `deblur_quality` (COMBO = Ultra)

**Optional:** `pipe`, `images`

**Outputs:** `SAMURAI_V2_PIPE`, `frames`

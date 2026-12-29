"""V2 nodes are registered separately from the frozen legacy keys."""
from . import shared, live, media, refs, masking, performance, image, upscale, swap, krea, prompting, h3, h3_director, report, browser, resources, prompt_store, model_profiles, writer_presets, krea_presets, api_profiles, image_refs, writer_reference, auto_loras, edit_loras, lora_tidy, mobile, pipe_check, scenes, chat, versions, settings, video_frame, tag_list  # noqa: F401  (these only register routes)

MODULES = (shared, media, refs, masking, performance, image, upscale, swap, krea, prompting, h3, h3_director, report, browser, resources, prompt_store, image_refs, writer_reference)
NODE_CLASS_MAPPINGS = {key: value for module in MODULES for key, value in module.NODE_CLASS_MAPPINGS.items()}
NODE_DISPLAY_NAME_MAPPINGS = {key: value for module in MODULES for key, value in module.NODE_DISPLAY_NAME_MAPPINGS.items()}

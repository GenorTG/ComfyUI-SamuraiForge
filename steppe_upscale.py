"""Steppe generative latent upscalers, vendored from ComfyUI-Steppe so the pack has no external dependency.

The `steppe` package in this folder is a verbatim copy of the upstream one (tensorforger/ComfyUI-Steppe,
GPL-3.0). Only this loader is ported here: model resolution in models/latent_upscale_models with
Hugging Face download on first use, and the spatial upscale run used by Latent Upscale's "Steppe" method.
"""
import logging
import os

import torch

import comfy.model_management
import comfy.model_patcher
import comfy.utils
import folder_paths

from .steppe import catalog
from .steppe.latent_spaces import LATENT_SPACES
from .steppe.model import load_upscaler_file
from .steppe.sampling import WINDOW_SIZE, UpscaleSettings, count_model_passes, count_temporal_windows, target_size_of
from .steppe.wan_transformer import SteppeWanTransformer

logger = logging.getLogger("steppe")

MODEL_FOLDER_NAME = "latent_upscale_models"
DTYPES = {"bfloat16": torch.bfloat16, "float32": torch.float32}
MEMORY_MARGIN = 1.2


def register_model_folder() -> None:
    if MODEL_FOLDER_NAME not in folder_paths.folder_names_and_paths:
        folder_paths.folder_names_and_paths[MODEL_FOLDER_NAME] = (
            [os.path.join(folder_paths.models_dir, MODEL_FOLDER_NAME)],
            {".safetensors"},
        )


def model_directory() -> str:
    return folder_paths.get_folder_paths(MODEL_FOLDER_NAME)[0]


def resolve_model_path(model_name: str) -> str:
    register_model_folder()
    path = folder_paths.get_full_path(MODEL_FOLDER_NAME, model_name)
    if path is not None:
        return path
    entry = catalog.CATALOG_BY_FILE_NAME.get(model_name)
    if entry is None:
        raise FileNotFoundError(f"{model_name} not found in models/{MODEL_FOLDER_NAME}")
    return catalog.download_model(entry, model_directory())


def resolve_dtype(dtype_name: str = "auto") -> torch.dtype:
    if dtype_name != "auto":
        return DTYPES[dtype_name]
    device = comfy.model_management.get_torch_device()
    try:
        use_bf16 = comfy.model_management.should_use_bf16(device)
    except Exception:
        use_bf16 = torch.cuda.is_available() and torch.cuda.is_bf16_supported()
    return torch.bfloat16 if use_bf16 else torch.float32


def load_upscaler(model_name: str, dtype: str = "auto"):
    """The loaded SteppeUpscaler with its model patcher, moved between devices under memory management."""
    upscaler = load_upscaler_file(resolve_model_path(model_name), resolve_dtype(dtype))
    patcher = comfy.model_patcher.ModelPatcher(
        upscaler.model,
        load_device=comfy.model_management.get_torch_device(),
        offload_device=comfy.model_management.unet_offload_device(),
    )
    return upscaler, patcher


def _load_to_gpu(patcher, memory_required: float) -> None:
    try:
        comfy.model_management.load_models_gpu([patcher], memory_required=memory_required, force_full_load=True)
    except TypeError:
        comfy.model_management.load_models_gpu([patcher], memory_required=memory_required)


def _estimate_memory(upscaler, samples_shape, settings) -> float:
    source_frames, height, width = samples_shape[2:]
    patch = upscaler.latent_space.patch_size
    height, width = height * patch, width * patch
    if settings.temporal_window > 0:
        source_frames = min(source_frames, settings.temporal_window + settings.temporal_context)
    frames, target_height, target_width = target_size_of((source_frames, height, width), settings.spatial, settings.temporal)
    target_height += -target_height % WINDOW_SIZE
    target_width += -target_width % WINDOW_SIZE
    model = upscaler.model
    if isinstance(model, SteppeWanTransformer):
        estimate = model.activation_bytes(frames, target_height, target_width, frames != source_frames)
    else:
        estimate = model.activation_bytes(frames, target_height, target_width)
    return MEMORY_MARGIN * estimate


def _check_latent(upscaler, samples) -> None:
    space = upscaler.latent_space
    if samples.shape[1] != space.channels or not (samples.ndim == 4 or (samples.ndim == 5 and (space.video or samples.shape[2] == 1))):
        hint = ""
        if samples.ndim in (4, 5):
            for other in LATENT_SPACES.values():
                if other is space or samples.shape[1] != other.channels:
                    continue
                entries = [entry for entry in catalog.CATALOG if entry.task == catalog.TASK_UPSCALE and entry.latent_space == other.name]
                if entries:
                    hint = f" This looks like a {other.display_name} latent: load a steppe_{other.name}_* upscaler instead."
                    break
        raise ValueError(
            f"{upscaler.info.name} upscales {space.display_name} latents ({space.channels} channels; "
            f"{space.compatible_models}), got shape {tuple(samples.shape)}.{hint}")


def upscale(model_name: str, latent: dict, dtype: str = "auto") -> dict:
    """The latent with spatial 2x upscaling through the Steppe network of `model_name`."""
    upscaler, patcher = load_upscaler(model_name, dtype)
    samples = latent["samples"]
    _check_latent(upscaler, samples)
    settings = UpscaleSettings(spatial=True, temporal=False)
    layout_shape = samples.shape if samples.ndim == 5 else (samples.shape[0], samples.shape[1], 1, *samples.shape[2:])
    _load_to_gpu(patcher, _estimate_memory(upscaler, tuple(layout_shape), settings))
    device = patcher.load_device
    total = samples.shape[0] * count_temporal_windows(samples.shape[2] if samples.ndim == 5 else 1, settings) * count_model_passes(upscaler.model, settings)
    progress = comfy.utils.ProgressBar(total)

    def on_pass() -> None:
        comfy.model_management.throw_exception_if_processing_interrupted()
        progress.update(1)

    upscaled = upscaler.upscale(samples, settings, device, on_pass)
    output = {key: value for key, value in latent.items() if key != "noise_mask"}
    output["samples"] = upscaled.to(comfy.model_management.intermediate_device())
    return output

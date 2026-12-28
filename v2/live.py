"""The sampler's live preview, served to the sidebar of any browser.

The built-in preview socket messages go only to the browser that queued the prompt, so
this owns the frames itself: the sampler hands over a short decoded run of frames, they are
held in memory and `GET /samuraiforge/live.mjpg` plays them at the workflow's preview fps.
The H3 tiny preview decoder (or the latent colour table) decodes, independent of the
global preview setting.
"""
import asyncio
import io
import time

import torch
from PIL import Image
import folder_paths
import latent_preview
import comfy.utils
from comfy.taesd.taehv import TAEHV, conv
from aiohttp import web
from server import PromptServer

from .. import preview_decoder
from ..console import say

ENABLED = True
LATENT2RGB = "latent2rgb (instant, no file)"
routes = PromptServer.instance.routes

LATEST = {"frames": [], "time": 0.0, "fps": 10, "prompt_id": None}


def _running_prompt():
    """The prompt the frames belong to (the store is server-wide; clients use this to tell their run from others)."""
    return getattr(PromptServer.instance, "last_prompt_id", None)


def _stamp_headers():
    headers = {"X-Preview-Time": str(LATEST["time"])}
    if LATEST.get("prompt_id"):
        headers["X-Preview-Prompt"] = str(LATEST["prompt_id"])
    return headers


def _unchanged(request):
    """`?since=<X-Preview-Time>`: the client already has these frames."""
    since = request.query.get("since")
    return since is not None and LATEST["frames"] and since == str(LATEST["time"])


PREVIEW_NODE = "SAMURAI_V2_PREVIEW"


def step_callback(model, total, prompt):
    """ComfyUI's preview under the sampler, or only its progress bar when the workflow has a Preview node to show the sampling."""
    if any(node.get("class_type") == PREVIEW_NODE for node in (prompt or {}).values()):
        bar = comfy.utils.ProgressBar(total)
        return lambda step, x0, x, steps: bar.update_absolute(step + 1, steps)
    return latent_preview.prepare_callback(model, total)


def clear():
    """Forget the last run's frames: a refreshed page must not show that sampling."""
    LATEST["frames"] = []
    LATEST["time"] = 0.0
    LATEST["prompt_id"] = None


def factor_rgb(latent_format, video):
    """Latent frames [C, T, h, w] through the model's colour table: [T, H, W, 3] in 0..1 on the CPU."""
    frames = video.float().cpu().movedim(1, 0)
    reshape = getattr(latent_format, "latent_rgb_factors_reshape", None)  # packed latents (Flux.2, MOSS Image) unfold first
    if reshape is not None:
        frames = reshape(frames)
    rgb = torch.einsum("tchw,cr->thwr", frames, torch.tensor(latent_format.latent_rgb_factors, dtype=torch.float32))
    bias = getattr(latent_format, "latent_rgb_factors_bias", None)
    if bias is not None:
        rgb = rgb + torch.tensor(bias, dtype=torch.float32)
    return ((rgb + 1) / 2).clamp(0, 1)


class FactorFrames:
    """Projects latent frames through the model's colour table."""

    def __init__(self, latent_format, frames):
        self.latent_format, self.frames = latent_format, max(1, frames)

    def take(self, x0):
        x0 = x0.tensors[0] if x0.is_nested else x0
        count = x0.shape[2]
        picks = list(range(count)) if self.frames >= count else sorted({round(i * (count - 1) / max(1, self.frames - 1)) for i in range(self.frames)})
        rgb = factor_rgb(self.latent_format, x0[0][:, picks])
        return [Image.fromarray((frame * 255).byte().numpy()) for frame in rgb]


class TinyVaeFrames:
    """Frames decoded by the tiny VAE chosen in the workflow, through the same loader the override uses."""

    def __init__(self, decoder, frames):
        self.decoder, self.frames = decoder, max(1, frames)

    def take(self, x0):
        x0 = x0.tensors[0] if getattr(x0, "is_nested", False) else x0
        if x0.ndim != 5:
            return []
        count = max(1, min(self.frames, x0.shape[2]))
        images = []
        for frame in self.decoder.frames(x0, list(range(count))):
            array = (frame.clamp(0, 1).to(torch.float32).cpu().numpy() * 255).round().astype("uint8")
            images.append(Image.fromarray(array[..., :3]))
        return images


class Sequence:
    """Decodes a short run of frames per step into PIL images."""

    def __init__(self, model, frames):
        self.model = model
        self.frames = max(1, frames)

    def take(self, x0):
        x0 = x0.tensors[0] if x0.is_nested else x0
        device = next(self.model.parameters()).device
        if device != x0.device:
            self.model.to(x0.device)
        x0 = x0.to(dtype=torch.float32)
        count = max(1, min(self.frames, x0.shape[2]))
        with torch.no_grad():
            out = self.model.decode(x0[:1, :, :count])
        if out.ndim == 4:
            out = out[:, :, None]
        images = []
        for frame in out[0][-self.frames:]:
            array = (frame.clamp(0, 1).movedim(0, -1).to(torch.float32).cpu().numpy() * 255).round().astype("uint8")
            images.append(Image.fromarray(array[..., :3]))
        return images or [Image.fromarray(torch.zeros(8, 8, 3, dtype=torch.uint8).numpy())]


def _h3_decoder(path):
    """The H3 preview decoder: TAEHV with the single-patch final layer its file was trained with."""
    weights = comfy.utils.load_torch_file(path, safe_load=True)
    model = TAEHV(latent_channels=24)
    model.patch_size = 1
    model.decoder[22] = conv(64, 3)
    model.load_state_dict({"decoder." + key: value for key, value in weights.items()}, strict=False)
    return model


def previewer_for(model, choice=None, frames=4):
    """A previewer for this latent: the decoder chosen in the workflow, a fallback file, or the colour table."""
    latent_format = model.model.latent_format
    wanted = (choice or "").strip()
    # the decoder picked in the workflow first: the colour table is only the fallback
    if wanted and wanted != LATENT2RGB:
        decoder = preview_decoder.load(wanted)
        if decoder is not None:
            return TinyVaeFrames(decoder, frames)
    if latent_format.latent_rgb_factors is not None:
        return FactorFrames(latent_format, frames)
    files = [entry for entry in folder_paths.get_filename_list("vae_approx") if entry.endswith(".safetensors")]
    if wanted == LATENT2RGB:
        pool = []
    elif wanted:
        pool = [wanted] + [entry for entry in files if entry != wanted]
    else:
        pool = [entry for entry in files if "minimaxH3Preview" in entry] + [entry for entry in files if "minimaxH3Preview" not in entry]
    for entry in pool:
        path = folder_paths.get_full_path("vae_approx", entry)
        if not path:
            continue
        if "minimaxH3Preview" in entry or wanted == entry:
            try:
                return Sequence(_h3_decoder(path), frames)
            except Exception as error:
                say(f"preview decoder {entry} failed: {error}", "warn")
        try:
            weights = comfy.utils.load_torch_file(path, safe_load=True)
            if not any(key.startswith("decoder.") for key in weights):
                weights = {"decoder." + key: value for key, value in weights.items()}
            decoder = latent_preview.VAE(weights)
        except Exception:
            continue
        if decoder.first_stage_model is not None:
            decoder.first_stage_model.show_progress_bar = False
            return latent_preview.TAEHVPreviewerImpl(decoder)
    if latent_format.latent_rgb_factors is not None:
        say("live preview: using the latent colour table")
        return FactorFrames(latent_format, frames)
        return latent_preview.Latent2RGBPreviewer(latent_format.latent_rgb_factors, latent_format.latent_rgb_factors_bias,
                                                  latent_format.latent_rgb_factors_reshape)
    return None


def _jpeg(image, size, quality):
    width, height = image.size
    scale = min(size / max(width, 1), size / max(height, 1))
    if abs(scale - 1) > 0.02:
        image = image.resize((max(1, round(width * scale)), max(1, round(height * scale))), Image.BICUBIC)
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def set_frames(frames, fps=10, quality=80):
    """Frames already scaled by the caller (numpy uint8, NHWC)."""
    images = []
    for frame in frames:
        buffer = io.BytesIO()
        Image.fromarray(frame).convert("RGB").save(buffer, format="JPEG", quality=quality)
        images.append(buffer.getvalue())
    LATEST["frames"] = images
    LATEST["time"] = time.time()
    LATEST["prompt_id"] = _running_prompt()
    LATEST["fps"] = max(1, min(60, int(fps or 10)))


def push_latent(x0, latent_format, size=768, quality=85, frames=1):
    """A still image sampling step through the colour table, for the same Live tab."""
    if getattr(latent_format, "latent_rgb_factors", None) is None:
        return
    video = x0 if x0.ndim == 5 else x0.unsqueeze(2)
    try:
        images = FactorFrames(latent_format, frames).take(video)
    except Exception:
        return
    set_preview(images[-1], size, quality, 10)


def push_decoded(x0, vae, size=640, quality=80):
    """A still step for latents that carry no colour table: decode one frame through the workflow VAE."""
    if vae is None:
        return False
    samples = x0.tensors[0] if hasattr(x0, "tensors") else x0
    if samples.ndim == 5:
        samples = samples[:, :, 0]
    try:
        with torch.no_grad():
            image = vae.decode(samples[:1].float())
        image = image[0, ..., :3].clamp(0, 1).cpu()
    except Exception:
        return False
    frame = (image.numpy() * 255).round().astype("uint8")
    set_preview([Image.fromarray(frame)], size, quality, 10)
    return True


def set_preview(images, size=768, quality=80, fps=10):
    if not isinstance(images, list):
        images = [images]
    LATEST["frames"] = [_jpeg(image, size, quality) for image in images if image is not None]
    LATEST["time"] = time.time()
    LATEST["prompt_id"] = _running_prompt()
    LATEST["fps"] = max(1, min(60, int(fps or 10)))


@routes.post("/samuraiforge/live/clear")
async def reset(request):
    clear()
    return web.json_response({"ok": True})


@routes.get("/samuraiforge/live")
async def single(request):
    if not LATEST["frames"]:
        return web.Response(status=204)
    if _unchanged(request):
        return web.Response(status=304, headers=_stamp_headers())
    return web.Response(body=LATEST["frames"][-1], content_type="image/jpeg", headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache", **_stamp_headers()})


_ANIMATION = {"time": None, "body": b""}


def _webp(frames, fps):
    pictures = [Image.open(io.BytesIO(frame)) for frame in frames]
    buffer = io.BytesIO()
    pictures[0].save(buffer, "WEBP", save_all=True, append_images=pictures[1:], duration=int(1000 / max(1, fps)), loop=0, quality=92)
    return buffer.getvalue()


@routes.get("/samuraiforge/live.webp")
async def animated(request):
    frames = LATEST["frames"]
    if not frames:
        return web.Response(status=204)
    if _unchanged(request):
        return web.Response(status=304, headers=_stamp_headers())
    if len(frames) == 1:
        return web.Response(body=frames[0], content_type="image/jpeg", headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache", **_stamp_headers()})
    # pages poll this every second: the animation is encoded once per new set of frames, off the server's event loop
    if _ANIMATION["time"] != LATEST["time"]:
        stamp = LATEST["time"]
        body = await asyncio.get_running_loop().run_in_executor(None, _webp, frames, LATEST["fps"])
        _ANIMATION.update(time=stamp, body=body)
    return web.Response(body=_ANIMATION["body"], content_type="image/webp",
                        headers={"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache", **_stamp_headers()})


@routes.get("/samuraiforge/live.mjpg")
async def stream(request):
    boundary = "samuraiforgeframes"
    response = web.StreamResponse(headers={
        "Content-Type": f"multipart/x-mixed-replace; boundary={boundary}",
        "Cache-Control": "no-store",
        "X-Accel-Buffering": "no",
    })
    await response.prepare(request)
    index = 0
    try:
        while True:
            await asyncio.sleep(1 / (LATEST["fps"] or 10))
            frames = LATEST["frames"]
            if not frames:
                continue
            frame = frames[index % len(frames)]
            index += 1
            prompt = f"X-Preview-Prompt: {LATEST['prompt_id']}\r\n" if LATEST.get("prompt_id") else ""
            await response.write(f"--{boundary}\r\nContent-Type: image/jpeg\r\nContent-Length: {len(frame)}\r\n{prompt}X-Preview-Time: {LATEST['time']}\r\n\r\n".encode() + frame + b"\r\n")
    except (asyncio.CancelledError, ConnectionResetError):
        pass
    return response

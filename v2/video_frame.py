"""One frame of a video as a picture: the frame picker window lists a video's frames, looks at them and saves one as a PNG in the input folder.

A video picked from this computer is uploaded to ComfyUI's temp folder, which is emptied at every start.
"""
import asyncio
import io
import re
from pathlib import Path

import av
from aiohttp import web
from av.video.reformatter import Colorspace
from PIL import Image
from server import PromptServer

import folder_paths

ROOTS = ("input", "output", "temp")
VIDEOS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}
TURNS = {90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_270}
ERRORS = (av.error.FFmpegError, OSError, ValueError)
UNTAGGED = 2

routes = PromptServer.instance.routes


def source(root, rel):
    if root not in ROOTS:
        raise ValueError("root must be input, output or temp")
    base = Path(folder_paths.get_directory_by_type(root)).resolve()
    path = (base / rel).resolve()
    if base not in path.parents or not path.is_file() or path.suffix.lower() not in VIDEOS:
        raise ValueError("There is no video at that path.")
    return path


def _stamps(container, stream):
    """The time stamp of every shown frame in order, read from the packets without decoding."""
    stamps = (packet.pts if packet.pts is not None else packet.dts for packet in container.demux(stream) if packet.size and not packet.is_discard)
    return sorted({stamp for stamp in stamps if stamp is not None})


def times(path):
    """When each frame shows, in seconds of the browser's player, which counts from the start of the file's first stream."""
    with av.open(str(path)) as container:
        if not container.streams.video:
            raise ValueError("The file has no video in it.")
        stream = container.streams.video[0]
        start = (container.start_time or 0) / av.time_base
        found = [round(float(stamp * stream.time_base) - start, 5) for stamp in _stamps(container, stream)]
    if not found:
        raise ValueError("The video has no frames.")
    return found


def _decoded(container, stream, stamp):
    # a seek can land just after a frame that is stored behind its key frame: then from further back, at last from the start
    for back in (0, 10, None):
        container.seek(0 if back is None else max(0, stamp - int(back / stream.time_base)), stream=stream)
        for place, frame in enumerate(container.decode(stream)):
            if frame.pts is None or frame.pts < stamp:
                continue
            if frame.pts == stamp or place or back is None:
                return frame
            break
    raise ValueError("That frame could not be read.")


def still(path, index):
    """Frame `index` at full size, upright, in the colours a player shows."""
    with av.open(str(path)) as container:
        if not container.streams.video:
            raise ValueError("The file has no video in it.")
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        stamps = _stamps(container, stream)
        if not 0 <= index < len(stamps):
            raise ValueError(f"The video has {len(stamps)} frames.")
        frame = _decoded(container, stream, stamps[index])
        # players read an HD video that names no colour matrix as BT.709; ffmpeg would take BT.601
        matrix = (Colorspace.ITU709 if frame.height >= 720 else Colorspace.ITU601) if frame.colorspace == UNTAGGED else None
        picture = Image.fromarray(frame.to_ndarray(format="rgb24", src_colorspace=matrix))
        turn = TURNS.get(int(round(frame.rotation / 90)) * 90 % 360)
        return picture.transpose(turn) if turn is not None else picture


def save(path, index, folder=""):
    """Writes the frame to the input folder and returns its name there; the same frame of the same video is saved once."""
    data = io.BytesIO()
    still(path, index).save(data, "PNG", compress_level=4)
    root = Path(folder_paths.get_input_directory()).resolve()
    stem = re.sub(r"[^\w .()-]", "_", path.stem)[:120]
    count, target = 1, root / folder / f"{stem} frame {index + 1}.png"
    while target.exists() and target.read_bytes() != data.getvalue():
        count += 1
        target = root / folder / f"{stem} frame {index + 1} ({count}).png"
    target.write_bytes(data.getvalue())
    return target.relative_to(root).as_posix()


async def _run(work, *args):
    try:
        return await asyncio.get_running_loop().run_in_executor(None, work, *args)
    except ERRORS as error:
        raise web.HTTPUnprocessableEntity(text=str(error)) from error


def _asked(values):
    try:
        return source(str(values.get("root", "input")), str(values.get("path", ""))), int(values.get("index", 0))
    except ValueError as error:
        raise web.HTTPBadRequest(text=str(error)) from error


@routes.get("/samuraiforge/v2/video-frame/times")
async def _times_route(request):
    path, _ = _asked(request.query)
    return web.json_response({"times": await _run(times, path)})


def _jpeg(path, index):
    picture, data = still(path, index), io.BytesIO()
    picture.thumbnail((1280, 1280))
    picture.save(data, "JPEG", quality=88)
    return data.getvalue()


@routes.get("/samuraiforge/v2/video-frame/view")
async def _view_route(request):
    path, index = _asked(request.query)
    return web.Response(body=await _run(_jpeg, path, index), content_type="image/jpeg", headers={"Cache-Control": "no-store"})


@routes.post("/samuraiforge/v2/video-frame/save")
async def _save_route(request):
    body = await request.json()
    path, index = _asked(body)
    # beside its video when that is in the input folder
    folder = path.parent.relative_to(Path(folder_paths.get_input_directory()).resolve()).as_posix() if body.get("root", "input") == "input" else ""
    return web.json_response({"name": await _run(save, path, index, folder)})

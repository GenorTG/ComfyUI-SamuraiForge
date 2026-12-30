"""What happens to a finished song: its stereo picture is evened out, and its words are written into the file's tags."""
import io
import math
from pathlib import Path

import av
import torch
import torch.nn.functional as F

SIZE, HOP = 4096, 1024
EDGES = (0, 150, 300, 600, 1000, 1600, 2500, 4000, 6500, 10000, 24000)  # Hz
LEAN = 1.5  # dB one side of a band may stay louder than the other
SECONDS = 3.0  # over which that is judged, so short left-right answers stay


def even_stereo(audio):
    """Moves what sits far on one side toward the middle, band by band and only as far as needed. Bass goes to the middle."""
    wave, rate = audio["waveform"], audio["sample_rate"]
    if wave.shape[1] != 2:
        return audio
    window = torch.hann_window(SIZE, device=wave.device)
    songs = []
    for song in wave.float():
        spectrum = torch.stft(song, SIZE, HOP, window=window, return_complex=True)
        left, right = spectrum
        width = 2 * int(SECONDS * rate / HOP / 2) + 1

        def slow(values):
            return F.avg_pool1d(values[None], width, 1, width // 2, count_include_pad=False)[0]

        limit = (10 ** (LEAN / 10) - 1) / (10 ** (LEAN / 10) + 1)
        shares = torch.linspace(0, 0.5, 51, device=wave.device)[:, None]  # of the other side mixed in; 0.5 is mono
        mix, gain = torch.empty(spectrum.shape[1:], device=wave.device), torch.empty(spectrum.shape[1:], device=wave.device)
        for low, high in zip(EDGES, EDGES[1:]):
            bins = slice(math.ceil(low * SIZE / rate), SIZE // 2 + 1 if high == EDGES[-1] else math.ceil(high * SIZE / rate))
            a, b = slow(left[bins].abs().square().sum(0, keepdim=True)), slow(right[bins].abs().square().sum(0, keepdim=True))
            both = slow((left[bins] * right[bins].conj()).real.sum(0, keepdim=True))
            total = ((1 - shares).square() + shares.square()) * (a + b) + 4 * shares * (1 - shares) * both
            enough = (1 - 2 * shares) * (a - b).abs() <= limit * total
            share = shares[enough.float().argmax(0)].T if low else torch.full_like(a, 0.5)
            share = slow(share)
            total = ((1 - share).square() + share.square()) * (a + b) + 4 * share * (1 - share) * both
            mix[bins], gain[bins] = share, ((a + b) / total.clamp_min(1e-12)).sqrt().clamp(1, 1.41)
        turned = torch.stack([(1 - mix) * left + mix * right, (1 - mix) * right + mix * left]) * gain
        songs.append(torch.istft(turned, SIZE, HOP, window=window, length=song.shape[-1]))
    return {**audio, "waveform": torch.stack(songs).to(wave.dtype)}


def _frame(name, body):
    size = len(body)
    return name + bytes(size >> shift & 127 for shift in (21, 14, 7, 0)) + b"\0\0" + body


def write_tags(path, title, style, lyrics, notes):
    """Title, style, words and settings, where music players look for them. The sound is not touched."""
    path = Path(path)
    if path.suffix == ".mp3":
        data = path.read_bytes()
        # ffmpeg can only write lyrics as a free text field, which players do not show
        frames = _frame(b"TIT2", b"\3" + title.encode()) + _frame(b"COMM", b"\3eng\0" + f"{style}\n\n{notes}".encode()) + (_frame(b"USLT", b"\3und\0" + lyrics.encode()) if lyrics else b"")
        old = b""
        if data[:4] == b"ID3\4":
            end = 10 + sum(byte << shift for byte, shift in zip(data[6:10], (21, 14, 7, 0)))
            old, data = data[10:end], data[end:]
        size = len(frames) + len(old)
        path.write_bytes(b"ID3\4\0\0" + bytes(size >> shift & 127 for shift in (21, 14, 7, 0)) + frames + old + data)
        return
    out = io.BytesIO()
    with av.open(str(path)) as source, av.open(out, "w", format=path.suffix[1:]) as target:
        stream = source.streams.audio[0]
        copy = target.add_stream_from_template(stream)
        tags = {**source.metadata, **stream.metadata, "title": title, "comment": f"{style}\n\n{notes}", **({"lyrics": lyrics} if lyrics else {})}
        target.metadata.update({key: value for key, value in tags.items() if key != "encoder"})
        for packet in source.demux(stream):
            if packet.dts is not None:
                packet.stream = copy
                target.mux(packet)
    path.write_bytes(out.getvalue())

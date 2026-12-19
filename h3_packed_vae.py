"""MiniMax H3 video VAEs with a packed-RGB decoder (the X2 Detail VAEs) and batched decode tiles, without changing ComfyUI.

The X2 Detail decoders emit 12 values per pixel, a 2x2 block of RGB sub-pixels, so their output layer is four times
the size of the stock one and ComfyUI's H3 video VAE cannot load them. `install()` puts a subclass in place of
ComfyUI's class. When it loads such a checkpoint it sizes the output layer from it and makes the decoder unpack the
sub-pixels itself; while decoding, the VAE's pixel ratio and tile sizes are doubled, so ComfyUI's own tiling and
blending work on the finished RGB frames. Encoding is untouched. `tiles_per_call` batches neighbouring tiles of a
row into one decoder call; 0 keeps ComfyUI's own choice.
"""
import math

import torch
import torch.nn.functional as F

import comfy.ldm.minimax.vae as h3_vae
import comfy.model_management

TILES_PER_CALL_MAX = 16
TILE_BYTES = 128 << 20  # activations of one more tile in a call


def shuffle_pixels(x, factor):
    """[B, C * factor^2, T, H, W] packed sub-pixels -> [B, C, T, H * factor, W * factor]."""
    if factor == 1:
        return x
    batch, channels, frames, height, width = x.shape
    y = F.pixel_shuffle(x.movedim(1, 2).reshape(batch * frames, channels, height, width), factor)
    return y.reshape(batch, frames, -1, height * factor, width * factor).movedim(1, 2)


_packed_decoders = {}


def _packed(decoder_class):
    """The decoder class with its pixels unpacked on the way out: `forward` for the stock decoder, `iter_decode` for Sol."""
    if decoder_class not in _packed_decoders:
        class Packed(decoder_class):
            def forward(self, *args, **kwargs):
                return shuffle_pixels(super().forward(*args, **kwargs), self.pixel_shuffle)

            def iter_decode(self, *args, **kwargs):
                for first, part in super().iter_decode(*args, **kwargs):
                    yield first, shuffle_pixels(part, self.pixel_shuffle)

        Packed.__name__ = f"Packed{decoder_class.__name__}"
        _packed_decoders[decoder_class] = Packed
    return _packed_decoders[decoder_class]


class PackedMiniMaxH3VideoVAE(h3_vae.MiniMaxH3VideoVAE):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.tiles_per_call = 0
        self.pixel_shuffle = 1
        self.unpacking = False

    def load_state_dict(self, state_dict, *args, **kwargs):
        weight, decoder = state_dict.get("decoder.proj_out.weight"), getattr(self, "decoder", None)
        if weight is not None and decoder is not None:
            channels = weight.shape[0] // (decoder.patch_size_t * decoder.patch_size ** 2)
            factor = math.isqrt(channels // 3)
            if channels != decoder.out_channels and factor * factor * 3 == channels:
                old = decoder.proj_out
                held = next(old.parameters(), None)
                decoder.proj_out = type(old)(old.in_features, weight.shape[0], bias="decoder.proj_out.bias" in state_dict,
                                             device=held.device if held is not None else None, dtype=held.dtype if held is not None else None)
                decoder.out_channels, decoder.pixel_shuffle = channels, factor
                decoder.__class__ = _packed(type(decoder))
                self.pixel_shuffle = factor
        return super().load_state_dict(state_dict, *args, **kwargs)

    def _unpacked(self, work, *args, **kwargs):
        """Runs `work` with the ratio and tile sizes of the unpacked frames; a decode asks for its output shape inside itself."""
        factor = self.pixel_shuffle
        if factor == 1 or self.unpacking:
            return work(*args, **kwargs)
        kept = self.vae_ratio, self.tile_size, self.tile_overlap_min
        self.vae_ratio, self.tile_size, self.tile_overlap_min = (value * factor for value in kept)
        self.unpacking = True
        try:
            return work(*args, **kwargs)
        finally:
            self.vae_ratio, self.tile_size, self.tile_overlap_min = kept
            self.unpacking = False

    def decode_output_shape(self, input_shape, *args, **kwargs):
        shape = self._unpacked(super().decode_output_shape, input_shape, *args, **kwargs)
        # the decoder's out_channels count the packed values
        return (shape[0], self.decoder.out_channels // self.pixel_shuffle ** 2, *shape[2:])

    def decode(self, *args, **kwargs):
        return self._unpacked(super().decode, *args, **kwargs)

    def _decode_tile_row(self, z_row, x_idx, x_len):
        if not self.tiles_per_call:
            yield from super()._decode_tile_row(z_row, x_idx, x_len)
            return
        free = comfy.model_management.get_free_memory(z_row.device) // (TILE_BYTES * z_row.shape[0])
        batch = max(1, min(len(x_idx), self.tiles_per_call, free))
        slices = [z_row[..., start // self.vae_ratio:(start + length) // self.vae_ratio] for start, length in zip(x_idx, x_len)]
        for first in range(0, len(slices), batch):
            group = slices[first:first + batch]
            yield from self._decode_pixels(torch.cat(group)).chunk(len(group))


def install():
    """ComfyUI's loader builds the H3 video VAE through this module attribute, so the subclass serves every load."""
    if h3_vae.MiniMaxH3VideoVAE is not PackedMiniMaxH3VideoVAE:
        h3_vae.MiniMaxH3VideoVAE = PackedMiniMaxH3VideoVAE

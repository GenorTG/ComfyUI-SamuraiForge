"""HeartMuLa: a language model that writes a song as audio tokens, 12.5 frames a second, and HeartCodec, which plays them.

Written after github.com/HeartMuLa/heartlib (Apache 2.0). Its weights come in shards; pack_model and pack_codec make one file of each."""
import math

import torch
import torch.nn.functional as F
from safetensors import safe_open
from safetensors.torch import save_file
from tokenizers import Tokenizer
from torch import nn

import comfy.model_management
import comfy.model_patcher
import comfy.ops
import comfy.utils

ops = comfy.ops.disable_weight_init
WIDTH, CODEBOOKS, AUDIO_VOCAB, TEXT_VOCAB = 3072, 8, 8197, 128256
AUDIO_END, TEXT_START, TEXT_END = 8193, 128000, 128001
CONTEXT = 8192
FRAMES_PER_SECOND = 12.5
SAMPLE_RATE = 48000


# ---- the language model ----

def llama_rope(head_dim, length, device, base=500000.0, scale=32.0, low=1.0, high=4.0, trained=8192):
    """Llama 3.1's stretched rotary table, [length, head_dim / 2] as complex turns."""
    rates = 1.0 / base ** (torch.arange(0, head_dim, 2, dtype=torch.float32) / head_dim)
    share = ((trained * rates / (2 * math.pi) - low) / (high - low)).clamp(0, 1)
    return turns(torch.outer(torch.arange(length, dtype=torch.float32), (1 - share) * rates / scale + share * rates)).to(device)


def turns(angles):
    return torch.polar(torch.ones_like(angles), angles)


def rotated(x, rope):
    """x [..., length, dim] turned in neighbouring pairs."""
    return torch.view_as_real(torch.view_as_complex(x.float().unflatten(-1, (-1, 2))) * rope).flatten(-2).to(x.dtype)


class Scale(nn.Module):
    def __init__(self, dim, eps):
        super().__init__()
        self.scale, self.eps = nn.Parameter(torch.empty(dim)), eps

    def forward(self, x):
        return F.rms_norm(x.float(), (x.shape[-1],), self.scale.float(), self.eps).to(x.dtype)


class Attention(nn.Module):
    def __init__(self, heads, kv_heads):
        super().__init__()
        self.heads, self.kv_heads, self.head_dim = heads, kv_heads, WIDTH // heads
        self.q_proj = ops.Linear(WIDTH, WIDTH, bias=False)
        self.k_proj = ops.Linear(WIDTH, kv_heads * self.head_dim, bias=False)
        self.v_proj = ops.Linear(WIDTH, kv_heads * self.head_dim, bias=False)
        self.output_proj = ops.Linear(WIDTH, WIDTH, bias=False)

    def forward(self, x, rope, cache, start):
        batch, length, _ = x.shape
        end = start + length
        q = self.q_proj(x).view(batch, length, self.heads, self.head_dim).transpose(1, 2)
        k = self.k_proj(x).view(batch, length, self.kv_heads, 1, self.head_dim).permute(0, 2, 3, 1, 4)
        v = self.v_proj(x).view(batch, length, self.kv_heads, 1, self.head_dim).permute(0, 2, 3, 1, 4)
        turn = rope[start:end]
        # stored once for every query head that shares it, so nothing is copied when it is read
        cache[0][:, :, :, start:end] = rotated(k, turn)
        cache[1][:, :, :, start:end] = v
        k, v = cache[0][:, :, :, :end].flatten(1, 2), cache[1][:, :, :, :end].flatten(1, 2)
        # a prompt is read in one go from position 0, later steps are one token that may see everything before it
        out = F.scaled_dot_product_attention(rotated(q, turn), k, v, is_causal=length > 1)
        return self.output_proj(out.transpose(1, 2).reshape(batch, length, WIDTH))


class FeedForward(nn.Module):
    def __init__(self, hidden=8192):
        super().__init__()
        self.w1, self.w2, self.w3 = ops.Linear(WIDTH, hidden, bias=False), ops.Linear(hidden, WIDTH, bias=False), ops.Linear(WIDTH, hidden, bias=False)

    def forward(self, x):
        return self.w2(F.silu(self.w1(x)) * self.w3(x))


class Layer(nn.Module):
    def __init__(self, heads, kv_heads):
        super().__init__()
        self.sa_norm, self.attn = Scale(WIDTH, 1e-5), Attention(heads, kv_heads)
        self.mlp_norm, self.mlp = Scale(WIDTH, 1e-5), FeedForward()

    def forward(self, x, rope, cache, start):
        x = x + self.attn(self.sa_norm(x), rope, cache, start)
        return x + self.mlp(self.mlp_norm(x))


class Llama(nn.Module):
    def __init__(self, layers, heads, kv_heads):
        super().__init__()
        self.layers = nn.ModuleList(Layer(heads, kv_heads) for _ in range(layers))
        self.norm = Scale(WIDTH, 1e-5)
        self.shape = kv_heads, heads // kv_heads, WIDTH // heads

    def new_state(self, batch, length, device, dtype):
        """The rotary table and an empty key/value store for `length` tokens."""
        return (llama_rope(self.shape[-1], length, device),
                [[torch.empty(batch, *self.shape[:2], length, self.shape[-1], device=device, dtype=dtype) for _ in range(2)] for _ in self.layers])

    def forward(self, x, state, start):
        rope, caches = state
        for layer, cache in zip(self.layers, caches):
            x = layer(x, rope, cache, start)
        return self.norm(x[:, -1])


def pick(logits, cfg, temperature, top_k, generator):
    """One token from the guided logits, without waiting for the card."""
    logits = logits.float()
    if len(logits) == 2:
        logits = logits[1:] + (logits[:1] - logits[1:]) * cfg
    logits = logits / temperature
    logits = logits.masked_fill(logits < logits.topk(min(top_k, logits.shape[-1])).values[..., -1:], -torch.inf)
    return (logits.softmax(-1) / torch.empty_like(logits).exponential_(1, generator=generator)).argmax(-1)


class HeartMuLa(nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone, self.decoder = Llama(28, 24, 8), Llama(3, 8, 4)
        self.text_embeddings = ops.Embedding(TEXT_VOCAB, WIDTH)
        self.audio_embeddings = ops.Embedding(AUDIO_VOCAB * CODEBOOKS, WIDTH)
        self.unconditional_text_embedding = ops.Embedding(1, WIDTH)
        self.projection = ops.Linear(WIDTH, WIDTH, bias=False)
        self.codebook0_head = ops.Linear(WIDTH, AUDIO_VOCAB, bias=False)
        self.audio_head = nn.Parameter(torch.empty(CODEBOOKS - 1, WIDTH, AUDIO_VOCAB))
        self.muq_linear = ops.Linear(512, WIDTH)
        self.tokenizer = None

    def prompt(self, tags, lyrics, cfg):
        """The embedded prompt, tags then lyrics; with guidance a second row that knows neither."""
        def ids(text):
            found = [token for token in self.tokenizer.encode(text.lower()).ids if token not in (TEXT_START, TEXT_END)]
            return torch.tensor([TEXT_START, *found, TEXT_END], device=self.audio_head.device)

        # the slot between them is for a reference recording, which the released model does not take
        known = torch.cat([self.text_embeddings(ids(f"<tag>{tags}</tag>")), self.muq_linear.bias[None], self.text_embeddings(ids(lyrics))])
        return torch.stack([known, self.unconditional_text_embedding.weight.expand_as(known)]) if cfg != 1.0 else known[None]

    def frame(self, hidden, state, cfg, temperature, top_k, generator):
        """The eight tokens of one frame, each knowing those before it."""
        codes = [pick(self.codebook0_head(hidden), cfg, temperature, top_k, generator)]
        embedded = self.audio_embeddings(codes[0]).expand(len(hidden), -1)
        step, start = torch.stack([hidden, embedded], 1), 0
        for book in range(1, CODEBOOKS):
            out = self.decoder(self.projection(step), state, start)
            start += step.shape[1]
            codes.append(pick(out @ self.audio_head[book - 1], cfg, temperature, top_k, generator))
            step = self.audio_embeddings(codes[-1] + book * AUDIO_VOCAB).expand(len(hidden), -1)[:, None]
        return torch.cat(codes)

    def generate(self, tags, lyrics, frames, seed, cfg, temperature, top_k):
        """[8, frames] audio tokens; fewer when the song ends before."""
        device, dtype = self.audio_head.device, self.audio_head.dtype
        x = self.prompt(tags, lyrics, cfg)
        start = x.shape[1]
        frames = min(frames, CONTEXT - start)
        if frames < 1:
            raise ValueError("The lyrics are too long for HeartMuLa. Shorten them.")
        generator = torch.Generator(device).manual_seed(seed)
        state, inner = self.backbone.new_state(len(x), start + frames, device, dtype), self.decoder.new_state(len(x), CODEBOOKS, device, dtype)
        offsets = torch.arange(CODEBOOKS, device=device) * AUDIO_VOCAB
        out = torch.empty(CODEBOOKS, frames, dtype=torch.long, device=device)
        hidden, progress = self.backbone(x, state, 0), comfy.utils.ProgressBar(frames)
        for index in comfy.utils.model_trange(frames, desc="HeartMuLa", unit="frame"):
            comfy.model_management.throw_exception_if_processing_interrupted()
            out[:, index] = codes = self.frame(hidden, inner, cfg, temperature, top_k, generator)
            # reading the end token stops the card, so it is looked for once a second
            if index % 12 == 11 or index == frames - 1:
                ended = (out[:, :index + 1] >= AUDIO_END).any(0).nonzero()
                progress.update_absolute(index + 1)
                if len(ended):
                    return out[:, :int(ended[0])]
            if index < frames - 1:
                hidden = self.backbone(self.audio_embeddings(codes + offsets).sum(0).expand(len(x), 1, -1), state, start + index)
        return out


# ---- the codec ----

class Norm(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.weight = nn.Parameter(torch.empty(dim))

    def forward(self, x):
        return F.rms_norm(x, (x.shape[-1],), self.weight, 1e-6)


class FlowAttention(nn.Module):
    def __init__(self, dim, heads=24):
        super().__init__()
        self.heads = heads
        self.q_proj, self.k_proj, self.v_proj, self.o_proj = (ops.Linear(dim, dim, bias=False) for _ in range(4))

    def forward(self, x, rope):
        q, k, v = (layer(x).unflatten(-1, (self.heads, -1)).transpose(1, 2) for layer in (self.q_proj, self.k_proj, self.v_proj))
        return self.o_proj(F.scaled_dot_product_attention(rotated(q, rope), rotated(k, rope), v).transpose(1, 2).flatten(2))


class FlowMLP(nn.Module):
    def __init__(self, dim):
        super().__init__()
        hidden = 256 * -(-int(8 * dim / 3) // 256)
        self.gate, self.up, self.down = ops.Linear(dim, hidden, bias=False), ops.Linear(dim, hidden, bias=False), ops.Linear(hidden, dim, bias=False)

    def forward(self, x):
        return self.down(F.silu(self.gate(x)) * self.up(x))


class FlowBlock(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.attn_norm, self.attn, self.mlp_norm, self.mlp = Norm(dim), FlowAttention(dim), Norm(dim), FlowMLP(dim)
        self.scale_shift_table = nn.Parameter(torch.empty(6, dim))

    def forward(self, x, rope, time):
        shift, scale, gate, shift_mlp, scale_mlp, gate_mlp = (self.scale_shift_table[None] + time.unflatten(-1, (6, -1))).chunk(6, 1)
        x = x + gate * self.attn(self.attn_norm(x) * (1 + scale) + shift, rope)
        return x + gate_mlp * self.mlp(self.mlp_norm(x) * (1 + scale_mlp) + shift_mlp)


class Project(nn.Module):
    def __init__(self, dim, out):
        super().__init__()
        self.ffn_1, self.ffn_2 = ops.Conv1d(dim, out, 3, padding=1), ops.Linear(out, out)

    def forward(self, x):
        return self.ffn_2(self.ffn_1(x.transpose(1, 2)).transpose(1, 2) * 3 ** -0.5)


class TimeEmbedder(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.linear_1, self.linear_2 = ops.Linear(512, dim), ops.Linear(dim, dim)

    def forward(self, t):
        angles = t[:, None] * 1000 * torch.exp(-math.log(10000) * torch.arange(256, device=t.device) / 256)
        return self.linear_2(F.silu(self.linear_1(torch.cat([angles.cos(), angles.sin()], -1))))


class TimeModulation(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.emb = nn.ModuleDict({"timestep_embedder": TimeEmbedder(dim)})
        self.linear = ops.Linear(dim, 6 * dim)

    def forward(self, t):
        embedded = self.emb["timestep_embedder"](t)
        return self.linear(F.silu(embedded)), embedded


class Estimator(nn.Module):
    """The flow model: a narrow transformer, then a wide one that also sees the input again."""

    def __init__(self, dim=1536, channels=1024, out=256):
        super().__init__()
        self.proj_in, self.connection_proj, self.proj_out = Project(channels, dim), Project(channels + dim, 2 * dim), Project(2 * dim, out)
        self.transformer_blocks = nn.ModuleList(FlowBlock(dim) for _ in range(24))
        self.transformer_blocks_2 = nn.ModuleList(FlowBlock(2 * dim) for _ in range(6))
        self.scale_shift_table, self.scale_shift_table_2 = nn.Parameter(torch.empty(2, dim)), nn.Parameter(torch.empty(2, 2 * dim))
        self.adaln_single, self.adaln_single_2 = TimeModulation(dim), TimeModulation(2 * dim)

    @staticmethod
    def run(x, blocks, table, modulation, t):
        time, embedded = modulation(t)
        half = x.shape[-1] // blocks[0].attn.heads // 2
        rope = turns(torch.outer(torch.arange(x.shape[1], device=x.device, dtype=x.dtype), 10000.0 ** (-torch.arange(half, device=x.device, dtype=x.dtype) / half)))
        for block in blocks:
            x = block(x, rope, time)
        shift, scale = (table[None] + embedded[:, None]).chunk(2, 1)
        return F.layer_norm(x, (x.shape[-1],), eps=1e-6) * (1 + scale) + shift

    def forward(self, x, t):
        first = self.run(self.proj_in(x), self.transformer_blocks, self.scale_shift_table, self.adaln_single, t)
        return self.proj_out(self.run(self.connection_proj(torch.cat([x, first], -1)), self.transformer_blocks_2, self.scale_shift_table_2, self.adaln_single_2, t))


class Codebook(nn.Module):
    def __init__(self):
        super().__init__()
        self.embed = nn.Parameter(torch.empty(CODEBOOKS, 8192, 32))
        self.project_out = ops.Linear(32, 512)

    def forward(self, codes):
        return self.project_out(sum(F.embedding(codes[:, book], self.embed[book]) for book in range(CODEBOOKS)))


class CausalConv(ops.Conv1d):
    def forward(self, x):
        return super().forward(F.pad(x, (self.dilation[0] * (self.kernel_size[0] - 1), 0)))


class Residual(nn.Module):
    def __init__(self, dim, dilation):
        super().__init__()
        self.conv1, self.conv2 = CausalConv(dim, dim, 7, dilation=dilation), CausalConv(dim, dim, 1)
        self.activation1, self.activation2 = nn.PReLU(), nn.PReLU()

    def forward(self, x):
        return x + self.activation2(self.conv2(self.activation1(self.conv1(x))))


class Upsample(nn.Module):
    def __init__(self, dim, factor):
        super().__init__()
        self.factor = factor
        self.up = ops.ConvTranspose1d(dim, dim // 2, 2 * factor, stride=factor)
        self.convs = nn.ModuleList(Residual(dim // 2, dilation) for dilation in (1, 3, 5, 7, 9))

    def forward(self, x):
        x = self.up(x)[..., :-self.factor]
        for conv in self.convs:
            x = conv(x)
        return x


class Repeat(nn.Module):
    def __init__(self, dim):
        super().__init__()
        self.conv, self.activation = CausalConv(dim, dim, 7), nn.PReLU()

    def forward(self, x):
        return self.activation(self.conv(x.repeat_interleave(2, -1)))


class HeartCodec(nn.Module):
    """Tokens to 48 kHz stereo, in windows of 29.76 seconds that overlap by 4.16."""
    WINDOW, HOP = 372, 320  # token frames; a latent frame is half of one, a sample 1/1920 of a latent frame

    def __init__(self):
        super().__init__()
        self.codebook, self.cond, self.estimator = Codebook(), ops.Linear(512, 512), Estimator()
        self.wave = nn.Sequential(ops.Conv1d(128, 2048, 5, padding=2), *(Upsample(2048 >> index, factor) for index, factor in enumerate((5, 4, 4, 4, 3))), Repeat(64), CausalConv(64, 1, 7))

    def flow(self, codes, known, steps, guidance, generator):
        """The latents [1, frames, 256] of one window; `known` is the end of the window before it."""
        device = codes.device
        condition = self.cond(self.codebook(codes)).repeat_interleave(2, 1)
        noise = torch.randn(1, condition.shape[1], 256, generator=generator).to(device)
        given, length = torch.zeros_like(noise), known.shape[1]
        given[:, :length] = known
        x = noise.clone()
        for step in range(steps):
            t = step / steps
            x[:, :length] = (1 - (1 - 1e-6) * t) * noise[:, :length] + t * known
            free, guided = self.estimator(torch.cat([x.expand(2, -1, -1), given.expand(2, -1, -1), torch.cat([torch.zeros_like(condition), condition])], -1), torch.full((2,), t, device=device)).chunk(2)
            x = x + (free + guidance * (guided - free)) / steps
        x[:, :length] = known
        return x

    def decode(self, codes, seed, steps, guidance):
        """[8, frames] tokens to [2, samples] on the processor."""
        length, overlap = codes.shape[-1], self.WINDOW - self.HOP
        windows = max(1, math.ceil((length - overlap) / self.HOP))
        # the last window is filled up with the song from its start, and cut off again below
        codes = codes.repeat(1, math.ceil((windows * self.HOP + overlap) / length))[None]
        generator = torch.Generator().manual_seed(seed)
        progress = comfy.utils.ProgressBar(windows)
        out, known = torch.zeros(2, (windows * self.HOP + overlap) * 3840), torch.empty(1, 0, 256, device=codes.device)
        fade = torch.linspace(0, 1, overlap * 3840)
        for index in range(windows):
            comfy.model_management.throw_exception_if_processing_interrupted()
            start = index * self.HOP
            latents = self.flow(codes[..., start:start + self.WINDOW], known, steps, guidance, generator)
            known = latents[:, -2 * overlap:]
            levels = torch.round(9 * latents[0].unflatten(-1, (2, 128)).permute(1, 2, 0)) / 9
            wave = torch.cat([self.wave(channel[None])[0].cpu() for channel in levels])
            if index:
                wave[:, :len(fade)] = wave[:, :len(fade)] * fade + out[:, start * 3840:start * 3840 + len(fade)] * (1 - fade)
            out[:, start * 3840:(start + self.WINDOW) * 3840] = wave
            progress.update_absolute(index + 1)
        return out[:, :length * 3840]


# ---- files ----

def _shards(paths):
    for path in paths:
        with safe_open(path, "pt") as file:
            for key in file.keys():
                yield key, file


def pack_model(paths, tokenizer, target):
    """One bf16 file with the tokenizer inside."""
    weights = {key: file.get_tensor(key).to(torch.bfloat16) for key, file in _shards(paths)}
    with open(tokenizer, "rb") as file:
        weights["tokenizer_json"] = torch.frombuffer(bytearray(file.read()), dtype=torch.uint8)
    save_file(weights, target, metadata={"format": "pt", "license": "apache-2.0", "source": "HeartMuLa/HeartMuLa-oss-3B-happy-new-year"})


def pack_codec(paths, target):
    """One file with only what playing needs, weight norm worked in."""
    found = {key: file.get_tensor(key) for key, file in _shards(paths)
             if not key.startswith("scalar_model.encoder.") and not key.endswith((".cluster_size", ".embed_avg", ".initted")) and ".project_in." not in key}
    weights = {"codebook.embed": torch.cat([found.pop(f"flow_matching.vq_embed.layers.{book}._codebook.embed") for book in range(CODEBOOKS)])}
    found.pop("flow_matching.zero_cond_embedding1")
    for key, value in found.items():
        if key.endswith("weight.original1"):
            continue
        if key.endswith("weight.original0"):
            direction = found[key[:-1] + "1"]
            key, value = key.replace(".parametrizations.weight.original0", ".weight"), value * direction / direction.norm(dim=(1, 2), keepdim=True)
        for old, new in (("flow_matching.vq_embed.project_out.", "codebook.project_out."), ("flow_matching.cond_feature_emb.", "cond."), ("flow_matching.estimator.", "estimator."),
                         ("scalar_model.decoder.", "wave."), (".up_conv.layer.", ".up.")):
            key = key.replace(old, new)
        weights[key] = value
    save_file({key: value.contiguous() for key, value in weights.items()}, target, metadata={"format": "pt", "license": "apache-2.0", "source": "HeartMuLa/HeartCodec-oss-20260123"})


def _loaded(module, path, dtype):
    with torch.device("meta"):
        model = module()
    weights = comfy.utils.load_torch_file(path)
    tokenizer = weights.pop("tokenizer_json", None)
    if tokenizer is not None:
        model.tokenizer = Tokenizer.from_str(tokenizer.numpy().tobytes().decode("utf-8"))
    model.load_state_dict({key: value.to(dtype) if value.is_floating_point() else value for key, value in weights.items()}, assign=True)
    management = comfy.model_management
    return comfy.model_patcher.ModelPatcher(model.eval(), load_device=management.get_torch_device(), offload_device=management.unet_offload_device())


def load(model_path, codec_path):
    return (_loaded(HeartMuLa, model_path, torch.bfloat16 if comfy.model_management.should_use_bf16() else torch.float32),
            _loaded(HeartCodec, codec_path, torch.float32))


def sing(model, codec, tags, lyrics, seconds, seed, cfg=1.5, temperature=1.0, top_k=50, steps=10, guidance=1.25):
    """A song as ComfyUI audio."""
    frames = max(1, int(seconds * FRAMES_PER_SECOND))
    comfy.model_management.load_models_gpu([model], memory_required=(frames + 1500) * 28 * 2 * 2 * WIDTH * 2 + 2 ** 30, force_full_load=True)
    codes = model.model.generate(tags, lyrics, frames, seed, cfg, temperature, top_k)
    if not codes.shape[-1]:
        raise ValueError("HeartMuLa ended the song before it began. Try another seed.")
    comfy.model_management.load_models_gpu([codec], memory_required=4 * 2 ** 30, force_full_load=True)
    return {"waveform": codec.model.decode(codes.to(codec.load_device), seed, steps, guidance)[None], "sample_rate": SAMPLE_RATE}

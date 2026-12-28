# Memory and speed

## Free memory

| Button beside Run | What it does |
| --- | --- |
| **Free VRAM** | unloads all models from the GPU; they stay in RAM |
| **Free VRAM+RAM** | also drops them from RAM with cached results, so the next run does everything again |

During a run they act when it finishes.

## ComfyUI launch options

Measured on an RTX 3080 Laptop:

| Option | Effect |
| --- | --- |
| `--use-ck-attention` | about 30% faster attention, most visible in video |
| `--cache-ram 16` | keeps 16 GB of RAM free so long sessions do not swap |

On a laptop, let the GPU use full power (Linux: `sudo systemctl enable --now nvidia-powerd`).

## In the workflows

- Lower megapixels or switch the second stage off for quick drafts.
- Video: `0.5 → 1 MP` for drafts; Sol attention on the first pass trades a different result for speed.
- Video on low VRAM: raise feed-forward chunks.

# The pipe

Every V2 stage passes one `SAMURAI_V2_PIPE` value. It carries three kinds of data and nothing else:

| Part | What it is | Who writes it |
|---|---|---|
| `settings` | configuration: format, sampling, prompt, references | the node that owns that section |
| `artifacts` | live tensors and models: model, clip, vae, latent, positive, negative, text, images | the stage that produced them |
| `history` | the names of the sections that ran, in order | `evolve()` |

A node reads the pipe, copies its settings, and returns a new pipe. Nothing is mutated in place.

## Pipe order

The pipe is a single line: one output feeds exactly one input, one input takes exactly one output.
`tools/` and the shipped templates use this order, and `scripts` in `docs` follow it:

```
Load Image Model → LoRA Stack → Load Reference Image(s) → Image References
      → Image & Video Size → Picture for the Prompt Writer → Image Prompt → Image Prompt Writer
      → Final Prompt Report → Image Sampling Settings → Krea Edit Settings
      → Encode Image Prompt → Generate Image → Upscale Before Image Second Pass → Image Second Pass
      → Decode Image → Save Image → Result Preview → Saved Prompts & Settings → Run Report & Versions
```

Two rules make this robust:

- **References load before the prompt.** Loading or changing a picture changes what should be
  written, so the writer must run afterwards. The chain builder in this repository enforces that.
- **Preparation runs after the settings and before the encoder.** It needs the format and the edit
  mode, and it feeds the encoder.

If a workflow has the pipe wired in a different order, stages still read what they need from
`artifacts`, but a stage that carries settings must be on the line. Krea Edit Settings is one of them:
Encode Image Prompt refuses to guess, because running without it would silently ignore the placement, boost and
mask values the user set. The message names the line to restore instead.

## What "invalidate" means

A reference does not "invalidate your prompt" as a setting. `evolve(pipe, invalidate=(...))` deletes
**derived artifacts** — tensors the pipeline computed from an input that just changed — so the next
stage recomputes them. Settings you set on nodes are kept, and text you typed is kept.

Only the writer's own output (`text`/`writer`) is dropped when the prompt came from the writer, because
that text was written from the old pictures; the writer then runs again with the new ones. When the
Prompt node is set to `raw`, the text is yours, so it is never dropped.

| Node | Drops | Why |
|---|---|---|
| Load Image/Video/Audio | `positive`, `negative`, `latent`, `images`, `audio`, plus `text`/`writer` when the writer produced the prompt | the encoded conditioning was made from the old picture |
| Image References | same as above, plus the prepared `krea_*` artifacts | placement and masks change |
| Krea Edit Settings | `positive`, `negative`, `latent`, `images` | new references mean new conditioning |
| Encoder | `images` | new latent |
| Sampler | `images` | new samples |
| Sampling Settings | `images` | new seed or steps |
| Writer | `positive`, `negative` | a new prompt must be encoded again |

Text you typed yourself (`source: raw` on the Prompt node) is **never** dropped by a reference
change; only the writer's own output is. That is why a picture swap rewrites an idea-based prompt but
leaves a pasted prompt alone.

## Why the old failure happened

A workflow had `Sampling Settings → Encode` on one branch and the references on another, so the
reference loader ran *after* the writer and deleted the text the writer had just produced. Nothing was
left to write it again, and Encode reported `Missing V2 artifacts: text`. With the loader before the
writer, the prompt is written after the references are in place, and the same graph runs.

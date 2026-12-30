# Driving Samurai Forge from another app

For apps and agents that build or queue Samurai Forge workflows through ComfyUI's API. Model settings and edit jobs are in
[MODELS.md](MODELS.md); every node input is in [NODES.md](NODES.md).

## One command

`tools/generate.py` fills a template, uploads the pictures, queues it, waits and prints the finished files as JSON. Python 3 only,
no packages. [AGENTS.md](../AGENTS.md) is the page to give an AI assistant.

```
python tools/generate.py families --url http://127.0.0.1:8188
python tools/generate.py character --family krea --picture avatar.png --prompt "..." --out ./pictures
python tools/generate.py edit --family moss --picture room.png --prompt "make the lamp red"
python tools/generate.py picture --family anima --prompt "..."
```

## Start from an example workflow

The files in `example_workflows/` are UI-format graphs; the same templates are in ComfyUI's template browser.

| File | Makes | Main nodes to fill |
| --- | --- | --- |
| `V2_krea_t2i.json`, `V2_moss_t2i.json`, `V2_minimax_t2i.json`, `V2_anima_t2i.json` | a picture from text | Image Prompt `text`, Image & Video Size, Image Sampling Settings `seed` |
| `V2_krea_edit.json`, `V2_moss_edit.json`, `V2_minimax_edit.json`, `V2_anima_edit.json`, `V2_anima_character.json` | an edited picture | Image References (picture files), Image Prompt `text` and `edit_mode`, Krea Edit Settings |
| `V2_krea_character.json`, `V2_moss_character.json`, `V2_minimax_character.json` | the same character in a new picture | Same Character `items` (the avatar), `clothes`, `look`; Image Prompt `text` |
| `V2_h3_long_video.json` | a MiniMax H3 video of any length | Video Director `settings`, `notes`, `items`, `seed` |

Image workflows run in this order and the page warns otherwise: Load Image Model > LoRA Stack > Image References > Image & Video Size > Image Prompt >
Image Prompt Writer > Image Sampling Settings > Encode Image Prompt > Generate Image > Upscale Before Image Second Pass >
Image Second Pass > Decode Image > Save Image > Result Preview. The pipe carries
everything between them ([PIPE.md](PIPE.md)); do not wire models around it.

To queue one, convert it to the API format (as the ComfyUI page does with "Export (API)"), set the inputs and POST it to
`/prompt`. Bypassed nodes (mode 4) pass their pipe through; muted ones (mode 2) are left out.

## Prompts

- Image Prompt / Video Prompt `source`: `raw` encodes `text` as written; `idea` has the writer turn it into the model's
  prompt; `advanced` builds it from the subject, camera and style fields. In `idea`, `{a|b|c}` picks one option by seed
  and `[what to vary]` has the writer choose.
- `negative` and `negative_goes_to`: `writer and encoder`, `encoder only` or `writer only`. The writer steers around it;
  the encoder uses it as the CFG negative (no effect at CFG 1 unless Krea NAG is on).
- Edit prompts name the pictures: Krea uses Picture A and B, MiniMax uses `<Picture 1>`, `<Picture 2>`, …
- **Final Prompt Report** shows the encoded prompt; **Run Report & Versions** writes a report of what ran.

## The Director (H3 video)

The Director node keeps its whole state in three JSON strings:

- `settings`: one object per section, each with the fields of the node it stands for (the list is served at
  `GET /samuraiforge/director/fields`): `format`, `references`, `sampling`, `upscale`, `continuity`, `run`, `parts`,
  `writer`, `notes`, `performance`, `speedup`, `preview`. Plus:
  - `auto`: `script` (the whole video in words), `seconds`, `slice` (seconds per clip), `ask_prompts`, `chat_check`.
  - `scene`: `name`, `mode` (`t2v`, `i2v`, `fl2v`, `l2v`, `continue`, `edit`, `ref2v`) and for edits `swap`
    (`character`, `head`, `vfx`, `style`).
  - `timeline`: `clips` pinned by hand; `[]` lets the writer plan every clip.
- `notes`: `negative`, `negative_goes_to`, `soundscape`, `music`.
- `items`: the assets, each `{"id", "kind": "image"|"video"|"audio", "file", "name", "description", "enabled", "ref",
  "role"}`. `role` is `first`, `last`, `identity` (the new person in an edit), `source` (the video to edit) or
  `continue`; `ref: true` makes it a reference in `ref2v` (up to 9 pictures, 3 videos, 3 sounds). Files are names in
  ComfyUI's `input` folder. A person made of many pictures is one `image` item with `pictures`: `[{"file", "note", "on", "pin"}]`; `note` says what
  the picture shows, and empty lets the writer look. `slots` is `""`, `"random"` or a number,
  `pick` is `""` (best for the video) or `"random"`.

Each run plans its clips from the seed (the same seed keeps the plan), writes each clip's prompt as it renders and
joins them. Clip lengths are 3 to 14 s.

**Unattended runs:** set `settings.run.review` to `false` and `settings.auto.ask_prompts` to `false`, and leave
`chat_check` off. Otherwise the run stops at each plan, prompt or clip and waits for an answer on the page that queued it
(`GET` / `POST /samuraiforge/v2/review` with the waiting `node` and `token` answers it from code).
`run.prompts_only` writes the plan and prompts without rendering; `run.first_pass_files` keeps each clip's first pass.

The page gets `samuraiforge.v2.prompt` (`node`, `index`, `text`: the full prompt of the clip about to render),
`samuraiforge.v2.clip` (a finished clip) and `samuraiforge.v2.review` (a waiting review) as websocket events.

## Other routes

| Route | Use |
| --- | --- |
| `GET/POST/DELETE /samuraiforge/v2/model-profile`, `POST .../default` | read, save or remove a checkpoint's sampling profile |
| `GET/POST/DELETE /samuraiforge/scenes`, `POST /samuraiforge/scenes/rename` | the Director's saved scenes |
| `GET /samuraiforge/v2/loras`, `GET/POST /samuraiforge/v2/auto-loras` | LoRAs with their notes; LoRAs the writer may pick by itself |
| `GET/POST /samuraiforge/v2/prompt-presets` | saved prompts |
| `GET/POST/DELETE /samuraiforge/v2/api-profiles` | API writer profiles |
| `GET /samuraiforge/live.webp`, `/samuraiforge/live.mjpg` | the live sampling preview |

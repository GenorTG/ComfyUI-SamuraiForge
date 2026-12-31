# For AI agents: making pictures with this pack

You were pointed at this repository to **make pictures with it**. Everything you need is here; you do not have to read the code
or build a graph. (Changing the code of the pack? See `docs/V2.md` and `docs/RELEASING.md` instead.)

## The one tool

`tools/generate.py` runs the pack's workflows on a running ComfyUI. It needs Python 3 and nothing else, uploads the pictures,
waits, and prints **one JSON object** with the finished files.

```
python tools/generate.py families --url http://127.0.0.1:8188
```

Run that first. It says which model families this ComfyUI has the files for (`"ready": true`). If there is no answer, ask the user
for the address of their ComfyUI; the port is often not 8188.

| The user wants | Command |
| --- | --- |
| **the same person or character** in a new pose, place or outfit | `character` with their picture |
| **the picture itself changed**, the rest kept | `edit` with the picture |
| a new picture from words | `picture` |
| to know which characters are saved | `people` |

## The same character again

```
python tools/generate.py character --family krea --url http://127.0.0.1:8188 \
    --picture avatar.png --shape 3:4 --out ./pictures \
    --prompt "She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt, morning light from the left."
```

**1. Pick the family** by what the avatar is. Full comparison: [docs/guide/characters.md](docs/guide/characters.md).

| Avatar | First choice | Second choice |
| --- | --- | --- |
| photo of a person | `krea` (closest face) | `minimax` (closest in very large pictures) |
| anime or drawing | `moss` (quickest) or `anima` | `minimax`; `krea` holds the character but paints a photographic room around it |
| 3D or cartoon figure | `minimax` | `krea`, `moss` |
| a photo that should become anime | `moss --look anime` | `minimax --look anime` |

`anima` always draws: never use it for a photographic result. `--look photo` becomes anime there.

**2. Write the prompt.** Describe the *new picture*, not the person: the reference carries the face. Say, in this order:

- what they do, and what each hand does;
- how much of the body shows (`head and shoulders`, `waist up`, `full body from head to shoes`) and from which side
  (`from the front`, `three-quarter view`, `in profile`, `seen from slightly above`);
- **every garment, the top under an open jacket too**, with colour and material. A garment you leave out is copied from the avatar;
- the place and the light;
- for an avatar that is drawn or 3D, the style: `anime illustration, flat cel shading, painted background`.

With `--family moss` say what the avatar is: `--avatar photo` (the default) or `--avatar drawing` for anime, drawings and 3D. The wrong one loses the character. MOSS does not keep the face of a photo: use `krea` or `minimax` for a real-looking person.

`--clothes same` keeps the avatar's outfit instead. `--look photo|anime|"3D render"|painting` redraws the character in another style.

Say what is there, never what is not there. Do not describe the face or hair differently from the avatar; that changes the person.

**3. Always start from the original avatar.** Never feed a result back in as the next reference: small errors add up and the
person drifts. The same avatar with a new prompt each time stays the same person for as long as you like.

**4. Look at the result** if you can see pictures, next to the avatar: hair, eyes, marks, glasses, ears, and the style. Not right?
Another `--seed` first, then the fixes in the table below. `--count 4` makes four to choose from.

| You see | Do |
| --- | --- |
| the old clothes came along | name every garment |
| the face is only similar | a closer crop (`waist up`), a sharper avatar with the face large, or another seed |
| the character is right but the world is in another style | `--model` with a checkpoint for that style, for example `--model anime`; `--look anime` for the writer |
| wrong side or crop | say the side and the crop in plain words, and set `--shape` to fit (`2:3` for a full body) |
| out of memory | a smaller `--megapixels` |

## Keeping an avatar for good

Pictures in ComfyUI's `input/people/<name>/` are a saved character. Use one with `--person <name>` in place of `--picture`. The
user makes and edits them in the sidebar under **People**. Good set: one sharp front portrait (the main one, starred), a
three-quarter view, a full body. Krea uses only the first; MOSS and MiniMax read several.

## Changing a picture

```
python tools/generate.py edit --family moss --picture room.png --prompt "change her jacket to red leather"
```

Only the change goes in the prompt; what you do not mention stays. Further pictures (`--picture` again) can lend a thing: *she wears
the jacket from picture 2*.

## What comes back

```json
{"family": "krea", "model": "…", "ok": true, "runs": [{"seed": 5, "seconds": 64, "files": ["/…/pictures/….png"], "prompt": "…"}]}
```

Exit code 0 is done, 1 a failed run (`error` says why), 2 a wrong request (`error` says what to change). Pictures take from about
20 seconds to several minutes; the tool waits up to 30 minutes per picture (`--wait`). Without `--out` the files stay in ComfyUI's
`output` folder.

Useful options: `--seed N` (the same seed, prompt and avatar give the same picture), `--count N`, `--shape 16:9`, `--megapixels 1.5`,
`--model PART_OF_NAME`, `--lora PART_OF_NAME@0.8`, `--raw` (your prompt goes to the model unchanged; otherwise the pack's own writer
turns it into the form the model likes), `--set IMAGE_SAMPLING_SETTINGS.steps=12` for anything else ([every setting](docs/NODES.md)).

## Rules of the house

- One run at a time: ComfyUI queues them, and the user may be using the same GPU.
- Do not free memory, clear the queue or restart ComfyUI unless the user asks.
- Users' own workflows and prompts are private. `tools/workflows.py` can show and change a saved workflow with all text hidden.

More: [queueing without the tool](docs/AUTOMATION.md) · [settings per model](docs/MODELS.md) · [video of a character](docs/guide/video.md)

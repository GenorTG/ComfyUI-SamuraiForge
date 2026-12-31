# The same character in every picture

Give the pack one picture of a character, an avatar of you, of your chatbot, of anybody you made up, and get that same character in
new poses, clothes and places. It works for photos, anime, drawings and 3D.

<p align="center"><img src="../images/samples/same_character.jpg" width="820" alt="Three avatars, a photo, an anime girl and a 3D man, each in new pictures from Krea 2, MOSS, MiniMax Image and Anima"></p>

*Left: the avatar. The rest: new pictures of it, one try each, with the prompt writer.*

## In three steps

1. Sidebar **Samurai Forge → Templates → Krea 2 (or MOSS, MiniMax H3 Image, Anima) → Same Character**.
2. Put the avatar on the **Same Character** node: **+ Picture**, or **Saved character…**.
3. Write the *new picture* in **Image Prompt** and press **Run**.

The node sets the edit job, the edit LoRA and how strongly the avatar is copied. Three choices are yours:

| Choice | Pick |
| --- | --- |
| **clothes** | *new, from the prompt*: the old outfit stays out. *same as the avatar*: a character with a fixed costume |
| **the avatar is a** | *photo* or *drawing or 3D*, whichever the picture is. MOSS reads the two in different ways: with the wrong one the person changes or the picture hardly does |
| **style of the new picture** | leave it to keep the avatar's style, or redraw the character as a photo, anime, 3D or a painting |

## Which model

| Model | Photo | Anime | 3D or cartoon | One 2:3 or 3:4 picture* | Notes |
| --- | --- | --- | --- | --- | --- |
| **Krea 2** | best | character good, the place turns photographic | good | 50-90 s | reads one picture |
| **MiniMax H3 Image** | very good | very good | best | 45-60 s, 16 MP | reads several pictures; the largest files |
| **MOSS** | **no: hair and clothes come over, the face becomes another person** | very good | good | 25-45 s | the quickest; reads up to 4 |
| **Anima** | draws an anime version | very good | keeps the marks, loses the cartoon proportions | 45-60 s | always draws; `V2_anima_character`, up to 3 pictures |

*With the prompt writer, on an RTX 5080 with 16 GB.

A face measure on the photo avatar (1 is the same photo, above about 0.4 is the same person) gave Krea 0.77, MiniMax 0.56 to 0.62 and
MOSS 0.31 to 0.45. It says nothing about drawings.

## A prompt that works

> She sits by a cafe window reading a paperback, waist up, three-quarter view, in a dark green wool coat over a white shirt,
> morning light from the left.

Say what they do, how much of the body shows and from which side, **every garment**, the place and the light. Leave the face and hair
out: the avatar carries them, and words that disagree with it change the person.

## A good avatar

- One person, sharp, the face large and lit evenly, eyes open, nothing over the face.
- From the front or slightly turned. Waist up is ideal: the face is large and the build still shows.
- Marks you care about (a scar, glasses, an ear shape, a streak of hair) clearly visible.
- No avatar yet? Make one with the family's *Text to Image* template, pick the best of a few seeds, and keep that file.

**More angles.** MOSS, MiniMax and Anima read several pictures of one character. Make a side view and a full body from the avatar with this
workflow, keep only the ones that are really the same person, and save all of them under **People** in the sidebar.

## Keeping it the same for a long time

- **Always start from the original avatar.** Never use a result as the next avatar: small errors add up.
- Save it under **People**: then it is one click away in every workflow, and in the video Director too.
- Keep the family and the checkpoint. Each model has its own idea of a face.
- Write the outfit once and paste it, if the clothes should repeat too.

## When it goes wrong

| You see | Try |
| --- | --- |
| The old clothes came along | name every garment, the top under an open jacket too |
| The face is only similar | waist up instead of full body, a sharper avatar, another seed |
| The character is right, the world is in another style | a checkpoint for that style (anime Krea for an anime avatar) |
| Small face in a full body is soft | more megapixels, or `2:3` so the figure fills the frame |
| Always the same head angle | say the side: *in profile*, *seen from slightly above*, *looking over the shoulder* |

## The LoRAs behind it

Leave **edit_lora** on Load Image Model at `auto`; it picks these and downloads them the first time.

| Model | Same character | Edit | Tried and not used |
| --- | --- | --- | --- |
| Krea 2 | identity edit LoRA | the LoRA of the job | |
| MOSS | [SnapRef v4](https://huggingface.co/0ppxnhximxr/SnapRef-Moss-v4) | the stock edit LoRA | armV5: only recolouring worked, and only with **moss_edit_format** `ai-toolkit` on Encode Image Prompt. Without SnapRef no edit LoRA kept a face |
| MiniMax H3 Image | Reference fidelity | Reference fidelity | off works about as well: the model does this by itself |
| Anima | [SnapRef v3](https://huggingface.co/0ppxnhximxr/snapref-v3) | [AnimaEdit v4](https://civitai.com/models/3041608) | AnimaEdit also keeps a character, with a richer background and looser clothes |

**MOSS with the turbo LoRA** (8 steps, on in the templates) edits better than 30 steps at 2 MP: without it the photo is redrawn. Turn
turbo off only at 1 MP.

## From an AI assistant or a script

Point the assistant at this repository; [AGENTS.md](../../AGENTS.md) is written for it. One command makes a picture:

```
python tools/generate.py character --family krea --picture avatar.png --shape 3:4 --out ./pictures \
    --prompt "She sits by a cafe window reading a paperback, waist up, in a dark green wool coat over a white shirt."
```

`--person NAME` uses a saved character, `--clothes same` keeps the outfit, `--look anime` redraws it, `--count 4` makes four to pick from.

## Moving pictures

The video Director keeps people too: add the character with **+ Person** in *references* mode. [Video guide](video.md)

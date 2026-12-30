# Songs

Write what the song is about, get a finished song with lyrics. Five local models, each with its own small director.

| Model | Template | Sings | Longest | On disk | A 100 s song on an RTX 5080 | Licence |
| --- | --- | --- | --- | --- | --- | --- |
| **ACE Music Flash** | `V2_ace_flash_song` | 30 languages, Polish too | 10 min | 7 GB | about 25 s | ACE Music community licence |
| **ACE-Step 1.5** | `V2_ace_step_song` | 50 languages, Polish too; takes LoRAs | 10 min | 10 GB | about 16 s | MIT |
| **HeartMuLa** | `V2_heartmula_song` | many languages; Polish tested | 6 min | 14 GB | about 50 s | Apache 2.0, free for any use |
| **YuE2** | `V2_yue2_song` | made for English and Chinese | 15 min | 4 GB | about 25 s | CC BY-NC 4.0, not for commercial use |
| **MiniMax Music 3** | `V2_minimax_song` | English and Chinese best | 6 min | 12 GB | about 105 s | MiniMax's own licence |

The times are without writing the lyrics and with the model already read once. Read each licence before you publish or sell
a song.

## From an idea

1. Open a **Music** template in the sidebar. **Load Song Model** shows what is missing and downloads it.
2. Write the **idea**: what it is about, who sings, the style, the speed, the language.
3. Run. The writer makes the song sheet (singer, style, lyrics, speed, key), the model plays it, **Save Song** plays and saves it.

What was written shows in grey in the empty fields and in full on the song sheet below them.

> a boom bap track about a baker on the night shift, gritty male rapper, dusty jazz piano loop, hard drums

The writer has notes on boom bap, trap and drill, metalcore, hard rock and EDM: how the beat, the voice and the parts of
such a song go. Other genres it writes from what it knows.

## By hand, or half and half

What you type or set stays exactly as it is. Only what is empty, `0` or `auto` is written.

| You want | Do this |
| --- | --- |
| your own lyrics, the rest automatic | paste them into **lyrics** |
| a certain voice | type it into **singer**: `raspy older man`, `two women in harmony` |
| a fixed speed or key | set **bpm**, **key** |
| change one line of a written song | **Put it all into the fields**, edit, run |
| another take of the same song | change **seed** |
| another song from the same idea | change **writer_seed** |
| only read the words first | **sheet_only** on |
| no language model at all | **writer** off, type style and lyrics |
| no singing | **vocals** `instrumental` |

**Lyrics** need section tags on their own lines: `[Verse 1]`, `[Chorus]`, `[Breakdown]`, `[Outro]`. (Round brackets) are
backing vocals. Write numbers as words.

## Switching between songs and settings

**Saved Prompts & Settings** keeps the whole song under a name: idea, singer, style, lyrics, LoRAs, sampling and seeds. A click on
another one opens it, **New** starts an empty song with the same settings, and the open one is saved on every run. Saved songs are
listed per song model.

**Run Report & Versions** shows what was written, what the check had put right, and every setting of the run. Each run is also kept
in the sidebar's **Versions** tab, to go back to.

## How each model wants its style

The writer follows the makers' own guides. For a style typed by hand:

| Model | Style | Notes inside lyric tags |
| --- | --- | --- |
| [ACE-Step 1.5](https://github.com/ace-step/ACE-Step-1.5/blob/main/docs/en/Tutorial.md) | descriptors; speed and key only in their fields | one: `[Chorus - anthemic]` |
| [ACE Music Flash](https://github.com/ACE-Music/ACE-Music-V1-Flash/blob/main/docs/PROMPTING.md) | genre, voice, instruments, mood, production, speed; about 350 characters | one: `[Verse 1 - whispered, piano only]` |
| [YuE2](https://github.com/multimodal-art-projection/YuE/blob/main/docs/generation.md) | language, voice, genre, BPM, instruments, in one line | none |
| [MiniMax Music 3](https://github.com/MiniMax-AI/MiniMax-Music3/tree/main/skills/music-caption-rewriter) | `Global Metadata`, `Vocal Details`, `Arrangement` with fixed labels, 350 words and more | none |
| [HeartMuLa](https://github.com/HeartMuLa/heartlib) | five to eight tags: genre, timbre, `female` or `male`, mood, instruments, scene | none |

## The writer model

It is picked on **Load Song Model**: a local model or your API profile. Gemma 4 12B wrote clearly better lyrics than the 9B Qwen
in our tests. In Polish the Qwen makes words up; Gemma writes correct, singable Polish with a stiff line or a loose rhyme here
and there, rap more than pop. For Polish rap worth keeping, use an API profile with a large model or go over the lines by hand.

After the sheet is written, a second look compares it with your idea, counts the rhymes (Polish) and sends invented
words and wrong grammar back to the writer. **checks** off skips it. **creativity** `low` keeps the language cleanest.

## Scores

ACE Music Flash and YuE2 write a score in ABC notation before they play. It shows under the song sheet. **Keep** copies it
into **abc**, where you can change notes and chords, or paste the score of another song.

## The saved file

Title, singer, style, lyrics and settings are written into the song file's tags; a music player shows them. **save_sheet** off leaves them out.

MiniMax Music 3 likes to put single instruments far left or right. **even_stereo** on its director moves them toward the middle.

HeartMuLa runs on our own code (`v2/heartmula.py`), without extra packages. Its Download button fetches 22 GB of the authors' files and packs
them into two files of 14 GB together. Its style is a handful of tags, and speed and key are up to the model.

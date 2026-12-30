# Raw prompt, idea or Idea Advanced

The **Image Prompt** node has three ways to say what you want.

<img src="../images/ui/node_prompt.jpg" width="340" alt="The Prompt node">

| Mode | What happens | Use it when |
| --- | --- | --- |
| **Raw prompt** | your text is encoded exactly as written. No writer model loads | you know the model's prompt style, or you want full control |
| **Idea for writer** | a writer model turns a short idea into a full prompt in the model's own style | you have a subject and want the details filled in |
| **Idea Advanced** | you add subjects, actions, camera, lighting and spoken lines as separate items; the writer combines them | several people or things must not get mixed up |

**Final Prompt Report** always shows exactly what was encoded, so you can learn from the writer and tweak.

## The same words, both ways

*"an old sailor and his dog on a morning ferry"*, same model and seed:

| Raw | Idea |
| --- | --- |
| <img src="../images/samples/prompt_raw.jpg" width="320" alt="Raw prompt result"> | <img src="../images/samples/prompt_idea.jpg" width="320" alt="Idea result"> |

Neither is always better. Raw leaves the choices to the image model; idea gives you a written prompt you can read and
steer.

## Extras in idea mode

- `{red|green|blue}` picks one by seed.
- `[a hairstyle that suits her]` has the writer list options and picks one.
- A new seed gives a new take of the same idea.

## Negative prompts

Write it once; `negative_goes_to` decides where it goes.

| Choice | Effect |
| --- | --- |
| Writer and encoder (default) | the writer keeps it out, and it is encoded |
| Writer only | best for turbo models at CFG 1 |
| Encoder only | classic negative for CFG above 1 |

At CFG 1 an encoded negative does nothing.

Spoken lines in video go in quotes, and are kept word for word. See also: [the prompt writer](writer.md).

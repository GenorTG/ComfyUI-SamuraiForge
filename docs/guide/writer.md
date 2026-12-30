# The prompt writer

The writer is a language model that turns ideas into prompts. It runs on your machine by default, or through
[your own API](api.md). It can look at your reference pictures.

<img src="../images/ui/node_prompt_writer.jpg" width="360" alt="The Prompt Writer node">

## Local models

| Model | For |
| --- | --- |
| Qwen3.8-9B Distill Heretic Q4 (default, 6 GB) | every task, with or without pictures |
| Qwen3.8-9B Distill Heretic Q8 | best wording, needs more VRAM |
| Gemma 4 E4B Ultra Heretic Q4 / Q8 | keeps closest to your request |
| Qwen3.8-4B Distill Heretic Q4 / Q8 | 8 to 12 GB cards |

It downloads on first use, with its vision file. **Add Hugging Face model…** adds any other GGUF or safetensors repo.

## Creativity

`creativity` is the only sampling choice: **normal** is the model maker's own sampling, **low** and **high** only lower or raise its temperature.

## Switches

| Switch | What it does |
| --- | --- |
| **agentic writing (in steps)** | pictures: the writer looks up what it needs, writes, and fixes what a check finds added or dropped. Video: plans the clip in steps first. On by default |
| **checks** | a fresh pass of the writer rereads the prompt for dropped or invented details |
| **chat_check** | an extra model compares the result with your request and fixes it |
| **thinking** | the model reasons before writing: better, slower |
| **auto LoRAs** | the writer picks fitting LoRAs from your list ([LoRAs](loras.md)) |
| **length_words** | cap the length; 0 is uncapped |

Set **Picture for the Prompt Writer** to show the writer a picture that nothing else in the workflow sees.

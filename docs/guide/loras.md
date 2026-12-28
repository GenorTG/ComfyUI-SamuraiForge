# LoRAs

<img src="../images/ui/node_lora_stack.jpg" width="320" alt="LoRA Stack node">

## LoRA Stack

It lists the installed LoRAs made for the connected model. Tick the ones to use and set strengths.

| Control | What it does |
| --- | --- |
| `▸2` | separate switch and strength for the second pass |
| (i) | preview, trigger words and notes of the LoRA |
| **hide** | moves a rarely used LoRA into a folded group |
| **Silence all** | keeps the rows, applies none |
| ff only / rank | soften a heavy LoRA trained on another base |

Edit LoRAs that a workflow needs (Krea, MOSS, video swaps) download by themselves.

## Auto LoRAs

List LoRAs in the sidebar's **Auto LoRAs** tab with a note on when each fits, switch on **auto loras** on the writer, and
it adds the fitting ones with a strength and only the trigger words the prompt still needs.

## Organize LoRAs

In the [chat](chat.md), pick **Organize LoRAs**. It finds unsorted files, proposes folders, names and notes from their
metadata, and moves them after you agree (backups in `models/SamuraiForge/backups`). It works through
[ComfyUI LoRA Manager](https://github.com/willmiao/ComfyUI-Lora-Manager).

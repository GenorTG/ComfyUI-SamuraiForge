# Troubleshooting and known issues

## Installing

| Problem | Fix |
| --- | --- |
| ComfyUI Manager installs an old version | The registry's security scan holds newer releases back. [Install with git](install.md) |
| `llama-cpp-python` fails to build | Install a [prebuilt CUDA wheel](install.md#the-local-prompt-writer-on-your-gpu) |
| Nodes missing after install | Update ComfyUI, run the requirements with ComfyUI's Python, restart, read the console for the missing package |

## Loading workflows

| Problem | Fix |
| --- | --- |
| "Value not in list" or a red model picker | Your file has another name or folder. Pick it on the node; press **R** after adding files |
| Red or missing inputs after an update | Open the template again and move your prompt over |
| "These nodes lead to no output" | A pack node is off the pipe line; link it back in |
| Very old PromptForge workflows show missing nodes | Those node ids are gone. Start from a current template |

## The writer

| Problem | Fix |
| --- | --- |
| "the writer … does not fit" | **Free VRAM**, lower context size, or use Q4 or the 4B model |
| Writing is very slow, log says layers run on the CPU | Same as above: VRAM was short |
| Thinking takes forever on an API | Set **api reasoning for steps** to `low` or `off` |
| Writer refuses or softens a request | Try another writer model, or use **Raw prompt** |

## Running

| Problem | Fix |
| --- | --- |
| Video run seems stuck | It is waiting for your answer. Look at the page that queued it, or untick **Ask me about** |
| Out of memory | Lower megapixels, switch the second stage off, **Free VRAM+RAM**, raise feed-forward chunks |
| MiniMax pictures are smeary after refine | Use 3 steps at 0.50 or 2 at 0.333 |
| Small text and faces soft on MiniMax | Its VAE works on 16-pixel cells; render larger |
| Eros Max v1.0 video flickers | Its maker advises 10% sparse attention (Performance node, `sparse_attention` on, `keep_percent` 10) |
| A negative prompt does nothing | At CFG 1 it cannot; send it to the writer |
| MOSS shows no sampling preview | Update to 4.4.1 or later |
| MOSS edit changes nothing (LoRA file named `…rank_64…`) | Update with `git pull`; up to 4.4.1 the LoRA was skipped |

Still stuck? [Open an issue](https://github.com/GenorTG/ComfyUI-SamuraiForge/issues) with your ComfyUI version, GPU,
the workflow name and the console lines around the error. Remove prompts and keys first.

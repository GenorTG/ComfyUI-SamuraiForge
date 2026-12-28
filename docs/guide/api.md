# Using your own API

The writer and the chat work with any **OpenAI-compatible** or **Anthropic** endpoint: a cloud service, or a local
server such as LM Studio, Ollama or llama.cpp.

## 1. Add a profile

Sidebar → **API** → **+ Add a profile**.

<img src="../images/ui/side_api.jpg" width="320" alt="The API profile form">

| Field | What to enter |
| --- | --- |
| Name | anything; workflows store only this name |
| Address | e.g. `https://api.openai.com/v1`, `https://api.anthropic.com/v1`, `http://127.0.0.1:1234/v1` (LM Studio), `http://127.0.0.1:11434/v1` (Ollama) |
| API key | empty for a local server that needs none |
| Model | type it, or **Load models** |
| Kind | detected from the address |
| Sampling | send the node's temperature and so on, or leave it to the server |
| The model can see | pictures and videos, pictures, or text only |

## 2. Use it

| Where | How |
| --- | --- |
| Image workflows | on **Prompt Writer**, switch on **api writer** and pick the profile |
| Director | **Settings → Prompt writer → Writer on an API** |
| Chat | pick the profile in the model list |

## Reasoning level

**api reasoning** (writing) and **api reasoning for steps** (each planning step) set how hard a thinking model works:
provider default, off, low, medium, high. If writing takes forever, set the steps to `low` or `off`. A server that
rejects the setting is asked without it, and the log says so.

## Your key

Keys are encrypted on the machine running ComfyUI, in `models/SamuraiForge/`, and only sent to the address saved with
them. Workflows and pictures hold the profile's name, never the key. Keep that folder private, and see
[SECURITY.md](../../SECURITY.md). Anything you send to a cloud API goes to that provider.

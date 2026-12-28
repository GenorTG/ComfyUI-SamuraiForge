# Install and requirements

## Before you start

| Need | Notes |
| --- | --- |
| A current [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | tested with 0.50.0. Update ComfyUI first if nodes are missing or fail to load |
| An NVIDIA GPU | 16 GB of VRAM is the tested setup. 8 to 12 GB can use the smaller 4B writer; large models will be slow or may not fit. AMD and Apple are untested |
| git | to install and update |
| Disk space | from about 6 GB (Anima) to about 46 GB (video) of models per family, plus about 6 GB for the default local prompt writer |

## Install

```
cd ComfyUI/custom_nodes
git clone https://github.com/GenorTG/ComfyUI-SamuraiForge
python -m pip install -r ComfyUI-SamuraiForge/requirements.txt
```

Run pip with the **same Python that runs ComfyUI**. On the Windows portable build, from the ComfyUI portable folder:

```
python_embeded\python.exe -m pip install -r ComfyUI\custom_nodes\ComfyUI-SamuraiForge\requirements.txt
```

Restart ComfyUI. At startup the pack prints any missing optional package with the command to install it.

### The local prompt writer on your GPU

The default writer runs through `llama-cpp-python`, which needs a CUDA build to use the GPU. If pip fails to compile it,
or the writer is very slow, install a prebuilt wheel that matches your CUDA version:

```
python -m pip install --force-reinstall llama-cpp-python --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124
```

You do not need it at all if you only write raw prompts or [use an API](api.md).

### ComfyUI Manager

The pack is in the Comfy registry under its old name, `ComfyUI-PromptForge`. The registry's security scan holds newer
versions back, so Manager may offer a much older one. **Use git** to get the current release.

## Update

```
cd ComfyUI/custom_nodes/ComfyUI-SamuraiForge
git pull
```

Restart ComfyUI, reload the browser page, and open templates again: an older saved workflow can lack new inputs.

Next: [your first picture](first-run.md).

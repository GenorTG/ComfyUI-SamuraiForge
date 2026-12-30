# Your first picture

## 1. Open a template

Click **Samurai Forge** in the left bar, open the **Templates** tab and pick a workflow. ComfyUI's own template browser
lists them too. **Krea 2 → Text to Image** is a good first one.

<img src="../images/ui/side_templates.jpg" width="300" alt="The Templates tab of the sidebar">

## 2. Get the models

The note on the left of every template lists its model, text encoder and VAE, the folder each file goes in and a
download link. Put the files there and press **R** in ComfyUI to refresh the lists. If you named or sorted a file
differently, pick it on the **Load Image Model** node.

## 3. Type and run

Write what you want in **Image Prompt** and press **Run**. **Result Preview** shows the picture forming, then the result.

![The Krea 2 text to image workflow](../images/ui/wf_krea_t2i.jpg)

Every image workflow reads left to right in coloured groups:

| Group | What you do there |
| --- | --- |
| **Model & LoRAs** | pick the checkpoint; tick LoRAs |
| **References & Format** | size and shape; reference pictures for edits |
| **Prompt** | type your prompt; choose whether a writer rewrites it |
| **Render** | sampling settings |
| **Output** | preview, saved file, saved works |

## 4. Let the writer help

On **Image Prompt**, switch from **Raw prompt** to **Idea for writer** and type something short. A local model writes the full
prompt (it downloads itself the first time, about 6 GB). See [raw, idea or advanced](prompting.md).

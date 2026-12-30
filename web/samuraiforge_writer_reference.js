// Picture for the Prompt Writer: the picture is picked like the pack's other loaders — preview, library modal, upload or paste.
import { app } from "../../scripts/app.js";
import { chooseFrame, openLibrary, upload, uploadPicture, viewUrl } from "./samuraiforge_refs.js";
import { pasteNode, readClipboard } from "./samuraiforge_paste.js";

const NODE = "SAMURAI_V2_PROMPT_WRITER_REFERENCE";
const NONE = "(none)";

const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const element = (tag, props = {}) => Object.assign(document.createElement(tag), props);

function change(node, action) {
  node.graph?.beforeChange();
  try { action(); } finally { node.graph?.afterChange(); }
  node.setDirtyCanvas?.(true, true);
}

function hide(item, hidden) {
  if (!item) return;
  if (!("pfSize" in item)) item.pfSize = item.computeSize;
  item.hidden = hidden;
  item.computeSize = hidden ? () => [0, -4] : item.pfSize;
  if (item.inputEl) item.inputEl.style.display = hidden ? "none" : "";
  if (item.element) item.element.style.display = hidden ? "none" : "";
}

function picker(node) {
  const root = element("div");
  root.style.cssText = "display:flex;flex-direction:column;gap:6px;width:100%";
  const picture = element("img", { alt: "Writer reference picture", draggable: false });
  picture.style.cssText = "width:100%;height:200px;object-fit:contain;background:#0d1013;border:1px solid #46545f;border-radius:6px;cursor:pointer";
  picture.title = "Click to choose a picture from the library";
  const status = element("div");
  status.style.cssText = "font:11px system-ui,sans-serif;color:#9fc7e4;overflow-wrap:anywhere";
  const row = element("div");
  row.style.cssText = "display:flex;gap:5px;flex-wrap:wrap";
  const style = "padding:5px 11px;font:12px system-ui,sans-serif;cursor:pointer;border-radius:5px;border:1px solid #4b6b84;background:#23384a;color:#cfe8fb";
  const browse = element("button", { type: "button", textContent: "Choose / browse images…" });
  const uploadButton = element("button", { type: "button", textContent: "Upload…" });
  const paste = element("button", { type: "button", textContent: "Paste clipboard image" });
  const frame = element("button", { type: "button", textContent: "Frame from a video…", title: "Pick one frame of a video and use it as the picture" });
  const clear = element("button", { type: "button", textContent: "Clear", title: "No picture: the writer writes from your text alone" });
  for (const control of [browse, uploadButton, paste, frame, clear]) control.style.cssText = style;
  row.append(browse, uploadButton, paste, frame, clear);
  root.append(picture, row, status);

  const name = () => {
    const value = widget(node, "image")?.value;
    return value && value !== NONE ? value : "";
  };
  function apply(saved) {
    change(node, () => {
      const target = widget(node, "image");
      target.value = saved;
      target.callback?.(saved);
    });
    status.textContent = saved;
  }
  function refresh() {
    const current = name();
    if (current) picture.src = viewUrl(current);
    else picture.removeAttribute("src");
    status.textContent = current ? current : "No picture yet: the writer writes from your text alone. The picture is never encoded or sampled.";
  }
  async function chooseFile(file) {
    try {
      const saved = await uploadPicture(file);
      if (!saved) return;
      apply(saved);
      refresh();
    } catch (error) { status.textContent = error.message; }
  }
  function modal() {
    const cleanup = openLibrary(
      "Click the picture the writer should look at, or paste one with Ctrl+V.",
      async (saved) => { apply(saved); cleanup(); refresh(); },
      async (files) => { apply(await upload(files[0])); cleanup(); refresh(); });
  }
  clear.addEventListener("click", () => { apply(NONE); refresh(); });
  browse.addEventListener("click", modal);
  picture.addEventListener("click", modal);
  const file = element("input", { type: "file", accept: "image/*,video/*" });
  file.addEventListener("change", () => { if (file.files[0]) chooseFile(file.files[0]); file.value = ""; });
  frame.addEventListener("click", () => chooseFrame((saved) => { apply(saved); refresh(); }));
  uploadButton.addEventListener("click", () => file.click());
  paste.addEventListener("click", async () => {
    try { await chooseFile(await readClipboard(["image", "video"])); }
    catch (error) { status.textContent = error.message; }
  });
  pasteNode(node, root, ["image", "video"], ([image]) => chooseFile(image));
  return { root, refresh };
}

app.registerExtension({
  name: "Samurai Forge.WriterReference",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      if (this.samuraiforgeWriterReference) return result;
      this.samuraiforgeWriterReference = true;
      const image = widget(this, "image");
      const { root, refresh } = picker(this);
      this.addDOMWidget("writer_reference_picker", "samuraiforge_v2", root, { serialize: false, hideOnZoom: false, getMinHeight: () => 268 });
      hide(image, true);
      const callback = image?.callback;
      if (image) image.callback = function (...args) { const value = callback?.apply(this, args); refresh(); return value; };
      this.samuraiforgeWriterReferenceRefresh = refresh;
      const configured = this.onConfigure;
      this.onConfigure = function () {
        const applied = configured?.apply(this, arguments);
        requestAnimationFrame(() => { hide(widget(this, "image"), true); refresh(); });
        return applied;
      };
      requestAnimationFrame(refresh);
      return result;
    };
  },
});

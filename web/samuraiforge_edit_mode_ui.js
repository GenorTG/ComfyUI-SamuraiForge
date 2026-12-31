// The edit picks belong inside the Prompt node's own panel: native widgets would sit under it and overlap.
import { app } from "../../scripts/app.js";
import { watchDescription } from "./samuraiforge_refs.js";
import { onScreen } from "./samuraiforge_runs.js";
import { FIELD as BASE } from "./samuraiforge_theme.js";

const PROMPT_NODES = ["SAMURAI_V2_IMAGE_PROMPT", "SAMURAI_V2_H3_PROMPT"];
const MODEL_NODES = ["SAMURAI_V2_IMAGE_MODEL", "SAMURAI_V2_H3_MODEL"];
const MODES = {
  krea2: ["off", "in-place", "add object", "remove object", "swap background", "restyle", "person into scene", "two people", "two references"],
  moss_image: ["off", "in-place", "person into scene"],
  anima: ["off", "in-place", "person into scene"],
  minimax_image: ["off", "in-place", "person into scene", "combine references", "character swap", "place or prop"],
};
// the stored value stays stable; the menu says what the mode really does
const MODE_LABELS = { "person into scene": "same character, new picture", "two people": "two people into new scene" };
const FIELD = `${BASE};flex:1 1 110px`;

// how many pictures a Krea job uses; the other families take all of them. Same numbers as EDIT_REFS in v2/contracts.py
const KREA_PICTURES = { "in-place": 1, "add object": 1, "remove object": 1, "restyle": 1, "person into scene": 1, "swap background": 2, "two people": 2 };
export const picturesFor = (family, job) => (family === "krea2" ? KREA_PICTURES[job] : undefined);

const widget = (node, name) => node?.widgets?.find((entry) => entry.name === name);
const element = (tag, props = {}, css = "") => Object.assign(document.createElement(tag), props, css ? { style: css } : {});
// the graph keeps links in a Map now; older builds expose a plain object
const linkTo = (id) => app.graph?.getLink?.(id) ?? app.graph?.links?.get?.(id) ?? app.graph?.links?.[id];

function hideNative(item) {
  if (!item) return;
  item.hidden = true;
  item.computeSize = () => [0, -4];
  for (const holder of [item.element, item.inputEl]) if (holder) holder.style.display = "none";
}

function upstreamModel(node) {
  const seen = new Set();
  let current = node;
  for (let depth = 0; depth < 40 && current; depth += 1) {
    if (MODEL_NODES.includes(current.type)) return current;
    const input = current.inputs?.find((entry) => entry.name === "pipe" && entry.link != null);
    if (!input || seen.has(input.link)) break;
    seen.add(input.link);
    current = app.graph?.getNodeById?.(linkTo(input.link)?.origin_id);
  }
  return null;
}

const REFERENCE_NODE = "SAMURAI_V2_IMAGE_REFERENCES";

/** Switches off the pictures an edit job has no place for, and back on when a job needs them again; one you switched off yourself stays off. */
export function fitPictures(graph, job, family) {
  const used = picturesFor(family, job) || Infinity;
  for (const board of (graph?._nodes || []).filter((entry) => entry.type === REFERENCE_NODE)) {
    let items;
    try { items = JSON.parse(widget(board, "items")?.value || "[]"); } catch { continue; }
    const slot = (item) => String(item.slot || "");
    const listed = items.filter((item) => item?.kind === "image" && slot(item) !== "none" && (item.enabled !== false || item.auto_off));
    // the order the node passes them on: once a slot is picked, A comes first and the rest stay out
    const slotted = ["a", "b"].flatMap((name) => listed.filter((item) => slot(item) === name));
    let changed = false;
    (slotted.length ? slotted : listed).forEach((item, index) => {
      const on = index < used;
      if (on === (item.enabled !== false)) return;
      item.enabled = on;
      if (on) delete item.auto_off;
      else item.auto_off = true;
      changed = true;
    });
    if (!changed) continue;
    const target = widget(board, "items");
    target.value = JSON.stringify(items);
    target.callback?.(target.value);
    board.onConfigure?.(board.serialize());
  }
}

function upstreamReferences(node) {
  const seen = new Set();
  let current = node;
  for (let depth = 0; depth < 40 && current; depth += 1) {
    if (current.type === REFERENCE_NODE) return current;
    const input = current.inputs?.find((entry) => entry.name === "pipe" && entry.link != null);
    if (!input || seen.has(input.link)) break;
    seen.add(input.link);
    current = app.graph?.getNodeById?.(linkTo(input.link)?.origin_id);
  }
  return null;
}

function attachReferences(node, row) {
  const box = element("div", {}, "display:none;flex-direction:column;gap:3px;padding:2px 0");
  const title = element("span", { textContent: "What each picture is for" }, "font-size:12px;opacity:.7");
  box.append(title);
  const lines = element("div", {}, "display:flex;flex-direction:column;gap:3px");
  box.append(lines);
  row.after(box);

  const paint = () => {
    const refs = upstreamReferences(node);
    const items = (() => {
      try { return JSON.parse(widget(refs, "items")?.value || "[]"); } catch { return []; }
    })();
    // positions in the list as the Image References node keeps it, so an edit lands on the picture it was typed for
    const images = items.filter((item) => item?.kind).map((item, at) => Object.assign({}, item, { at }))
      .filter((item) => item.kind === "image" && item.enabled !== false && String(item.slot || "") !== "none");
    const family = widget(upstreamModel(node), "family")?.value || "";
    box.style.display = node.samuraiforgeEditVisible && images.length ? "flex" : "none";
    const used = picturesFor(family, widget(upstreamModel(node), "edit_mode")?.value) || images.length;
    const wanted = `${used}|${images.map((item) => `${item.file}:${item.name || ""}:${item.slot || ""}`).join("|")}`;
    if (box.dataset.files === wanted && box.dataset.count === String(images.length)) {
      // the chat, a preset or a saved work may have written a description since
      [...lines.querySelectorAll("textarea")].forEach((field, index) => {
        const text = images[index]?.description || "";
        if (field === document.activeElement || field.value === text) return;
        field.value = text;
        field.style.height = `${Math.min(96, Math.max(26, field.scrollHeight + 2))}px`;
      });
      return;
    }
    box.dataset.files = wanted;
    box.dataset.count = String(images.length);
    lines.replaceChildren();
    images.forEach((item, index) => {
      const line = element("label", {}, "display:flex;gap:5px;align-items:flex-start;font-size:12px");
      const slot = String(item.slot || "").toLowerCase();
      const tag = family === "krea2"
        ? (slot === "b" ? "Picture B" : slot === "a" ? "Picture A" : index === 0 ? "Picture A" : "Picture B")
        : (item.name || `Picture ${index + 1}`);
      const number = element("span", { textContent: tag }, "opacity:.65;flex:0 0 auto");
      const input = element("textarea", { rows: 1, value: item.description || "", placeholder: "who or what this is, and what must stay: braces, grey eyes, dark skin…" },
        `${FIELD};resize:none;min-height:26px;max-height:96px;line-height:1.35;overflow:hidden`);
      // start one line tall and grow to the text, so a long instruction is readable without dragging
      const grow = () => {
        const cap = 96;
        input.style.height = "auto";
        const needed = Math.max(26, input.scrollHeight + 2);
        input.style.height = `${Math.min(cap, needed)}px`;
        input.style.overflowY = needed > cap ? "auto" : "hidden";
      };
      setTimeout(grow, 0);
      input.addEventListener("input", grow);
      watchDescription(refs, item.at, input);
      if (index >= used) {
        number.textContent += " · not used by this job";
        number.style.cssText += ";color:#ffb870;opacity:1";
      }
      line.append(number, input);
      lines.append(line);
    });
    node.samuraiforgeRefit?.();
  };
  node.samuraiforgeReferencePaint = paint;
  if (!window.samuraiforgeReferenceHook) {
    window.samuraiforgeReferenceHook = true;
    window.addEventListener("samuraiforge:references", () => {
      for (const entry of app.graph?._nodes || []) {
        entry.samuraiforgeReferencePaint?.();
        entry.samuraiforgeRefit?.();
      }
    });
  }
  return paint;
}

function attachPrompt(node) {
  if (node.samuraiforgeEditPanel) return;
  const host = widget(node, "prompt_controls");
  if (!host?.element) return;
  // the panel's own column, not its scrolling frame: rows must take part in the same layout as the prompt boxes
  const column = host.element.querySelector("div") || host.element;
  node.samuraiforgeEditPanel = true;
  const row = element("div", {}, "display:flex;gap:5px;align-items:center;flex-wrap:wrap;padding:2px 0");
  const label = element("span", { textContent: "Edit" }, "font-size:12px;opacity:.7;flex:0 0 auto");
  // the job is stored on the Load Image Model node, which runs first; this menu is only its handle where you write the prompt
  const mode = element("select", { title: "What this edit does (kept on the Load Image Model node). The output frame is set on Image & Video Size: 'closest to input' fits picture A." }, FIELD);
  row.append(label, mode);
  column.prepend(row);

  const referencePaint = attachReferences(node, row);
  node.samuraiforgeEditPaint = () => {
    const model = upstreamModel(node);
    const edit = widget(model, "edit_model")?.value === true;
    node.samuraiforgeEditVisible = edit;
    referencePaint();
    row.style.display = edit ? "flex" : "none";
    if (!edit) return;
    const family = widget(model, "family")?.value || "";
    const allowed = MODES[family] || [...new Set(Object.values(MODES).flat())];
    if (mode.options.length !== allowed.length) mode.replaceChildren(...allowed.map((value) => new Option(MODE_LABELS[value] || value, value)));
    mode.value = widget(model, "edit_mode")?.value || "off";
    node.samuraiforgeRefit?.();
  };
  mode.addEventListener("change", () => {
    const target = widget(upstreamModel(node), "edit_mode");
    if (!target) return;
    target.value = mode.value;
    target.callback?.(mode.value);
    fitPictures(node.graph, mode.value, widget(upstreamModel(node), "family")?.value);
    node.samuraiforgeEditPaint?.();
    node.graph?.setDirtyCanvas?.(true, true);
  });

  const configured = node.onConfigure;
  node.onConfigure = function (info) {
    const result = configured?.apply(this, arguments);
    setTimeout(() => node.samuraiforgeEditPaint?.(), 80);
    return result;
  };
  setTimeout(() => node.samuraiforgeEditPaint?.(), 300);
  // paints the references too
  const timer = setInterval(() => { if (onScreen(node)) node.samuraiforgeEditPaint(); }, 1500);
  const removed = node.onRemoved;
  node.onRemoved = function () { clearInterval(timer); return removed?.apply(this, arguments); };
}

app.registerExtension({
  name: "Samurai Forge.EditModeRow",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (PROMPT_NODES.includes(nodeData.name)) {
      const created = nodeType.prototype.onNodeCreated;
      nodeType.prototype.onNodeCreated = function () {
        const result = created?.apply(this, arguments);
        let tries = 0;
        const timer = setInterval(() => { if (attachPrompt(this) || ++tries > 80) clearInterval(timer); }, 200);
        return result;
      };
      return;
    }
    if (MODEL_NODES.includes(nodeData.name)) {
      const created = nodeType.prototype.onNodeCreated;
      nodeType.prototype.onNodeCreated = function () {
        const result = created?.apply(this, arguments);
        hideNative(widget(this, "edit_mode"));
        return result;
      };
    }
  },
  setup() {
    const walk = () => {
      for (const node of app.graph?._nodes || []) {
        if (PROMPT_NODES.includes(node.type)) attachPrompt(node);
      }
    };
    walk();
    const timer = setInterval(walk, 2000);
    setTimeout(() => clearInterval(timer), 30000);
  },
});

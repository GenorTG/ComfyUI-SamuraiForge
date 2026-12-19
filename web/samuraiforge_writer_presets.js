import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// Prompt Writer presets: the model and how it writes. The chooser sits in the panel under the settings, so the node keeps its height.
const NODES = ["SAMURAI_V2_IMAGE_PROMPT_WRITER", "SAMURAI_V2_H3_PROMPT_WRITER"];
const FIELDS = ["temperature", "top_p", "top_k", "min_p", "dynatemp_range", "dry_multiplier", "repetition_penalty", "presence_penalty", "thinking", "thinking_tokens", "max_tokens", "retries", "checks",
  "length_words", "llm_quantization", "llm_context_size"];
// samplers a preset leaves out are off, so a DRY preset does not carry into the next one picked
const OFF = { dynatemp_range: 0, dry_multiplier: 0 };
const TAGS = /^(\s*\[[^\]]+\])+\s*/;
const SIZE = /\s*\[[^\]]*\]\s*$/;
const BOX = "background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:4px;font:11px system-ui,sans-serif;padding:2px 4px";

const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const element = (tag, props = {}, css = "") => Object.assign(document.createElement(tag), props, css ? { style: css } : {});

async function fetchPresets() {
  const response = await api.fetchApi("/samuraiforge/v2/writer-presets");
  return response.ok ? response.json() : {};
}

function setValue(node, name, value) {
  const target = widget(node, name);
  if (!target || value === undefined) return;
  const options = target.options?.values;
  const next = typeof target.value === "boolean" ? Boolean(value) : typeof target.value === "number" ? Number(value) : String(value);
  if (Array.isArray(options) && !options.includes(next)) return;
  target.value = next;
  target.callback?.(next);
}

// the writer list puts models on disk first, so the first match is the one that is ready
function pickModel(node, parts) {
  const target = widget(node, "writer_llm");
  const listed = (target?.options?.values || []).filter((entry) => typeof entry === "string" && !entry.startsWith("──"));
  for (const part of parts || []) {
    const found = listed.find((entry) => entry.toLowerCase().includes(String(part).toLowerCase()));
    if (found) return found;
  }
  return null;
}

function apply(node, preset) {
  const model = pickModel(node, preset.model);
  if (model) setValue(node, "writer_llm", model);
  for (const name of FIELDS) setValue(node, name, preset.settings?.[name] ?? OFF[name]);
  node.setDirtyCanvas?.(true, true);
  return model ? "" : " (its model is not in the list: the current model stays)";
}

// the preset row and its message line, over any node-like object holding the writer settings as widgets
export function writerPresetChooser(node) {
  const bar = element("div", { className: "pfwp" }, "display:flex;gap:4px;align-items:center;flex:0 0 auto");
  const pick = element("select", { ariaLabel: "Writer preset", title: "Model and sampling for the writer" }, `${BOX};flex:1;min-width:0`);
  const save = element("button", { textContent: "Save", type: "button", title: "Save the model and sampling as a preset" }, `${BOX};cursor:pointer`);
  const remove = element("button", { textContent: "Delete", title: "Delete this preset (your own only)" }, `${BOX};cursor:pointer`);
  const note = element("div", {}, "font:11px system-ui,sans-serif;color:#9fc7e4;flex:0 0 auto");
  note.hidden = true;
  bar.append(pick, save, remove);
  let presets = {};
  const say = (message) => { note.textContent = message; note.hidden = !message; };
  const fill = (selected = "") => {
    pick.replaceChildren(element("option", { value: "", textContent: "Writer preset..." }));
    for (const [title, mine] of [["Built in", false], ["Yours", true]]) {
      const entries = Object.entries(presets).filter(([, preset]) => !!preset.user === mine);
      if (!entries.length) continue;
      const group = element("optgroup", { label: title });
      for (const [key, preset] of entries) group.append(element("option", { value: key, textContent: preset.label || key, title: preset.source || "" }));
      pick.append(group);
    }
    pick.value = selected;
    remove.disabled = !presets[selected]?.user;
  };
  const load = async (selected) => { presets = await fetchPresets(); fill(selected); };
  pick.addEventListener("change", () => {
    const preset = presets[pick.value];
    remove.disabled = !preset?.user;
    if (preset) say(`${preset.label}: ${preset.source || "applied"}${apply(node, preset)}`);
    else say("");
  });
  save.addEventListener("click", async () => {
    const name = window.prompt("Name for this writer preset", presets[pick.value]?.user ? presets[pick.value].label : "");
    if (!name?.trim()) return;
    const core = String(widget(node, "writer_llm")?.value || "").replace(TAGS, "").replace(SIZE, "").trim();
    const settings = {};
    for (const field of FIELDS) if (widget(node, field)) settings[field] = widget(node, field).value;
    const response = await api.fetchApi("/samuraiforge/v2/writer-presets", { method: "POST", body: JSON.stringify({ name: name.trim(), settings, model: core ? [core] : [] }) });
    const answer = await response.json();
    if (!response.ok) return say(answer.error || "Could not save the preset.");
    presets = answer.presets;
    fill(answer.key);
    say(`Saved "${name.trim()}".`);
  });
  remove.addEventListener("click", async () => {
    if (!presets[pick.value]?.user) return;
    const response = await api.fetchApi(`/samuraiforge/v2/writer-presets?key=${encodeURIComponent(pick.value)}`, { method: "DELETE" });
    if (response.ok) { presets = (await response.json()).presets; fill(""); say("Deleted."); }
  });
  load("");
  return { bar, note };
}

function addChooser(node) {
  if (node.samuraiforgeWriterPresetChooser) return true;
  node.samuraiforgeWriterPresetChooser = true;
  let presets = {};
  const labelOf = (key) => presets[key]?.label || key;
  const keyOf = (label) => Object.keys(presets).find((key) => labelOf(key) === label) || "";
  const pick = node.addWidget("combo", "saved writer preset", "", (label) => {
    const preset = presets[keyOf(label)];
    if (!preset) return;
    const missing = apply(node, preset);
    say(preset.label || keyOf(label), `${preset.source || "applied"}${missing}`);
  }, { values: [] });
  pick.serialize = false;
  const fill = (selected = "") => {
    const labels = Object.keys(presets).map(labelOf);
    pick.options.values = labels;
    const wanted = selected ? labelOf(selected) : labelOf(keyOf(pick.value));
    pick.value = labels.includes(wanted) ? wanted : (labels[0] || "");
    remove.disabled = !presets[keyOf(pick.value)]?.user;
    node.setDirtyCanvas?.(true, true);
  };
  const say = (summary, detail = "") => {
    const toast = app.extensionManager?.toast;
    if (toast) toast.add({ severity: "info", summary, detail, life: 4000 });
    else console.info(`[Samurai Forge] ${summary}: ${detail}`);
  };
  const save = node.addWidget("button", "Save writer preset", null, async () => {
    const name = window.prompt("Name for this writer preset", presets[keyOf(pick.value)]?.user ? presets[keyOf(pick.value)].label : "");
    if (!name?.trim()) return;
    const core = String(widget(node, "writer_llm")?.value || "").replace(TAGS, "").replace(SIZE, "").trim();
    const settings = {};
    for (const field of FIELDS) if (widget(node, field)) settings[field] = widget(node, field).value;
    const response = await api.fetchApi("/samuraiforge/v2/writer-presets", { method: "POST", body: JSON.stringify({ name: name.trim(), settings, model: core ? [core] : [] }) });
    const answer = await response.json();
    if (!response.ok) return say("Writer preset", answer.error || "Could not save the preset.");
    presets = answer.presets;
    fill(answer.key);
    say("Writer preset", `Saved "${name.trim()}".`);
  });
  save.serialize = false;
  const remove = node.addWidget("button", "Delete writer preset", null, async () => {
    const key = keyOf(pick.value);
    if (!presets[key]?.user) return say("Writer preset", "Pick one of your saved presets first.");
    const response = await api.fetchApi(`/samuraiforge/v2/writer-presets?key=${encodeURIComponent(key)}`, { method: "DELETE" });
    if (!response.ok) return say("Writer preset", "Could not delete the preset.");
    presets = (await response.json()).presets;
    fill("");
    say("Writer preset", "Deleted.");
  });
  remove.serialize = false;
  fetchPresets().then((data) => { presets = data; fill(""); });
  const size = node.computeSize?.();
  if (size && (node.size?.[1] || 0) < size[1]) node.setSize?.([node.size[0], size[1]]);
  node.setDirtyCanvas?.(true, true);
  return true;
}

// the quant setting converts a safetensors model on load; a GGUF file is its own quant, so the setting shows only for safetensors
const sizes = new WeakMap();
function followModel(node) {
  const quant = widget(node, "llm_quantization");
  if (!quant) return;
  if (!sizes.has(quant)) sizes.set(quant, quant.computeSize);
  const hidden = !String(widget(node, "writer_llm")?.value || "").startsWith("[safetensors]");
  quant.hidden = hidden;
  if (hidden) quant.computeSize = () => [0, -4];
  else if (sizes.get(quant)) quant.computeSize = sizes.get(quant);
  else delete quant.computeSize;
  node.setSize?.([node.size[0], node.computeSize()[1]]);
  node.setDirtyCanvas?.(true, true);
}

// a model from any Hugging Face repo: a GGUF repo offers its quant files to pick from, a safetensors repo is added whole.
// It is saved for this ComfyUI only (models/SamuraiForge/writer_models.json) and downloads on first use like the listed models.
async function addHuggingFaceModel(node) {
  const repo = window.prompt("Hugging Face repo (owner/name or its huggingface.co link)");
  if (!repo?.trim()) return;
  const notify = (detail) => app.extensionManager?.toast?.add({ severity: "info", summary: "Writer model", detail, life: 5000 });
  const listed = await api.fetchApi(`/samuraiforge/writer_models/repo?repo=${encodeURIComponent(repo.trim())}`);
  const files = await listed.json();
  if (!listed.ok) return notify(files.error || "Could not read that repo.");
  let file = "", mmproj = "";
  if (files.quants.length) {
    const lines = files.quants.map((name, index) => `${index + 1}. ${name}`).join("\n");
    const chosen = Number(window.prompt(`Which file? Q4_K_M is the usual pick, Q8_0 the best quality.\n\n${lines}`, String(Math.max(1, files.quants.findIndex((name) => /q4_k_m/i.test(name)) + 1))));
    file = files.quants[chosen - 1];
    if (!file) return;
    mmproj = files.mmproj.find((name) => /q8/i.test(name)) || files.mmproj[0] || "";
  } else if (!files.safetensors) {
    return notify("That repo has neither GGUF files nor a safetensors model.");
  }
  const added = await api.fetchApi("/samuraiforge/writer_models/add", { method: "POST", body: JSON.stringify({ repo: files.repo, file, mmproj }) });
  const answer = await added.json();
  if (!added.ok) return notify(answer.error || "Could not add the model.");
  const target = widget(node, "writer_llm");
  target.options.values = answer.options;
  setValue(node, "writer_llm", answer.option);
  notify(`Added ${answer.option}. It downloads the first time it writes.`);
}

app.registerExtension({
  name: "Samurai Forge.WriterPresets",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!NODES.includes(nodeData.name)) return;
    const created = nodeType.prototype.onNodeCreated;
    // a loaded workflow sets the model without its callback
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      followModel(this);
      return result;
    };
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      const model = widget(this, "writer_llm");
      if (model) {
        const callback = model.callback;
        model.callback = (...args) => { const answer = callback?.apply(model, args); followModel(this); return answer; };
        const add = this.addWidget("button", "Add Hugging Face model…", null, () => addHuggingFaceModel(this));
        add.serialize = false;
        requestAnimationFrame(() => followModel(this));
      }
      // the text panel is built a moment after the node
      let tries = 0;
      const timer = setInterval(() => { if (addChooser(this) || ++tries > 60) clearInterval(timer); }, 250);
      return result;
    };
  },
});

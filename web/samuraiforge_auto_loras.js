// The auto-LoRA list as the writer nodes see it: a compact version of the sidebar tab, one card per LoRA.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODES = ["SAMURAI_V2_IMAGE_PROMPT_WRITER", "SAMURAI_V2_H3_PROMPT_WRITER"];
const URL = "/samuraiforge/v2/auto-loras";
const REMEMBER = "samuraiforge.autoLoraFamily";
const FIELD = "width:100%;box-sizing:border-box;background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:4px;padding:4px 6px;font:12px system-ui,sans-serif";
const BUTTON = "padding:3px 9px;font:11px system-ui,sans-serif;cursor:pointer;border-radius:5px;border:1px solid #4b6b84;background:#23384a;color:#cfe8fb";

const element = (tag, props = {}, css = "") => Object.assign(document.createElement(tag), props, css ? { style: css } : {});

function card(entry, save, flip, remove) {
  const box = element("div", {}, "display:flex;flex-direction:column;gap:5px;padding:8px;border:1px solid #46545f;border-radius:8px;background:#0003");
  box.style.borderColor = entry.enabled ? "#3f9f6a" : "#46545f";
  const head = element("div", {}, "display:flex;gap:7px;align-items:center");
  const toggle = element("input", { type: "checkbox", checked: entry.enabled === true, title: "Offer this LoRA to the writer" });
  toggle.addEventListener("change", () => flip(entry, toggle.checked));
  head.append(toggle, element("div", { textContent: entry.name, title: entry.file }, "flex:1 1 auto;min-width:0;font:600 12px system-ui,sans-serif;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"));
  box.append(head);
  if (!entry.does && !entry.when) box.append(element("div", { textContent: entry.file }, "font:10px monospace;opacity:.5;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"));
  if (entry.does) box.append(element("div", { textContent: entry.does }, "font:11px system-ui,sans-serif;line-height:1.35;opacity:.85;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical"));

  const edit = element("button", { type: "button", textContent: "Edit" }, BUTTON);
  const del = element("button", { type: "button", textContent: "✕", title: "Delete this entry" }, BUTTON);
  const foot = element("div", {}, "display:flex;gap:5px;justify-content:flex-end;align-items:center");
  const where = element("div", { textContent: entry.folder || entry.file, title: entry.file }, "flex:1 1 auto;min-width:0;font:9px monospace;opacity:.45;overflow:hidden;text-overflow:ellipsis;white-space:nowrap");
  foot.append(where, edit, del);
  box.append(foot);

  edit.addEventListener("click", () => box.replaceChildren(form(entry, save, () => box.replaceWith(card(entry, save, flip, remove)))));
  del.addEventListener("click", () => remove(entry));
  return box;
}

function form(entry, save, cancel) {
  const box = element("div", {}, "display:flex;flex-direction:column;gap:5px;padding:8px;border:1px solid #46545f;border-radius:8px;background:#0003");
  box.append(element("div", { textContent: entry.name, title: entry.file }, "font:600 12px system-ui,sans-serif"));
  const does = element("textarea", { value: entry.does || "", rows: 2, placeholder: "what it does to the picture" }, `${FIELD};resize:vertical`);
  const triggers = element("input", { value: entry.triggers || "", placeholder: "words it reacts to" }, FIELD);
  const source = element("select", {}, FIELD);
  for (const [value, label] of [["own words", "words above"], ["own words and metadata", "words above + LoRA metadata"], ["metadata only", "LoRA metadata only"], ["none", "no trigger words"]]) source.append(new Option(label, value));
  source.value = entry.triggers_source || "own words";
  const when = element("textarea", { value: entry.when || "", rows: 2, placeholder: "when it fits" }, `${FIELD};resize:vertical`);
  const numbers = element("div", {}, "display:flex;gap:8px;align-items:center");
  const strength = element("input", { type: "number", step: "0.05", min: "-2", max: "2", value: entry.strength ?? 1 }, `${FIELD};width:70px`);
  const clip = element("input", { type: "number", step: "0.05", min: "-2", max: "2", value: entry.clip ?? entry.strength ?? 1 }, `${FIELD};width:70px`);
  numbers.append(element("span", { textContent: "strength" }, "font:10px system-ui,sans-serif;opacity:.7"), strength,
                 element("span", { textContent: "clip" }, "font:10px system-ui,sans-serif;opacity:.7"), clip);
  const bar = element("div", {}, "display:flex;gap:5px;justify-content:flex-end");
  const saveButton = element("button", { type: "button", textContent: "Save" }, BUTTON);
  const cancelButton = element("button", { type: "button", textContent: "Cancel" }, BUTTON);
  saveButton.addEventListener("click", () => save({ file: entry.file, does: does.value, triggers: triggers.value, triggers_source: source.value,
                                                    when: when.value, strength: Number(strength.value), clip: Number(clip.value), enabled: entry.enabled === true }));
  cancelButton.addEventListener("click", cancel);
  bar.append(cancelButton, saveButton);
  box.append(does, triggers, source, when, numbers, bar);
  return box;
}

function editor() {
  const backdrop = element("div", {}, "position:fixed;inset:0;z-index:10001;background:#0009;display:flex;align-items:center;justify-content:center");
  const shell = element("div", {}, "width:min(900px,95vw);height:min(820px,92vh);display:flex;flex-direction:column;gap:8px;padding:12px;box-sizing:border-box;background:var(--comfy-menu-bg,#222);border:1px solid #555;border-radius:8px");
  const close = element("button", { type: "button", textContent: "Close" }, BUTTON);
  const family = element("select", {}, `${FIELD};max-width:240px`);
  const add = element("button", { type: "button", textContent: "+ Add LoRAs" }, BUTTON);
  const note = element("div", { textContent: "Offered to the writer only while the node's 'auto LoRAs' switch is on. They are added on top of the stack, never instead of it." }, "font:11px system-ui,sans-serif;opacity:.7");
  const head = element("div", {}, "display:flex;gap:8px;align-items:center;flex-wrap:wrap");
  head.append(close, family, add, note);
  const picker = element("div", {}, "display:none;flex-direction:column;gap:4px;border:1px solid #46545f;border-radius:8px;padding:8px;max-height:200px;overflow:auto;background:#0004");
  const body = element("div", {}, "flex:1;min-height:0;overflow:auto;display:grid;gap:8px;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));align-content:start");
  const status = element("div", {}, "font:11px system-ui,sans-serif;color:#f0b6a0");
  shell.append(head, picker, status, body);
  backdrop.append(shell);
  let data = { families: {}, entries: [], available: [] };
  let current = localStorage.getItem(REMEMBER) || "krea2";
  const picked = new Set();

  const cleanup = () => backdrop.remove();
  const say = (error) => { status.textContent = error.message || error; };
  const save = async (entry, fresh = false) => {
    const response = await api.fetchApi(URL, { method: "POST", body: JSON.stringify({ ...entry, family: current, fresh }) });
    if (!response.ok) return say((await response.json().catch(() => ({}))).error || "could not save");
    status.textContent = "";
    await refresh();
  };
  const flip = async (entry, enabled) => {
    const response = await api.fetchApi(`${URL}/bulk`, { method: "POST", body: JSON.stringify({ files: [entry.file], action: enabled ? "enable" : "disable" }) });
    if (!response.ok) return say("could not switch it");
    await refresh();
  };
  const remove = async (entry) => {
    if (!confirm(`Delete the entry for ${entry.name}? The LoRA file stays.`)) return;
    const response = await api.fetchApi(`${URL}/bulk`, { method: "POST", body: JSON.stringify({ files: [entry.file], action: "delete" }) });
    if (!response.ok) return say("could not delete it");
    await refresh();
  };

  function paintPicker() {
    picker.replaceChildren();
    if (!data.available.length) {
      picker.append(element("div", { textContent: "Every LoRA in this family already has an entry." }, "font:11px system-ui,sans-serif;opacity:.6"));
      return;
    }
    const bar = element("div", {}, "display:flex;gap:6px;align-items:center");
    const take = element("button", { type: "button", textContent: "Add selected" }, BUTTON);
    take.addEventListener("click", addPicked);
    bar.append(take);
    picker.append(bar);
    for (const item of data.available) {
      const label = element("label", {}, "display:flex;gap:6px;align-items:center;font:11px system-ui,sans-serif;padding:2px");
      const box = element("input", { type: "checkbox", checked: picked.has(item.file) });
      box.addEventListener("change", () => { if (box.checked) picked.add(item.file); else picked.delete(item.file); });
      label.append(box, element("span", { textContent: item.name, title: item.file }, "flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"),
                   element("span", { textContent: item.folder }, "font:9px monospace;opacity:.45"));
      picker.append(label);
    }
  }

  async function addPicked() {
    if (!picked.size) return;
    const files = [...picked];
    picked.clear();
    for (const file of files) await save({ file, enabled: true, strength: 1, clip: 1 }, true);
    picker.style.display = "none";
  }

  add.addEventListener("click", () => {
    const showing = picker.style.display !== "none";
    picker.style.display = showing ? "none" : "flex";
    picked.clear();
    if (!showing) paintPicker();
  });

  async function refresh() {
    const response = await api.fetchApi(`${URL}?family=${encodeURIComponent(current)}`);
    data = response.ok ? await response.json() : { families: {}, entries: [], available: [] };
    if (!family.options.length) for (const [key, label] of Object.entries(data.families || {})) family.append(new Option(label, key));
    family.value = current;
    body.replaceChildren();
    if (!data.entries.length) body.append(element("div", { textContent: "No LoRAs for this family yet." }, "font:12px system-ui,sans-serif;opacity:.6;grid-column:1/-1"));
    for (const entry of data.entries) body.append(card(entry, save, flip, remove));
    paintPicker();
  }

  family.addEventListener("change", () => { current = family.value; localStorage.setItem(REMEMBER, current); refresh(); });
  close.addEventListener("click", cleanup);
  backdrop.addEventListener("pointerdown", (event) => event.stopPropagation());
  backdrop.addEventListener("click", (event) => { if (event.target === backdrop) cleanup(); });
  document.body.append(backdrop);
  refresh().catch(say);
}

app.registerExtension({
  name: "Samurai Forge.AutoLoras",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!NODES.includes(nodeData.name)) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      this.addWidget("button", "Auto LoRAs…", null, () => editor());
      return result;
    };
  },
});

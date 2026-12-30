import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { fitPictures } from "./samuraiforge_edit_mode_ui.js";

// Krea Edit Settings presets: one pick sets the edit LoRA, positions and boosts here, the edit job on Load Image Model and the mask of each picture on Image References.
export const ROUTE = "/samuraiforge/v2/krea-edit-presets";
const FIELDS = ["grounding_px", "crop_to_mask", "fit_mode", "edit_lora", "position_a", "position_b", "ref_boost_a", "ref_boost_b", "mask_boost_a", "mask_boost_b"];
const PICK = "Pick a preset…";

const widget = (node, name) => node?.widgets?.find((entry) => entry.name === name);

function set(node, name, value) {
  const target = widget(node, name);
  if (!target || value === undefined) return;
  target.value = value;
  target.callback?.(value);
}

const modelOf = (node) => (node.graph?._nodes || []).find((entry) => entry.type === "SAMURAI_V2_IMAGE_MODEL");
const boards = (node) => (node.graph?._nodes || []).filter((entry) => entry.type === "SAMURAI_V2_IMAGE_REFERENCES");

function pictures(board) {
  try { return JSON.parse(widget(board, "items")?.value || "[]"); } catch { return []; }
}

export function applyEditPreset(node, preset) {
  for (const name of FIELDS) set(node, name, preset.settings?.[name]);
  // the job decides how many pictures are used at all: "in-place" drops the second person
  const model = modelOf(node);
  if (model && preset.jobs?.length) {
    set(model, "edit_model", true);
    if (!preset.jobs.includes(widget(model, "edit_mode")?.value)) set(model, "edit_mode", preset.jobs[0]);
    fitPictures(node.graph, widget(model, "edit_mode")?.value, "krea2");
  }
  const focus = preset.focus || [];
  for (const board of boards(node)) {
    let count = 0;
    const items = pictures(board).map((item) => {
      if (item.kind !== "image" || item.enabled === false) return item;
      const words = focus[count++] || "";
      return { ...item, focus: words, focus_own: false, focus_crop: false, focus_background: "keep", mask_mode: words ? "mask only" : "no mask" };
    });
    set(board, "items", JSON.stringify(items));
    set(board, "mask_mode", focus.some(Boolean) ? "mask only" : "no mask");
    // the board redraws the way it does when a workflow is loaded
    board.onConfigure?.(board.serialize());
  }
  node.setDirtyCanvas?.(true, true);
}

function masked(node) {
  const board = boards(node)[0];
  if (!board) return [];
  const whole = widget(board, "mask_mode")?.value;
  return pictures(board).filter((item) => item.kind === "image" && item.enabled !== false).slice(0, 2)
    .map((item) => (whole === "no mask" || item.mask_mode === "no mask" ? "" : item.focus || ""));
}

function addPicker(node) {
  let presets = {};
  const labelOf = (key) => `${presets[key].user ? "★ " : ""}${presets[key].label}`;
  const keyOf = (label) => Object.keys(presets).find((key) => labelOf(key) === label);
  const say = (detail) => app.extensionManager?.toast?.add({ severity: "info", summary: "Edit preset", detail, life: 7000 });
  const pick = node.addWidget("combo", "preset", PICK, (label) => {
    const key = keyOf(label);
    if (!key) return;
    applyEditPreset(node, presets[key]);
    say(presets[key].source);
  }, { values: [PICK], tooltip: "Sets everything above, the edit job, and which part of each picture is masked on References. Every value can still be changed after." });
  const show = (next, key) => {
    presets = next;
    pick.options.values = [PICK, ...Object.keys(presets).map(labelOf)];
    pick.value = key ? labelOf(key) : PICK;
    node.setDirtyCanvas?.(true, true);
  };
  const save = node.addWidget("button", "Save as preset…", null, async () => {
    const mine = presets[keyOf(pick.value)];
    const name = window.prompt("Name for this edit preset", mine?.user ? mine.label : "");
    if (!name?.trim()) return;
    const settings = Object.fromEntries(FIELDS.filter((field) => widget(node, field)).map((field) => [field, widget(node, field).value]));
    const response = await api.fetchApi(ROUTE, { method: "POST", body: JSON.stringify({ name: name.trim(), settings, focus: masked(node), job: widget(modelOf(node), "edit_mode")?.value || "" }) });
    const answer = await response.json();
    if (!response.ok) return say(answer.error || "Could not save the preset.");
    show(answer.presets, answer.key);
    say(`Saved "${name.trim()}".`);
  });
  const remove = node.addWidget("button", "Delete preset", null, async () => {
    const key = keyOf(pick.value);
    if (!presets[key]?.user) return say("Pick one of your own presets (★) first.");
    const response = await api.fetchApi(`${ROUTE}?key=${encodeURIComponent(key)}`, { method: "DELETE" });
    if (response.ok) show((await response.json()).presets);
  });
  for (const entry of [pick, save, remove]) entry.serialize = false;
  api.fetchApi(ROUTE).then((response) => (response.ok ? response.json() : {})).then((found) => show(found));
}

app.registerExtension({
  name: "Samurai Forge.KreaEditPresets",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== "SAMURAI_V2_KREA_EDIT_PREPARE") return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      addPicker(this);
      return result;
    };
    // a workflow saved before the picker holds a shorter node
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      const height = this.computeSize?.()[1] || 0;
      if (this.size[1] < height) this.setSize([this.size[0], height]);
      return result;
    };
  },
});

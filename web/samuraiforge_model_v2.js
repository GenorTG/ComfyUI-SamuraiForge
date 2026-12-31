import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODE = "SAMURAI_V2_IMAGE_MODEL";
const AUTO = "auto";
// Same Character says what its avatar is
export const AVATAR_CHANGED = "samuraiforge-avatar-changed";
const FOLDERS = { anima: "Anima/", krea2: "Krea 2/", moss_image: "MOSS Image/", minimax_image: "MiniMax H3 Image/" };
const FAMILY_ORDER = ["krea2", "moss_image", "anima", "minimax_image"];

const CSS = `
.pfmodel-row{display:flex;flex-wrap:wrap;gap:4px;align-items:center;width:100%;min-width:0;box-sizing:border-box;padding:0 2px}
.pfmodel-select{flex:1 1 0;min-width:0;box-sizing:border-box;background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:4px;padding:3px 4px;font:12px system-ui,sans-serif}
.pfmodel-edit{flex:1 1 100%;order:9;display:flex;gap:6px;align-items:center;min-width:0;font:12px system-ui,sans-serif}
.pfmodel-edit[hidden]{display:none}
.pfmodel-edit select{flex:1 1 0;width:auto}
.pfmodel-edit span:last-of-type{color:#9fc7e4}
.pfmodel-edit .pfmodel-bad{color:#ffb870!important}
.pfmodel-info{flex:0 0 auto;cursor:pointer;width:21px;height:21px;border-radius:50%;border:1px solid #4b5c69;background:#22303c;color:#bfe0f7;font-style:italic;font-weight:700;line-height:1;padding:0}
.pfmodel-info:disabled{opacity:.4;cursor:default}
.pfmodel-overlay{position:fixed;inset:0;z-index:10003;display:flex;align-items:center;justify-content:center;padding:8px;box-sizing:border-box;background:#000a}
.pfmodel-window{width:560px;height:520px;max-width:100%;max-height:100%;display:flex;flex-direction:column;box-sizing:border-box;padding:12px;background:#141a20;border:1px solid #4a5b69;border-radius:8px;box-shadow:0 18px 50px #000b;color:#e7eef5;font:12px system-ui,sans-serif}
.pfmodel-head{display:flex;gap:8px;align-items:flex-start;flex:0 0 auto}
.pfmodel-title{flex:1;min-width:0;font-size:14px;font-weight:700;overflow-wrap:anywhere}
.pfmodel-tabs{display:flex;gap:4px;margin-top:8px;border-bottom:1px solid #2b3742;padding-bottom:6px;flex:0 0 auto}
.pfmodel-tab{cursor:pointer;padding:3px 10px;border-radius:4px;border:1px solid #46545f;background:#202933;color:#dbe8f1}
.pfmodel-tab.pfmodel-active{background:#2e5f86;border-color:#4a86b8;color:#fff}
.pfmodel-body{flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;padding:8px 2px 0}
.pfmodel-body dl{display:grid;grid-template-columns:120px 1fr;gap:6px 10px;margin:0}
.pfmodel-body dt{opacity:.65}
.pfmodel-body dd{margin:0;overflow-wrap:anywhere}
.pfmodel-body a{color:#6cb6f5}
.pfmodel-body img{max-width:100%;max-height:300px;object-fit:contain;background:#0c1115;border-radius:5px}
.pfmodel-text{white-space:pre-wrap;overflow-wrap:anywhere}
.pfmodel-hint{opacity:.65;font-style:italic}
.pfmodel-words{display:flex;flex-wrap:wrap;gap:5px}
.pfmodel-word{padding:1px 8px;border-radius:4px;background:#26343f;color:#dfe9f2}
.pfmodel-shots{display:flex;flex-direction:column;gap:7px}
`;

function el(tag, props = {}) {
  return Object.assign(document.createElement(tag), props);
}
function button(label, action, title) {
  const control = el("button", { type: "button", textContent: label, title: title || label });
  control.className = "pfmodel-tab";
  control.addEventListener("click", action);
  return control;
}
function style() {
  if (document.getElementById("pfmodel-css")) return;
  document.head.append(el("style", { id: "pfmodel-css", textContent: CSS }));
}
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);

let catalog;
// which files the pack detects as each family; asked once, and again after a failure
const detectedFamilies = () => catalog ||= api.fetchApi("/samuraiforge/catalog")
  .then((response) => { if (!response.ok) throw new Error(); return response.json(); })
  .then((data) => new Map(data.models.map((entry) => [entry.value, entry.family])))
  .catch(() => { catalog = undefined; return null; });

function change(node, action) {
  node.graph?.beforeChange();
  try { action(); } finally { node.graph?.afterChange(); }
  node.setDirtyCanvas?.(true, true);
}

// the family the pack detects for a file; its own folder when that is not known
const familyOf = (value, families) => {
  const name = String(value || "").replace(/^\[[a-z]+\]\s+/i, "");
  return families?.get(value) || Object.keys(FOLDERS).find((key) => name.startsWith(FOLDERS[key])) || "";
};
const nameOf = (value) => String(value || "").replace(/^\[[a-z]+\]\s+/i, "");
const stem = (path) => String(path || "").replace(/\\/g, "/").replace(/\.[^./]+$/, "").toLowerCase();

/* ---------------------------------------------------------------- info window */

function htmlText(html) {
  if (!html) return "";
  // a parsed document is inert: an <img onerror> in a model's description never runs
  const box = new DOMParser().parseFromString(html, "text/html").body;
  for (const br of box.querySelectorAll("br")) br.replaceWith("\n");
  for (const block of box.querySelectorAll("p,div,li,tr,h1,h2,h3,h4")) block.append("\n");
  return box.textContent.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}

// Small standalone window: pass a title and a loader returning the record, so a
// LoRA info button can reuse it without knowing anything about checkpoints.
function createInfoWindow() {
  let screen = null;
  const escape = (event) => {
    if (event.key !== "Escape") return;
    event.stopPropagation();
    close();
  };
  function close() {
    if (!screen) return;
    screen.remove();
    screen = null;
    document.removeEventListener("keydown", escape, true);
  }

  function row(list, label, value) {
    if (value == null || value === "" || (Array.isArray(value) && !value.length)) return;
    list.append(el("dt", { textContent: label }));
    const cell = el("dd");
    cell.append(...(Array.isArray(value) ? value : [value instanceof Node ? value : String(value)]));
    list.append(cell);
  }

  function chips(list, label, words) {
    if (!words?.length) return;
    const box = el("div");
    box.className = "pfmodel-words";
    for (const word of words) box.append(el("span", { textContent: word, className: "pfmodel-word" }));
    row(list, label, [box]);
  }

  const tabs = {
    info(body, data) {
      if (!data.entry) {
        body.append(el("div", { className: "pfmodel-hint", textContent: "LoRA Manager has no record for this file yet." }));
        return;
      }
      const list = el("dl");
      const description = htmlText(data.description);
      if (description) row(list, "Description", el("div", { className: "pfmodel-text", textContent: description }));
      const versionNotes = htmlText(data.metadata?.description || data.metadata?.model?.description);
      if (versionNotes && versionNotes !== description) row(list, "Version notes", el("div", { className: "pfmodel-text", textContent: versionNotes }));
      if (data.metadata?.creator?.username) row(list, "Author", data.metadata.creator.username);
      if (data.metadata?.modelId) {
        const link = el("a", { href: `https://civitai.com/models/${data.metadata.modelId}${data.metadata.id ? `?modelVersionId=${data.metadata.id}` : ""}`, target: "_blank", rel: "noopener", textContent: "Open on Civitai" });
        row(list, "Source", [link]);
      }
      const tags = data.metadata?.model?.tags || data.entry.tags;
      chips(list, "Tags", tags);
      chips(list, "Trained words", data.metadata?.trainedWords);
      row(list, "File", nameOf(data.value));
      row(list, "Folder", data.entry.folder || "(root)");
      row(list, "Base model", data.entry.base_model);
      if (data.entry.file_size) row(list, "File size", `${(data.entry.file_size / 1024 ** 2).toFixed(0)} MB`);
      row(list, "Hash (sha256)", data.entry.sha256);
      if (data.entry.notes) row(list, "Notes", el("div", { className: "pfmodel-text", textContent: data.entry.notes }));
      if (!list.children.length) row(list, "Details", "No stored metadata.");
      body.append(list);
    },
    examples(body, data) {
      const previews = [data.preview, ...(data.metadata?.images || []).map((image) => image.url)].filter(Boolean);
      if (!previews.length) {
        body.append(el("div", { className: "pfmodel-hint", textContent: "No stored preview images." }));
        return;
      }
      const list = el("div");
      list.className = "pfmodel-shots";
      previews.forEach((url, index) => {
        const link = el("a", { href: url, target: "_blank", rel: "noopener" });
        link.append(el("img", { src: url, loading: "lazy", alt: index ? `Example ${index}` : "Preview" }));
        list.append(link);
      });
      body.append(list);
    },
    settings(body, data) {
      const names = [["sampler", "Sampler"], ["steps", "Steps"], ["cfgScale", "CFG"], ["Shift", "Shift"]];
      const found = new Map();
      for (const image of data.metadata?.images || []) {
        for (const [key, label] of names) {
          const value = image?.meta?.[key];
          if (value == null || value === "") continue;
          const seen = found.get(key) || { label, values: new Map() };
          seen.values.set(String(value), (seen.values.get(String(value)) || 0) + 1);
          found.set(key, seen);
        }
      }
      const list = el("dl");
      for (const { label, values } of found.values()) {
        const parts = [...values].sort((a, b) => b[1] - a[1]).map(([value, count]) => `${value} ×${count}`);
        row(list, label, parts.join(" · "));
      }
      if (data.metadata?.usage_tips && data.metadata.usage_tips !== "{}") row(list, "Usage tips", el("div", { className: "pfmodel-text", textContent: data.metadata.usage_tips }));
      if (!list.children.length) body.append(el("div", { className: "pfmodel-hint", textContent: "No recommended sampler, steps, CFG or shift in the stored images." }));
      else body.append(list);
    },
  };

  function show({ title, value, load }) {
    close();
    const backdrop = el("div");
    backdrop.className = "pfmodel-overlay";
    const win = el("div");
    win.className = "pfmodel-window";
    const head = el("div");
    head.className = "pfmodel-head";
    const heading = el("div", { textContent: title, title });
    heading.className = "pfmodel-title";
    const closeButton = button("Close", close);
    head.append(heading, closeButton);
    const bar = el("div");
    bar.className = "pfmodel-tabs";
    const body = el("div");
    body.className = "pfmodel-body";
    win.append(head, bar, body);
    backdrop.append(win);
    document.body.append(backdrop);
    screen = backdrop;

    backdrop.addEventListener("pointerdown", (event) => event.stopPropagation());
    backdrop.addEventListener("click", (event) => { if (event.target === backdrop) close(); });
    document.addEventListener("keydown", escape, true);

    let pending;
    const data = () => pending || (pending = load().then((result) => ({ value, ...result })));

    const open = async (key, tab) => {
      for (const other of bar.children) other.classList.toggle("pfmodel-active", other === tab);
      body.replaceChildren(el("div", { className: "pfmodel-hint", textContent: "Loading…" }));
      let payload;
      try { payload = await data(); }
      catch (error) { payload = { error }; }
      body.replaceChildren();
      if (payload.error) {
        body.append(el("div", { className: "pfmodel-hint", textContent: errorText(payload.error) }));
        return;
      }
      tabs[key](body, payload);
    };

    for (const [key, label] of [["info", "Info"], ["examples", "Examples"], ["settings", "Settings"]]) {
      const tab = button(label, () => open(key, tab));
      bar.append(tab);
      if (key === "info") open(key, tab);
    }
  }

  return { show, close };
}

const errorText = (error) => error?.message || String(error || "Unavailable.");

let managerReady = false;
const infoWindow = createInfoWindow();

/* ------------------------------------------------------------ LoRA Manager */

async function findEntry(relative) {
  const base = stem(relative).split("/").pop();
  const response = await api.fetchApi(`/api/lm/checkpoints/list?search=${encodeURIComponent(base)}&search_filename=true&search_modelname=false&page_size=100`);
  if (!response.ok) return null;
  const data = await response.json();
  const wanted = stem(relative);
  return (data.items || []).find((item) => stem(`${item.folder ? `${item.folder}/` : ""}${item.file_name}`).endsWith(wanted)) || null;
}

async function loadInfo(value) {
  const entry = await findEntry(nameOf(value));
  if (!entry) return { entry: null, metadata: {}, description: "" };
  const query = `file_path=${encodeURIComponent(entry.file_path)}`;
  const [metadata, description] = await Promise.all([
    api.fetchApi(`/api/lm/checkpoints/metadata?${query}`),
    api.fetchApi(`/api/lm/checkpoints/model-description?${query}`),
  ]);
  return {
    entry,
    metadata: metadata.ok ? (await metadata.json()).metadata || {} : {},
    description: description.ok ? (await description.json()).description || "" : "",
    preview: entry.preview_url || "",
  };
}

api.fetchApi("/api/lm/checkpoints/folders").then((response) => {
  if (!response.ok) return;
  managerReady = true;
  app.graph?._nodes?.forEach((entry) => entry.samuraiforgeModelRefresh?.(true));
}).catch(() => {});

/* ------------------------------------------------------------------ node UI */

function reorder(node, rowWidget, afterWidget) {
  node.widgets.splice(node.widgets.indexOf(rowWidget), 1);
  node.widgets.splice(node.widgets.indexOf(afterWidget) + 1, 0, rowWidget);
}

// what each edit LoRA is for, by a part of its file name
const EDIT_LORAS = [
  [/moss_image_edit/i, "MOSS image edit: changes a picture and keeps the rest"],
  [/snapref/i, "SnapRef: the same character in a new picture"],
  [/armv5/i, "armV5: recolouring, needs moss_edit_format ai-toolkit"],
  [/animaedit/i, "AnimaEdit: changes a picture and keeps the rest"],
  [/AnimeEdit/i, "AnimeEdit: made for another node, does not work here"],
  [/fidelity/i, "Reference fidelity: keeps faces, clothes and colours, for every job"],
];
const editUse = (name) => EDIT_LORAS.find(([pattern]) => pattern.test(name))?.[1] || "";

/** The edit LoRA of a MOSS edit has its own row on the Load Image Model node: which one runs, and whether it is on this machine. */
function editRow(node) {
  const picked = widget(node, "edit_lora");
  if (!picked) return null;
  picked.hidden = true;
  picked.computeSize = () => [0, -4];
  const row = el("div", { className: "pfmodel-edit", hidden: true });
  const pick = el("select", { className: "pfmodel-select", title: "Leave it on auto: it takes the edit LoRA made for the job picked on Image Prompt, and downloads it when it is missing." });
  const state = el("span"), get = button("Download", download, "Download the edit LoRA now; a run does it by itself too");
  row.append(el("span", { textContent: "Edit LoRA" }), pick, state, get);
  let stock = null, busy = false, failed = "", family = "", job = "";

  async function ask(method) {
    const response = await api.fetchApi(method === "POST" ? "/samuraiforge/v2/edit-lora" : `/samuraiforge/v2/edit-lora?family=${family}&mode=${encodeURIComponent(job)}`,
      method === "POST" ? { method, body: JSON.stringify({ family, mode: job }) } : {});
    const answer = await response.json();
    if (!response.ok) throw new Error(answer.error);
    return answer;
  }
  async function download() {
    busy = true;
    failed = "";
    paint();
    try { stock = await ask("POST"); } catch (error) { failed = error.message || "The download failed."; }
    busy = false;
    paint();
  }
  function paint() {
    const chosen = widget(node, "family")?.value, now = chosen === AUTO ? familyOf(widget(node, "model")?.value) : chosen;
    const editing = ["moss_image", "minimax_image", "anima"].includes(now) && widget(node, "edit_model")?.value === true;
    // a photo on Same Character goes through the general edit LoRA of MOSS, and the row says so
    const character = now === "moss_image" && node.graph?._nodes?.find((entry) => entry.comfyClass === "SAMURAI_V2_IMAGE_CHARACTER");
    const photo = character && widget(character, "avatar")?.value === "photo" && ["same as the avatar", "photo"].includes(widget(character, "look")?.value);
    const mode = photo ? "in-place" : widget(node, "edit_mode")?.value || "off";
    if (now !== family || mode !== job) {
      family = now;
      job = mode;
      stock = null;
    }
    if (row.hidden === editing) {
      row.hidden = !editing;
      const needed = node.computeSize()[1];
      if (needed > node.size[1]) node.setSize([node.size[0], needed]);
    }
    if (!editing) return;
    if (!stock && !busy) {
      busy = true;
      const asked = family + job;
      ask("GET").then((answer) => { if (asked === family + job) stock = answer; }, () => { failed = "could not check the file"; }).finally(() => { busy = false; if (stock || asked !== family + job) paint(); });
    }
    const files = (picked.options.values || []).filter((value) => (value.startsWith(FOLDERS[family]) && (value.includes("/edit/") || /edit/i.test(value.split("/").pop()))) || value === picked.value);
    pick.replaceChildren(...[...new Set(["auto", "off", ...files])].map((value) => {
      const file = value === "auto" ? stock?.name : value === "off" ? "" : value, use = editUse(String(file || "").split("/").pop());
      return new Option(value === "auto" ? `auto${use ? ` → ${use}` : ""}` : `${value.split("/").pop()}${use ? ` · ${use.split(": ")[1]}` : ""}`, value);
    }));
    pick.value = picked.value;
    const working = job !== "off", missing = picked.value === "auto" && stock && !stock.present;
    const bad = !working || (picked.value === "off" && family === "moss_image") || failed;
    state.textContent = failed || (!working ? "not used: no edit job picked on Prompt" : picked.value === "off" ? (family === "moss_image" ? "off: edits need one" : "off") : missing ? (busy ? "downloading…" : "downloads on the first run") : picked.value === "auto" && !stock ? "checking…" : "on");
    state.className = bad ? "pfmodel-bad" : "";
    get.style.display = missing && !busy ? "" : "none";
  }
  pick.addEventListener("change", () => {
    change(node, () => { picked.value = pick.value; });
    picked.callback?.(picked.value);
    paint();
  });
  for (const name of ["edit_model", "edit_mode"]) {
    const target = widget(node, name), callback = target?.callback;
    if (target) target.callback = function () { const answer = callback?.apply(this, arguments); paint(); return answer; };
  }
  window.addEventListener(AVATAR_CHANGED, paint);
  return { row, paint, stop: () => window.removeEventListener(AVATAR_CHANGED, paint) };
}

function buildUI(node) {
  if (node.samuraiforgeModelBound) return;
  node.samuraiforgeModelBound = true;
  style();

  const family = widget(node, "family");
  const model = widget(node, "model");
  const second = widget(node, "second_model");
  if (!family || !model) return;
  if (!family.options.values.includes(AUTO)) family.options.values.unshift(AUTO);

  const registered = [...model.options.values];
  let all = null, detected = null;
  model.hidden = true;
  model.computeSize = () => [0, -4];

  const row = el("div");
  row.className = "pfmodel-row";
  const select = el("select", { ariaLabel: "Model file", title: "Model file" });
  select.className = "pfmodel-select";
  const info = el("button", { type: "button", textContent: "i", title: "Model information" });
  info.className = "pfmodel-info";
  const edit = editRow(node);
  row.append(select, info, ...(edit ? [edit.row] : []));
  const rowWidget = node.addDOMWidget("model_picker", "samuraiforge_v2", row, { serialize: false, getMinHeight: () => (edit && !edit.row.hidden ? 72 : 36), getMaxHeight: () => (edit && !edit.row.hidden ? 72 : 36) });
  rowWidget.serialize = false;
  reorder(node, rowWidget, model);

  function paint() {
    select.replaceChildren(...(model.options.values || []).map((value) => new Option(value, value)));
    select.value = model.value;
    info.style.display = managerReady ? "" : "none";
    info.disabled = !managerReady || !model.value || model.value.startsWith("(");
    edit?.paint();
  }

  function refresh(keepValue = false) {
    if (!all) return;
    const familyKey = family.value;
    if (second) {
      // the second-stage picker only makes sense for the Krea two stage refine
      const resolved = familyKey === AUTO ? familyOf(model.value, detected) : familyKey;
      const hidden = resolved !== "krea2";
      if (!second.pfSize) second.pfSize = second.computeSize;
      second.hidden = hidden;
      second.computeSize = hidden ? () => [0, -4] : second.pfSize;
      if (second.inputEl) second.inputEl.style.display = hidden ? "none" : "";
    }
    const scoped = familyKey === AUTO || !FOLDERS[familyKey] ? all : all.filter((value) => familyOf(value, detected) === familyKey);
    if (!keepValue && familyKey !== AUTO && scoped.length && !scoped.includes(model.value)) {
      model.value = scoped[0];
      model.callback?.(model.value);
      node.setDirtyCanvas?.(true, true);
    }
    model.options.values = scoped.includes(model.value) || !model.value ? scoped : [model.value, ...scoped];
    paint();
  }

  select.addEventListener("change", () => {
    if (!select.value) return;
    change(node, () => { model.value = select.value; });
    model.callback?.(model.value);
    paint();
  });

  info.addEventListener("click", () => {
    if (info.disabled) return;
    infoWindow.show({
      title: nameOf(model.value).split("/").pop(),
      value: model.value,
      load: () => loadInfo(model.value),
    });
  });

  const familyCallback = family.callback;
  family.callback = function () {
    const result = familyCallback?.apply(this, arguments);
    refresh();
    return result;
  };
  const modelCallback = model.callback;
  model.callback = function () {
    const result = modelCallback?.apply(this, arguments);
    paint();
    return result;
  };

  // "auto" is a frontend-only choice: the backend rejects it, so resolve it to
  // the selected model's family just before the prompt is built and restore it after
  let queuedAuto = false;
  family.beforeQueued = () => {
    queuedAuto = family.value === AUTO;
    if (queuedAuto) family.value = familyOf(model.value, detected) || FAMILY_ORDER[0];
  };
  family.afterQueued = () => {
    if (!queuedAuto) return;
    queuedAuto = false;
    family.value = AUTO;
    refresh(true);
    node.setDirtyCanvas?.(true, true);
  };

  const removed = node.onRemoved;
  node.onRemoved = function () {
    infoWindow.close();
    edit?.stop();
    return removed?.apply(this, arguments);
  };

  node.samuraiforgeModelRefresh = refresh;
  paint();
  const listed = api.fetchApi(`/object_info/${NODE}`).then(async (response) => {
    if (!response.ok) throw new Error();
    const data = await response.json();
    const spec = data?.[NODE]?.input?.required?.model;
    return (Array.isArray(spec?.[0]) ? spec[0] : spec?.[1]?.options) || registered;
  }).catch(() => registered);
  Promise.all([listed, detectedFamilies()]).then(([files, families]) => { all = files; detected = families; refresh(true); });
}

app.registerExtension({
  name: "Samurai Forge.V2ImageModel",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      buildUI(this);
      return result;
    };
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (info) {
      const result = configure?.apply(this, arguments);
      // the added picker row shifts positional widget values; named values
      // stay correct, so restore those after the base configure
      const named = info?.widgets_values_named;
      if (named && typeof named === "object") {
        for (const [name, value] of Object.entries(named)) {
          const target = this.widgets.find((entry) => entry.name === name);
          if (target) target.value = value;
        }
      }
      // saved before turbo existed: a leftover panel slot can sit where its values are read
      const turbo = widget(this, "turbo");
      if (turbo && (typeof turbo.value !== "boolean" || (named && !Object.hasOwn(named, "turbo")))) {
        turbo.value = false;
        widget(this, "turbo_lora").value = "(none)";
        widget(this, "turbo_strength").value = 1;
      }
      // the same for the edit LoRA, which came later
      const edit = widget(this, "edit_lora");
      if (edit && (!edit.value || typeof edit.value !== "string" || (named && !Object.hasOwn(named, "edit_lora")))) edit.value = "auto";
      this.samuraiforgeModelRefresh?.(true);
      return result;
    };
  },
});

/* ---------------------------------------------------------------- video model */

const VIDEO_NODE = "SAMURAI_V2_H3_MODEL";

export function videoModelChoices(files, families, family, current) {
  if (family === "all" || !families) return files;
  const matching = files.filter((file) => families.get(file) === family);
  if (!matching.length) return files;
  // the saved pick stays listed even when it was not recognised
  return !current || matching.includes(current) || !files.includes(current) ? matching : [current, ...matching];
}

app.registerExtension({
  name: "Samurai Forge.V2VideoModel",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== VIDEO_NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      const node = this;
      const family = widget(node, "family"), model = widget(node, "model_name");
      if (!family || !model) return result;
      let files = [...(model.options.values || [])];
      const refresh = async () => {
        const families = await detectedFamilies();
        // a workflow saved before family existed leaves an empty value in its place
        if (!family.options.values.includes(family.value)) family.value = "minimax_h3";
        model.options.values = videoModelChoices(files, families, family.value, model.value);
        node.setDirtyCanvas?.(true, true);
      };
      const callback = family.callback;
      family.callback = function () { const answer = callback?.apply(this, arguments); refresh(); return answer; };
      const combos = node.refreshComboInNode;
      node.refreshComboInNode = function (defs) {
        const answer = combos?.apply(this, arguments);
        const spec = defs?.[VIDEO_NODE]?.input?.required?.model_name;
        files = (Array.isArray(spec?.[0]) ? spec[0] : spec?.[1]?.options) || files;
        catalog = undefined;
        refresh();
        return answer;
      };
      node.samuraiforgeVideoModels = refresh;
      refresh();
      return result;
    };
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      const family = widget(this, "family");
      if (family && !family.options.values.includes(family.value)) family.value = "minimax_h3";
      this.samuraiforgeVideoModels?.();
      return result;
    };
  },
});

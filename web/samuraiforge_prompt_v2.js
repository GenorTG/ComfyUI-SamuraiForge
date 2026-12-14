import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { advancedEditor } from "./samuraiforge_idea_advanced.js";

const NODES = /^SAMURAI_V2_(IMAGE|H3)_PROMPT$/;
const SOURCES = [["raw", "Raw prompt"], ["idea", "Idea for writer"], ["advanced", "Idea Advanced"]];
// each source saves its own presets, holding only what that source reads
const SHARED_FIELDS = ["negative", "soundscape", "music"];
const POOLS = {
  raw: { title: "Saved raw prompts", fields: ["text", ...SHARED_FIELDS] },
  idea: { title: "Saved ideas", fields: ["text", ...SHARED_FIELDS] },
  advanced: { title: "Saved advanced ideas", fields: ["idea_advanced", ...SHARED_FIELDS] },
  action: { title: "Saved action setups", fields: ["generation", "action", "text", "subject_1", "subject_2", "subject_3", "camera", "shot", "angle", "notes", ...SHARED_FIELDS] },
};
const PRESETS = "/samuraiforge/v2/prompt-presets";
const GENERATIONS = [["image", "Image"], ["minimax", "Minimax H3"]];
const WIDTH = 520;
const MIN_HEIGHT = 300;
const CHROME = 82;
let catalog;

const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
function element(tag, props = {}) { return Object.assign(document.createElement(tag), props); }
function button(label, action) {
  const control = element("button", { textContent: label, type: "button" });
  control.addEventListener("click", action);
  return control;
}
function panel(node, name) {
  const frame = element("div");
  // the node is sized to the panel: it never scrolls inside itself
  frame.style.cssText = "width:100%;height:calc(100% - 12px);min-width:0;overflow:hidden;contain:layout paint";
  const content = element("div");
  content.style.cssText = "display:flex;flex-direction:column;gap:5px;padding:3px 14px 3px 3px;box-sizing:border-box;min-height:100%;color:var(--input-text);font:12px sans-serif";
  frame.append(content);
  frame.addEventListener("pointerdown", (event) => event.stopPropagation());
  frame.addEventListener("wheel", (event) => event.stopPropagation());

  node.addDOMWidget(name, "samuraiforge_v2", frame, { serialize: false, getMinHeight: () => Math.max(200, content.scrollHeight + 8) });
  return { frame, content };
}
// puts the graph as it is now into ComfyUI's draft, which is what a page reload restores
const remember = () => app.extensionManager?.workflow?.activeWorkflow?.changeTracker?.captureCanvasState?.();
function change(node, action) {
  node.graph?.beforeChange();
  try { action(); } finally { node.graph?.afterChange(); }
  node.setDirtyCanvas?.(true, true);
}
function modeRow(values, current, pick) {
  const row = element("div");
  row.style.cssText = "display:flex;gap:4px;flex-wrap:wrap";
  const controls = values.map(([value, title]) => {
    const control = button(title, () => pick(value));
    control.dataset.mode = value;
    row.append(control);
    return control;
  });
  return { row, paint: () => {
    for (const control of controls) {
      const selected = control.dataset.mode === current();
      control.style.cssText = `border:1px solid ${selected ? "#78c9ff" : "#65717c"};border-radius:5px;padding:4px 8px;background:${selected ? "#24445a" : "#252b31"};color:#eef5fa`;
      control.setAttribute("aria-pressed", String(selected));
    }
  } };
}
const FIELD = "width:100%;box-sizing:border-box;background:var(--comfy-input-bg,#0f1419);color:var(--input-text,#e7eef5);border:1px solid #3b4a56;border-radius:4px;padding:4px 6px;font:12px sans-serif";

function promptUI(node, fallback) {
  const source = widget(node, "source");
  const generation = widget(node, "generation");
  const action = widget(node, "action");
  const sizes = new Map();
  const hide = (item, hidden) => {
    if (!item) return;
    if (!sizes.has(item)) sizes.set(item, item.computeSize);
    item.hidden = hidden;
    if (hidden) item.computeSize = () => [0, -4];
    else if (sizes.get(item)) item.computeSize = sizes.get(item);
    else delete item.computeSize;
    if (item.inputEl) item.inputEl.style.display = hidden ? "none" : "";
  };
  const generationOf = () => generation?.value || fallback;
  const familyOf = () => generationOf() === "minimax" ? "minimax" : "image";
  const owned = ["source", "generation", "action", "text", "text_in", "negative", "notes",
    "subject_1", "subject_2", "subject_3", "camera", "soundscape", "music", "idea_advanced", "negative_goes_to",
    // drawn by this panel: the edit row and the per-picture boxes
    "shot", "angle"]
    .map((name) => widget(node, name)).filter(Boolean);

  const { content: root } = panel(node, "prompt_controls");
  const status = element("div");
  status.style.cssText = "color:#f0b6a0;overflow-wrap:anywhere";
  const saved = element("select", { ariaLabel: "Saved Samurai Forge presets" });
  saved.style.cssText = "flex:1;min-width:100px";
  const saveName = element("input", { type: "text", placeholder: "Preset name" });
  saveName.style.cssText = "flex:1;min-width:80px";
  const saveBar = element("div");
  saveBar.style.cssText = "display:flex;gap:4px;align-items:center;flex-wrap:wrap";
  const chosen = element("div");
  chosen.style.cssText = "display:flex;gap:5px;align-items:center;overflow-wrap:anywhere";
  const search = element("input", { type: "search", placeholder: "Search presets: name, description, gender" });
  search.style.cssText = FIELD;
  const tabs = element("div");
  tabs.style.cssText = "display:flex;gap:3px;flex-wrap:wrap";
  const rows = element("div");
  rows.style.cssText = "display:flex;flex-direction:column;gap:3px;max-height:200px;overflow:auto;padding-right:2px";
  let tab = "All";
  let presets = {};
  let pool = "";

  const section = (title) => {
    const label = element("div", { textContent: title });
    label.style.cssText = "font-size:11px;font-weight:600;letter-spacing:.03em;opacity:.7";
    return label;
  };
  const areas = new Map();
  const boxes = new Map();
  // every box starts at its saved or smallest height and shares any spare height; the one dragged last keeps its size while others can take the room
  function stretch() {
    const sized = node.properties?.samuraiforge_sized;
    for (const [name, area] of boxes) {
      // a growing box (the negative) keeps its own height; the prompt absorbs the spare room
      if (area.dataset.autoGrow) { area.style.flexGrow = "0"; continue; }
      area.style.flexGrow = name === sized ? "1" : "1000";
    }
  }
  function box({ name, value, placeholder, minHeight, onInput, autoGrow = false }) {
    const area = element("textarea", { placeholder, spellcheck: false });
    area.dataset.autoGrow = autoGrow ? "1" : "";
    area.style.cssText = `${FIELD};min-height:${minHeight}px;resize:${autoGrow ? "none" : "vertical"};line-height:1.35;flex:${autoGrow ? "0 0 auto" : "1000 1 auto"}`;
    area.value = value;
    const height = node.properties?.samuraiforge_heights?.[name];
    if (height) area.style.height = `${height}px`;
    function grow() {
      if (!autoGrow) return;
      // grows with the text up to a cap, then scrolls inside the box so the node keeps its size
      const cap = 120;
      area.style.overflowY = "hidden";
      area.style.height = "auto";
      const needed = Math.max(minHeight, area.scrollHeight + 2);
      area.style.height = `${Math.min(cap, needed)}px`;
      area.style.overflowY = needed > cap ? "auto" : "hidden";
      node.samuraiforgeRefit?.();
    }
    area.addEventListener("input", () => { onInput(area.value); grow(); });
    if (autoGrow) setTimeout(grow, 0);
    // a box dragged to a new height keeps it in the workflow; the pointer may be released outside the box
    area.addEventListener("pointerdown", () => {
      const stored = area.style.height;
      const start = area.offsetHeight;
      if (start) { area.style.height = `${start}px`; area.style.flexGrow = "0"; }
      window.addEventListener("pointerup", () => {
        const next = parseInt(area.style.height, 10);
        if (!next || next === start) { area.style.height = stored; stretch(); return; }
        change(node, () => {
          node.properties = { ...node.properties, samuraiforge_sized: name, samuraiforge_heights: { ...node.properties?.samuraiforge_heights, [name]: next } };
          const needed = node.computeSize?.()[1] || 0;
          if (needed > (node.size?.[1] || 0)) node.setSize?.([node.size[0], needed]);
        });
        stretch();
        remember();
      }, { once: true, capture: true });
    });
    boxes.set(name, area);
    stretch();
    return area;
  }
  function field(name, minHeight, placeholder, autoGrow = false) {
    const item = widget(node, name);
    const area = box({ name, value: item?.value || "", placeholder, minHeight, autoGrow, onInput: (value) => {
      if (!item) return;
      item.value = value;
      item.callback?.(value);
    } });
    areas.set(name, area);
    return area;
  }
  function line(name, placeholder) {
    const item = widget(node, name);
    const input = element("input", { type: "text", placeholder });
    input.style.cssText = FIELD;
    input.value = item?.value ?? "";
    input.addEventListener("input", () => {
      if (!item) return;
      item.value = input.value;
      item.callback?.(input.value);
    });
    areas.set(name, input);
    return input;
  }
  function syncAreas() {
    for (const [name, area] of areas) {
      const value = widget(node, name)?.value ?? "";
      if (area.value !== value) area.value = value;
      if (area.tagName !== "TEXTAREA") continue;
      const height = node.properties?.samuraiforge_heights?.[name];
      area.style.height = height ? `${height}px` : "";
    }
    stretch();
  }

  const pick = (label) => {
    if (!action) return;
    change(node, () => {
      action.value = label ? `${familyOf() === "minimax" ? "h3" : "image"}: ${label}` : "";
      action.callback?.(action.value);
    });
  };
  const generationModes = modeRow(GENERATIONS, generationOf, (value) => {
    if (!generation) return;
    generation.value = value;
    generation.callback?.(value);
    change(node, () => {});
    tab = "All";
    load();
    refresh();
  });
  const sourceModes = modeRow(SOURCES, () => source?.value || "raw", (value) => {
    if (!source) return;
    change(node, () => { source.value = value; source.callback?.(value); });
    refresh();
  });

  const familyEntries = () => catalog?.[familyOf()] || {};
  const matches = (query) => (label, entry) => query.every((word) => `${label} ${entry.category} ${entry.description} ${(entry.gender || []).join(" ")}`.toLowerCase().includes(word));
  const paintChosen = () => {
    chosen.replaceChildren(
      element("span", { textContent: action?.value ? `Picked: ${action.value}` : "Picked: none" }),
      button("Clear", () => { pick(""); refresh(); }),
    );
  };
  const paintTabs = () => {
    const categories = [...new Set(Object.values(familyEntries()).map((entry) => entry.category))].sort((a, b) => a.localeCompare(b));
    if (tab !== "All" && !categories.includes(tab)) tab = "All";
    const controls = ["All", ...categories].map((name) => {
      const control = button(name, () => { tab = name; paintTabs(); paintRows(); });
      control.style.cssText = `border:1px solid ${name === tab ? "#78c9ff" : "#48525b"};border-radius:9px;padding:2px 8px;background:${name === tab ? "#24445a" : "#20262c"};color:#dfeaf2`;
      control.setAttribute("aria-pressed", String(name === tab));
      return control;
    });
    tabs.replaceChildren(...controls);
  };
  const paintRows = () => {
    if (source?.value !== "action") { rows.replaceChildren(); return; }
    const query = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const entries = Object.entries(familyEntries())
      .filter(([label, entry]) => (tab === "All" || entry.category === tab) && matches(query)(label, entry));
    const none = button("(none) — preset free text", () => { pick(""); refresh(); });
    none.style.cssText = rowsStyle(!action?.value);
    const list = entries.map(([label, entry]) => {
      const row = button("", () => { pick(label); refresh(); });
      row.setAttribute("aria-label", label);
      row.style.cssText = rowsStyle(action?.value === `${familyOf() === "minimax" ? "h3" : "image"}: ${label}`);
      const title = element("div", { textContent: label });
      title.style.cssText = "font-weight:600;color:#eef5fa";
      const description = element("div", { textContent: entry.description });
      description.style.cssText = "opacity:.8;line-height:1.25";
      const meta = element("div", { textContent: [entry.nsfw ? "NSFW" : "", entry.category, ...(entry.gender || []), entry.aspect].filter(Boolean).join(" · ") });
      meta.style.cssText = `font-size:11px;opacity:.7${entry.nsfw ? ";color:#f0b6a0" : ""}`;
      row.append(title, description, meta);
      return row;
    });
    rows.replaceChildren(none, ...list);
  };
  function rowsStyle(selected) {
    return `display:flex;flex-direction:column;gap:2px;text-align:left;border:1px solid ${selected ? "#78c9ff" : "#333c44"};border-radius:5px;padding:4px 7px;background:${selected ? "#24445a" : "#1c2227"};color:#dce8ef`;
  }

  const promptHeading = section("Prompt");
  const promptArea = field("text", 60, "Describe the scene");
  // the negative starts as one line and grows with its text, so it never eats the prompt box
  const negativeArea = field("negative", 34, "What to keep out", true);

  // a workflow saved before this setting holds an empty value in its place
  const target = widget(node, "negative_goes_to");
  const targetValues = target?.options?.values || [];
  if (target && !targetValues.includes(target.value)) target.value = targetValues[0];
  const targetSelect = element("select", { ariaLabel: "Where the negative goes", title: target?.tooltip || "" });
  targetSelect.style.cssText = FIELD;
  for (const value of targetValues) targetSelect.append(new Option(`Negative goes to: ${value}`, value));
  targetSelect.value = target?.value || "";
  targetSelect.addEventListener("change", () => {
    if (!target) return;
    target.value = targetSelect.value;
    target.callback?.(target.value);
  });

  const actionBlock = element("div");
  actionBlock.append(search, tabs, rows, chosen);

  const subjectBlock = element("div");
  subjectBlock.style.cssText = "display:flex;flex-direction:column;gap:4px";
  const subjectRow = element("div");
  subjectRow.style.cssText = "display:flex;gap:4px;flex-wrap:wrap";
  const camera = widget(node, "camera");
  const cameraSelect = element("select", { ariaLabel: "Camera" });
  cameraSelect.style.cssText = FIELD;
  for (const value of camera?.options?.values || ["auto"]) cameraSelect.append(new Option(value, value));
  cameraSelect.value = camera?.value || "auto";
  cameraSelect.addEventListener("change", () => {
    if (!camera) return;
    camera.value = cameraSelect.value;
    camera.callback?.(camera.value);
  });
  for (const [index, name] of ["subject_1", "subject_2", "subject_3"].entries()) {
    const input = line(name, `Subject ${index + 1}`);
    input.style.flex = "1";
    input.style.minWidth = "0";
    subjectRow.append(input);
  }
  subjectBlock.append(section("Subjects & camera"), subjectRow, cameraSelect);

  // an idea takes a shot (how far) and an angle (from where): two separate choices, so they cannot contradict each other
  const framingBlock = element("div");
  framingBlock.style.cssText = "display:flex;flex-direction:column;gap:4px";
  const framingRow = element("div");
  framingRow.style.cssText = "display:flex;gap:4px";
  const framingSelects = ["shot", "angle"].map((name) => {
    const target = widget(node, name);
    const select = element("select", { ariaLabel: name });
    select.style.cssText = FIELD + ";flex:1;min-width:0";
    for (const value of target?.options?.values || ["auto"]) select.append(new Option(value === "auto" ? (name === "shot" ? "shot: auto (how far)" : "angle: auto (from where)") : value, value));
    select.addEventListener("change", () => {
      if (!target) return;
      target.value = select.value;
      target.callback?.(target.value);
    });
    return [target, select];
  });
  framingRow.append(...framingSelects.map(([, select]) => select));
  framingBlock.append(section("Framing"), framingRow);

  const notesBlock = element("div");
  notesBlock.append(section("Notes"), field("notes", 40, "Extra direction folded into the action brief"));

  const soundBlock = element("div");
  soundBlock.append(section("Soundscape"), field("soundscape", 40, "Room tone, dialogue, effects"), line("music", "Music direction, N/A for none"));

  const savedBlock = element("div");
  savedBlock.style.cssText = "display:flex;flex-direction:column;gap:4px";
  const savedHeading = section("Saved ideas");
  savedBlock.append(savedHeading, saveBar);

  const advanced = advancedEditor({
    read: () => widget(node, "idea_advanced")?.value || "",
    write: (value) => { const item = widget(node, "idea_advanced"); if (item) { item.value = value; item.callback?.(value); } },
    commit: (action) => { change(node, action); remember(); },
    video: () => generationOf() === "minimax",
    values: (name) => widget(node, name)?.options?.values || ["auto"],
    box,
    preview: async (value) => {
      const response = await api.fetchApi("/samuraiforge/v2/idea-advanced", { method: "POST", body: JSON.stringify({ advanced: value, video: generationOf() === "minimax", soundscape: widget(node, "soundscape")?.value || "", music: widget(node, "music")?.value || "" }) });
      const result = await response.json();
      return result.text || result.error || `Preview unavailable (${response.status})`;
    },
  });

  const fieldName = (key) => key === "text" ? "general_prompt" : key === "negative" ? "negative_prompt" : key;
  const refreshPresets = (selected = "") => {
    saved.replaceChildren(new Option(`${POOLS[pool].title} (${Object.keys(presets).length})`, ""), ...Object.keys(presets).sort((a, b) => a.localeCompare(b)).map((key) => new Option(key, key)));
    saved.value = selected && presets[selected] ? selected : "";
    saveName.value = saved.value;
  };
  const applyFields = (data) => {
    change(node, () => {
      for (const key of POOLS[pool].fields) {
        const item = widget(node, key);
        if (item && typeof data?.[fieldName(key)] === "string") { item.value = data[fieldName(key)]; item.callback?.(item.value); }
      }
    });
    refresh();
  };
  // fetches the pool of the current source; an answer for a pool left meanwhile is dropped
  const request = async (path, options) => {
    const wanted = pool;
    const response = await api.fetchApi(path, options);
    if (!response.ok) throw new Error(`Saved presets unavailable (${response.status})`);
    const result = await response.json();
    if (wanted !== pool) return false;
    presets = result;
    return true;
  };
  const guard = (action) => async () => { try { await action(); } catch (error) { status.textContent = error.message; } };
  const showPool = () => {
    const next = POOLS[source?.value] ? source.value : "raw";
    if (next === pool) return;
    pool = next;
    presets = {};
    savedHeading.textContent = POOLS[pool].title;
    status.textContent = "";
    refreshPresets();
    guard(async () => { if (await request(`${PRESETS}?pool=${pool}`)) refreshPresets(); })();
  };
  const storePreset = async (overwrite) => {
    const name = (overwrite ? (saved.value || saveName.value) : saveName.value).trim();
    if (!name) { status.textContent = "Enter a name to save."; return; }
    const data = Object.fromEntries([...POOLS[pool].fields.map((key) => [fieldName(key), widget(node, key)?.value ?? ""]), ["source", pool]]);
    if (await request(PRESETS, { method: "POST", body: JSON.stringify({ pool, name, data }) })) { refreshPresets(name); status.textContent = `Saved “${name}”.`; }
  };
  saved.onchange = () => { const name = saved.value; if (name) { applyFields(presets[name]); saveName.value = name; status.textContent = `Loaded “${name}”.`; } };
  saveBar.append(saved, saveName,
    button("Save", guard(() => storePreset(true))),
    button("Save as", guard(() => storePreset(false))),
    button("Delete", guard(async () => {
      const name = saved.value;
      if (!name) throw new Error("Choose a saved preset first.");
      if (await request(`${PRESETS}?pool=${pool}&name=${encodeURIComponent(name)}`, { method: "DELETE" })) { refreshPresets(); status.textContent = `Deleted “${name}”.`; }
    })),
  );

  search.oninput = paintRows;

  function paint() {
    generationModes.paint();
    sourceModes.paint();
    paintChosen();
    paintTabs();
    paintRows();
  }

  const visible = (block, show, shown = "") => { block.style.display = show ? shown : "none"; };
  const measurable = () => {
    const height = root.scrollHeight || root.offsetHeight || 0;
    return Number.isFinite(height) && height > 0 ? height + 8 : 0;
  };
  const estimate = () => {
    const audio = generationOf() === "minimax";
    const actionMode = source?.value === "action";
    return 340
      + (actionMode ? 330 : 0)
      + (source?.value === "advanced" ? 260 : 0)
      + (audio ? 100 : 0);
  };
  let targetHeight = MIN_HEIGHT;
  // `grow` is only true when the caller wants the node re-measured (mode/source change).
  // A plain refresh leaves whatever height the user dragged.
  const fit = () => {
    // the panel is never scrolled: the node is at least as tall as everything in it
    const current = node.size?.[1] || 0;
    const measured = measurable() || Math.max(120, estimate() - CHROME);
    targetHeight = Math.max(MIN_HEIGHT, measured + CHROME, current);
    const width = Math.max(node.size?.[0] || 0, WIDTH);
    if (node.size && Math.abs(node.size[0] - width) < 1 && Math.abs(node.size[1] - targetHeight) < 1) return;
    node.setSize?.([width, targetHeight]);
    node.setDirtyCanvas?.(true, true);
  };
  let lastShape = "";
  function refresh() {
    const actionMode = source?.value === "action";
    const advancedMode = source?.value === "advanced";
    const shape = `${source?.value || ""}|${generationOf()}`;
    const grow = shape !== lastShape;
    lastShape = shape;
    for (const item of owned) hide(item, true);
    // shot and angle are drawn in the framing row below, so their native widgets always stay hidden
    for (const name of ["shot", "angle"]) hide(widget(node, name), true);
    // "contents" keeps every box a direct part of the column, so spare height is shared between them
    visible(actionBlock, actionMode, "contents");
    visible(subjectBlock, actionMode, "contents");
    visible(framingBlock, source?.value === "idea", "contents");
    for (const [target, select] of framingSelects) if (target) select.value = target.value;
    visible(notesBlock, actionMode, "contents");
    visible(soundBlock, generationOf() === "minimax", "contents");
    visible(promptHeading, !advancedMode);
    visible(promptArea, !advancedMode);
    visible(advanced.element, advancedMode, "contents");
    if (advancedMode) advanced.render();
    showPool();
    promptHeading.textContent = actionMode ? "Additional intent" : "Prompt";
    promptArea.placeholder = actionMode ? "Extra intent appended to the action brief" : "Describe the scene";
    negativeArea.placeholder = actionMode ? "Constraints kept out of the brief" : "What to keep out";
    syncAreas();
    paint();
    fit(grow);
    node.setDirtyCanvas?.(true, true);
  }
  async function load() {
    if (catalog) return;
    try {
      const response = await api.fetchApi("/samuraiforge/v2/actions");
      if (!response.ok) throw new Error(`Preset list unavailable (${response.status})`);
      catalog = await response.json();
      status.textContent = "";
    } catch (error) { status.textContent = error.message; }
    paint();
  }

  const previousResize = node.onResize;
  node.onResize = function (size) {
    size[0] = Math.max(size[0], WIDTH);
    // dragging never makes the node smaller than its own content
    size[1] = Math.max(size[1], MIN_HEIGHT, (measurable() || 0) + CHROME);
    return previousResize?.apply(this, arguments);
  };

  root.append(generationModes.row, sourceModes.row, promptHeading, promptArea, advanced.element,
    section("Negative"), negativeArea, targetSelect, savedBlock, actionBlock, subjectBlock, framingBlock, notesBlock, soundBlock, status);
  for (const [item, callback] of [[source, refresh], [generation, refresh], [action, paint]]) {
    if (!item) continue;
    const original = item.callback;
    item.callback = function () { const result = original?.apply(this, arguments); callback(); return result; };
  }
  for (const item of owned) hide(item, true);
  refresh();
  requestAnimationFrame(fit);
  if (globalThis.ResizeObserver) {
    const observer = new ResizeObserver(() => fit());
    node.samuraiforgeRefit = fit;
    observer.observe(root);
    const removed = node.onRemoved;
    node.onRemoved = function () { observer.disconnect(); return removed?.apply(this, arguments); };
  }
  load();
  return refresh;
}

app.registerExtension({
  name: "Samurai Forge.V2Prompt",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!NODES.test(nodeData.name)) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      this.resizable = true;
      this.flags = this.flags || {};
      this.flags.resizable = true;
      if (!this.samuraiforgeV2Prompt) this.samuraiforgeV2Prompt = promptUI(this, nodeData.name.includes("_H3_") ? "minimax" : "image");
      return result;
    };
    const fallback = nodeData.name.includes("_H3_") ? "minimax" : "image";
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      // workflows saved before generation existed leave it empty: fall back to the node family, then repaint
      const node = this;
      requestAnimationFrame(() => {
        const generation = widget(node, "generation");
        if (generation && !generation.value) generation.value = fallback;
        node.samuraiforgeV2Prompt?.();
      });
      return result;
    };
  },
});

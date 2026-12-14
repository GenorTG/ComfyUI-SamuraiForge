import { app } from "../../scripts/app.js";
import { pasteNode, pasteWindow, readClipboard } from "./samuraiforge_paste.js";
import { api } from "../../scripts/api.js";
import { createLibrary, thumb, nsfwShown, setNsfwShown, BLUR } from "./samuraiforge_library.js";
import { PREFIX, ensureRole, upstreamNodes, parsePresets, capturePreset, applyPreset } from "./samuraiforge_v2_presets.js";

const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
function element(tag, props = {}) {
  // callers pass either props or a CSS text; a string is always style
  const node = document.createElement(tag);
  if (typeof props === "string") node.style.cssText = props;
  else Object.assign(node, props);
  return node;
}
function button(label, action) {
  const control = element("button", { textContent: label, type: "button" });
  control.addEventListener("click", action);
  return control;
}
const big = (control) => { control.style.cssText += ";padding:7px 14px;font:13px sans-serif;cursor:pointer;border-radius:6px"; return control; };
function viewUrl(file, extra = "") {
  const slash = file.lastIndexOf("/");
  const subfolder = slash < 0 ? "" : file.slice(0, slash);
  return api.apiURL(`/view?filename=${encodeURIComponent(file.slice(slash + 1))}&subfolder=${encodeURIComponent(subfolder)}&type=input${extra}`);
}
function panel(node, name, minHeight = 100) {
  const frame = element("div");
  frame.style.cssText = "position:relative;width:100%;height:100%;min-width:0;overflow:hidden;contain:layout paint";
  const content = element("div");
  content.style.cssText = "position:absolute;inset:0;overflow:auto;display:flex;flex-direction:column;gap:5px;color:var(--input-text);font:12px sans-serif";
  frame.append(content);
  frame.addEventListener("pointerdown", (event) => event.stopPropagation());
  frame.addEventListener("wheel", (event) => event.stopPropagation());
  node.addDOMWidget(name, "samuraiforge_v2", frame, { serialize: false, getMinHeight: () => minHeight });
  return content;
}
function change(node, action) {
  node.graph?.beforeChange();
  try { action(); } finally { node.graph?.afterChange(); }
  node.setDirtyCanvas?.(true, true);
}
// Sampling Settings gained refine_denoise/refine_steps after denoise; arrays saved before that are one value short there.
function migrateSampling(node) {
  const values = node.widgets_values;
  if (!Array.isArray(values) || values.length !== 11) return;
  values.splice(7, 0, 0.25, 4);
  node.widgets_values = values;
}
function download(value) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: "application/json" }));
  const link = element("a", { href: url, download: "samuraiforge-v2-presets.json" });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function presetsUI(node) {
  const root = panel(node, "preset_controls", 210);
  const select = element("select", { ariaLabel: "Saved presets" });
  const status = element("pre");
  status.style.cssText = "white-space:pre-wrap;margin:0";
  const store = widget(node, "presets");
  const name = widget(node, "preset_name");
  const include = () => !!widget(node, "include_text")?.value;
  const read = () => parsePresets(store.value);
  const refresh = () => {
    try {
      select.replaceChildren(...Object.keys(read().presets).map((key) => new Option(key, key)));
      select.value = name.value;
    } catch (error) { status.textContent = error.message; }
  };
  select.onchange = () => change(node, () => { name.value = select.value; });
  const run = (action) => async () => { try { await action(); } catch (error) { status.textContent = error.message; } };
  const save = (data) => { store.value = JSON.stringify(data); refresh(); };
  const bar = element("div");
  bar.style.cssText = "display:flex;gap:4px;flex-wrap:wrap";
  bar.append(
    button("Capture", run(() => {
      const key = name.value.trim();
      if (!key) throw new Error("Enter a preset_name first.");
      const data = read();
      change(node, () => { data.presets = { ...data.presets, [key]: capturePreset(upstreamNodes(node), include()) }; save(data); });
      status.textContent = `Captured ${data.presets[key].nodes.length} upstream V2 nodes as ${key}.`;
    })),
    button("Apply", run(() => {
      const preset = read().presets[name.value];
      if (!preset) throw new Error("Choose a saved preset.");
      status.textContent = applyPreset(node.graph, upstreamNodes(node), preset, include()).join("\n") || "No settings to apply.";
    })),
    button("Delete", run(() => { const data = read(); change(node, () => { delete data.presets[name.value]; save(data); }); status.textContent = "Preset deleted."; })),
    button("Export", run(() => download(read()))),
    button("Import", () => file.click()),
  );
  const file = element("input", { type: "file", accept: ".json,application/json", hidden: true });
  file.onchange = run(async () => {
    if (!file.files[0]) return;
    const data = parsePresets(await file.files[0].text());
    change(node, () => save({ schema_version: 2, presets: { ...read().presets, ...data.presets } }));
    status.textContent = "Imported presets (matching names replaced).";
    file.value = "";
  });
  const seeds = seedPanel(node);
  root.append(seeds.element, element("div", { textContent: "Workflow presets", style: "font-weight:600;opacity:.8" }), select, bar, file, status);
  refresh();
  return () => { refresh(); seeds.refresh(); };
}

// the seed widget of every node feeding this one, editable here; the after-generate mode is the node's own
export function seedRows(nodes) {
  const rows = [];
  for (const source of [...nodes].reverse()) {
    for (const entry of source.widgets || []) {
      if (!/(^|_)seed$/.test(entry.name) || entry.hidden || source.inputs?.some((input) => (input.name === entry.name || input.widget?.name === entry.name) && input.link != null)) continue;
      const mode = entry.linkedWidgets?.find((other) => other.options?.values?.includes?.("randomize"));
      rows.push({ node: source, widget: entry, mode, label: `${String(source.title || source.type).split(" · ").pop()}${entry.name === "seed" ? "" : ` · ${entry.name}`}` });
    }
  }
  return rows;
}

function seedPanel(node) {
  const box = element("div");
  box.style.cssText = "display:flex;flex-direction:column;gap:3px";
  const list = element("div");
  list.style.cssText = "display:flex;flex-direction:column;gap:3px";
  const used = element("div");
  used.style.cssText = "white-space:pre-line;opacity:.75;user-select:text";
  let shown = "", rows = [];
  const set = (row, name, value) => change(row.node, () => { const target = name === "mode" ? row.mode : row.widget; target.value = value; target.callback?.(value); });
  const all = (value) => () => { for (const row of rows) if (row.mode) set(row, "mode", value); refresh(); };
  const head = element("div");
  head.style.cssText = "display:flex;gap:4px;align-items:center";
  head.append(element("div", { textContent: "Seeds", style: "font-weight:600;opacity:.8;flex:1" }), button("Fix all", all("fixed")), button("Randomize all", all("randomize")));
  function refresh() {
    rows = seedRows(upstreamNodes(node));
    const shape = rows.map((row) => `${row.node.id}|${row.widget.name}|${row.label}|${!!row.mode}`).join(";");
    if (shape !== shown) {
      shown = shape;
      list.replaceChildren(...rows.map((row) => {
        const line = element("div");
        line.style.cssText = "display:flex;gap:4px;align-items:center";
        const name = element("span", { textContent: row.label, title: row.label });
        name.style.cssText = "flex:1 1 90px;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
        const input = element("input", { type: "text", inputMode: "numeric", ariaLabel: `${row.label} seed` });
        input.style.cssText = "flex:1 1 110px;min-width:0";
        input.addEventListener("change", () => {
          const value = Number(input.value.trim());
          if (/^\d+$/.test(input.value.trim())) set(row, "seed", Math.min(value, row.widget.options?.max ?? value));
          input.value = String(row.widget.value);
        });
        row.input = input;
        line.append(name, input);
        if (row.mode) {
          const mode = element("select", { ariaLabel: `${row.label} after generate` });
          for (const value of row.mode.options.values) mode.append(new Option(value, value));
          mode.addEventListener("change", () => set(row, "mode", mode.value));
          row.select = mode;
          line.append(mode);
        }
        row.line = line;
        return line;
      }));
      list.samuraiforgeRows = rows;
    } else rows.forEach((row, index) => Object.assign(row, { input: list.samuraiforgeRows[index].input, select: list.samuraiforgeRows[index].select }));
    // typing is not overwritten
    for (const row of rows) {
      if (row.input && row.input !== globalThis.document?.activeElement) row.input.value = String(row.widget.value);
      if (row.select) row.select.value = row.mode.value;
    }
    const last = node.samuraiforgeSeeds;
    used.textContent = last && Object.keys(last).length ? `Last run used:\n${Object.entries(last).map(([stage, seed]) => `${stage}: ${seed}`).join("\n")}` : "";
  }
  box.append(head, list, used);
  // values change after a queue and nodes come and go without telling this one
  const timer = setInterval(() => { if (node.graph) refresh(); }, 700);
  const removed = node.onRemoved;
  node.onRemoved = function () { clearInterval(timer); return removed?.apply(this, arguments); };
  refresh();
  return { element: box, refresh };
}

function promptLibraryUI(node) {
  const root = panel(node, "prompt_library_controls", 190);
  const select = element("select", { ariaLabel: "Saved prompt entries" });
  const name = widget(node, "entry_name");
  const text = widget(node, "text");
  const entries = widget(node, "entries");
  const status = element("div");
  const read = () => {
    const data = JSON.parse(entries.value);
    if (!data || typeof data !== "object" || Array.isArray(data) || Object.values(data).some((value) => typeof value !== "string")) throw new Error("Entries must be a JSON dictionary of prompt strings.");
    return data;
  };
  const refresh = () => {
    try {
      select.replaceChildren(new Option("Choose a saved prompt", ""), ...Object.keys(read()).map((key) => new Option(key, key)));
      select.value = name.value;
    } catch (error) { status.textContent = error.message; }
  };
  const run = (action) => () => { try { action(); } catch (error) { status.textContent = error.message; } };
  const load = run(() => {
    const data = read();
    const key = select.value || name.value;
    if (!Object.hasOwn(data, key)) throw new Error("Choose a saved prompt.");
    if (node.inputs?.some((input) => (input.name === "text" || input.widget?.name === "text") && input.link != null)) throw new Error("Text is connected; disconnect it to load a prompt.");
    change(node, () => { name.value = key; text.value = data[key]; text.callback?.(text.value); });
    status.textContent = `Loaded ${key}.`;
  });
  select.onchange = load;
  const bar = element("div");
  bar.style.cssText = "display:flex;gap:4px;flex-wrap:wrap";
  bar.append(button("Save", run(() => {
    const key = name.value.trim();
    if (!key) throw new Error("Enter an entry_name first.");
    const data = { ...read(), [key]: text.value };
    change(node, () => { entries.value = JSON.stringify(data); name.value = key; });
    refresh();
    status.textContent = `Saved ${key} in this workflow.`;
  })), button("Load", load), button("Delete", run(() => {
    const data = read();
    const key = select.value || name.value;
    change(node, () => { delete data[key]; entries.value = JSON.stringify(data); });
    refresh();
    status.textContent = `Deleted ${key}.`;
  })));
  root.append(select, bar, status);
  refresh();
  return refresh;
}

function imagePickerUI(node) {
  const root = panel(node, "reference_file_selector", 520);
  const filename = widget(node, "filename"), description = widget(node, "description");
  const preview = element("div"); preview.style.cssText = "display:flex;flex-direction:column;gap:6px;min-height:0;flex:1";
  const image = element("img", { alt: "Selected reference image" });
  image.style.cssText = "flex:1;min-height:340px;width:100%;object-fit:contain;background:#0d1013;border-radius:6px;cursor:pointer";
  const metadata = element("textarea", { readOnly: true });
  metadata.style.cssText = "flex:none;height:84px;resize:none;background:#20262b;color:#d9e2e8;border:1px solid #3e4951;border-radius:6px;padding:7px;font:12px sans-serif";
  preview.append(image, metadata);
  const status = element("div");
  const row = element("div"); row.style.cssText = "display:flex;gap:6px;flex-wrap:wrap;align-items:center";
  const choose = big(button("Choose / browse images…", () => openPicker()));
  const paste = big(button("Paste clipboard image", async () => {
    try { await uploadImage(await readClipboard(["image"])); }
    catch (error) { status.textContent = error.message; }
  }));
  const showNsfw = element("input", { type: "checkbox", checked: nsfwShown() });
  const nsfwLabel = element("label", { textContent: "Show NSFW", title: "NSFW images are blurred unless enabled" });
  nsfwLabel.prepend(showNsfw); nsfwLabel.style.cssText = "display:flex;align-items:center;gap:4px";
  const saveDescription = big(button("Save description", async () => {
    try {
      if (!filename.value || !description.value.trim()) throw new Error("Choose an image and enter its description first.");
      const reply = await api.fetchApi("/samuraiforge/image_description", { method: "POST", body: JSON.stringify({ name: filename.value, description: description.value }) });
      if (!reply.ok) throw new Error(`Save failed (${reply.status})`);
      status.textContent = "Description saved to the image library.";
    } catch (error) { status.textContent = error.message; }
  }));
  const analyze = big(button("Analyze / tag", async () => {
    try {
      if (!filename.value) throw new Error("Choose an image first.");
      const models = await (await api.fetchApi("/samuraiforge/library/models")).json();
      const model = models.models?.[0];
      if (!model) throw new Error("No vision model available for tagging.");
      const reply = await api.fetchApi("/samuraiforge/library/tag", { method: "POST", body: JSON.stringify({ model: model.id, names: [filename.value], retag: true }) });
      if (!reply.ok) throw new Error(`Analyze failed (${reply.status})`);
      status.textContent = "Analyzing in the background; details refresh shortly.";
      setTimeout(refresh, 4000);
    } catch (error) { status.textContent = error.message; }
  }));
  row.append(choose, paste, analyze, nsfwLabel, saveDescription);
  root.append(preview, row, status);
  let info = {};
  async function refresh() {
    if (!filename.value) { image.removeAttribute("src"); metadata.value = "Choose an image from the input library, upload one, or paste from clipboard."; return; }
    image.src = thumb(filename.value, 1024);
    try {
      const [infoResponse, descriptionResponse] = await Promise.all([
        api.fetchApi(`/samuraiforge/library/info?name=${encodeURIComponent(filename.value)}`),
        api.fetchApi(`/samuraiforge/image_description?name=${encodeURIComponent(filename.value)}`),
      ]);
      info = infoResponse.ok ? await infoResponse.json() : {};
      const note = descriptionResponse.ok ? (await descriptionResponse.json()).description : "";
      if (description && !description.value) description.inputEl && (description.inputEl.placeholder = note ? `Saved description: ${note}` : "Image description for prompt enhancement (optional)");
      metadata.value = [info.caption, info.tags?.length ? `Tags: ${info.tags.join(", ")}` : "", note ? `Description: ${note}` : "", info.nsfw ? "NSFW image" : ""].filter(Boolean).join("\n\n") || "No image analysis yet. Open Tools in the picker to tag images with the local vision model.";
      image.style.filter = info.nsfw && !nsfwShown() ? BLUR : "none";
    } catch (error) { metadata.value = `Image loaded. Library details unavailable: ${error.message}`; }
  }
  showNsfw.onchange = () => { setNsfwShown(showNsfw.checked); refresh(); };
  async function uploadImage(file) {
    const body = new FormData(); body.append("image", file); body.append("type", "input");
    const response = await api.fetchApi("/upload/image", { method: "POST", body });
    if (!response.ok) throw new Error(`Upload failed (${response.status})`);
    const saved = await response.json();
    change(node, () => { filename.value = `${saved.subfolder ? saved.subfolder + "/" : ""}${saved.name}`; filename.callback?.(filename.value); });
    status.textContent = ""; refresh();
  }
  function openPicker() {
    const backdrop = element("div");
    backdrop.style.cssText = "position:fixed;inset:0;z-index:10001;background:#0009;display:flex;align-items:center;justify-content:center";
    const card = element("div"); card.style.cssText = "width:min(1180px,95vw);height:min(800px,92vh);display:flex;flex-direction:column;padding:12px;box-sizing:border-box;background:var(--comfy-menu-bg,#222);border:1px solid #555;border-radius:8px";
    backdrop.append(card);
    const toolbar = element("div"); toolbar.style.cssText = "display:flex;gap:6px;margin-bottom:7px";
    let library;
    let unpaste;
    const cleanup = () => { library?.destroy(); unpaste(); backdrop.remove(); };
    const upload = button("Upload…", () => { const picker = element("input", { type: "file", accept: "image/*" }); picker.onchange = async () => { if (picker.files[0]) try { await uploadImage(picker.files[0]); cleanup(); } catch (error) { status.textContent = error.message; } }; picker.click(); });
    const pasteButton = button("Paste clipboard image", async () => {
      try { await uploadImage(await readClipboard(["image"])); cleanup(); }
      catch (error) { status.textContent = error.message; }
    });
    const close = button("Close", cleanup); toolbar.append(upload, pasteButton, close); card.append(toolbar);
    library = createLibrary(card, { current: filename.value, onPick: (name) => { change(node, () => { filename.value = name; filename.callback?.(name); }); cleanup(); refresh(); } });
    unpaste = pasteWindow(["image"], async ([file]) => { await uploadImage(file); cleanup(); });
    backdrop.addEventListener("pointerdown", (event) => event.stopPropagation());
    backdrop.addEventListener("click", (event) => { if (event.target === backdrop) cleanup(); });
    document.body.append(backdrop); backdrop.tabIndex = 0; backdrop.focus();
  }
  const callback = filename.callback;
  filename.callback = function () { const result = callback?.apply(this, arguments); refresh(); return result; };
  image.onclick = openPicker;
  pasteNode(node, root, ["image"], ([file]) => uploadImage(file));
  refresh();
  return refresh;
}

async function uploadInto(node, filename, file) {
  const body = new FormData(); body.append("image", file); body.append("type", "input");
  const response = await api.fetchApi("/upload/image", { method: "POST", body });
  if (!response.ok) throw new Error(`Upload failed (${response.status})`);
  const saved = await response.json();
  change(node, () => { filename.value = `${saved.subfolder ? saved.subfolder + "/" : ""}${saved.name}`; filename.callback?.(filename.value); });
  return filename.value;
}

function pasteInto(node, filename, status, root, kinds) {
  const apply = async (file) => {
    try { await uploadInto(node, filename, file); status.textContent = `Pasted ${filename.value}`; }
    catch (error) { status.textContent = error.message; }
  };
  const picker = element("input", { type: "file", accept: "image/*,video/*,audio/*" });
  picker.onchange = () => { if (picker.files[0]) apply(picker.files[0]); };
  pasteNode(node, root, kinds, ([file]) => apply(file));
  return [
    button("Upload…", () => picker.click()),
    button("Paste", async () => {
      try { await apply(await readClipboard(kinds)); }
      catch (error) { status.textContent = error.message; }
    }),
  ];
}

async function drawWave(canvas, url) {
  const g = canvas.getContext("2d");
  g.clearRect(0, 0, canvas.width, canvas.height);
  try {
    const context = new (window.AudioContext || window.webkitAudioContext)();
    const data = await context.decodeAudioData(await (await fetch(url)).arrayBuffer());
    context.close();
    const samples = data.getChannelData(0), step = Math.max(1, Math.floor(samples.length / canvas.width)), mid = canvas.height / 2;
    g.fillStyle = "#4fb3c8";
    const peaks = Array.from({ length: canvas.width }, (_, x) => {
      let peak = 0;
      for (let k = 0; k < step; k++) peak = Math.max(peak, Math.abs(samples[x * step + k] || 0));
      return peak;
    });
    const loudest = Math.max(...peaks, 1e-6);
    peaks.forEach((peak, x) => g.fillRect(x, mid - (peak / loudest) * mid, 1, Math.max(1, (peak / loudest) * canvas.height)));
  } catch { g.fillStyle = "#fff8"; g.font = "22px sans-serif"; g.fillText("Waveform unavailable for this file", 20, canvas.height / 2); }
}

function mediaUI(node, kind) {
  if (kind === "image") return imagePickerUI(node);
  const root = panel(node, "reference_file_selector", kind === "video" ? 560 : 420);
  const filename = widget(node, "filename");
  const status = element("div");
  const player = element(kind === "video" ? "video" : "audio", { controls: true, preload: "metadata" });
  let wave = null;
  if (kind === "video") {
    player.muted = true; player.playsInline = true;
    player.style.cssText = "flex:1;min-height:300px;width:100%;object-fit:contain;background:#0d1013;border-radius:6px";
  } else {
    wave = element("canvas", { width: 1200, height: 240 });
    wave.style.cssText = "flex:none;width:100%;height:150px;background:#0d1013;border-radius:6px";
    player.style.cssText = "flex:none;width:100%";
  }
  const search = element("input", { type: "search", placeholder: `Search input ${kind} files` });
  search.style.cssText = "flex:none;padding:7px;font:13px sans-serif";
  const list = element("div");
  list.style.cssText = "flex:none;height:170px;overflow:auto;border:1px solid #3e4951;border-radius:6px;background:#161a1e";
  let files = [];
  const show = () => {
    player.removeAttribute("src");
    if (filename.value) {
      player.src = viewUrl(filename.value, kind === "video" ? "#t=0.1" : "");
      if (wave) drawWave(wave, viewUrl(filename.value));
    } else if (wave) wave.getContext("2d").clearRect(0, 0, wave.width, wave.height);
  };
  const refresh = () => {
    const query = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const names = files.filter((name) => query.every((word) => name.toLowerCase().includes(word)));
    if (filename.value && !names.includes(filename.value)) names.unshift(filename.value);
    list.replaceChildren(...names.map((name) => {
      const row = element("div", { textContent: name, title: name });
      row.style.cssText = `padding:7px 10px;font:13px sans-serif;cursor:pointer;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;${name === filename.value ? "background:#2d5a6b;color:#fff" : ""}`;
      row.onclick = () => change(node, () => { filename.value = name; filename.callback?.(name); show(); });
      return row;
    }));
    if (!names.length) list.textContent = `No ${kind} files in the input folder yet; use Upload or Paste.`;
  };
  search.oninput = refresh;
  async function reload() {
    try {
      const response = await api.fetchApi(`/samuraiforge/v2/media?kind=${kind}`);
      if (!response.ok) throw new Error(`File list unavailable (${response.status}); enter filename above.`);
      const data = await response.json();
      if (!Array.isArray(data.files) || data.files.some((name) => typeof name !== "string")) throw new Error("Expected a media files array; enter filename above.");
      files = data.files;
      status.textContent = `${files.length} input ${kind} files`;
      refresh();
    } catch (error) { status.textContent = error.message; }
  }
  const bar = element("div");
  bar.style.cssText = "flex:none;display:flex;gap:6px;flex-wrap:wrap;align-items:center";
  bar.append(...[button("Refresh files", reload), ...pasteInto(node, filename, status, root, kind === "video" ? ["video"] : ["audio", "video"])].map(big), status);
  root.append(...[player, wave, search, list, bar].filter(Boolean));
  show();
  const callback = filename.callback;
  filename.callback = function () {
    const result = callback?.apply(this, arguments);
    refresh();
    show();
    return result;
  };
  refresh();
  reload();
  return refresh;
}

// what each encoder_preset writes into the encoder widgets
export const ENCODER_PRESETS = Object.fromEntries(Object.entries({
  "high quality": ["h265 (cpu x265)", "slow", 17, "10", 320],
  "balanced": ["h264 (cpu x264)", "balanced", 18, "8", 192],
  "small file": ["h265 (cpu x265)", "balanced", 24, "10", 160],
  "lossless-ish": ["h265 (cpu x265)", "slow", 10, "10", 320],
  "fast (GPU)": ["h265 (nvenc)", "balanced", 19, "10", 192],
  "compatible": ["h264 (nvenc)", "slow", 19, "8", 192],
}).map(([name, [codec, speed, quality, bit_depth, audio_bitrate_kbps]]) =>
  [name, { codec, speed, rate_control: "quality", quality, bit_depth, audio_bitrate_kbps }]));

function encoderPresetUI(node) {
  const preset = widget(node, "encoder_preset");
  if (!preset) return;
  const callback = preset.callback;
  preset.callback = function (value) {
    const values = ENCODER_PRESETS[value];
    if (values) {
      change(node, () => {
        for (const [name, entry] of Object.entries(values)) {
          const target = widget(node, name);
          if (!target) continue;
          target.value = entry;
          target.callback?.(entry);
        }
      });
    }
    return callback?.apply(this, arguments);
  };
}

function livePreviewUI(node) {
  const root = panel(node, "live_preview", 240);
  const image = element("img", { alt: "Live sampling preview" });
  const video = element("video", { loop: true, muted: true, autoplay: true, playsInline: true });
  for (const media of [image, video]) media.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:none";
  const label = element("span", { textContent: "Live preview" });
  label.style.cssText = "position:absolute;top:4px;left:6px;padding:2px 5px;background:#222b;color:#fff;font-size:11px";
  root.append(image, video, label);
  node.samuraiforgeLive = ({ image: data, mime, label: text, step, total }) => {
    if (!["image/jpeg", "image/png", "image/webp", "video/mp4"].includes(mime)) return;
    const moving = mime === "video/mp4";
    label.textContent = `${text ? text + " · " : ""}step ${step}/${total}`;
    image.style.display = moving ? "none" : "";
    video.style.display = moving ? "" : "none";
    if (moving) { video.src = `data:${mime};base64,${data}`; video.play().catch(() => {}); }
    else { video.pause(); image.src = `data:${mime};base64,${data}`; }
  };
  node.samuraiforgeLiveHide = () => {
    video.pause();
    image.style.display = video.style.display = "none";
    video.removeAttribute("src");
    image.removeAttribute("src");
    label.textContent = "Live preview";
  };
  const removed = node.onRemoved;
  node.onRemoved = function () { this.samuraiforgeLiveHide(); return removed?.apply(this, arguments); };
}

const SIZES = {
  SAMURAI_V2_LORA_STACK: [959, 636],
  SAMURAI_V2_SINGLE_LORA: [400, 260],
  SAMURAI_V2_PRESETS: [420, 380],
  SAMURAI_V2_PROMPT_LIBRARY: [400, 320],
  SAMURAI_V2_LOAD_IMAGE: [640, 860],
  SAMURAI_V2_LOAD_VIDEO: [640, 860],
  SAMURAI_V2_LOAD_AUDIO: [640, 760],
  SAMURAI_V2_IMAGE_PROMPT: [460, 520],
  SAMURAI_V2_H3_PROMPT: [460, 540],
  SAMURAI_V2_IMAGE_PROMPT_WRITER: [420, 240],
  SAMURAI_V2_H3_PROMPT_WRITER: [420, 260],
  SAMURAI_V2_PROMPT_INSPECT: [620, 560],
  SAMURAI_V2_RUN_INSPECT: [620, 560],
  SAMURAI_V2_PREVIEW_SETTINGS: [420, 320],
  SAMURAI_V2_IMAGE_SAVE: [440, 480],
  SAMURAI_V2_H3_PREVIEW_SAVE: [440, 430],
};

// with the size taken from the pipe's Format node, the node's own size settings only confuse: show them when that is turned off
// moss_edit_format only means something for MOSS Image: follow the pipe to the model and hide it otherwise
function upstreamFamily(node) {
  const seen = new Set();
  let current = node;
  for (let depth = 0; depth < 40 && current; depth += 1) {
    if (current.type === "SAMURAI_V2_IMAGE_MODEL" || current.type === "SAMURAI_V2_H3_MODEL") {
      return widget(current, "family")?.value || "";
    }
    const linkId = current.inputs?.find((entry) => entry.name === "pipe")?.link;
    const link = linkId != null ? (app.graph?.getLink?.(linkId) ?? app.graph?.links?.get?.(linkId) ?? app.graph?.links?.[linkId]) : null;
    if (!link || seen.has(link.origin_id)) return "";
    seen.add(link.origin_id);
    current = app.graph?.getNodeById?.(link.origin_id);
  }
  return "";
}

function gateMossFormat(node) {
  const item = widget(node, "moss_edit_format");
  if (!item) return;
  const size = item.computeSize;
  const apply = () => {
    const hidden = upstreamFamily(node) !== "moss_image";
    item.hidden = hidden;
    if (hidden) item.computeSize = () => [0, -4];
    else if (size) item.computeSize = size;
    else delete item.computeSize;
    if (item.inputEl) item.inputEl.style.display = hidden ? "none" : "";
  };
  node.samuraiforgeGateMoss = apply;
  const configure = node.onConfigure;
  node.onConfigure = function () { const result = configure?.apply(this, arguments); requestAnimationFrame(apply); return result; };
  const added = node.onConnectionsChange;
  node.onConnectionsChange = function () { const result = added?.apply(this, arguments); apply(); return result; };
  apply();
  setTimeout(apply, 500);
}

function followPipeFormat(node) {
  const toggle = widget(node, "pipe_format");
  if (!toggle) return;
  const own = ["width", "height", "batch_size"].map((name) => widget(node, name)).filter(Boolean);
  const sizes = new Map(own.map((item) => [item, item.computeSize]));
  const apply = () => {
    for (const item of own) {
      item.hidden = !!toggle.value;
      if (toggle.value) item.computeSize = () => [0, -4];
      else if (sizes.get(item)) item.computeSize = sizes.get(item);
      else delete item.computeSize;
      if (item.inputEl) item.inputEl.style.display = toggle.value ? "none" : "";
    }
    node.setSize([node.size[0], Math.max(node.computeSize()[1], 40)]);
    node.setDirtyCanvas?.(true, true);
  };
  const callback = toggle.callback;
  toggle.callback = function () { const result = callback?.apply(this, arguments); apply(); return result; };
  node.samuraiforgeFollowFormat = apply;
  apply();
}

function sizeTo(node, name) {
  const wanted = SIZES[name];
  if (!wanted) return;
  const own = node.computeSize();
  node.setSize([Math.max(wanted[0], own[0]), Math.max(wanted[1], own[1])]);
}

// the server names pack nodes that lead to no output: ComfyUI skips them, so their settings would be lost silently
api.addEventListener("samuraiforge.skipped", ({ detail }) => {
  const summary = "Samurai Forge: nodes off the pipe line";
  const text = `These nodes lead to no output and do not run, so their settings are ignored: ${detail.nodes.join(", ")}. Link them into the main pipe line.`;
  const toast = app.extensionManager?.toast;
  if (toast) toast.add({ severity: "warn", summary, detail: text, life: 12000 });
  else console.warn(summary, text);
});

app.registerExtension({
  name: "Samurai Forge.V2",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!nodeData.name.startsWith(PREFIX)) return;
    const buildUi = (node) => {
      if (node.samuraiforgeV2Bound) return;
      node.samuraiforgeV2Bound = true;
      ensureRole(node);
      if (nodeData.name === "SAMURAI_V2_PRESETS") node.samuraiforgeV2Refresh = presetsUI(node);
      if (nodeData.name === "SAMURAI_V2_PREVIEW_SETTINGS") livePreviewUI(node);
      if (nodeData.name === "SAMURAI_V2_PROMPT_LIBRARY") node.samuraiforgeV2Refresh = promptLibraryUI(node);
      const media = /^SAMURAI_V2_LOAD_(IMAGE|VIDEO|AUDIO)$/.exec(nodeData.name);
      if (media) node.samuraiforgeV2Refresh = mediaUI(node, media[1].toLowerCase());
      if (nodeData.name === "SAMURAI_V2_H3_PREVIEW_SAVE") encoderPresetUI(node);
      if (nodeData.name === "SAMURAI_V2_IMAGE_ENCODE") { followPipeFormat(node); gateMossFormat(node); }
      if (/_(PROMPT_WRITER|SAVE_METADATA)$/.test(nodeData.name)) {
        // the writer shows its text only after a run: its box starts small and the node can be made as short as its settings
        const output = panel(node, "output_inspector", /_PROMPT_WRITER$/.test(nodeData.name) ? 64 : 100);
        const text = element("pre");
        text.style.cssText = "white-space:pre-wrap;overflow-wrap:anywhere;margin:0;user-select:text";
        output.append(text);
        node.samuraiforgeV2Output = text;
      }
    };
    // the page saves one value per widget, the panels it draws included; a node saved one value short (a widget was added since) would
    // otherwise be read with one of its values dropped
    const configureValues = nodeType.prototype.configure;
    nodeType.prototype.configure = function (info) {
      const saved = (this.widgets || []).filter((item) => item.serialize !== false).length;
      if (Array.isArray(info?.widgets_values) && info.widgets_values.length === saved - 1) {
        // a node ending in a text panel is missing that panel's empty slot; any other is missing its newest widget, which keeps its default
        const last = this.widgets[this.widgets.length - 1];
        info = { ...info, widgets_values: [...info.widgets_values, last.options?.serialize === false ? "" : last.value] };
      }
      return configureValues.call(this, info);
    };
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      sizeTo(this, nodeData.name);
      buildUi(this);
      return result;
    };
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      if (nodeData.name === "SAMURAI_V2_IMAGE_SAMPLING_SETTINGS") migrateSampling(this);
      const result = configure?.apply(this, arguments);
      // loaded nodes mount their DOM layer after configure; wait for it, then build the panel
      const node = this;
      let tries = 0;
      const mount = () => {
        if (node.domWidgets?.length || tries > 40) { buildUi(node); node.samuraiforgeV2Refresh?.(); node.samuraiforgeFollowFormat?.(); return; }
        tries += 1;
        requestAnimationFrame(mount);
      };
      requestAnimationFrame(mount);
      return result;
    };
    const connections = nodeType.prototype.onConnectionsChange;
    nodeType.prototype.onConnectionsChange = function () {
      const result = connections?.apply(this, arguments);
      this.samuraiforgeV2Refresh?.();
      return result;
    };
    const executed = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      const result = executed?.apply(this, arguments);
      if (message?.seeds?.[0]) { this.samuraiforgeSeeds = message.seeds[0]; this.samuraiforgeV2Refresh?.(); }
      const values = [message?.text, message?.report].flat().filter((value) => value != null);
      if (this.samuraiforgeV2Output) this.samuraiforgeV2Output.textContent = values.map((value) => typeof value === "string" ? value : JSON.stringify(value, null, 2)).join("\n");
      return result;
    };
  },
});

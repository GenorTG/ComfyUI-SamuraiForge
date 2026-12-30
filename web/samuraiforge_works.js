import { api } from "../../scripts/api.js";
import { applyPreset, capturePreset, parsePresets, typeOf, upstreamNodes } from "./samuraiforge_v2_presets.js";
import { inGraph, queuedFrom } from "./samuraiforge_runs.js";
import { BUTTON, C, pressable } from "./samuraiforge_theme.js";

// A work is everything the pack nodes before this one hold: prompt, pictures, LoRAs, settings and seeds. It is saved under a
// name in models/SamuraiForge/works, like the Director's scenes, so you can switch between pieces of work or start an empty one.
const NODE = "SAMURAI_V2_PRESETS", DIRECTOR = "SAMURAI_V2_H3_DIRECTOR";
const EMPTY = {
  SAMURAI_V2_IMAGE_PROMPT: { text: "", negative: "", subject_1: "", subject_2: "", subject_3: "", notes: "", soundscape: "", music: "N/A", idea_advanced: "" },
  SAMURAI_V2_IMAGE_REFERENCES: { items: "[]" },
  SAMURAI_V2_IMAGE_CHARACTER: { items: "[]" },
  SAMURAI_V2_PROMPT_WRITER_REFERENCE: { enabled: false, instructions: "" },
};
EMPTY.SAMURAI_V2_H3_PROMPT = EMPTY.SAMURAI_V2_IMAGE_PROMPT;
for (const song of ["ACE_FLASH", "ACE_STEP", "HEARTMULA", "MINIMAX_MUSIC", "YUE2"]) {
  EMPTY[`SAMURAI_V2_MUSIC_${song}_DIRECTOR`] = { idea: "", style: "", lyrics: "", singer: "", vocals: "auto", language: "auto", bpm: 0, key: "auto", meter: "auto", seconds: 0, abc: "" };
}
const BAR = "display:flex;gap:4px;flex-wrap:wrap;align-items:center";
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);

function element(tag, style = "", props = {}) {
  const item = Object.assign(document.createElement(tag), props);
  item.style.cssText = style;
  return item;
}
function button(label, title, action) {
  const control = element("button", BUTTON, { type: "button", textContent: label, title });
  control.addEventListener("click", action);
  return control;
}
// the sidebar's chat belongs to the work that is open: it hears when another one is opened, started, copied or deleted
export const tellChat = (detail) => window.dispatchEvent(new CustomEvent("samuraiforge-work", { detail }));
/** The date and time as part of a file name. */
export function stampNow() {
  const now = new Date(), two = (value) => String(value).padStart(2, "0");
  return `${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} ${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
}
const when = (seconds) => {
  const date = new Date(seconds * 1000);
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return date.toDateString() === new Date().toDateString() ? `today ${time}` : `${date.toLocaleDateString([], { day: "numeric", month: "short" })} ${time}`;
};

async function request(options, query = "") {
  const reply = await api.fetchApi(`/samuraiforge/works${query}`, options);
  const data = await reply.json().catch(() => ({}));
  if (!reply.ok) throw Object.assign(new Error(data.error || "The works could not be reached."), { outdated: Boolean(data.newer || data.gone), gone: data.gone });
  return data;
}

// the family and the job of a workflow: only works made in the same kind of workflow are offered
function kindOf(nodes) {
  // each song model has a director of its own, so its works fit no other song workflow
  const song = nodes.map((node) => /^SAMURAI_V2_MUSIC_(.+)_DIRECTOR$/.exec(typeOf(node))?.[1]).find(Boolean);
  if (song) return `song ${song.toLowerCase()}`;
  const model = nodes.find((node) => widget(node, "family")) || nodes.find((node) => /_MODEL$/.test(typeOf(node)));
  const family = model ? widget(model, "family")?.value || typeOf(model).replace("SAMURAI_V2_", "").toLowerCase() : "workflow";
  return family + (nodes.some((node) => typeOf(node) === "SAMURAI_V2_IMAGE_CHARACTER") ? " character" : nodes.some((node) => typeOf(node) === "SAMURAI_V2_IMAGE_REFERENCES") ? " edit" : "");
}

/** Writes saved nodes into the workflow: by their role, or by type where a copy of the workflow gave them another one. */
export function applyWork(graph, nodes, saved) {
  const pairs = [];
  for (const entry of saved) {
    const typed = nodes.filter((node) => typeOf(node) === entry.type);
    const node = typed.find((item) => item.properties?.samuraiforge_role === entry.role) || (typed.length === 1 ? typed[0] : null);
    if (node) pairs.push([node, entry]);
  }
  applyPreset(graph, nodes, { nodes: pairs.map(([node, entry]) => ({ ...entry, role: node.properties.samuraiforge_role })) }, true);
  for (const [node, entry] of pairs) {
    // a node may rewrite its other fields while one is set (Format its sizes, Model its file): the saved values have the last word
    for (const [name, value] of Object.entries(entry.widgets)) {
      const target = widget(node, name);
      if (!target || name === "loras" || target.value === value) continue;
      if (target.type === "combo" && Array.isArray(target.options?.values) && !target.options.values.includes(value)) continue;
      target.value = value;
    }
    // the written song belongs to the work it was written for
    if (/^SAMURAI_V2_MUSIC_.+_DIRECTOR$/.test(entry.type)) node.properties.samuraiforge_song = entry.song || null;
    // the node's own panels redraw the way they do when a workflow is loaded
    node.onConfigure?.(node.serialize());
  }
  return { applied: pairs.length, missing: saved.length - pairs.length };
}

/** When each scene or work was last read or written by this node: the server refuses to put it over a save made after that.
 *  The open one's time is kept in the workflow file (a property, so it is no input that would render again). */
export class Stamps extends Map {
  constructor(node) { super(); this.node = node; }
  set(name, saved) {
    if (this.node) (this.node.properties ||= {}).samuraiforgeSaved = { name, saved };
    return super.set(name, saved);
  }
  get(name) {
    const known = this.node.properties?.samuraiforgeSaved;
    return super.get(name) ?? (known?.name === name ? known.saved : undefined);
  }
  delete(name) {
    if (this.node.properties?.samuraiforgeSaved?.name === name) delete this.node.properties.samuraiforgeSaved;
    return super.delete(name);
  }
  /** For a workflow just loaded: one that holds an older copy than the saved one keeps its old time, so it cannot replace it unasked. */
  async meet({ name, saved }, same) {
    const known = this.node.properties?.samuraiforgeSaved;
    const older = known?.name === name && known.saved < saved && !await same();
    if (!this.has(name)) this.set(name, older ? known.saved : saved);
  }
}

const panels = new Set();
let listening = false;

export function worksUI(node) {
  const current = widget(node, "preset_name");
  const autosaves = () => node.properties?.samuraiforgeAutosave !== false;
  const root = element("div", "display:flex;flex-direction:column;gap:5px;flex:1;min-height:0");
  const title = element("div", "flex:1;min-width:80px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap");
  const status = element("div", "opacity:.7;min-height:15px;overflow-wrap:anywhere");
  const list = element("div", "display:flex;flex-direction:column;gap:4px;flex:1;min-height:60px;overflow:auto");
  const filter = element("input", "padding:4px 6px;display:none", { type: "search", placeholder: "Find a saved work by its name or prompt…" });
  filter.addEventListener("keydown", (event) => event.stopPropagation());
  filter.addEventListener("input", () => paint());
  let listed = [];
  const auto = element("input", "", { type: "checkbox" });
  const autoLabel = element("label", "display:flex;gap:4px;align-items:center;cursor:pointer", { title: "Save this work every time the workflow is queued" });
  autoLabel.append(auto, "save on every run");
  auto.addEventListener("change", () => { node.properties.samuraiforgeAutosave = auto.checked; });

  const nodesNow = () => upstreamNodes(node).filter((item) => typeOf(item) !== NODE);
  const captured = () => capturePreset(nodesNow(), true).nodes;
  const contents = (nodes) => JSON.stringify(nodes.map(({ type, widgets }) => [type, Object.entries(widgets).filter(([name]) => !/(^|_)seed$/.test(name))]));
  const written = () => captured().some(({ type, widgets }) => Object.entries(EMPTY[type] || {}).some(([name, blank]) => widgets[name] !== undefined && widgets[name] !== blank));
  let savedAs = null, naming = null;
  const guarded = (action) => async () => { try { await action(); } catch (error) { if (error.outdated) sayOutdated(error); else status.textContent = error.message; } };
  const stamps = new Stamps(node);
  let saving = Promise.resolve();
  function sayOutdated({ gone }) {
    const name = current.value;
    status.replaceChildren(element("b", `color:${C.warn}`, { textContent: `Not saved: "${name}" was ${gone ? "deleted" : "saved"} somewhere else. ` }),
      gone ? button("Save it again", "Saves what is here under the same name", guarded(async () => { stamps.delete(name); await save(); await refresh(); }))
        : button("Open the saved one", "Replaces what is on the nodes with the saved work", guarded(() => open(name))),
      " ", button("Save mine as a copy", "Saves what is here under a name of its own and goes on with that one", guarded(saveCopy)));
  }
  async function saveCopy() {
    await begin(`${current.value.slice(0, 60)} ${stampNow()}`, false);
    await refresh();
  }

  function save(name = current.value, fresh = false) {
    const nodes = captured(), body = { name, kind: kindOf(nodesNow()), nodes, new: fresh };
    saving = saving.catch(() => {}).then(async () => {
      stamps.set(name, (await request({ method: "POST", body: JSON.stringify({ ...body, base: fresh ? undefined : stamps.get(name) }) })).saved);
      savedAs = contents(nodes);
      status.textContent = `Saved ${new Date().toLocaleTimeString()}`;
    });
    return saving;
  }
  // what is on the nodes is about to be replaced: keep it in its work, or ask when nothing keeps it
  async function keepCurrent() {
    if (current.value && autosaves()) { await keepAside(); return true; }
    const open = current.value ? contents(captured()) !== savedAs : written();
    return !open || confirm(current.value ? `Leave "${current.value}" without saving its changes?` : "What is on the nodes now is not saved under a name. Replace it?");
  }
  async function open(name, leave = keepCurrent) {
    const work = await request(undefined, `?name=${encodeURIComponent(name)}`);
    if (name !== current.value && !await leave()) return;
    const { missing } = applyWork(node.graph, nodesNow(), work.nodes);
    current.value = work.name;
    stamps.set(work.name, work.saved);
    savedAs = contents(captured());
    tellChat({ type: "open" });
    status.textContent = `Opened ${work.name}.${missing ? ` ${missing} of its nodes are not in this workflow.` : ""}`;
    await refresh();
  }
  function openEmbedded(name) {
    const { missing } = applyWork(node.graph, nodesNow(), embedded()[name].nodes);
    status.textContent = `Applied ${name}.${missing ? ` ${missing} of its nodes are not in this workflow.` : ""}`;
  }
  // presets captured before works existed sit in the workflow file itself
  const embedded = () => { try { return parsePresets(widget(node, "presets").value).presets; } catch { return {}; } };

  const nameInput = element("input", "flex:1;min-width:120px;padding:4px 6px", { type: "text", placeholder: "Name, e.g. red coat portrait", maxLength: 80 });
  const nameDone = button("", "", guarded(finishNaming));
  const nameRow = element("div", BAR + ";display:none");
  nameRow.append(nameInput, nameDone, button("Cancel", "", () => ask(null)));
  nameInput.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter") nameDone.click();
    if (event.key === "Escape") ask(null);
  });
  function ask(mode) {
    naming = mode;
    nameRow.style.display = mode ? "flex" : "none";
    nameDone.textContent = mode === "new" ? "Start empty" : "Save";
    nameInput.value = "";
    status.textContent = mode === "new" ? "The prompt, pictures or song start empty; model, LoRAs and settings stay." : "";
    if (mode) nameInput.focus();
  }
  async function begin(name, empty) {
    if (empty) applyWork(node.graph, nodesNow(), captured().filter(({ type }) => EMPTY[type]).map((entry) => ({ role: entry.role, type: entry.type, widgets: EMPTY[entry.type] })));
    await save(name, true);
    const from = current.value && `works/${current.value}`;
    current.value = name;
    tellChat(empty ? { type: "new" } : { type: "copy", from });
  }
  // the chat asks nothing in the middle of its work: what nothing keeps yet is saved under a name of its own, which is returned
  async function keepAside() {
    if (current.value && autosaves()) {
      try { await save(); return ""; } catch (error) { if (!error.outdated) throw error; }
    }
    if (!(current.value ? contents(captured()) !== savedAs : written())) return "";
    const name = `${(current.value || "unsaved work").slice(0, 60)} ${stampNow()}`;
    await request({ method: "POST", body: JSON.stringify({ name, kind: kindOf(nodesNow()), nodes: captured(), new: true }) });
    return name;
  }
  async function finishNaming() {
    const name = nameInput.value.trim();
    if (!name) return nameInput.focus();
    if (naming === "new") {
      if ((await request()).works.some((work) => work.name === name)) throw new Error(`"${name}" already exists. Pick another name, or open it.`);
      if (!await keepCurrent()) return;
    }
    const started = naming === "new";
    await begin(name, started);
    ask(null);
    status.textContent = started ? `Started ${name}.` : `Saved as ${name}.`;
    await refresh();
  }
  async function remove(name) {
    if (!confirm(`Delete the saved work "${name}"? What is on the nodes stays.`)) return;
    await request({ method: "DELETE" }, `?name=${encodeURIComponent(name)}`);
    stamps.delete(name);
    if (current.value === name) current.value = "";
    tellChat({ type: "gone", from: `works/${name}` });
    status.textContent = `Deleted ${name}.`;
    await refresh();
  }

  const bar = element("div", BAR);
  bar.append(title,
    button("New", "Save this work, then start an empty one: the prompt and pictures are cleared, model, LoRAs and settings stay", () => ask("new")),
    button("Save", "Save this work now", guarded(async () => { if (!current.value) return ask("save"); await save(); await refresh(); })),
    button("Save as…", "Save what is on the nodes under another name and go on with that one", () => ask("save")));
  const foot = element("div", BAR);
  foot.append(autoLabel);
  const note = element("div", "opacity:.7;display:none", { textContent: "The Director saves its own scenes: use the Scene bar at its top." });
  root.append(note, bar, nameRow, status, filter, list, foot);

  // a row says what the work is: its name and when it was saved, then the start of its prompt and how many pictures it works from
  function row(label, detail, active, action, { about = "", erase, rename } = {}) {
    const line = element("div", `display:flex;gap:6px;align-items:center;padding:5px 8px;border-radius:6px;cursor:pointer;border:1px solid ${active ? "#78c9ff" : "#ffffff1f"};background:${active ? "#24445a" : "#ffffff08"}`, { title: active ? "Open now. Click to go back to how it was last saved" : "Open this work" });
    const words = element("div", "flex:1;min-width:0;display:flex;flex-direction:column;gap:1px"), head = element("div", "display:flex;gap:6px;align-items:baseline");
    head.append(element("span", "flex:1;min-width:0;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", { textContent: label }), element("span", "opacity:.6;font-size:11px;white-space:nowrap", { textContent: detail }));
    words.append(head);
    if (about) words.append(element("div", "opacity:.7;font-size:11px;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden", { textContent: about }));
    line.append(words);
    line.addEventListener("click", action);
    pressable(line, label);
    if (rename) line.append(button("✎", "Give this saved work another name", (event) => { event.stopPropagation(); rename(); }));
    if (erase) line.append(button("×", "Delete this saved work", (event) => { event.stopPropagation(); erase(); }));
    return line;
  }
  async function rename(name) {
    const to = prompt(`A new name for "${name}":`, name)?.trim();
    if (!to || to === name) return;
    const reply = await api.fetchApi("/samuraiforge/works/rename", { method: "POST", body: JSON.stringify({ name, to }) });
    const data = await reply.json().catch(() => ({}));
    if (!reply.ok) throw new Error(data.error || "It could not be renamed.");
    stamps.delete(name);
    if (current.value === name) { current.value = data.name; stamps.set(data.name, data.saved); }
    tellChat({ type: "open" });
    status.textContent = `Renamed to ${data.name}.`;
    await refresh();
  }
  function paint() {
    const wanted = filter.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const shown = listed.filter(({ label, about }) => wanted.every((word) => `${label} ${about}`.toLowerCase().includes(word)));
    list.replaceChildren(...shown.map(({ line }) => line));
    if (!shown.length) list.append(element("div", "opacity:.7", { textContent: listed.length ? "No saved work matches." : "No saved works for this kind of workflow yet. Press Save to keep what is on the nodes." }));
  }
  async function refresh() {
    const nodes = nodesNow();
    const directed = nodes.some((item) => typeOf(item) === DIRECTOR);
    note.style.display = directed ? "" : "none";
    for (const part of [bar, list, foot]) part.style.display = directed ? "none" : "flex";
    if (directed) return;
    title.textContent = current.value || "Not saved yet";
    auto.checked = autosaves();
    let works;
    try { works = (await request()).works.filter((work) => work.mode === kindOf(nodes)); }
    catch (error) { status.textContent = error.message; return; }
    const here = works.find((work) => work.name === current.value);
    if (here && !stamps.has(here.name)) await stamps.meet(here, async () => contents((await request(undefined, `?name=${encodeURIComponent(here.name)}`)).nodes) === contents(captured()));
    const back = (work) => guarded(async () => {
      if (work.name !== current.value || confirm(`Go back to "${work.name}" as it was last saved?`)) await open(work.name);
    });
    // the open one first, then the newest
    const about = (work) => [work.pictures ? `${work.pictures} picture${work.pictures > 1 ? "s" : ""}` : "", work.about || (work.about === "" ? "no prompt yet" : "")].filter(Boolean).join(" · ");
    listed = [
      ...[...works].sort((a, b) => (b.name === current.value) - (a.name === current.value)).map((work) => ({ label: work.name, about: about(work),
        line: row(work.name, when(work.saved), work.name === current.value, back(work), { about: about(work), erase: guarded(() => remove(work.name)), rename: guarded(() => rename(work.name)) }) })),
      ...Object.keys(embedded()).map((name) => ({ label: name, about: "", line: row(name, "in this workflow", false, guarded(() => openEmbedded(name))) }))];
    filter.style.display = listed.length > 5 ? "" : "none";
    paint();
  }

  const entry = { node, async autosave() { if (current.value && autosaves()) { await guarded(save.bind(null, undefined, false))(); await refresh(); } } };
  panels.add(entry);
  const removed = node.onRemoved;
  node.onRemoved = function () { panels.delete(entry); return removed?.apply(this, arguments); };
  if (!listening) {
    listening = true;
    api.addEventListener("execution_start", async ({ detail }) => {
      // only the workflow that runs saves its work: another tab may hold an older copy of it
      const graph = await queuedFrom(detail?.prompt_id);
      for (const item of panels) if (inGraph(item.node, graph)) item.autosave();
    });
  }
  // the saved works, for the chat
  const works = {
    kind: "work", folder: "works", name: () => current.value || "",
    list: async () => (await request()).works.filter((work) => work.mode === kindOf(nodesNow())),
    async start({ name, keep }) {
      const kept = await keepAside();
      await begin(name, !keep);
      await refresh();
      return kept;
    },
    async open(name) {
      let kept = "";
      await open(name, async () => { kept = await keepAside(); return true; });
      return kept;
    },
    async save() {
      try { await save(); } catch (error) { if (!error.outdated) throw error; await saveCopy(); }
      await refresh();
    },
  };
  return { element: root, refresh, works };
}

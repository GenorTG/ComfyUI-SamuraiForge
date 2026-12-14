import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { createLibraryTools } from "./samuraiforge_library.js";

const TAB_ID = "samuraiforge-browser";
const NSFW_KEY = "samuraiforge.browser.nsfw";
const TOOLS_KEY = "samuraiforge.browser.tools";
const AUTO_FAMILY = "samuraiforge.autoLoraFamily";
const FIELD = { padding: "4px 6px", borderRadius: "4px", border: "1px solid var(--border-color, #555)", background: "var(--comfy-input-bg, #333)", color: "var(--input-text, #ddd)", font: "12px sans-serif" };
const BUTTON = { ...FIELD, cursor: "pointer", whiteSpace: "nowrap" };
const KIND_LABEL = { all: "Everything", image: "Images", video: "Videos", audio: "Audio", other: "Other" };

const get = async (path) => {
  const response = await api.fetchApi(path);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `${response.status}`);
  return body;
};
const post = async (path, body) => {
  const response = await api.fetchApi(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `${response.status}`);
  return data;
};
const fileUrl = (root, path) => api.apiURL(`/samuraiforge/browser/file?root=${root}&path=${encodeURIComponent(path)}`);
const playableUrl = (root, path) => api.apiURL(`/samuraiforge/browser/playable?root=${root}&path=${encodeURIComponent(path)}`);
const thumbUrl = (root, path, size = 256) => api.apiURL(`/samuraiforge/browser/thumb?root=${root}&path=${encodeURIComponent(path)}&size=${size}`);
const size = (bytes) => bytes > 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
const date = (time) => new Date(time * 1000).toLocaleString();

function el(tag, style = {}, props = {}) {
  const node = Object.assign(document.createElement(tag), props);
  Object.assign(node.style, style);
  return node;
}

function button(label, action) {
  const control = el("button", BUTTON, { textContent: label, type: "button" });
  control.addEventListener("click", action);
  return control;
}

function blur(element, meta, state) {
  element.style.filter = meta?.nsfw && !state.nsfw ? "blur(18px) saturate(.7)" : "none";
}

let viewerClose = null;
// one hover card for the whole panel, so it can always be taken away again
let assetHover = null;
function dropHover() { assetHover?.remove(); assetHover = null; }

async function remove(root, file) {
  if (!confirm(`Delete ${file.path} from the ${root} folder? This cannot be undone.`)) return false;
  try {
    await post("/samuraiforge/browser/delete", { root, path: file.path });
    return true;
  } catch (error) {
    alert(error.message);
    return false;
  }
}

function preview(root, files, start, onDeleted) {
  viewerClose?.();
  const backdrop = el("div", { position: "fixed", inset: "0", zIndex: 10050, background: "rgba(0,0,0,.82)", display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: "8px", padding: "16px", boxSizing: "border-box", overflow: "hidden" });
  const stage = el("div", { flex: "1", minHeight: "0", width: "100%", display: "flex", alignItems: "center", justifyContent: "center", gap: "8px", overflow: "hidden" });
  const holder = el("div", { flex: "1", minWidth: "0", height: "100%", display: "flex", alignItems: "center", justifyContent: "center" });
  const caption = el("div", { minHeight: "16px", maxWidth: "100%", color: "#ddd", font: "12px sans-serif", textAlign: "center", overflowWrap: "anywhere" });

  let index = Math.max(0, Math.min(files.length - 1, start));
  let media = null;

  const step = (delta) => {
    if (files.length < 2) return;
    index = (index + delta + files.length) % files.length;
    render();
  };
  const close = () => {
    media?.pause?.();
    backdrop.remove();
    document.removeEventListener("keydown", onKey, true);
    if (viewerClose === close) viewerClose = null;
  };
  const onKey = (event) => {
    if (event.key === "Escape") close();
    else if (event.key === "ArrowLeft") { event.preventDefault(); step(-1); }
    else if (event.key === "ArrowRight") { event.preventDefault(); step(1); }
  };

  function render() {
    const file = files[index];
    media?.pause?.();
    holder.replaceChildren();
    // the clicked file must not wait behind hundreds of lazy thumbnails, and a browser that cannot decode a file
    // (10-bit HEVC is what H3 saves) has to say so instead of showing an empty player
    const note = el("div", { position: "absolute", maxWidth: "80%", color: "#ddd", font: "13px sans-serif", textAlign: "center", pointerEvents: "none", textShadow: "0 0 4px #000" }, { textContent: "Loading…" });
    holder.style.position = "relative";
    const loaded = () => { note.textContent = ""; };
    const failed = (text) => { note.textContent = text; };
    if (file.kind === "video") {
      media = el("video", { maxWidth: "100%", maxHeight: "100%", display: "block" }, { src: fileUrl(root, file.path), controls: true, autoplay: true, loop: true, fetchPriority: "high" });
      let converted = false;
      media.addEventListener("loadeddata", loaded);
      media.addEventListener("error", () => {
        if (converted) return failed("This video could not be played.");
        converted = true;
        note.textContent = "Your browser cannot decode this video, converting it to H.264…";
        media.src = playableUrl(root, file.path);
      });
    } else if (file.kind === "audio") {
      media = el("audio", { width: "min(560px, 80vw)", maxWidth: "100%" }, { src: fileUrl(root, file.path), controls: true, autoplay: true, fetchPriority: "high" });
      media.addEventListener("loadeddata", loaded);
      media.addEventListener("error", () => failed("This audio could not be played."));
    } else if (file.kind === "image") {
      media = el("img", { maxWidth: "100%", maxHeight: "100%", objectFit: "contain", display: "block" }, { src: fileUrl(root, file.path), alt: file.name, fetchPriority: "high" });
      media.addEventListener("load", loaded);
      media.addEventListener("error", () => failed("This picture could not be loaded."));
    } else {
      media = el("div", { fontSize: "64px" }, { textContent: "📄" });
      note.textContent = "";
    }
    holder.append(media, note);
    caption.textContent = `${file.path} · ${size(file.size)} · ${date(file.mtime)}${file.meta?.nsfw ? " · NSFW" : ""} · ${index + 1} / ${files.length}`;
  }

  stage.append(holder);
  if (files.length > 1) {
    const previous = button("‹", () => step(-1));
    const next = button("›", () => step(1));
    for (const control of [previous, next]) Object.assign(control.style, { flex: "0 0 auto", fontSize: "20px", padding: "12px 10px" });
    stage.prepend(previous);
    stage.append(next);
  }
  const footer = el("div", { display: "flex", alignItems: "center", justifyContent: "center", gap: "8px", maxWidth: "100%" });
  const del = button("Delete", async () => {
    if (!(await remove(root, files[index]))) return;
    files.splice(index, 1);
    onDeleted?.();
    if (!files.length) return close();
    index = Math.min(index, files.length - 1);
    render();
  });
  del.style.background = "#7a2a2a";
  footer.append(caption, del, button("Close", close));
  backdrop.append(stage, footer);
  backdrop.addEventListener("click", (event) => { if (event.target === backdrop || event.target === stage) close(); });
  document.addEventListener("keydown", onKey, true);
  document.body.append(backdrop);
  viewerClose = close;
  render();
}

async function tagEditor(root, file, state, refresh) {
  const backdrop = el("div", { position: "fixed", inset: "0", zIndex: 10051, background: "rgba(0,0,0,.6)", display: "flex", alignItems: "center", justifyContent: "center" });
  const card = el("div", { width: "min(520px, 92vw)", padding: "14px", display: "flex", flexDirection: "column", gap: "8px", background: "var(--comfy-menu-bg, #222)", color: "var(--input-text, #ddd)", border: "1px solid var(--border-color, #555)", borderRadius: "8px", font: "12px sans-serif" });
  const tags = el("input", FIELD, { value: (file.meta?.tags || []).join(", "), placeholder: "tags, comma separated" });
  const description = el("textarea", { ...FIELD, minHeight: "90px" }, { value: file.meta?.description || "", placeholder: "description" });
  const nsfw = el("input", {}, { type: "checkbox", checked: !!file.meta?.nsfw });
  const nsfwLabel = el("label", { display: "flex", gap: "6px", alignItems: "center" });
  nsfwLabel.append(nsfw, "NSFW");
  const row = el("div", { display: "flex", gap: "8px", justifyContent: "flex-end" });
  const status = el("div", { fontSize: "11px", color: "#c88" });
  const close = () => backdrop.remove();
  const save = button("Save", async () => {
    try {
      await post("/samuraiforge/browser/meta", { root, path: file.path, tags: tags.value, description: description.value, nsfw: nsfw.checked });
      close();
      refresh();
    } catch (error) { status.textContent = error.message; }
  });
  row.append(button("Close", close), save);
  card.append(el("div", { opacity: ".7", overflowWrap: "anywhere" }, { textContent: file.path }), tags, description, nsfwLabel, status, row);
  backdrop.append(card);
  backdrop.addEventListener("click", (event) => { if (event.target === backdrop) close(); });
  document.body.append(backdrop);
  tags.focus();
}

function analyse(root, file, status, refresh) {
  const wait = async () => {
    try {
      const job = await get("/samuraiforge/browser/analyse");
      if (job.running) { status.textContent = "Analysing…"; setTimeout(wait, 1200); return; }
      if (job.error) { status.textContent = job.error; return; }
      status.textContent = job.entry?.description || "Done";
      refresh();
    } catch (error) { status.textContent = error.message; }
  };
  post("/samuraiforge/browser/analyse", { root, path: file.path })
    .then(() => wait())
    .catch((error) => { status.textContent = error.message; });
}

export function createPanel() {
  const state = {
    outputs: { root: "output", path: "", search: "", kind: "all" },
    inputs: { root: "input", path: "", search: "", kind: "all", nsfw: localStorage.getItem(NSFW_KEY) === "1" },
    templates: { groups: [] },
    tab: "preview",
    toolsOpen: localStorage.getItem(TOOLS_KEY) === "1",
  };
  const panel = el("div", { display: "flex", flexDirection: "column", height: "100%", minHeight: "0", color: "var(--input-text, #ddd)", font: "12px sans-serif", background: "var(--comfy-menu-bg, #202020)" });
  const tabs = el("div", { display: "flex", gap: "2px", padding: "8px 8px 0" });
  const body = el("div", { flex: "1", minHeight: "0", overflow: "auto", padding: "8px", display: "flex", flexDirection: "column", gap: "8px" });
  const views = {};
  const holder = el("div");
  const libraryTools = createLibraryTools(holder, { getShown: () => state.inputs.shown || [], onChange: () => load("inputs") });
  const show = (name) => {
    dropHover();
    viewerClose?.();
    state.tab = name;
    for (const [key, view] of Object.entries(views)) view.style.display = key === name ? "flex" : "none";
    for (const [key, control] of Object.entries(tabButtons)) {
      const on = key === name;
      Object.assign(control.style, { background: on ? "#2d6da3" : "", color: on ? "#fff" : "", fontWeight: on ? "600" : "", boxShadow: on ? "inset 0 -3px 0 #9bd4ff" : "" });
    }
    if (name === "templates") loadTemplates();
    if (name === "loras") views.loras?.load?.();
    if (name === "sync") views.sync?.load?.();
    if (name === "saved") views.saved?.load?.();
    if (name === "preview") views.preview?.paint?.();
    else load(name);
  };
  const tabButtons = {};
  for (const [key, label] of [["outputs", "Outputs"], ["inputs", "Inputs"], ["preview", "Live"], ["templates", "Templates"], ["loras", "Auto LoRAs"], ["sync", "Sync"], ["saved", "Saved"]]) {
    const control = button(label, () => show(key));
    Object.assign(control.style, { borderBottomLeftRadius: "0", borderBottomRightRadius: "0", borderBottom: "none", padding: "6px 12px" });
    tabButtons[key] = control;
    tabs.append(control);
  }
  panel.append(tabs, body);

  async function load(name) {
    const view = views[name], statePart = state[name];
    if (!view || !statePart?.root) return;
    view.status.textContent = "Loading…";
    try {
      const data = await get(`/samuraiforge/browser/list?root=${statePart.root}&path=${encodeURIComponent(statePart.path)}&q=${encodeURIComponent(statePart.search)}&kind=${statePart.kind}`);
      renderList(name, view, data);
      view.status.textContent = "";
    } catch (error) {
      view.status.textContent = error.message;
    }
  }

  function renderList(name, view, data) {
    const statePart = state[name], inputs = name === "inputs";
    dropHover();
    view.replaceChildren(view.status);
    const bar = el("div", { display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center" });
    const search = el("input", { ...FIELD, flex: "1 1 150px" }, { type: "search", value: statePart.search, placeholder: inputs ? "Search names, tags, descriptions…" : "Search names…" });
    let timer;
    search.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(() => { statePart.search = search.value; load(name); }, 250); });
    const kind = el("select", FIELD);
    kind.append(...Object.entries(KIND_LABEL).map(([key, label]) => new Option(label, key)));
    kind.value = statePart.kind;
    kind.addEventListener("change", () => { statePart.kind = kind.value; load(name); });
    bar.append(search, kind);
    if (inputs) {
      const nsfwLabel = el("label", { display: "flex", gap: "4px", alignItems: "center", whiteSpace: "nowrap" }, { title: "Blur files marked NSFW" });
      const nsfw = el("input", {}, { type: "checkbox", checked: statePart.nsfw });
      nsfw.addEventListener("change", () => {
        statePart.nsfw = nsfw.checked;
        localStorage.setItem(NSFW_KEY, nsfw.checked ? "1" : "0");
        view.querySelectorAll("[data-nsfw]").forEach((thumb) => blur(thumb, { nsfw: thumb.dataset.nsfw === "1" }, statePart));
      });
      nsfwLabel.append(nsfw, "Show NSFW");
      bar.append(nsfwLabel);
      bar.append(button(state.toolsOpen ? "Library tools ▴" : "Library tools ▾", () => { state.toolsOpen = !state.toolsOpen; localStorage.setItem(TOOLS_KEY, state.toolsOpen ? "1" : "0"); load(name); }));
      statePart.shown = data.files.filter((file) => file.kind === "image").map((file) => file.path);
    }
    view.append(bar);
    if (inputs && state.toolsOpen) { libraryTools.refresh(); view.append(libraryTools.element); }

    const crumbs = el("div", { display: "flex", gap: "4px", flexWrap: "wrap", alignItems: "center", opacity: ".9" });
    crumbs.append(button(statePart.root === "output" ? "output" : "input", () => { statePart.path = ""; load(name); }));
    for (const crumb of data.crumbs) {
      crumbs.append(el("span", {}, { textContent: "/" }));
      crumbs.append(button(crumb.name, () => { statePart.path = crumb.path; load(name); }));
    }
    if (data.crumbs.length) crumbs.append(button("⬆", () => { statePart.path = data.crumbs.slice(0, -1).map((part) => part.name).join("/"); load(name); }));
    view.append(crumbs);

    // a selection belongs to what is listed: another folder, search or kind starts an empty one
    const shownAs = `${statePart.path}|${statePart.search}|${statePart.kind}`;
    if (statePart.shownAs !== shownAs) { statePart.shownAs = shownAs; statePart.selected = new Set(); statePart.anchor = null; }
    statePart.selected = new Set(data.files.filter((file) => statePart.selected.has(file.path)).map((file) => file.path));
    const bulk = bulkBar(name, statePart, data);
    view.append(bulk.element);

    if (data.dirs.length) {
      const folders = el("div", { display: "flex", gap: "4px", flexWrap: "wrap" });
      for (const folder of data.dirs) folders.append(button(`📁 ${folder.name}${folder.count ? ` (${folder.count})` : ""}`, () => { statePart.path = folder.path; load(name); }));
      view.append(folders);
    }

    const meta = el("div", { opacity: ".6" }, { textContent: `${data.files.length} of ${data.total} files${data.truncated ? " (showing the newest; use search or a folder)" : ""}` });
    view.append(meta);

    if (!data.files.length) {
      view.append(el("div", { opacity: ".6", padding: "16px 0" }, { textContent: "Nothing here." }));
      return;
    }
    const grid = el("div", { display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(128px, 1fr))", gap: "6px" });
    data.files.forEach((file, index) => grid.append(tile(name, statePart.root, file, index, data.files, view, load, bulk)));
    view.append(grid);
  }

  function bulkBar(name, statePart, data) {
    const bar = el("div", { display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center" });
    const marks = new Map();
    const toggle = button(statePart.bulk ? "Bulk mode ✓" : "Bulk mode", () => { statePart.bulk = !statePart.bulk; statePart.selected.clear(); load(name); });
    toggle.title = "Tick several files and delete them together";
    bar.append(toggle);
    const chosen = button("", async () => {
      const paths = [...statePart.selected];
      if (!paths.length || !confirm(`Delete the ${paths.length} selected files from the ${statePart.root} folder? This cannot be undone.`)) return;
      await finish(() => post("/samuraiforge/browser/delete-many", { root: statePart.root, paths }));
    });
    const paint = () => {
      chosen.textContent = `Delete selected (${statePart.selected.size})`;
      chosen.disabled = !statePart.selected.size;
      chosen.style.opacity = statePart.selected.size ? "1" : ".5";
      for (const [path, mark] of marks) mark(statePart.selected.has(path));
    };
    // deletes, reloads the list and then says what could not be removed
    const finish = async (work) => {
      try {
        const result = await work();
        statePart.selected.clear();
        await load(name);
        if (result.failed?.length) alert(`Deleted ${result.deleted}. ${result.failed.length} could not be deleted: ${result.failed[0].path}: ${result.failed[0].error}`);
      } catch (error) { alert(error.message); }
    };
    const everything = button("DELETE EVERYTHING", async () => {
      const view = { root: statePart.root, path: statePart.path, q: statePart.search, kind: statePart.kind };
      try {
        const count = await post("/samuraiforge/browser/delete-view", { ...view, dry_run: true });
        if (!count.files) return alert("There is nothing here that can be deleted.");
        const where = `${view.root}/${view.path}${view.q ? ` matching "${view.q}"` : ""}${view.kind === "all" ? "" : ` (${KIND_LABEL[view.kind]} only)`}`;
        const typed = prompt(`This deletes ALL ${count.files} files (${size(count.bytes)}) in ${where}, subfolders included. It cannot be undone.${count.kept ? `\n${count.kept} files that are not pictures, video or audio are kept.` : ""}\n\nType DELETE to do it.`);
        if (typed?.trim() !== "DELETE") return;
        await finish(() => post("/samuraiforge/browser/delete-view", { ...view, dry_run: false, before: count.before }));
      } catch (error) { alert(error.message); }
    });
    everything.style.background = "#a32020";
    everything.style.fontWeight = "700";
    if (statePart.bulk) {
      chosen.style.background = "#7a2a2a";
      bar.append(chosen,
        button("Select all shown", () => { for (const file of data.files) statePart.selected.add(file.path); paint(); }),
        button("Clear", () => { statePart.selected.clear(); paint(); }),
        everything);
      paint();
    }
    // a click ticks one file; with shift, every file from the last clicked one to this one
    const pick = (index, range) => {
      const on = !statePart.selected.has(data.files[index].path);
      const from = range && statePart.anchor != null ? Math.min(statePart.anchor, data.files.length - 1) : index;
      for (let at = Math.min(from, index); at <= Math.max(from, index); at++) {
        const file = data.files[at];
        if (on) statePart.selected.add(file.path);
        else statePart.selected.delete(file.path);
      }
      statePart.anchor = index;
      paint();
    };
    return { element: bar, active: !!statePart.bulk, pick, mark: (path, painter) => { marks.set(path, painter); painter(statePart.selected.has(path)); } };
  }

  function tile(name, root, file, index, files, view, refresh, bulk) {
    const inputs = name === "inputs";
    const card = el("div", { display: "flex", flexDirection: "column", gap: "3px", minWidth: "0", border: "1px solid var(--border-color, #444)", borderRadius: "5px", padding: "4px", background: "var(--comfy-input-bg, #2a2a2a)" });
    const thumbBox = el("div", { position: "relative", height: "96px", display: "flex", alignItems: "center", justifyContent: "center", overflow: "hidden", borderRadius: "3px", background: "#111", cursor: "pointer" });
    let thumb;
    if (file.kind === "image") {
      thumb = el("img", { width: "100%", height: "100%", objectFit: "contain", display: "block" }, { src: thumbUrl(root, file.path), loading: "lazy", decoding: "async", fetchPriority: "low", alt: file.name });
      thumb.addEventListener("error", () => { if (!thumb.dataset.fallback) { thumb.dataset.fallback = "1"; thumb.src = fileUrl(root, file.path); } });
    } else if (file.kind === "video") {
      // a video tile that fetched its file on load made a folder of large clips fill every browser connection; the first frame is fetched when the pointer reaches the tile
      thumb = el("video", { width: "100%", height: "100%", objectFit: "contain", display: "block" }, { preload: "none", muted: true, playsInline: true });
      thumbBox.addEventListener("mouseenter", () => { if (!thumb.src) { thumb.preload = "metadata"; thumb.src = `${fileUrl(root, file.path)}#t=0.1`; } }, { once: true });
    } else thumb = el("div", { fontSize: "26px" }, { textContent: file.kind === "audio" ? "🎵" : "📄" });
    if (file.meta?.nsfw) thumb.dataset.nsfw = "1";
    blur(thumb, file.meta, state[name]);
    thumbBox.append(thumb);
    thumbBox.addEventListener("click", (event) => {
      if (!bulk.active) return preview(root, files, index, () => refresh(name));
      bulk.pick(index, event.shiftKey);
    });
    if (bulk.active) {
      const check = el("input", { position: "absolute", right: "4px", top: "4px", width: "18px", height: "18px", margin: "0", zIndex: 1, pointerEvents: "none" }, { type: "checkbox", tabIndex: -1, ariaLabel: `Select ${file.name}` });
      thumbBox.append(check);
      bulk.mark(file.path, (on) => { check.checked = on; card.style.outline = on ? "2px solid #e06060" : "none"; });
    }
    if (file.kind === "video") thumbBox.append(el("span", { position: "absolute", inset: "0", display: "flex", alignItems: "center", justifyContent: "center", fontSize: "26px", pointerEvents: "none", textShadow: "0 1px 4px #000" }, { textContent: "▶" }));
    if (file.meta?.nsfw) thumbBox.append(el("span", { position: "absolute", left: "3px", top: "3px", padding: "1px 4px", borderRadius: "3px", background: "#a33", color: "#fff", fontSize: "10px" }, { textContent: "NSFW" }));
    // hover: the facts about the file, measured from the media itself when it loads
    const hoverInfo = async () => {
      const lines = [file.name, `${size(file.size)} · ${date(file.mtime)}`];
      if (file.kind === "image" || file.kind === "video") {
        const probe = file.kind === "image" ? new Image() : document.createElement("video");
        probe.preload = "metadata";
        probe.src = fileUrl(root, file.path);
        await new Promise((resolve) => {
          probe.onload = probe.onloadedmetadata = resolve;
          probe.onerror = resolve;
          setTimeout(resolve, 2500);
        });
        const width = file.kind === "image" ? probe.naturalWidth : probe.videoWidth;
        const height = file.kind === "image" ? probe.naturalHeight : probe.videoHeight;
        if (width) lines.push(`${width}×${height}`);
        if (file.kind === "video" && Number.isFinite(probe.duration)) lines.push(`${probe.duration.toFixed(1)} s`);
      } else if (file.kind === "audio") {
        const probe = document.createElement("audio");
        probe.preload = "metadata";
        probe.src = fileUrl(root, file.path);
        await new Promise((resolve) => { probe.onloadedmetadata = resolve; probe.onerror = resolve; setTimeout(resolve, 2500); });
        if (Number.isFinite(probe.duration)) lines.push(`${probe.duration.toFixed(1)} s`);
      }
      if (file.kind === "video" || file.kind === "image") {
        try {
          const info = await (await api.fetchApi(`/samuraiforge/browser/media_info?root=${root}&path=${encodeURIComponent(file.path)}`)).json();
          if (info.created) lines.push(`generated ${new Date(info.created * 1000).toLocaleString()}`);
        } catch { /* ignore */ }
      }
      return lines;
    };
    thumbBox.addEventListener("mouseenter", async () => {
      dropHover();
      const hover = el("div", { position: "fixed", zIndex: 10020, maxWidth: "260px", padding: "6px 8px", borderRadius: "5px", background: "#10161b", border: "1px solid #46545f", color: "#dbe6ee", font: "11px sans-serif", lineHeight: "1.45", pointerEvents: "none", whiteSpace: "pre-wrap", overflowWrap: "anywhere", boxShadow: "0 6px 18px #000a" });
      assetHover = hover;
      document.body.append(hover);
      const area = thumbBox.getBoundingClientRect();
      hover.style.left = `${Math.min(window.innerWidth - 280, area.left)}px`;
      hover.style.top = `${Math.min(window.innerHeight - 120, area.bottom + 6)}px`;
      hover.textContent = `${file.name}\n${size(file.size)} · ${date(file.mtime)}`;
      const lines = await hoverInfo();
      if (assetHover === hover) hover.textContent = lines.join("\n");
    });
    thumbBox.addEventListener("pointerleave", dropHover);
    card.append(thumbBox, el("div", { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontWeight: "600" }, { textContent: file.name, title: file.path }));
    card.append(el("div", { opacity: ".6", fontSize: "10px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, { textContent: `${size(file.size)} · ${date(file.mtime)}` }));
    if (file.meta?.tags?.length) card.append(el("div", { opacity: ".8", fontSize: "10px", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", color: "#8bc" }, { textContent: file.meta.tags.join(", "), title: file.meta.tags.join(", ") }));
    if (inputs && (file.meta?.description || file.meta?.tags?.length)) {
      const note = el("div", { opacity: ".75", fontSize: "10px", maxHeight: "40px", overflow: "hidden" }, { textContent: file.meta.description || "", title: file.meta.description || "" });
      card.append(note);
    }
    const del = button("Delete", async () => { if (await remove(root, file)) refresh(name); });
    del.style.background = "#7a2a2a";
    if (!inputs) card.append(del);
    if (inputs) {
      const status = el("div", { fontSize: "10px", opacity: ".75", overflowWrap: "anywhere" });
      const tools = el("div", { display: "flex", gap: "3px", flexWrap: "wrap" });
      tools.append(button("Rename", async () => {
        const nameValue = prompt("New file name", file.name);
        if (!nameValue) return;
        try { await post("/samuraiforge/browser/rename", { root, path: file.path, name: nameValue }); refresh(name); }
        catch (error) { status.textContent = error.message; }
      }));
      tools.append(button("Classify", () => tagEditor(root, file, state[name], () => refresh(name))));
      if (file.kind === "image") tools.append(button("Analyse", () => analyse(root, file, status, () => refresh(name))));
      tools.append(del);
      card.append(tools, status);
    }
    return card;
  }

  function templateView() {
    const view = el("div", { display: "flex", flexDirection: "column", gap: "8px" });
    const note = el("div", { opacity: ".65" }, { textContent: "Dry starting graphs: pick a model file and enter your own prompt." });
    const status = el("div", { fontSize: "11px", color: "#8bc" });
    const groups = el("div", { display: "flex", flexDirection: "column", gap: "8px" });
    const pick = async (template) => {
      status.textContent = `Loading ${template.title}…`;
      try {
        if (typeof app.loadGraphData !== "function") throw new Error("app.loadGraphData is unavailable.");
        const data = await get(`/samuraiforge/browser/template?name=${encodeURIComponent(template.name)}`);
        await app.loadGraphData(data);
        status.textContent = `${template.title} loaded, save it as your own workflow.`;
      } catch (error) { status.textContent = error.message; }
    };
    view.append(note, status, groups);
    view.dataset.replace = "1";
    const load = async () => {
      try {
        const data = await get("/samuraiforge/browser/templates");
        groups.replaceChildren();
        if (!data.groups.length) groups.append(el("div", { opacity: ".6" }, { textContent: "No templates yet." }));
        for (const group of data.groups) {
          groups.append(el("div", { fontWeight: "700", marginTop: "6px", color: "#8bc" }, { textContent: group.family }));
          for (const template of group.templates) groups.append(button(template.title, () => pick(template)));
        }
      } catch (error) { status.textContent = error.message; }
    };
    view.load = load;
    return view;
  }

  function savedView() {
    const view = el("div", { display: "flex", flexDirection: "column", gap: "10px" });
    const status = el("div", { fontSize: "11px", color: "#8bc", whiteSpace: "pre-wrap" });
    view.append(el("div", { opacity: ".65", textContent: "Local-only saved prompts and plans. Nothing here is tracked by git. Use Sync to copy them between ComfyUI instances." }));
    let kind = "prompts";
    const tabs = el("div", { display: "flex", gap: "4px" });
    const list = el("div", { display: "flex", flexDirection: "column", gap: "4px", maxHeight: "300px", overflowY: "auto" });
    const loadList = async () => {
      try {
        const result = await get(`/samuraiforge/prompts/list?kind=${kind}`);
        list.replaceChildren();
        for (const file of result.files) {
          const row = el("div", { display: "flex", gap: "4px", alignItems: "center" });
          row.append(button("Copy", async () => {
            try {
              const item = await get(`/samuraiforge/prompts/get?kind=${kind}&name=${encodeURIComponent(file)}`);
              await navigator.clipboard.writeText(JSON.stringify(item.data, null, 1));
              status.textContent = `Copied ${file}.`;
            } catch (error) { status.textContent = error.message; }
          }), button("Delete", async () => {
            try {
              await post("/samuraiforge/prompts/delete", { kind, name: file });
              status.textContent = `Deleted ${file}.`;
              loadList();
            } catch (error) { status.textContent = error.message; }
          }), el("span", { textContent: file, fontSize: "11px" }));
          list.append(row);
        }
        if (!result.files.length) list.append(el("span", { opacity: ".6", fontSize: "11px", textContent: "Nothing saved yet. Save prompts and plans from the Director node." }));
      } catch (error) { status.textContent = error.message; }
    };
    for (const value of ["prompts", "plans"]) {
      tabs.append(button(value === "prompts" ? "Prompts" : "Plans", () => { kind = value; loadList(); }));
    }
    view.append(tabs, list);

    view.append(el("div", { fontWeight: "700", marginTop: "6px", textContent: "Sync saved prompts & plans" }));
    const url = el("input", { ...FIELD, width: "100%" }, { type: "url", placeholder: "http://laptop:8188", value: localStorage.getItem("samuraiforge.saved.url") || "" });
    const key = el("input", { ...FIELD, width: "100%" }, { type: "password", placeholder: "their key (optional)", value: localStorage.getItem("samuraiforge.saved.key") || "" });
    view.append(url, key);
    const run = async (direction) => {
      localStorage.setItem("samuraiforge.saved.url", url.value.trim());
      localStorage.setItem("samuraiforge.saved.key", key.value.trim());
      status.textContent = "Working…";
      try {
        const result = await post("/samuraiforge/prompts/sync", { url: url.value.trim(), key: key.value.trim(), direction });
        status.textContent = `Pulled ${result.pulled.length}, pushed ${result.pushed.length}, skipped ${result.skipped.length}.`;
        loadList();
      } catch (error) { status.textContent = error.message; }
    };
    const row = el("div", { display: "flex", gap: "4px", flexWrap: "wrap" });
    row.append(button("Pull", () => run("pull")), button("Push", () => run("push")), button("Sync both", () => run("both")));
    view.append(row, status);
    view.load = loadList;
    return view;
  }

  function previewView() {
    const view = el("div", { display: "flex", flexDirection: "column", gap: "8px" });
    const status = el("div", { fontSize: "11px", color: "#8bc", whiteSpace: "pre-wrap", textContent: livePreview.status });
    const stage = el("div", { flex: "1", minHeight: "260px", display: "flex", alignItems: "center", justifyContent: "center", background: "#000", border: "1px solid var(--border-color, #444)", borderRadius: "5px", overflow: "hidden" });
    const frame = el("img", { width: "100%", height: "auto", maxHeight: `${livePreview.height}px`, objectFit: "contain", display: "none", background: "#000" }, { alt: "Live preview of the running generation" });
    stage.append(frame);
    const heightRow = el("label", { display: "flex", gap: "6px", alignItems: "center", fontSize: "11px", opacity: ".8", flex: "none" });
    const height = el("input", { flex: "1" }, { type: "range", min: 200, max: 900, step: 50, value: livePreview.height, title: "Preview height" });
    height.addEventListener("input", () => {
      livePreview.height = Number(height.value);
      localStorage.setItem("samuraiforge.live.height", String(livePreview.height));
      frame.style.maxHeight = `${livePreview.height}px`;
    });
    heightRow.append("Preview height", height);
    view.append(el("div", { opacity: ".65", textContent: "The running generation as it samples, also when another browser or a test script queued it. Frames play at the preview fps from the Live preview node." }), status, stage, heightRow);
    view.dataset.replace = "1";
    view.status = status;
    view.frame = frame;
    view.paint = () => { paintLive(); pullLive(); };
    return view;
  }

  function syncView() {
    const view = el("div", { display: "flex", flexDirection: "column", gap: "8px" });
    const status = el("div", { fontSize: "11px", color: "#8bc", whiteSpace: "pre-wrap" });
    view.append(el("div", { opacity: ".65", textContent: "Copy lorebooks between two ComfyUI instances. Only files newer on one side are written; nothing is deleted. The other instance must have Samurai Forge and, when it sets a key, the same key is typed here." }));

    view.append(el("div", { fontWeight: "700", marginTop: "4px", textContent: "This instance" }));
    const own = el("input", { ...FIELD, width: "100%" }, { type: "password", placeholder: "key other instances must send (optional)", value: localStorage.getItem("samuraiforge.sync.own") || "" });
    view.append(own, button("Save key", async () => {
      try {
        const result = await post("/samuraiforge/lorebooks/server", { key: own.value.trim() });
        localStorage.setItem("samuraiforge.sync.own", own.value.trim());
        status.textContent = result.key_set ? "Key set. Peers need it to write here." : "No key: any instance that can reach this server may push.";
      } catch (error) { status.textContent = error.message; }
    }));

    view.append(el("div", { fontWeight: "700", marginTop: "4px", textContent: "Other instance" }));
    const url = el("input", { ...FIELD, width: "100%" }, { type: "url", placeholder: "http://laptop:8188", value: localStorage.getItem("samuraiforge.sync.url") || "" });
    const key = el("input", { ...FIELD, width: "100%" }, { type: "password", placeholder: "their key (optional)", value: localStorage.getItem("samuraiforge.sync.key") || "" });
    view.append(url, key);
    const run = async (direction) => {
      localStorage.setItem("samuraiforge.sync.url", url.value.trim());
      localStorage.setItem("samuraiforge.sync.key", key.value.trim());
      status.textContent = "Working…";
      try {
        const result = await post("/samuraiforge/lorebooks/sync", { url: url.value.trim(), key: key.value.trim(), direction });
        status.textContent = `Pulled ${result.pulled.length}, pushed ${result.pushed.length}, skipped ${result.skipped.length}.`;
      } catch (error) { status.textContent = error.message; }
    };
    const row = el("div", { display: "flex", gap: "4px", flexWrap: "wrap" });
    row.append(button("Pull from there", () => run("pull")), button("Push there", () => run("push")), button("Sync both", () => run("both")));
    view.append(row);

    view.append(el("div", { fontWeight: "700", marginTop: "4px", textContent: "Manual file" }));
    const file = el("input", { ...FIELD, width: "100%" }, { type: "file", accept: ".zip" });
    file.addEventListener("change", async () => {
      if (!file.files?.[0]) return;
      status.textContent = "Importing…";
      try {
        const response = await api.fetchApi("/samuraiforge/lorebooks/push", { method: "POST", body: file.files[0] });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || `${response.status}`);
        status.textContent = `Imported ${result.written.length}, skipped ${result.skipped.length}.`;
      } catch (error) { status.textContent = error.message; }
      file.value = "";
    });
    const download = button("Download this instance's books (.zip)", () => window.open(api.apiURL("/samuraiforge/lorebooks/download"), "_blank"));
    view.append(download, file, status);
    view.dataset.replace = "1";
    const load = async () => {
      try {
        const info = await get("/samuraiforge/lorebooks/server");
        status.textContent = `${info.books} books here${info.key_set ? ", key set" : ", no key"}.`;
      } catch (error) { status.textContent = error.message; }
    };
    view.load = load;
    return view;
  }

  function lorasView() {
    const view = el("div", { display: "flex", flexDirection: "column", gap: "8px" });
    const status = el("div", { fontSize: "11px", color: "#e0a", whiteSpace: "pre-wrap" });
    const note = el("div", { opacity: ".6", fontSize: "11px" }, { textContent: "LoRAs the writer may add by itself when the scene fits. The name is the file, the entry lives next to it, and nothing is offered unless the switch is on." });
    const bar = el("div", { display: "flex", gap: "6px", flexWrap: "wrap", alignItems: "center" });
    const family = el("select", FIELD);
    const search = el("input", { ...FIELD, flex: "1 1 90px", minWidth: "0" }, { type: "search", placeholder: "filter these" });
    const add = button("+ Add LoRAs", () => togglePicker());
    bar.append(family, search, add);

    const picker = el("div", { display: "none", flexDirection: "column", gap: "6px", border: "1px solid #3d4a55", borderRadius: "9px", padding: "8px", background: "#0004" });
    const pickerBar = el("div", { display: "flex", gap: "6px", alignItems: "center", flexWrap: "wrap" });
    const pickSearch = el("input", { ...FIELD, flex: "1 1 110px", minWidth: "0" }, { type: "search", placeholder: "search your library" });
    const pickAdd = button("Add selected", () => addPicked());
    const pickClose = button("Close", () => togglePicker(false));
    pickerBar.append(pickSearch, pickAdd, pickClose);
    const pickList = el("div", { display: "flex", flexDirection: "column", gap: "2px", maxHeight: "220px", overflowY: "auto" });
    picker.append(pickerBar, pickList);

    const bulk = el("div", { display: "none", gap: "6px", alignItems: "center", flexWrap: "wrap", padding: "5px 7px", borderRadius: "7px", background: "#26405a", border: "1px solid #3f6383" });
    const count = el("div", { fontSize: "11px", opacity: ".8", flex: "1 1 auto" });
    const bulkOn = button("Offer", () => bulkAction("enable"));
    const bulkOff = button("Withdraw", () => bulkAction("disable"));
    const bulkDel = button("Delete", () => bulkAction("delete"));
    bulk.append(count, bulkOn, bulkOff, bulkDel);

    const line = el("div", { display: "flex", gap: "6px", alignItems: "center", fontSize: "11px", opacity: ".75" });
    const all = el("input", {}, { type: "checkbox", title: "Select every shown entry" });
    const totals = el("div", { flex: "1 1 auto" });
    line.append(all, totals);

    const list = el("div", { display: "grid", gap: "6px", gridTemplateColumns: "repeat(auto-fill, minmax(190px, 1fr))" });
    let data = { families: {}, entries: [], available: [] };
    let current = localStorage.getItem(AUTO_FAMILY) || "krea2";
    let query = "";
    let pickQuery = "";
    const picked = new Set();
    const chosen = new Set();
    let open = "";
    let shown = [];

    const save = async (body, fresh = false) => {
      status.textContent = "";
      try {
        await post("/samuraiforge/v2/auto-loras", { ...body, family: current, fresh });
        await load();
      } catch (error) { status.textContent = error.message; }
    };
    const bulkAction = async (action) => {
      const files = [...chosen];
      if (!files.length) return;
      if (action === "delete" && !confirm(`Delete ${files.length} entr${files.length === 1 ? "y" : "ies"}? The LoRA files stay.`)) return;
      status.textContent = "";
      try {
        await post("/samuraiforge/v2/auto-loras/bulk", { files, action });
        chosen.clear();
        await load();
      } catch (error) { status.textContent = error.message; }
    };
    const flip = async (entry) => {
      chosen.delete(entry.file);
      try { await post("/samuraiforge/v2/auto-loras/bulk", { files: [entry.file], action: entry.enabled ? "disable" : "enable" }); await load(); }
      catch (error) { status.textContent = error.message; }
    };

    function switchButton(entry) {
      const on = entry.enabled === true;
      const control = el("button", { flex: "0 0 auto", width: "32px", height: "18px", padding: "0", borderRadius: "9px", cursor: "pointer",
        border: `1px solid ${on ? "#3f9f6a" : "#4a5560"}`, background: on ? "#2f7d55" : "#2a323a", position: "relative", transition: "background .12s" },
        { type: "button", title: on ? "Offered to the writer, click to withdraw" : "Not offered, click to offer", "aria-pressed": String(on) });
      const knob = el("span", { position: "absolute", top: "1px", left: on ? "15px" : "1px", width: "14px", height: "14px", borderRadius: "50%", background: on ? "#d8f5e5" : "#9aa7b2", transition: "left .12s" });
      control.append(knob);
      control.addEventListener("click", (event) => { event.stopPropagation(); flip(entry); });
      return control;
    }

    function chipRow(entry) {
      const words = [...new Set([...(entry.triggers || "").split(/[,\s]+/).filter(Boolean), ...(entry.words || [])])];
      if (!words.length) return null;
      const row = el("div", { display: "flex", gap: "3px", flexWrap: "wrap", maxHeight: "34px", overflow: "hidden" });
      for (const word of words.slice(0, 8)) {
        const chip = el("span", { font: "10px sans-serif", padding: "1px 6px", borderRadius: "10px", background: "#2b3f52", color: "#bfe0f8", maxWidth: "100%", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, { textContent: word });
        row.append(chip);
      }
      if (words.length > 8) row.append(el("span", { opacity: ".6", fontSize: "10px" }, { textContent: `+${words.length - 8}` }));
      return row;
    }

    function editorFor(entry) {
      const form = el("div", { display: "flex", flexDirection: "column", gap: "5px" });
      const does = el("textarea", { ...FIELD, resize: "vertical" }, { rows: 2, placeholder: "what it does to the picture", value: entry.does || "" });
      const triggers = el("input", FIELD, { placeholder: "words it reacts to", value: entry.triggers || "" });
      const source = el("select", FIELD);
      for (const [value, label] of [["own words", "words above"], ["own words and metadata", "words above + LoRA metadata"], ["metadata only", "LoRA metadata only"], ["none", "no trigger words"]]) source.append(new Option(label, value));
      source.value = entry.triggers_source || "own words";
      const when = el("textarea", { ...FIELD, resize: "vertical" }, { rows: 2, placeholder: "when it fits", value: entry.when || "" });
      const numbers = el("div", { display: "flex", gap: "6px", alignItems: "center" });
      const strength = el("input", FIELD, { type: "number", step: "0.05", min: "-2", max: "2", value: entry.strength ?? 0.8, style: "width:64px" });
      const clip = el("input", FIELD, { type: "number", step: "0.05", min: "-2", max: "2", value: entry.clip ?? entry.strength ?? 0.8, style: "width:64px" });
      numbers.append(el("span", { fontSize: "10px", opacity: ".7" }, { textContent: "strength" }), strength, el("span", { fontSize: "10px", opacity: ".7" }, { textContent: "clip" }), clip);
      const actions = el("div", { display: "flex", gap: "4px", justifyContent: "flex-end" });
      actions.append(button("Cancel", () => { open = ""; load(); }),
                     button("Save", () => save({ file: entry.file, does: does.value, triggers: triggers.value, triggers_source: source.value,
                                                  when: when.value, strength: Number(strength.value), clip: Number(clip.value), enabled: entry.enabled === true })));
      form.append(el("div", { fontSize: "10px", opacity: ".7", overflowWrap: "anywhere" }, { textContent: entry.file }),
                  does, triggers, source, when, numbers, actions);
      return form;
    }

    function card(entry) {
      const box = el("div", { background: "var(--comfy-input-bg,#1b2026)", border: `1px solid ${entry.enabled ? "#3f9f6a" : "#3d4a55"}`, borderRadius: "9px", padding: "8px", display: "flex", flexDirection: "column", gap: "6px", minWidth: "0" });
      const head = el("div", { display: "flex", gap: "6px", alignItems: "center", minWidth: "0" });
      const pick = el("input", {}, { type: "checkbox", checked: chosen.has(entry.file), title: "Select" });
      pick.addEventListener("change", () => { if (pick.checked) chosen.add(entry.file); else chosen.delete(entry.file); paintBulk(); });
      const title = el("div", { flex: "1 1 auto", minWidth: "0", fontWeight: "600", fontSize: "12px", lineHeight: "1.25", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: "2", WebkitBoxOrient: "vertical", opacity: entry.enabled ? "1" : ".75" }, { textContent: entry.name, title: entry.name });
      head.append(pick, title, switchButton(entry));
      box.append(head);
      if (open === entry.file) { box.append(editorFor(entry)); return box; }
      if (entry.does) box.append(el("div", { fontSize: "11px", lineHeight: "1.35", opacity: ".85", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: "3", WebkitBoxOrient: "vertical" }, { textContent: entry.does }));
      const chips = chipRow(entry);
      if (chips) box.append(chips);
      if (entry.when) box.append(el("div", { fontSize: "10px", opacity: ".7", overflow: "hidden", display: "-webkit-box", WebkitLineClamp: "2", WebkitBoxOrient: "vertical" }, { textContent: `When ${entry.when}` }));
      const foot = el("div", { display: "flex", gap: "4px", alignItems: "center", marginTop: "auto" });
      const where = el("div", { flex: "1 1 auto", minWidth: "0", font: "9px monospace", opacity: ".45", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }, { textContent: entry.folder || entry.file, title: entry.file });
      const edit = el("button", { ...BUTTON, padding: "2px 7px", fontSize: "10px" }, { type: "button", textContent: "Edit" });
      edit.addEventListener("click", () => { open = entry.file; load(); });
      const del = el("button", { ...BUTTON, padding: "2px 7px", fontSize: "10px" }, { type: "button", textContent: "✕", title: "Delete this entry" });
      del.addEventListener("click", () => { chosen.clear(); chosen.add(entry.file); bulkAction("delete"); });
      foot.append(where, edit, del);
      box.append(foot);
      return box;
    }

    function paintBulk() {
      bulk.style.display = chosen.size ? "flex" : "none";
      count.textContent = `${chosen.size} selected`;
      all.checked = shown.length > 0 && shown.every((entry) => chosen.has(entry.file));
    }

    function paintPicker() {
      pickList.replaceChildren();
      const needle = pickQuery.trim().toLowerCase();
      const rows = (data.available || []).filter((item) => !needle || `${item.name} ${item.folder}`.toLowerCase().includes(needle));
      if (!rows.length) pickList.append(el("div", { fontSize: "11px", opacity: ".6" }, { textContent: data.available.length ? "Nothing matches." : "Every LoRA in this family already has an entry." }));
      for (const item of rows) {
        const label = el("label", { display: "flex", gap: "6px", alignItems: "center", fontSize: "11px", padding: "2px 3px", borderRadius: "5px", cursor: "pointer" });
        const box = el("input", {}, { type: "checkbox", checked: picked.has(item.file) });
        box.addEventListener("change", () => { if (box.checked) picked.add(item.file); else picked.delete(item.file); pickAdd.textContent = picked.size ? `Add ${picked.size}` : "Add selected"; });
        label.append(box, el("span", { flex: "1 1 auto", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }, { textContent: item.name, title: item.file }),
                     el("span", { font: "9px monospace", opacity: ".45", whiteSpace: "nowrap" }, { textContent: item.folder }));
        pickList.append(label);
      }
      pickAdd.textContent = picked.size ? `Add ${picked.size}` : "Add selected";
    }

    function togglePicker(force) {
      const show = force ?? picker.style.display === "none";
      picker.style.display = show ? "flex" : "none";
      if (show) { picked.clear(); pickQuery = ""; pickSearch.value = ""; paintPicker(); pickSearch.focus(); }
    }

    async function addPicked() {
      const files = [...picked];
      if (!files.length) return;
      status.textContent = "adding…";
      try {
        for (const file of files) await post("/samuraiforge/v2/auto-loras", { file, fresh: true, enabled: true, family: current });
        picked.clear();
        status.textContent = `${files.length} added, offered.`;
        await load();
        paintPicker();
      } catch (error) { status.textContent = error.message; }
    }

    async function load() {
      try {
        data = await get(`/samuraiforge/v2/auto-loras?family=${encodeURIComponent(current)}`);
        if (!family.options.length) for (const [key, label] of Object.entries(data.families || {})) family.append(new Option(label, key));
        family.value = current;
        for (const file of [...chosen]) if (!data.entries.some((entry) => entry.file === file)) chosen.delete(file);
        shown = data.entries.filter((entry) => !query || `${entry.name} ${entry.file} ${entry.does} ${entry.when} ${entry.triggers}`.toLowerCase().includes(query));
        totals.textContent = `${data.entries.length} entr${data.entries.length === 1 ? "y" : "ies"}, ${data.entries.filter((entry) => entry.enabled).length} offered`;
        list.replaceChildren();
        if (!shown.length) list.append(el("div", { gridColumn: "1/-1", fontSize: "11px", opacity: ".6" }, { textContent: data.entries.length ? "Nothing matches the filter." : "No entries for this family yet. Use + Add LoRAs." }));
        for (const entry of shown) list.append(card(entry));
        paintBulk();
        paintPicker();
      } catch (error) { status.textContent = error.message; }
    }

    all.addEventListener("change", () => {
      chosen.clear();
      if (all.checked) for (const entry of shown) chosen.add(entry.file);
      load();
    });
    family.addEventListener("change", () => { current = family.value; localStorage.setItem(AUTO_FAMILY, current); chosen.clear(); open = ""; load(); });
    search.addEventListener("input", () => { query = search.value.trim().toLowerCase(); load(); });
    pickSearch.addEventListener("input", () => { pickQuery = pickSearch.value; paintPicker(); });
    view.append(note, bar, picker, line, bulk, status, list);
    view.load = load;
    return view;
  }

  views.outputs = el("div", { display: "flex", flexDirection: "column", gap: "8px" });
  views.inputs = el("div", { display: "flex", flexDirection: "column", gap: "8px" });
  views.preview = previewView();
  liveView = views.preview;
  views.templates = templateView();
  views.sync = syncView();
  views.saved = savedView();
  for (const view of [views.outputs, views.inputs]) {
    view.status = el("div", { fontSize: "11px", color: "#c88" });
    body.append(view);
  }
  views.loras = lorasView();
  body.append(views.preview, views.templates, views.loras, views.sync, views.saved);

  const loadTemplates = () => views.templates.load?.();

  show("preview");
  return panel;
}

let panel = null;
let liveView = null;
// the sampler's preview frames reach every connected page, so a run queued from another
// browser or a test script still shows in the Live tab while it happens
const LIVE_ON = true;
let liveAbort = null;
const livePreview = { pending: null, url: null, busy: false, active: false, height: Number(localStorage.getItem("samuraiforge.live.height")) || 600, status: "Nothing running." };

function paintLive() {
  const view = liveView;
  if (!view) return;
  view.status.textContent = livePreview.status;
  if (!view.frame.src) view.frame.style.display = "none";
}

// a multipart JPEG stream: it plays to any browser, also when the run was queued elsewhere
function clearLiveFrame() {
  liveAbort?.abort();
  livePreview.busy = false;
  if (livePreview.url) { URL.revokeObjectURL(livePreview.url); livePreview.url = null; }
  const view = liveView;
  if (!view) return;
  view.frame.dataset.stamp = "";
  view.frame.dataset.at = "";
  view.frame.removeAttribute("src");
  view.frame.style.display = "none";
}

async function pullLive() {
  const view = liveView;
  if (!view || view.style.display === "none" || livePreview.busy) return;
  if (!livePreview.active) { clearLiveFrame(); return; }
  livePreview.busy = true;
  liveAbort = new AbortController();
  try {
    const response = await api.fetchApi(`/samuraiforge/live.webp?t=${Date.now()}`, { signal: liveAbort.signal });
    if (response.status === 204) { response.body?.cancel?.(); return; }
    const stamp = response.headers.get("X-Preview-Time") || "";
    if (stamp && stamp === view.frame.dataset.stamp) { response.body?.cancel?.(); return; }
    const blob = await response.blob();
    if (livePreview.url) URL.revokeObjectURL(livePreview.url);
    livePreview.url = URL.createObjectURL(blob);
    view.frame.dataset.stamp = stamp;
    view.frame.dataset.at = String(Date.now());
    view.frame.src = livePreview.url;
    view.frame.style.display = "block";
  } catch (error) { if (error?.name !== "AbortError") { /* the server is restarting */ } }
  finally { livePreview.busy = false; }
}

function registerLive() {
  // a card whose tile scrolled, closed or lost focus must not stay on screen
  window.addEventListener("scroll", dropHover, true);
  document.addEventListener("pointerdown", dropHover, true);
  window.addEventListener("blur", dropHover);
  api.addEventListener("b_preview", (event) => {
    if (!(event.detail instanceof Blob)) return;
    livePreview.pending = event.detail;
    if (livePreview.busy) return;
    livePreview.busy = true;
    setTimeout(() => { livePreview.busy = false; paintLive(); }, 120);
  });
  const say = (status) => { livePreview.status = status; paintLive(); };
  api.addEventListener("execution_start", () => { livePreview.active = true; say("Running…"); });
  api.addEventListener("executing", (event) => {
    const node = event.detail ? app.graph?.getNodeById?.(event.detail) : null;
    if (node) say(`Running ${node.type}…`);
  });
  api.addEventListener("execution_success", () => { livePreview.active = false; clearLiveFrame(); say(`Finished ${new Date().toLocaleTimeString()}`); });
  api.addEventListener("execution_error", () => { livePreview.active = false; clearLiveFrame(); say("Failed, see the console"); });
  api.addEventListener("execution_interrupted", () => { livePreview.active = false; clearLiveFrame(); say("Stopped"); });
  // the status events above reach the page that queued the run; the queue is public, so poll it
  // for the same state when someone else started the run
  const poll = async () => {
    try {
      const queue = await (await api.fetchApi("/queue")).json();
      const running = queue.queue_running?.length || 0, pending = queue.queue_pending?.length || 0;
      if (running) { livePreview.active = true; say(`Running…${pending ? ` (${pending} queued)` : ""}`); }
      else if (livePreview.active) { livePreview.active = false; clearLiveFrame(); say("Idle"); }
    } catch { /* the server is restarting */ }
  };
  if (!LIVE_ON) return;
  poll();
  setInterval(poll, 3000);
  if (!LIVE_ON) return;
  // one request at a time: a slow link must not get every attempt aborted by the next tick
  const again = async () => { await pullLive(); setTimeout(again, 250); };
  again();
}

function mount(host) {
  dropHover();
  if (!panel) panel = createPanel();
  host.replaceChildren(panel);
  host.style.height = "100%";
  host.style.minHeight = "0";
}

function rail() {
  const control = el("button", { ...BUTTON, position: "fixed", left: "8px", bottom: "80px", zIndex: 9998, writingMode: "vertical-rl", padding: "10px 6px", letterSpacing: "1px" }, { textContent: "Samurai Forge", type: "button", title: "Samurai Forge" });
  const drawer = el("div", { position: "fixed", top: "0", right: "0", bottom: "0", width: "min(460px, 94vw)", zIndex: 9999, display: "none", borderLeft: "1px solid var(--border-color, #444)", boxShadow: "-8px 0 24px rgba(0,0,0,.45)" });
  control.addEventListener("click", () => { const visible = drawer.style.display !== "none"; drawer.style.display = visible ? "none" : "block"; if (!visible) mount(drawer); });
  document.body.append(control, drawer);
}

function register() {
  const manager = app.extensionManager;
  const sidebar = manager?.sidebarTab;
  const tab = {
    id: TAB_ID,
    icon: "pi pi-folder-open",
    title: "Samurai Forge",
    tooltip: "Outputs, inputs and workflow templates",
    label: "Samurai Forge",
    type: "custom",
    render: mount,
    destroy: () => { dropHover(); panel?.remove(); },
  };
  if (typeof manager?.registerSidebarTab === "function") {
    manager.registerSidebarTab(tab);
    return;
  }
  if (typeof sidebar?.registerSidebarTab === "function") {
    sidebar.registerSidebarTab(tab);
    return;
  }
  rail();
}

app.registerExtension({
  name: "Samurai Forge.Sidebar",
  setup() {
    registerLive();
    register();
  },
});

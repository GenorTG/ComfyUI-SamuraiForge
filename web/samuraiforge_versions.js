// The sidebar's Versions tab: each finished run left a snapshot of its whole workflow; a click puts the open workflow back to it.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { render } from "./samuraiforge_reports.js";
import { viewUrl } from "./samuraiforge_refs.js";

const ROUTE = "/samuraiforge/versions";
const BUTTON = "cursor:pointer;font:11px system-ui,sans-serif;padding:3px 8px;border-radius:5px;color:#eef5fa;border:1px solid #65717c;background:#252b31;white-space:nowrap";
const FIELD = "background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:6px;font:12px system-ui,sans-serif;padding:5px 7px;box-sizing:border-box";
const element = (tag, css = "", props = {}) => Object.assign(document.createElement(tag), props, css ? { style: css } : {});
const button = (label, title, action) => {
  const control = element("button", BUTTON, { type: "button", textContent: label, title });
  control.addEventListener("click", (event) => { event.stopPropagation(); action(); });
  return control;
};
async function request(query = "", options) {
  const response = await api.fetchApi(ROUTE + query, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "The versions could not be reached. Restart ComfyUI after an update.");
  return data;
}
const change = (body) => request("", { method: "POST", body: JSON.stringify(body) });
const when = (seconds) => {
  const date = new Date(seconds * 1000), time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return date.toDateString() === new Date().toDateString() ? time : `${date.toLocaleDateString([], { day: "numeric", month: "short" })} ${time}`;
};

/** The version's nodes where they stand now: only what is set on them changes, as long as both have the same nodes. */
function inPlace(saved, now) {
  const here = new Map(now.nodes.map((node) => [String(node.id), node]));
  if (saved.nodes.length !== now.nodes.length || saved.nodes.some((node) => here.get(String(node.id))?.type !== node.type)) return saved;
  const nodes = saved.nodes.map((node) => ({ ...node, pos: here.get(String(node.id)).pos, size: here.get(String(node.id)).size }));
  return { ...saved, nodes, groups: now.groups, extra: { ...saved.extra, ds: now.extra?.ds } };
}
// into the tab that is open, not a new one
const load = (graph) => app.loadGraphData(graph, true, false, app.extensionManager?.workflow?.activeWorkflow ?? null);

function pictures(workflow) {
  const files = [];
  for (const node of workflow.nodes || []) {
    for (const value of Object.values(node.widgets_values || {})) {
      if (typeof value !== "string" || !value.startsWith("[{") || !value.includes('"file"')) continue;
      try { for (const item of JSON.parse(value)) if (item.kind === "image" && item.file && item.enabled !== false) files.push(item); } catch { /* not a list of references */ }
    }
  }
  return files;
}

export function versionsView() {
  const view = element("div", "display:flex;flex-direction:column;gap:8px");
  const note = element("div", "opacity:.65;line-height:1.4", { textContent: "Every finished run with a Run Report & Versions node at its end is kept here: prompt, pictures, models, LoRAs and all settings. Click one to switch the open workflow to it." });
  const search = element("input", FIELD + ";flex:1;min-width:0", { type: "search", placeholder: "Search prompt, model, LoRA, seed…" });
  const only = element("input", "", { type: "checkbox", checked: true }), onlyLabel = element("label", "display:flex;gap:4px;align-items:center;cursor:pointer;white-space:nowrap");
  const bar = element("div", "display:flex;gap:8px;align-items:center"), status = element("div", "min-height:15px;font-size:11px;color:#9fc7e4;overflow-wrap:anywhere"), list = element("div", "display:flex;flex-direction:column;gap:6px");
  onlyLabel.append(only, "this workflow");
  const back = button("↩ Back to before", "Undo the last switch", () => guarded(async () => { const graph = before; before = null; back.style.display = "none"; await load(graph); status.textContent = "Back to how it was before you switched."; current = ""; paint(); }));
  back.style.cssText += ";display:none;align-self:flex-start";
  bar.append(search, onlyLabel);
  view.append(note, bar, back, status, list);
  let versions = [], before = null, current = "", opened = "";

  const guarded = async (action) => { try { await action(); } catch (error) { status.textContent = error.message; } };

  async function use(card) {
    const { workflow } = await request(`?id=${card.id}`), now = app.graph.serialize();
    // the first state before any switching is the one worth going back to
    before ??= now;
    await load(inPlace(workflow, now));
    current = card.id;
    back.style.display = "";
    status.textContent = `Switched to ${card.name || when(card.saved)}. Save the workflow to keep it.`;
    paint();
  }
  async function details(card, host) {
    const { workflow, report } = await request(`?id=${card.id}`), refs = element("div", "display:flex;gap:5px;flex-wrap:wrap"), text = element("div", "max-height:420px;overflow:auto;background:#000;color:#e8e8e8;padding:9px;border-radius:6px;font:12px/1.5 sans-serif;user-select:text");
    for (const item of pictures(workflow)) refs.append(element("img", "height:76px;border-radius:5px", { src: viewUrl(item.file), title: item.description || item.name || "", onerror() { this.remove(); } }));
    render(text, report);
    host.replaceChildren(refs, text);
  }
  function row(card) {
    const on = card.id === current, box = element("div", `border:1px solid ${on ? "#78c9ff" : "#ffffff1f"};background:${on ? "#24445a" : "#ffffff08"};border-radius:8px;padding:6px;display:flex;flex-direction:column;gap:6px`);
    const top = element("div", "display:flex;gap:8px;cursor:pointer", { title: "Switch the open workflow to this version" }), words = element("div", "flex:1;min-width:0;display:flex;flex-direction:column;gap:2px;font-size:11px");
    const line = (text, css = "") => element("div", `overflow:hidden;text-overflow:ellipsis;white-space:nowrap;${css}`, { textContent: text, title: text });
    if (card.thumb) top.append(element("img", "width:84px;height:84px;object-fit:cover;border-radius:6px;flex:none", { src: card.thumb }));
    words.append(line(`${card.pinned ? "★ " : ""}${card.name || when(card.saved)}`, "font-weight:600;font-size:12px"),
      line([card.name && when(card.saved), card.model, card.edit !== "off" && card.edit].filter(Boolean).join(" · "), "opacity:.85"),
      line([card.size, card.steps && `${card.steps} steps`, card.seed !== null && card.seed !== undefined && `seed ${card.seed}`].filter(Boolean).join(" · "), "opacity:.65"));
    if (card.loras.length) words.append(line(card.loras.join(", "), "opacity:.65"));
    if (card.text) words.append(line(card.text, "opacity:.65"));
    top.append(words);
    top.addEventListener("click", () => guarded(() => use(card)));
    const more = element("div", "display:none;flex-direction:column;gap:6px"), tools = element("div", "display:flex;gap:4px;flex-wrap:wrap");
    const toggle = () => guarded(async () => {
      opened = opened === card.id ? "" : card.id;
      more.style.display = opened ? "flex" : "none";
      if (opened) await details(card, more);
    });
    const edit = (body) => guarded(async () => { Object.assign(card, await change({ id: card.id, ...body })); paint(); });
    tools.append(button("Details", "The prompt, reference pictures and settings of this run", toggle),
      button(card.pinned ? "Unpin" : "Pin", "Pinned and named versions are never cleared; of the others the newest 100 of each workflow stay", () => edit({ pinned: !card.pinned })),
      button("Name", "", () => { const name = window.prompt("Name for this version (empty: none)", card.name); if (name !== null) edit({ name }); }),
      button("Open as new", "Open this version in a tab of its own", () => guarded(async () => { await app.loadGraphData((await request(`?id=${card.id}`)).workflow); })),
      button("×", "Delete this version; its pictures stay", () => guarded(async () => {
        if ((card.pinned || card.name) && !confirm("Delete this version?")) return;
        await request(`?id=${card.id}`, { method: "DELETE" });
        versions = versions.filter((entry) => entry !== card);
        paint();
      })));
    box.append(top, tools, more);
    if (opened === card.id) { more.style.display = "flex"; guarded(() => details(card, more)); }
    return box;
  }
  function paint() {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean), id = String(app.graph?.id || "");
    const found = (card) => { const text = [card.name, card.text, card.model, card.edit, card.family, card.seed, ...card.loras].join(" ").toLowerCase(); return words.every((word) => text.includes(word)); };
    const mine = only.checked ? versions.filter((card) => card.workflow === id) : versions, shown = mine.filter(found);
    list.replaceChildren(...shown.slice(0, 200).map(row));
    if (shown.length) return;
    list.append(element("div", "opacity:.6;line-height:1.4", { textContent: words.length && mine.length ? "Nothing matches." : only.checked && versions.length ? `No versions of this workflow yet. Untick “this workflow” to see the ${versions.length} of others.` : "No versions yet. The next finished run is the first one." }));
  }
  search.addEventListener("input", paint);
  search.addEventListener("keydown", (event) => event.stopPropagation());
  only.addEventListener("change", paint);
  view.load = () => guarded(async () => { versions = (await request()).versions; paint(); });
  const visible = () => view.isConnected && view.style.display !== "none";
  api.addEventListener("samuraiforge.v2.version", () => { if (visible()) view.load(); });
  // another tab or file was opened: what was kept to go back to belongs to the old one
  view.follow = () => {
    if (before && String(before.id || "") !== String(app.graph?.id || "")) { before = null; current = ""; back.style.display = "none"; }
    if (visible()) paint();
  };
  return view;
}

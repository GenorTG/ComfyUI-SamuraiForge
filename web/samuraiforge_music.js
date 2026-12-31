// The song nodes: what is on disk for the picked song model, the written song sheet with a way back into the fields, and the player.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { BUTTON, C, DARK, HINT, ON, PRIMARY } from "./samuraiforge_theme.js";

const MODEL = "SAMURAI_V2_MUSIC_MODEL", SAVE = "SAMURAI_V2_MUSIC_SAVE";
const DIRECTOR = /^SAMURAI_V2_MUSIC_.+_DIRECTOR$/;
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const element = (tag, props = {}, css = "", ...children) => {
  const made = Object.assign(document.createElement(tag), props, css ? { style: css } : {});
  made.append(...children);
  return made;
};
const box = () => element("div", { className: "samuraiforge-ui" }, `${DARK};border:1px solid ${C.line};border-radius:8px;padding:8px;display:flex;flex-direction:column;gap:6px;font:12px sans-serif;overflow:hidden;box-sizing:border-box;height:100%`);
const row = (...children) => element("div", {}, "display:flex;gap:6px;flex-wrap:wrap;align-items:center", ...children);

function after(prototype, name, work) {
  const before = prototype[name];
  prototype[name] = function () {
    const result = before?.apply(this, arguments);
    work.apply(this, arguments);
    return result;
  };
}

/* ---------------------------------------------------------------- model */

function modelPanel(node) {
  const root = box(), list = element("div", {}, `${HINT};overflow:auto;flex:1`), note = element("div", {}, `color:${C.warn}`);
  const button = element("button", { textContent: "Download what is missing", hidden: true }, PRIMARY);
  root.append(list, note, button);
  let timer = 0;
  const show = async (method = "GET") => {
    clearTimeout(timer);
    const song = widget(node, "song_model").value;
    const reply = method === "GET" ? await api.fetchApi(`/samuraiforge/v2/music-files?song=${encodeURIComponent(song)}`)
      : await api.fetchApi("/samuraiforge/v2/music-files", { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ song }) });
    if (!reply.ok || song !== widget(node, "song_model").value) return;
    const state = await reply.json(), lacking = state.files.filter((file) => !file.present);
    list.replaceChildren(...state.files.map((file) => element("div", { textContent: `${file.present ? "✓" : "✗"} ${file.name}${file.present ? "" : ` (${file.gigabytes} GB)`}` }, file.present ? "" : `color:${C.warn}`)));
    note.textContent = state.text;
    button.hidden = !lacking.length || state.busy;
    button.textContent = `Download what is missing (${lacking.reduce((sum, file) => sum + file.gigabytes, 0).toFixed(1)} GB)`;
    // the page asks again only while a download runs and the node is still there
    if (state.busy && node.graph) timer = setTimeout(show, 3000);
  };
  button.onclick = () => show("POST");
  after(widget(node, "song_model"), "callback", () => show());
  node.addDOMWidget("music_files", "samuraiforge_v2", root, { serialize: false, getMinHeight: () => 130 });
  node.samuraiforgeMusicFiles = show;
  setTimeout(show, 0);
}

/* ---------------------------------------------------------------- director */

const LABELS = { title: "Title", style: "Style", lyrics: "Lyrics", singer: "Singer", language: "Language", bpm: "BPM", key: "Key", meter: "Meter", seconds: "Seconds", abc: "Score" };
const EMPTY = { style: "", lyrics: "", singer: "", language: "auto", bpm: 0, key: "auto", meter: "auto", seconds: 0, abc: "" };

const HINTS = { idea: "The song you want: what it is about, who sings, the style, the speed, the language…", style: "Style: empty = written from the idea",
  lyrics: "Lyrics: empty = written from the idea", singer: "Singer: empty = written from the idea", abc: "Score (ABC): empty = the model writes its own" };

function setField(node, name, value) {
  const target = widget(node, name);
  if (!target) return;
  target.value = name === "language" && value !== "auto" ? target.options.values.find((entry) => entry.endsWith(`(${value})`)) || "auto" : value;
  target.callback?.(target.value);
  node.setDirtyCanvas?.(true, true);
}

export const openFields = (values) => Object.keys(EMPTY).filter((name) => name !== "abc" && name in values && String(values[name]).trim() === String(EMPTY[name]));
const fieldValues = (node) => Object.fromEntries(Object.keys(EMPTY).filter((name) => widget(node, name)).map((name) => [name, widget(node, name).value]));

// a Director that writes part of its song draws a new writer seed before the run, unless it is told to keep its song
function newSongs() {
  for (const node of app.graph?._nodes || []) {
    if (!DIRECTOR.test(node.type) || node.properties.samuraiforge_new_song === false || !widget(node, "writer")?.value || !openFields(fieldValues(node)).length) continue;
    const seed = widget(node, "writer_seed");
    seed.value = 1 + Math.floor(Math.random() * (seed.options.max - 1));
    seed.callback?.(seed.value);
  }
}

function directorPanel(node) {
  const root = box(), state = element("div", {}, HINT), sheet = element("div", { tabIndex: 0 }, "overflow:auto;flex:1;white-space:pre-wrap;user-select:text;line-height:1.45");
  const keep = element("button", { textContent: "Put it all into the fields", title: "Copies the written song into the fields above, so you can change it by hand and make it again" }, PRIMARY);
  const clear = element("button", { textContent: "Everything back to auto", title: "Empties style, lyrics and settings, so the next run writes them from the idea" }, BUTTON);
  root.append(state, row(keep, clear), sheet);
  // the writer seed's own control sits under it. It is kept on the node and not among the saved values, so older workflows load unchanged
  const behavior = node.addWidget("combo", "writer seed behavior", "randomize", (value) => { node.properties.samuraiforge_new_song = value === "randomize"; }, { values: ["randomize", "fixed"], serialize: false });
  behavior.serialize = false;
  behavior.tooltip = "randomize: a new writer_seed is drawn when you click Generate, so the same idea gives new lyrics each run. fixed: writer_seed stays, and the same idea writes the same song.";
  node.widgets.splice(node.widgets.indexOf(widget(node, "writer_seed")) + 1, 0, node.widgets.pop());
  // the idea holds the whole song as the user tells it: it gets more room than the fields the writer fills
  const idea = widget(node, "idea");
  if (idea) idea.options.getMinHeight = () => 220;
  const describe = () => {
    const open = openFields(fieldValues(node)).map((name) => LABELS[name].toLowerCase());
    state.textContent = !open.length ? "Everything is set by hand." : widget(node, "writer").value ? `Written for you: ${open.join(", ")}.` : `Open, and the writer is off: ${open.join(", ")}.`;
  };
  // an empty field shows in grey what was written for it, and stays open for the next song
  const hints = (song) => {
    for (const [name, text] of Object.entries(HINTS)) {
      const field = widget(node, name)?.inputEl;
      if (field) field.placeholder = song?.[name] ? `Written for this song: ${song[name]}` : text;
    }
  };
  const draw = () => {
    const song = node.properties.samuraiforge_song;
    keep.disabled = !song;
    keep.style.opacity = song ? 1 : 0.5;
    behavior.value = node.properties.samuraiforge_new_song === false ? "fixed" : "randomize";
    sheet.replaceChildren();
    hints(song);
    if (!song) return sheet.append(element("span", { textContent: "The song sheet shows here after a run: title, style, lyrics and settings." }, HINT));
    const facts = [song.language, song.bpm && `${song.bpm} BPM`, song.key, song.meter, song.length ? `${song.length} s` : song.seconds && `${song.seconds} s planned`].filter(Boolean).join(" · ");
    sheet.append(element("div", { textContent: song.title || "Untitled" }, "font-weight:600;font-size:15px"), element("div", { textContent: facts }, `color:${C.accent}`));
    for (const name of ["singer", "style", "lyrics", "abc"]) {
      if (!song[name]) continue;
      const use = element("button", { textContent: "Keep", title: `Copies the ${LABELS[name].toLowerCase()} into its field` }, `${BUTTON};padding:1px 8px`);
      use.onclick = () => { setField(node, name, song[name]); describe(); };
      if (String(widget(node, name)?.value || "").trim() === song[name].trim()) use.style.cssText += ON;
      const body = element("div", { textContent: song[name] }, name === "abc" ? "font:11px monospace;max-height:120px;overflow:auto" : "");
      sheet.append(element("div", {}, "margin-top:8px;display:flex;gap:8px;align-items:center", element("b", { textContent: LABELS[name] }), use), body);
    }
  };
  keep.onclick = () => {
    const song = node.properties.samuraiforge_song || {};
    for (const name of Object.keys(EMPTY)) if (name !== "abc" && song[name]) setField(node, name, song[name]);
    describe();
    draw();
  };
  clear.onclick = () => { for (const [name, value] of Object.entries(EMPTY)) setField(node, name, value); describe(); draw(); };
  for (const name of [...Object.keys(EMPTY), "writer"]) {
    const target = widget(node, name);
    if (!target) continue;
    after(target, "callback", describe);
    target.inputEl?.addEventListener("input", describe);
  }
  node.addDOMWidget("song_sheet", "samuraiforge_v2", root, { serialize: false, getMinHeight: () => 300 });
  node.samuraiforgeSong = () => { describe(); draw(); };
  setTimeout(node.samuraiforgeSong, 0);
}

/* ---------------------------------------------------------------- player */

const viewUrl = (file) => api.apiURL(`/view?${new URLSearchParams({ filename: file.filename, subfolder: file.subfolder || "", type: file.type || "output" })}`);

function player(node) {
  const root = box(), list = element("div", {}, "display:flex;flex-direction:column;gap:8px;overflow:auto;flex:1");
  root.append(list);
  const draw = () => {
    // the songs before the last one stay, so takes can be compared
    const songs = node.properties.samuraiforge_songs || [];
    if (!songs.length) return list.replaceChildren(element("span", { textContent: "The song plays here after a run. The last five stay." }, HINT));
    list.replaceChildren(...songs.map((song, index) => {
      const audio = element("audio", { controls: true, preload: "metadata", src: viewUrl(song) }, "width:100%;height:36px");
      audio.onplay = () => list.querySelectorAll("audio").forEach((other) => { if (other !== audio) other.pause(); });
      return element("div", {}, "", element("div", { textContent: `${index ? "" : "▶ "}${song.title || song.filename}` }, index ? HINT : `color:${C.accent};font-weight:600`), audio);
    }));
  };
  node.addDOMWidget("song_player", "samuraiforge_v2", root, { serialize: false, getMinHeight: () => 160 });
  node.samuraiforgeSongs = draw;
  draw();
}

app.registerExtension({
  name: "Samurai Forge.Music",
  beforeRegisterNodeDef(nodeType, nodeData) {
    const build = nodeData.name === MODEL ? modelPanel : nodeData.name === SAVE ? player : DIRECTOR.test(nodeData.name) ? directorPanel : null;
    if (!build) return;
    const prototype = nodeType.prototype;
    after(prototype, "onNodeCreated", function () { build(this); });
    after(prototype, "onConfigure", function () { this.samuraiforgeMusicFiles?.(); this.samuraiforgeSong?.(); this.samuraiforgeSongs?.(); });
    after(prototype, "onExecuted", function (output) {
      if (output?.song?.[0]) { this.properties.samuraiforge_song = output.song[0]; this.samuraiforgeSong?.(); }
      if (output?.song_files?.length) {
        const made = output.song_files.map((file) => ({ ...file, title: output.song_title?.[0] || "" }));
        this.properties.samuraiforge_songs = [...made, ...(this.properties.samuraiforge_songs || []).filter((old) => !made.some((file) => file.filename === old.filename && file.subfolder === old.subfolder))].slice(0, 5);
        this.samuraiforgeSongs?.();
      }
    });
  },
  async setup() {
    const original = app.graphToPrompt;
    app.graphToPrompt = async function (...args) {
      newSongs();
      return original.apply(this, args);
    };
  },
});

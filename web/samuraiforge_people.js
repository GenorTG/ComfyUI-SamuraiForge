// Saved people: folders of pictures in input/people with a description and tags, kept outside the workflows. The Director and the sidebar open the same window.
import { api } from "../../scripts/api.js";
import { BLUR, nsfwShown, thumb } from "./samuraiforge_library.js";
import { openLibrary, upload } from "./samuraiforge_refs.js";

const BASE = "box-sizing:border-box;border:1px solid var(--border-color,#555);border-radius:5px;background:var(--comfy-input-bg,#333);color:var(--input-text,#ddd);font:13px sans-serif";
const BUTTON = `${BASE};padding:5px 12px;cursor:pointer`;
const FIELD = `${BASE};padding:5px 8px;width:100%`;

function el(tag, style = "", props = {}, ...children) {
  const made = Object.assign(document.createElement(tag), props);
  made.style.cssText = style;
  made.append(...children);
  return made;
}

async function call(path, body) {
  const response = await api.fetchApi(`/samuraiforge/v2/people${path}`, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || response.statusText);
  return data;
}

/** Saves a person: `pictures` [{ file, note, pin }] are added to their folder. Returns { person, went: { old file: new file } }. */
export const savePerson = (body) => call("/save", body);
export const savedPeople = async () => (await call("")).people;

/** The window of saved people. `onUse(person)` puts one to use; `onNew()` starts one that is not saved. Both are left out in the sidebar. */
export function openPeople({ onUse = null, onNew = null, onClose = null } = {}) {
  let people = [], open = null, search = "";
  const backdrop = el("div", "position:fixed;inset:0;z-index:10000;background:#0009;display:flex;align-items:center;justify-content:center");
  const card = el("div", "width:min(1100px,95vw);height:min(780px,92vh);display:flex;flex-direction:column;gap:9px;padding:12px;box-sizing:border-box;background:var(--comfy-menu-bg,#222);color:var(--input-text,#ddd);border:1px solid #555;border-radius:8px;font:13px sans-serif");
  const bar = el("div", "display:flex;gap:8px;align-items:center;flex-wrap:wrap"), status = el("span", "opacity:.8"), body = el("div", "flex:1;min-height:0;overflow:auto");
  card.append(bar, status, body);
  backdrop.append(card);
  const close = () => { backdrop.remove(); onClose?.(); };
  const button = (text, title, click, style = BUTTON) => {
    const made = el("button", style, { type: "button", textContent: text, title });
    made.addEventListener("click", async () => { try { await click(); } catch (error) { status.textContent = error.message; } });
    return made;
  };
  const face = (file, height) => {
    const image = el("img", `width:100%;height:${height}px;object-fit:cover;border-radius:5px;background:#111`, { src: thumb(file, 300), loading: "lazy" });
    if (hidden.has(file) && !nsfwShown()) image.style.filter = BLUR;
    return image;
  };
  let hidden = new Set();

  async function load(name = open) {
    const [found, listed] = await Promise.all([savedPeople(), api.fetchApi("/samuraiforge/images").then((response) => response.json())]);
    people = found;
    hidden = new Set(listed.images.filter((image) => image.nsfw).map((image) => image.name));
    open = people.some((person) => person.name === name) ? name : null;
    draw();
  }

  async function add(name, files) {
    const pictures = [];
    for (const [index, file] of files.entries()) {
      if (!file.type.startsWith("image/")) continue;
      status.textContent = `Uploading ${index + 1} of ${files.length}…`;
      pictures.push({ file: await upload(file, `people/${name}`) });
    }
    await savePerson({ name, pictures });
    status.textContent = `${pictures.length} pictures added.`;
    await load(name);
  }

  function choose(name) {
    const picker = el("input", "", { type: "file", accept: "image/*", multiple: true });
    picker.addEventListener("change", () => add(name, [...picker.files]).catch((error) => { status.textContent = error.message; }));
    picker.click();
  }

  function drawList() {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    const shown = people.filter((person) => { const text = `${person.name} ${person.tags.join(" ")} ${person.description}`.toLowerCase(); return words.every((word) => text.includes(word)); });
    const grid = el("div", "display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px");
    for (const person of shown) {
      const tile = el("div", "display:flex;flex-direction:column;gap:5px;padding:7px;border:1px solid #555;border-radius:7px;min-width:0");
      const picture = person.pictures.length ? face((person.pictures.find((entry) => entry.pin) || person.pictures[0]).file, 170) : el("div", "height:170px;display:grid;place-items:center;opacity:.5", { textContent: "no pictures yet" });
      picture.style.cursor = "pointer";
      picture.addEventListener("click", () => { open = person.name; draw(); });
      const buttons = el("div", "display:flex;gap:5px");
      if (onUse && person.pictures.length) buttons.append(button("Use", "Put this person and all their pictures into the Director", () => { close(); onUse(person); }, `${BUTTON};flex:1;background:#2a5d9a`));
      buttons.append(button("Open", "Pictures, description and tags", () => { open = person.name; draw(); }, `${BUTTON};flex:1`));
      tile.append(picture, el("b", "overflow:hidden;text-overflow:ellipsis;white-space:nowrap", { textContent: person.name }),
        el("div", "opacity:.7;font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", { textContent: [`${person.pictures.length} pictures`, ...person.tags].join(" · ") }), buttons);
      grid.append(tile);
    }
    body.replaceChildren(shown.length ? grid : el("div", "opacity:.7;padding:20px", { textContent: people.length ? "Nobody matches." : "Nobody is saved yet. Make a person, then drop all their pictures in." }));
  }

  function drawPerson(person) {
    const name = el("input", FIELD, { value: person.name }), tags = el("input", FIELD, { value: person.tags.join(", "), placeholder: "tags, comma separated: friend, redhead, project x" });
    const about = el("textarea", `${FIELD};min-height:60px`, { value: person.description, placeholder: "What to keep about this person in every picture" });
    const save = async () => {
      if (name.value.trim() && name.value.trim() !== person.name) await call("/rename", { name: person.name, to: name.value.trim() });
      await savePerson({ name: name.value.trim() || person.name, description: about.value, tags: tags.value.split(",") });
      status.textContent = "Saved.";
      await load(name.value.trim() || person.name);
    };
    const grid = el("div", "display:grid;grid-template-columns:repeat(auto-fill,minmax(130px,1fr));gap:8px");
    for (const entry of person.pictures) {
      const keep = (changes) => savePerson({ name: person.name, pictures: [Object.assign(entry, changes)] });
      const pin = button(entry.pin ? "★" : "☆", "Always use this picture", async () => { await keep({ pin: !entry.pin }); draw(); }, `${BUTTON};position:absolute;top:4px;left:4px;padding:0 7px`);
      const out = button("×", "Delete this picture from the person's folder", async () => {
        if (!confirm(`Delete ${entry.file} from the input folder? This cannot be undone.`)) return;
        await call("/delete", { name: person.name, file: entry.file });
        await load();
      }, `${BUTTON};position:absolute;top:4px;right:4px;padding:0 7px`);
      const shows = el("input", `${FIELD};font-size:11px;padding:3px 5px`, { value: entry.note, placeholder: "seen by the writer", title: "What it shows, such as: from behind; full body; red coat" });
      shows.addEventListener("change", () => keep({ note: shows.value }).catch((error) => { status.textContent = error.message; }));
      grid.append(el("div", "position:relative;display:flex;flex-direction:column;gap:4px;min-width:0", { title: entry.file }, face(entry.file, 130), pin, out, shows));
    }
    const actions = el("div", "display:flex;gap:7px;flex-wrap:wrap", {},
      button("+ Upload pictures…", "Or drop them anywhere in this window", () => choose(person.name)),
      button("+ From the library…", "Copies pictures of the input folder to this person", () => {
        openLibrary("Click every picture of this person. Close when done.", async (file, line) => { await savePerson({ name: person.name, pictures: [{ file }] }); line.textContent = `Added ${file.split("/").pop()}. Click more or Close.`; await load(person.name); },
          (files) => add(person.name, files));
      }),
      button("Save name, tags and description", "Renaming moves the folder: workflows that use the old pictures need the person added again", save),
      button("Delete person", "Deletes the folder and its pictures", async () => {
        if (!confirm(`Delete ${person.name} and the ${person.pictures.length} pictures in input/people/${person.name}? This cannot be undone.`)) return;
        await call("/delete", { name: person.name });
        await load(null);
      }, `${BUTTON};background:#7a2a2a`));
    if (onUse && person.pictures.length) actions.prepend(button("Use in the Director", "Put this person and all their pictures into the Director", () => { close(); onUse(person); }, `${BUTTON};background:#2a5d9a`));
    body.replaceChildren(el("div", "display:flex;flex-direction:column;gap:8px", {}, name, tags, about, actions, el("div", "opacity:.7;font-size:12px", { textContent: `input/people/${person.name} · ${person.pictures.length} pictures · ★ is always used` }), grid));
  }

  function draw() {
    const person = people.find((entry) => entry.name === open);
    const find = el("input", `${FIELD};flex:1 1 160px;width:auto`, { type: "search", value: search, placeholder: "Search names and tags" });
    find.addEventListener("input", () => { search = find.value; drawList(); });
    bar.replaceChildren(button("Close", "", close), ...(person ? [button("← All people", "", () => { open = null; draw(); })] : [find]),
      button("+ New saved person…", "Makes a folder for them in input/people", async () => {
        const name = prompt("Name of the person");
        if (!name?.trim()) return;
        const made = await savePerson({ name });
        await load(made.person.name);
      }), ...(onNew ? [button("Only for this scene…", "Pick pictures without saving the person", () => { close(); onNew(); })] : []));
    if (person) drawPerson(person); else drawList();
  }

  backdrop.addEventListener("pointerdown", (event) => event.stopPropagation());
  backdrop.addEventListener("wheel", (event) => event.stopPropagation());
  backdrop.addEventListener("click", (event) => { if (event.target === backdrop) close(); });
  backdrop.addEventListener("dragover", (event) => event.preventDefault());
  backdrop.addEventListener("drop", (event) => {
    event.preventDefault();
    event.stopPropagation();
    const files = [...event.dataTransfer.files];
    if (!files.length) return;
    if (!open) { status.textContent = "Open a person first, then drop their pictures."; return; }
    add(open, files).catch((error) => { status.textContent = error.message; });
  });
  document.body.append(backdrop);
  load().catch((error) => { status.textContent = error.message; });
  return close;
}

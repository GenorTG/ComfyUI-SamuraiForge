import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { Changes, instructions, packNodes, perform, readActions, result, seen, shrunk, state } from "./samuraiforge_agent.js";
import { upload } from "./samuraiforge_refs.js";
import { CHANGED, openProfiles } from "./samuraiforge_api_profiles.js";

// The sidebar's Chat tab: talk to the writer's models, and let them work on the open Samurai Forge workflow when the switch is on.
const MODEL_KEY = "samuraiforge.chat.model", WORK_KEY = "samuraiforge.chat.work", THINK_KEY = "samuraiforge.chat.think", OPEN_KEY = "samuraiforge.chat.open";
const BOX = "background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:6px;font:12px system-ui,sans-serif;padding:5px 7px;box-sizing:border-box";
const MAX_STEPS = 14;
const KEPT_PICTURES = 3;
// a request that wants something done, not only said
const WANTS_WORK = /\b(put|set|make|change|write|add|mask|use|replace|switch|remove|fill|describe|swap|turn|apply|update|shorten|fix)\b/i;
const check = (request) => `[Check before you finish. The user's request was: "${request}"
The workflow now:
${state()}
Compare them part by part. New clothes and the new scene belong in the prompt text; a description says who is in the photo; masks stay as they are. If something the user asked for is missing or does not fit, change it now with an action block. If everything is there, or nothing was to be changed, answer only: OK]`;

const element = (tag, css = "", props = {}) => Object.assign(document.createElement(tag), props, css ? { style: css } : {});

// the answer without the model's reasoning; an unfinished block counts as reasoning
export function split(text) {
  const thoughts = [];
  const keep = (whole, inner) => { thoughts.push(inner.trim()); return ""; };
  const answer = text.replace(/<think>([\s\S]*?)(?:<\/think>|$)/g, keep).replace(/<\|channel>\s*thought\b([\s\S]*?)(?:<channel\|>|$)/g, keep).replace(/^([\s\S]*?)(?:<\/think>|<channel\|>)/, keep).replace(/<\|channel>\s*final\b|<channel\|>/g, "");
  return { answer: answer.trim(), thinking: thoughts.filter(Boolean).join("\n\n") };
}

// code blocks, bold and inline code; everything is text nodes, so a reply can never add markup of its own
function paintText(host, text) {
  host.replaceChildren();
  for (const [index, part] of text.split(/```[a-z]*\n?/).entries()) {
    if (index % 2) {
      const box = element("div", "position:relative;margin:4px 0"), code = element("pre", "margin:0;white-space:pre-wrap;word-break:break-word;background:#0006;border-radius:6px;padding:8px;font:11px ui-monospace,monospace", { textContent: part.trim() });
      const copy = element("button", `${BOX};position:absolute;top:4px;right:4px;padding:1px 6px;font-size:10px;cursor:pointer`, { type: "button", textContent: "copy" });
      copy.addEventListener("click", () => navigator.clipboard?.writeText(part.trim()));
      box.append(code, copy);
      host.append(box);
      continue;
    }
    for (const piece of part.split(/(\*\*[^*\n]+\*\*|`[^`\n]+`)/)) {
      if (/^\*\*.+\*\*$/.test(piece)) host.append(element("b", "", { textContent: piece.slice(2, -2) }));
      else if (/^`.+`$/.test(piece)) host.append(element("code", "background:#0005;border-radius:3px;padding:0 3px", { textContent: piece.slice(1, -1) }));
      else host.append(piece);
    }
  }
}

const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;

// the saved work or Director scene that is open now, "" when the workflow has none
function openWork() {
  const value = (type, name) => packNodes().find((node) => node.type === type)?.widgets?.find((entry) => entry.name === name)?.value;
  const settings = value("SAMURAI_V2_H3_DIRECTOR", "settings");
  if (settings !== undefined) {
    let name = "";
    try { name = JSON.parse(settings || "{}").scene?.name; } catch { /* settings that cannot be read name no scene */ }
    return name ? `scenes/${name}` : "";
  }
  const name = value("SAMURAI_V2_PRESETS", "preset_name");
  return name ? `works/${name}` : "";
}

let current = null;
export const chatView = () => current ||= buildChat();
export const followChat = () => current?.follow();
window.addEventListener("samuraiforge-work", ({ detail }) => {
  // a copy of a work also copies its conversation, whether or not the sidebar was opened yet
  if (detail.type === "copy" && detail.from) chatView();
  current?.changed(detail);
});

function buildChat() {
  const view = element("div", "display:flex;flex-direction:column;gap:6px;flex:1;min-height:0");
  let chat = { id: newId(), title: "", work: "", messages: [] };
  // `followed` is the work the chat last went to; `line` keeps changes of work in order
  let followed = null, line = Promise.resolve(), later = [];
  let busy = null, attached = [], awaiting = false, landed = null, guide = {};

  const chats = element("select", `${BOX};flex:1;min-width:0`, { title: "Saved chats" });
  const fresh = element("button", `${BOX};cursor:pointer`, { type: "button", textContent: "New" });
  const remove = element("button", `${BOX};cursor:pointer`, { type: "button", textContent: "Delete", title: "Delete this chat" });
  const model = element("select", `${BOX};flex:1;min-width:0`, { title: "The model you talk to: the Prompt Writer's list and your API profiles" });
  const profiles = element("button", `${BOX};cursor:pointer;white-space:nowrap`, { type: "button", textContent: "API…", title: "Add or pick a connection to an outside LLM" }), picks = element("div", "display:flex;gap:4px");
  picks.append(model, profiles);
  profiles.addEventListener("click", () => openProfiles((name) => { model.value = `api: ${name}`; localStorage.setItem(MODEL_KEY, model.value); }));
  const toggle = (label, title, key) => {
    const box = element("input", "", { type: "checkbox", checked: localStorage.getItem(key) === "1" });
    box.addEventListener("change", () => localStorage.setItem(key, box.checked ? "1" : "0"));
    const holder = element("label", "display:flex;gap:5px;align-items:center;cursor:pointer", { title });
    holder.append(box, label);
    return { box, holder };
  };
  const work = toggle("Work on my workflow", "The model sees the Samurai Forge nodes of the open workflow, prompts and reference descriptions included, and may change them and run it when you ask.", WORK_KEY);
  const think = toggle("Think first", "Slower, better for planning.", THINK_KEY);
  const list = element("div", "flex:1;min-height:120px;overflow-y:auto;display:flex;flex-direction:column;gap:8px;padding:4px 2px;user-select:text");
  const status = element("div", "font-size:11px;color:#9fc7e4;min-height:14px");
  const tray = element("div", "display:none;gap:4px;flex-wrap:wrap");
  const input = element("textarea", `${BOX};flex:1;min-width:0;resize:vertical;min-height:58px`, { placeholder: "Ask anything. Enter sends, Shift+Enter makes a new line.", rows: 3 });
  const picker = element("input", "display:none", { type: "file", accept: "image/*", multiple: true });
  const attach = element("button", `${BOX};cursor:pointer`, { type: "button", textContent: "Picture", title: "Attach a picture. You can also paste or drop one." });
  const send = element("button", `${BOX};cursor:pointer;background:#2d6da3;color:#fff`, { type: "button", textContent: "Send" });

  const top = element("div", "display:flex;gap:4px"), switches = element("div", "display:flex;gap:14px;flex-wrap:wrap;font-size:12px"), bottom = element("div", "display:flex;gap:4px"), side = element("div", "display:flex;flex-direction:column;gap:4px");
  top.append(chats, fresh, remove);
  switches.append(work.holder, think.holder);
  side.append(attach, send);
  bottom.append(input, side, picker);
  view.append(top, picks, switches, list, status, tray, bottom);

  // a picture grows its bubble by up to 220 px once it has loaded
  const atEnd = (slack = 60) => list.scrollHeight - list.scrollTop - list.clientHeight < slack;

  function bubble(message) {
    const mine = message.role === "user" && !message.kind;
    const box = element("div", `border-radius:8px;padding:7px 9px;line-height:1.45;white-space:pre-wrap;word-break:break-word;${mine ? "background:#2d6da355;align-self:flex-end;max-width:92%" : message.kind ? "font-size:11px;color:#a9bccb;padding:2px 9px" : "background:#ffffff0d"}`);
    const body = element("div"), thoughts = element("details", "font-size:11px;opacity:.7;margin-bottom:4px"), inner = element("div", "max-height:220px;overflow:auto");
    thoughts.append(element("summary", "cursor:pointer", { textContent: "Thinking" }), inner);
    box.append(thoughts, body);
    for (const picture of message.pictures || []) box.append(element("img", "display:block;max-width:100%;max-height:220px;border-radius:6px;margin-top:5px", { src: picture, onload: () => { if (atEnd(300)) list.scrollTop = list.scrollHeight; } }));
    box.paint = () => {
      const { answer, thinking } = split(message.text);
      thoughts.style.display = thinking ? "" : "none";
      inner.textContent = thinking;
      const spoken = message.role === "assistant" ? answer.replace(/```(?:action|json|tool)?[ \t]*\n\s*\{[\s\S]*$/, "").trim() : message.shown ?? message.text;
      paintText(body, spoken);
      box.style.display = spoken || thinking || message.pictures?.length ? "" : "none";
    };
    box.paint();
    return box;
  }

  function add(message) {
    const follow = atEnd();
    chat.messages.push(message);
    const box = bubble(message);
    list.append(box);
    if (follow || message.role === "user") list.scrollTop = list.scrollHeight;
    return box;
  }

  function redraw() {
    list.replaceChildren(...chat.messages.map(bubble));
    if (!chat.messages.length) list.append(element("div", "opacity:.6;padding:10px", { textContent: "Ask for ideas, have a prompt reworded, or switch on “Work on my workflow” and say what you want to make." }));
    list.scrollTop = list.scrollHeight;
  }

  async function savedChats() {
    const response = await api.fetchApi("/samuraiforge/chat/chats");
    return response.ok ? (await response.json()).chats : [];
  }

  async function fillChats() {
    const saved = await savedChats();
    chats.replaceChildren(...(saved.some((entry) => entry.id === chat.id) ? [] : [new Option(chat.title || "New chat", chat.id)]), ...saved.map((entry) => new Option((entry.work ? `${entry.work.slice(entry.work.indexOf("/") + 1)} · ` : "") + (entry.title || "Untitled"), entry.id)));
    chats.value = chat.id;
  }

  async function save(target = chat) {
    if (!target.messages.length) return;
    localStorage.setItem(OPEN_KEY, target.id);
    const response = await api.fetchApi("/samuraiforge/chat/chats", { method: "POST", body: JSON.stringify({ id: target.id, title: target.title, work: target.work, model: model.value, messages: target.messages.filter((message) => message.kind !== "nudge") }) });
    if (!response.ok) status.textContent = "This chat could not be saved.";
    await fillChats();
  }

  async function open(id) {
    const response = await api.fetchApi(`/samuraiforge/chat/chats?id=${encodeURIComponent(id)}`);
    if (!response.ok) return;
    const saved = await response.json();
    chat = { id, title: saved.title, work: saved.work || "", messages: saved.messages };
    awaiting = false;
    seen.clear();
    localStorage.setItem(OPEN_KEY, id);
    redraw();
    await fillChats();
  }

  function begin() {
    chat = { id: newId(), title: "", work: "", messages: [] };
    awaiting = false;
    localStorage.removeItem(OPEN_KEY);
    seen.clear();
    redraw();
    return fillChats();
  }

  // a saved work brings its own conversation; "open" and "new" never go on with one that is not about it
  async function follow({ type, from, work = openWork() }) {
    if (type === "gone") {
      if (chat.work === from) chat.work = "";
      return fillChats();
    }
    if (type === "load" && work === followed) return;
    followed = work;
    if (type === "new") return begin();
    if (type === "copy") {
      // the first save takes the conversation along, a copy of a work gets a copy of it
      if (chat.work !== from || !chat.messages.length) return;
      if (from) chat = { ...chat, id: newId(), messages: [...chat.messages] };
      chat.work = work;
      return save();
    }
    if (work && chat.work === work) return;
    const own = work && (await savedChats()).find((entry) => entry.work === work);
    if (own) return open(own.id);
    if (chat.messages.length && (chat.work || type === "open")) return begin();
  }
  function changed(detail) {
    if (busy) { later.push(detail); return; }
    line = line.then(() => follow(detail)).catch((error) => { status.textContent = error.message; });
  }

  // only the newest pictures go along: each one takes about a thousand tokens
  function wire(request, asked) {
    let left = KEPT_PICTURES;
    const messages = [...chat.messages].reverse().map((message) => {
      const text = message.role === "assistant" ? split(message.text).answer : message.text;
      const seen = (message.pictures || []).slice(0, Math.max(0, left));
      left -= seen.length;
      const content = seen.length ? [{ type: "text", text: text || "Look at this picture." }, ...seen.map((url) => ({ type: "image_url", image_url: { url } }))] : text;
      return { role: message.role, content };
    }).reverse();
    // a small model forgets the rest of a longer request once results come in
    const last = messages[messages.length - 1];
    if (request && typeof last.content === "string") last.content += `\n\n[The user's request was: "${request}". If a part of it is not done yet, do the next part now. If all of it is done, say so shortly.]`;
    const system = work.box.checked && packNodes().length ? `${guide.persona}\n\n${instructions(guide, asked)}` : guide.persona;
    return [{ role: "system", content: system }, ...messages];
  }

  async function reply(signal, request, asked) {
    const message = { role: "assistant", text: "" };
    const messages = wire(request, asked), box = add(message);
    const response = await api.fetchApi("/samuraiforge/chat/turn", { method: "POST", signal, body: JSON.stringify({ model: model.value, messages, options: { thinking: think.box.checked, temperature: work.box.checked ? 0.4 : 0.8, max_tokens: think.box.checked ? 6144 : 3072 } }) });
    if (!response.ok) throw new Error((await response.json()).error || "The chat did not answer.");
    const reader = response.body.getReader(), decoder = new TextDecoder();
    let rest = "", ended = "", drawn = 0;
    status.textContent = "Loading the model…";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      rest += decoder.decode(value, { stream: true });
      const lines = rest.split("\n");
      rest = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.type === "text") { message.text += event.text; status.textContent = "Writing…"; }
        else if (event.type === "status") status.textContent = event.text;
        else if (event.type === "error") throw new Error(event.text);
        else if (event.type !== "wait") ended = event.type;
      }
      if (Date.now() - drawn > 80) {
        const follow = atEnd();
        box.paint();
        if (follow) list.scrollTop = list.scrollHeight;
        drawn = Date.now();
      }
    }
    box.paint();
    if (ended === "stopped") status.textContent = "Stopped: a run took the GPU.";
    return { message, ended };
  }

  async function ask(text, pictures = [], shown) {
    await line;
    if (busy) return;
    const here = chat, controller = new AbortController(), changes = new Changes();
    if (!here.messages.length) list.replaceChildren();
    here.work ||= openWork();
    here.title ||= (shown ?? text).split("\n")[0].slice(0, 60) || "Picture";
    add({ role: "user", text, ...(shown !== undefined ? { shown } : {}), ...(pictures.length ? { pictures } : {}) });
    busy = controller;
    send.textContent = "Stop";
    // saved along the way, so a reload in the middle keeps what was said and done so far
    save(here);
    let note = "", nudged = false, last = "";
    try {
      if (awaiting) {
        status.textContent = "Waiting for the run to finish…";
        await new Promise((done, stop) => { landed = done; controller.signal.addEventListener("abort", () => stop(new DOMException("", "AbortError"))); });
      }
      for (let step = 0; step < MAX_STEPS; step++) {
        const { message, ended } = await reply(controller.signal, step && chat.messages[chat.messages.length - 1].kind !== "nudge" ? text : "", text);
        let actions = work.box.checked && ended === "done" ? readActions(split(message.text).answer) : [];
        // the same actions again bring the same results again
        const same = JSON.stringify(actions);
        if (actions.length && same === last) { actions = []; message.text = ""; }
        last = same;
        if (!actions.length && ended === "done" && work.box.checked && !nudged && (changes.before.size || WANTS_WORK.test(text))) {
          // a small model talks about a change, or forgets a part of it: ask once, out of sight
          nudged = true;
          chat.messages.push({ role: "user", kind: "nudge", text: check(text), shown: "" });
          continue;
        }
        if (!actions.length) { note = ended === "stopped" ? status.textContent : ""; break; }
        let queued = false, open = false;
        for (const action of actions) {
          status.textContent = `${action.tool || "action"}…`;
          // a run waits for whatever was sent back for correction before it
          const done = open && action.tool === "run_workflow" ? { text: "Not run yet: first correct what was not changed above, then run it.", quiet: true } : await perform(action, changes, text);
          open ||= Boolean(done.failed);
          queued ||= Boolean(done.ends);
          add({ role: "user", kind: "action", text: `[Result of ${action.tool || "the action"}] ${done.text}`, shown: done.quiet ? "" : `${done.failed ? "✕" : "✓"} ${done.text.slice(0, 220)}`, ...(done.picture ? { pictures: [done.picture] } : {}) });
        }
        await save(here);
        if (queued) { awaiting = true; note = "The run is queued; its result shows here."; break; }
        if (step === MAX_STEPS - 1) note = "Stopped after many steps. Say “go on” to continue.";
      }
    } catch (error) {
      note = error.name === "AbortError" ? "Stopped." : error.message;
    }
    // the silent check and a plain answer to it are not part of the talk
    here.messages = here.messages.filter((message, index, all) => message.kind !== "nudge" && (message.role !== "assistant" || message.text) && !(all[index - 1]?.kind === "nudge" && !readActions(split(message.text).answer).length));
    redraw();
    busy = null;
    send.textContent = "Send";
    status.textContent = note;
    if (changes.before.size) {
      const row = element("div", "display:flex;gap:6px"), run = element("button", `${BOX};cursor:pointer;font-size:11px`, { type: "button", textContent: "Run workflow" });
      run.addEventListener("click", () => { awaiting = true; status.textContent = "The run is queued; its result shows here."; app.queuePrompt(0, 1); });
      const undo = element("button", `${BOX};cursor:pointer;align-self:flex-start;font-size:11px`, { type: "button", textContent: "Undo these workflow changes" });
      undo.addEventListener("click", () => {
        changes.undo();
        row.remove();
        add({ role: "user", kind: "action", text: "[The user took your last workflow changes back.]", shown: "Workflow changes undone." });
        save();
      });
      row.append(undo, ...(awaiting ? [] : [run]));
      list.append(row);
      list.scrollTop = list.scrollHeight;
    }
    await save(here);
    for (const detail of later.splice(0)) changed(detail);
  }

  function paintTray() {
    tray.style.display = attached.length ? "flex" : "none";
    tray.replaceChildren(...attached.map((entry) => {
      const picture = element("img", "height:54px;border-radius:5px;cursor:pointer", { src: entry.url, title: "Click to remove" });
      picture.addEventListener("click", () => { attached = attached.filter((other) => other !== entry); paintTray(); });
      return picture;
    }));
  }

  async function take(files) {
    for (const file of files) {
      if (!file.type.startsWith("image/")) continue;
      const local = URL.createObjectURL(file);
      try { attached.push({ file, url: await shrunk(local) }); } catch (error) { status.textContent = error.message; }
      URL.revokeObjectURL(local);
    }
    paintTray();
  }

  async function submit() {
    if (busy) { busy.abort(); return; }
    const text = input.value.trim(), pictures = attached;
    if (!text && !pictures.length) return;
    input.value = "";
    attached = [];
    paintTray();
    let told = text;
    if (work.box.checked) {
      // in the input folder, so the model can use the picture as a reference
      const names = [];
      for (const entry of pictures) names.push(await upload(entry.file));
      for (const name of names) seen.add(name);
      if (names.length) told = `${text}\n\n[Attached, in the input folder as: ${names.join(", ")}]`;
    }
    await ask(told, pictures.map((entry) => entry.url), told === text ? undefined : text);
  }

  send.addEventListener("click", submit);
  input.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
    event.preventDefault();
    if (!busy) submit();
  });
  input.addEventListener("paste", (event) => {
    const files = [...(event.clipboardData?.files || [])];
    event.stopPropagation();
    if (files.length) { event.preventDefault(); take(files); }
  });
  view.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });
  view.addEventListener("drop", (event) => { if (event.dataTransfer.files.length) { event.preventDefault(); event.stopPropagation(); take(event.dataTransfer.files); } });
  attach.addEventListener("click", () => picker.click());
  picker.addEventListener("change", () => { take([...picker.files]); picker.value = ""; });
  fresh.addEventListener("click", () => {
    if (busy) return;
    begin();
    input.focus();
  });
  remove.addEventListener("click", async () => {
    if (busy || (chat.messages.length && !confirm("Delete this chat?"))) return;
    await api.fetchApi(`/samuraiforge/chat/chats?id=${encodeURIComponent(chat.id)}`, { method: "DELETE" });
    fresh.click();
  });
  chats.addEventListener("change", () => { if (busy) chats.value = chat.id; else open(chats.value); });
  model.addEventListener("change", () => localStorage.setItem(MODEL_KEY, model.value));

  api.addEventListener("executed", (event) => {
    const picture = (event.detail?.output?.images || []).filter((entry) => entry.type === "output" && /\.(png|jpe?g|webp)$/i.test(entry.filename)).pop();
    if (picture) result.url = api.apiURL(`/view?filename=${encodeURIComponent(picture.filename)}&subfolder=${encodeURIComponent(picture.subfolder || "")}&type=output`);
  });
  const finished = async (text, picture) => {
    if (!awaiting) return;
    awaiting = false;
    let pictures = [];
    try { if (picture && result.url) pictures = [await shrunk(result.url)]; } catch { /* a video or a picture that is gone */ }
    add({ role: "user", kind: "action", text: `[${text}]`, shown: text, ...(pictures.length ? { pictures } : {}) });
    status.textContent = "";
    save();
    landed?.();
    landed = null;
  };
  api.addEventListener("execution_start", () => { if (awaiting) result.url = ""; });
  api.addEventListener("execution_success", () => finished("The run finished.", true));
  api.addEventListener("execution_error", (event) => finished(`The run failed: ${event.detail?.exception_message || "see the console"}`));
  api.addEventListener("execution_interrupted", () => finished("The run was stopped."));

  async function start(work) {
    const response = await api.fetchApi("/samuraiforge/chat/models");
    if (!response.ok) { status.textContent = "Restart ComfyUI to use the chat."; return; }
    const { local, default: usual, api: profiles, guide: sections } = await response.json();
    guide = sections;
    const fill = (names, wanted) => {
      model.replaceChildren(...local.map((option) => new Option(option.replace(/^\[gguf\]\s*/, ""), option)), ...names.map((name) => new Option(`API: ${name}`, `api: ${name}`)));
      model.value = [...model.options].some((option) => option.value === wanted) ? wanted : usual;
      if (!model.value) model.selectedIndex = 0;
    };
    fill(profiles, localStorage.getItem(MODEL_KEY));
    window.addEventListener(CHANGED, ({ detail }) => {
      const now = detail.renamed && model.value === `api: ${detail.renamed}` ? `api: ${detail.saved}` : model.value;
      fill(Object.keys(detail.profiles), now);
      localStorage.setItem(MODEL_KEY, model.value);
    });
    const last = localStorage.getItem(OPEN_KEY);
    if (last) await open(last);
    followed = null;
    await follow({ type: "load", work });
    redraw();
    await fillChats();
  }
  redraw();
  let started = false;
  view.load = () => { if (!started) { started = true; line = start(); } };
  view.changed = (detail) => {
    // anything but a copy is found when the tab is first shown
    if (!started && !(detail.type === "copy" && detail.from)) return;
    if (!started) { started = true; line = start(detail.from); }
    changed(detail);
  };
  view.follow = () => { if (started) changed({ type: "load" }); };
  return view;
}

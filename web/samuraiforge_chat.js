import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { Changes, forgetRoles, instructions, finalOf, lastResult, learnLoras, onlyReads, packNodes, perform, promptKind, promptRules, readActions, seen, shotOf, shrunk, state, unseenReferences, usesReferences, withoutCalls, writes, writesPrompt } from "./samuraiforge_agent.js";
import { checkLabel, checkRequest, decide } from "./samuraiforge_check.js";
import { upload } from "./samuraiforge_refs.js";
import { CHANGED, openProfiles, sight, sightWords } from "./samuraiforge_api_profiles.js";

// The sidebar's Chat tab: talk to the writer's models, and let them work on the open Samurai Forge workflow when the switch is on.
const MODEL_KEY = "samuraiforge.chat.model", WORK_KEY = "samuraiforge.chat.work", THINK_KEY = "samuraiforge.chat.think", ASK_KEY = "samuraiforge.chat.ask", OPEN_KEY = "samuraiforge.chat.open";
const BOX = "background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:6px;font:12px system-ui,sans-serif;padding:5px 7px;box-sizing:border-box";
const MAX_STEPS = 14;
const JUDGE = "Judge the newest result: what came out as asked, what did not, and the new wording or setting for it.";
// a request that wants something done, not only said
const WANTS_WORK = /\b(put|set|make|change|write|add|mask|use|replace|switch|remove|fill|describe|swap|turn|apply|update|shorten|fix)\b/i;
const closing = () => `If everything is there, finish with a message to the user: what you changed, field by field, the idea or prompt you wrote in two or three sentences, ${usesReferences() ? "what you took from each picture, " : ""}and anything still open. Do not write an action block then.`;
const check = (request, changed) => `[Check before you finish. The user's request was: "${request}"
The workflow now:
${state()}
Compare them part by part. New clothes and the new scene belong in the prompt text${usesReferences() ? "; a description says who is in the photo; masks stay as they are" : ""}. If something the user asked for is missing or does not fit, change it now with an action block. ${changed ? closing() : "If nothing was to be changed, answer only: OK"}]`;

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

const FLOW = "flows/";
// the chat of the last check of a scene, written anew with every run
const CHECK = "check";
const newId = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;

// what the chat is about: the saved work or Director scene that is open now, else the workflow itself
function openWork() {
  const value = (type, name) => packNodes().find((node) => node.type === type)?.widgets?.find((entry) => entry.name === name)?.value;
  const settings = value("SAMURAI_V2_H3_DIRECTOR", "settings");
  if (settings !== undefined) {
    let name = "";
    try { name = JSON.parse(settings || "{}").scene?.name; } catch { /* settings that cannot be read name no scene */ }
    if (name) return `scenes/${name}`;
  }
  const name = value("SAMURAI_V2_PRESETS", "preset_name");
  if (settings === undefined && name) return `works/${name}`;
  // one that was never saved has a name many others had before it, so its own id goes along
  const flow = app.extensionManager?.workflow?.activeWorkflow;
  return flow?.path ? `${FLOW}${flow.path.split("/").pop().replace(/\.json$/i, "")}${flow.isPersisted ? "" : `#${app.graph?.id || ""}`}` : "";
}

let current = null;
export const chatView = () => current ||= buildChat();
/** Has the chat check what the run waits with. It always answers; what it cannot check goes on as it is. */
export const checkRun = (detail, signal) => chatView().check(detail, signal);
export const followChat = () => current?.follow();
window.addEventListener("samuraiforge-work", ({ detail }) => {
  current?.changed(detail);
});

function buildChat() {
  const view = element("div", "display:flex;flex-direction:column;gap:6px;flex:1;min-height:0");
  let chat = { id: newId(), title: "", work: "", messages: [] };
  // `followed` is the work the chat last went to; `line` keeps changes of work in order
  let checking = null, loaded = false, followed = null, line = Promise.resolve(), later = [], results = [];
  let busy = null, attached = [], judging = false, awaiting = null, landed = null, guide = {};
  // what the newest reply changed in the workflow
  let altered = null;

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
  const askFirst = toggle("Ask me first", "Before it changes the workflow, the chat says what it would do and asks what is unclear. Answer, or just say yes, and it does it.", ASK_KEY);
  const think = toggle("Think first", "Slower, better for planning.", THINK_KEY);
  const list = element("div", "flex:1;min-height:120px;overflow-y:auto;display:flex;flex-direction:column;gap:8px;padding:4px 2px;user-select:text");
  const status = element("div", "font-size:11px;color:#9fc7e4;min-height:14px;flex:1;min-width:0;overflow-wrap:anywhere"), foot = element("div", "display:flex;gap:6px;align-items:flex-start");
  const again = element("button", `${BOX};cursor:pointer;display:none;font-size:11px;padding:3px 8px;white-space:nowrap`, { type: "button", textContent: "↻ Retry", title: "Answer your last message again, with the model and switches set now. The old answer goes, and what it changed in the workflow is taken back first." });
  const judge = element("button", `${BOX};cursor:pointer;font-size:11px;padding:3px 8px;white-space:nowrap`, { type: "button", textContent: "Check result", title: "On: your next message takes this workflow's newest finished picture or video along, with the prompt it was made from and the references, and asks what came out well and what to change. Write what you want looked at, or send it empty." });
  foot.append(status, judge, again);
  const tray = element("div", "display:none;gap:4px;flex-wrap:wrap");
  const input = element("textarea", `${BOX};flex:1;min-width:0;resize:vertical;min-height:58px`, { placeholder: "Ask anything. Enter sends, Shift+Enter makes a new line.", rows: 3 });
  const picker = element("input", "display:none", { type: "file", accept: "image/*", multiple: true });
  const attach = element("button", `${BOX};cursor:pointer`, { type: "button", textContent: "Picture", title: "Attach a picture. You can also paste or drop one." });
  const send = element("button", `${BOX};cursor:pointer;background:#2d6da3;color:#fff`, { type: "button", textContent: "Send" });

  const top = element("div", "display:flex;gap:4px"), switches = element("div", "display:flex;gap:14px;flex-wrap:wrap;font-size:12px"), bottom = element("div", "display:flex;gap:4px"), side = element("div", "display:flex;flex-direction:column;gap:4px");
  top.append(chats, fresh, remove);
  switches.append(work.holder, askFirst.holder, think.holder);
  side.append(attach, send);
  bottom.append(input, side, picker);
  view.append(top, picks, switches, list, foot, tray, bottom);

  // a picture grows its bubble by up to 220 px once it has loaded
  const atEnd = (slack = 60) => list.scrollHeight - list.scrollTop - list.clientHeight < slack;

  const lastAsk = () => chat.messages.findLastIndex((message) => message.role === "user" && !message.kind);
  const offerRetry = () => { judge.style.display = busy ? "none" : ""; again.style.display = !busy && lastAsk() >= 0 ? "" : "none"; };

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
      const spoken = message.role === "assistant" ? withoutCalls(answer.replace(/```(?:action|json|tool)?[ \t]*\n\s*\{[\s\S]*$/, "")) : message.shown ?? message.text;
      paintText(body, spoken);
      box.style.display = spoken || thinking || message.pictures?.length ? "" : "none";
    };
    box.paint();
    return box;
  }

  /** Puts a message into a chat, which need not be the one on screen. */
  function add(message, target = chat) {
    target.messages.push(message);
    if (target !== chat) return { paint() {} };
    const follow = atEnd();
    const box = bubble(message);
    list.append(box);
    if (follow || message.role === "user") list.scrollTop = list.scrollHeight;
    return box;
  }

  function redraw() {
    list.replaceChildren(...chat.messages.map(bubble));
    if (!chat.messages.length) list.append(element("div", "opacity:.6;padding:10px", { textContent: "Ask for ideas, have a prompt reworded, or switch on “Work on my workflow” and say what you want to make." }));
    list.scrollTop = list.scrollHeight;
    offerRetry();
  }

  async function savedChats() {
    const response = await api.fetchApi("/samuraiforge/chat/chats");
    return response.ok ? (await response.json()).chats : [];
  }

  async function fillChats() {
    const saved = await savedChats();
    chats.replaceChildren(...(saved.some((entry) => entry.id === chat.id) ? [] : [new Option(chat.title || "New chat", chat.id)]), ...saved.map((entry) => new Option((entry.work ? `${entry.work.slice(entry.work.indexOf("/") + 1).split("#")[0]} · ` : "") + (entry.title || "Untitled"), entry.id)));
    chats.value = chat.id;
  }

  async function save(target = chat) {
    if (!target.messages.length) return;
    if (target === chat) localStorage.setItem(OPEN_KEY, target.id);
    const response = await api.fetchApi("/samuraiforge/chat/chats", { method: "POST", body: JSON.stringify({ id: target.id, title: target.title, work: target.work, model: model.value, messages: target.messages.filter((message) => message.kind !== "nudge") }) });
    if (!response.ok) status.textContent = "This chat could not be saved.";
    await fillChats();
  }

  async function open(id) {
    const response = await api.fetchApi(`/samuraiforge/chat/chats?id=${encodeURIComponent(id)}`);
    if (!response.ok) return;
    const saved = await response.json();
    chat = { id, title: saved.title, work: saved.work || "", messages: saved.messages };
    altered = null;
    seen.clear();
    localStorage.setItem(OPEN_KEY, id);
    redraw();
    await fillChats();
  }

  function begin() {
    chat = { id: newId(), title: "", work: "", messages: [] };
    altered = null;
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
    if (type === "renamed") {
      if (followed === from) followed = work;
      if (chat.work === from) chat.work = work;
      return fillChats();
    }
    if (type === "load" && work === followed) return;
    followed = work;
    if (type === "new") return begin();
    if (type === "copy") {
      // the first save takes the conversation along; a copy of a saved work starts with an empty one
      if (from) return begin();
      if (chat.work && !chat.work.startsWith(FLOW) || !chat.messages.length) return;
      chat.work = work;
      return save();
    }
    if (work && chat.work === work) return;
    const own = work && (await savedChats()).find((entry) => entry.work === work);
    if (own) return open(own.id);
    if (chat.messages.length && (chat.work || type === "open")) return begin();
  }
  /** Goes to the chat of a workflow that was just loaded. */
  function arrive() {
    if (!loaded) return;
    loaded = false;
    changed({ type: "load" });
  }
  function changed(detail) {
    if (busy) { later.push(detail); return; }
    line = line.then(() => follow(detail)).catch((error) => { status.textContent = error.message; });
  }

  // only the newest pictures go along: each one takes about a thousand tokens
  const outside = () => model.value.startsWith("api: ");
  const keptPictures = () => outside() ? 8 : 3;
  // a local model without its vision file is tagged so in the list; an API model that cannot see gets a note from the server side
  let apis = {};
  const eyes = () => outside() ? sight(apis[model.value.slice(5)]) : /vision/i.test(model.value) ? "pictures" : "text";
  const sees = () => eyes() !== "text";
  const EYES = { video: "You can look at pictures and watch videos, without their sound.", pictures: "You can look at pictures. A video comes to you as four of its frames.", text: "You cannot see pictures or videos; go by the descriptions and say so when asked to look." };

  /** Shows the model the references it has not seen, so it writes from them and not from their names. */
  async function lookFirst(target, why, limit = keptPictures(), tell = " Start your answer with one short line for each: its number and what you see in it, the person or thing, its colours and what stands out.") {
    if (!sees()) return false;
    if (target === chat) status.textContent = "Looking at the references…";
    const shots = await unseenReferences(limit, target.seen);
    if (!shots.length) return false;
    const names = shots.map((shot) => shot.label).join(", ");
    add({ role: "user", kind: "action", text: `[${why} Attached in this order: ${names}.${tell}]`, shown: `✓ Looked at ${names}`, pictures: shots.map((shot) => shot.picture), videos: shots.map((shot) => shot.video) }, target);
    return true;
  }

  const rulesOf = (source) => JSON.stringify(promptKind(source));
  /** Has the model read how a prompt for this workflow is written before it writes one. A local model has no room for a template it does not have to follow itself. */
  async function rulesFirst(target, source) {
    const kind = promptKind(source);
    if (!["idea", "raw"].includes(kind.source) || target.rules === rulesOf(source) || (kind.source === "idea" && !outside())) return false;
    add({ role: "user", kind: "action", text: `[Nothing was changed yet: read how the text is written here, then write all of these actions again by it.]\n\n${await promptRules(source)}`, shown: "✓ Read the prompt rules of this workflow" }, target);
    target.rules = rulesOf(source);
    return true;
  }

  // the system prompt, the open workflow and the messages of this one chat: nothing else is sent
  function wire(target, request, asked, mode) {
    // a video costs several pictures: the newest two go whole, older ones as their still
    let left = keptPictures(), whole = eyes() === "video" ? 2 : 0;
    // the result being judged always goes whole
    const judged = whole ? target.messages.findLast((message) => message.judged) : null;
    const messages = [...target.messages].reverse().map((message) => {
      const text = message.role === "assistant" ? split(message.text).answer : message.text;
      const seen = (message.pictures || []).slice(0, Math.max(0, left));
      left -= seen.length;
      const content = seen.length ? [{ type: "text", text: text || "Look at this picture." }, ...seen.map((url, index) => (message.videos?.[index] && (message === judged || whole-- > 0) ? { type: "video", file: message.videos[index], still: url } : { type: "image_url", image_url: { url } }))] : text;
      return { role: message.role, content };
    }).reverse();
    // a small model forgets the rest of a longer request once results come in
    const last = messages[messages.length - 1];
    const reminder = request && `\n\n[The user's request was: "${request}". If a part of it is not done yet, do the next part now. If all of it is done, say so shortly.]`;
    if (reminder && typeof last.content === "string") last.content += reminder;
    else if (reminder) last.content[0].text += reminder;
    const persona = `${guide.persona}\n- ${EYES[eyes()]}`;
    const system = mode === "review" ? `${persona}\n\n${guide.review}` : work.box.checked && packNodes().length ? `${persona}\n\n${instructions(guide, asked, mode === "ask")}` : persona;
    return [{ role: "system", content: system }, ...messages];
  }

  async function reply(target, signal, request, asked, mode) {
    const message = { role: "assistant", text: "" };
    await learnLoras();
    const messages = wire(target, request, asked, mode), box = add(message, target);
    const response = await api.fetchApi("/samuraiforge/chat/turn", { method: "POST", signal, body: JSON.stringify({ model: model.value, messages, options: { thinking: think.box.checked, temperature: mode === "review" ? 0.2 : work.box.checked ? 0.4 : 0.8, max_tokens: outside() ? 8192 : think.box.checked ? 6144 : 3072 } }) });
    if (!response.ok) throw new Error((await response.json()).error || "The chat did not answer.");
    const reader = response.body.getReader(), decoder = new TextDecoder();
    let rest = "", ended = "", drawn = 0, doing = outside() ? "The model is thinking…" : "Loading the model…";
    const since = Date.now();
    const tell = () => { if (target !== chat) return; const seconds = Math.round((Date.now() - since) / 1000); status.textContent = seconds > 2 ? `${doing} ${seconds} s` : doing; };
    tell();
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      rest += decoder.decode(value, { stream: true });
      const lines = rest.split("\n");
      rest = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.type === "text") { message.text += event.text; doing = "Writing…"; tell(); }
        else if (event.type === "status") { doing = event.text; tell(); }
        else if (event.type === "error") throw new Error(event.text);
        else if (event.type === "wait") tell();
        else ended = event.type;
      }
      if (Date.now() - drawn > 80) {
        const follow = atEnd();
        box.paint();
        if (follow) list.scrollTop = list.scrollHeight;
        drawn = Date.now();
      }
    }
    box.paint();
    if (ended === "stopped" && target === chat) status.textContent = "Stopped: a run took the GPU.";
    return { message, ended };
  }

  function tellResult(action, done, here) {
    add({ role: "user", kind: "action", text: `[Result of ${action.tool || "the action"}] ${done.text}`, shown: done.quiet ? "" : `${done.failed ? "✕" : "✓"} ${done.shown || done.text.slice(0, 220)}`, ...(done.picture ? { pictures: [done.picture], videos: [done.video || ""] } : {}) }, here);
    return done;
  }
  async function act(action, here, changes, text) {
    const done = await perform(action, changes, text);
    if (action.tool === "prompt_rules" && !done.failed) here.rules = rulesOf();
    return tellResult(action, done, here);
  }

  /** Answers a message. `judged` marks one that shows a finished result; what it was made from is not a request. */
  async function ask(text, { pictures = [], videos, shown, judged } = {}) {
    arrive();
    await line;
    if (busy) return;
    // the same workflow saved under another name keeps its chat
    const now = openWork();
    if (now !== followed && [now, followed].every((work) => work?.startsWith(FLOW))) {
      if (chat.work === followed) chat.work = now;
      followed = now;
    }
    // a word to the checker starts a chat of its own: the next check writes the old one anew
    if (chat.id.startsWith(CHECK)) chat = { ...chat, id: newId(), messages: [...chat.messages] };
    const here = chat, controller = new AbortController(), changes = new Changes();
    if (!here.messages.length) list.replaceChildren();
    here.work ||= openWork();
    here.title ||= (shown ?? text).split("\n")[0].slice(0, 60) || "Picture";
    add({ role: "user", text, ...(shown !== undefined ? { shown } : {}), ...(pictures.length ? { pictures } : {}), ...(videos ? { videos } : {}), ...(judged ? { judged } : {}) }, here);
    busy = controller;
    if (judged) text = JUDGE;
    altered = changes;
    offerRetry();
    send.textContent = "Stop";
    // saved along the way, so a reload in the middle keeps what was said and done so far
    save(here);
    let note = "", nudged = false, last = "";
    // the answer to its questions goes on with the request they were about
    const before = here.messages.slice(0, -1), question = before.findLast((message) => message.role === "assistant"), earlier = before.findLast((message) => message.role === "user" && !message.kind);
    const answers = Boolean(question?.asks && earlier), asking = work.box.checked && askFirst.box.checked && !answers;
    // "yes, go" means the changes here, not the run
    if (answers) text = `${earlier.text}\n${text.replace(/\bgo\b( ahead| on| for it)?[.! ]*$/i, "").trim() || "yes"}`;
    try {
      // a local model needs the GPU the run is using; an API model can talk meanwhile
      if (awaiting && !outside()) {
        status.textContent = "Waiting for the run to finish…";
        await new Promise((done, stop) => { landed = done; controller.signal.addEventListener("abort", () => stop(new DOMException("", "AbortError"))); });
      }
      if (judged && work.box.checked) {
        // whatever was shown earlier in the talk may no longer be among the pictures that go along
        seen.clear();
        await lookFirst(here, "The references it was made from, to compare the result with.", keptPictures() - 1, "");
      } else if (work.box.checked && WANTS_WORK.test(text)) await lookFirst(here, "The references as they are now, for you to look at before you write.");
      for (let step = 0; step < MAX_STEPS; step++) {
        const { message, ended } = await reply(here, controller.signal, step && here.messages[here.messages.length - 1].kind !== "nudge" ? text : "", text, asking ? "ask" : "");
        if (asking && ended === "done") {
          const { answer } = split(message.text), planned = readActions(answer);
          if (planned.length && planned.every(onlyReads) && step < MAX_STEPS - 1) {
            for (const action of planned) await act(action, here, changes, text);
            continue;
          }
          // it went ahead all the same: nothing is done, and its plan becomes the question
          if (planned.length) message.text = `${withoutCalls(answer.replace(/```[\s\S]*$/, ""))}\n\nShall I go ahead and change the workflow like this?`.trim();
          message.asks = /\?/.test(message.text);
          break;
        }
        let actions = work.box.checked && ended === "done" ? readActions(split(message.text).answer) : [];
        // the same actions again bring the same results again
        const same = JSON.stringify(actions);
        if (actions.length && same === last) { actions = []; message.text = ""; }
        last = same;
        if (!actions.length && ended === "done" && work.box.checked && !nudged && (changes.before.size || WANTS_WORK.test(text))) {
          // a small model talks about a change, or forgets a part of it: ask once, out of sight
          nudged = true;
          here.messages.push({ role: "user", kind: "nudge", text: check(text, changes.before.size > 0), shown: "" });
          continue;
        }
        if (!actions.length) { note = ended === "stopped" ? status.textContent : ""; break; }
        // what was written without looking is written again, in one go, so prompt and descriptions fit the pictures
        const wording = actions.find(writesPrompt), read = wording && await rulesFirst(here, wording.values?.source);
        if ((actions.some(writes) && await lookFirst(here, "Nothing was changed yet: look at the references first, then write all of these actions again, from what the pictures show.")) || read) { last = ""; continue; }
        let queued = false, open = false;
        for (const action of actions) {
          status.textContent = `${action.tool || "action"}…`;
          // a run waits for whatever was sent back for correction before it
          const done = open && action.tool === "run_workflow" ? tellResult(action, { text: "Not run yet: first correct what was not changed above, then run it.", quiet: true }, here) : await act(action, here, changes, text);
          open ||= Boolean(done.failed);
          queued ||= Boolean(done.ends);
        }
        await save(here);
        if (queued) { awaiting = here; note = "The run is queued; its result shows here."; break; }
        if (step === MAX_STEPS - 1) note = "Stopped after many steps. Say “go on” to continue.";
      }
    } catch (error) {
      note = error.name === "AbortError" ? "Stopped." : error.message;
    }
    // after changes the answer to the silent check is the summary, and it takes the place of the shorter answer before it
    const said = (message) => message?.role === "assistant" && !readActions(split(message.text).answer).length;
    const at = here.messages.findLastIndex((message) => message.kind === "nudge"), summary = here.messages[at + 1];
    if (changes.before.size && said(summary) && here.messages.length === at + 2 && split(summary.text).answer.length > 12) here.messages.splice(said(here.messages[at - 1]) ? at - 1 : at, said(here.messages[at - 1]) ? 2 : 1);
    // the silent check and a plain answer to it are not part of the talk
    here.messages = here.messages.filter((message, index, all) => message.kind !== "nudge" && (message.role !== "assistant" || message.text) && !(all[index - 1]?.kind === "nudge" && !readActions(split(message.text).answer).length));
    redraw();
    busy = null;
    offerRetry();
    send.textContent = "Send";
    status.textContent = note;
    if (changes.before.size) {
      const row = element("div", "display:flex;gap:6px"), run = element("button", `${BOX};cursor:pointer;font-size:11px`, { type: "button", textContent: "Run workflow" });
      run.addEventListener("click", () => { awaiting = here; status.textContent = "The run is queued; its result shows here."; app.queuePrompt(0, 1); });
      const undo = element("button", `${BOX};cursor:pointer;align-self:flex-start;font-size:11px`, { type: "button", textContent: "Undo these workflow changes" });
      undo.addEventListener("click", () => {
        changes.undo();
        row.remove();
        add({ role: "user", kind: "action", text: "[The user took your last workflow changes back.]", shown: "Workflow changes undone." }, here);
        save(here);
      });
      row.append(undo, ...(awaiting ? [] : [run]));
      list.append(row);
      list.scrollTop = list.scrollHeight;
    }
    await save(here);
    settled();
  }
  // what came in while the model was answering
  function settled() {
    for (const arrived of results.splice(0)) arrived();
    for (const detail of later.splice(0)) changed(detail);
  }

  /** A check talks in a chat of its own, one for each run: it reads no other conversation and adds to none. */
  async function checkFor(detail, signal) {
    const asIs = (said) => ({ verdict: "ok", detail, said: `Chat check: ${said}` });
    view.load();
    await line;
    if (!outside()) return asIs("not done, it needs an API model picked in the chat.");
    const name = checkLabel(detail), work = openWork(), about = work.slice(work.indexOf("/") + 1).split("#")[0];
    const here = checking ||= { id: CHECK + [...work].reduce((sum, letter) => (sum * 31 + letter.codePointAt(0)) >>> 0, 7).toString(36).padStart(7, "0"),
      title: `Check${about ? ` of ${about}` : ""}`, work: "", messages: [], seen: new Set() };
    let outcome = null, note = "";
    try {
      if (detail.stage === "edit") forgetRoles(here.seen);
      await lookFirst(here, "The video's references, to check the plan and the prompts against.", keptPictures(), "");
      add({ role: "user", kind: "action", text: checkRequest(detail), shown: `⏸ The run waits: checking ${name}` }, here);
      for (let attempt = 0; !outcome && attempt < 3; attempt++) {
        const { message } = await reply(here, signal, "", "", "review"), { answer } = split(message.text);
        try {
          outcome = { ...decide(detail, readActions(answer)), said: answer.replace(/```[\s\S]*$/, "").trim() };
        } catch (error) {
          note = error.message;
          add({ role: "user", kind: "action", text: `[Your answer could not be used: ${error.message} Answer again, with one check action.]`, shown: "" }, here);
        }
      }
    } catch (error) {
      note = error.name === "AbortError" ? "stopped." : error.message;
    }
    here.messages = here.messages.filter((message) => message.role !== "assistant" || message.text);
    const done = { ok: "approved", fix: "corrected", rewrite: `sent back: ${outcome?.reason}` }[outcome?.verdict];
    here.messages.push({ role: "user", kind: "action", text: `[${name}: ${done || "used as it was, unchecked"}.]`, shown: done ? `✓ ${name[0].toUpperCase()}${name.slice(1)}: ${done}` : `✕ Not checked (${note}) The run goes on with ${name} as it is.` });
    await save(here);
    // shown as it grows when it is the one on screen
    if (chat.id === here.id && !busy) { chat = { ...here, messages: [...here.messages] }; redraw(); }
    if (!busy) status.textContent = `${done ? "✓" : "✕"} ${name[0].toUpperCase()}${name.slice(1)}: ${done ? done.split(":")[0] : "not checked"}. More in the chat “${here.title}”.`;
    return outcome ? { ...outcome, said: `Chat check, ${done}${outcome.said ? `: ${outcome.said}` : "."}` } : asIs(`not done (${note})`);
  }

  async function retry() {
    await line;
    const index = lastAsk();
    if (busy || index < 0) return;
    const { text, ...rest } = chat.messages[index];
    // the pictures it was shown go with the old answer
    seen.clear();
    altered?.undo();
    // a run the old answer queued goes on, but its result is not part of the new one
    if (awaiting?.id === chat.id) awaiting = null;
    chat.messages = chat.messages.slice(0, index);
    redraw();
    await ask(text, rest);
  }

  function judgeWith(on) {
    judging = on;
    judge.style.background = on ? "#2f5d86" : "";
    judge.textContent = on ? "✓ Check result" : "Check result";
  }

  function toggleJudge() {
    if (!judging && !sees()) { status.textContent = "This model cannot see. Pick one with vision, or an API profile that sees."; return; }
    judgeWith(!judging);
    status.textContent = judging ? "The newest result goes with your next message: write what to look at, or send it as it is." : "";
    input.focus();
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
    if (!text && !pictures.length && !judging) return;
    let result = null;
    if (judging) {
      status.textContent = "Opening the newest result…";
      try { result = await lastResult(); } catch (error) { status.textContent = error.message; return; }
      judgeWith(false);
    }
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
    if (result) {
      // what the user says about the result leads; the usual check follows it
      told = `${text ? `${told}\n\nWith that first: ` : ""}${JUDGE}\n\n${work.box.checked ? "" : `${guide.result}\n\n`}[${result.text}]`;
      await ask(told, { pictures: [result.picture, ...pictures.map((entry) => entry.url)], videos: [result.video || "", ...pictures.map(() => "")],
                        shown: text ? `Check the newest result: ${text}` : "Check the newest result", judged: true });
      return;
    }
    await ask(told, { pictures: pictures.map((entry) => entry.url), shown: told === text ? undefined : text });
  }

  send.addEventListener("click", submit);
  again.addEventListener("click", retry);
  judge.addEventListener("click", toggleJudge);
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
    if (awaiting?.id === chat.id) awaiting = null;
    await api.fetchApi(`/samuraiforge/chat/chats?id=${encodeURIComponent(chat.id)}`, { method: "DELETE" });
    fresh.click();
  });
  chats.addEventListener("change", () => { const id = chats.value; if (busy) chats.value = chat.id; else line = line.then(() => open(id)).catch((error) => { status.textContent = error.message; }); });
  model.addEventListener("change", () => localStorage.setItem(MODEL_KEY, model.value));

  // the file the current run has finished with so far
  let made = null;
  api.addEventListener("executed", (event) => {
    const { node, output } = event.detail || {};
    made = finalOf({ [node]: output }, (id) => app.graph?.getNodeById(id)?.type || "") || made;
  });
  const finished = async (text, file) => {
    if (!awaiting) return;
    if (busy && outside()) { results.push(() => finished(text, file)); return; }
    // the result belongs to the chat that asked for the run, whichever is open by now
    const target = awaiting.id === chat.id ? chat : awaiting;
    awaiting = null;
    let shot = null;
    try { if (file) shot = await shotOf(file); } catch { /* a file that is gone */ }
    add({ role: "user", kind: "action", text: `[${text}${shot ? ` Its result is attached: ${shot.words}.` : ""}]`, shown: text, ...(shot ? { pictures: [shot.picture], videos: [shot.video || ""] } : {}) }, target);
    status.textContent = "";
    save(target);
    landed?.();
    landed = null;
  };
  api.addEventListener("execution_start", () => { checking = null; made = null; });
  api.addEventListener("execution_success", () => finished("The run finished.", made));
  api.addEventListener("execution_error", (event) => finished(`The run failed: ${event.detail?.exception_message || "see the console"}`));
  api.addEventListener("execution_interrupted", () => finished("The run was stopped."));

  async function start() {
    const response = await api.fetchApi("/samuraiforge/chat/models");
    if (!response.ok) { status.textContent = "Restart ComfyUI to use the chat."; return; }
    const { local, default: usual, api: profiles, guide: sections } = await response.json();
    guide = sections;
    const fill = (entries, wanted) => {
      model.replaceChildren(...local.map((option) => new Option(option.replace(/^\[gguf\]\s*/, ""), option)), ...Object.entries(apis = entries).map(([name, entry]) => new Option(`API: ${name} (sees ${sightWords(entry)})`, `api: ${name}`)));
      model.value = [...model.options].some((option) => option.value === wanted) ? wanted : usual;
      if (!model.value) model.selectedIndex = 0;
    };
    fill(profiles, localStorage.getItem(MODEL_KEY));
    window.addEventListener(CHANGED, ({ detail }) => {
      const now = detail.renamed && model.value === `api: ${detail.renamed}` ? `api: ${detail.saved}` : model.value;
      fill(detail.profiles, now);
      localStorage.setItem(MODEL_KEY, model.value);
    });
    const last = localStorage.getItem(OPEN_KEY);
    if (last) await open(last);
    followed = null;
    await follow({ type: "load" });
    redraw();
    await fillChats();
  }
  redraw();
  let started = false;
  view.load = () => { if (!started) { started = true; line = start(); } };
  view.changed = (detail) => {
    // the chat of the open work is found when the tab is first shown
    if (started) changed(detail);
  };
  view.check = checkFor;
  view.follow = () => {
    if (!started) return;
    // the page still names the workflow before this one while the new one loads
    loaded = true;
    setTimeout(arrive, 400);
  };
  return view;
}

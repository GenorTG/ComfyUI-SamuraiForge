// Long H3 videos: part cards on the Parts node, a run name button on Sequence, and the review of each part.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { checkRun } from "./samuraiforge_chat.js";
import { checkable, checkReply } from "./samuraiforge_check.js";

const PARTS = "SAMURAI_V2_H3_PARTS";
const SEQUENCE = "SAMURAI_V2_H3_SEQUENCE";
const FIELD = "background:var(--comfy-input-bg,#333);color:var(--input-text,#ddd);border:1px solid var(--border-color,#555);border-radius:4px;font:12px sans-serif;box-sizing:border-box";
const BUTTON = FIELD + ";cursor:pointer;padding:3px 9px";

const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
function element(tag, style = "", props = {}) {
  const result = Object.assign(document.createElement(tag), props);
  result.style.cssText = style;
  return result;
}
function button(label, title, action, style = BUTTON) {
  const result = element("button", style, { textContent: label, title, type: "button" });
  result.addEventListener("click", action);
  return result;
}
export const newSeed = () => String(Math.floor(Math.random() * 2 ** 48));

// seeds are kept as text: a 64-bit seed does not survive a browser number
export function readParts(text) {
  const parts = JSON.parse(text.replace(/("seed"\s*:\s*)(\d+)/g, '$1"$2"'));
  if (!Array.isArray(parts) || parts.some((part) => !part || typeof part !== "object" || Array.isArray(part))) throw new Error("not a list of parts");
  return parts;
}

function partCards(node) {
  const store = widget(node, "parts_json");
  const story = widget(node, "story");
  if (story?.element) story.element.placeholder = "Story: what holds for every part (who is who, the look, the place)";
  const frame = element("div", "position:relative;width:100%;height:100%;min-width:0;overflow:hidden;contain:layout paint");
  const root = element("div", "position:absolute;inset:0;display:flex;flex-direction:column;gap:6px;overflow:auto;color:var(--input-text,#ddd);font:12px sans-serif");
  frame.append(root);
  frame.addEventListener("pointerdown", (event) => event.stopPropagation());
  frame.addEventListener("wheel", (event) => event.stopPropagation());
  let parts = [];
  let raw = false;
  const showRaw = (shown) => {
    raw = shown;
    store.hidden = !shown;
    store.options = { ...(store.options || {}), hidden: !shown };
    store.computeSize = shown ? undefined : () => [0, -4];
    if (store.element) store.element.style.display = shown ? "" : "none";
    node.setDirtyCanvas?.(true, true);
  };
  const save = () => {
    node.graph?.beforeChange();
    store.value = JSON.stringify(parts);
    node.graph?.afterChange();
  };
  const total = element("span", "opacity:.7;margin-left:auto");
  const count = () => {
    const seconds = parts.reduce((sum, part) => sum + (Number(part.seconds ?? 5) || 0), 0);
    total.textContent = `${parts.length} part${parts.length === 1 ? "" : "s"}, ${Math.round(seconds * 10) / 10} s`;
  };
  const edit = (action) => { action(); save(); render(); };

  function card(part, index) {
    const box = element("div", "display:flex;flex-direction:column;gap:4px;padding:6px;border:1px solid var(--border-color,#555);border-radius:6px;flex:none");
    const top = element("div", "display:flex;gap:4px;align-items:center;flex-wrap:wrap");
    const seconds = element("input", FIELD + ";width:58px", { type: "number", min: 0.5, step: 0.5, value: part.seconds ?? "", placeholder: "5", title: "How long this part is" });
    seconds.addEventListener("input", () => { if (seconds.value === "") delete part.seconds; else part.seconds = Number(seconds.value); save(); count(); });
    const source = element("select", FIELD, { title: "Raw: your text is the prompt. Idea or action: the Writer Model writes it." });
    for (const [value, label] of [["", "as the Prompt node"], ["raw", "raw text"], ["idea", "idea (writer)"], ["action", "action (writer)"]]) source.append(new Option(label, value));
    source.value = part.source || "";
    source.addEventListener("change", () => { if (source.value) part.source = source.value; else delete part.source; save(); });
    const seed = element("input", FIELD + ";width:118px", { value: part.seed ?? "", placeholder: "seed: automatic", title: "Empty: from Sampling Settings. A number fixes this part's seed." });
    seed.addEventListener("input", () => {
      seed.value = seed.value.replace(/\D/g, "");
      if (seed.value) part.seed = seed.value; else delete part.seed;
      save();
    });
    const move = (by) => edit(() => parts.splice(index + by, 0, ...parts.splice(index, 1)));
    const up = button("↑", "Move earlier", () => move(-1));
    const down = button("↓", "Move later", () => move(1));
    up.disabled = index === 0;
    down.disabled = index === parts.length - 1;
    const remove = button("✕", "Remove this part", () => edit(() => parts.splice(index, 1)));
    remove.disabled = parts.length === 1;
    // one block, so a narrow node wraps these four together
    const order = element("span", "display:flex;gap:4px;margin-left:auto");
    order.append(up, down, button("⧉", "Duplicate", () => edit(() => parts.splice(index + 1, 0, { ...part }))), remove);
    const scene = element("label", "display:flex;gap:3px;align-items:center;cursor:pointer", {
      title: "Off: this part carries straight on from the one before, as one shot. On: it cuts to a new scene and takes no frames from it." });
    const cut = element("input", "", { type: "checkbox", checked: Boolean(part.new_scene) });
    cut.addEventListener("change", () => { if (cut.checked) part.new_scene = true; else delete part.new_scene; save(); });
    scene.append(cut, "new scene");
    if (index === 0) scene.style.display = "none";
    top.append(element("b", "", { textContent: `Part ${index + 1}` }), seconds, element("span", "opacity:.7", { textContent: "s" }), source, seed, scene,
      button("New take", "Give this part a new seed. With a run_name, this part and the ones continuing from it render again.", () => edit(() => { part.seed = newSeed(); })),
      order);
    const text = element("textarea", FIELD + ";width:100%;height:72px;resize:vertical;padding:5px", { value: part.text || "",
      placeholder: "What happens in this part. Empty uses the Prompt node's text." });
    text.addEventListener("input", () => { part.text = text.value; save(); });
    box.append(top, text);
    return box;
  }

  function render() {
    const keep = root.scrollTop;
    const bar = element("div", "display:flex;gap:6px;align-items:center;flex:none");
    bar.append(
      button("+ Add part", "Add a part at the end. Parts already saved under the run_name are kept.", () => { edit(() => parts.push({ text: "", seconds: parts.at(-1)?.seconds ?? 5 })); root.scrollTop = root.scrollHeight; }),
      button(raw ? "Back to cards" : "Edit as JSON", "The same list as text", () => { if (raw) load(); else { showRaw(true); render(); } }),
      total);
    try {
      count();
      root.replaceChildren(bar, ...(raw ? [element("div", "opacity:.7", { textContent: "Edit parts_json above, then go back to the cards." })] : parts.map(card)));
    } catch (error) { root.replaceChildren(bar, element("div", "", { textContent: error.message })); }
    root.scrollTop = keep;
  }

  function load() {
    try {
      parts = readParts(store.value);
      showRaw(false);
      render();
    } catch (error) {
      parts = [];
      showRaw(true);
      raw = true;
      root.replaceChildren(element("div", "color:#e88", { textContent: `parts_json cannot be read (${error.message}). Fix it above.` }),
        button("Show cards", "Read parts_json again", load));
    }
  }
  const callback = store.callback;
  store.callback = function () { const result = callback?.apply(this, arguments); if (!raw) load(); return result; };
  node.samuraiforgeLoadParts = load;
  load();
  return frame;
}

let panel = null;
function closeReview() { panel?.remove(); panel = null; }

function chime() {
  try {
    const context = new AudioContext();
    const tone = context.createOscillator(), gain = context.createGain();
    gain.gain.value = 0.06;
    tone.frequency.value = 660;
    tone.connect(gain).connect(context.destination);
    tone.start();
    tone.stop(context.currentTime + 0.18);
    tone.onended = () => context.close();
  } catch { /* a browser that blocks sound still shows the panel */ }
}

const answer = async (detail, values) => (await api.fetchApi("/samuraiforge/v2/review", { method: "POST",
  body: JSON.stringify({ node: detail.node, token: detail.token, ...values }) })).ok;

function popup(detail, width, place) {
  closeReview();
  panel = element("div", `position:fixed;${place};width:min(${width}px,94vw);max-height:94vh;overflow:auto;z-index:10010;display:flex;flex-direction:column;gap:8px;padding:14px;box-sizing:border-box;background:var(--comfy-menu-bg,#222);background-color:#1b2026;color:var(--input-text,#ddd);border:2px solid #4a90e2;border-radius:8px;box-shadow:0 6px 40px #000c;font:13px sans-serif`);
  panel.addEventListener("pointerdown", (event) => event.stopPropagation());
  panel.addEventListener("keydown", (event) => event.stopPropagation());
  const own = panel;
  const status = element("div", "color:#e88", { textContent: detail.notice || "" });
  const send = async (action, values = {}) => {
    if (!await answer(detail, { action, ...values })) { status.textContent = "The run is no longer waiting for this review."; return; }
    if (panel === own) closeReview();
  };
  if (detail.checked) panel.append(element("div", "order:-1;white-space:pre-wrap;max-height:120px;overflow:auto;flex:none;padding:7px 9px;border-radius:6px;background:#24445a", { textContent: detail.checked }));
  document.body.append(panel);
  return { status, send };
}

const ACCENT = BUTTON + ";background:#2a5d9a;color:#fff;padding:6px 14px";
const row = (...items) => { const result = element("div", "display:flex;gap:6px;flex-wrap:wrap;align-items:center;flex:none"); result.append(...items); return result; };
const area = (value, height, placeholder = "") => element("textarea", FIELD + `;width:100%;height:${height}px;min-height:44px;resize:vertical;padding:6px;flex:none;line-height:1.45`, { value, placeholder });
// what is usually wrong, worded so the writer is told how to put it right
const FAULTS = [
  ["Colours washed out", "the colours wash out: keep light, colour and contrast the same to the last frame, with no fade, glow or haze"],
  ["Jumps at the start", "it jumps where it begins: open on exactly the view, positions and motion the part before ended with"],
  ["Wrong camera", "the camera is wrong: say its distance and angle at the start, how it moves, and where it stops"],
  ["Action missing", "an asked action is missing: show every asked action step by step, in order"],
  ["Person changed", "a person changed: repeat the same face, hair, body and clothes for each person"],
  ["Place changed", "the place changed: keep the same objects in the same positions as before"],
  ["Too little happens", "too little happens: describe more physical steps, reactions and details of movement"],
  ["Too much happens", "too much is crammed in: keep fewer actions and give each the time it needs"],
];
// why a plan or prompt is wrong and how it should be, typed or picked, for the writer's next try
function criticism(label, action) {
  const text = element("textarea", FIELD + ";width:100%;height:52px;resize:vertical;padding:6px;flex:none", {
    placeholder: "What is wrong, and how it should be instead. The writer sees the rejected text with your words." });
  const chips = row(...FAULTS.map(([name, words]) => button(name, words, () => { text.value = text.value.trim() ? `${text.value.trim()}\n${words}` : words; })));
  const box = element("div", "display:flex;flex-direction:column;gap:5px;padding:8px;border:1px solid #fff2;border-radius:6px;flex:none");
  box.append(element("b", "", { textContent: "Not right? Say why, and have it written again" }), chips, text,
    row(button(label, "The writer gets the rejected text and your words", () => action(text.value))));
  return box;
}

// the whole video split into clips, before anything is rendered
function showPlan(detail) {
  const { status, send } = popup(detail, 960, "left:50%;top:50%;transform:translate(-50%,-50%)");
  const list = element("div", "display:flex;flex-direction:column;gap:8px;overflow:auto;min-height:0;flex:1 1 auto;max-height:54vh;padding-right:4px");
  const labelled = (label, value, height) => {
    const input = area(value || "", height);
    const holder = element("div", "display:flex;flex-direction:column;gap:2px;flex:none");
    holder.append(element("span", "opacity:.8;font-size:12px", { textContent: label }), input);
    list.append(holder);
    return input;
  };
  const shared = {
    about: labelled("What the video is about (the writer keeps this in mind)", detail.about, 50),
    characters: labelled("Characters: added to every part", detail.characters, 62),
    place: labelled("Place: added to every part", detail.place, 50),
    look: labelled("Light and look: added to every part", detail.look, 44),
    soundscape: labelled("Background sound (fills your soundscape when that is empty)", detail.soundscape, 44),
    music: labelled("Music (N/A for none)", detail.music, 44),
  };
  const references = Object.entries(detail.references || {}).map(([name, words]) => [name, labelled(`Reference "${name}" (fills its description when that is empty)`, words, 44)]);
  let start = 0;
  const clips = detail.parts.map((part, index) => {
    const text = area(part.text, 120), sound = area(part.sound || "", 44, "sound");
    const cut = element("input", "", { type: "checkbox", checked: Boolean(part.new_scene) });
    const label = element("label", "display:flex;gap:4px;align-items:center;cursor:pointer;margin-left:auto");
    label.append(cut, "cut to a new scene");
    if (!index) label.style.display = "none";
    const box = element("div", "display:flex;flex-direction:column;gap:4px;padding:8px;border:1px solid #fff2;border-radius:6px;flex:none");
    box.append(row(element("b", "", { textContent: `Part ${index + 1}` }), element("span", "opacity:.7", { textContent: `${start.toFixed(1)} s to ${(start + part.seconds).toFixed(1)} s` }), label), text, sound);
    start += part.seconds;
    list.append(box);
    return () => {
      const result = { ...part, text: text.value, sound: sound.value, new_scene: cut.checked };
      if (!result.sound) delete result.sound;
      if (!result.new_scene) delete result.new_scene;
      return result;
    };
  });
  const accepted = () => ({ ...Object.fromEntries(Object.entries(shared).map(([name, input]) => [name, input.value.trim()])),
    references: Object.fromEntries(references.map(([name, input]) => [name, input.value.trim()])), parts: clips.map((read) => read()) });
  panel.append(element("b", "font-size:15px", { textContent: `The plan: ${detail.parts.length} parts, ${start.toFixed(1)} s` }),
    element("div", "opacity:.7", { textContent: "Nothing is rendered yet. Edit anything, then accept it." }), list,
    criticism("Plan it again", (change) => send("rewrite", { change })),
    row(button("Accept this plan", "Go on to the first part", () => send("approve", { plan: accepted() }), ACCENT),
      button("Cancel", "Stop without rendering", () => send("cancel"))), status);
}

// one clip's written prompt, before it renders
function showPrompt(detail) {
  const { status, send } = popup(detail, 820, "left:50%;top:50%;transform:translate(-50%,-50%)");
  const text = area(detail.text, 280);
  const answers = row(button("Generate this part", "Render the prompt as it reads here", () => send("render", { text: text.value }), ACCENT),
    button("Generate all without asking", "Render this and stop showing prompts", () => send("render_all", { text: text.value })),
    button("Stop here", "Finish the video with the parts made so far. Queue again to go on.", () => send("stop")));
  panel.append(element("b", "font-size:15px", { textContent: `Part ${detail.index + 1} of ${detail.total}: about to generate` }),
    element("div", "opacity:.8;white-space:pre-wrap;max-height:90px;overflow:auto;flex:none", { textContent: detail.beat }), text,
    ...(detail.can_rewrite ? [criticism("Write it again", (change) => send("rewrite", { change }))] : []),
    answers, status);
}

// a rendered clip
function showTake(detail) {
  const { status, send } = popup(detail, 660, "right:16px;bottom:16px");
  status.textContent = detail.notice;
  const video = element("video", "width:100%;max-height:44vh;background:#000;border-radius:6px", { controls: true, loop: true, autoplay: true,
    src: api.apiURL(`/view?${new URLSearchParams({ filename: detail.video.filename, subfolder: detail.video.subfolder, type: detail.video.type })}`) });
  const text = area(detail.text, 150);
  const seed = element("input", FIELD + ";width:180px;padding:4px", { value: detail.seed });
  seed.addEventListener("input", () => { seed.value = seed.value.replace(/\D/g, ""); });
  const render = (value) => {
    if (!seed.value) { status.textContent = "Enter a seed."; return; }
    send("render", { text: text.value, seed: value });
  };
  const last = detail.index + 1 === detail.total;
  const keep = row(button(last ? "Approve" : "Approve, make the next", "Keep this take and go on", () => send("approve"), ACCENT));
  if (!last) keep.append(button("Approve all remaining", "Keep this take and run the rest without asking", () => send("approve_all")),
    button("Approve and stop here", "Keep this take and finish the video with the parts so far. Queue again to go on.", () => send("stop")));
  const redo = row(button("Try another seed", "Same prompt, new seed", () => render(newSeed())),
    button("Render my changes", "Render the prompt and seed as they are written here", () => render(seed.value)));
  redo.append(element("span", "opacity:.7;margin-left:auto", { textContent: "seed" }), seed);
  panel.append(element("b", "", { textContent: `Part ${detail.index + 1} of ${detail.total}` }),
    ...(detail.index ? [element("div", "opacity:.7;font-size:12px", { textContent: "The video starts with the end of the previous part, so you can judge the join." })] : []),
    video, status, keep, text, redo, ...(detail.can_rewrite ? [criticism("Write a better prompt and render again", (change) => send("rewrite", { change }))] : []));
}

let checking = null;
const stopCheck = () => { checking?.abort(); checking = null; };

// the chat reads it first when the Director says so; what it sends back or decides alone needs no window
async function review(detail) {
  closeReview();
  if (checkable(detail)) {
    stopCheck();
    const own = checking = new AbortController();
    const result = await checkRun(detail, own.signal);
    // the run ended, or asks something newer by now
    if (own.signal.aborted) return;
    checking = null;
    // what the check said goes with the answer, for the run's log
    if (result.verdict === "rewrite" || !detail.ask_user) { await answer(detail, { ...checkReply(result), checked: result.said || "" }); return; }
    detail = { ...result.detail, checked: result.said };
  }
  showReview(detail);
  chime();
}

function showReview(detail) {
  ({ plan: showPlan, prompt: showPrompt }[detail.stage] || showTake)(detail);
}

app.registerExtension({
  name: "Samurai Forge.H3Long",
  async setup() {
    api.addEventListener("samuraiforge.v2.review", (event) => review(event.detail));
    for (const name of ["execution_success", "execution_error", "execution_interrupted"]) api.addEventListener(name, () => { stopCheck(); closeReview(); });
    // a reloaded page picks up the part that is still waiting
    const client = api.clientId || sessionStorage.getItem("clientId") || "";
    const reply = await api.fetchApi(`/samuraiforge/v2/review?client=${encodeURIComponent(client)}`);
    if (reply.ok) { const [waiting] = await reply.json(); if (waiting) review(waiting); }
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== PARTS && nodeData.name !== SEQUENCE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      if (nodeData.name === PARTS) {
        this.addDOMWidget("part_cards", "samuraiforge_v2", partCards(this), { serialize: false, getMinHeight: () => 320 });
        this.setSize([Math.max(this.size[0], 660), Math.max(this.size[1], 660)]);
      } else {
        const name = widget(this, "run_name");
        const fresh = this.addWidget("button", "New run name", null, () => {
          const now = new Date(), two = (value) => String(value).padStart(2, "0");
          name.value = `video ${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} ${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
          name.callback?.(name.value);
          this.setDirtyCanvas(true, true);
        }, { serialize: false });
        fresh.serialize = false;
      }
      return result;
    };
    if (nodeData.name !== PARTS) return;
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      this.samuraiforgeLoadParts?.();
      return result;
    };
  },
});

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { upload, viewUrl } from "./samuraiforge_refs.js";
import { createFlow, listFlows, listTemplates, openFlow, saveFlow, showFlow } from "./samuraiforge_flows.js";
import { h3Size, pictureSize } from "./samuraiforge_format_v2.js";
import { keptSeconds, keptWords } from "./samuraiforge_trim.js";
import { applyEditPreset, ROUTE as EDIT_PRESETS } from "./samuraiforge_krea_presets.js";

// What the chat may do to the open workflow. Only Samurai Forge nodes are listed or changed.
const PREFIX = "SAMURAI_V2_";
const SKIP = /^(api_|llm_|sam3_|idea_advanced|auto_loras|preset)|_path$|^(items|loras|parts_json|settings|notes|control_after_generate|control_filter_list|preset_name)$/;
const MASKS = { "whole picture": "", "face and hair": "face, hair, neck", "face": "face", "person": "person" };
const LONG = 1500;
// what a Director asset in a slot is for
const ROLES = { source: "the video to edit", identity: "the picture the edit takes from", first: "the first frame", last: "the last frame", continue: "the video to continue" };

const widget = (node, name) => node?.widgets?.find((entry) => entry.name === name);
// a file of the output folder is written "name.png [output]"
const OUTPUT = / \[output\]$/;
const urlOf = (file) => (OUTPUT.test(file) ? viewUrl(String(file).replace(OUTPUT, ""), "output") : viewUrl(String(file)));
const json = (text, fallback) => { try { return JSON.parse(text); } catch { return fallback; } };

export const packNodes = () => (app.graph?._nodes || []).filter((node) => String(node.type).startsWith(PREFIX));

function labels() {
  const nodes = packNodes(), names = nodes.map((node) => node.type.slice(PREFIX.length).toLowerCase());
  return nodes.map((node, index) => ({ node, label: names.filter((name) => name === names[index]).length > 1 ? `${names[index]}#${node.id}` : names[index] }));
}

function find(label) {
  const wanted = String(label || "").toLowerCase().replace(PREFIX.toLowerCase(), "").replace(/\s+/g, "_");
  const listed = labels();
  const hit = listed.find((entry) => entry.label === wanted) || listed.find((entry) => String(entry.node.id) === wanted.replace("#", "")) || listed.find((entry) => String(entry.node.title).toLowerCase().replace(/\s+/g, "_") === wanted);
  if (!hit) throw new Error(`There is no node "${label}". Nodes: ${listed.map((entry) => entry.label).join(", ")}.`);
  return hit.node;
}

// data kept in a text field is not for the chat; "[unet] name.safetensors" is a model, not a list
const editable = (entry) => entry.name && !SKIP.test(entry.name) && entry.type !== "button" && entry.serialize !== false && entry.options?.serialize !== false
  && ["string", "number", "boolean"].includes(typeof entry.value) && !/^\s*(\{|\[\s*[\]{["\d])/.test(String(entry.value));

// how many pictures each edit job uses; the others take every picture. Same numbers as EDIT_REFS in v2/contracts.py
const JOB_PICTURES = { "in-place": 1, "add object": 1, "remove object": 1, "restyle": 1, "person into scene": 1, "swap background": 2, "two people": 2 };
const holders = (name) => packNodes().filter((node) => widget(node, name));
const board = () => {
  const node = holders("items")[0];
  if (!node) throw new Error("This workflow has no references node.");
  return node;
};
const pictures = (node) => json(widget(node, "items")?.value || "[]", []);
const director = () => packNodes().find((node) => node.samuraiforgeDirector)?.samuraiforgeDirector;
/** Where the open workflow keeps its named pieces of work: the Director's scenes, or the Workflow Presets node's works. */
const works = () => director()?.works || packNodes().find((node) => node.samuraiforgeWorks)?.samuraiforgeWorks;
const off = (node) => node.mode === 2 || node.mode === 4;
const WRITER_PICTURE = `${PREFIX}PROMPT_WRITER_REFERENCE`;
// what a Director mode works from; "t2v" reads no reference
const VIDEO_MODES = { t2v: "text to video: the video is made from the words alone", i2v: "image to video: it starts on the first frame", fl2v: "first and last frame: it starts on one picture and ends on the other",
  l2v: "last frame: it ends on the last frame", continue: "it goes on from the end of a video", edit: "it edits a video", ref2v: "references: people, places, voices and clips to use in it" };

/** Whether the open workflow works from references at all: a text workflow has none, and none are missing. */
export function usesReferences() {
  const node = holders("items")[0];
  return Boolean(node) && !off(node) && (!node.samuraiforgeDirector || node.samuraiforgeDirector.brief().mode !== "t2v");
}
const family = () => {
  const model = holders("family")[0] || packNodes().find((node) => /_MODEL$/.test(node.type));
  return widget(model, "family")?.value || (model?.type.includes("H3") || director() ? "minimax_h3" : "");
};
/** The picture only the Prompt Writer looks at, if there is one. */
function writerPicture() {
  const node = packNodes().find((entry) => entry.type === WRITER_PICTURE && !off(entry) && widget(entry, "enabled")?.value !== false);
  const file = widget(node, "image")?.value, linked = node?.inputs?.find((entry) => entry.name === "image_in")?.link != null;
  return linked || (file && file !== "(none)") ? { file: linked ? "" : file, words: widget(node, "instructions")?.value || "" } : null;
}
/** How the words of the open workflow are used: "idea" goes to the Prompt Writer, "raw" to the model as it is. */
export function promptKind(source) {
  const value = (name) => widget(holders(name)[0], name)?.value, brief = director()?.brief();
  if (brief) return { source: brief.edit ? "edit" : "idea", family: "minimax_h3", mode: brief.mode, edit_mode: "off", pictures: 0, picked: brief.template };
  return { source: source || packNodes().map((node) => /_PROMPT$/.test(node.type) && widget(node, "source")?.value).find(Boolean) || "", family: family(), mode: "t2v",
    edit_mode: value("edit_model") ? value("edit_mode") : "off", pictures: taken().length, picked: value("writer_preset") || "auto" };
}
const USED = {
  idea: "an idea for the Prompt Writer: another model reads it and writes the finished prompt from it",
  raw: "the finished prompt (source raw): it reaches the picture or video model word for word, no writer touches it",
  advanced: "built in the node's Idea Advanced menu, which you cannot open; the text field is not used (source advanced)",
  edit: "the edit itself: it reaches the edit LoRA as it is written, no writer touches it",
};
/** The rules the words of the open workflow follow, for the model to read before it writes them. */
export async function promptRules(source) {
  const kind = promptKind(source);
  if (!["idea", "raw"].includes(kind.source)) return `The text here is ${USED[kind.source] || "not set by a Prompt node"}. There is no template for it; go by the instructions you have.`;
  const response = await api.fetchApi("/samuraiforge/chat/prompt-rules", { method: "POST", body: JSON.stringify(kind) }), data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "The prompt rules could not be read. Restart ComfyUI.");
  return `The text here is ${USED[kind.source]}.
${kind.source === "idea" ? "Below are the rules that writer works by. Do not write in their format: no labels, sections, tags or timestamps of theirs. Use them to know what it needs decided, so your idea settles those things in plain sentences and asks for nothing the model cannot show." : "Below are the rules a prompt for this model follows. Write the text exactly in that form and language, complete."}
They are written to the Prompt Writer; what they say about replying is about the prompt, not about your answer to the user.

<rules template="${data.template}">
${data.rules}
</rules>`;
}

/** What a picture run will make: model, job, shape, size, sampling and passes, read off the nodes. Their fields are listed too, but many of those do not count with the others as they are. */
function setupOf() {
  const node = (name) => packNodes().find((entry) => entry.type === PREFIX + name), value = (from, name) => widget(from, name)?.value;
  const model = holders("family")[0] || packNodes().find((entry) => /_MODEL$/.test(entry.type)), format = packNodes().find((entry) => /_FORMAT$/.test(entry.type));
  const lines = [], file = ["model", "model_name", "unet_name"].map((name) => value(model, name)).find((name) => typeof name === "string");
  if (model) lines.push(`Model: ${file || "see the model node"} (${family()})${value(model, "edit_model") ? `, edit job ${value(model, "edit_mode")}` : ""}`);
  if (format) {
    const size = /H3_FORMAT$/.test(format.type) || family() === "minimax_h3" ? h3Size(format) : pictureSize(format, family()), sizing = value(format, "sizing");
    const shape = sizing === "presets" || sizing === "generic" ? `preset "${value(format, "preset")}"` : sizing === "custom" || value(format, "aspect") === "custom" ? "by hand" : /^\d+:\d+$/.test(value(format, "aspect")) && value(format, "aspect") !== "1:1" ? `${value(format, "aspect")} ${value(format, "orientation")}, ${value(format, "megapixels")} MP` : `${value(format, "aspect")}, ${value(format, "megapixels")} MP`;
    lines.push(`Shape and size: ${shape}. ${size.replace(/\n/g, ". ")}.${value(format, "batch_size") > 1 ? ` ${value(format, "batch_size")} pictures a run.` : ""}`);
  }
  const sampling = node("IMAGE_SAMPLING_SETTINGS"), upscale = node("IMAGE_LATENT_UPSCALE");
  if (promptKind().source) lines.push(`Prompt: the text is ${USED[promptKind().source] || promptKind().source}.`);
  if (sampling) {
    const grow = { "percent simplified": `${value(upscale, "percent")} % of the area`, "percent per side": `${value(upscale, "percent")} % of each side`, megapixels: `${value(upscale, "megapixels")} MP` }[value(upscale, "mode")];
    lines.push(`Sampling: ${value(sampling, "steps")} steps, cfg ${value(sampling, "cfg")}, ${value(sampling, "sampler_name")} / ${value(sampling, "scheduler")}. ${value(sampling, "second_stage") ? `Second stage on${grow && !off(upscale) ? `: enlarged to ${grow}, then refined` : ""}.` : "One pass: the second stage is off."}`);
  }
  return lines;
}
/** What kind of workflow is open, in one line. */
function kindOf() {
  if (!packNodes().length) return "No Samurai Forge workflow is open. list_saved shows the user's workflows and the templates; open_workflow opens one and new_workflow makes one.";
  const brief = director()?.brief();
  if (brief) return `This is the Samurai Forge video workflow (MiniMax H3 Director). ${VIDEO_MODES[brief.mode] ? `Mode: ${VIDEO_MODES[brief.mode]}.` : "No mode is picked in it yet."}${brief.mode === "t2v" ? " It has no references and needs none." : ""}`;
  const thing = family() === "minimax_h3" ? "video" : "picture", model = family() ? ` (${family()})` : "";
  return usesReferences() ? `This is a Samurai Forge ${thing} workflow that works from references${model}.` : `This is a Samurai Forge text-to-${thing} workflow${model}: the ${thing} is made from the words alone. It has no references and needs none.`;
}
const clipCount = (seconds, slice) => Math.max(1, Math.ceil(seconds / slice - 0.01));
const share = (seconds, clips) => `${seconds} s in ${clips} clip${clips > 1 ? "s" : ""} of ${+(seconds / clips).toFixed(2)} s`;
// the idea is a brief: the planner cuts it into clips and the writer fills each one out
const clipWords = (clips) => clips <= 2 ? [40, 90] : clips <= 5 ? [30, 70] : [20, 50];
function fullIdea(seconds, clips) {
  const [low, high] = clipWords(clips);
  return `A video idea you write for ${seconds} s is cut into ${clips} ${clips > 1 ? "clips" : "clip"} by the planner, so write it as one running text without clip labels or times, about ${low * clips} to ${high * clips} words in all. First who is there, with the looks and clothes that matter, and the place in a few words. Then what happens, in order, one plain sentence for each thing that happens: who does what to whom, with which part of the body, how fast, and what the camera shows of it when that matters (a close-up, from behind, from below). Spoken lines in quotes with who says them. Enough must happen to fill ${seconds} s and no more. Keep every thing the user asked for in their own strong words; add no detail of skin, hair strands, fabric or light that they did not ask for.`;
}

const loraNotes = new Map();
let templates = [];
/** Every LoRA of the open workflow with its switch and strength. */
function lorasNow() {
  const strength = (row) => row.random ? `random ${row.min} to ${row.max}` : row.model_strength ?? row.model ?? 1;
  const listed = holders("loras").flatMap((node) => {
    const rows = json(widget(node, "loras").value || "{}", {});
    return (Array.isArray(rows) ? rows : rows.items || []).map((row) => ({ name: row.name, on: (row.enabled ?? row.on) !== false, strength: strength(row),
      second: row.refine ? row.refine.enabled === false ? "off" : `strength ${row.refine.model_strength ?? strength(row)}` : "" }));
  });
  const single = packNodes().filter((node) => node.type === `${PREFIX}SINGLE_LORA` && !["", "(none)"].includes(widget(node, "lora_name")?.value ?? ""))
    .map((node) => ({ name: widget(node, "lora_name").value, on: widget(node, "enabled")?.value !== false, strength: widget(node, "model_strength")?.value ?? 1, second: "" }));
  return [...listed, ...single];
}
/** The other LoRAs that fit the model, by name; set_lora takes them too. */
const lorasOff = () => { const named = new Set(lorasNow().map((row) => row.name)); return holders("loras").flatMap((node) => node.samuraiforgeLoras?.() || []).filter((name) => !named.has(name)); };
/** The same as text, with what is known about each. */
function loraList() {
  const rows = lorasNow();
  return rows.length ? ["LoRAs, and what is known about each:", ...rows.map((row) => `- ${row.name} (${row.on ? `on, strength ${row.strength}` : "off"}${row.second ? `; second pass: ${row.second}` : ""})${loraNotes.get(row.name) ? ` ${loraNotes.get(row.name)}` : ""}`)].join("\n") : "";
}
/** Reads what is known about the workflow's LoRAs, once for each; without it the chat goes by their names. */
export async function learnLoras() {
  if (!templates.length) templates = await listTemplates().then((list) => list.map((entry) => entry.title), () => []);
  const names = [...new Set(lorasNow().map((row) => row.name))].filter((name) => !loraNotes.has(name));
  if (!names.length) return;
  try {
    const reply = await api.fetchApi("/samuraiforge/v2/lora-notes", { method: "POST", body: JSON.stringify({ names }) });
    if (reply.ok) for (const [name, words] of Object.entries((await reply.json()).notes)) loraNotes.set(name, words);
  } catch { /* the names alone still say a lot */ }
}

/** The open workflow as text: every field the chat may set, the references, the LoRAs and the parts of a long video. */
export function snapshot() {
  const name = works()?.name(), lines = [kindOf(), ...(openFlow() ? [`Workflow file: "${openFlow()}".`] : []), ...(works() ? [name ? `Open ${works().kind}: "${name}".` : `No ${works().kind} is open: what is in the nodes is not saved under a name. new_work gives it one.`] : []), ...[...setupOf(), ...(director()?.brief().setup || [])].map((line) => `- ${line}`), ...(packNodes().length ? ["", "Fields of the nodes:"] : [])];
  for (const { node, label } of labels()) {
    // its fields are the mask's fine print; the pictures themselves are listed below
    if (/IMAGE_REFERENCES$/.test(node.type) || (node.type === WRITER_PICTURE && !writerPicture())) continue;
    const fields = (node.widgets || []).filter(editable).map((entry) => `${entry.name}=${JSON.stringify(String(entry.value).length > LONG ? `${String(entry.value).slice(0, LONG)}…` : entry.value)}`);
    if (fields.length) lines.push(`${label}${node.mode === 4 || node.mode === 2 ? " (switched off)" : ""}: ${fields.join(", ")}`);
  }
  for (const node of usesReferences() ? holders("items").slice(0, 1) : []) {
    const items = pictures(node);
    lines.push("", "References (each has its own description and mask; change them with set_reference, by number):");
    items.forEach((item, index) => lines.push(`${index + 1}. ${item.kind} file=${JSON.stringify(item.file)} name=${JSON.stringify(item.name || "")} description=${JSON.stringify(item.description || "")}`
      + (item.kind === "image" ? ` mask=${JSON.stringify(maskOf(node, item))}` : "") + (item.role ? ` (${ROLES[item.role] || item.role})` : item.ref === false ? " (only on the timeline)" : "")
      + (item.enabled === false ? " (off)" : "")));
    if (!items.length) lines.push("(none yet, and this workflow works from them)");
    const job = widget(holders("edit_mode")[0], "edit_mode")?.value, used = JOB_PICTURES[job], active = items.filter((item) => item.kind === "image" && item.enabled !== false).length;
    if (used && active > used) lines.push(`WARNING: edit_mode "${job}" uses only the first ${used} of these ${active} pictures. Set edit_mode to a job that uses them all.`);
  }
  if (writerPicture()) lines.push("", `A picture for the Prompt Writer alone is set (node prompt_writer_reference). The writer takes from it what its instructions say; the image or video model never gets it, so it is not a reference.${writerPicture().file ? ' look_at "writer" shows it.' : " It comes from another node, so you cannot look at it."}`);
  const placed = director()?.brief().placed || [];
  if (placed.length) lines.push("", "On the timeline:", ...placed.map((clip) => `- reference ${clip.number} at ${+clip.start.toFixed(2)} s${clip.length ? `, ${+clip.length.toFixed(2)} s long` : ""}${clip.use ? `, ${clip.use}` : ""}`));
  for (const slot of director()?.brief().slots || []) if (!slot.filled) lines.push(`The slot "${slot.role}" (${slot.label.toLowerCase()}, a ${slot.kind}) is still empty: fill it with add_reference and "slot":"${slot.role}".`);
  if (lorasNow().length || holders("loras").length) lines.push("", loraList() || "LoRAs: none is on", ...(lorasOff().length ? [`Also installed for this model and off, by name (set_lora switches one on): ${lorasOff().slice(0, 120).join(", ")}`] : []));
  const brief = director()?.brief();
  if (brief) {
    lines.push("", brief.edit ? `Director: edits the video in the slot "the video to edit", with the ${brief.edit} edit LoRA. The result is as long as that video; seconds do not apply.`
      : `Director: mode ${brief.mode}, ${share(brief.seconds, brief.count)}.`,
      `Video idea: ${JSON.stringify(brief.script || "")}`,
      `Negative (what the video must not show; goes to the ${brief.negativeTo.replace(" only", "")}): ${JSON.stringify(brief.negative)}`,
      ...(["character", "head"].includes(brief.edit) ? ["In this edit the idea is only the new person, head to toe, as one comma list starting with the gender, for example: \"Female, slim build, oval face, freckles, long red wavy hair, olive bomber jacket, white t-shirt, dark jeans\". No scene, no action, no camera."]
        : brief.edit ? ["In this edit the idea is one sentence: what changes, then what is kept, for example: \"Change his sweater into a red chef's jacket while preserving his identity, pose, motion, framing, lighting and background.\""] : []),
      brief.script ? "Asked to rewrite or improve it: write the new idea yourself right away and set it with set_video; do not ask what to change first." : "The idea is empty: ask what the video should be, or offer one.");
    if (!brief.edit) lines.push(fullIdea(brief.seconds, brief.count));
  }
  return lines.join("\n");
}

/** The numbers of the references the job takes: the first ones that are switched on. */
function taken() {
  const items = usesReferences() ? pictures(holders("items")[0]) : [];
  const on = items.filter((item) => item.kind === "image" && item.enabled !== false).map((item) => items.indexOf(item) + 1);
  return on.slice(0, JOB_PICTURES[widget(holders("edit_mode")[0], "edit_mode")?.value] ?? on.length);
}

/** The few lines a finished request is checked against. */
export function state() {
  const value = (name) => widget(holders(name)[0], name)?.value, lines = [];
  if (holders("text").length) lines.push(`prompt text: ${JSON.stringify(value("text"))}`);
  if (director()) lines.push(`video idea: ${JSON.stringify(director().brief().script)}`);
  const format = packNodes().find((node) => /_FORMAT$/.test(node.type));
  if (format) lines.push(`shape: ${widget(format, "aspect")?.value}, ${widget(format, "orientation")?.value}`);
  if (holders("edit_mode").length && value("edit_model") !== false) lines.push(`edit_mode: ${value("edit_mode")}${taken().length ? ` (takes reference ${taken().join(" and ")})` : ""}`);
  for (const node of usesReferences() ? holders("items").slice(0, 1) : []) pictures(node).forEach((item, index) => lines.push(`reference ${index + 1}: ${item.description ? `description ${JSON.stringify(item.description)}` : "NO description yet"}${item.kind === "image" ? `, mask ${maskOf(node, item)}` : ""}${item.enabled === false ? ", off" : ""}`));
  return lines.join("\n");
}

function maskOf(node, item) {
  if (node.samuraiforgeDirector && !item.focus_crop) return "whole picture";
  if (widget(node, "mask_mode")?.value === "no mask" || item.mask_mode === "no mask" || !item.focus) return "whole picture";
  return Object.keys(MASKS).find((name) => MASKS[name] === item.focus) || item.focus;
}

/** Keeps what the fields held before, so one click takes a reply's changes back. */
export class Changes {
  constructor() { this.before = new Map(); this.made = []; this.flow = ""; }
  /** Remembers fields of a node before something other than `set` changes them. */
  hold(node, names = (node.widgets || []).filter((entry) => entry.name && entry.type !== "button" && entry.serialize !== false && entry.value !== undefined).map((entry) => entry.name)) {
    for (const name of names) if (widget(node, name) && !this.before.has(`${node.id}:${name}`)) this.before.set(`${node.id}:${name}`, { node, name, value: widget(node, name).value });
  }
  /** Switches a node on or off, the way Ctrl+B does. */
  turn(node, on) {
    if (!this.before.has(`${node.id}/mode`)) this.before.set(`${node.id}/mode`, { node, mode: node.mode });
    node.mode = on ? 0 : 4;
    node.setDirtyCanvas?.(true, true);
  }
  /** Saves what this reply made: the new scene or work, and the new workflow file. */
  async keep() {
    if (this.flow) await saveFlow();
    for (const made of this.made) {
      if (made.works.name() !== made.name) continue;
      await made.works.save();
      // saved as a copy, because another tab had saved over it: that one is not this reply's to take back
      if (made.works.name() !== made.name) continue;
      made.saved = (await made.works.list()).find((entry) => entry.name === made.name)?.saved;
    }
  }
  set(node, name, value) {
    const target = widget(node, name);
    const key = `${node.id}:${name}`;
    if (!this.before.has(key)) this.before.set(key, { node, name, value: target.value });
    target.value = value;
    target.callback?.(value);
    target.value = value;
  }
  redraw(node) {
    // a node's own panels redraw the way they do when a workflow is loaded
    node.onConfigure?.(node.serialize());
    if (widget(node, "items")) window.dispatchEvent(new CustomEvent("samuraiforge:references", { detail: { node } }));
    node.setDirtyCanvas?.(true, true);
  }
  /** Puts everything back. A scene or work this reply made goes again, unless it was saved since. */
  async undo() {
    const touched = new Set(), open = [...this.before.values()].filter((entry) => entry.node.graph?._nodes?.includes(entry.node));
    for (const { node, name, value, mode } of open) {
      touched.add(node);
      if (name === undefined) { node.mode = mode; continue; }
      const target = widget(node, name);
      if (!target || target.value === value) continue;
      target.value = value;
      target.callback?.(value);
    }
    // one field may rewrite another while it is set: the old values have the last word
    for (const { node, name, value } of open) if (widget(node, name)) widget(node, name).value = value;
    for (const node of touched) this.redraw(node);
    this.before.clear();
    for (const made of this.made.splice(0)) {
      const now = (await made.works.list()).find((entry) => entry.name === made.name);
      if (now && now.saved === made.saved && made.works.name() !== made.name) await api.fetchApi(`/samuraiforge/${made.works.folder}?name=${encodeURIComponent(made.name)}`, { method: "DELETE" });
    }
  }
}

// a model writes "8" for 8 and "Landscape" for "landscape"; anything further off is told what is allowed
function fitted(target, value) {
  const options = typeof target.options?.values === "function" ? target.options.values() : target.options?.values;
  if (Array.isArray(options)) {
    const exact = options.find((option) => String(option).toLowerCase() === String(value).toLowerCase());
    const close = exact ?? (String(value).length > 3 ? options.find((option) => String(option).toLowerCase().includes(String(value).toLowerCase())) : undefined);
    if (close === undefined) throw new Error(`${target.name} takes one of: ${options.slice(0, 60).join(" | ")}`);
    return close;
  }
  if (typeof target.value === "boolean") return value === true || /^(true|on|yes|1)$/i.test(String(value));
  if (typeof target.value === "number") {
    const number = target.whole ? Math.round(Number(value)) : Number(value);
    if (value === "" || value === null || !Number.isFinite(number)) throw new Error(`${target.name} takes a number.`);
    return Math.min(target.options?.max ?? Infinity, Math.max(target.options?.min ?? -Infinity, number));
  }
  return String(value);
}

function reference(number, items) {
  const index = Number(number) - 1;
  if (!items[index]) throw new Error(`There is no reference ${number}; there are ${items.length}.${items.length ? "" : " Find a file with find_files and add it with add_reference."}`);
  return index;
}

const choicesOf = (target) => (typeof target.options?.values === "function" ? target.options.values() : target.options?.values);
const takes = (target, most) => {
  const options = choicesOf(target);
  if (Array.isArray(options)) return `one of ${options.slice(0, most).map((option) => JSON.stringify(option)).join(" | ")}${options.length > most ? ` and ${options.length - most} more` : ""}`;
  return typeof target.value === "number" ? `number ${target.options?.min ?? ""} to ${target.options?.max ?? ""}` : typeof target.value === "boolean" ? "true or false" : "text";
};
const shortly = (value, most = 160) => JSON.stringify(typeof value === "string" && value.length > most ? `${value.slice(0, most)}…` : value);
/** What a node lets you set, like widgets: the Director's settings live in its panels, every other node's in its fields. */
const settingsOf = (node) => (node.samuraiforgeDirector ? node.samuraiforgeDirector.options() : (node.widgets || []).filter(editable));
const ELSEWHERE = { "mode edit": "set_mode", "seconds clips idea script negative length": "set_video", "aspect shape ratio megapixels width height": "set_shape", "references items": "add_reference and set_reference" };
/** A Director setting by its id, its own name or the words beside it in the panel. */
function setting(node, name) {
  const wanted = String(name).toLowerCase().replaceAll("_", " "), all = settingsOf(node), same = (text) => String(text || "").toLowerCase().replaceAll("_", " ") === wanted;
  const hits = [all.filter((entry) => same(entry.name)), all.filter((entry) => same(entry.label)), all.filter((entry) => same(entry.name.split(".").pop()))].find((found) => found.length) || [];
  const elsewhere = Object.entries(ELSEWHERE).find(([names]) => names.split(" ").includes(wanted));
  if (elsewhere && !hits.some((entry) => entry.name === name)) throw new Error(`"${name}" is changed with ${elsewhere[1]}.`);
  if (hits.length !== 1) throw new Error(hits.length ? `"${name}" could be ${hits.map((entry) => entry.name).join(" or ")}. Name one.` : `The Director has no setting "${name}". field_options with "node":"h3_director" lists them.`);
  return hits[0];
}
function setDirector(changes, node, values, request) {
  const done = [], failed = [];
  changes.hold(node, ["settings", "notes", "story", "seed", "items"]);
  for (const [name, value] of Object.entries(values || {})) {
    try {
      const target = setting(node, name);
      if (target.elsewhere) throw new Error(`${target.name} is set on the node "${target.elsewhere}" in front of the Director.`);
      if (target.group === "Sampling" && !ASKS_FOR_SAMPLING.test(request)) throw new Error(`${target.name} stays as it is: the sampling is tuned for this model and the request is not about it. Go on.`);
      const next = fitted(target, value);
      target.write(next);
      done.push(`${target.name} = ${shortly(next, 60)}`);
    } catch (error) { failed.push(error.message); }
  }
  changes.redraw(node);
  node.samuraiforgeDirector.load();
  return { text: [done.length ? `Set in the Director: ${done.join("; ")}.` : "", ...failed].filter(Boolean).join("\n"), failed: !done.length };
}

/** A job for two people with one of them switched off invents the other, so the job brings its pictures back. */
function switchOn(changes) {
  const node = holders("items")[0], job = widget(holders("edit_mode")[0], "edit_mode")?.value;
  if (!node) return "";
  const items = pictures(node), images = items.filter((item) => item.kind === "image"), on = images.filter((item) => item.enabled !== false).length;
  const back = images.filter((item) => item.enabled === false).slice(0, Math.max(0, (JOB_PICTURES[job] || 0) - on));
  if (!back.length) return "";
  for (const item of back) item.enabled = true;
  changes.set(node, "items", JSON.stringify(items));
  changes.redraw(node);
  return `"${job}" needs more pictures, so reference ${back.map((item) => items.indexOf(item) + 1).join(" and ")} is switched on again.`;
}

/** Which pictures a job with fewer places really takes. */
function unused() {
  const job = widget(holders("edit_mode")[0], "edit_mode")?.value, items = holders("items").length ? pictures(holders("items")[0]) : [];
  const on = items.filter((item) => item.kind === "image" && item.enabled !== false), used = JOB_PICTURES[job];
  if (!used || on.length <= used) return "";
  const number = (item) => items.indexOf(item) + 1;
  return `"${job}" takes only reference ${on.slice(0, used).map(number).join(" and ")} now, not ${on.slice(used).map(number).join(" and ")}. If the request is about another one, switch off the one it should not take: {"tool":"set_reference","number":${number(on[0])},"enabled":false}`;
}

// a small model changes a good mask on its own when it checks its work
const ASKS_FOR_SAMPLING = /\b(steps?|cfg|sampl\w*|scheduler|seeds?|denois\w*|refine\w*|second|stages?|upscal\w*|draft|fast\w*|quick\w*|speed|quality|details?|sharp\w*|settings?|again|another|variations?|different)\b/i;
const ASKS_FOR_PICTURE = /\b(switch|swap|replace|change|use|take|pick|choose|put|different|another|other|new|instead)\b[^.!?\n]{0,80}\b(pictures?|images?|photos?|pics?|refs?|references?|file)\b|\b(pictures?|images?|photos?|pics?|refs?|references?)\b[^.!?\n]{0,60}\b(switch|swap|replace|change|instead|different|another)\b/i;
const ASKS_FOR_MASK = /\b(mask|masks|masked|face|faces|hair|crop|cut ?out|keep|(her|his|their|same|old) (clothes|outfits?))\b/i;

// a small model keeps trading one picture for the next: one choice and one correction are enough for a reply
function swapOnce(changes, number, now) {
  const count = (changes.swaps ||= new Map()).get(Number(number)) || 0;
  if (count >= 2) throw new Error(`Reference ${number} was already changed twice in this reply and stays ${now}: you have seen it. Stop choosing. Do what is left (its description, the prompt), then write your summary without an action. If no picture fits, say so to the user.`);
  changes.swaps.set(Number(number), count + 1);
}

function fillReference(changes, node, item, values) {
  for (const name of ["file", "name", "description"]) if (values[name] !== undefined) item[name] = String(values[name]);
  if (values.enabled !== undefined) item.enabled = values.enabled !== false;
  if (values.mask === undefined || item.kind !== "image") return;
  const asked = String(values.mask).trim().toLowerCase();
  const words = ["", "none", "no mask", "whole", "full"].includes(asked) ? "" : /^(the )?(whole|full|entire)[ -](person|body)$|^(body|man|woman)$/.test(asked) ? "person" : MASKS[asked] ?? String(values.mask).trim();
  Object.assign(item, { focus: words, focus_own: Boolean(words) && !Object.values(MASKS).includes(words), focus_background: "keep", ...(node.samuraiforgeDirector ? { focus_crop: Boolean(words) } : { focus_crop: false, mask_mode: words ? "mask only" : "no mask" }) });
  if (words && widget(node, "mask_mode")?.value === "no mask") changes.set(node, "mask_mode", "mask only");
}

// words that mean the same in a tag: a search for "girl" finds what is tagged "woman"
const ALIKE = ["woman female girl lady women", "man male guy boy men", "blonde blond", "brunette brown", "redhead ginger red", "nude naked", "couple pair two", "solo alone single", "photo photograph photorealistic realistic",
  "anime manga", "illustration drawing drawn painting", "portrait headshot face", "outdoor outdoors outside", "indoor indoors inside", "bedroom bed", "tattoo tattooed tattoos", "glasses eyeglasses spectacles", "beard bearded",
  "muscular athletic fit", "curvy busty", "slim thin slender skinny", "smiling smile", "lingerie underwear", "bikini swimsuit swimwear", "beach seaside shore", "forest woods", "kitchen", "selfie"].map((line) => line.split(" "));
/** Files of a folder ranked by how many words of the search their tags, description and name hold; the newest first among equals, and without words the newest of all.
 *  A word after "no", "not" or "without" counts against a file that has it. Each file comes with `score` and the words it `lacks`. */
async function findFiles(root, search, kind = "all", most = 10) {
  const response = await api.fetchApi(`/samuraiforge/browser/list?root=${root}&q=&kind=${encodeURIComponent(kind)}`), data = await response.json();
  if (!response.ok) throw new Error(data.error);
  const files = (data.files || []).sort((a, b) => b.mtime - a.mtime);
  // "foxes" is tagged "fox"
  const stem = (word) => (word.length > 4 ? word.replace(/(?<=[sxz]|ch|sh)es$|(?<!s)s$/, "") : word);
  const said = String(search).toLowerCase().match(/[\p{L}\p{N}]+/gu) || [], unwanted = new Set(said.filter((word, index) => ["no", "not", "without"].includes(said[index - 1])).map(stem));
  const words = [...new Set(said.filter((word) => word.length >= 3 && !COMMON.has(word) && !["not", "without"].includes(word)).map(stem))].slice(0, most);
  if (!words.length) return files;
  const same = (word) => new Set([word, ...(ALIKE.find((group) => group.includes(word)) || []).map(stem)]);
  // a tag says more than a word in the description or the name, and "man" inside "woman" says nothing
  const parts = (text) => new Set((String(text || "").toLowerCase().match(/[\p{L}\p{N}]+/gu) || []).map(stem)), any = (held, wanted) => [...wanted].some((word) => held.has(word));
  const ranked = [];
  for (const file of files) {
    const tags = parts((file.meta?.tags || []).join(" ")), rest = parts(`${file.meta?.description || ""} ${file.path}`), name = file.path.split("/").pop().toLowerCase();
    // a part of a word only counts in a file name, such as redfox01.png
    const scores = words.map((word) => { const wanted = same(word), hit = any(tags, wanted) ? 1.2 : any(rest, wanted) ? 1 : name.includes(word) ? 0.5 : 0; return unwanted.has(word) ? -2 * Math.sign(hit) : hit; });
    const score = scores.reduce((sum, value) => sum + value, 0);
    if (score > 0) ranked.push(Object.assign(file, { score, lacks: words.filter((word, index) => !scores[index] && !unwanted.has(word)) }));
  }
  return ranked.sort((a, b) => b.score - a.score || b.mtime - a.mtime);
}

/** A name is a word only one file carries, as a tag of its own and nowhere else in the notes of any other file: [[word, [file]]] for each such word of the search.
 *  "chris" is one; "brown" and "ring" are not, however rare the bare tag is. */
const aloneTagged = (found, search) => (String(search).toLowerCase().match(/[\p{L}\p{N}]{3,}/gu) || []).filter((word) => !COMMON.has(word)).map((word) => {
  const holds = (file) => `${(file.meta?.tags || []).join(" ")} ${file.meta?.description || ""}`.toLowerCase().match(/[\p{L}\p{N}]+/gu)?.includes(word);
  return [word, found.filter((file) => (file.meta?.tags || []).some((tag) => String(tag).toLowerCase() === word)), found.filter(holds)];
}).filter(([, tagged, held]) => tagged.length === 1 && held.length === 1).map(([word, tagged]) => [word, tagged]);

/** What the vision model or the user wrote about a file, on one line. */
const noted = ({ meta }) => [meta?.description?.slice(0, 160), meta?.tags?.length ? `tags: ${meta.tags.slice(0, 15).join(", ")}` : "", meta?.nsfw ? "nsfw" : ""].filter(Boolean).join(" | ");

/** The pictures of the input folder that no vision model has looked at: a search by content cannot find them. */
async function untagged() {
  const response = await api.fetchApi("/samuraiforge/browser/list?root=input&q=&kind=image");
  return response.ok ? ((await response.json()).files || []).filter((file) => !file.meta?.tags?.length && !file.meta?.description) : [];
}

async function checkFile(file) {
  const response = await fetch(urlOf(file), { method: "GET" });
  if (!response.ok || !OUTPUT.test(file)) response.body?.cancel?.();
  if (!response.ok) {
    // a model guesses a name from the request: what is there under its words saves it a search
    const root = OUTPUT.test(file) ? "output" : "input", near = (await findFiles(root, String(file).replace(OUTPUT, "").replace(/\.\w+$/, "").replace(/[_/-]+/g, " "))).slice(0, 8).map((entry) => entry.path + (root === "output" ? " [output]" : ""));
    throw new Error(`There is no file "${file}" in the ${root} folder. ${near.length ? `Files with those words: ${near.join("; ")}` : "Use find_files."}`);
  }
  if (!OUTPUT.test(file)) return file;
  // the nodes read references from the input folder, so a result is copied there
  const blob = await response.blob(), copy = await upload(new File([blob], file.replace(OUTPUT, "").split("/").pop(), { type: blob.type }));
  if (seen.has(file)) seen.add(copy);
  return copy;
}

async function shrunk(url, side = 896) {
  const image = new Image();
  image.crossOrigin = "anonymous";
  await new Promise((done, failed) => { image.onload = done; image.onerror = () => failed(new Error("That picture could not be opened.")); image.src = url; });
  const scale = Math.min(1, side / Math.max(image.naturalWidth, image.naturalHeight));
  const canvas = Object.assign(document.createElement("canvas"), { width: Math.round(image.naturalWidth * scale), height: Math.round(image.naturalHeight * scale) });
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.88);
}

// files side by side with their numbers, to choose from
async function sheet(files, root, side = 220) {
  const across = Math.min(side > 220 ? 3 : 4, files.length), canvas = Object.assign(document.createElement("canvas"), { width: across * side, height: Math.ceil(files.length / across) * side }), g = canvas.getContext("2d");
  await Promise.all(files.map((file, index) => new Promise((done) => {
    const picture = new Image(), x = (index % across) * side, y = Math.floor(index / across) * side;
    picture.onerror = done;
    picture.onload = () => {
      const scale = Math.min(side / picture.width, side / picture.height), w = picture.width * scale, h = picture.height * scale;
      g.drawImage(picture, x + (side - w) / 2, y + (side - h) / 2, w, h);
      g.font = "bold 20px sans-serif"; g.fillStyle = "#000c"; g.fillRect(x, y, 34, 28); g.fillStyle = "#fff"; g.fillText(String(index + 1), x + 6, y + 21);
      done();
    };
    picture.src = api.apiURL(`/samuraiforge/browser/thumb?root=${root}&size=256&path=${encodeURIComponent(file.path)}`);
  })));
  return canvas.toDataURL("image/jpeg", 0.85);
}

// a video is shown as four frames spread over it, each with its time
async function stills(url, keep = null, side = 896) {
  const video = Object.assign(document.createElement("video"), { crossOrigin: "anonymous", muted: true, preload: "auto", src: url });
  await new Promise((done, failed) => { video.onloadeddata = done; video.onerror = () => failed(new Error("That video could not be opened.")); });
  const scale = Math.min(1, side / 2 / Math.max(video.videoWidth, video.videoHeight)), w = Math.round(video.videoWidth * scale), h = Math.round(video.videoHeight * scale);
  const canvas = Object.assign(document.createElement("canvas"), { width: w * 2, height: h * 2 }), g = canvas.getContext("2d");
  const spans = keep || [[0, video.duration]], total = keptSeconds(spans);
  const times = [0.05, 0.35, 0.65, 0.95].map((at) => {
    let left = at * total;
    for (const [start, end] of spans) { if (left <= end - start) return start + left; left -= end - start; }
    return spans.at(-1)[1];
  });
  for (const [index, time] of times.entries()) {
    await new Promise((done) => { video.onseeked = done; video.currentTime = time; });
    g.drawImage(video, (index % 2) * w, Math.floor(index / 2) * h, w, h);
    g.font = "bold 18px sans-serif"; g.fillStyle = "#000a"; g.fillRect((index % 2) * w, Math.floor(index / 2) * h, 64, 26); g.fillStyle = "#fff";
    g.fillText(`${time.toFixed(1)} s`, (index % 2) * w + 6, Math.floor(index / 2) * h + 19);
  }
  video.removeAttribute("src");
  return { picture: canvas.toDataURL("image/jpeg", 0.88), seconds: video.duration };
}

// a video to edit that is trimmed is another video for who looks at it
const shownAs = (item) => (item.keep ? `${item.file}#t=${item.keep.map((stretch) => stretch.join("-")).join(",")}` : item.file);

export { shrunk };

// the files a run leaves that can be looked at
const VIDEO = /\.(mp4|webm|mov|mkv)$/i, SHOWN = /\.(mp4|webm|mov|mkv|png|jpe?g|webp)$/i;
/** The finished picture or video among a run's outputs; a preview-only save counts, the first pass does not. */
export function finalOf(outputs, typeOf) {
  return Object.entries(outputs || {}).filter(([id]) => !/FIRST_PASS/.test(typeOf(id)))
    .flatMap(([id, output]) => (output?.images || []).filter((entry) => SHOWN.test(entry.filename || "") && (entry.type === "output" || /^SAMURAI_V2_(IMAGE_SAVE|H3_PREVIEW_SAVE)$/.test(typeOf(id))))).pop();
}
/** A finished file for the model: the picture, or the video with four frames of it. */
export async function shotOf(entry) {
  const url = api.apiURL(`/view?filename=${encodeURIComponent(entry.filename)}&subfolder=${encodeURIComponent(entry.subfolder || "")}&type=${entry.type}`);
  if (!VIDEO.test(entry.filename)) return { picture: await shrunk(url), words: "a picture" };
  const { picture, seconds } = await stills(url);
  // the server reads videos from the input and output folders; a preview-only one goes as its frames
  return { picture, video: entry.type === "output" ? `${entry.subfolder ? `${entry.subfolder}/` : ""}${entry.filename} [output]` : "", words: `a video of ${seconds.toFixed(1)} s, without its sound; where you get four frames instead, they run left to right and top to bottom, each with its time` };
}
/** The newest result of the open workflow, with the words it was made from. */
export async function lastResult() {
  const runs = Object.values(await (await api.fetchApi("/history?max_items=30")).json()).sort((a, b) => b.prompt[0] - a.prompt[0]);
  for (const { prompt, outputs } of runs) {
    if (prompt[3]?.extra_pnginfo?.workflow?.id !== app.graph?.id) continue;
    const typeOf = (id) => prompt[2][id]?.class_type || "", entry = finalOf(outputs, typeOf);
    if (!entry) continue;
    const nodes = Object.entries(prompt[2]).filter(([, node]) => node.class_type.startsWith(PREFIX));
    const asked = nodes.map(([, { inputs }]) => (typeof inputs.settings === "string" ? json(inputs.settings, {}).auto?.script : typeof inputs.text === "string" ? inputs.text : "")).filter(Boolean);
    const sent = nodes.flatMap(([id, node]) => outputs[id]?.samuraiforge_prompts || (/PROMPT_INSPECT$/.test(node.class_type) ? (outputs[id]?.text || []).map((report) => report.split("\n## LoRAs")[0]) : []));
    const shot = await shotOf(entry);
    return { ...shot, text: `The newest result of this workflow is attached: ${shot.words}.${asked.length ? `\nThe request it was made from: ${JSON.stringify(asked.join("\n"))}` : ""}${sent.length ? `\nThe finished prompt the model got: ${JSON.stringify(sent.join("\n\n").slice(0, 9000))}` : ""}` };
  }
  throw new Error("This workflow has no finished result since ComfyUI was started. Run it first.");
}

// pictures the model was shown: a small model describes one from its file name otherwise
export const seen = new Set();

/** The switched-on pictures and videos among the references the model has not been shown yet, at most `limit` of them. */
export async function unseenReferences(limit, known = seen) {
  const node = usesReferences() ? holders("items")[0] : null, shots = [], extra = writerPicture();
  for (const [index, item] of (node ? pictures(node) : []).entries()) {
    if (shots.length >= limit) break;
    if (!item.file || item.enabled === false || (item.ref === false && !item.role) || !["image", "video"].includes(item.kind) || known.has(shownAs(item))) continue;
    try {
      shots.push({ file: shownAs(item), label: `reference ${index + 1}${item.role ? `, ${ROLES[item.role] || item.role}` : ""}${item.kind === "video" ? ` (a video${item.keep ? `, trimmed: only ${keptWords(item.keep)} of the file is edited and the rest is cut away` : ""}; where you get four frames instead, each has its time)` : ""}`, video: item.kind === "video" ? shownAs(item) : "", picture: item.kind === "video" ? (await stills(viewUrl(item.file), item.keep)).picture : await shrunk(viewUrl(item.file)) });
    } catch { /* a file that is gone is reported by the run itself */ }
  }
  if (extra?.file && shots.length < limit && !known.has(extra.file)) {
    try {
      shots.push({ file: extra.file, label: `the picture for the Prompt Writer alone${extra.words ? ` (what to take from it: ${JSON.stringify(extra.words)})` : ""}`, video: "", picture: await shrunk(viewUrl(extra.file)) });
    } catch { /* gone, as above */ }
  }
  for (const shot of shots) known.add(shot.file);
  return shots;
}

/** Lets the next look show the edited video and the new character again, however long ago that was. */
export function forgetRoles(known) {
  for (const node of holders("items").slice(0, 1)) for (const item of pictures(node)) if (["source", "identity"].includes(item.role)) known.delete(shownAs(item));
}

/** An action that writes about what is in the picture, so it has to come after looking. */
/** An action that writes the words the picture or video is made from; only a reading one is allowed before the user agreed. */
export const writesPrompt = (action) => (action.tool === "set_video" && (action.idea !== undefined || action.negative !== undefined)) || (action.tool === "set_fields" && action.values?.text !== undefined);
export const onlyReads = (action) => ["prompt_rules", "look_at", "find_files", "field_options", "list_saved"].includes(action.tool);
/** An action after which other references, another mode or another workflow are open, so what is written next needs a new look. */
export const turns = (action) => ["new_work", "open_work", "new_workflow", "open_workflow", "set_mode", "add_reference"].includes(action.tool);
export const writes = (action) => (action.tool === "set_video" && action.idea !== undefined) || (action.tool === "set_fields" && action.values?.text !== undefined) || (action.tool === "set_reference" && action.description !== undefined);

// the references belong to their own action, but a model also writes them as fields of the node: {"mask":[{"number":2,"mask":"person"}]}
async function viaReferences(changes, values, request) {
  const lists = Object.values(values).filter(Array.isArray).flat().filter((entry) => entry && typeof entry === "object");
  const entries = lists.length ? lists : values.number ? [values] : [];
  if (!entries.length) throw new Error(`References are changed one by one with set_reference: ${TOOLS.set_reference.use}`);
  const texts = [];
  for (const [index, entry] of entries.entries()) texts.push((await TOOLS.set_reference.run(changes, { number: index + 1, ...entry }, request)).text);
  return { text: texts.join(" ") };
}

const SHAPE = ["aspect", "orientation", "width", "height", "sizing", "megapixels", "preset"];
export const asksForRun = (text) => /\b(run|queue|render|start|launch|try) (it|this|that|the|now|again|please)|\b(run|go|render)\b[.! ]*$|^(run|queue|render)\b|\b(and|then) (run|queue|render)\b|\bgenerate (it|this|that|now|again|the (picture|image|video))|\b(odpal|uruchom|puść|wygeneruj)/i.test(text || "");

const shapeOf = (words) => (/square/i.test(words) ? "square" : /portrait|tall|vertical|upright/i.test(words) ? "portrait" : /landscape|wide|horizontal/i.test(words) ? "landscape" : undefined);
function directorShape(changes, shape, ratio, megapixels) {
  const target = director(), [wide, high] = (/^(\d+)\s*:\s*(\d+)$/.exec(String(ratio || "").trim()) || []).slice(1).map(Number);
  const turned = shape || (wide < high ? "portrait" : wide > high ? "landscape" : ""), values = {};
  if (shape === "square") values["size.aspect"] = "1:1";
  else if (wide) values["size.aspect"] = `${Math.max(wide, high)}:${Math.min(wide, high)}`;
  else if (turned && ["1:1", "match input"].includes(setting(target.node, "size.aspect").value)) values["size.aspect"] = "16:9";
  if (["portrait", "landscape"].includes(turned)) values["format.orientation"] = turned;
  if (megapixels) {
    // the pair of passes that ends nearest to it; the single pass keeps being one
    const passes = setting(target.node, "size.passes"), off = (name) => Math.abs(parseFloat(name.split("->")[1]) - Number(megapixels));
    if (passes.value === "single pass only") values["size.first_mp"] = megapixels;
    else values["size.passes"] = passes.options.values.filter((name) => name.includes("->")).reduce((best, name) => (off(name) < off(best) ? name : best));
  }
  return setDirector(changes, target.node, values, "");
}
const plainly = (text) => String(text || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
const slotWords = () => {
  const slots = director()?.brief().slots || [];
  return slots.length ? ` This mode takes: ${slots.map((slot) => `"${slot.role}" (${slot.label.toLowerCase()}, a ${slot.kind}${slot.filled ? ", set" : ", still empty"})`).join(", ")}.` : "";
};
// a new scene takes over the length and shape of the one before, which the request may not want
function startWords(changes, request) {
  const target = director();
  if (!target || target.brief().edit) return "";
  // the length and shape the request names in plain words are set at once; a small model forgets them
  const seconds = secondsIn(request), named = [...new Set(String(request || "").toLowerCase().match(/\b(portrait|vertical|landscape|widescreen|square)\b|\b\d{1,2}:\d{1,2}\b/g) || [])];
  const ratio = named.find((word) => word.includes(":")), turned = named.filter((word) => !word.includes(":"));
  if (seconds) target.setIdea({ seconds });
  if (named.length && turned.length < 2) directorShape(changes, shapeOf(turned[0]), ratio || (turned[0] === "widescreen" ? "16:9" : undefined));
  const brief = target.brief();
  const aspect = setting(director().node, "size.aspect").value;
  return ` It is ${brief.seconds} s long, and its shape is ${aspect === "match input" ? "that of the frame it is given, whatever that is" : `${aspect} ${setting(director().node, "format.orientation").value}`}: where the request says another length or shape, such as portrait, set it (set_video with "seconds", set_shape).`;
}
/** The length a request for a new video names, when it names just one. */
function secondsIn(request) {
  const named = [...String(request || "").matchAll(/(\bat |\bafter |\bfrom )?\b(\d+(?:\.\d+)?)[ -]?(s|secs?|seconds?|min|minutes?)\b/gi)];
  return named.length === 1 && !named[0][1] ? Number(named[0][2]) * (/^min/i.test(named[0][3]) ? 60 : 1) : undefined;
}
const COMMON = new Set("the and with from that this into over new make create start starts scene video picture pictures image images photo second seconds portrait landscape widescreen square both name named call called save use using reference references then for are was you your his her its one two first last clip shape long".split(" "));
/** What the open workflow cannot run without and does not have yet, or nothing. A picture it needs comes with the files that hold words of the request. */
export async function lacking(request) {
  const brief = director()?.brief(), parts = (brief?.slots || []).filter((slot) => !slot.filled && !(slot.role === "identity" && brief.edit === "style")).map((slot) => `the ${slot.label.toLowerCase()} is not set (find_files, look_at, then add_reference with "slot":"${slot.role}")`);
  if (brief && !brief.script && !["character", "head"].includes(brief.edit)) parts.push("the video idea is empty (set_video)");
  const words = holders("text")[0];
  if (!brief && words && widget(words, "source")?.value !== "advanced" && !widget(words, "text").value) parts.push(`the prompt is empty (set_fields, node "${labels().find((entry) => entry.node === words).label}", "text")`);
  if (brief && /^ref2v$/.test(brief.mode) && !pictures(director().node).some((item) => item.enabled !== false)) parts.push("no reference is added (find_files, look_at, then add_reference)");
  if (parts.some((part) => part.includes("add_reference"))) {
    const words = (String(request).toLowerCase().match(/[\p{L}\p{N}]{3,}/gu) || []).filter((word) => !COMMON.has(word)), near = await findFiles("input", [...new Set(words)].slice(0, 12).join(" "), "image", 12).catch(() => []);
    if (near.length) parts.push(`files in the input folder with words of the request, the best first: ${near.slice(0, 8).map((entry) => entry.path).join(", ")}`);
  }
  return parts.join("; ");
}
const cleanName = (name) => String(name || "").replace(/[^\p{L}\p{N}_\- ]+/gu, " ").replace(/\s+/g, " ").trim().slice(0, 80).trim();
function modeOf(mode) {
  const { modes } = director() || { modes: Object.keys(VIDEO_MODES).map((key) => ({ key, label: key })) }, wanted = String(mode).toLowerCase().trim();
  const hit = modes.find((entry) => entry.key === wanted || entry.label.toLowerCase() === wanted);
  if (!hit) throw new Error(`"mode" is one of ${modes.map((entry) => `${entry.key} (${entry.label})`).join(", ")}.`);
  return hit.key;
}
function editOf(edit) {
  if (!["character", "head", "vfx", "style"].includes(edit)) throw new Error('"edit" is character, head, vfx or style.');
  return edit;
}

const TOOLS = {
  set_fields: {
    use: '{"tool":"set_fields","node":"image_prompt","values":{"text":"..."}}', about: "change fields of one node, by the names in the workflow list",
    async run(changes, { node: label, values }, request) {
      const node = find(label);
      if (node.samuraiforgeDirector) return setDirector(changes, node, values, request);
      if (widget(node, "items") && Object.keys(values || {}).some((name) => ["description", "mask", "file", "name", "enabled", "references", "items"].includes(name))) return viaReferences(changes, values, request);
      if (/SAMPLING_SETTINGS$/.test(node.type) && !ASKS_FOR_SAMPLING.test(request)) return { text: "The sampling settings stay as they are: they are tuned for this model and the request is not about them. Go on.", quiet: true };
      const done = [], failed = [];
      if (/_FORMAT$/.test(node.type) && Object.keys(values || {}).some((name) => SHAPE.includes(name))) {
        // the size fields depend on each other, so whatever the model wrote goes through set_shape
        const { width, height, megapixels } = values, words = SHAPE.map((name) => values[name]).join(" ").toLowerCase(), turned = /portrait|landscape|square/.exec(words)?.[0];
        const ratio = /\d+\s*:\s*\d+/.exec(words)?.[0], wide = Number(width), high = Number(height);
        done.push(TOOLS.set_shape.run(changes, { ratio, megapixels, shape: turned || (!ratio && wide && high ? (wide < high ? "portrait" : wide > high ? "landscape" : "square") : undefined) }).text.replace(/\.$/, ""));
        values = Object.fromEntries(Object.entries(values).filter(([name]) => !SHAPE.includes(name)));
      }
      for (const [name, value] of Object.entries(values || {})) {
        // a field named on the wrong node still has only one place it can mean
        const others = holders(name), owner = widget(node, name) || others.length !== 1 ? node : others[0], target = widget(owner, name);
        try {
          if (!target || !editable(target)) throw new Error(`${label} has no field ${name}; it has ${node.widgets.filter(editable).map((entry) => entry.name).join(", ")}.`);
          const next = fitted(target, value);
          changes.set(owner, name, next);
          if (owner !== node) changes.redraw(owner);
          done.push(String(next).length > 60 ? `${name} (the whole text, ${String(next).split(/\s+/).length} words)` : `${name} = ${next}`);
        } catch (error) { failed.push(error.message); }
      }
      changes.redraw(node);
      if (values?.edit_mode) failed.push(switchOn(changes), unused());
      return { text: [done.length ? `Set on ${label}: ${done.join("; ")}.` : "", ...failed].filter(Boolean).join("\n"), failed: !done.length };
    },
  },
  set_shape: {
    use: '{"tool":"set_shape","shape":"portrait","ratio":"4:3","megapixels":1}', about: 'the size of the picture: shape "portrait", "landscape" or "square", a ratio such as 4:3, 3:2 or 16:9, and megapixels (of the finished picture or video); leave out what stays',
    run(changes, { shape, ratio, megapixels }) {
      shape = shapeOf(shape);
      const node = packNodes().find((entry) => /_FORMAT$/.test(entry.type));
      if (!node && director()) return directorShape(changes, shape, ratio, megapixels);
      if (!node) throw new Error("This workflow has no node that sets a size.");
      let [wide, high] = (/^(\d+)\s*:\s*(\d+)$/.exec(String(ratio || "").trim()) || []).slice(1).map(Number);
      const now = widget(node, "aspect").value;
      let turned = shape || (wide < high ? "portrait" : wide > high ? "landscape" : widget(node, "orientation").value);
      if (wide < high) [wide, high] = [high, wide];
      const aspect = turned === "square" ? "1:1" : wide ? `${wide}:${high}` : /^\d+:\d+$/.test(now) && now !== "1:1" ? now : "4:3";
      if (turned === "square") turned = "landscape";
      const next = [["sizing", "megapixels"], ...(shape || wide ? [["aspect", aspect], ["orientation", turned]] : []), ...(megapixels ? [["megapixels", megapixels]] : [])]
        .filter(([name]) => widget(node, name)).map(([name, value]) => [name, fitted(widget(node, name), value)]);
      for (const [name, value] of next) changes.set(node, name, value);
      changes.redraw(node);
      return { text: `The picture is ${next.map(([name, value]) => `${name} ${value}`).join(", ")}.` };
    },
  },
  field_options: {
    use: '{"tool":"field_options","node":"image_format"}', about: 'everything a node lets you set, with its value, what it accepts and what it does. Add "field" for one of them. The Director (h3_director) has many: without more you get its sections, with "section" the settings of one. Read it before you set something you are not sure of',
    run(changes, { node: label, field, section }) {
      const node = find(label), all = settingsOf(node), about = (entry) => entry.tooltip || entry.options?.tooltip || "";
      if (field) {
        const target = node.samuraiforgeDirector ? setting(node, field) : widget(node, field);
        if (!target || (!node.samuraiforgeDirector && !editable(target))) throw new Error(`${label} has no field ${field}.`);
        return { text: `${target.name} = ${shortly(target.value)}: ${takes(target, 200)}. ${about(target)}`, shown: `Read what ${target.label || target.name} accepts.` };
      }
      const groups = [...new Set(all.map((entry) => entry.group).filter(Boolean))], wanted = String(section || "").toLowerCase();
      if (groups.length && !groups.some((name) => name.toLowerCase() === wanted)) {
        return { text: `Sections of the Director's settings:\n${groups.map((name) => `- ${name}: ${all.filter((entry) => entry.group === name && entry.shown).map((entry) => `${entry.name}=${shortly(entry.value, 40)}`).join(", ")}`).join("\n")}`, shown: "Read the Director's settings." };
      }
      const listed = all.filter((entry) => !groups.length || (entry.group.toLowerCase() === wanted && entry.shown));
      return { text: listed.map((entry) => `- ${entry.name} = ${shortly(entry.value)}: ${takes(entry, 14)}. ${about(entry).slice(0, 260)}`).join("\n") || "Nothing can be set here.", shown: `Read the settings of ${section || label}.` };
    },
  },
  switch_node: {
    use: '{"tool":"switch_node","node":"frame_interpolate","on":true}', about: "switch a whole node on or off, such as an extra pass or a cleanup step; off lets the picture through unchanged. Only for optional nodes, when the request needs it",
    run(changes, { node: label, on }) {
      const node = find(label);
      if (/_(MODEL|DIRECTOR|PROMPT|FORMAT|SAMPLE|SAMPLING_SETTINGS|ENCODE|DECODE|SAVE|PRESETS)$/.test(node.type)) throw new Error(`${label} is needed for the run and stays on.`);
      changes.turn(node, on !== false);
      return { text: `${label} is ${on === false ? "off" : "on"}.` };
    },
  },
  list_saved: {
    anywhere: true, use: '{"tool":"list_saved"}', about: "the saved scenes or works of the open workflow, the user's workflow files, and the templates a new workflow can start from",
    async run() {
      const saved = works() ? await works().list() : [], flows = await listFlows();
      const some = (names, most) => `${names.slice(0, most).join("; ") || "none"}${names.length > most ? `; and ${names.length - most} more` : ""}`;
      return { text: [...(works() ? [`Saved ${works().kind}s for open_work: ${some(saved.map((entry) => entry.name), 80)}`] : []), `Workflow files for open_workflow: ${some(flows, 80)}`,
        `Templates for new_workflow: ${(await listTemplates()).map((entry) => entry.title).join("; ")}`].join("\n"), shown: "Read what is saved." };
    },
  },
  new_work: {
    use: '{"tool":"new_work","name":"rooftop chase","mode":"i2v"}', needs: () => works(),
    about: 'the one action for a clean start: it saves the open scene or work and starts a new, empty one under a new name in this workflow, with the prompt, the negative and every reference cleared in the same step; model, LoRAs and settings stay. Nothing else is needed to clear the old work, and nothing of it is lost. "keep":true starts it as a copy instead. "references":[2] brings those references of the open one along, by number, switched on, also ones that were off: use it whenever the new thing works from a picture that is already here. In the Director, "mode" is what it makes, see set_mode',
    async run(changes, { name, mode, edit, keep, references }, request) {
      const target = works(), wanted = cleanName(name), holder = usesReferences() || director() ? board() : null, had = holder ? pictures(holder) : [];
      const along = [references].flat().filter((number) => number !== undefined).map((number) => ({ ...had[reference(number, had)], enabled: true }));
      if (!wanted) throw new Error("new_work needs a short, telling name.");
      const picked = mode === undefined || !director() ? undefined : modeOf(mode);
      if ((await target.list()).some((entry) => entry.name.toLowerCase() === wanted.toLowerCase())) throw new Error(`There is already a saved ${target.kind} "${wanted}". Pick another name, or open it with open_work.`);
      for (const node of packNodes()) changes.hold(node);
      const kept = await target.start({ name: wanted, mode: picked, keep: keep === true });
      changes.made.push({ works: target, name: wanted });
      if (picked === "edit" && edit) director().setMode("edit", editOf(edit));
      if (along.length && keep !== true) {
        changes.set(holder, "items", JSON.stringify(along));
        changes.redraw(holder);
        director()?.load();
      }
      const listed = (items) => items.map((item, index) => `${index + 1}. ${item.file}${item.name ? ` (${item.name})` : ""}${item.description ? `: ${item.description}` : ""}`).join("; ");
      const refs = keep === true || !had.length ? "" : along.length ? ` It has these references of the one before, switched on: ${listed(along)}.` : ` Only if the request asks for a picture of the one before, add it with add_reference and its file: ${listed(had)}. Otherwise leave them out.`;
      return { text: `Started the ${target.kind} "${wanted}"${keep === true ? " as a copy" : along.length ? ": its prompt is empty" : ": its prompt and references are empty"}.${refs}${kept ? ` What was open before had no saved name; it is kept as "${kept}".` : ""} Fill it now, from the user's request alone: nothing of the work before applies to it.${slotWords()}${startWords(changes, request)}` };
    },
  },
  open_work: {
    use: '{"tool":"open_work","name":"rooftop chase"}', about: "save the open scene or work and open another saved one", needs: () => works(),
    async run(changes, { name }) {
      const target = works(), saved = await target.list(), wanted = String(name || "").toLowerCase();
      const hit = saved.find((entry) => entry.name.toLowerCase() === wanted) || (wanted && saved.filter((entry) => entry.name.toLowerCase().includes(wanted)).length === 1 && saved.find((entry) => entry.name.toLowerCase().includes(wanted)));
      if (!hit) throw new Error(`There is no saved ${target.kind} "${name}". Saved: ${saved.slice(0, 60).map((entry) => entry.name).join("; ") || "none"}`);
      for (const node of packNodes()) changes.hold(node);
      const kept = await target.open(hit.name);
      return { text: `Opened "${hit.name}".${kept ? ` What was open before is kept as "${kept}".` : ""}` };
    },
  },
  new_workflow: {
    anywhere: true, use: '{"tool":"new_workflow","name":"Beach portraits","template":"Krea 2: Text to Image"}',
    about: 'make a new workflow file and open it in a tab of its own: "template" is the title of a template (an Edit one works from pictures the user gives, a Text to Image one from words alone), or "copy" for a copy of the open workflow with its model and settings. A piece of work is started in it under the same name. Only when the user asks for a separate workflow file, or none of their workflows makes this kind of thing; anything new of the kind the open one makes is new_work, also when they call it a new workflow',
    async run(changes, { name, template, mode, none_fits }, request) {
      const list = await listTemplates(), copy = plainly(template) === "copy", plain = plainly;
      const hit = list.find((entry) => plain(entry.title) === plain(template)) || (list.filter((entry) => plain(entry.title).includes(plain(template))).length === 1 && list.find((entry) => plain(entry.title).includes(plain(template))));
      if (!copy && (!template || !hit)) throw new Error(`"template" is "copy" for the open workflow again, or one of: ${list.map((entry) => entry.title).join("; ")}`);
      if (copy && !packNodes().length) throw new Error("Nothing is open to copy. Name a template.");
      if (!OWN_FILE.test(request || "")) {
        if (works() && (copy || sameKind(hit.file))) throw new Error(`The open workflow makes this already, and the user did not ask for a separate file. Save it as a new ${works().kind} here: {"tool":"new_work","name":"${cleanName(name) || "a short name"}"${director() ? ',"mode":"…"' : ""}}`);
        const flows = none_fits === true ? [] : await listFlows();
        if (flows.length) throw new Error(`The user has these workflows: ${flows.slice(0, 60).join("; ")}. If one of them makes this kind of thing, open it with open_workflow and start with new_work there. Only if none does, call new_workflow again with "none_fits":true.`);
      }
      const picked = mode === undefined ? undefined : modeOf(mode);
      // the open work is saved in its own workflow first; the copy then starts a fresh one
      if (works()?.name()) await works().save();
      const made = await createFlow(name, hit?.file);
      changes.before.clear();
      changes.flow = made;
      let note = "";
      const target = works(), own = cleanName(made);
      if (target && !(await target.list()).some((entry) => entry.name.toLowerCase() === own.toLowerCase())) {
        await target.start({ name: own, mode: director() ? picked : undefined });
        changes.made.push({ works: target, name: own });
        note = ` The ${target.kind} "${own}" is started in it, empty.${slotWords()}${startWords(changes, request)}`;
      } else if (target) note = ` A ${target.kind} "${own}" is already saved, so start one under another name with new_work.`;
      const gone = packNodes().flatMap((node) => (node.widgets || []).filter((entry) => editable(entry) && node.type !== WRITER_PICTURE && Array.isArray(choicesOf(entry)) && !choicesOf(entry).includes(entry.value)).map((entry) => `${labels().find((listed) => listed.node === node).label}.${entry.name}`));
      return { text: `Made and opened the workflow "${made}".${note}${gone.length ? ` These fields name something this machine does not have; pick from field_options: ${gone.join(", ")}.` : ""}` };
    },
  },
  open_workflow: {
    anywhere: true, use: '{"tool":"open_workflow","name":"Beach portraits"}', about: "open one of the user's workflow files in its own tab; the open one stays in its tab",
    async run(changes, { name }) {
      const opened = await showFlow(name);
      changes.before.clear();
      return { text: `Opened the workflow "${opened}".${packNodes().length ? "" : " It has no Samurai Forge nodes, so there is nothing in it you can change."}` };
    },
  },
  save_work: {
    use: '{"tool":"save_work"}', about: "save the open scene or work, and the workflow file it is in. What you start with new_work or new_workflow is saved by itself; use this only when the user asks to save",
    async run() {
      const done = [];
      if (works()?.name()) { await works().save(); done.push(`${works().kind} "${works().name()}"`); }
      if (openFlow()) done.push(`workflow "${await saveFlow()}"`);
      if (!done.length) throw new Error("Nothing here has a name yet. Use new_work with \"keep\":true and a name.");
      return { text: `Saved ${done.join(" and ")}.` };
    },
  },
  set_mode: {
    use: '{"tool":"set_mode","mode":"fl2v"}', needs: "H3_DIRECTOR",
    about: 'what the Director makes: t2v (words alone), i2v (starts on a picture), fl2v (first and last picture), l2v (ends on a picture), continue (goes on from a video), ref2v (people, places, voices and clips as references), edit (changes a video; add "edit": character, head, vfx for any change, style)',
    run(changes, { mode, edit }) {
      const target = director();
      changes.hold(target.node, ["settings"]);
      target.setMode(modeOf(mode), edit === undefined ? undefined : editOf(edit));
      return { text: `The Director's mode is ${modeOf(mode)}.${slotWords()}` };
    },
  },
  set_timeline: {
    use: '{"tool":"set_timeline","number":2,"at":4.5,"length":2}', needs: "H3_DIRECTOR",
    about: 'put a reference on the Director\'s timeline so that it shows or sounds at that second, or move it there. For a video or sound: "length" and "skip" (seconds of its start left out), "use" guide (follow it), continue (a video the whole begins with) or exact (a sound played as it is). "remove":true takes it off the timeline',
    run(changes, { number, at, length, skip, use, remove }) {
      const node = director().node, index = reference(number, pictures(node)), item = pictures(node)[index];
      if (item.role) throw new Error(`Reference ${number} is in the slot "${item.role}"; it needs no place on the timeline.`);
      const allowed = { video: ["guide", "continue"], audio: ["guide", "exact"] }[item.kind];
      if (use !== undefined && !allowed?.includes(use)) throw new Error(allowed ? `"use" for a ${item.kind} is ${allowed.join(" or ")}.` : "A picture has no \"use\".");
      changes.hold(node, ["settings", "items"]);
      const clip = director().place(index + 1, { at, length, skip, use, off: remove === true });
      return { text: clip ? `Reference ${number} is on the timeline at ${+clip.start.toFixed(2)} s.` : `Reference ${number} is off the timeline.` };
    },
  },
  set_reference: {
    use: '{"tool":"set_reference","number":1,"description":"...","mask":"person"}',
    about: 'change a reference: file, name, description (one short line of what this picture is there to give: face, hair and build of the person, or the place, or the object; never its background or props, never the new clothes), enabled, mask ("whole picture", "face and hair", "face", "person", or words for what to keep)',
    async run(changes, values, request) {
      const node = board(), items = pictures(node), index = reference(values.number, items);
      const kept = values.mask !== undefined && (items[index].focus || node.samuraiforgeDirector) && request !== undefined && !ASKS_FOR_MASK.test(request);
      if (kept) values = { ...values, mask: undefined };
      if (values.file) values = { ...values, file: await checkFile(values.file) };
      const file = values.file || items[index].file, swapped = Boolean(values.file) && values.file !== items[index].file;
      // a small model searches, then writes a new description under the old picture and calls the picture changed
      if (swapped) swapOnce(changes, values.number, items[index].file);
      if (!swapped && values.description && items[index].kind === "image" && !changes.swapped && !changes.toldSwap && ASKS_FOR_PICTURE.test(request || "")) {
        changes.toldSwap = true;
        return { text: `Not changed: reference ${values.number} still shows ${items[index].file}, and a new description does not change the picture. If the request wants another picture there, put it in first: {"tool":"use_picture","search":"the name or what it shows","number":${values.number}}, or set_reference with "file" and the exact path find_files gave. If the picture is meant to stay, send this action again.`, failed: true, again: true };
      }
      if (values.description && items[index].kind === "image" && !seen.has(file)) {
        const picture = await shrunk(viewUrl(file));
        seen.add(file);
        if (!swapped) return { text: `Not changed yet: you described reference ${values.number} without having seen it. Here it is. Set its description again, from what this picture shows.`, picture, file, failed: true };
        // the new picture goes in at once; only its description waits until it was seen
        fillReference(changes, node, items[index], { file, enabled: true, description: "", mask: kept ? undefined : values.mask });
        changes.set(node, "items", JSON.stringify(items));
        changes.redraw(node);
        changes.swapped = true;
        return { text: `Reference ${values.number} now shows ${file} and is switched on; it is attached. Its description is empty: you had not seen the picture. Write it now from what this picture shows: {"tool":"set_reference","number":${values.number},"description":"..."}`, picture, file };
      }
      if (swapped) changes.swapped = true;
      fillReference(changes, node, items[index], values);
      changes.set(node, "items", JSON.stringify(items));
      changes.redraw(node);
      return { text: `Reference ${values.number} updated.${kept ? ` Its mask stays ${maskOf(node, items[index])}: that is right for this request. Go on.` : ""}` };
    },
  },
  add_reference: {
    use: '{"tool":"add_reference","file":"folder/photo.png","description":"...","mask":"whole picture"}', about: 'add a picture, video or sound as a reference: a file from the input folder, or "file.png [output]" from the output folder. In the Director "slot" puts it where the mode needs it: first, last, source, identity or continue; "name" is what the idea calls it',
    async run(changes, values) {
      const node = board(), items = pictures(node), target = node.samuraiforgeDirector;
      if (!values.file) throw new Error("add_reference needs a file. Use find_files.");
      if (/^\d+$/.test(String(values.file))) throw new Error("\"file\" is the file's name as find_files lists it, not its number.");
      const kind = /\.(mp4|webm|mov|mkv)( \[output\])?$/i.test(values.file) ? "video" : /\.(wav|mp3|flac|ogg|m4a)( \[output\])?$/i.test(values.file) ? "audio" : "image";
      const slots = target?.brief().slots || [], fits = slots.filter((slot) => slot.kind === kind);
      const slot = values.slot ? slots.find((entry) => entry.role === values.slot) : fits.length === 1 ? fits[0] : undefined;
      if (values.slot && !slot) throw new Error(`This mode has no slot "${values.slot}"${slots.length ? `; it has ${slots.map((entry) => entry.role).join(", ")}` : ""}. set_mode changes the mode.`);
      if (slot && slot.kind !== kind) throw new Error(`The slot "${slot.role}" takes a ${slot.kind}, not a ${kind}.`);
      if (slots.length && !slot) throw new Error(`Name the slot it goes in: ${slots.map((entry) => `${entry.role} (${entry.kind})`).join(", ")}.`);
      if (target && !slot && items.filter((item) => item.kind === kind && item.ref !== false && !item.role && item.enabled !== false).length >= target.limits[kind]) throw new Error(`The model takes at most ${target.limits[kind]} references of this kind.`);
      const item = { kind, file: "", name: slot ? slot.label.toLowerCase() : `${kind} ${items.filter((entry) => entry.kind === kind).length + 1}`, description: "", enabled: true, ...(slot ? { ref: false, role: slot.role } : {}) };
      const file = await checkFile(values.file);
      // a picture it has not seen goes in without the description, which is written once it was shown
      const unseen = values.description && kind === "image" && !seen.has(file);
      seen.add(file);
      changes.swapped = true;
      fillReference(changes, node, item, { ...values, file, ...(unseen ? { description: "" } : {}) });
      const next = [...items.filter((entry) => !slot || entry.role !== slot.role), item];
      changes.set(node, "items", JSON.stringify(next));
      changes.redraw(node);
      target?.load();
      const shown = unseen ? { picture: await shrunk(viewUrl(file)), file } : {}, describe = unseen ? ` It is attached. Its description is empty: you had not seen it. Write it now from what the picture shows: {"tool":"set_reference","number":${next.length},"description":"..."}` : "";
      return { ...shown, text: (slot ? `Set as ${slot.label.toLowerCase()} (reference ${next.length}).${next.length <= items.length ? " It took the place of the one that was there; several pictures to appear in one video need the mode ref2v." : ""}` : `Added as reference ${next.length}.${target && target.brief().mode === "t2v" ? " But the mode is t2v, which reads no references: set_mode to ref2v, or to i2v for a first frame." : ""}`) + describe };
    },
  },
  use_picture: {
    use: '{"tool":"use_picture","search":"chris","number":1}', needs: () => usesReferences() || director(),
    about: 'find one picture in the input folder and put it in as a reference, in a single step: "search" is the name the user gave it, or the criteria of the user as plain words for what must be visible ("woman long red hair freckles beach", "not" in front of what must be absent): every picture of the input folder is ranked by its tags and description, however many there are. When several fit about equally you get them side by side and choose with "pick". With "number" it takes the place of that reference\'s picture and switches it on; without, it is added as a new reference (in the Director with "slot" where the mode has slots). The picture comes back attached, so you see it at once. Use this whenever the user names or describes a picture to work from; "pick":2 takes the next best match when the first is the wrong one',
    async run(changes, { search, number, slot, pick }) {
      if (!String(search || "").trim()) throw new Error("use_picture needs \"search\": the name of the picture or what it shows.");
      const found = await findFiles("input", search, "image"), all = [...new Set([...aloneTagged(found, search).map(([, tagged]) => tagged[0]), ...found])];
      const at = Math.max(1, Number(pick) || 1) - 1, file = all[at];
      // several fit about as well: they are shown side by side and the model chooses by eye, instead of taking the first or asking the user
      const close = all.filter((entry) => entry.score >= all[0].score - 0.5);
      if (pick === undefined && all.length > 1 && close.length > 1 && all[0] !== aloneTagged(found, search)[0]?.[1][0]) {
        const offered = all.slice(0, 8);
        return { text: `${all.length} pictures match "${search}"; nothing is changed yet. The best ${offered.length} are attached as one sheet, numbered left to right, top to bottom:\n${offered.map((entry, index) => `${index + 1}. ${entry.path}${noted(entry) ? `: ${noted(entry).slice(0, 140)}` : ""}${entry.lacks?.length ? ` (nothing about: ${entry.lacks.join(", ")})` : ""}`).join("\n")}\nLook at them and choose the one that fits the request best yourself; do not ask the user which. Then: {"tool":"use_picture","search":${JSON.stringify(search)},"pick":N${number !== undefined ? `,"number":${number}` : ""}${slot ? `,"slot":${JSON.stringify(slot)}` : ""}}. If none of them fits, search again with other words for the same thing.`,
          picture: await sheet(offered, "input"), shown: `Found ${all.length} pictures for “${search}”; choosing.` };
      }
      if (!file) {
        const blind = (await untagged()).length;
        throw new Error(all.length ? `There are only ${all.length} matches for "${search}".` : `No picture in the input folder matches "${search}". Try fewer or other words${blind ? `; ${blind} pictures have no tags yet and are found by file name only (find_files with an empty search and "show":true shows the newest)` : ""}. If nothing fits, tell the user which picture is missing.`);
      }
      const node = board();
      let where;
      if (number !== undefined) {
        const items = pictures(node), index = reference(number, items);
        if (items[index].kind !== "image") throw new Error(`Reference ${number} is a ${items[index].kind}, not a picture.`);
        if (items[index].file === file.path) return { text: `Reference ${number} already shows ${file.path}. Nothing to change: go on with what is left.` };
        swapOnce(changes, number, items[index].file);
        // what was written about the old picture does not describe this one
        Object.assign(items[index], { file: file.path, enabled: true, description: "" });
        changes.swapped = true;
        changes.set(node, "items", JSON.stringify(items));
        changes.redraw(node);
        director()?.load();
        where = `Reference ${number} is now ${file.path}, switched on.`;
      } else {
        const added = await TOOLS.add_reference.run(changes, { file: file.path, slot });
        where = `${added.text} It is ${file.path}.`;
      }
      seen.add(file.path);
      const index = number ?? pictures(board()).length, others = all.filter((entry) => entry !== file).slice(0, 4).map((entry) => `${all.indexOf(entry) + 1}. ${entry.path}${noted(entry) ? ` (${noted(entry).slice(0, 80)})` : ""}`);
      return { text: [`${where}${noted(file) ? ` Its notes: ${noted(file)}.` : ""} It is attached: look at it.`,
        `If it is the right one, give it its description: {"tool":"set_reference","number":${index},"description":"one short line of what it is there to give"}.`,
        others.length ? `If it is the wrong one, the other matches are: ${others.join("; ")}. Take one with {"tool":"use_picture","search":${JSON.stringify(search)},"pick":N${number !== undefined ? `,"number":${number}` : `} after {"tool":"remove_reference","number":${index}`}}.` : "",
        holders("edit_mode").length ? [switchOn(changes), unused()].filter(Boolean).join(" ") : ""].filter(Boolean).join("\n"), picture: await shrunk(viewUrl(file.path)), file: file.path };
    },
  },
  remove_reference: {
    use: '{"tool":"remove_reference","number":2}', about: "take a reference out of the workflow (the file stays)",
    run(changes, { number }) {
      const node = board(), items = pictures(node), index = reference(number, items);
      if (node.samuraiforgeDirector) {
        // its clips on the timeline go with it
        for (const name of ["items", "settings"]) if (!changes.before.has(`${node.id}:${name}`)) changes.before.set(`${node.id}:${name}`, { node, name, value: widget(node, name).value });
        node.samuraiforgeDirector.removeAsset(items[index].id);
        return { text: `Removed reference ${number}.` };
      }
      items.splice(index, 1);
      changes.set(node, "items", JSON.stringify(items));
      changes.redraw(node);
      return { text: `Removed reference ${number}.` };
    },
  },
  prompt_rules: {
    use: '{"tool":"prompt_rules"}', about: "read how a prompt for the open model and job is built, and whether you write the idea or the finished prompt. Read it once before you write, improve or judge one",
    async run() { return { text: await promptRules(), shown: "Read the prompt rules of this workflow." }; },
  },
  find_files: {
    anywhere: true, use: '{"tool":"find_files","search":"beach","kind":"image","show":true}', about: 'search the input folder by what is in the pictures: the tags and descriptions a vision model or the user gave them, and the file names. Use plain words for what must be visible ("woman red dress beach"); the best matches come first, an empty search lists the newest. "folder":"output" searches the finished pictures and videos instead. "show":true also gives you small pictures of the first twelve, numbered, to choose by eye; "page":2 gives the next ones. Look at the one you choose with look_at before you use it',
    async run(changes, { search = "", kind = "all", folder = "input", show = false, page = 1 }) {
      const root = folder === "output" ? "output" : "input", most = show ? 12 : 25, from = (Math.max(1, Number(page) || 1) - 1) * most;
      const found = await findFiles(root, search, show ? "image" : kind);
      const named = aloneTagged(found, search), all = [...new Set([...named.map(([, tagged]) => tagged[0]), ...found])], files = all.slice(from, from + most);
      const sure = named.map(([word, tagged]) => `\nOnly ${tagged[0].path} has the tag "${word}": it is the one meant by that name. Take it without looking through the others.`).join("");
      const text = files.map((file, index) => `${show ? `${index + 1}. ` : ""}${file.path}${root === "output" ? " [output]" : ""}${noted(file) ? `: ${noted(file)}` : ""}`).join("\n") || "Nothing found.";
      const blind = search && root === "input" && kind !== "video" && kind !== "audio" ? (await untagged()).length : 0;
      const hint = blind ? `\n(${blind} picture${blind === 1 ? " has" : "s have"} no tags yet and can only be found by file name: look through the newest with an empty search and "show":true${files.length ? " if none of these fit" : ""}, or tell the user that you can tag them with tag_files.)` : "";
      return { text: `${text}${sure}${all.length > from + most ? `\n(${all.length - from - most} more; "page":${Math.max(1, Number(page) || 1) + 1})` : ""}${hint}`, shown: `Found ${all.length} file${all.length === 1 ? "" : "s"}${search ? ` for “${search}”` : ""}.`, ...(show && files.length ? { picture: await sheet(files, root) } : {}) };
    },
  },
  look_at: {
    anywhere: true, use: '{"tool":"look_at","picture":1}', about: 'see a picture or video yourself: a reference number, a file from the input folder, "result" for the newest finished picture or video, or "writer" for the picture only the Prompt Writer gets. A video comes whole, or as four frames with their times',
    async run(changes, { picture }) {
      if (String(picture) === "result") {
        const { text, picture: still, video } = await lastResult();
        return { text, picture: still, video };
      }
      let file = picture;
      if (String(picture) === "writer") {
        file = writerPicture()?.file;
        if (!file) throw new Error("No picture is set for the Prompt Writer.");
      }
      if (/^\d+$/.test(String(picture))) {
        const items = pictures(board()), item = items[reference(picture, items)];
        if (item.kind === "audio") throw new Error(`Reference ${picture} is a sound; it cannot be looked at. Its description: ${JSON.stringify(item.description || "")}.`);
        file = item.file;
      }
      if (/\.(mp4|webm|mov|mkv)$/i.test(String(file))) {
        const shot = await stills(urlOf(file));
        seen.add(file);
        return { text: `Video ${picture} (${shot.seconds.toFixed(1)} s) is attached; where you get four frames instead, they run left to right and top to bottom, each with its time.`, picture: shot.picture, video: file, file };
      }
      const shot = await shrunk(urlOf(file));
      seen.add(file);
      return { text: `Picture ${picture} is attached.`, picture: shot, file };
    },
  },
  set_lora: {
    use: '{"tool":"set_lora","name":"part of its name","enabled":true,"strength":0.8}', about: "switch an installed LoRA on or off, or change its strength",
    run(changes, { name, enabled, strength }) {
      const node = holders("loras")[0];
      if (!node) throw new Error("This workflow has no LoRA list.");
      const state = json(widget(node, "loras").value || "{}", {}), rows = Array.isArray(state) ? state : state.items || [];
      const fits = (text) => text.toLowerCase().includes(String(name || "").toLowerCase());
      let row = rows.find((entry) => fits(entry.name));
      const fresh = row ? "" : lorasOff().find(fits);
      if (name && fresh) rows.push(row = { name: fresh, enabled: true, model_strength: 1 });
      if (!name || !row) throw new Error(`No LoRA in the list matches "${name}".`);
      if (enabled !== undefined) row.enabled = Boolean(enabled);
      if (Number.isFinite(Number(strength)) && strength !== undefined) row.model_strength = Number(strength);
      changes.set(node, "loras", JSON.stringify(state));
      changes.redraw(node);
      return { text: `${row.name}: ${row.enabled === false ? "off" : `on at ${row.model_strength}`}.` };
    },
  },
  edit_preset: {
    use: '{"tool":"edit_preset","name":"..."}', about: "apply a preset of the Krea edit_prepare node: LoRA, positions, boosts and masks together; a wrong name lists them", needs: "KREA_EDIT_PREPARE",
    async run(changes, { name }) {
      const node = find("krea_edit_prepare"), presets = Object.values(await (await api.fetchApi(EDIT_PRESETS)).json());
      const preset = presets.find((entry) => entry.label.toLowerCase() === String(name || "").toLowerCase()) || (name ? presets.find((entry) => entry.label.toLowerCase().includes(String(name).toLowerCase())) : null);
      if (!preset) throw new Error(`Edit presets: ${presets.map((entry) => `${entry.label} (${entry.source})`).join("; ")}`);
      for (const holder of [node, ...holders("edit_mode"), ...holders("items")]) for (const entry of holder.widgets) if (!changes.before.has(`${holder.id}:${entry.name}`)) changes.before.set(`${holder.id}:${entry.name}`, { node: holder, name: entry.name, value: entry.value });
      applyEditPreset(node, preset);
      return { text: `Applied "${preset.label}". ${switchOn(changes)}`.trim() };
    },
  },
  set_video: {
    use: '{"tool":"set_video","idea":"...","negative":"...","seconds":30,"clips":4}', about: "write the Director's video idea (the whole video in words; the writer plans the clips from it), its whole length in seconds and into how many clips it is cut (each 3 to 14 s); leave out what stays", needs: "H3_DIRECTOR",
    run(changes, { idea, seconds, clips, negative }, request) {
      const target = director(), now = target.brief();
      if (idea !== undefined && !now.edit && changes.made.length) seconds ??= secondsIn(request);
      if (idea === undefined && seconds === undefined && clips === undefined && negative === undefined) throw new Error("set_video needs an idea, a negative, seconds or clips.");
      // a small model writes a few lines for a minute of video; it is sent back once, and the user's own words always go in
      const length = Number(seconds ?? now.seconds), cut = Math.min(Math.max(1, Math.floor(length / 3)), Number(clips) || clipCount(length, now.slice)), words = String(idea ?? "").split(/\s+/).filter(Boolean).length;
      if (idea !== undefined && !now.edit && !changes.toldLength && words < cut * clipWords(cut)[0] * 0.5 && !String(request || "").includes(String(idea).trim())) {
        changes.toldLength = true;
        return { text: `Not set yet: ${words} words is too thin for ${length} s. ${fullIdea(length, cut)} Then set it with set_video again.`, failed: true };
      }
      // the panel keeps its state in this field, so it is what one click takes back
      for (const name of ["settings", "notes"]) {
        if (!changes.before.has(`${target.node.id}:${name}`)) changes.before.set(`${target.node.id}:${name}`, { node: target.node, name, value: widget(target.node, name).value });
      }
      // a negative lists the things themselves: "no watermark" there asks for one
      if (negative !== undefined) negative = String(negative).split(/[,;\n]+/).map((part) => part.trim().replace(/^(?:no|not|without|avoid|never)\s+(?:any\s+)?/i, "").replace(/\.$/, "")).filter(Boolean).join(", ");
      target.setIdea({ script: idea, seconds, count: clips, negative });
      const brief = target.brief();
      const done = [...(idea !== undefined ? [`the video idea is set (${String(idea).split(/\s+/).length} words)`] : []),
        ...(negative !== undefined ? [`the negative is ${brief.negative ? JSON.stringify(brief.negative) : "empty"}`] : []),
        ...(seconds !== undefined || clips !== undefined || idea !== undefined ? [share(brief.seconds, brief.count)] : [])];
      const bare = idea !== undefined && negative === undefined && !now.edit && !brief.negative ? ' The negative is empty: when something is likely to turn up uninvited in this video (an extra person, text, a cut to another place, clothes on someone naked), list it with set_video "negative".' : "";
      return { text: done.join("; ").replace(/^./, (first) => first.toUpperCase()) + "." + bare };
    },
  },
  tag_files: {
    anywhere: true, use: '{"tool":"tag_files"}', about: "have the vision model look at every picture of the input folder that has no tags yet and write its tags and description, so that find_files finds it by what it shows. Only when the user asks for it. It ends your turn: you leave the GPU for it",
    async run(changes, action, request) {
      if (!/\b(tag|tags|tagging|analy[sz]e|index|catalog|catalogue|otaguj|opisz)/i.test(request || "")) return { text: "Not started: the user did not ask for tagging. Tell them you can do it.", quiet: true };
      const names = (await untagged()).map((file) => file.path), { models } = await (await api.fetchApi("/samuraiforge/library/models")).json();
      if (!names.length) return { text: "Every picture has its tags already." };
      if (!models?.length) throw new Error("There is no local vision model with its mmproj file to tag with.");
      await api.fetchApi("/samuraiforge/chat/unload", { method: "POST" });
      const reply = await (await api.fetchApi("/samuraiforge/library/tag", { method: "POST", body: JSON.stringify({ model: models[0].id, names }) })).json();
      if (!reply.started) throw new Error(reply.message || "Tagging did not start.");
      return { text: `Tagging ${reply.count} picture${reply.count === 1 ? "" : "s"} in the background with ${models[0].label}.`, ends: true, note: `Tagging ${reply.count} picture${reply.count === 1 ? "" : "s"} in the background; the sidebar's Inputs tab shows how far it is.` };
    },
  },
  run_workflow: {
    use: '{"tool":"run_workflow"}', about: "queue the workflow. Only when the user's last message asks for a run. It ends your turn: you leave the GPU and the user sees the result, so write your summary of what you set in front of this action",
    async run(changes, action, request) {
      // a small model likes to run what it has just set up, even when the action was not offered
      if (!asksForRun(request)) return { text: "The workflow was not started and is not running. The user starts it.", quiet: true };
      await app.queuePrompt(0, 1);
      return { text: "Queued.", ends: true };
    },
  },
};

const available = (request) => Object.entries(TOOLS).filter(([name, tool]) => (name !== "run_workflow" || request === undefined || asksForRun(request)) && (tool.anywhere || packNodes().length) && (!/_reference$/.test(name) || usesReferences() || director())
  && (!tool.needs || (typeof tool.needs === "function" ? tool.needs() : packNodes().some((node) => node.type === PREFIX + tool.needs))));

/** What the model is told: the guide's part on the nodes, the sections for the open kind of workflow, the actions, and the workflow itself. */
export function instructions(guide, request, askFirst) {
  const model = family(), edits = model !== "minimax_h3" && (widget(holders("edit_model")[0], "edit_model")?.value === true || usesReferences());
  const sections = ["work", "build", "prompt", model, model === "minimax_h3" && director() ? `minimax_h3 ${director().brief().mode}` : "", ...(edits ? ["edit", `${model} edit`] : []), "result"].map((name) => guide[name]).filter(Boolean);
  return `${sections.join("\n\n")}

# Actions
To do something, write an action block and stop; the result comes back to you and you go on. Several actions may stand in one block, one per line.
How the turns go: a message in [square brackets] is a result or a note from the program, never the user speaking, and it answers no question of yours. The user reads and answers only an answer of yours that has no action block; that answer ends your work until they write again. So while you work, write at most one short line of what you are doing in front of an action block, and never a question there: nobody will answer it. When you truly cannot go on without the user (which of two things they mean, a file that is nowhere to be found), write the question alone, without any action, and stop. When the work is done, write the summary without an action and without asking whether to go on.
\`\`\`action
{"tool":"set_fields","node":"image_prompt","values":{"text":"A red fox asleep in fresh snow, close-up, low winter sun."}}
\`\`\`
${available(request).map(([name, tool]) => `- ${name}: ${tool.about}.${name === "new_workflow" && templates.length ? ` Templates: ${templates.join("; ")}.` : ""} ${tool.use}`).join("\n")}
${asksForRun(request) ? "" : "Nothing is running. The user starts the run with the Run button when they are ready; do not say it was started or queued.\n"}An action is valid JSON; a line break inside a text is written \\n.

# The open workflow right now
${snapshot()}${askFirst ? `

# Ask first
The user wants to be asked before you change anything, so the only actions you may write in this answer are the ones that read: prompt_rules, look_at, find_files, field_options, list_saved. When the message asks for something to be made or changed: say in two to four lines what you would set and write, then ask up to three short questions about what is unclear or could go two ways, each with your own suggestion, so that "yes" is enough of an answer. When nothing is unclear, ask only whether to go ahead. When the message is just a question or talk, answer it.` : ""}`;
}

// some models fall back to the call format they were trained on: <tool_call><function=look_at><parameter=picture>1</parameter></function></tool_call>, or JSON inside the same tag;
// Gemma writes <|tool_call>call:look_at{picture:1}<tool_call|>, with <|"|> for its quotes
const OWN_CALL = /<\|tool_call>[\s\S]*?(?:<tool_call\|>|$)|<tool_call>([\s\S]*?)(?:<\/tool_call>|$)|<function=[\w-]+>[\s\S]*?(?:<\/function>|$)/g;
export const withoutCalls = (text) => text.replace(OWN_CALL, "").trim();
function ownCalls(text) {
  return [...text.matchAll(OWN_CALL)].flatMap(([whole, inner]) => {
    const [, called, given] = /^<\|tool_call>\s*call:([\w-]+)\s*(\{[\s\S]*\})/.exec(whole) || [];
    if (called) {
      // the names stand without quotes; text inside quotes is left alone
      const args = json(given.replaceAll('<|"|>', '"').replace(/"(?:[^"\\]|\\[\s\S])*"|([{,]\s*)([A-Za-z_][\w.-]*)\s*:/g, (part, before, name) => (name ? `${before}"${name}":` : part.replace(/\n/g, "\\n"))), null);
      return [args ? { tool: called, ...args } : { error: `The call of ${called} could not be read. Write it as an action block with valid JSON.` }];
    }
    const written = json((inner || "").trim(), null);
    if (written?.name) return [{ tool: written.name, ...(typeof written.arguments === "string" ? json(written.arguments, {}) : written.arguments) }];
    return [...whole.matchAll(/<function=([\w-]+)>([\s\S]*?)(?:<\/function>|$)/g)].map(([, tool, body]) => ({ tool,
      ...Object.fromEntries([...body.matchAll(/<parameter=([\w-]+)>\n?([\s\S]*?)\n?<\/parameter>/g)].map(([, name, value]) => [name, json(value.trim(), value.trim())])) }));
  });
}

/** The actions of a reply, in order: [{ tool, ... }], or [{ error }] when the JSON cannot be read. */
export function readActions(text) {
  // a small model often leaves the fence out and writes the action as a bare line
  const block = /```(?:action|json|tool)?[ \t]*\n\s*(\{[\s\S]*?\})\s*(?:```|$)/.exec(text) || /^\s*(\{\s*"tool"\s*:[\s\S]*\})\s*$/m.exec(text);
  if (!block || !/"tool"\s*:/.test(block[1])) return ownCalls(text);
  // raw line breaks inside a string are the usual slip
  const repaired = block[1].replace(/"(?:[^"\\]|\\[\s\S])*"/g, (part) => part.replace(/\n/g, "\\n").replace(/\t/g, "\\t"));
  // several objects one after another, with or without a comma between them
  try { return JSON.parse(`[${repaired.replace(/\}\s*,?\s*(?=\{\s*"tool")/g, "},")}]`); } catch (error) { return [{ error: `The action was not valid JSON (${error.message}). Write it again.` }]; }
}

// only these words ask for a file of its own; "a new workflow", "a new profile" or "a new director" is a new save in the open one
const OWN_FILE = /\b(separate|another|different|second|extra)\s+(\w+\s+){0,2}(workflow|tab)\b|\bworkflow file\b|\b(new|own) (file|tab)\b|\b(copy|duplicate)\b[^.!?\n]{0,30}\bworkflow\b/i;
/** Whether a template makes what the open workflow makes already. */
function sameKind(file) {
  const [, name = ""] = file.toLowerCase().split("_");
  if (name === "h3") return Boolean(director()) || family() === "minimax_h3";
  return !director() && family() !== "minimax_h3" && Boolean(name) && family().startsWith(name) && usesReferences() === /edit/i.test(file);
}

// ---- what the guided work reads and does: code makes every change, the model only decides

/** The open workflow in the few lines a plan is made from. */
export function planState() {
  const brief = director()?.brief(), node = usesReferences() || brief ? holders("items")[0] : null, items = node ? pictures(node) : [], jobs = holders("edit_mode")[0];
  const words = holders("text")[0], lines = [kindOf(), works()?.name() ? `Open ${works().kind}: "${works().name()}".` : ""];
  if (brief) lines.push(`Director mode: ${brief.mode}${brief.edit ? ` (${brief.edit})` : ""}; ${share(brief.seconds, brief.count)}.`, `Video idea now: ${JSON.stringify((brief.script || "").slice(0, 700))}`, `Negative now: ${JSON.stringify(brief.negative)}`,
    ...(brief.slots.length ? [`Slots of this mode: ${brief.slots.map((slot) => `${slot.role} (${slot.label.toLowerCase()}, ${slot.filled ? "set" : "empty"})`).join(", ")}.`] : []));
  else if (words) lines.push(`Prompt now (${USED[promptKind().source] ? promptKind().source : "text"}): ${JSON.stringify(String(widget(words, "text").value || "").slice(0, 700))}`, `Negative now: ${JSON.stringify(widget(words, "negative")?.value || "")}`);
  if (jobs && widget(holders("edit_model")[0], "edit_model")?.value !== false) lines.push(`Edit job now: ${widget(jobs, "edit_mode").value}.`);
  if (node) lines.push(items.length ? "References now:" : "References now: none.", ...items.map((item, index) => `${index + 1}. ${item.kind}${item.role ? ` in the slot ${item.role}` : ""}, ${item.enabled === false ? "switched OFF" : "on"}, name ${JSON.stringify(item.name || "")}, file ${JSON.stringify(item.file)}, description ${JSON.stringify(item.description || "")}`));
  return lines.filter(Boolean).join("\n");
}
/** What a plan may choose from in the open workflow. */
export function planChoices() {
  const jobs = holders("edit_mode")[0], on = jobs && widget(holders("edit_model")[0], "edit_model")?.value !== false;
  return { director: Boolean(director()), references: usesReferences() || Boolean(director()), jobs: on ? (choicesOf(widget(jobs, "edit_mode")) || []).filter((job) => job !== "off") : [], works: Boolean(works()),
    slots: (director()?.brief().slots || []).map((slot) => slot.role), count: holders("items")[0] ? pictures(holders("items")[0]).length : 0, job: on ? widget(jobs, "edit_mode").value : "",
    states: holders("items")[0] ? pictures(holders("items")[0]).map((item) => ({ on: item.enabled !== false, image: item.kind === "image", plain: !item.role })) : [] };
}
/** The pictures of the input folder that fit the words, the best first, each with what is noted of it; `sure` when one alone carries a word as its tag. */
export async function candidates(search, most = 6) {
  const found = await findFiles("input", search, "image"), named = aloneTagged(found, search).map(([, tagged]) => tagged[0]), all = [...new Set([...named, ...found])];
  const close = all.filter((file) => file.score >= all[0].score - 0.5);
  return { all: all.slice(0, most).map((file) => ({ path: file.path, notes: noted(file), lacks: file.lacks || [] })), total: all.length, sure: all.length === 1 || named.length > 0 || close.length === 1, untagged: all.length ? 0 : (await untagged()).length };
}
export const sheetOf = (paths, side = 300) => sheet(paths.map((path) => ({ path })), "input", side);
export const pictureOf = (file) => shrunk(urlOf(file));
/** The references that are switched on, as pictures the model can be shown: [{ number, file, name, description }]. */
export const referencesOn = () => (holders("items")[0] && (usesReferences() || director()) ? pictures(holders("items")[0]) : []).map((item, index) => ({ ...item, number: index + 1 })).filter((item) => item.kind === "image" && item.enabled !== false);
/** Writes the words the picture or video is made from, and the negative, wherever the open workflow keeps them. */
export async function writeWords(changes, { text, negative }, request) {
  if (director()) return TOOLS.set_video.run(changes, { ...(text !== undefined ? { idea: text } : {}), ...(negative !== undefined ? { negative } : {}) }, `${request}\n${text || ""}`);
  const node = holders("text")[0];
  if (!node) throw new Error("This workflow has no prompt node.");
  if (text !== undefined) changes.set(node, "text", String(text));
  if (negative !== undefined && widget(node, "negative")) changes.set(node, "negative", String(negative));
  changes.redraw(node);
  return { text: "The prompt is set." };
}
export const wordsNow = () => (director() ? { text: director().brief().script || "", negative: director().brief().negative || "" } : { text: String(widget(holders("text")[0], "text")?.value || ""), negative: String(widget(holders("text")[0], "negative")?.value || "") });
export const familyNow = () => family();

export async function perform(action, changes, request) {
  if (action.error) return { text: action.error, failed: true };
  const tool = Object.fromEntries(available())[action.tool];
  if (!tool) return { text: `There is no action "${action.tool}". Actions: ${available().map(([name]) => name).join(", ")}.`, failed: true };
  const graph = app.graph;
  graph?.beforeChange?.();
  try {
    return await tool.run(changes, action, request);
  } catch (error) {
    return { text: error.message, failed: true };
  } finally {
    graph?.afterChange?.();
  }
}

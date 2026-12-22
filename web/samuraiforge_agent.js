import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { viewUrl } from "./samuraiforge_refs.js";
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
  const brief = director()?.brief();
  if (brief) return `This is the Samurai Forge video workflow (MiniMax H3 Director). ${VIDEO_MODES[brief.mode] ? `Mode: ${VIDEO_MODES[brief.mode]}.` : "No mode is picked in it yet."}${brief.mode === "t2v" ? " It has no references and needs none." : ""}`;
  const thing = family() === "minimax_h3" ? "video" : "picture", model = family() ? ` (${family()})` : "";
  return usesReferences() ? `This is a Samurai Forge ${thing} workflow that works from references${model}.` : `This is a Samurai Forge text-to-${thing} workflow${model}: the ${thing} is made from the words alone. It has no references and needs none.`;
}
const clipCount = (seconds, slice) => Math.max(1, Math.ceil(seconds / slice - 0.01));
const share = (seconds, clips) => `${seconds} s in ${clips} clip${clips > 1 ? "s" : ""} of ${+(seconds / clips).toFixed(2)} s`;
// a short video gets a full paragraph per clip; a long one has to fit the model's answer
const clipWords = (clips) => clips <= 2 ? [260, 350] : clips <= 5 ? [150, 220] : [80, 120];
function fullIdea(seconds, clips) {
  const span = seconds / clips;
  const [low, high] = clipWords(clips);
  const labels = Array.from({ length: clips }, (_, index) => `Clip ${index + 1} (${+(index * span).toFixed(1)}-${+((index + 1) * span).toFixed(1)} s):`);
  return `A video idea you write for ${seconds} s is cut into ${clips} ${clips > 1 ? "clips" : "clip"}. Write it clip by clip, ${low} to ${high} words for each, starting with its label: ${labels.join(" ")} For each clip say who is there (looks and clothes, in the same words every time), where each one is and how they stand or sit, then what happens moment by moment from the first second to the last: hands, faces, where they look, what moves in the background. Then the place and its materials, the light, how the camera frames it and moves, and what is said (in quotes) and heard. Concrete things the eye and ear notice, no mood words to fill it up. Keep everything the user asked for; never shorten their idea.`;
}

const loraNotes = new Map();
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
  const names = [...new Set(lorasNow().map((row) => row.name))].filter((name) => !loraNotes.has(name));
  if (!names.length) return;
  try {
    const reply = await api.fetchApi("/samuraiforge/v2/lora-notes", { method: "POST", body: JSON.stringify({ names }) });
    if (reply.ok) for (const [name, words] of Object.entries((await reply.json()).notes)) loraNotes.set(name, words);
  } catch { /* the names alone still say a lot */ }
}

/** The open workflow as text: every field the chat may set, the references, the LoRAs and the parts of a long video. */
export function snapshot() {
  const lines = [kindOf(), ...[...setupOf(), ...(director()?.brief().setup || [])].map((line) => `- ${line}`), "", "Fields of the nodes:"];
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
  constructor() { this.before = new Map(); }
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
  undo() {
    const touched = new Set();
    for (const { node, name, value } of this.before.values()) {
      const target = widget(node, name);
      if (!target) continue;
      target.value = value;
      target.callback?.(value);
      target.value = value;
      touched.add(node);
    }
    for (const node of touched) this.redraw(node);
    this.before.clear();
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
    const number = Number(value);
    if (!Number.isFinite(number)) throw new Error(`${target.name} takes a number.`);
    return Math.min(target.options?.max ?? Infinity, Math.max(target.options?.min ?? -Infinity, number));
  }
  return String(value);
}

function reference(number, items) {
  const index = Number(number) - 1;
  if (!items[index]) throw new Error(`There is no reference ${number}; there are ${items.length}.`);
  return index;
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
const ASKS_FOR_MASK = /\b(mask|masks|masked|face|faces|hair|crop|cut ?out|keep|(her|his|their|same|old) (clothes|outfits?))\b/i;

function fillReference(changes, node, item, values) {
  for (const name of ["file", "name", "description"]) if (values[name] !== undefined) item[name] = String(values[name]);
  if (values.enabled !== undefined) item.enabled = values.enabled !== false;
  if (values.mask === undefined || item.kind !== "image") return;
  const asked = String(values.mask).trim().toLowerCase();
  const words = ["", "none", "no mask", "whole", "full"].includes(asked) ? "" : /^(the )?(whole|full|entire)[ -](person|body)$|^(body|man|woman)$/.test(asked) ? "person" : MASKS[asked] ?? String(values.mask).trim();
  Object.assign(item, { focus: words, focus_own: Boolean(words) && !Object.values(MASKS).includes(words), focus_background: "keep", ...(node.samuraiforgeDirector ? { focus_crop: Boolean(words) } : { focus_crop: false, mask_mode: words ? "mask only" : "no mask" }) });
  if (words && widget(node, "mask_mode")?.value === "no mask") changes.set(node, "mask_mode", "mask only");
}

async function checkFile(file) {
  const response = await fetch(viewUrl(file), { method: "GET" });
  response.body?.cancel?.();
  if (!response.ok) throw new Error(`There is no file "${file}" in the input folder. Use find_files.`);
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
export const onlyReads = (action) => ["prompt_rules", "look_at", "find_files", "field_options"].includes(action.tool);
export const writes = (action) => (action.tool === "set_video" && action.idea !== undefined) || (action.tool === "set_fields" && action.values?.text !== undefined) || (action.tool === "set_reference" && action.description !== undefined);
function mustHaveSeen(values) {
  const file = values.file;
  if (values.description && /\.(png|jpe?g|webp|bmp|gif)$/i.test(file) && !seen.has(file)) throw new Error(`Nothing changed: you have not seen this picture. Use look_at first (${JSON.stringify({ tool: "look_at", picture: file })}), then describe what it shows.`);
}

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
const asksForRun = (text) => /\b(run|queue|render|start|launch|try) (it|this|that|the|now|again|please)|\b(run|go|render)\b[.! ]*$|^(run|queue|render)\b|\b(and|then) (run|queue|render)\b|\bgenerate (it|this|that|now|again|the (picture|image|video))|\b(odpal|uruchom|puść|wygeneruj)/i.test(text || "");

const TOOLS = {
  set_fields: {
    use: '{"tool":"set_fields","node":"image_prompt","values":{"text":"..."}}', about: "change fields of one node, by the names in the workflow list",
    async run(changes, { node: label, values }, request) {
      const node = find(label);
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
    use: '{"tool":"set_shape","shape":"portrait","ratio":"4:3","megapixels":1}', about: 'the size of the picture: shape "portrait", "landscape" or "square", a ratio such as 4:3, 3:2 or 16:9, and megapixels; leave out what stays',
    run(changes, { shape, ratio, megapixels }) {
      const node = packNodes().find((entry) => /_FORMAT$/.test(entry.type));
      if (!node) throw new Error("This workflow sets its size in the Director, by the user.");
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
    use: '{"tool":"field_options","node":"image_format","field":"aspect"}', about: "what a field with fixed choices accepts; not needed for a text field, nor for one you leave as it is",
    run(changes, { node: label, field }) {
      const target = widget(find(label), field);
      if (!target || !editable(target)) throw new Error(`${label} has no field ${field}.`);
      const options = typeof target.options?.values === "function" ? target.options.values() : target.options?.values;
      const range = typeof target.value === "number" ? `number from ${target.options?.min} to ${target.options?.max}` : typeof target.value === "boolean" ? "true or false" : "text";
      return { text: `${field}: ${Array.isArray(options) ? options.slice(0, 120).join(" | ") : range}. ${target.tooltip || target.options?.tooltip || ""}` };
    },
  },
  set_reference: {
    use: '{"tool":"set_reference","number":1,"description":"...","mask":"person"}',
    about: 'change a reference: file, name, description (who or what the photo itself shows, never the new clothes), enabled, mask ("whole picture", "face and hair", "face", "person", or words for what to keep)',
    async run(changes, values, request) {
      const node = board(), items = pictures(node), index = reference(values.number, items);
      const kept = values.mask !== undefined && (items[index].focus || node.samuraiforgeDirector) && request !== undefined && !ASKS_FOR_MASK.test(request);
      if (kept) values = { ...values, mask: undefined };
      if (values.file) await checkFile(values.file);
      const file = values.file || items[index].file;
      if (values.description && items[index].kind === "image" && !seen.has(file)) {
        const picture = await shrunk(viewUrl(file));
        seen.add(file);
        return { text: `Not changed yet: you described reference ${values.number} without having seen it. Here it is. Set its description again, from what this picture shows.`, picture, file, failed: true };
      }
      fillReference(changes, node, items[index], values);
      changes.set(node, "items", JSON.stringify(items));
      changes.redraw(node);
      return { text: `Reference ${values.number} updated.${kept ? ` Its mask stays ${maskOf(node, items[index])}: that is right for this request. Go on.` : ""}` };
    },
  },
  add_reference: {
    use: '{"tool":"add_reference","file":"folder/photo.png","description":"...","mask":"whole picture"}', about: "add a picture, video or sound from the input folder as a reference",
    async run(changes, values) {
      const node = board(), items = pictures(node);
      if (!values.file) throw new Error("add_reference needs a file. Use find_files.");
      await checkFile(values.file);
      mustHaveSeen(values);
      const kind = /\.(mp4|webm|mov|mkv)$/i.test(values.file) ? "video" : /\.(wav|mp3|flac|ogg|m4a)$/i.test(values.file) ? "audio" : "image";
      const item = { kind, file: "", name: `${kind} ${items.filter((entry) => entry.kind === kind).length + 1}`, description: "", enabled: true };
      fillReference(changes, node, item, values);
      items.push(item);
      changes.set(node, "items", JSON.stringify(items));
      changes.redraw(node);
      return { text: `Added as reference ${items.length}.` };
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
    use: '{"tool":"find_files","search":"beach"}', about: "search the input folder by name, tag and description; an empty search lists the newest",
    async run(changes, { search = "", kind = "all" }) {
      const response = await api.fetchApi(`/samuraiforge/browser/list?root=input&q=${encodeURIComponent(search)}&kind=${encodeURIComponent(kind)}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      const files = (data.files || []).sort((a, b) => b.mtime - a.mtime).slice(0, 25);
      return { text: files.map((file) => `${file.path}${file.meta?.description ? `: ${file.meta.description.slice(0, 120)}` : ""}`).join("\n") || "Nothing found." };
    },
  },
  look_at: {
    use: '{"tool":"look_at","picture":1}', about: 'see a picture or video yourself: a reference number, a file from the input folder, "result" for the newest finished picture or video, or "writer" for the picture only the Prompt Writer gets. A video comes whole, or as four frames with their times',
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
        const shot = await stills(viewUrl(file));
        seen.add(file);
        return { text: `Video ${picture} (${shot.seconds.toFixed(1)} s) is attached; where you get four frames instead, they run left to right and top to bottom, each with its time.`, picture: shot.picture, video: file, file };
      }
      const shot = await shrunk(viewUrl(file));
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
      if (idea === undefined && seconds === undefined && clips === undefined && negative === undefined) throw new Error("set_video needs an idea, a negative, seconds or clips.");
      // a small model writes a few lines for a minute of video; it is sent back once, and the user's own words always go in
      const length = Number(seconds ?? now.seconds), cut = Number(clips) || clipCount(length, now.slice), words = String(idea ?? "").split(/\s+/).filter(Boolean).length;
      if (idea !== undefined && !now.edit && !changes.toldLength && words < cut * clipWords(cut)[0] * 0.7 && !String(request || "").includes(String(idea).trim())) {
        changes.toldLength = true;
        return { text: `Not set yet: ${words} words is too thin for ${length} s. ${fullIdea(length, cut)} Then set it with set_video again.`, failed: true };
      }
      // the panel keeps its state in this field, so it is what one click takes back
      for (const name of ["settings", "notes"]) {
        if (!changes.before.has(`${target.node.id}:${name}`)) changes.before.set(`${target.node.id}:${name}`, { node: target.node, name, value: widget(target.node, name).value });
      }
      target.setIdea({ script: idea, seconds, count: clips, negative });
      const brief = target.brief();
      const done = [...(idea !== undefined ? [`the video idea is set (${String(idea).split(/\s+/).length} words)`] : []),
        ...(negative !== undefined ? [`the negative is ${brief.negative ? JSON.stringify(brief.negative) : "empty"}`] : []),
        ...(seconds !== undefined || clips !== undefined || idea !== undefined ? [share(brief.seconds, brief.count)] : [])];
      return { text: done.join("; ").replace(/^./, (first) => first.toUpperCase()) + "." };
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

const available = (request) => Object.entries(TOOLS).filter(([name, tool]) => (name !== "run_workflow" || request === undefined || asksForRun(request)) && (!/_reference$/.test(name) || usesReferences()) && (!tool.needs || packNodes().some((node) => node.type === PREFIX + tool.needs)));

/** What the model is told: the guide's part on the nodes, the sections for the open kind of workflow, the actions, and the workflow itself. */
export function instructions(guide, request, askFirst) {
  const model = family(), edits = model !== "minimax_h3" && (widget(holders("edit_model")[0], "edit_model")?.value === true || usesReferences());
  const sections = ["work", "prompt", model, model === "minimax_h3" && director() ? `minimax_h3 ${director().brief().mode}` : "", ...(edits ? ["edit", `${model} edit`] : []), "result"].map((name) => guide[name]).filter(Boolean);
  return `${sections.join("\n\n")}

# Actions
To do something, write an action block and stop; the result comes back to you and you go on. Several actions may stand in one block, one per line:
\`\`\`action
{"tool":"set_fields","node":"image_prompt","values":{"text":"A red fox asleep in fresh snow, close-up, low winter sun."}}
\`\`\`
${available(request).map(([name, tool]) => `- ${name}: ${tool.about}. ${tool.use}`).join("\n")}
${asksForRun(request) ? "" : "Nothing is running. The user starts the run with the Run button when they are ready; do not say it was started or queued.\n"}An action is valid JSON; a line break inside a text is written \\n.

# The open workflow right now
${snapshot()}${askFirst ? `

# Ask first
The user wants to be asked before you change anything, so the only actions you may write in this answer are the ones that read: prompt_rules, look_at, find_files, field_options. When the message asks for something to be made or changed: say in two to four lines what you would set and write, then ask up to three short questions about what is unclear or could go two ways, each with your own suggestion, so that "yes" is enough of an answer. When nothing is unclear, ask only whether to go ahead. When the message is just a question or talk, answer it.` : ""}`;
}

// some models fall back to the call format they were trained on: <tool_call><function=look_at><parameter=picture>1</parameter></function></tool_call>, or JSON inside the same tag
const OWN_CALL = /<tool_call>([\s\S]*?)(?:<\/tool_call>|$)|<function=[\w-]+>[\s\S]*?(?:<\/function>|$)/g;
export const withoutCalls = (text) => text.replace(OWN_CALL, "").trim();
function ownCalls(text) {
  return [...text.matchAll(OWN_CALL)].flatMap(([whole, inner]) => {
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

export async function perform(action, changes, request) {
  if (action.error) return { text: action.error, failed: true };
  const tool = Object.fromEntries(available())[action.tool];
  if (!tool) return { text: `There is no action "${action.tool}". Actions: ${available().map(([name]) => name).join(", ")}.`, failed: true };
  app.graph?.beforeChange?.();
  try {
    return await tool.run(changes, action, request);
  } catch (error) {
    return { text: error.message, failed: true };
  } finally {
    app.graph?.afterChange?.();
  }
}

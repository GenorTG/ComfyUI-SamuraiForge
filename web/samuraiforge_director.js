// The Video Director: assets, a monitor, an inspector and a timeline for a long video, over the node's saved text widgets.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { keptSeconds, keptWords, openTrim } from "./samuraiforge_trim.js";
import { cropImage, openLibrary, openMediaLibrary, previewFocus, still as thumbnail, upload, viewUrl } from "./samuraiforge_refs.js";
import { openPeople, savePerson, savedPeople } from "./samuraiforge_people.js";
import { h3Size } from "./samuraiforge_format_v2.js";
import { upstreamNodes } from "./samuraiforge_v2_presets.js";
import { Stamps, stampNow, tellChat } from "./samuraiforge_works.js";
import { graphOf, inGraph, queuedFrom } from "./samuraiforge_runs.js";
import { BUTTON, C, DARK, FIELD as BASE, HINT, keepFocus, ON, PANEL, PICKED, pressable, PRIMARY } from "./samuraiforge_theme.js";
import { changedFrom, partOf, PROFILES_SHOWN, setPart } from "./samuraiforge_model_presets.js";
import { adopt, CHANGED, fetchProfiles, openProfiles } from "./samuraiforge_api_profiles.js";
import { ASSET, FPS, TRACK_OF, clock, element, layout, partAt, partMode, timeline } from "./samuraiforge_timeline.js";

const NODE = "SAMURAI_V2_H3_DIRECTOR";
const SAVE = "SAMURAI_V2_H3_PREVIEW_SAVE";
const SOURCE = {
  format: "SAMURAI_V2_H3_FORMAT", references: "SAMURAI_V2_H3_REFERENCES", sampling: "SAMURAI_V2_H3_SAMPLING_SETTINGS",
  upscale: "SAMURAI_V2_H3_UPSCALE_SETTINGS", continuity: "SAMURAI_V2_H3_CONTINUITY", run: "SAMURAI_V2_H3_SEQUENCE",
  parts: "SAMURAI_V2_H3_PARTS", writer: "SAMURAI_V2_H3_PROMPT_WRITER", notes: "SAMURAI_V2_H3_PROMPT",
  performance: "SAMURAI_V2_PERFORMANCE", speedup: "SAMURAI_V2_H3_SPEEDUP", preview: "SAMURAI_V2_PREVIEW_SETTINGS",
};
const STORED = ["parts_json", "story", "settings", "notes", "items", "sam3_checkpoint"];
// what a model profile sets, by the section that holds it
const PROFILED = {
  sampling: ["steps", "cfg", "sampler_name", "scheduler", "shift_video", "shift_audio", "refine_steps", "refine_cfg", "refine_sampler", "refine_scheduler", "start_sigma"],
  upscale: ["enabled", "audio_from"],
  speedup: ["sol_attention", "sol_when", "sol_tau", "sol_start_percent", "sol_end_percent", "sol_extra_tokens", "attention_backend"],
  performance: ["sparse_attention", "keep_percent", "vsa_start", "vsa_end"],
};
const fields = (section, ...names) => names.map((name) => [section, name]);
// the settings page, top to bottom. `from` names the node that holds a section instead when one sits before the Director;
// an optional section is applied only while its box is ticked; `more` fields show on request
const SECTIONS = [
  { group: "Video", title: "Size and length", sizes: true,
    fields: [...fields("format", "sizing", "aspect", "megapixels", "orientation", "width", "height", "divisible_by")] },
  { group: "Video", title: "Second pass", fields: fields("upscale", "enabled", "mode", "percent", "megapixels", "upscale_model", "audio_from") },
  { group: "Sampling", title: "First pass", fields: fields("sampling", "steps", "cfg", "sampler_name", "scheduler", "shift_video", "shift_audio") },
  { group: "Sampling", title: "Second pass sampling", fields: fields("sampling", "refine_steps", "refine_cfg", "refine_sampler", "refine_scheduler", "start_sigma") },
  { group: "Sampling", title: "Skip layer guidance", fields: fields("performance", "use_slg", "slg_layers", "slg_start", "slg_end") },
  { group: "Speed and memory", title: "Sparse attention: skips work, the result differs", sparse: true,
    fields: fields("speedup", "sol_attention", "sol_when", "sol_tau", "sol_start_percent", "sol_end_percent", "sol_extra_tokens").concat(fields("performance", "sparse_attention", "keep_percent", "vsa_start", "vsa_end", "vsa_min_tokens", "vsa_dense_blocks", "vsa_conditioning")) },
  { group: "Speed and memory", title: "Attention backend", fields: [...fields("speedup", "attention_backend"), ...fields("performance", "attention")] },
  { group: "Speed and memory", title: "Memory", fields: [...fields("performance", "ffn_chunks"), ...fields("speedup", "keep_models_for_first_pass")] },
  { group: "Joining parts", title: "How one part runs into the next", fields: fields("continuity", "mode", "carried_frames", "carry", "transition", "overlap_frames", "match_levels", "anchor_color", "memory_frames") },
  { group: "Prompt writer", title: "Writing",
    fields: fields("writer", "writer_preset", "creativity", "max_tokens", "style_prefix", "length_words", "auto_loras", "plan_steps", "thinking", "thinking_tokens", "checks", "retries") },
  { group: "Prompt writer", title: "Writer model", fields: fields("writer", "writer_llm", "llm_quantization", "llm_context_size", "llm_local_path", "llm_mmproj_path") },
  { group: "Prompt writer", title: "Writer on an API", fields: fields("writer", "llm_backend", "api_profile", "api_model_custom", "api_reasoning", "api_step_reasoning", "api_fallback"), apiProfiles: true },
  { group: "Run and preview", title: "Run", fields: [...fields("parts", "seed_policy"), ...fields("run", "max_parts", "prompts_only", "first_pass_files")] },
  { group: "Run and preview", title: "Live preview", fields: fields("preview", "enabled", "override_default_preview", "tiny_vae", "max_resolution", "preview_frames", "preview_fps", "preview_quality") },
];
// the two sparse methods share one choice: only one of them can run
const SPARSE = { off: "Off (dense)", sol: "Sol attention (any model)", vsa: "Video sparse attention (VSA-trained models only)" };
// video: the pass pair is chosen separately from the shape. The second pass is always twice the first, the step the latent
// upscale models are made for; "single pass" renders straight at its megapixels, "custom" takes both areas by hand
const PASSPAIRS = [0.3, 0.4, 0.5, 0.6, 0.75, 1, 1.25, 1.5].map((first) => [`${first} -> ${first * 2} MP`, `${first} → ${first * 2} MP`]);
const PASSES = [...PASSPAIRS, ["single pass only", "Single pass (no upscale)"], ["custom", "Custom: both by hand"]];
const MATCH = "match input";
const RATIOS = ["16:9", "3:2", "7:5", "4:3", "1:1"];
// numbers only some of which mean something, offered as a list
const CHOICES = {
  "continuity.carried_frames": [1, 5, 22, 39, 56, 73, 90, 107, 124].map((count) => [count, count === 1 ? "1 (last frame only)" : `${count} (${(count / FPS).toFixed(1)} s)`]),
  "continuity.memory_frames": [[0, "off"], [1, "first frame"], [2, "first and last"], [3, "first, middle and last"]],
};
// where the Director starts out differently from the node a setting comes from
// 5 replayed frames joined a sprint as smoothly as 22 and the part sampled about a fifth faster
const OWN_DEFAULTS = { "continuity.memory_frames": 3, "continuity.carried_frames": 5 };
const LABELS = {
  "format.divisible_by": "divisible by", "writer.writer_llm": "writer model", "writer.llm_quantization": "quantization",
  "writer.llm_context_size": "context size", "writer.llm_local_path": "model path", "writer.llm_mmproj_path": "vision file", "upscale.enabled": "second pass",
  "upscale.megapixels": "second pass MP", "upscale.audio_from": "soundtrack from", "upscale.mode": "size second pass by", "continuity.mode": "next part starts from", "notes.negative_goes_to": "negative goes to",
  "writer.writer_preset": "template", "writer.auto_loras": "auto LoRAs", "writer.plan_steps": "agentic writing (in steps)", "writer.length_words": "longest (words)", "writer.api_reasoning": "reasoning", "writer.api_step_reasoning": "reasoning for steps",
  "continuity.carried_frames": "replayed frames", "continuity.carry": "replayed frames go in as", "continuity.memory_frames": "also remember", "performance.use_slg": "skip layer guidance",
  "run.max_parts": "parts per run (0 = all)", "run.first_pass_files": "save first passes mid-run", "speedup.sol_attention": "sol attention",
  "speedup.sol_when": "on which pass", "speedup.sol_tau": "sparseness (higher is faster)", "speedup.sol_start_percent": "starts at", "speedup.sol_end_percent": "ends at", "speedup.sol_extra_tokens": "extra tokens kept",
  "performance.sparse_attention": "video sparse attention", "performance.keep_percent": "tiles kept (%)",
  "performance.vsa_start": "starts at", "performance.vsa_end": "ends at", "performance.vsa_min_tokens": "dense below (tokens)", "performance.vsa_dense_blocks": "dense blocks", "performance.vsa_conditioning": "text, audio and references", "speedup.attention_backend": "backend", "performance.attention": "backend when loaded",
  "performance.ffn_chunks": "feed-forward chunks", "speedup.keep_models_for_first_pass": "keep model for preview", "preview.enabled": "live preview",
  "writer.llm_backend": "use API writer (off = local model)", "writer.api_profile": "API profile", "writer.api_model_custom": "other model (empty: the profile's)",
  "parts.seed_policy": "seed per part", "run.prompts_only": "write the prompts only, no video",
};
// the picture or video a mode takes its shape from: an edit always does, a given frame unless a ratio was picked over it
const FRAME_SHAPE = { i2v: "the first frame", fl2v: "the first frame", l2v: "the last frame" };
const shapeSource = (get) => (get("scene", "mode") === "edit" ? "the video to edit" : (get("references", "frame_fit") === "match first frame" && FRAME_SHAPE[get("scene", "mode")]) || "");
// settings that mean nothing with the others as they are
const SHOWN = {
  ...Object.fromEntries(["slg_layers", "slg_start", "slg_end"].map((name) => [`performance.${name}`, (get) => get("performance", "use_slg")])),
  ...Object.fromEntries(["keep_percent", "vsa_start", "vsa_end", "vsa_min_tokens", "vsa_dense_blocks", "vsa_conditioning"].map((name) => [`performance.${name}`, (get) => get("performance", "sparse_attention")])),
  // the loaded backend only counts while Speedup does not put its own over it
  "performance.attention": (get) => get("speedup", "attention_backend") === "as loaded",
  ...Object.fromEntries(["sol_when", "sol_tau", "sol_start_percent", "sol_end_percent", "sol_extra_tokens"].map((name) => [`speedup.${name}`, (get) => get("speedup", "sol_attention")])),
  ...Object.fromEntries(["refine_steps", "refine_cfg", "refine_sampler", "refine_scheduler", "start_sigma"].map((name) => [`sampling.${name}`, (get) => get("upscale", "enabled")])),
  "writer.thinking_tokens": (get) => Boolean(get("writer", "thinking")), "writer.llm_quantization": (get) => String(get("writer", "writer_llm") || "").startsWith("[safetensors]"),
  ...Object.fromEntries(["api_profile", "api_model_custom", "api_reasoning", "api_step_reasoning", "api_fallback"].map((name) => [`writer.${name}`, (get) => Boolean(get("writer", "llm_backend"))])),
  "format.aspect": (get) => !shapeSource(get),
  "format.orientation": (get) => !shapeSource(get) && get("format", "aspect") !== "custom" && (!RATIOS.includes(get("format", "aspect")) || !["landscape", "portrait"].includes(get("format", "orientation"))), // the pass list above sets the sizing and the areas
  "format.megapixels": () => false, "format.sizing": () => false,
  "format.width": (get) => !shapeSource(get) && get("format", "aspect") === "custom", "format.height": (get) => !shapeSource(get) && get("format", "aspect") === "custom",
  "upscale.upscale_model": (get) => get("upscale", "enabled"), "upscale.audio_from": (get) => get("upscale", "enabled"), "upscale.mode": (get) => get("upscale", "enabled"),
  "upscale.percent": (get) => get("upscale", "enabled") && get("upscale", "mode") !== "megapixels",
  "upscale.megapixels": (get) => get("upscale", "enabled") && get("upscale", "mode") === "megapixels",
  ...Object.fromEntries(["carried_frames", "memory_frames", "transition", "overlap_frames", "match_levels", "anchor_color"].map((name) => [`continuity.${name}`, (get) => get("continuity", "mode") !== "independent"])),
};
const KINDS = { image: ["Picture", "image/*"], video: ["Video", "video/*"], audio: ["Voice", "audio/*"] };
const USED = "#5fd38a";
const FIELD = `${BASE};width:100%`;
const BAR = "display:flex;gap:10px;align-items:center;flex-wrap:wrap;flex:none;padding:4px 6px;border:1px solid var(--border-color,#555);border-radius:5px;background:rgba(0,0,0,.15)";
// what a scene makes, and the inputs each one reads; the Director shows only those
const MODES = [
  ["t2v", "Text to video", "Only words: the writer plans the parts from your prompt."],
  ["i2v", "Image to video", "The video starts on a picture of yours."],
  ["fl2v", "First and last frame", "The video starts on one picture and ends on another."],
  ["l2v", "Last frame", "The video ends on a picture of yours."],
  ["continue", "Continue a video", "The video goes on from the end of a video you have."],
  ["edit", "Edit a video", "Change a video you have: swap its character or head, apply any change you describe, or restyle it. Each kind puts its own LoRA on."],
  ["ref2v", "References", "People, places, voices and clips as references: up to 9 pictures, 3 videos and 3 sounds."],
];
// what a reference picture is cut to before the model sees it: a loose box around what SAM3 finds
const CROPS = [["", "Whole picture", "The picture as it is"], ["person", "Whole person", "Cut to the person from head to toe, with a margin: the rest of the picture is left out"],
  ["face, hair, neck", "Head and hair", "Cut to the head, hair and neck, with a margin"]];
const cropOf = (item) => (item.focus && (item.focus_crop || (item.focus_background || "keep") !== "keep") ? item.focus : "");
const SLOTS = {
  i2v: [["first", "image", "First frame"]], fl2v: [["first", "image", "First frame"], ["last", "image", "Last frame"]], l2v: [["last", "image", "Last frame"]],
  continue: [["continue", "video", "Video to continue"]], edit: [["source", "video", "Video to edit"], ["identity", "image", "Picture"]],
};
// the most references MiniMax H3 takes at once
const LIMITS = { image: 9, video: 3, audio: 3 };
const modeName = (key) => MODES.find(([id]) => id === key)?.[1] || "no mode";
const GRID = "display:grid;grid-template-columns:118px minmax(0,1fr);gap:5px 8px;align-items:center";

// the fields of every settings section, served by the Director (most of their nodes are not on the node list)
const definitions = {};
const directors = new Set();
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const newId = () => Math.random().toString(36).slice(2, 10);

function button(label, title, action, style = BUTTON) {
  const result = element("button", style, { type: "button", textContent: label, title });
  result.addEventListener("click", action);
  return result;
}

// type, choices and default of a setting, read from the node that owns it
function spec(section, name) {
  const input = definitions[section];
  const entry = input?.required?.[name] ?? input?.optional?.[name];
  if (!entry) return null;
  const [type, settings = {}] = entry;
  const options = Array.isArray(type) ? type : type === "COMBO" ? settings.options : null;
  return { type, options, settings, value: settings.default ?? options?.[0] ?? (type === "BOOLEAN" ? false : ""), tip: settings.tooltip };
}

// how long a video or voice file is, asked once per file
function measure(item, durations, done) {
  if (item.kind === "image" || item.file in durations) return;
  durations[item.file] = 0;
  const media = document.createElement(item.kind === "video" ? "video" : "audio");
  media.preload = "metadata";
  media.addEventListener("loadedmetadata", () => { durations[item.file] = media.duration; done(item); });
  media.src = viewUrl(item.file);
}

function director(node) {
  const text = (name) => widget(node, name).value || "";
  const json = (name, empty = {}) => { try { return JSON.parse(text(name) || "null") ?? empty; } catch { return empty; } };
  const put = (name, value) => {
    node.graph?.beforeChange();
    widget(node, name).value = value;
    node.graph?.afterChange();
    node.setDirtyCanvas?.(true, true);
  };
  const section = (key) => (key === "notes" ? json("notes") : json("settings")[key] || {});
  const get = (key, name) => section(key)[name] ?? OWN_DEFAULTS[`${key}.${name}`] ?? spec(key, name)?.value;
  // a node of its own before the Director holds a section's settings in its place
  const upstream = (key) => upstreamNodes(node).find((entry) => entry.comfyClass === SOURCE[key] && entry.mode !== 2 && entry.mode !== 4);
  function set(key, name, value) {
    if (key === "notes") return put("notes", JSON.stringify({ ...json("notes"), [name]: value }));
    const settings = json("settings");
    settings[key] = { ...settings[key], [name]: value };
    put("settings", JSON.stringify(settings));
  }

  const shapeFrom = () => shapeSource(get);

  const onePass = () => get("format", "sizing") === "presets" && get("format", "preset") === "single pass only";
  // the size the second pass ends at, in megapixels
  function finalArea() {
    const first = get("format", "megapixels"), pair = get("format", "sizing") === "presets" && PASSPAIRS.find(([name]) => name === get("format", "preset"));
    if (pair) return parseFloat(pair[0].split("->")[1]);
    const how = get("upscale", "mode"), share = get("upscale", "percent") / 100;
    return how === "megapixels" ? get("upscale", "megapixels") : how === "percent simplified" ? first * share : how === "percent per side" ? first * share * share : first * 2;
  }
  /** Switches the second pass. One pass renders straight at the size the second one would have ended at; back on takes the pair that ends there. */
  function secondPass(on) {
    if (!on && !onePass()) {
      const area = Math.round(finalArea() * 100) / 100;
      set("format", "sizing", "presets");
      set("format", "preset", "single pass only");
      set("format", "megapixels", area);
    } else if (on && onePass()) {
      const area = get("format", "megapixels"), off = ([name]) => Math.abs(parseFloat(name.split("->")[1]) - area);
      set("format", "preset", PASSPAIRS.reduce((best, pair) => (off(pair) < off(best) ? pair : best))[0]);
      set("upscale", "mode", "format preset");
    }
    set("upscale", "enabled", on);
  }

  // which row of the pass list the saved settings stand for
  const passPicked = () => (get("format", "sizing") === "presets" && PASSES.some(([key]) => key === get("format", "preset")) ? get("format", "preset") : "custom");
  function setPasses(name) {
    if (name === "single pass only") return secondPass(false);
    set("format", "sizing", name === "custom" ? "megapixels" : "presets");
    if (name !== "custom") set("format", "preset", name);
    set("upscale", "enabled", true);
    set("upscale", "mode", name === "custom" ? "megapixels" : "format preset");
  }
  function setAspect(aspect) {
    const match = aspect === MATCH;
    if (!match) set("format", "aspect", aspect);
    if (FRAME_SHAPE[mode()]) set("references", "frame_fit", match ? "match first frame" : "crop to workflow aspect");
  }

  // the settings as the run will use them, for the chat: the shape and both sizes first, then each section's fields that count
  function setup() {
    const pair = get("format", "sizing") === "presets" && PASSPAIRS.find(([name]) => name === get("format", "preset")), first = pair ? parseFloat(pair[0]) : get("format", "megapixels");
    const at = (area) => {
      const values = ["width", "height", "aspect", "orientation", "divisible_by"].map((name) => ({ name, value: get("format", name) }));
      return h3Size({ widgets: [...values, { name: "megapixels", value: area }], inputs: [] }).split("\n")[0].replace("Generates ", "");
    };
    const aspect = get("format", "aspect"), custom = aspect === "custom", two = get("upscale", "enabled") && !onePass();
    const follows = shapeFrom();
    const shape = follows ? `the shape of ${follows}` : custom ? "a shape set by hand" : aspect === "1:1" ? "1:1 square" : `${aspect} ${get("format", "orientation")}`;
    const size = (area) => follows ? `about ${+Number(area).toFixed(2)} MP` : at(area);
    const lines = upstream("format") ? ["Size: set in the Image & Image & Video Size node."] : [`Size: ${shape}; ${two ? `first pass ${size(first)}, second pass ends at about ${+finalArea().toFixed(2)} MP, the size of the finished video` : `one pass at ${size(first)}, the size of the finished video`}; rendered at ${FPS} frames a second.`];
    for (const part of SECTIONS) {
      if (part.sizes || part.title === "Live preview") continue;
      const shown = part.fields.filter(([key, name]) => !upstream(key) && !/_path$/.test(name) && (SHOWN[`${key}.${name}`]?.(get) ?? true) && !(name.startsWith("refine_") && !two) && !["", undefined, null].includes(get(key, name)));
      if (shown.length) lines.push(`${part.title}: ${shown.map(([key, name]) => `${LABELS[`${key}.${name}`] || name}=${get(key, name)}`).join(", ")}`);
    }
    lines.push(`Questions the run stops for: ask_plan=${auto().ask_plan ?? false}, ask_prompts=${auto().ask_prompts ?? false}, review (each finished clip)=${section("run").review ?? false}`);
    return lines;
  }

  // the settings view fills the node: no library, no monitor, no timeline while it is open
  const settingsFull = element("div", "display:none;flex:1;min-height:0;overflow:auto;padding:12px;gap:10px;flex-direction:column");
  const settingsNav = element("div", "display:flex;gap:4px;flex-wrap:wrap;flex:none");
  const settingsBody = element("div", "display:flex;flex-direction:column;gap:8px");
  const state = { selected: { type: "part", index: 0 }, playhead: 0, zoom: 0, tab: "inspect", view: "plan", centre: "write", result: null, prompts: [], durations: {}, playing: 0, live: [], runLog: [], previewPane: "plan", clip: null, plan: null };
  const auto = () => section("auto");
  const scene = () => section("scene");
  const mode = () => scene().mode || "";
  // one prompt for the whole video, planned into clips; an edited video takes the swap LoRA's own prompt instead
  // an edited video takes one prompt as written, never a plan
  const automatic = () => mode() !== "edit";
  const editKind = () => scene().swap || "character";
  const clipCount = (seconds, slice) => Math.max(1, Math.ceil(seconds / slice - 0.01));
  const wanted = () => {
    const seconds = Number(auto().seconds ?? 60), slice = Number(auto().slice ?? 8);
    return { script: (auto().script || "").trim(), seconds, slice, count: clipCount(seconds, slice) };
  };
  // a clip is 3 to 14 seconds long; the saved value is that length, so older workflows and the run read it as before
  const setLengths = (seconds, count) => {
    const total = Math.min(600, Math.max(4, seconds)), clips = Math.min(Math.max(1, Math.floor(total / 3)), Math.max(Math.ceil(total / 14 - 0.01), Math.round(count) || 1));
    set("auto", "seconds", total);
    set("auto", "slice", Math.round((total / clips) * 10000) / 10000);
  };
  const equalClips = ({ seconds, count }) => Array.from({ length: count }, () => ({ text: "", seconds: Math.round((seconds / count) * 100) / 100, source: "idea" }));
  const past = [], future = [];
  let typing = "";

  // ---- the saved timeline ----
  function read() {
    // every run plans anew from its seed: the timeline shows how the video is cut, with the words of the last run's plan while they still belong to the prompt
    const cuts = equalClips(wanted()), parts = automatic() && state.plan?.parts.length === cuts.length ? state.plan.parts : cuts;
    const assets = json("items", []);
    if (assets.some((item) => !item.id)) {
      for (const item of assets) item.id ||= newId();
      widget(node, "items").value = JSON.stringify(assets);
    }
    const clips = section("timeline").clips || [];
    const continuity = { mode: get("continuity", "mode") || "continue", carried_frames: Number(get("continuity", "carried_frames")) || 5 };
    const leading = clips.find((clip) => clip.use === "continue");
    const fallback = Number(get("format", "seconds")) || 5;
    const lead = leading ? Math.round(leading.length * FPS) : 0;
    return { parts, assets, clips, continuity, lead, fallback, spans: layout(parts, continuity, lead, fallback),
      selected: state.selected, playhead: state.playhead, zoom: state.zoom, durations: state.durations };
  }
  const snapshot = () => ({ story: text("story"), items: text("items"), clips: section("timeline").clips || [] });
  // `key` joins a run of keystrokes into one step back
  function remember(key = "") {
    if (key && key === typing) return;
    typing = key;
    past.push(snapshot());
    if (past.length > 100) past.shift();
    future.length = 0;
  }
  function restore(saved) {
    for (const name of ["story", "items"]) put(name, saved[name]);
    set("timeline", "clips", saved.clips);
  }
  function step(from, to) {
    if (!from.length) return;
    to.push(snapshot());
    restore(from.pop());
    typing = "";
    refresh();
  }
  function commit({ assets, clips }, key = "") {
    remember(key);
    if (assets) put("items", JSON.stringify(assets));
    if (clips) set("timeline", "clips", clips);
  }

  // ---- actions ----
  function select(selected) {
    state.selected = selected;
    state.tab = "inspect";
    typing = "";
    refresh();
  }
  function clipFor(item, at, model) {
    const track = TRACK_OF[item.kind], total = model.spans.reduce((sum, span) => sum + span.frames, 0) / FPS;
    const clip = { id: newId(), asset: item.id, track, start: Math.max(0, Math.min(total - 1 / FPS, at)) };
    if (track !== "picture") {
      const span = model.spans[partAt(model.spans, Math.round(clip.start * FPS))];
      const room = track === "video" ? (span.start + span.frames) / FPS - clip.start : total - clip.start;
      clip.length = Math.max(0.25, Math.min(state.durations[item.file] || room, room));
      clip.trim = 0;
      clip.use = "guide";
    }
    return clip;
  }
  function addAsset(kind, file, ref, at = null) {
    const model = read(), assets = model.assets;
    const used = assets.filter((item) => item.kind === kind && item.ref !== false && !item.role && item.enabled !== false).length;
    if (ref && used >= LIMITS[kind]) return say(`MiniMax H3 takes at most ${LIMITS[kind]} ${KINDS[kind][0].toLowerCase()} references at once.`);
    const count = assets.filter((item) => item.kind === kind).length + 1;
    const item = { id: newId(), kind, file, name: `${KINDS[kind][0].toLowerCase()} ${count}`, description: "", enabled: true, ref };
    assets.push(item);
    const clips = at === null ? undefined : [...model.clips, clipFor(item, at, model)];
    commit({ assets, clips });
    measure(item, state.durations, lengthKnown);
    select(clips ? { type: "clip", id: clips.at(-1).id } : { type: "asset", id: item.id });
  }
  /** Adds pictures to a person's set; without an id a new set is made of them. Returns the set's id. */
  function addPictures(files, id = null) {
    const { assets } = read();
    let item = assets.find((entry) => entry.id === id);
    if (!item) {
      if (assets.filter((entry) => entry.kind === "image" && entry.ref !== false && !entry.role && entry.enabled !== false).length >= LIMITS.image) return say(`MiniMax H3 takes at most ${LIMITS.image} pictures at once.`);
      item = { id: newId(), kind: "image", file: files[0], name: `person ${assets.filter((entry) => entry.pictures).length + 1}`, description: "", enabled: true, ref: true, pictures: [] };
      assets.push(item);
    }
    const held = new Set(item.pictures.map((entry) => entry.file));
    item.pictures.push(...[...new Set(files)].filter((file) => !held.has(file)).map((file) => ({ file, note: "", on: true })));
    item.file = (item.pictures[0] || item).file;
    commit({ assets });
    select({ type: "asset", id: item.id });
    refresh();
    return item.id;
  }
  /** Puts a saved person into the scene with every picture; one that is already here gets the saved pictures anew. */
  function usePerson(person) {
    const { assets } = read(), here = assets.find((entry) => entry.pictures && entry.saved === person.name);
    const pictures = person.pictures.map((entry) => ({ ...entry, on: here?.pictures.find((held) => held.file === entry.file)?.on ?? true }));
    if (here) Object.assign(here, { pictures, file: pictures[0].file });
    else {
      const id = addPictures(pictures.map((entry) => entry.file));
      if (!id) return;
      const model = read();
      Object.assign(model.assets.find((entry) => entry.id === id), { name: person.name, description: person.description, saved: person.name, pictures });
      commit({ assets: model.assets });
      return drawInspector(read());
    }
    commit({ assets });
    refresh();
    drawInspector(read());
  }
  function pickPictures(id = null) {
    let set = id;
    openLibrary("Click every picture of this person, or paste and drop them here. Close when done.",
      (name, status) => { set = addPictures([name], set) || set; status.textContent = `Added ${name.split("/").pop()}. Click more or Close.`; },
      async (files, status) => { set = addPictures(await uploaded(files), set) || set; status.textContent = `Added ${files.length}. Click more or Close.`; });
  }
  async function uploaded(files) {
    const names = [];
    for (const file of files) if (kindOf(file) === "image") names.push(await upload(file));
    return names.filter(Boolean);
  }
  // a clip put down before its file's length was known is cut to it once it is
  function lengthKnown(item) {
    const model = read();
    const clips = model.clips.map((clip) => (clip.asset === item.id && clip.length > state.durations[item.file] - (clip.trim || 0)
      ? { ...clip, length: Math.max(0.25, state.durations[item.file] - (clip.trim || 0)) } : clip));
    if (clips.some((clip, index) => clip !== model.clips[index])) set("timeline", "clips", clips);
    refresh();
  }
  const kindOf = (file) => (file.type.startsWith("video") ? "video" : file.type.startsWith("audio") ? "audio" : "image");
  async function addFiles(files, ref, at = null) {
    for (const file of files) addAsset(kindOf(file), await upload(file), ref, at);
  }
  function pick(kind, at) {
    const ref = at === null;
    const chosen = (name, status) => { addAsset(kind, name, ref, at); if (at !== null) close(); else status.textContent = `Added ${name.split("/").pop()}.`; };
    const close = kind === "image"
      ? openLibrary("Click a picture, or paste one with Ctrl+V.", chosen, async ([file]) => { close(); await addFiles([file], ref, at); })
      : openMediaLibrary(kind, "Click a file to add it.", chosen);
  }
  /** Puts another file of the same kind into an asset: its name, description, place in the list, role and clips stay. */
  function replaceAsset(id) {
    const { kind } = read().assets.find((entry) => entry.id === id);
    const take = (file) => {
      const model = read(), item = model.assets.find((entry) => entry.id === id);
      if (!item || item.file === file) return;
      item.file = file;
      // in a person's set the new file takes the place of the first picture
      if (item.pictures) item.pictures = [{ file, note: "", on: true }, ...item.pictures.slice(1)];
      // the uncropped original and the kept stretches belonged to the file that leaves
      delete item.original;
      delete item.keep;
      commit({ assets: model.assets, clips: model.clips.map((clip) => (clip.asset === id ? { ...clip, trim: 0 } : clip)) });
      measure(item, state.durations, lengthKnown);
      refresh();
      drawInspector(read());
    };
    const close = kind === "image"
      ? openLibrary("Click the picture to use instead, or paste one with Ctrl+V.", (name) => { close(); take(name); }, async ([file]) => { close(); take(await upload(file)); })
      : openMediaLibrary(kind, "Click the file to use instead.", (name) => { close(); take(name); });
  }
  const actions = {
    select, pick,
    seek: (seconds) => { stop(); seek(seconds); },
    changeClip(id, changes) {
      commit({ clips: read().clips.map((clip) => (clip.id === id ? { ...clip, ...changes } : clip)) });
      select({ type: "clip", id });
    },
    place(id, at) {
      const model = read(), item = model.assets.find((entry) => entry.id === id);
      if (!item) return;
      const clip = clipFor(item, at, model);
      commit({ clips: [...model.clips, clip] });
      select({ type: "clip", id: clip.id });
    },
    drop: (files, at) => addFiles(files, false, at),
  };
  function remove() {
    const model = read(), selected = state.selected;
    if (!selected || selected.type === "part") return;
    if (selected.type === "clip") commit({ clips: model.clips.filter((clip) => clip.id !== selected.id) });
    if (selected.type === "asset") commit({ assets: model.assets.filter((item) => item.id !== selected.id), clips: model.clips.filter((clip) => clip.asset !== selected.id) });
    select(null);
  }
  function duplicate() {
    const model = read(), selected = state.selected;
    if (selected?.type === "clip") {
      const clip = model.clips.find((entry) => entry.id === selected.id);
      const copy = { ...clip, id: newId(), start: state.playhead, use: clip.use === "continue" ? "guide" : clip.use };
      commit({ clips: [...model.clips, copy] });
      select({ type: "clip", id: copy.id });
    }
  }

  // ---- layout of the panel ----
  const frame = element("div", "position:relative;width:100%;height:100%;min-width:0;overflow:hidden;contain:layout paint");
  const root = element("div", "position:absolute;inset:0;display:flex;flex-direction:column;gap:8px;font:12px sans-serif;border-radius:6px;padding:6px;box-sizing:border-box;" + DARK, { className: "samuraiforge-ui" });
  frame.append(root);
  // saved prompts: the local store shared with the other ComfyUI instance
  const storeSave = async () => {
    const stamp = new Date(), two = (value) => String(value).padStart(2, "0");
    const name = `prompt ${stamp.getFullYear()}-${two(stamp.getMonth() + 1)}-${two(stamp.getDate())} ${two(stamp.getHours())}${two(stamp.getMinutes())}${two(stamp.getSeconds())}.json`;
    const data = { script: auto().script || "", notes: section("notes") };
    try {
      await (await fetch(api.apiURL("/samuraiforge/prompts/save"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ kind: "prompts", name, data }) })).json();
      storeStatus.textContent = `Saved ${name}.`;
    } catch { storeStatus.textContent = "Saving failed."; }
  };
  const storeLoad = async (name) => {
    if (!name) return;
    try {
      const response = await api.fetchApi(`/samuraiforge/prompts/get?name=${encodeURIComponent(name)}`);
      const item = await response.json();
      if (!response.ok) throw new Error(item.error || response.status);
      state.plan = null;
      set("auto", "script", item.data.script || "");
      for (const [key, next] of Object.entries(item.data.notes || {})) set("notes", key, next);
      storeStatus.textContent = `Loaded ${name}.`;
      refresh();
    } catch (error) { storeStatus.textContent = String(error.message || error); }
  };
  const storeStatus = element("span", HINT);
  const storeRow = element("div", "display:flex;gap:6px;align-items:center;flex-wrap:wrap;flex:none");
  const storeMenu = () => {
    const select = element("select", FIELD + ";max-width:220px", {});
    select.append(new Option("load a saved prompt…", ""));
    select.addEventListener("focus", async () => {
      const current = select.value;
      const response = await api.fetchApi(`/samuraiforge/prompts/list`);
      const files = response.ok ? (await response.json()).files : [];
      select.replaceChildren(new Option("load a saved prompt…", ""), ...files.map((file) => new Option(file, file)));
      if (files.includes(current)) select.value = current;
    });
    select.addEventListener("change", () => { storeLoad(select.value); select.value = ""; });
    return select;
  };
  storeRow.append(button("Save prompt", "Store the video prompt and its sound directions in the local store", storeSave),
    storeMenu(), storeStatus);
  // holds the keyboard for the timeline: ComfyUI leaves keys alone while a text field has focus, so Ctrl+Z does not undo the graph too
  const keys = element("textarea", "position:absolute;left:0;top:0;width:1px;height:1px;opacity:0;pointer-events:none", { readOnly: true, tabIndex: -1 });
  root.append(keys);
  const keep = (target) => { for (const name of ["pointerdown", "wheel", "keydown", "contextmenu", "paste"]) target.addEventListener(name, (event) => event.stopPropagation()); };
  keep(frame);

  const toolbar = element("div", "display:flex;gap:5px;align-items:center;flex-wrap:wrap;flex:none");
  const message = element("span", "color:#ffcf70;margin-left:6px");
  let messageTimer = 0;
  function say(words) {
    message.textContent = words;
    clearTimeout(messageTimer);
    messageTimer = setTimeout(() => { message.textContent = ""; }, 5000);
  }
  const summary = element("span", "opacity:.85;margin-left:auto");
  const zoom = (factor) => { state.zoom = factor ? Math.max(8, Math.min(400, track.scale() * factor)) : 0; refresh(); };
  let overlay = null;
  const full = button("⛶ Full screen", "Open the Director over the whole window (Esc closes it)", () => {
    if (overlay) {
      document.removeEventListener("keydown", escape, true);
      frame.append(root);
      overlay.remove();
      overlay = null;
    } else {
      document.addEventListener("keydown", escape, true);
      overlay = element("div", `position:fixed;inset:0;z-index:9000;background:${C.surface};padding:6px;box-sizing:border-box`);
      const holder = element("div", "position:relative;width:100%;height:100%");
      holder.append(root);
      overlay.append(holder);
      keep(overlay);
      document.body.append(overlay);
    }
    full.textContent = overlay ? "Close full screen" : "⛶ Full screen";
    refresh();
    keys.focus({ preventScroll: true });
  }, PRIMARY);
  // Esc leaves a field first, then full screen; a window opened over the Director takes its own Esc
  function escape(event) {
    if (event.key !== "Escape" || [...document.body.children].some((item) => Number(item.style.zIndex) > 9000)) return;
    if (document.activeElement !== keys && document.activeElement.matches("input, textarea, select")) keys.focus({ preventScroll: true });
    else full.click();
  }
  const VIEWS = [["write", "Write", "The video prompt: every run plans it into clips from its seed", { view: "plan", centre: "write" }],
    ["watch", "Monitor", "The picture at the playhead and the last finished video", { view: "plan", centre: "watch" }],
    ["live", "Run", "The plan, and each part as soon as it is made. The sampling itself shows in the Result Preview node.", { view: "live", centre: "watch" }],
    ["settings", "Settings", "Size, sampling, second pass, joining parts, the prompt writer and the run", { view: "plan", centre: "settings" }]];
  const viewNow = () => (state.centre === "watch" && state.view === "live" ? "live" : state.centre);
  const viewTabs = VIEWS.map(([key, label, tip, shown]) => [key, button(label, tip, () => { stop(); Object.assign(state, shown); refresh(); })]);
  toolbar.append(...viewTabs.map(([, control]) => control), message, summary);
  // ---- scenes: each piece of work is a scene, saved under a name in models/SamuraiForge/scenes ----
  const sceneBar = element("div", "display:flex;gap:6px;align-items:center;flex-wrap:wrap;flex:none;padding:6px 8px;border-radius:8px;background:#1b2229;border:1px solid #2f3b46");
  const sceneSelect = element("select", FIELD + ";width:240px;font-weight:600");
  const sceneStatus = element("span", HINT);
  const autosave = element("input", "", { type: "checkbox", title: "Save the scene every time the workflow is queued" });
  const autosaveLabel = element("label", "display:flex;gap:4px;align-items:center;cursor:pointer;opacity:.85");
  autosaveLabel.append(autosave, "save on every run");
  autosave.addEventListener("change", () => set("scene", "autosave", autosave.checked));
  const modeButtons = MODES.map(([key, label, tip]) => [key, button(label, tip, () => {
    if (key === mode()) return;
    state.plan = null;
    set("scene", "mode", key);
    refresh();
  })]);
  const modeBar = element("div", "display:flex;gap:3px;flex-wrap:wrap;margin-left:auto");
  modeBar.append(...modeButtons.map(([, control]) => control));
  // one line for the new name of a copy and of the scene itself
  const nameRow = element("div", "display:none;gap:4px;align-items:center"), newName = element("input", FIELD + ";width:200px");
  let giveName = null;
  newName.addEventListener("keydown", (event) => {
    event.stopPropagation();
    if (event.key === "Enter") giveName?.();
    if (event.key === "Escape") nameRow.style.display = "none";
  });
  const nameDone = button("", "", () => giveName?.());
  nameRow.append(newName, nameDone, button("Cancel", "", () => { nameRow.style.display = "none"; }));
  sceneBar.append(element("b", "font-size:13px", { textContent: "Scene" }), sceneSelect,
    button("New", "Start a new scene: settings stay, prompt, inputs and timeline start empty", () => { state.starting = true; refresh(); }),
    button("Save", "Save this scene now", () => saveScene()),
    button("Save as", "Save what is on the node now as a new scene and go on with that one; this scene stays as it was last saved", () => askName("Name of the new scene", `${scene().name} copy`, "Save as new", saveSceneAs)),
    button("Rename", "Give this scene another name; its work, chat and saved takes stay with it", () => askName("New name", scene().name, "Rename scene", renameScene)),
    button("Delete", "Delete this scene's saved file", () => deleteScene()),
    nameRow, autosaveLabel, sceneStatus, modeBar);
  const modelWidget = () => widget(upstreamNodes(node).find((entry) => entry.comfyClass === "SAMURAI_V2_H3_MODEL") || {}, "model_name");
  // the LoRA Stack in front of the Director: which LoRAs are on, at what strength, belongs to the scene too
  const loraStack = () => upstreamNodes(node).find((entry) => entry.comfyClass === "SAMURAI_V2_LORA_STACK");
  const STACK = ["loras", "layer_controls", "seed", "skip_mismatched", "balance", "balance_floor"];
  const stackNow = (stack = loraStack()) => stack && Object.fromEntries(STACK.filter((name) => widget(stack, name)).map((name) => [name, widget(stack, name).value]));
  const widgetsNow = () => ({ ...Object.fromEntries([...STORED, "seed"].filter((name) => widget(node, name)).map((name) => [name, widget(node, name).value])), model: modelWidget()?.value, loras: stackNow() });
  /** Picks the model a scene was saved with. The value is set without the picker's callback, which would put the model's profile over the scene's own sampling. */
  function pickModel(name) {
    const picker = modelWidget();
    if (!name || !picker || (picker.value !== name && !picker.options.values.includes(name))) return false;
    picker.value = name;
    return true;
  }
  async function sceneList() {
    try {
      const reply = await api.fetchApi("/samuraiforge/scenes");
      return reply.ok ? (await reply.json()).scenes : [];
    } catch { return []; }
  }
  const stamps = new Stamps(node);
  let saving = Promise.resolve(), outdated = false;
  function saveScene(quiet = false, fresh = false) {
    const name = scene().name, body = { name, mode: mode(), widgets: widgetsNow(), new: fresh };
    if (!name) return Promise.resolve(false);
    saving = saving.catch(() => {}).then(async () => {
      const reply = await api.fetchApi("/samuraiforge/scenes", { method: "POST", body: JSON.stringify({ ...body, base: fresh ? undefined : stamps.get(name) }) });
      const answer = await reply.json().catch(() => ({}));
      outdated = Boolean(answer.newer || answer.gone);
      if (reply.ok) stamps.set(name, answer.saved);
      if (outdated) sayOutdated(name, answer);
      else sceneStatus.textContent = reply.ok ? `Saved ${new Date().toLocaleTimeString()}` : answer.error || "Saving the scene failed.";
      if (!quiet) listScenes();
      return reply.ok;
    });
    return saving;
  }
  function sayOutdated(name, { gone }) {
    sceneStatus.replaceChildren(element("b", `color:${C.warn}`, { textContent: `Not saved: "${name}" was ${gone ? "deleted or renamed" : "saved"} somewhere else. ` }),
      gone ? button("Save it again", "Saves what is here under the same name", () => { stamps.delete(name); saveScene(); })
        : button("Open the saved one", "Replaces what is here with the saved scene", () => openScene(name, false)),
      " ", button("Save mine as a copy", "Saves what is here under a name of its own and goes on with that one", saveCopy));
  }
  function saveCopy() {
    // saved takes belong to the original's run
    set("run", "run_name", "");
    return startScene(`${scene().name.slice(0, 60)} ${stampNow()}`, mode() || "t2v", true);
  }
  function askName(placeholder, suggested, label, done) {
    if (!scene().name) return say("Open or start a scene first.");
    nameRow.style.display = "flex";
    newName.placeholder = placeholder;
    newName.value = suggested;
    nameDone.textContent = label;
    giveName = done;
    newName.focus();
    newName.select();
  }
  /** The name typed in, as the server writes it into the file name, or nothing while it is empty or taken. */
  async function freeName(input = newName, tell = sceneStatus) {
    const name = input.value.replace(/[^\p{L}\p{N}_\- ]+/gu, "").trim().slice(0, 80).trim();
    const taken = name && (name === scene().name || (await sceneList()).some((entry) => entry.name === name));
    if (taken) tell.textContent = `"${name}" already exists. Pick another name.`;
    if (name && !taken) return name;
    input.focus();
    return "";
  }
  async function saveSceneAs() {
    const name = await freeName(), original = scene().name;
    if (!name) return;
    nameRow.style.display = "none";
    // saved takes belong to the original's run
    set("run", "run_name", "");
    if (await startScene(name, mode() || "t2v", true)) sceneStatus.textContent = `Saved as "${name}". "${original}" stays as it was last saved.`;
  }
  async function renameScene() {
    const old = scene().name;
    if (newName.value.trim() === old) { nameRow.style.display = "none"; return; }
    const name = await freeName();
    if (!name) return;
    const reply = await api.fetchApi("/samuraiforge/scenes/rename", { method: "POST", body: JSON.stringify({ name: old, to: name }) });
    // a scene whose file is gone has nothing to rename: it is saved under the new name below
    if (!reply.ok && reply.status !== 404) { sceneStatus.textContent = (await reply.json().catch(() => ({}))).error || "Renaming the scene failed."; return; }
    nameRow.style.display = "none";
    if (stamps.has(old)) stamps.set(name, stamps.get(old));
    stamps.delete(old);
    set("scene", "name", name);
    tellChat({ type: "renamed", from: `scenes/${old}` });
    if ((scene().autosave === false && reply.ok) || await saveScene(true)) sceneStatus.textContent = `"${old}" is now "${name}".`;
    refresh();
    listScenes();
  }
  async function openScene(name, leave = true) {
    const reply = await api.fetchApi(`/samuraiforge/scenes?name=${encodeURIComponent(name)}`);
    const data = await reply.json().catch(() => ({}));
    if (!reply.ok) return say(data.error || "The scene could not be read.");
    let kept = "";
    if (leave && scene().name && scene().autosave !== false) {
      try { kept = await keepScene(); } catch (error) { return say(error.message); }
    }
    stamps.set(data.name, data.saved);
    const { model, loras, ...saved } = data.widgets || {}, sampling = section("sampling"), picked = pickModel(model), stack = loraStack();
    for (const [name, value] of Object.entries(saved)) if (widget(node, name) && value !== null && value !== undefined) put(name, value);
    if (loras && stack) {
      for (const [name, value] of Object.entries(loras)) if (widget(stack, name) && value !== null && value !== undefined) widget(stack, name).value = value;
      stack.samuraiforgeV2Refresh?.();
      stack.setDirtyCanvas?.(true, true);
    }
    // sampling settings belong to a model: without the scene's own model, those of the model in use stay
    if (!picked) put("settings", JSON.stringify({ ...json("settings"), sampling }));
    dropSavedPlan();
    set("scene", "name", data.name);
    tellChat({ type: "open" });
    Object.assign(state, { starting: false, selected: { type: "part", index: 0 }, playhead: 0, result: null, prompts: [], plan: null });
    past.length = future.length = 0;
    sceneStatus.textContent = `Opened ${data.name}.${picked ? "" : model ? ` Its model ${model.split("/").pop()} is not here: the model and sampling in use stay.` : " It was saved without its model: the model and sampling in use stay."}${kept ? ` What was open is kept as "${kept}".` : ""}`;
    moveConnection();
    refresh();
  }
  const savedScene = async (name) => { const reply = await api.fetchApi(`/samuraiforge/scenes?name=${encodeURIComponent(name)}`); return reply.ok ? reply.json() : null; };
  const sameAs = (saved, now = widgetsNow()) => Boolean(saved) && ["settings", "items", "story", "notes"].every((field) => (saved.widgets[field] ?? "") === (now[field] ?? ""));
  /** Saves the open scene before another takes its place; one that is not saved by itself is kept under a name of its own, which is returned. */
  async function keepScene() {
    const { name, autosave: own } = scene(), now = widgetsNow();
    if (name && own !== false && await saveScene(true)) return "";
    if (!auto().script && !json("items", []).length) return "";
    if (name && sameAs(await savedScene(name), now)) return "";
    const kept = `${(name || "unsaved scene").slice(0, 60)} ${stampNow()}`;
    const reply = await api.fetchApi("/samuraiforge/scenes", { method: "POST", body: JSON.stringify({ name: kept, mode: mode(), widgets: now }) });
    if (!reply.ok) throw new Error("The open scene could not be saved, so it stays open.");
    return kept;
  }
  function startScene(name, chosen, keep) {
    const from = scene().name ? `scenes/${scene().name}` : "";
    if (keep) {
      set("scene", "name", name);
      set("scene", "mode", chosen);
    } else {
      // the settings (size, sampling, writer) carry over; the work itself starts empty
      const settings = json("settings");
      for (const key of ["auto", "timeline"]) delete settings[key];
      settings.scene = { name, mode: chosen, autosave: settings.scene?.autosave ?? true };
      put("settings", JSON.stringify(settings));
      put("story", "");
      put("items", "[]");
      put("notes", "{}");
      past.length = future.length = 0;
    }
    Object.assign(state, { starting: false, selected: { type: "part", index: 0 }, playhead: 0, result: null, prompts: [], plan: null });
    refresh();
    const saved = saveScene(false, true);
    tellChat(keep ? { type: "copy", from } : { type: "new" });
    return saved;
  }
  async function deleteScene() {
    const name = scene().name;
    if (!name || !confirm(`Delete the saved scene "${name}"? The Director keeps showing it until you start or open another.`)) return;
    await api.fetchApi(`/samuraiforge/scenes?name=${encodeURIComponent(name)}`, { method: "DELETE" });
    stamps.delete(name);
    set("scene", "name", "");
    tellChat({ type: "gone", from: `scenes/${name}` });
    refresh();
  }
  sceneSelect.addEventListener("change", () => { if (sceneSelect.value && sceneSelect.value !== scene().name) openScene(sceneSelect.value); });

  // the start screen: a scene needs a name and a mode before anything else
  const gate = element("div", "display:none;flex:1;min-height:0;overflow:auto;padding:24px;flex-direction:column;gap:14px;align-items:center");
  const gateName = element("input", FIELD + ";max-width:420px;font:15px sans-serif;padding:8px 10px", { placeholder: "Scene name, e.g. rooftop chase" });
  let gateMode = "";
  const gateCards = element("div", "display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;width:100%;max-width:1100px");
  const gateSaved = element("div", "display:flex;gap:6px;flex-wrap:wrap;justify-content:center;max-width:1100px");
  const gateNote = element("div", "color:#ffcf70;min-height:16px");
  const gateCreate = button("Start the scene", "", async () => {
    if (!gateName.value.trim()) { gateNote.textContent = "Give the scene a name."; return gateName.focus(); }
    if (!gateMode) { gateNote.textContent = "Pick what the scene makes."; return; }
    gateNote.textContent = "";
    const name = await freeName(gateName, gateNote);
    if (!name) return;
    try { await keepScene(); } catch (error) { gateNote.textContent = error.message; return; }
    startScene(name, gateMode, false);
  }, PRIMARY + ";font-size:14px;padding:9px 22px");
  const gateKeep = button("Keep what is on the node", "Make a scene of the prompt, inputs and timeline the node holds now", async () => {
    const name = await freeName(gateName, gateNote);
    if (name) startScene(name, gateMode || (json("items", []).some((item) => item.ref !== false && !item.role) ? "ref2v" : "t2v"), true);
  });
  const gateCancel = button("Back to the scene", "", () => { state.starting = false; refresh(); });
  const savedWhen = (seconds) => {
    const date = new Date(seconds * 1000), time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
    return date.toDateString() === new Date().toDateString() ? `today ${time}` : date.toLocaleDateString([], { day: "numeric", month: "short" });
  };
  const paintGate = (scenes) => keepFocus(gateCards, () => drawGate(scenes));
  function drawGate(scenes) {
    gateCards.replaceChildren(...MODES.map(([key, label, tip]) => {
      const card = element("div", `cursor:pointer;padding:12px 14px;border-radius:10px;border:2px solid ${gateMode === key ? "#9bd4ff" : "#ffffff1f"};background:${gateMode === key ? "#24445a" : "#ffffff08"}`);
      card.append(element("div", "font:600 14px sans-serif;margin-bottom:4px", { textContent: label }), element("div", "opacity:.75;line-height:1.4", { textContent: tip }));
      card.addEventListener("click", () => { gateMode = key; paintGate(scenes); });
      return pressable(card, key);
    }));
    gateSaved.replaceChildren(...scenes.map((entry) => {
      const card = element("div", "cursor:pointer;width:250px;padding:8px 10px;border-radius:8px;border:1px solid #ffffff1f;background:#ffffff08;text-align:left", { title: "Open this scene" });
      card.append(element("div", "font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", { textContent: entry.name }),
        element("div", "opacity:.6;font-size:11px", { textContent: [modeName(entry.mode), savedWhen(entry.saved), entry.pictures ? `${entry.pictures} reference${entry.pictures > 1 ? "s" : ""}` : ""].filter(Boolean).join(" · ") }),
        element("div", "opacity:.75;font-size:11px;line-height:1.3;margin-top:3px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden", { textContent: entry.about || "no prompt yet" }));
      card.addEventListener("click", () => openScene(entry.name));
      return pressable(card, entry.name);
    }));
    gateKeep.style.display = auto().script || json("items", []).length ? "" : "none";
    gateCancel.style.display = scene().name ? "" : "none";
  }
  gate.append(element("div", "font:600 20px sans-serif", { textContent: "Start a scene" }),
    element("div", "opacity:.7;text-align:center;max-width:640px;line-height:1.5", { textContent: "A scene holds one video you are working on: its prompt, pictures, videos, sounds, timeline, settings and video model. Name it and pick what it makes; you can change the mode later." }),
    gateName, gateCards, element("div", "display:flex;gap:8px"), gateNote, gateSaved);
  gate.children[4].append(gateCreate, gateKeep, gateCancel);
  gate.insertBefore(element("div", "font:600 12px sans-serif;opacity:.8;margin-top:10px", { textContent: "Or open a saved scene" }), gateSaved);
  async function listScenes() {
    const scenes = await sceneList(), current = scene().name || "", found = scenes.find((entry) => entry.name === current);
    if (found && !stamps.has(current)) await stamps.meet(found, async () => sameAs(await savedScene(current)));
    sceneSelect.replaceChildren(new Option(current || "— no scene —", current),
      ...scenes.filter((entry) => entry.name !== current).map((entry) => Object.assign(new Option(`${entry.name} · ${modeName(entry.mode)} · ${savedWhen(entry.saved)}`, entry.name), { title: entry.about || "" })));
    sceneSelect.value = current;
    if (gate.style.display !== "none") paintGate(scenes);
  }
  let listedFor = null;
  function paintScene() {
    const open = !scene().name || state.starting;
    gate.style.display = open ? "flex" : "none";
    for (const [key, control] of modeButtons) control.style.cssText = BUTTON + (key === mode() ? ON : "");
    autosave.checked = scene().autosave !== false;
    if (listedFor !== `${scene().name}|${open}`) {
      listedFor = `${scene().name}|${open}`;
      if (open) gateName.value = "";
      listScenes();
    }
    return open;
  }

  // timeline management sits directly above the timeline it controls
  const timelineBar = element("div", "display:flex;gap:6px;align-items:center;flex:none;flex-wrap:wrap;padding:4px 2px");
  timelineBar.append(button("Duplicate", "Duplicate the selected picture, video or sound (Ctrl+D)", duplicate),
    button("Delete", "Delete what is selected (Del)", remove),
    button("Undo", "Ctrl+Z", () => step(past, future)),
    button("Redo", "Ctrl+Y", () => step(future, past)),
    element("span", "width:10px"),
    button("−", "Zoom out", () => zoom(1 / 1.35)), button("Fit", "Fit the whole video", () => zoom(0)), button("+", "Zoom in", () => zoom(1.35)));

  const library = element("div", PANEL);
  const writing = element("div", PANEL + ";padding:12px;gap:8px");
  const monitor = element("div", PANEL);
  const inspector = element("div", PANEL);
  const middle = element("div", "display:flex;flex-direction:column;min-width:0;min-height:0");
  middle.append(writing, monitor);
  const upper = element("div", "display:grid;gap:8px;flex:1;min-height:0;grid-template-columns:minmax(230px,300px) minmax(0,1fr) minmax(340px,480px);grid-template-rows:minmax(0,1fr)");
  upper.append(library, middle, inspector);

  const script = element("textarea", FIELD + ";flex:1;min-height:120px;resize:none;font:14px/1.55 sans-serif;padding:10px");
  // the inputs the scene's mode reads, each in its own slot
  const slots = element("div", "display:flex;gap:10px;flex-wrap:wrap;align-items:flex-start;flex:none");
  const modeHint = element("div", "opacity:.7;line-height:1.4;flex:none");
  const swapChoice = element("select", FIELD + ";width:auto");
  for (const [value, label] of [["character", "Whole character (Character Swap LoRA)"], ["head", "Head only (Head Swap LoRA)"],
    ["vfx", "Any change you describe (VFX Edit LoRA)"], ["style", "Restyle the video (Style Transfer LoRA)"]]) {
    swapChoice.append(new Option(label, value));
  }
  swapChoice.addEventListener("change", () => { set("scene", "swap", swapChoice.value); refresh(); });
  function pickRole(role, kind, label) {
    const take = (file) => {
      const item = { id: newId(), kind, file, name: label.toLowerCase(), description: "", enabled: true, ref: false, role };
      commit({ assets: [...read().assets.filter((entry) => entry.role !== role), item] });
      measure(item, state.durations, lengthKnown);
      refresh();
    };
    const close = kind === "image"
      ? openLibrary("Click a picture, or paste one with Ctrl+V.", (name) => { close(); take(name); }, async ([file]) => { close(); take(await upload(file)); })
      : openMediaLibrary(kind, "Click a file to use it.", (name) => { close(); take(name); });
  }
  function cropButtons(item) {
    const holder = element("div", "display:flex;gap:4px;flex-wrap:wrap"), now = cropOf(item);
    for (const [focus, label, title] of CROPS) {
      holder.append(button(label, title, () => {
        const assets = read().assets, at = assets.findIndex((entry) => entry.id === item.id);
        assets[at] = Object.fromEntries(Object.entries(assets[at]).filter(([name]) => !name.startsWith("focus") && !name.startsWith("mask_")));
        if (focus) Object.assign(assets[at], { focus, focus_crop: true });
        commit({ assets });
        refresh();
      }, `${BUTTON};font-size:12px;padding:3px 7px${now === focus ? PICKED : ""}`));
    }
    if (now) holder.append(button("Show the crop", "What the model gets of this picture", () => previewFocus(node, { file: item.file, focus: now, focus_crop: item.focus_crop, focus_background: item.focus_background, focus_padding: item.focus_padding, focus_threshold: item.focus_threshold }), `${BUTTON};font-size:12px;padding:3px 7px`));
    return holder;
  }
  function slotCard([role, kind, label], model) {
    const item = model.assets.find((entry) => entry.role === role);
    const card = element("div", "display:flex;flex-direction:column;gap:4px;width:170px");
    const face = element("div", `height:100px;border-radius:8px;border:${item ? "1px solid #4a86b8" : "2px dashed #ffffff40"};display:flex;align-items:center;justify-content:center;cursor:pointer;overflow:hidden;background:#0005;font:600 13px sans-serif`,
      { title: item ? "Click to change" : "Click to choose" });
    if (item) face.append(thumbnail(kind, item.file, "width:100%;height:100%;background:#000;object-fit:contain"));
    else face.textContent = "+ Choose";
    face.addEventListener("click", () => (item ? replaceAsset(item.id) : pickRole(role, kind, label)));
    pressable(face, role).setAttribute("aria-label", `${label}: ${item ? "change" : "choose"}`);
    const head = element("div", "display:flex;align-items:center;gap:6px");
    head.append(element("b", "font-size:12px;margin-right:auto", { textContent: label }));
    if (item) head.append(button("×", "Remove", () => { commit({ assets: read().assets.filter((entry) => entry.id !== item.id) }); refresh(); }, BUTTON + ";padding:0 7px"));
    card.append(head, face);
    if (item && role === "identity") card.append(cropButtons(item));
    if (item && role === "source") {
      const whole = state.durations[item.file];
      const trim = button("Trim…", "Pick the stretches to edit: the rest is left out of the finished video", () => openTrim(item, (keep) => {
        const assets = read().assets, at = assets.findIndex((entry) => entry.id === item.id);
        if (at < 0) return;
        delete assets[at].keep;
        if (keep) assets[at].keep = keep;
        commit({ assets });
        refresh();
      }), `${BUTTON};font-size:12px;padding:3px 7px${item.keep ? PICKED : ""}`);
      card.append(trim, note(item.keep ? `Edits ${keptWords(item.keep)} (${+keptSeconds(item.keep).toFixed(1)}${whole ? ` of ${whole.toFixed(1)}` : ""} s). The rest is cut away.` : "The whole video is edited."));
    }
    return card;
  }
  let slotsMade = "";
  function paintSlots(model) {
    const key = mode(), made = JSON.stringify([key, scene().swap, auto().edit_writer, model.assets.filter((item) => item.role).map((item) => [item, state.durations[item.file]])]);
    if (slotsMade === made) return;
    slotsMade = made;
    keepFocus(slots, () => drawSlots(model, key));
  }
  function drawSlots(model, key) {
    slots.replaceChildren(...(SLOTS[key] || []).map((slot) => slotCard(slot, model)));
    if (key === "edit") {
      const holder = element("div", "display:flex;flex-direction:column;gap:6px;width:240px");
      swapChoice.value = scene().swap || "character";
      holder.append(element("b", "font-size:12px", { textContent: "What changes" }), swapChoice,
        note({ vfx: "Write what changes, short is fine (\"make him shirtless\"). No picture is used.",
          style: "Write the style, or add a style picture and call it <Picture 1>." }[swapChoice.value]
          || "The guide video gives the scene, camera and motion; the picture gives the character. The parts follow the video's length."));
      if (["vfx", "style"].includes(swapChoice.value)) {
        const worded = ask("Writer words it from the video", () => auto().edit_writer ?? true, (value) => set("auto", "edit_writer", value));
        worded.title = "The prompt writer watches 16 frames spread over the video and turns your words into the full instruction the edit LoRA was trained on: who changes, how it looks after, what stays. Off: your words go in as typed.";
        worded.paint();
        holder.append(worded);
      }
      slots.append(holder);
    }
    modeHint.textContent = MODES.find(([id]) => id === key)?.[2] || "";
    slots.style.display = slots.childElementCount ? "flex" : "none";
  }
  const runDefault = () => {
    if (get("run", "run_name")) return;
    const now = new Date(), two = (value) => String(value).padStart(2, "0");
    set("run", "run_name", `video ${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} ${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`);
    runName.value = get("run", "run_name");
  };
  // workflows and scenes from before 4.1.26 hold a plan, and the sound and descriptions it filled in: those belong to one run, so they go
  function dropSavedPlan() {
    const { planned, plan_story, plan_about, plan_mode, filled, ...kept } = auto();
    if ([planned, plan_story, plan_about, plan_mode, filled].every((value) => value === undefined)) return;
    for (const [name, words] of Object.entries(filled?.notes || {})) if (get("notes", name) === words) set("notes", name, name === "music" ? "N/A" : "");
    if (Object.keys(filled?.assets || {}).length) put("items", JSON.stringify(json("items", []).map((item) => (filled.assets[item.id] === item.description ? { ...item, description: "" } : item))));
    put("parts_json", JSON.stringify([{ text: "", seconds: 5 }]));
    put("settings", JSON.stringify({ ...json("settings"), auto: kept }));
  }
  script.addEventListener("input", () => { state.plan = null; set("auto", "script", script.value); runDefault(); redrawTimeline(); paintWriting(); });
  const amount = (min, max, title, write) => {
    const input = element("input", FIELD + ";width:84px", { type: "number", min, max, step: 1, title });
    input.addEventListener("change", () => { state.plan = null; write(Number(input.value)); refresh(); });
    return input;
  };
  const length = amount(4, 600, "How long the whole video is", (value) => setLengths(value || 60, wanted().count));
  const count = amount(1, 200, "Each clip gets an equal share of the video length, from 3 to 14 seconds; a count outside of that goes to the nearest that fits", (value) => {
    if (mode() === "edit") set("auto", "edit_clips", Math.max(0, Math.round(value) || 0));
    else setLengths(wanted().seconds, value);
  });
  const cutInto = element("span", "opacity:.75");
  const seedField = element("input", FIELD + ";width:150px", { type: "number", min: 0, step: 1, title: "The video seed: the noise of the first pass. The writer and the second pass follow it unless they have their own." });
  seedField.addEventListener("change", () => { put("seed", Math.max(0, Math.floor(Number(seedField.value) || 0))); paintSeeds(); });
  const seedMode = element("select", FIELD + ";width:auto", { title: "What happens to the video seed when you press Generate. A new one is drawn before the run starts, so the number shown is the one the run used." });
  for (const [value, label] of [["fixed", "keep it"], ["randomize", "new one each run"], ["increment", "+1 after each run"], ["decrement", "-1 after each run"]]) seedMode.append(new Option(label, value));
  seedMode.addEventListener("change", () => { put("control_after_generate", seedMode.value); });
  // a seed that follows the video seed, or has a number of its own
  const ownSeed = (name, label, follows, title) => {
    const how = element("select", FIELD + ";width:auto", { title }), number = element("input", FIELD + ";width:150px", { inputMode: "numeric", title: `${label} seed, kept until you change it` });
    how.append(new Option(follows, ""), new Option("its own", "own"));
    how.addEventListener("change", () => { set("seeds", name, how.value ? String(seedNow(name)) : ""); paintSeeds(); });
    number.addEventListener("input", () => { number.value = number.value.replace(/\D/g, ""); if (number.value) { set("seeds", name, number.value); paintSeeds(); } });
    const holder = element("span", "display:inline-flex;gap:5px;align-items:center");
    holder.append(element("span", "opacity:.75", { textContent: label }), how, number);
    holder.paint = () => {
      const own = section("seeds")[name] || "";
      how.value = own ? "own" : "";
      number.style.display = own ? "" : "none";
      if (document.activeElement !== number) number.value = own;
    };
    return holder;
  };
  const seedNow = (name) => {
    const own = section("seeds")[name], video = BigInt(String(Math.floor(Number(text("seed")) || 0)));
    return own ? BigInt(own) : name === "second_pass" ? BigInt.asUintN(64, video + 7n) : video;
  };
  const writerSeed = ownSeed("writer", "Writer", "same as video", "The seed of everything the writer does: the plan, the prompts, random words and random pictures. Give it its own to keep the same prompts while the video seed changes.");
  const secondSeed = ownSeed("second_pass", "Second pass", "video + 7", "The noise of the second pass. Give it its own to keep it while the video seed changes.");
  const oneSeed = button("Lock this run", "Keeps all seeds as they are now: the next run writes the same prompts and makes the same video", () => {
    put("control_after_generate", "fixed");
    paintSeeds();
  });
  const seedNote = element("span", "opacity:.7;flex:1 1 100%");
  const seedBar = element("div", BAR);
  seedBar.append(element("b", "", { textContent: "Seeds" }), element("span", "opacity:.75", { textContent: "Video" }), seedField, seedMode, oneSeed, writerSeed, secondSeed, seedNote);
  function paintSeeds() {
    if (document.activeElement !== seedField) seedField.value = text("seed") || 0;
    const behavior = widget(node, "control_after_generate");
    seedMode.style.display = oneSeed.style.display = behavior ? "" : "none";
    if (behavior) seedMode.value = behavior.value;
    oneSeed.disabled = behavior?.value === "fixed";
    secondSeed.style.display = get("upscale", "enabled") ? "inline-flex" : "none";
    writerSeed.paint();
    secondSeed.paint();
    const counts = get("parts", "seed_policy") !== "fixed" && wanted().count > 1;
    seedNote.textContent = `Clip 1: writer ${seedNow("writer")} · first pass ${seedNow("video")}${get("upscale", "enabled") ? ` · second pass ${seedNow("second_pass")}` : " · no second pass"}`
      + (counts ? ". Each later clip adds 1 to every one of them." : wanted().count > 1 ? ". Every clip uses these." : ".");
  }
  // the model's profiles, as on the Load Video Model node: one pick sets sampling, passes, sound and speed-ups
  const modelNode = () => upstreamNodes(node).find((entry) => entry.comfyClass === "SAMURAI_V2_H3_MODEL");
  const profilePick = element("select", FIELD + ";width:auto;max-width:560px", { title: "How the model runs: steps, sampler, one or two passes, where the sound comes from and the speed-ups. Save your own on the Load Video Model node." });
  profilePick.addEventListener("change", () => { const pick = modelNode()?.samuraiforgeModelPresets?.pick; if (pick) { pick.value = profilePick.value; pick.callback(profilePick.value); refresh(); } });
  const profileState = element("span", "opacity:.75"), profileBack = button("Put back", "Sets everything back to what this profile says", () => profilePick.dispatchEvent(new Event("change")));
  const profileBar = element("div", BAR);
  const profilePin = button("", "This model starts with this profile whenever it is picked. Other models keep theirs.", () => modelNode()?.samuraiforgeModelPresets.makeDefault.click());
  // the switch of the Load Video Model node, which brings the turbo LoRA and settings of the profile
  const turboTick = element("input", "", { type: "checkbox" }), turboLabel = element("label", "display:flex;gap:4px;align-items:center;cursor:pointer",
    { title: "On: the 8 step turbo LoRA with this model's turbo default. Off: its normal default. Picking a profile ticks it too. A model with turbo built in does not need it." });
  turboLabel.append(turboTick, "turbo LoRA");
  turboTick.addEventListener("change", () => {
    const holder = modelNode(), turbo = holder && widget(holder, "turbo");
    if (!turbo) return;
    turbo.value = turboTick.checked;
    turbo.callback(turbo.value, app.canvas, holder);
    refresh();
  });
  profileBar.append(element("b", "", { textContent: "Profile" }), turboLabel, profilePick, profilePin, profileState, profileBack);
  // a profile in three parts, each set on its own: what the model's makers advise stays one pick above
  const partBar = element("div", BAR);
  const partPicks = Object.entries({ sampler: "Sampler", steps: "Steps", speed: "Speed-up" }).map(([part, label]) => {
    const pick = element("select", FIELD + ";width:auto");
    pick.addEventListener("change", () => { const choice = modelNode()?.samuraiforgeModelPresets?.parts[part]?.[pick.value]; if (choice) { setPart(modelNode(), choice.settings); refresh(); } });
    partBar.append(element("span", "opacity:.75", { textContent: label }), pick);
    return [part, pick];
  });
  // one group per sampler, the model's default and your own before them
  const profileGroups = (names, matches) => {
    const groups = new Map();
    for (const name of names) {
      const parts = name.split(" · "), title = matches.find(([key]) => key === name)?.[1].profile?.user ? "Yours" : /this model's (turbo )?default$/.test(name) ? "This model" : parts.slice(0, parts.length > 3 && !parts[0].includes(" / ") ? 2 : 1).join(" · ");
      if (!groups.has(title)) groups.set(title, element("optgroup", "", { label: title }));
      groups.get(title).append(new Option(name, name));
    }
    return [...groups.values()];
  };
  function paintProfile() {
    const holder = modelNode(), names = holder?.samuraiforgeModelPresets?.pick.options.values || [];
    const parts = holder?.samuraiforgeModelPresets?.parts || {};
    partBar.style.display = Object.keys(parts).length ? "flex" : "none";
    for (const [part, pick] of partPicks) {
      const choices = parts[part] || {}, now = holder ? partOf(holder, choices) : "";
      // own values fit none of the choices
      pick.replaceChildren(...(now ? [] : [new Option("own values", "")]), ...Object.entries(choices).map(([name, { note }]) => Object.assign(new Option(name, name), { title: note || "" })));
      pick.value = now;
      pick.title = choices[now]?.note || "";
    }
    profileBar.style.display = names.length ? "flex" : "none";
    if (!names.length) return;
    if ([...profilePick.options].map((option) => option.value).join("\0") !== names.join("\0")) profilePick.replaceChildren(...profileGroups(names, holder.samuraiforgeModelPresets.matches));
    const { pick, makeDefault } = holder.samuraiforgeModelPresets;
    profilePick.value = pick.value;
    turboTick.checked = Boolean(widget(holder, "turbo")?.value);
    profilePin.textContent = makeDefault.textContent;
    profilePin.disabled = makeDefault.disabled;
    profilePin.style.display = pick.value ? "" : "none";
    const changed = changedFrom(holder);
    profileState.textContent = changed.length ? `changed by hand: ${changed.map((name) => name.replaceAll("_", " ")).join(", ")}` : pick.value ? "as saved" : "none fits: pick one";
    profileBack.style.display = changed.length ? "" : "none";
  }
  window.addEventListener(PROFILES_SHOWN, paintProfile);
  const topBar = element("div", BAR);
  topBar.append(element("span", "opacity:.75", { textContent: "Video length (s)" }), length,
    element("span", "opacity:.75", { textContent: "Clips" }), count, cutInto);
  toolbar.append(topBar, full, seedBar, profileBar, partBar);
  const ask = (label, read, write) => {
    const holder = element("label", "display:flex;gap:6px;align-items:center;cursor:pointer");
    const input = element("input", "", { type: "checkbox" });
    input.addEventListener("change", () => { write(input.checked); refresh(); });
    holder.append(input, label);
    holder.paint = () => { input.checked = read(); };
    return holder;
  };
  // unticked means no question: the run reads these with the same off default
  const asks = [ask("the plan, before anything renders", () => auto().ask_plan ?? false, (value) => set("auto", "ask_plan", value)),
    ask("each prompt, before its part renders", () => auto().ask_prompts ?? false, (value) => set("auto", "ask_prompts", value)),
    ask("each finished part", () => section("run").review ?? false, (value) => set("run", "review", value))];
  const skipSingle = ask("One clip: skip the plan", () => auto().skip_single ?? false, (value) => set("auto", "skip_single", value));
  skipSingle.title = "With one clip there is nothing to share out: its prompt is written straight from your words, without a plan first";
  const rawWords = ask("One clip: my exact words", () => auto().raw ?? false, (value) => set("auto", "raw", value));
  rawWords.title = "No plan and no writer: the video model gets your text as you typed it. For prompts you write in full yourself";
  const chatCheck = ask("Chat check", () => auto().chat_check ?? false, (value) => set("auto", "chat_check", value));
  // who checks: the Director's own writer unless another model is picked here
  const checkModel = element("select", FIELD + ";width:auto;max-width:260px", { title: "The model that does the chat check. A local one loads while the run waits and is closed before it goes on." });
  checkModel.addEventListener("change", () => set("auto", "check_model", checkModel.value));
  checkModel.paint = async () => {
    const wanted = auto().check_model || "";
    checkModel.disabled = !(auto().chat_check ?? false);
    if (!checkModel.options.length) {
      const models = await api.fetchApi("/samuraiforge/chat/models").then((response) => response.json()).catch(() => ({}));
      checkModel.replaceChildren(new Option("checked by: the Director's writer", ""),
        ...(models.local || []).map((name) => new Option(`checked by: ${name.replace(/^\[gguf\]\s*/, "")}`, name)),
        ...Object.keys(models.api || {}).map((name) => new Option(`checked by: API ${name}`, `api: ${name}`)));
    }
    // a model that is gone stays listed, so the pick is not lost by opening the node
    if (wanted && ![...checkModel.options].some((option) => option.value === wanted)) checkModel.append(new Option(`checked by: ${wanted} (not found)`, wanted));
    checkModel.value = wanted;
  };
  chatCheck.title = "The model picked beside this (else the Director's own writer) reads the plan and each clip's prompt before they are used, compares them with your idea and your talk, and approves, corrects or sends them back. For an edit it watches the video and checks your words, or the description of the new person. With a question ticked on the left you decide after it.";
  const planState = element("span", "opacity:.75");
  const go = button("▶ Generate video", "Queue the workflow", () => {
    const missing = (SLOTS[mode()] || []).find(([role]) => !read().assets.some((item) => item.role === role && item.enabled !== false));
    if (missing) return say(`Choose the ${missing[2].toLowerCase()} first.`);
    if ((automatic() || !["character", "head"].includes(editKind())) && !wanted().script) return say("Write the video prompt first.");
    runDefault();
    app.queuePrompt(0);
  }, PRIMARY + ";font-size:14px;padding:9px 18px");
  const line = (...items) => { const result = element("div", "display:flex;gap:10px;align-items:center;flex-wrap:wrap;flex:none"); result.append(...items); return result; };
  const scriptTitle = element("b", "font-size:14px;margin-right:auto");
  // what the video must not show: the planner and the writers steer around it
  const avoid = element("textarea", FIELD + ";height:44px;min-height:32px;resize:vertical;flex:none;line-height:1.45",
    { placeholder: "Negative: what the video must not show (optional)" });
  avoid.addEventListener("input", () => set("notes", "negative", avoid.value));
  const avoidTarget = element("select", FIELD + ";width:auto");
  for (const [value, label] of [["writer and encoder", "goes to the writer and the encoder"], ["encoder only", "goes to the encoder only"], ["writer only", "goes to the writer only"]]) {
    avoidTarget.append(new Option(label, value));
  }
  avoidTarget.addEventListener("change", () => set("notes", "negative_goes_to", avoidTarget.value));
  writing.append(line(scriptTitle), modeHint, slots, script, avoid, line(avoidTarget),
    line(element("span", "opacity:.85", { textContent: "Ask me about:" }), ...asks, element("span", "opacity:.35", { textContent: "|" }), chatCheck, checkModel, skipSingle, rawWords),
    storeRow, line(go, planState));
  function paintWriting(model = read()) {
    const want = wanted(), editing = mode() === "edit";
    paintSlots(model);
    const swap = editing && ["character", "head"].includes(editKind());
    scriptTitle.textContent = swap ? "The new character, head to toe" : editing ? "The edit, sent as written" : "The video, in your words";
    script.placeholder = swap
      ? "e.g. Female, tall, slim build, oval face, freckles, green eyes, long red wavy hair, black leather jacket, white t-shirt, blue jeans, white sneakers. Empty: the writer describes the picture."
      : editing ? { vfx: "e.g. Change his sweater into a red chef's jacket while preserving his identity, pose, motion, framing, lighting and background.",
        style: "e.g. Transform this video into a watercolour painting with soft washes and visible paper texture." }[editKind()]
        : "Describe the whole video: everything that happens, in order. Who is in it, where, what they do and say, how the camera moves, what is heard. The writer splits it into clips.";
    length.disabled = mode() === "edit";
    length.title = mode() === "edit" ? "An edited video is as long as what you keep of the video it edits" : "How long the whole video is";
    if (document.activeElement !== script) script.value = auto().script || "";
    if (document.activeElement !== avoid) avoid.value = get("notes", "negative") || "";
    avoidTarget.value = get("notes", "negative_goes_to") || "writer and encoder";
    if (document.activeElement !== length) length.value = want.seconds;
    if (document.activeElement !== count) count.value = editing ? auto().edit_clips || "" : want.count;
    count.placeholder = editing ? "auto" : "";
    paintSeeds();
    paintProfile();
    cutInto.textContent = editing ? json("items", []).some((item) => item.role === "source" && item.keep) ? "of the trimmed video" : "of the video's own length" : `→ ${+(want.seconds / want.count).toFixed(2)} s each`;
    for (const holder of [...asks, chatCheck, checkModel, skipSingle, rawWords]) holder.paint();
    planState.textContent = editing ? "Every part uses the same prompt, sent as written." : "Each run plans the clips from the writer seed; the same writer seed with the same prompt keeps its plan.";
  }
  const track = timeline(actions);

  const runName = element("input", FIELD + ";width:280px", { placeholder: "empty keeps no takes", title: spec("run", "run_name")?.tip || "" });
  runName.addEventListener("input", () => set("run", "run_name", runName.value));
  const footer = element("div", "display:flex;gap:8px;align-items:center;flex:none;flex-wrap:wrap");
  footer.append(element("span", "opacity:.75", { textContent: "Run name" }), runName,
    button("New run name", "Start a fresh set of takes", () => {
      const now = new Date(), two = (value) => String(value).padStart(2, "0");
      runName.value = `video ${now.getFullYear()}-${two(now.getMonth() + 1)}-${two(now.getDate())} ${two(now.getHours())}${two(now.getMinutes())}${two(now.getSeconds())}`;
      set("run", "run_name", runName.value);
    }),
    element("span", `${HINT};margin-left:auto`, { textContent: "Space play · Del delete · Ctrl+Z undo · drag edges to trim · Alt drags without snapping" }));
  root.append(sceneBar, gate, toolbar, upper, timelineBar, track.root, settingsFull, footer);

  // inside the node Ctrl+S saves the workflow; without this the browser offers to save the page
  root.addEventListener("keydown", (event) => {
    if (!(event.ctrlKey || event.metaKey) || event.key.toLowerCase() !== "s") return;
    event.preventDefault();
    event.stopPropagation();
    const command = app.extensionManager?.command;
    if (event.shiftKey) command?.execute?.("Comfy.SaveWorkflowAs");
    else if (command?.execute) command.execute("Comfy.SaveWorkflow");
    else app.saveWorkflow?.();
  }, true);
  root.addEventListener("keydown", (event) => {
    if (event.target !== keys && event.target.closest("input, textarea, select")) return;
    const key = event.key.toLowerCase(), command = event.ctrlKey || event.metaKey;
    // Space presses a button the keyboard is on
    if (key === " " && event.target.closest("button, summary")) return;
    if (key === " ") toggle();
    else if (key === "delete" || key === "backspace") remove();
    else if (command && key === "d") duplicate();
    else if (command && key === "z") step(event.shiftKey ? future : past, event.shiftKey ? past : future);
    else if (command && key === "y") step(future, past);
    else if (key === "arrowleft" || key === "arrowright") actions.seek(state.playhead + (key === "arrowleft" ? -1 : 1) * (event.shiftKey ? 1 : 1 / FPS));
    else return;
    event.preventDefault();
  });
  // seen on the way down: clips and edges keep their own pointer events to themselves
  root.addEventListener("pointerdown", (event) => { if (!event.target.closest("input, textarea, select")) setTimeout(() => keys.focus({ preventScroll: true })); }, true);

  // ---- assets ----
  // one picture per file, kept between redraws
  const faces = new Map();
  function faceOf(item) {
    const key = `${item.id}|${item.file}`;
    if (!faces.has(key)) faces.set(key, thumbnail(item.kind, item.file, "width:100%;height:100%;object-fit:contain"));
    return faces.get(key);
  }
  function assetCard(item, model, number) {
    const selected = state.selected?.type === "asset" && state.selected.id === item.id;
    const card = element("div", `display:flex;gap:7px;align-items:center;padding:4px;border-radius:6px;cursor:grab;border:2px solid ${selected ? "#ffd45e" : "#ffffff1c"};background:#0003`, { draggable: true, title: "Click to edit it, drag it onto a track to place it" });
    const thumb = element("div", "width:62px;height:46px;flex:none;border-radius:4px;overflow:hidden;background:#0d1013;display:flex;align-items:center;justify-content:center;font:20px sans-serif");
    if (item.kind === "audio") thumb.textContent = "♪";
    else thumb.append(faceOf(item));
    const words = element("div", "min-width:0;flex:1");
    const uses = model.clips.filter((clip) => clip.asset === item.id).length;
    const tags = [item.pictures ? `person · ${item.pictures.filter((entry) => entry.on !== false).length} pictures` : item.ref !== false ? `<${KINDS[item.kind][0] === "Voice" ? "Audio" : KINDS[item.kind][0]} ${number}>` : "", item.kind === "image" && item.ref !== false && cropOf(item) ? `cut to: ${CROPS.find(([focus]) => focus === cropOf(item))?.[1].toLowerCase() || cropOf(item)}` : "", uses ? `${uses} on timeline` : ""].filter(Boolean).join(" · ");
    words.append(element("div", "font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis", { textContent: item.name }),
      element("div", `${HINT};white-space:nowrap;overflow:hidden;text-overflow:ellipsis`, { textContent: item.description || "no description" }),
      element("div", "color:#8fd0ff;font-size:12px", { textContent: tags || "not used" }));
    const swap = item.pictures ? button("+", "Add more pictures of this person", (event) => { event.stopPropagation(); pickPictures(item.id); }, BUTTON + ";padding:2px 7px;flex:none")
      : button("⇄", "Put another file here; name, description and place stay", (event) => { event.stopPropagation(); replaceAsset(item.id); }, BUTTON + ";padding:2px 7px;flex:none");
    if (item.pictures) takesPictures(card, item.id);
    card.append(thumb, words, swap);
    if (item.enabled === false) card.style.opacity = ".45";
    card.addEventListener("dragstart", (event) => event.dataTransfer.setData(ASSET, item.id));
    card.addEventListener("click", () => select({ type: "asset", id: item.id }));
    return pressable(card, item.id);
  }
  /** Pictures dropped on this element go into the person's set. */
  function takesPictures(target, id) {
    target.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });
    target.addEventListener("drop", async (event) => {
      if (!event.dataTransfer.files.length) return;
      event.preventDefault();
      event.stopPropagation();
      const names = await uploaded(event.dataTransfer.files);
      if (names.length) addPictures(names, id);
    });
  }
  let libraryMade = "";
  function drawLibrary(model) {
    const made = JSON.stringify([mode(), model.assets, state.selected?.type === "asset" && state.selected.id, model.clips.map((clip) => clip.asset)]);
    if (libraryMade === made) return;
    libraryMade = made;
    const bar = element("div", "display:flex;gap:4px;align-items:center;padding:7px;flex:none;flex-wrap:wrap");
    // references belong to the References mode; the other modes take their inputs in the writing pane
    const referencing = mode() === "ref2v";
    bar.append(element("b", "margin-right:auto", { textContent: referencing ? "Assets" : "Timeline media" }),
      ...(referencing ? Object.entries(KINDS).map(([kind, [label]]) => button(`+ ${label}`, `Add a ${label.toLowerCase()} as a reference`, () => pick(kind, null))) : []),
      ...(referencing ? [button("+ Person", "One person from many pictures: other angles, distances and clothes. Name them once; each run uses the pictures that fit the video best", () => openPeople({ onUse: usePerson, onNew: () => pickPictures() }))] : []));
    const list = element("div", "flex:1;min-height:0;overflow:auto;display:flex;flex-direction:column;gap:5px;padding:0 7px 7px");
    const numbers = {};
    const group = (title, hint, items, ref) => {
      list.append(element("div", "font:600 12px sans-serif;margin-top:4px;opacity:.9", { textContent: title }));
      for (const item of items) {
        if (ref && item.enabled !== false && !item.pictures) numbers[item.kind] = (numbers[item.kind] || 0) + 1;
        list.append(assetCard(item, model, numbers[item.kind]));
      }
      if (!items.length) list.append(element("div", `${HINT};border:1px dashed #fff3;border-radius:6px;padding:9px`, { textContent: hint }));
    };
    if (referencing) {
      const counts = Object.keys(LIMITS).map((kind) => `${model.assets.filter((item) => item.kind === kind && item.ref !== false && !item.role && item.enabled !== false).length}/${LIMITS[kind]} ${KINDS[kind][0].toLowerCase()}s`).join(" · ");
      group(`References for the whole video (${counts})`, "Characters, places, styles and voices. Add them here, name them and describe them.",
        model.assets.filter((item) => item.ref !== false && !item.role), true);
      if (model.assets.some((item) => item.pictures)) list.append(element("div", HINT, { textContent: `A person's pictures share the places the single pictures leave free: ${LIMITS.image} in all.` }));
    }
    group("Timeline media: only where it is placed", "Files dropped on a track appear here.", model.assets.filter((item) => item.ref === false && !item.role), false);
    list.append(element("div", HINT, { textContent: referencing ? "Drag a card onto a track to pin it to a moment. Drop files here to add references." : "Drop files on a track to pin them to a moment." }));
    const top = library.lastElementChild?.scrollTop || 0;
    keepFocus(library, () => library.replaceChildren(bar, list));
    list.scrollTop = top;
  }
  library.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });
  library.addEventListener("drop", (event) => {
    if (!event.dataTransfer.files.length) return;
    event.preventDefault();
    event.stopPropagation();
    addFiles([...event.dataTransfer.files], mode() === "ref2v");
  });

  // ---- monitor ----
  const screen = element("div", "position:relative;flex:1;min-height:0;background:#07090b;display:flex;align-items:center;justify-content:center;overflow:hidden");
  const still = element("img", "max-width:100%;max-height:100%;object-fit:contain");
  const motion = element("video", "width:100%;height:100%;object-fit:contain", { muted: true, preload: "auto", playsInline: true });
  const result = element("video", "width:100%;height:100%;object-fit:contain", { preload: "auto", playsInline: true });
  const caption = element("div", "position:absolute;left:8px;right:8px;bottom:8px;max-height:45%;overflow:hidden;padding:6px 9px;border-radius:6px;background:#000b;font:12px/1.4 sans-serif;white-space:pre-wrap;pointer-events:none");
  const CENTRED = `color:${C.muted};text-align:center;padding:20px;line-height:1.6`;
  const blank = element("div", CENTRED);
  // long text reads from the top and scrolls, instead of spilling over the top edge of the centred screen
  const READING = "position:absolute;inset:0;overflow:auto;padding:14px 16px;text-align:left;white-space:pre-wrap;line-height:1.55;opacity:.9";
  const liveClips = element("div", "position:absolute;inset:0;display:none;gap:8px;padding:10px;overflow:auto;flex-wrap:wrap;align-content:flex-start");
  const usedPane = element("div", "position:absolute;inset:0;display:none;overflow:auto;padding:10px 14px");
  // a finished part, at its saved resolution and with its sound
  const clipVideo = element("video", "width:100%;height:100%;object-fit:contain", { preload: "auto", playsInline: true, controls: true });
  clipVideo.style.display = "none";
  screen.append(blank, still, motion, result, clipVideo, liveClips, usedPane, caption);
  // the run preview tab: the plan text and the parts already rendered
  const previewTabs = element("div", "display:none;gap:4px;padding:5px;flex:none;flex-wrap:wrap;align-items:center");
  const previewPane = (name) => {
    if (name === "clips" && state.previewPane === "clips" && state.clip) { state.clip = null; clipVideo.pause(); clipVideo.removeAttribute("src"); clipVideo.style.display = "none"; }
    state.previewPane = name;
    paintPreviewTabs(); refresh();
  };
  const previewTabBar = ["plan", "pictures", "clips", "log"].map((name) => {
    const control = button({ plan: "Plan text", pictures: "Pictures used", clips: "Finished parts", log: "Run log" }[name],
      { plan: "The plan and every part's prompt", pictures: "The reference pictures this run gave the model, picked or drawn at random", clips: "The parts already rendered", log: "What the run did and does now: writing, checks, sampling" }[name],
      () => previewPane(name));
    return [name, control];
  });
  const paintPreviewTabs = () => {
    for (const [name, control] of previewTabBar) control.style.cssText = BUTTON + (state.previewPane === name ? ON : "");
  };
  paintPreviewTabs();
  previewTabs.append(...previewTabBar.map(([, control]) => control));
  const play = button("▶ Play", "Play from the playhead (Space)", () => toggle());
  const time = element("span", "font:13px monospace");
  const planTab = button("Timeline", "What the timeline holds at the playhead", () => { stop(); state.view = "plan"; refresh(); });
  const resultTab = button("Last video", "The video the last run saved", () => { stop(); state.view = "result"; refresh(); });
  const transport = element("div", "display:flex;gap:6px;align-items:center;padding:6px;flex:none");
  transport.append(button("⏮", "Back to the start", () => actions.seek(0)), play, time, element("span", "margin-left:auto"), planTab, resultTab);
  monitor.append(previewTabs, screen, transport);
  const sounds = new Map();

  function show(model) {
    show.spans = model.spans;
    const watching = state.view === "result" && state.result;
    const previewing = state.view === "live";
    const total = model.spans.reduce((sum, span) => sum + span.frames, 0) / FPS;
    time.textContent = `${clock(state.playhead)} / ${clock(total)}`;
    planTab.style.cssText = BUTTON + (!watching && !previewing ? ON : "");
    resultTab.style.cssText = BUTTON + (watching ? ON : "");
    resultTab.disabled = !state.result;
    resultTab.style.opacity = state.result ? "1" : ".45";
    const index = partAt(model.spans, Math.round(state.playhead * FPS)), span = model.spans[index];
    const asset = (clip) => model.assets.find((item) => item.id === clip.asset && item.enabled !== false);
    const inside = (clip) => asset(clip) && state.playhead >= clip.start && state.playhead < clip.start + clip.length;
    const moving = model.clips.find((clip) => clip.track === "video" && clip.use !== "continue" && inside(clip));
    const picture = model.clips.filter((clip) => clip.track === "picture" && asset(clip) && clip.start <= state.playhead + 0.01 && clip.start * FPS >= span.start - 1)
      .sort((a, b) => b.start - a.start)[0];
    const reference = model.assets.find((item) => item.kind === "image" && item.ref !== false && item.enabled !== false);
    const shown = moving ? null : picture ? asset(picture) : reference;
    result.style.display = watching ? "" : "none";
    previewTabs.style.display = previewing ? "flex" : "none";
    transport.style.display = previewing ? "none" : "flex";
    const clipOpen = previewing && state.previewPane === "clips" && state.clip;
    liveClips.style.display = previewing && state.previewPane === "clips" && !clipOpen ? "flex" : "none";
    clipVideo.style.display = clipOpen ? "" : "none";
    usedPane.style.display = previewing && state.previewPane === "pictures" ? "" : "none";
    if (previewing) {
      motion.style.display = "none";
      still.style.display = "none";
      caption.style.display = "none";
      if (state.previewPane === "plan") {
        const holds = state.plan?.plan_story || (state.plan ? "One clip, written straight from your words." : "No plan yet: it is made when the video runs.");
        const picked = (index) => {
          const loras = state.liveLoras?.[index];
          if (!loras) return "";
          return "\nAuto LoRAs: " + (loras.map((entry) => `${entry.name} ${entry.strength}${entry.why ? ` (${entry.why})` : ""}`).join(", ") || "none fit this part");
        };
        const sent = (index) => state.livePrompts?.[index] ? `\n\nThe full prompt sent to the model for clip ${index + 1}:\n${state.livePrompts[index]}` : "";
        const parts = (model.parts || []).map((part, index) => "Clip " + (index + 1) + ": " + (part.text || "(no prompt yet)") + picked(index) + sent(index)).join("\n\n");
        blank.style.cssText = READING;
        blank.textContent = holds + "\n\n" + parts;
      } else if (state.previewPane === "pictures") {
        const pictures = usedPictures(), made = JSON.stringify(pictures);
        if (usedPane.dataset.made !== made) {
          usedPane.dataset.made = made;
          usedPane.replaceChildren(...[...new Set(pictures.map((picture) => picture.asset))].flatMap((asset) => {
            const own = pictures.filter((picture) => picture.asset === asset);
            const row = element("div", "display:flex;flex-wrap:wrap;gap:10px;margin:6px 0 14px");
            row.append(...own.map((picture) => {
              const card = element("div", "width:150px;display:flex;flex-direction:column;gap:3px;font:12px/1.35 sans-serif");
              const face = element("img", "width:150px;height:170px;object-fit:contain;background:#000;border-radius:5px;cursor:pointer", { src: viewUrl(picture.file), loading: "lazy", title: `${picture.file}\nClick to open it` });
              face.addEventListener("click", () => window.open(viewUrl(picture.file), "_blank"));
              card.append(face, element("b", "", { textContent: `Picture ${picture.number}` }), element("span", "opacity:.8", { textContent: [picture.view, picture.clothes && `clothes from here: ${picture.clothes}`].filter(Boolean).join("; ") }));
              return card;
            }));
            return [element("div", "font:600 14px sans-serif", { textContent: `${own[0].name || "Reference"} · ${own.length} picture${own.length === 1 ? "" : "s"}` }), row];
          }));
        }
        blank.style.cssText = CENTRED + (pictures.length ? ";display:none" : "");
        blank.textContent = "No reference pictures yet: the ones a run gives the model show here as soon as they are picked.";
      } else if (state.previewPane === "log") {
        blank.style.cssText = READING;
        blank.textContent = state.runLog.join("\n") || "Nothing yet: what the run does shows here while it runs.";
        blank.scrollTop = blank.scrollHeight;
      } else {
        const made = JSON.stringify([state.live, state.liveLoras]), any = state.live.some(Boolean);
        // built once per new part: a redraw must not load every video again
        if (liveClips.dataset.made !== made) {
          liveClips.dataset.made = made;
          liveClips.replaceChildren(...state.live.flatMap((url, index) => {
            if (!url) return [];
            const card = element("div", "display:flex;flex-direction:column;gap:3px;cursor:pointer");
            card.append(element("video", "background:#000;width:180px;height:110px;object-fit:contain;border:1px solid #4a86b8;border-radius:4px", { src: `${url}#t=0.1`, muted: true, preload: "metadata", playsInline: true }),
              element("span", "font:12px sans-serif;opacity:.8", { textContent: `Part ${index + 1}` }));
            // what the writer's auto LoRAs added to this part; hover for its reasons
            const loras = state.liveLoras?.[index] || [];
            if (loras.length) card.append(element("span", "font:12px sans-serif;color:#9fc7e4;max-width:180px", {
              textContent: `+ ${loras.map((entry) => `${entry.name} ${entry.strength}`).join(", ")}`,
              title: loras.map((entry) => `${entry.name} ${entry.strength}${entry.why ? `: ${entry.why}` : ""}`).join("\n") }));
            card.addEventListener("click", () => {
              state.playhead = (show.spans[index]?.start || 0) / FPS;
              state.clip = url;
              clipVideo.src = url;
              clipVideo.play().catch(() => {});
              refresh();
            });
            return [card];
          }));
        }
        blank.style.cssText = CENTRED + (any ? ";display:none" : "");
        blank.textContent = "No finished parts yet: each appears here as soon as it is decoded.";
      }
    } else {
      motion.style.display = !watching && moving ? "" : "none";
      still.style.display = !watching && shown ? "" : "none";
      blank.style.cssText = CENTRED + (!watching && !shown && !moving ? "" : ";display:none");
      blank.textContent = "Nothing at the playhead yet: pictures and clips you put on the timeline show here.";
      caption.style.display = watching ? "none" : "";
    }
    if (shown) {
      const url = viewUrl(shown.file);
      if (still.dataset.url !== url) { still.dataset.url = url; still.src = url; }
      still.style.opacity = picture ? "1" : ".35";
    }
    if (moving) follow(motion, viewUrl(asset(moving).file), (moving.trim || 0) + state.playhead - moving.start);
    if (watching) follow(result, state.result, model.lead / FPS + state.playhead);
    const part = model.parts[index];
    caption.textContent = `Part ${index + 1} · ${partMode(model, index)}\n${part.text || "no prompt yet"}`;
    for (const clip of model.clips) {
      if (clip.track !== "audio" || !asset(clip)) continue;
      let sound = sounds.get(clip.id);
      if (!sound) sounds.set(clip.id, sound = new Audio(viewUrl(asset(clip).file)));
      if (state.playing && !watching && inside(clip)) follow(sound, null, (clip.trim || 0) + state.playhead - clip.start);
      else sound.pause();
    }
  }
  // keeps a player at a time: nudged only when it has drifted, so playback does not stutter
  function follow(player, url, at) {
    if (url && player.dataset.url !== url) { player.dataset.url = url; player.src = url; }
    if (Math.abs(player.currentTime - at) > (state.playing ? 0.25 : 0.02)) player.currentTime = Math.max(0, at);
    if (state.playing && player.paused) player.play().catch(() => {});
    if (!state.playing && !player.paused) player.pause();
  }
  function seek(seconds) {
    const model = read(), total = model.spans.reduce((sum, span) => sum + span.frames, 0) / FPS;
    state.playhead = Math.max(0, Math.min(total, seconds));
    track.cursor(state.playhead);
    show({ ...model, playhead: state.playhead });
  }
  function stop() {
    if (!state.playing) return;
    cancelAnimationFrame(state.playing);
    state.playing = 0;
    play.textContent = "▶ Play";
    for (const player of [motion, result, ...sounds.values()]) player.pause();
  }
  function toggle() {
    if (state.playing) return stop();
    const total = read().spans.reduce((sum, span) => sum + span.frames, 0) / FPS;
    if (state.playhead >= total - 0.05) state.playhead = 0;
    const from = performance.now() - state.playhead * 1000;
    const tick = () => {
      const at = (performance.now() - from) / 1000;
      state.playing = requestAnimationFrame(tick);
      seek(at);
      if (at >= total) stop();
    };
    play.textContent = "⏸ Pause";
    state.playing = requestAnimationFrame(tick);
  }

  // ---- inspector ----
  const painters = [];
  const extraOptions = {};
  const afterSet = { "upscale.enabled": () => secondPass(get("upscale", "enabled")) };
  function sparseChoice() {
    const grid = element("div", GRID + ";margin-top:6px"), input = element("select", FIELD);
    for (const [value, label] of Object.entries(SPARSE)) input.append(new Option(label, value));
    input.title = "Sol works with any MiniMax H3 model. Video sparse attention needs a checkpoint trained for it (FastH3-VSA).";
    input.addEventListener("change", () => {
      set("speedup", "sol_attention", input.value === "sol");
      set("performance", "sparse_attention", input.value === "vsa");
      paint();
    });
    painters.push(() => { input.value = get("speedup", "sol_attention") ? "sol" : get("performance", "sparse_attention") ? "vsa" : "off"; });
    grid.append(element("label", "opacity:.85", { textContent: "method", title: input.title }), input);
    return grid;
  }

  function control(key, name) {
    const info = spec(key, name);
    if (!info) return null;
    const id = `${key}.${name}`;
    let input;
    const choices = CHOICES[id];
    if (choices) {
      input = element("select", FIELD);
      for (const [value, label] of choices) input.append(new Option(label, value));
    } else if (info.options) {
      input = element("select", FIELD);
      for (const option of extraOptions[id] || info.options) input.append(new Option(option, option));
    } else if (info.type === "BOOLEAN") input = element("input", "justify-self:start", { type: "checkbox" });
    else if (info.type === "INT" || info.type === "FLOAT") input = element("input", FIELD, { type: "number", min: info.settings.min, max: info.settings.max, step: info.settings.step ?? "any" });
    else if (info.settings.multiline) input = element("textarea", FIELD + ";height:52px;resize:vertical");
    else input = element("input", FIELD);
    const boolean = info.type === "BOOLEAN";
    input.addEventListener(choices || info.options || boolean ? "change" : "input", () => {
      if ((info.type === "INT" || info.type === "FLOAT") && input.value === "") return;
      set(key, name, boolean ? input.checked : info.type === "INT" || info.type === "FLOAT" ? Number(input.value) : input.value);
      afterSet[id]?.();
      paint();
      redrawTimeline();
    });
    const label = element("label", "opacity:.85", { textContent: LABELS[id] || name.replaceAll("_", " "), title: info.tip || "" });
    input.title = info.tip || "";
    painters.push(() => {
      const value = get(key, name);
      if (info.options && !choices && extraOptions[id] && [...input.options].map((option) => option.value).join("\0") !== extraOptions[id].join("\0")) {
        input.replaceChildren(...extraOptions[id].map((option) => new Option(option, option)));
      }
      // a saved pick this machine does not list is shown as it is, not blanked
      if (info.options && ![...input.options].some((option) => option.value === String(value))) input.append(new Option(value, value));
      // a number between two choices counts as the one below
      if (choices) input.value = choices.reduce((best, [entry]) => (entry <= value ? entry : best), choices[0][0]);
      else if (boolean) input.checked = Boolean(value);
      else if (document.activeElement !== input) input.value = value;
      const shown = SHOWN[id]?.(get) ?? true;
      label.style.display = input.style.display = shown ? "" : "none";
    });
    return [label, input];
  }
  const paint = () => { for (const painter of painters) painter(); };

  // saved API profiles: the workflow only names one, its address and key stay on the server
  async function listApiProfiles(data) {
    try { extraOptions["writer.api_profile"] = ["", ...Object.keys((data || await fetchProfiles()).profiles)]; } catch { return; }
    paint();
  }
  function applyApiProfile(name) {
    if (!name) return;
    for (const [field, value] of Object.entries({ llm_backend: true, api_profile: name, api_url: "", api_key: "", api_type: "auto", api_model: "auto", api_model_custom: "" })) set("writer", field, value);
    paint();
  }
  // a workflow or scene from before profiles holds its own connection
  async function moveConnection() {
    const value = (name) => String(get("writer", name) || "").trim(), key = value("api_key").replace(/^\*+$/, ""), on = get("writer", "llm_backend");
    if (!value("api_url") || (!key && (value("api_profile") || !on))) return;
    const model = value("api_model_custom") || (value("api_model") === "auto" ? "" : value("api_model"));
    try {
      applyApiProfile(await adopt({ url: value("api_url"), key, type: value("api_type"), model }));
      set("writer", "llm_backend", on);
      set("writer", "api_model_custom", model);
    } catch (error) { say(error.message); }
  }

  const settingsPage = element("div", "display:flex;flex-direction:column;gap:8px");
  function videoLists() {
    const grid = element("div", "display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:6px");
    const ratioList = element("div", "display:flex;flex-direction:column;height:120px;overflow:auto;border:1px solid #46545f;border-radius:5px");
    const passList = element("div", "display:flex;flex-direction:column;height:120px;overflow:auto;border:1px solid #46545f;border-radius:5px");
    const match = button("Match input", "The video takes the shape of the picture, so nothing is cut off. Pick a ratio instead and the picture is cropped to it", () => { setAspect(MATCH); refresh(); });
    painters.push(() => {
      match.style.cssText = `cursor:pointer;flex:none;text-align:left;border:0;padding:4px 8px;font:12px sans-serif;color:#eef5fa;background:${shapeFrom() ? "#24445a" : "transparent"};display:${FRAME_SHAPE[mode()] ? "" : "none"}`;
    });
    ratioList.append(match);
    RATIOS.forEach((aspect) => {
      const row = button(aspect === "1:1" ? "1:1 (square)" : aspect, "", () => {
        setAspect(aspect);
        refresh();
      });
      painters.push(() => {
        const picked = !shapeFrom() && get("format", "aspect") === aspect;
        row.style.cssText = `cursor:pointer;flex:none;text-align:left;border:0;padding:4px 8px;font:12px sans-serif;color:#eef5fa;background:${picked ? "#24445a" : "transparent"}`;
      });
      ratioList.append(row);
    });
    PASSES.forEach(([name, label]) => {
      const row = button(label, "", () => {
        setPasses(name);
        refresh();
      });
      painters.push(() => {
        const picked = passPicked() === name;
        row.style.cssText = `cursor:pointer;flex:none;text-align:left;border:0;padding:4px 8px;font:12px sans-serif;color:#eef5fa;background:${picked ? "#24445a" : "transparent"}`;
      });
      passList.append(row);
    });
    // custom: the two areas; single pass: the one area it renders at
    const first = element("input", FIELD, { type: "number", min: 0.05, max: 8, step: 0.05 });
    const second = element("input", FIELD, { type: "number", min: 0.05, max: 16, step: 0.05 });
    first.addEventListener("change", () => { set("format", "megapixels", Math.max(0.05, Number(first.value) || 0.5)); refresh(); });
    second.addEventListener("change", () => { set("upscale", "megapixels", Math.max(0.05, Number(second.value) || 1)); refresh(); });
    const firstRow = row("first pass MP", first), secondRow = row("second pass MP", second);
    painters.push(() => {
      const picked = passPicked();
      firstRow.style.display = picked === "custom" || picked === "single pass only" ? "" : "none";
      firstRow.firstChild.textContent = picked === "single pass only" ? "video MP" : "first pass MP";
      secondRow.style.display = picked === "custom" ? "" : "none";
      if (document.activeElement !== first) first.value = get("format", "megapixels");
      if (document.activeElement !== second) second.value = get("upscale", "megapixels");
    });
    const layouts = element("div", "display:flex;gap:4px");
    for (const [orientation, label] of [["landscape", "Landscape"], ["portrait", "Portrait"]]) {
      const pick = button(label, "", () => { set("format", "orientation", orientation); refresh(); });
      painters.push(() => {
        const follows = shapeFrom(), square = Boolean(follows) || get("format", "aspect") === "1:1";
        pick.disabled = square;
        pick.title = follows ? `The shape comes from ${follows}` : square ? "A square has no layout" : "";
        pick.style.cssText = `${BUTTON};flex:1${square ? ";opacity:.4" : get("format", "orientation") === orientation ? ON : ""}`;
      });
      layouts.append(pick);
    }
    const shape = element("div", "display:flex;flex-direction:column;gap:8px;min-width:0");
    const ratioRow = row("aspect ratio", ratioList), layoutRow = row("layout", layouts);
    const fixed = element("div", "opacity:.75;line-height:1.5", { textContent: "Aspect ratio: follows the video to edit, so nothing of it is cut off. The megapixels still set its size." });
    painters.push(() => {
      const edit = mode() === "edit";
      ratioRow.style.display = layoutRow.style.display = edit ? "none" : "";
      fixed.style.display = edit ? "" : "none";
    });
    shape.append(ratioRow, layoutRow, fixed);
    grid.append(shape, row("first → second pass", passList), firstRow, secondRow);
    return grid;
  }
  const groups = [...new Set(SECTIONS.map((part) => part.group))];
  let settingsGroup = groups[0];
  const settingsNavButtons = groups.map((group) => {
    const control = button(group, "", () => { settingsGroup = group; paint(); });
    control.style.cssText = BUTTON;
    settingsNav.append(control);
    return [group, control];
  });
  painters.push(() => {
    for (const [group, control] of settingsNavButtons) control.style.cssText = BUTTON + (settingsGroup === group ? ON : "");
    for (const box of settingsBody.querySelectorAll("[data-group]")) box.style.display = box.dataset.group === settingsGroup ? "" : "none";
  });
  for (const part of SECTIONS) {
    const box = element("div", "border:1px solid #fff2;border-radius:8px;padding:7px 8px;background:#ffffff08;flex:none");
    box.dataset.group = part.group;
    const body = element("div");
    const elsewhere = element("div", `${HINT};margin-top:4px`);
    const grid = element("div", GRID + ";margin-top:6px");
    box.append(element("div", "font:600 12px sans-serif", { textContent: part.title }), elsewhere, body);
    if (part.optional) {
      const on = element("input", "", { type: "checkbox" });
      const label = element("label", "display:flex;gap:5px;align-items:center;margin-top:6px;cursor:pointer");
      label.append(on, "use these");
      on.addEventListener("change", () => {
        const saved = json("settings");
        if (on.checked) saved[part.optional] ||= {}; else delete saved[part.optional];
        put("settings", JSON.stringify(saved));
        paint();
      });
      painters.push(() => { on.checked = Boolean(json("settings")[part.optional]); grid.style.display = on.checked ? "grid" : "none"; });
      body.append(label);
    }
    if (part.sizes) body.append(videoLists());
    if (part.sparse) body.append(sparseChoice());
    for (const [key, name] of part.fields) if (!(part.sparse && ["sol_attention", "sparse_attention"].includes(name))) grid.append(...(control(key, name) || []));
    body.append(grid);
    if (part.apiProfiles) {
      const manage = button("API profiles…", "Add, change or pick a connection to an outside LLM", () => openProfiles(applyApiProfile));
      manage.style.cssText += ";margin-top:6px;align-self:flex-start";
      body.append(manage);
    }
    if (part.more) {
      const rest = element("div", GRID + ";margin-top:5px");
      for (const [key, name] of part.more) rest.append(...(control(key, name) || []));
      rest.style.display = "none";
      const toggle = button("More", "Settings that rarely need changing", () => {
        const open = rest.style.display === "none";
        rest.style.display = open ? "grid" : "none";
        toggle.textContent = open ? "Less" : "More";
      });
      toggle.style.marginTop = "6px";
      body.append(toggle, rest);
    }
    if (part.title === "Second pass sampling") painters.push(() => { elsewhere.textContent = get("upscale", "enabled") ? "" : "The second pass is off."; });
    if (part.from) painters.push(() => {
      const holder = part.from.map((key) => upstream(key)).find(Boolean);
      elsewhere.textContent = holder ? `Set on the "${holder.title}" node before the Director.` : "";
      body.style.display = holder ? "none" : "";
    });
    settingsPage.append(box);
  }
  afterSet["writer.api_profile"] = () => applyApiProfile(get("writer", "api_profile"));
  void listApiProfiles();
  const profilesChanged = ({ detail }) => {
    if (detail.renamed && get("writer", "api_profile") === detail.renamed) set("writer", "api_profile", detail.saved);
    listApiProfiles(detail);
  };
  window.addEventListener(CHANGED, profilesChanged);

  settingsFull.append(element("div", "font:600 14px sans-serif", { textContent: "Director settings" }), settingsNav, settingsBody);

  const heading = (words) => element("div", "font:600 12px sans-serif;margin-top:4px", { textContent: words });
  const note = (words) => element("div", HINT, { textContent: words });
  function area(value, placeholder, height, change, field = "") {
    const input = element("textarea", FIELD + `;height:${height}px;min-height:${Math.min(height, 44)}px;resize:vertical;flex:none;line-height:1.45`, { value: value || "", placeholder });
    if (field) input.dataset.field = field;
    input.addEventListener("input", () => { change(input.value); redrawTimeline(); });
    return input;
  }
  function row(label, input) {
    const grid = element("div", GRID);
    grid.append(element("label", "opacity:.85", { textContent: label }), input);
    return grid;
  }
  function choice(value, options, change) {
    const input = element("select", FIELD);
    for (const [key, label] of options) input.append(new Option(label, key));
    input.value = value;
    input.addEventListener("change", () => { change(input.value); refresh(); });
    return input;
  }
  function number(value, step, change, placeholder = "") {
    const input = element("input", FIELD, { type: "number", min: 0, step, value, placeholder });
    input.addEventListener("change", () => { change(input.value === "" ? null : Number(input.value)); refresh(); });
    return input;
  }
  function tick(label, checked, change) {
    const holder = element("label", "display:flex;gap:6px;align-items:center;cursor:pointer");
    const input = element("input", "", { type: "checkbox", checked });
    input.addEventListener("change", () => { change(input.checked); refresh(); });
    holder.append(input, label);
    return holder;
  }

  function partPage(model, index) {
    const part = model.parts[index], span = model.spans[index];
    const page = [heading(`Clip ${index + 1} of ${model.parts.length}`),
      note(`${clock(span.start / FPS)} to ${clock((span.start + span.frames) / FPS)} · ${partMode(model, index)}${span.overlap ? ` · replays ${(span.overlap / FPS).toFixed(1)} s of what came before` : ""}`),
      note(automatic() ? "Each run plans the clips anew from its seed. To change what happens here, change the video prompt, or tick a question to correct the plan or a prompt while it runs." : "Every clip of an edited video uses the same prompt.")];
    if (part.text) page.push(heading("Planned in the last run"), note(part.text));
    // the running part's prompt arrives as it goes to the model; the saved one once the run is over
    const live = state.livePrompts?.[index], used = live || state.prompts[index];
    if (used) {
      const box = element("details", "", { open: Boolean(live) });
      box.append(element("summary", "cursor:pointer", { textContent: live ? "Full prompt sent to the model in this run" : "Prompt used in the last run" }),
        element("textarea", FIELD + ";height:180px;margin:6px 0", { value: used, readOnly: true }));
      page.push(box);
    }
    return page;
  }

  function clipPage(model, clip) {
    const item = model.assets.find((entry) => entry.id === clip.asset);
    const update = (changes) => commit({ clips: read().clips.map((entry) => (entry.id === clip.id ? { ...entry, ...changes } : entry)) });
    const page = [heading(`${KINDS[item.kind][0]} on the timeline: ${item.name}`)];
    if (clip.use !== "continue") page.push(row("starts at (s)", number(Number(clip.start.toFixed(3)), 0.1, (value) => update({ start: value || 0 }))));
    if (clip.track === "picture") {
      const total = model.spans.reduce((sum, span) => sum + span.frames, 0) / FPS;
      const index = partAt(model.spans, Math.round(clip.start * FPS)), span = model.spans[index];
      const buttons = element("div", "display:flex;gap:5px;flex-wrap:wrap");
      buttons.append(button("Start of part", "", () => actions.changeClip(clip.id, { start: span.start / FPS })),
        button("End of part", "", () => actions.changeClip(clip.id, { start: (span.start + span.frames - 1) / FPS })),
        button("End of video", "", () => actions.changeClip(clip.id, { start: total - 1 / FPS })));
      page.push(buttons, note("The video shows this picture at this moment. At the start or end of a part it is that part's first or last frame."));
    } else {
      page.push(row("length (s)", number(Number(clip.length.toFixed(3)), 0.1, (value) => update({ length: Math.max(0.25, value || 0.25) }))),
        row("skips (s) of file", number(Number((clip.trim || 0).toFixed(3)), 0.1, (value) => update({ trim: value || 0 }))));
      if (clip.track === "video") {
        page.push(row("use", choice(clip.use || "guide", [["guide", "follow it at this moment"], ["continue", "go on from it (starts the video)"]],
          (value) => update(value === "continue" ? { use: value, start: 0 } : { use: value }))));
        if (clip.use !== "continue") page.push(tick("Its sound too", clip.sound !== false, (value) => update({ sound: value })));
        page.push(note(clip.use === "continue" ? "Part 1 continues from the end of this stretch." : "The video follows these frames here. Short stretches (1 to 2 s) work best."));
      } else {
        page.push(row("use", choice(clip.use || "guide", [["guide", "the model performs to it"], ["exact", "play it as it is"]], (value) => update({ use: value }))),
          note("Both let the model hear it here. “Play it as it is” also puts the file's own sound over the finished video."));
      }
    }
    page.push(row("description", element("input", FIELD, { value: item.description || "", placeholder: "what it holds, for the writer", onchange: (event) => {
      const assets = read().assets;
      assets.find((entry) => entry.id === item.id).description = event.target.value;
      commit({ assets });
      refresh();
    } })), button("Remove from the timeline", "", remove));
    return page;
  }

  /** The pictures the last run of this scene gave the model. They stay with the workflow, so a reload still shows them. */
  function usedPictures() {
    const kept = node.properties?.samuraiforgePictures;
    return kept?.scene === (scene().name || "") ? kept.pictures : [];
  }

  /** A person's pictures: each can be switched off, described or taken out. */
  function pictureSet(item, update) {
    const box = element("div", "display:grid;grid-template-columns:repeat(auto-fill,minmax(92px,1fr));gap:6px");
    // read anew each time: a note typed since this page was drawn is not in `item`
    const held = () => read().assets.find((entry) => entry.id === item.id).pictures;
    const change = (index, changes, key) => update({ pictures: held().map((entry, at) => (at === index ? { ...entry, ...changes } : entry)) }, key);
    const used = usedPictures().filter((picture) => picture.asset === item.id);
    item.pictures.forEach((entry, index) => {
      const taken = used.find((picture) => picture.file === entry.file);
      const tile = element("div", "position:relative;display:flex;flex-direction:column;gap:3px;min-width:0");
      const face = element("img", `width:100%;height:92px;object-fit:cover;border-radius:5px;cursor:pointer;opacity:${entry.on === false ? 0.3 : 1}${taken ? `;outline:3px solid ${USED};outline-offset:-3px` : ""}`, { src: viewUrl(entry.file), loading: "lazy", title: `${entry.file}${taken ? `\nThe last run used it as picture ${taken.number}${taken.view ? `: ${taken.view}` : ""}` : ""}\nClick to ${entry.on === false ? "use it again" : "leave it out"}` });
      face.addEventListener("click", () => { change(index, { on: entry.on === false }); drawInspector(read()); });
      const pin = button(entry.pin ? "★" : "☆", "Always use this picture; the others fill the slots that are left", () => { change(index, { pin: !entry.pin }); drawInspector(read()); }, BUTTON + ";position:absolute;top:3px;left:3px;padding:0 6px");
      const out = button("×", "Take this picture out of the set; the file stays", () => {
        const pictures = held().filter((_, at) => at !== index);
        update({ pictures, file: (pictures[0] || item).file });
        drawInspector(read());
      }, BUTTON + ";position:absolute;top:3px;right:3px;padding:0 6px");
      if (taken) tile.append(element("span", `position:absolute;top:71px;left:3px;padding:1px 6px;border-radius:4px;background:${USED};color:#000;font:600 11px sans-serif;pointer-events:none;z-index:1`, { textContent: `used · ${taken.number}` }));
      tile.append(face, pin, out, element("input", FIELD + ";padding:3px 5px;font-size:11px", { value: entry.note || "", placeholder: "seen by the writer", title: "What it shows, such as: from behind, full body, red coat. Empty: the writer looks at it",
        oninput: (event) => change(index, { note: event.target.value }, `note${item.id}${index}`) }));
      box.append(tile);
    });
    takesPictures(box, item.id);
    return box;
  }

  function personPage(item, update, name) {
    const used = item.pictures.filter((entry) => entry.on !== false).length;
    const choice = (value, options, change) => {
      const list = element("select", FIELD);
      list.append(...options.map(([key, label]) => new Option(label, key)));
      list.value = String(value);
      list.addEventListener("change", () => change(list.value));
      return list;
    };
    const saveIt = async () => {
      try {
        const now = read().assets.find((entry) => entry.id === item.id);
        const { person, went } = await savePerson({ name: now.name, description: now.description || "", pictures: now.pictures.map(({ file, note: shows, pin }) => ({ file, note: shows, pin })) });
        const pictures = now.pictures.map((entry) => ({ ...entry, file: went[entry.file] }));
        update({ saved: person.name, name: person.name, pictures, file: (pictures[0] || now).file });
        drawInspector(read());
        say(`Saved to input/people/${person.name}.`);
      } catch (error) { say(error.message); }
    };
    const again = async () => {
      const person = (await savedPeople()).find((entry) => entry.name === item.saved);
      if (person?.pictures.length) usePerson(person); else say(`${item.saved} is not among the saved people any more.`);
    };
    return [heading(`Person: ${used} of ${item.pictures.length} pictures switched on`), row("name", name),
      note("Call them by this name in your prompt. Mix angles, distances and clothes: the writer looks at every picture and picks the ones this video needs."),
      row("picture slots", choice(item.slots || "", [["", "share evenly"], ["random", "random share each run"], ...Array.from({ length: LIMITS.image }, (_, index) => [index + 1, `${index + 1}`])], (value) => update({ slots: value }))),
      row("which pictures", choice(item.pick || "", [["", "the best for this video"], ["random", "random each run (★ always)"]], (value) => update({ pick: value }))),
      ...(usedPictures().some((picture) => picture.asset === item.id) ? [note("Outlined: the pictures the last run used, with their number.")] : []),
      pictureSet(item, update), button(item.saved ? "Save changes to this saved person" : "Save this person for other workflows", "Copies the pictures to input/people under this name, with the description, notes and stars", saveIt),
      ...(item.saved ? [button("Load the saved pictures again", "Brings in pictures added to this person since", again)] : []), button("+ Add pictures…", "Or drop them on the pictures above", () => pickPictures(item.id)),
      heading("Description"), area(item.description, "What to keep about this person in every picture. Clothes come from your prompt.", 80, (value) => update({ description: value }, `about${item.id}`)),
      tick("Enabled", item.enabled !== false, (value) => update({ enabled: value })),
      heading("What the model sees of them"), cropButtons(item), button("Delete person", "Removes the set; the picture files stay", remove)];
  }

  function assetPage(model, item) {
    const index = model.assets.findIndex((entry) => entry.id === item.id);
    const update = (changes, key = "") => {
      const { assets, parts } = read();
      const old = assets[index].name;
      Object.assign(assets[index], changes);
      // parts that picked references by name follow a rename
      if ("name" in changes) for (const part of parts) if (part.refs) part.refs = part.refs.map((name) => (name === old ? changes.name : name));
      commit({ assets, parts }, key);
      drawLibrary(read());
    };
    const name = element("input", FIELD, { value: item.name, oninput: (event) => update({ name: event.target.value }, `name${item.id}`) });
    if (item.pictures) return personPage(item, update, name);
    const preview = element(item.kind === "image" ? "img" : item.kind, "width:100%;max-height:150px;object-fit:contain;flex:none", { src: viewUrl(item.file), controls: item.kind !== "image" });
    const cropping = item.kind === "image" ? [button("Crop by hand…", "Cut the picture yourself; a cut copy is saved next to the original and used here", async () => {
      const path = await cropImage(item.file);
      if (path) update({ file: path, original: item.original ?? item.file });
      drawInspector(read());
    }), ...(item.original ? [button("Back to the uncropped picture", item.original, () => { update({ file: item.original, original: undefined }); drawInspector(read()); })] : [])] : [];
    const swap = button(`Replace ${KINDS[item.kind][0].toLowerCase()}…`, "Put another file here; name, description and place stay", () => replaceAsset(item.id));
    const more = item.kind === "image" && item.ref !== false ? [button("Add more pictures of this person…", "Makes this a person with many pictures: other angles, distances and clothes", () => {
      update({ pictures: [{ file: item.file, note: "", on: true }], original: undefined });
      drawInspector(read());
      pickPictures(item.id);
    })] : [];
    const page = [heading(`${KINDS[item.kind][0]} asset`), preview, swap, ...more, ...cropping, row("name", name), heading("Description"),
      area(item.description, "What it shows or sounds like: who this is, what to keep. The prompt and the writer use it.", 80, (value) => update({ description: value }, `about${item.id}`)),
      tick("Reference for the whole video", item.ref !== false, (value) => update({ ref: value })),
      tick("Enabled", item.enabled !== false, (value) => update({ enabled: value })),
      button("Put on the timeline at the playhead", "", () => actions.place(item.id, state.playhead))];
    if (item.kind === "image" && item.ref !== false) page.push(heading("What the model sees of it"), cropButtons(item));
    page.push(element("div", `${HINT};font-family:monospace;word-break:break-all`, { textContent: item.file }), button("Delete asset", "Removes it and its clips", remove));
    return page;
  }

  function videoPage() {
    const notes = (name, placeholder, height) => area(get("notes", name) === "N/A" ? "" : get("notes", name), placeholder, height, (value) => set("notes", name, value || (name === "music" ? "N/A" : "")));
    // who is who, the look and the place are worked out by the prompt writer when the video runs; the field below only adds to that
    // the last run's story stays with the workflow, so the tab is not empty after a reload; it is only shown, never sent
    const kept = node.properties?.samuraiforgeStory, last = state.plan ? { story: state.plan.plan_story, soundscape: state.plan.soundscape, music: state.plan.music, script: auto().script || "" }
      : kept?.scene === (scene().name || "") ? kept : null, stale = last && last.script !== (auto().script || "");
    const heard = (name) => (last?.[name] && last[name] !== "N/A" && !String(get("notes", name) || "").replace("N/A", "") ? [note(`The writer's on the last run: ${last[name]}`)] : []);
    return [heading("Story: written by the prompt writer on each run"),
      ...(stale ? [note("Of the last run, before the prompt changed. The next run writes it again.")] : []),
      note(last?.story || (last ? "One clip, written straight from your words: no story was planned." : "Not written yet: the writer works it out from your prompt when the video runs.")),
      heading("Your own additions (optional)"),
      area(text("story"), "Leave empty. Only for something every clip must keep that your prompt does not say.", 60, (value) => { remember("story"); put("story", value); }),
      heading("Soundscape"), ...heard("soundscape"), notes("soundscape", "Empty: the writer picks the sounds of the place. Yours goes under every part.", 52),
      heading("Music"), ...heard("music"), notes("music", "Empty: no score.", 40)];
  }

  const infoPage = () => {
    const out = [heading("Plan of the last run"), note(state.plan?.plan_story || "None."),
      heading("Settings"), note(JSON.stringify({ seed: text('seed'), auto: { seconds: auto().seconds, clips: wanted().count }, run: section('run') }, null, 1))];
    (state.plan?.parts || []).forEach((part, index) => out.push(note(`Clip ${index + 1}: ${part.text || "(empty)"}`)));
    return out;
  };

  const tabs = element("div", "display:flex;gap:4px;padding:7px;flex:none");
  const page = element("div", "flex:1;min-height:0;overflow:auto;display:flex;flex-direction:column;gap:6px;padding:0 8px 8px");
  inspector.append(tabs, page);
  let behind = false;
  page.addEventListener("focusout", (event) => { if (behind && !page.contains(event.relatedTarget)) setTimeout(() => drawInspector(read())); });
  function drawInspector(model) {
    tabs.replaceChildren(...[["inspect", "Selected"], ["video", "Story and sound"], ["info", "Prompts & plan"]].map(([id, label]) =>
      button(label, "", () => { state.tab = id; typing = ""; refresh(); }, BUTTON + (state.tab === id ? ON : ""))));
    const kept = page.dataset.shows;
    const selected = state.selected;
    const shows = state.tab + JSON.stringify(selected);
    // what you are typing in is not taken away under your hands; it is drawn anew once you leave it
    behind = kept === shows && page.contains(document.activeElement) && document.activeElement.matches("textarea:not([readonly]), input:not([type=checkbox]):not([type=number])");
    if (behind) return;
    const top = kept === shows ? page.scrollTop : 0;
    // the setting controls are kept, the other pages are built for what is selected
    const settingControls = painters.length;
    let content;
    if (state.tab === "video") content = videoPage();
    else if (state.tab === "info") content = infoPage();
    else if (selected?.type === "part" && model.parts[selected.index]) content = partPage(model, selected.index);
    else if (selected?.type === "clip" && model.clips.some((clip) => clip.id === selected.id)) content = clipPage(model, model.clips.find((clip) => clip.id === selected.id));
    else if (selected?.type === "asset" && model.assets.some((item) => item.id === selected.id)) content = assetPage(model, model.assets.find((item) => item.id === selected.id));
    else content = [note("Click a part, a clip or an asset to edit it.")];
    page.replaceChildren(...content);
    paint();
    painters.length = settingControls;
    page.dataset.shows = shows;
    page.scrollTop = top;
  }

  function describe(model) {
    const values = ["width", "height", "aspect", "megapixels", "orientation", "divisible_by"].map((name) => ({ name, value: get("format", name) }));
    const size = shapeFrom() ? `shape of ${shapeFrom()}` : h3Size(upstream("format") || { widgets: values, inputs: [] }).split("\n")[0];
    const total = model.spans.reduce((sum, span) => sum + span.frames, 0) / FPS;
    const referenced = model.assets.some((item) => item.ref !== false && item.enabled !== false);
    summary.textContent = `${model.parts.length} part${model.parts.length === 1 ? "" : "s"} · ${total.toFixed(1)} s · ${referenced ? "reference model" : "video model"} · ${size}${(upstream("upscale")?.widgets.find((entry) => entry.name === "enabled")?.value ?? get("upscale", "enabled")) ? " + second pass" : ""}`;
  }
  function redrawTimeline() {
    const model = read();
    track.render(model);
    show(model);
    describe(model);
  }
  function refresh() {
    const source = mode() === "edit" && json("items", []).find((item) => item.role === "source" && item.enabled !== false);
    const seconds = source && (source.keep ? keptSeconds(source.keep) : state.durations[source.file]);
    if (seconds && !(Math.abs(Number(auto().seconds) - seconds) <= 0.01)) set("auto", "seconds", Math.round(seconds * 100) / 100);
    const model = read();
    state.playhead = Math.min(state.playhead, model.spans.reduce((sum, span) => sum + span.frames, 0) / FPS);
    for (const item of model.assets) measure(item, state.durations, lengthKnown);
    const settingsOpen = state.centre === "settings";
    for (const [key, control] of viewTabs) control.style.cssText = `${BUTTON};font-size:13px;padding:5px 14px${key === viewNow() ? ON : ""}`;
    // each tab takes the whole node width: the live view is only the monitor, and the assets, the inspector
    // and the writing pane belong to the two authoring tabs
    const liveOnly = !settingsOpen && state.view === "live";
    library.style.display = liveOnly ? "none" : "";
    writing.style.display = state.centre === "write" && !liveOnly ? "flex" : "none";
    inspector.style.display = liveOnly ? "none" : "flex";
    upper.style.gridTemplateColumns = liveOnly ? "minmax(0,1fr)" : "minmax(230px,300px) minmax(0,1fr) minmax(340px,480px)";
    monitor.style.gridColumn = liveOnly ? "1" : "";
    if (settingsOpen && settingsBody.firstChild !== settingsPage) settingsBody.replaceChildren(settingsPage);
    const gated = !scene().name || state.starting;
    upper.style.display = settingsOpen || gated ? "none" : "grid";
    timelineBar.style.display = settingsOpen || gated ? "none" : "flex";
    track.root.style.display = settingsOpen || gated ? "none" : "";
    settingsFull.style.display = settingsOpen && !gated ? "flex" : "none";
    toolbar.style.display = footer.style.display = gated ? "none" : "flex";
    writing.style.flex = "1";
    monitor.style.display = state.centre === "write" && !liveOnly ? "none" : "flex";
    monitor.style.flex = "1";
    paintWriting(model);
    if (document.activeElement !== runName) runName.value = get("run", "run_name") || "";
    paintScene(model);
    drawLibrary(model);
    drawInspector(model);
    redrawTimeline();
  }

  // model profiles write these settings as if they sat on nodes of their own
  node.samuraiforgeSettings = Object.entries(PROFILED).map(([key, names]) => ({
    comfyClass: SOURCE[key], inputs: [],
    widgets: names.map((name) => ({
      name, get type() { return spec(key, name)?.options ? "combo" : "number"; }, options: { get values() { return spec(key, name)?.options; } },
      get value() { return get(key, name); }, set value(next) { set(key, name, next); }, callback: () => refresh(),
    })),
    // a profile made for one pass, or for two, switches the second one
    secondPass(on) {
      secondPass(on);
      refresh();
    },
  }));

  for (const name of STORED) {
    const stored = widget(node, name);
    if (!stored) continue;
    stored.hidden = true;
    stored.computeSize = () => [0, -4];
    stored.options = { ...(stored.options || {}), hidden: true };
    if (stored.element) stored.element.style.display = "none";
  }
  // ComfyUI shows a run's text in a widget it adds under the panel, which squeezes the timeline and leaves an empty strip:
  // the Director says it on its own status line, and the widget takes no room
  const hideRunText = () => {
    for (const entry of node.widgets || []) {
      if (entry.type !== "progressText" || entry.hidden) continue;
      entry.hidden = true;
      entry.options = { ...(entry.options || {}), hidden: true };
      entry.computeSize = () => [0, -4];
      if (entry.element) entry.element.style.display = "none";
      node.setDirtyCanvas(true, true);
    }
  };
  hideRunText();
  node.addDOMWidget("director", "samuraiforge_v2", frame, { serialize: false, getMinHeight: () => 980 });
  // the timeline is fitted to its width, which is only known once the node is on screen
  const sized = new ResizeObserver(() => { if (node.graph && !state.zoom && track.width()) redrawTimeline(); });
  sized.observe(root);
  // a run reports while you work on the next one: only what shows the run is drawn again
  function runNews() {
    redrawTimeline();
    if (state.tab === "info" || (state.tab === "inspect" && state.selected?.type === "part")) drawInspector(read());
  }
  const self = {
    node,
    // the run's own lines go to the Run log, not over the toolbar
    said(words) {
      if (!state.runLog.at(-1)?.endsWith(`  ${words}`)) state.runLog.push(`${new Date().toLocaleTimeString()}  ${words}`);
      requestAnimationFrame(hideRunText);
      if (state.view === "live" && state.previewPane === "log") show(read());
    },
    load() {
      past.length = future.length = 0;
      listedFor = null;
      state.selected = { type: "part", index: 0 };
      state.playhead = 0;
      state.plan = null;
      dropSavedPlan();
      moveConnection();
      refresh();
    },
    prompts(list) { state.prompts = list; runNews(); },
    // what the sidebar chat reads and writes: the idea box and the lengths under it
    brief() {
      return { mode: mode() || "auto", edit: mode() === "edit" ? editKind() : "", ...wanted(), template: get("writer", "writer_preset") || "auto", setup: setup(),
        negative: get("notes", "negative") || "", negativeTo: get("notes", "negative_goes_to") || "writer and encoder",
        slots: (SLOTS[mode()] || []).filter(([role]) => role !== "identity" || mode() !== "edit" || editKind() !== "vfx").map(([role, kind, label]) => ({ role, kind, label, filled: json("items", []).some((item) => item.role === role && item.enabled !== false) })),
        placed: (section("timeline").clips || []).map((clip) => ({ ...clip, number: json("items", []).findIndex((item) => item.id === clip.asset) + 1 })) };
    },
    /** Every setting the panels offer, as the chat reads and sets them: like a widget, with its section, its id and what it means. */
    options() {
      const list = [];
      const own = (group, name, tooltip, value, write, values) => list.push({ group, name, tooltip, value, write, options: { values }, shown: true });
      const flag = (group, name, tooltip, key, usual) => own(group, `${key}.${name}`, tooltip, section(key)[name] ?? usual, (value) => set(key, name, value));
      const picked = passPicked(), fixed = mode() === "edit";
      if (!fixed) own("Size and length", "size.aspect", "The shape of the video. match input takes the shape of the first or last frame", shapeFrom() ? MATCH : get("format", "aspect"), setAspect, [...(FRAME_SHAPE[mode()] ? [MATCH] : []), ...RATIOS, "custom"]);
      own("Size and length", "size.passes", "Megapixels of the first pass and of the finished video; more is sharper and slower. single pass only renders straight at size.first_mp, custom takes both by hand", picked, setPasses, PASSES.map(([key]) => key));
      if (picked === "custom" || picked === "single pass only") list.push({ group: "Size and length", name: "size.first_mp", tooltip: picked === "custom" ? "Megapixels of the first pass" : "Megapixels of the video", value: Number(get("format", "megapixels")), write: (value) => set("format", "megapixels", value), options: { min: 0.05, max: 8 }, shown: true });
      if (picked === "custom") list.push({ group: "Size and length", name: "size.second_mp", tooltip: "Megapixels of the finished video", value: Number(get("upscale", "megapixels")), write: (value) => set("upscale", "megapixels", value), options: { min: 0.05, max: 16 }, shown: true });
      for (const part of SECTIONS) {
        for (const [key, name] of part.fields) {
          const info = spec(key, name), id = `${key}.${name}`;
          if (!info || ["format.sizing", "format.megapixels", "format.aspect"].includes(id) || /_path$/.test(name)) continue;
          const holder = upstream(key), choices = CHOICES[id];
          list.push({ group: part.title, name: id, label: LABELS[id], whole: info.type === "INT", value: get(key, name), shown: SHOWN[id]?.(get) ?? true, elsewhere: holder?.title,
            tooltip: [info.tip, choices && choices.map(([value, words]) => `${value}: ${words}`).join(", ")].filter(Boolean).join(" "),
            options: { values: choices ? choices.map(([value]) => value) : extraOptions[id] || info.options || undefined, min: info.settings.min, max: info.settings.max },
            write: (value) => { set(key, name, value); afterSet[id]?.(); } });
        }
      }
      own("Story and sound", "story", "Holds for every clip: who is who, the look, the place. Call references by their names", text("story"), () => { throw new Error("The story field is the user's own and is not written by the chat. Who is who, the look and the place go into the video idea, with set_video."); });
      own("Story and sound", "notes.soundscape", "The sounds of the place, under every clip", get("notes", "soundscape") || "", (value) => set("notes", "soundscape", value));
      own("Story and sound", "notes.music", "Music that is not in the scene; N/A is none", get("notes", "music") || "N/A", (value) => set("notes", "music", value || "N/A"));
      own("Story and sound", "notes.negative_goes_to", "Who reads the negative", get("notes", "negative_goes_to") || "writer and encoder", (value) => set("notes", "negative_goes_to", value), ["writer and encoder", "encoder only", "writer only"]);
      list.push({ group: "Run", name: "seed", tooltip: "The first clip's seed; the same seed and idea keep the same plan", value: Number(text("seed")) || 0, whole: true, write: (value) => put("seed", value), options: { min: 0, max: Number.MAX_SAFE_INTEGER }, shown: true });
      own("Run", "seeds.writer", "The writer's own seed: the same one keeps the plan and prompts while the video seed changes; empty follows the video seed", section("seeds").writer || "", (value) => set("seeds", "writer", String(value).replace(/\D/g, "")));
      own("Run", "seeds.second_pass", "The second pass's own seed; empty is the video seed plus 7", section("seeds").second_pass || "", (value) => set("seeds", "second_pass", String(value).replace(/\D/g, "")));
      own("Run", "run.run_name", "The finished clips of a run are kept under this name and reused when it runs again; empty keeps none", get("run", "run_name") || "", (value) => set("run", "run_name", value));
      flag("Questions during a run", "ask_plan", "The run waits and asks the user about the plan before anything renders", "auto", false);
      flag("Questions during a run", "ask_prompts", "The run waits and asks about each prompt before its clip renders", "auto", false);
      flag("Questions during a run", "review", "The run waits and asks about each finished clip", "run", false);
      flag("Questions during a run", "chat_check", "A model checks the plan and prompts before they are used", "auto", false);
      flag("Questions during a run", "skip_single", "With one clip no plan is made first", "auto", false);
      flag("Questions during a run", "raw", "One clip only: the video model gets the user's text as typed, without plan or writer", "auto", false);
      if (fixed) {
        if (["vfx", "style"].includes(editKind())) flag("Edit", "edit_writer", "The writer watches the video and words the full instruction from the idea; off sends the idea as typed", "auto", true);
        list.push({ group: "Edit", name: "auto.edit_clips", tooltip: "Into how many clips the edited video is cut; 0 picks it by length", value: Number(auto().edit_clips) || 0, whole: true, write: (value) => set("auto", "edit_clips", value), options: { min: 0, max: 200 }, shown: true });
      }
      return list;
    },
    modes: MODES.map(([key, label, about]) => ({ key, label, about })),
    limits: LIMITS,
    setMode(key, kind) {
      state.plan = null;
      set("scene", "mode", key);
      if (kind) set("scene", "swap", kind);
      refresh();
    },
    /** Puts an asset on the timeline, moves or changes it there, or takes it off. */
    place(number, { at, length: long, skip, use, off }) {
      const model = read(), item = model.assets[number - 1], old = model.clips.find((clip) => clip.asset === item.id);
      if (off) {
        commit({ clips: model.clips.filter((clip) => clip.asset !== item.id) });
        refresh();
        return null;
      }
      const clip = old && at === undefined ? { ...old } : { ...clipFor(item, Number(at) || 0, model), ...(old ? { id: old.id, use: old.use } : {}) };
      if (clip.track !== "picture") {
        if (Number(long) > 0) clip.length = Math.max(0.25, Number(long));
        if (Number(skip) >= 0) clip.trim = Number(skip);
        if (use) clip.use = use;
        if (clip.use === "continue") clip.start = 0;
      }
      commit({ clips: [...model.clips.filter((entry) => entry !== old), clip] });
      refresh();
      return clip;
    },
    // the saved scenes, for the chat
    works: {
      kind: "scene", folder: "scenes", name: () => scene().name || "",
      list: sceneList,
      async start({ name, mode: chosen, keep }) {
        const kept = await keepScene();
        if (keep) set("run", "run_name", "");
        if (!await startScene(name, chosen || mode() || "t2v", keep)) throw new Error("The new scene could not be saved.");
        return kept;
      },
      async open(name) {
        const kept = await keepScene();
        await openScene(name, false);
        return kept;
      },
      async save() {
        if (await saveScene() || (outdated && await saveCopy())) return;
        throw new Error(sceneStatus.textContent || "There is no open scene to save.");
      },
    },
    removeAsset(id) {
      const model = read();
      commit({ assets: model.assets.filter((item) => item.id !== id), clips: model.clips.filter((clip) => clip.asset !== id) });
      refresh();
    },
    setIdea({ script: idea, seconds, count: clips, negative }) {
      state.plan = null;
      if (idea !== undefined) set("auto", "script", String(idea));
      if (negative !== undefined) set("notes", "negative", String(negative));
      // a new length alone keeps the clips about as long as they are
      const now = wanted(), total = Number(seconds) || now.seconds;
      if (seconds !== undefined || clips !== undefined) setLengths(total, Number(clips) || clipCount(total, now.slice));
      refresh();
    },
    autosave() { if (scene().name && scene().autosave !== false) saveScene(true); },
    result(url) { state.result = url; show(read()); },
    clearLive() {
      state.clip = null;
      clipVideo.pause();
      clipVideo.removeAttribute("src");
      clipVideo.style.display = "none";
      state.live = [];
      state.liveLoras = [];
      state.runLog = [];
      state.livePrompts = [];
    },
    // a finished part: its card in the clips pane, and played at once while the
    // next part is being written and sampled
    clip(detail) {
      const video = detail.video;
      const url = api.apiURL(`/view?${new URLSearchParams({ filename: video.filename, subfolder: video.subfolder, type: video.type })}`);
      (state.live = state.live || [])[detail.index] = url;
      runNews();
    },
    loras(detail) {
      (state.liveLoras = state.liveLoras || [])[detail.index] = detail.loras;
      runNews();
    },
    prompt(detail) {
      (state.livePrompts = state.livePrompts || [])[detail.index] = detail.text;
      runNews();
    },
    started(detail) {
      self.clearLive();
      node.properties = { ...node.properties, samuraiforgePictures: { scene: scene().name || "", pictures: detail.pictures || [] } };
      runNews();
      if (state.tab === "inspect" && state.selected?.type === "asset") drawInspector(read());
    },
    // the plan this run uses, shown until the next one; nothing of it is saved
    planned(detail) {
      state.plan = detail;
      node.properties = { ...node.properties, samuraiforgeStory: { scene: scene().name || "", script: auto().script || "", story: detail.plan_story || "", soundscape: detail.soundscape || "", music: detail.music || "" } };
      if (state.selected?.type === "part") state.selected = { type: "part", index: 0 };
      runNews();
    },
  };
  directors.add(self);
  const connected = node.onConnectionsChange;
  node.onConnectionsChange = function () { const result = connected?.apply(this, arguments); requestAnimationFrame(refresh); return result; };
  const removed = node.onRemoved;
  node.onRemoved = function () { stop(); window.removeEventListener(CHANGED, profilesChanged); window.removeEventListener(PROFILES_SHOWN, paintProfile); sized.disconnect(); document.removeEventListener("keydown", escape, true); overlay?.remove(); directors.delete(self); return removed?.apply(this, arguments); };
  refresh();
  return self;
}

// the server keeps the last sampling frames past a page refresh; the Result Preview node must not replay them
const resetLiveStore = () => api.fetchApi("/samuraiforge/live/clear", { method: "POST" }).catch(() => {});

app.registerExtension({
  name: "Samurai Forge.V2Director",
  async init() {
    try { Object.assign(definitions, await (await api.fetchApi("/samuraiforge/director/fields")).json()); } catch { /* the panel shows what it can */ }
  },
  setup() {
    // a finished, failed or stopped run leaves no sampling frames behind; its parts stay until the next run
    const clearFrame = () => {
      resetLiveStore();
      // the preview encoder finishes its last job after the run reports success
      setTimeout(resetLiveStore, 1500);
    };
    api.addEventListener("execution_success", clearFrame);
    api.addEventListener("execution_error", clearFrame);
    api.addEventListener("execution_interrupted", clearFrame);
    // a refreshed page must not replay the previous run's sampling
    api.fetchApi("/queue").then((response) => response.json()).then((queue) => {
      if (!(queue.queue_running && queue.queue_running.length)) resetLiveStore();
    }).catch(() => resetLiveStore());
    const tell = async (detail, id, act) => {
      const graph = await graphOf(detail.prompt_id || undefined);
      for (const entry of directors) if (String(entry.node.id) === String(id) && inGraph(entry.node, graph)) act(entry);
    };
    for (const [event, method] of [["plan", "planned"], ["clip", "clip"], ["loras", "loras"], ["prompt", "prompt"], ["director_run", "started"]]) {
      api.addEventListener(`samuraiforge.v2.${event}`, ({ detail }) => tell(detail, detail.node, (entry) => entry[method](detail)));
    }
    api.addEventListener("progress_text", ({ detail }) => tell(detail, detail.nodeId, (entry) => entry.said(detail.text)));
    api.addEventListener("execution_start", async ({ detail }) => {
      resetLiveStore();
      // only the workflow that runs saves its scene: another tab may hold an older copy of it
      const graph = await queuedFrom(detail?.prompt_id);
      for (const entry of directors) if (inGraph(entry.node, graph)) entry.autosave();
    });
    api.addEventListener("executed", async ({ detail }) => {
      const graph = await graphOf(detail.prompt_id), source = graph && graph.getNodeById(Number(detail.node));
      for (const entry of directors) {
        if (detail.output?.samuraiforge_prompts && source === entry.node) entry.prompts(detail.output.samuraiforge_prompts);
        const saved = source?.comfyClass === SAVE && inGraph(entry.node, graph) && detail.output?.images?.[0];
        if (saved) entry.result(api.apiURL(`/view?${new URLSearchParams({ filename: saved.filename, subfolder: saved.subfolder, type: saved.type })}`));
      }
    });
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      this.samuraiforgeDirector = director(this);
      this.setSize([Math.max(this.size[0], 1720), Math.max(this.size[1], 1160)]);
      return result;
    };
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      requestAnimationFrame(() => this.samuraiforgeDirector?.load());
      return result;
    };
  },
});

window.__pfDirectorLoaded = true;

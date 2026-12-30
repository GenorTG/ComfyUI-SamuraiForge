import { app } from "../../scripts/app.js";
import { upstreamNodes } from "./samuraiforge_v2_presets.js";
import { onScreen } from "./samuraiforge_runs.js";

const NODE = "SAMURAI_V2_IMAGE_FORMAT";
const MODEL = "SAMURAI_V2_IMAGE_MODEL";
const MODES = ["megapixels", "presets", "generic", "custom"];
const FAMILY_PREFIX = { krea2: "krea ", anima: "anima ", moss_image: "moss ", minimax_image: "minimax " };
const FAMILY_DEFAULT = "krea2";
const CLOSEST = "closest to input";
const RANDOM = "randomize";
const H3_NODE = "SAMURAI_V2_H3_FORMAT";
const H3_UPSCALE = "SAMURAI_V2_H3_UPSCALE_SETTINGS";
const H3_LATENT_UPSCALE = "SAMURAI_V2_H3_LATENT_UPSCALE";
const H3_REFERENCES = "SAMURAI_V2_H3_REFERENCES";
const H3_MODEL = "SAMURAI_V2_H3_MODEL";
const H3_DECODE = "SAMURAI_V2_H3_DECODE";
const H3_FIRST_PASS = "SAMURAI_V2_H3_FIRST_PASS_PREVIEW";

// name: width, height, aspect, orientation. The backend carries the same table; preset maths derives the megapixels.
const table = (rows) => Object.fromEntries(rows.map(([name, width, height, aspect, orientation]) =>
  [name, { width, height, aspect, orientation, megapixels: +(width * height / 1_000_000).toFixed(6) }]));
const PRESETS = table([
  ["krea square 1024x1024", 1024, 1024, "1:1", "landscape"],
  ["krea landscape 4:3 1152x864", 1152, 864, "4:3", "landscape"],
  ["krea portrait 4:3 864x1152", 864, 1152, "4:3", "portrait"],
  ["krea landscape 3:2 1200x800", 1200, 800, "3:2", "landscape"],
  ["krea portrait 3:2 800x1200", 800, 1200, "3:2", "portrait"],
  ["krea landscape 16:9 1344x768", 1344, 768, "16:9", "landscape"],
  ["krea portrait 16:9 768x1344", 768, 1344, "16:9", "portrait"],
  ["krea landscape 21:9 1456x624", 1456, 624, "21:9", "landscape"],
  ["anima square 1024x1024", 1024, 1024, "1:1", "landscape"],
  ["anima portrait 4:3 864x1152", 864, 1152, "4:3", "portrait"],
  ["anima landscape 4:3 1152x864", 1152, 864, "4:3", "landscape"],
  ["anima portrait 3:2 832x1248", 832, 1248, "3:2", "portrait"],
  ["anima landscape 3:2 1248x832", 1248, 832, "3:2", "landscape"],
  ["anima portrait 16:9 768x1344", 768, 1344, "16:9", "portrait"],
  ["anima landscape 16:9 1344x768", 1344, 768, "16:9", "landscape"],
  ["moss cover 1024x1536", 1024, 1536, "3:2", "portrait"],
  ["moss cover 4:3 960x1280", 960, 1280, "4:3", "portrait"],
  ["moss square 1024x1024", 1024, 1024, "1:1", "landscape"],
  ["moss spread 1536x1024", 1536, 1024, "3:2", "landscape"],
  ["moss spread 4:3 1280x960", 1280, 960, "4:3", "landscape"],
  ["moss cinema 16:9 1344x768", 1344, 768, "16:9", "landscape"],
  ["moss banner 21:9 1680x720", 1680, 720, "21:9", "landscape"],
  ["minimax square 2048x2048", 2048, 2048, "1:1", "landscape"],
  ["minimax landscape 4:3 2368x1760", 2368, 1760, "4:3", "landscape"],
  ["minimax portrait 4:3 1760x2368", 1760, 2368, "4:3", "portrait"],
  ["minimax landscape 3:2 2496x1664", 2496, 1664, "3:2", "landscape"],
  ["minimax portrait 3:2 1664x2496", 1664, 2496, "3:2", "portrait"],
  ["minimax landscape 16:9 2720x1536", 2720, 1536, "16:9", "landscape"],
  ["minimax portrait 16:9 1536x2720", 1536, 2720, "16:9", "portrait"],
  ["minimax square 1536x1536", 1536, 1536, "1:1", "landscape"],
  ["minimax square 1024x1024", 1024, 1024, "1:1", "landscape"],
]);
const GENERIC = table([
  ["generic square 512x512", 512, 512, "1:1", "landscape"],
  ["generic square 768x768", 768, 768, "1:1", "landscape"],
  ["generic square 1024x1024", 1024, 1024, "1:1", "landscape"],
  ["generic hd 1280x720", 1280, 720, "16:9", "landscape"],
  ["generic portrait hd 720x1280", 720, 1280, "16:9", "portrait"],
  ["generic large 1536x864", 1536, 864, "16:9", "landscape"],
  ["generic portrait large 864x1536", 864, 1536, "16:9", "portrait"],
]);

// whole generation recipes, set across the connected nodes: name, first pass MP, second pass MP (0 renders once), resize after decode, note.
const onePass = (size, note) => [`One pass ${size} MP`, size, 0, 1, note];
const twoPass = (first, second, note) => [`Two pass ${first} \u2192 ${second} MP`, first, second, 1, note];
// Each family gets the ways of rendering that work for it. Krea 2 gains from a second stage at twice the area; Anima smears in
// one, so it has none; MOSS and MiniMax H3 Image are best drawn straight at the final size, with a second stage as the exception.
const RECIPES = {
  krea2: [onePass(1), onePass(1.5), twoPass(1, 2), twoPass(1.5, 3)],
  anima: [onePass(1), onePass(1.5), onePass(2)],
  moss_image: [onePass(1), onePass(1.5), onePass(2), twoPass(1, 2, "one pass at the final size is the safer choice")],
  // MiniMax H3 Image is soft in fine detail when rendered small
  minimax_image: [
    onePass(4, "quickest; small background detail smears"), onePass(8), onePass(16, "crispest at 100%"), onePass(20),
    ["One pass 16 MP, resized to 4 MP", 16, 0, 0.5, "the decoded picture is shrunk; the cleanest small detail"],
    twoPass(8, 16, "one pass at the final size is the safer choice"),
  ],
};
// the fields of the second stage and of the two extras, each shown only while the switch it belongs to is on
const STAGE_FIELDS = ["refine_mode", "refine_steps", "refine_denoise", "stage2_start"];
const STAGE_FINE = { refine_sampler: "same as first pass", refine_scheduler: "same as first pass", refine_cfg: 0, refine_seed_mode: "+1", refine_seed: 0, refine_noise_correct: true };
// the MiniMax H3 Image checkpoint has six fixed sigma steps, so its recipes set the sampler too; other models keep their profile's
const sampled = (family, second) => ({ second_stage: second > 0, ...(family === "minimax_image" && {
  steps: 6, cfg: 1, sampler_name: "lcm", scheduler: "simple", denoise: 1,
  ...(second && { refine_steps: 3, refine_denoise: 0.5, refine_sampler: "same as first pass", refine_scheduler: "same as first pass", refine_cfg: 0, refine_seed_mode: "+1", refine_seed: 0 }) }) });
const enlarged = (first, second) => ({ method: "auto", mode: "percent simplified", percent: 100 * second / first });
const passes = (second, scale, first) => (second ? "second stage on" : "second stage off: Latent Upscale and Refine do not run")
  + (scale < 1 ? ` \u00b7 resized after decode to ${first * scale * scale} MP` : "");
const SAMPLING = "SAMURAI_V2_IMAGE_SAMPLING_SETTINGS";
const LATENT_UPSCALE = "SAMURAI_V2_IMAGE_LATENT_UPSCALE";
const DECODE = "SAMURAI_V2_IMAGE_DECODE";
const REFINE = "SAMURAI_V2_IMAGE_REFINE";

const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const typeOf = (node) => node.comfyClass || node.type;
function element(tag, props = {}) {
  // callers pass either props or a CSS text; a string is always style
  const node = document.createElement(tag);
  if (typeof props === "string") node.style.cssText = props;
  else Object.assign(node, props);
  return node;
}
function button(label, action) {
  const control = element("button", { textContent: label, type: "button" });
  control.addEventListener("click", action);
  return control;
}
function panel(node, name, minHeight = 100) {
  const frame = element("div");
  frame.style.cssText = "position:relative;width:100%;height:100%;min-width:0;overflow:hidden;contain:layout paint";
  const content = element("div");
  content.style.cssText = "position:absolute;inset:0;overflow:auto;display:flex;flex-direction:column;gap:5px;color:var(--input-text);font:12px sans-serif";
  frame.append(content);
  frame.addEventListener("pointerdown", (event) => event.stopPropagation());
  frame.addEventListener("wheel", (event) => event.stopPropagation());
  node.addDOMWidget(name, "samuraiforge_v2", frame, { serialize: false, getMinHeight: () => minHeight });
  return content;
}

let changing = 0;
function change(node, action) {
  // nested changes (mode pick -> preset apply) keep a single undo transaction
  if (!changing++) node.graph?.beforeChange();
  try { action(); } finally { if (!--changing) node.graph?.afterChange(); }
  node.setDirtyCanvas?.(true, true);
}
function modeRow(values, current, pick) {
  const row = element("div");
  // the row stays on one line so no mode button can wrap out of the short panel
  row.style.cssText = "display:flex;gap:4px;flex-wrap:wrap";
  const controls = values.map(([value, title]) => {
    const control = button(title, () => pick(value));
    control.dataset.mode = String(value);
    control.style.cssText = "flex:0 0 auto;white-space:nowrap;cursor:pointer;font:11px/1.4 sans-serif;padding:3px 7px";
    row.append(control);
    return control;
  });
  return { row, paint: () => {
    for (const control of controls) {
      const selected = control.dataset.mode === current();
      control.style.cssText = `flex:0 0 auto;white-space:nowrap;cursor:pointer;font:11px/1.4 sans-serif;padding:3px 7px;border:1px solid ${selected ? "#78c9ff" : "#65717c"};border-radius:5px;background:${selected ? "#24445a" : "#252b31"};color:#eef5fa`;
      control.setAttribute("aria-pressed", String(selected));
    }
  } };
}

const sizes = new WeakMap();
// the backend size preset, mirrored for the size line and the caption
const SIZE_PRESETS = { "draft 0.25 MP": .25, "standard 0.5 MP": .5, "high 1 MP": 1, "max 1.5 MP": 1.5, "edge 2 MP": 2 };
function hide(item, hidden) {
  if (!item) return;
  if (!sizes.has(item)) sizes.set(item, item.computeSize);
  item.hidden = hidden;
  if (hidden) item.computeSize = () => [0, -4];
  else if (sizes.get(item)) item.computeSize = sizes.get(item);
  else delete item.computeSize;
  if (item.inputEl) item.inputEl.style.display = hidden ? "none" : "";
}

// the size maths below mirrors the backend, including Python's round-half-to-even
const round = (value) => value % 1 === 0.5 && Math.floor(value) % 2 === 0 ? Math.floor(value) : Math.round(value);
const snap = (value, step, least) => Math.max(least, round(value / step) * step);
const linked = (node, names) => node.inputs?.some((input) => input.link != null && names.includes(input.widget?.name || input.name));
const value = (node, name) => widget(node, name)?.value;
const describe = (width, height) => `${width}\u00d7${height} (${(width * height / 1_000_000).toFixed(2)} MP)`;

function downstream(start, type) {
  const seen = new Set();
  const queue = [start];
  while (queue.length) {
    const node = queue.shift();
    for (const output of node.outputs || []) for (const id of output.links || []) {
      const link = node.graph?.links instanceof Map ? node.graph.links.get(id) : node.graph?.links?.[id];
      const next = link && node.graph.getNodeById(link.target_id);
      if (!next || seen.has(next.id)) continue;
      if (typeOf(next) === type) return next;
      seen.add(next.id);
      queue.push(next);
    }
  }
  return null;
}

// A second stage switched off is bypassed, so the graph shows that its nodes do not run. Only nodes bypassed here come back on.
function showSecondStage(graph) {
  for (const sampling of graph?._nodes?.filter((node) => typeOf(node) === SAMPLING) || []) {
    const on = linked(sampling, ["second_stage"]) || Boolean(value(sampling, "second_stage"));
    const queue = [sampling], seen = new Set();
    while (queue.length) {
      for (const output of queue.shift().outputs || []) for (const id of output.links || []) {
        const link = graph.links instanceof Map ? graph.links.get(id) : graph.links?.[id];
        const next = link && graph.getNodeById(link.target_id);
        if (!next || seen.has(next.id)) continue;
        seen.add(next.id);
        queue.push(next);
        if (typeOf(next) !== LATENT_UPSCALE && typeOf(next) !== REFINE) continue;
        next.properties ||= {};
        if (!on && next.mode === 0) {
          next.mode = 4;
          next.properties.samuraiforge_stage_off = true;
        } else if (on && next.properties.samuraiforge_stage_off) {
          if (next.mode === 4) next.mode = 0;
          delete next.properties.samuraiforge_stage_off;
        }
      }
    }
  }
  graph?.setDirtyCanvas?.(true, true);
}

/** Shows of the Sampling node only what is in use: the second stage's fields while it is on (its fine tuning only once a value of it
 *  was changed, or when the node's menu asks for all), and the fields of NAG and EasyCache while those are on. */
function showSampling(node) {
  const second = Boolean(value(node, "second_stage")), mode = value(node, "refine_mode"), all = node.properties?.samuraiforgeAllFields;
  const shown = { refine_denoise: mode === "re-noise", stage2_start: mode === "two stage" };
  for (const name of STAGE_FIELDS) hide(widget(node, name), !all && !(second && (shown[name] ?? true)));
  for (const [name, usual] of Object.entries(STAGE_FINE)) hide(widget(node, name), !all && !(second && value(node, name) !== usual));
  for (const name of ["nag_phi", "nag_tau", "nag_alpha"]) hide(widget(node, name), !all && !value(node, "use_nag"));
  hide(widget(node, "easycache_threshold"), !all && !value(node, "easycache"));
  node.setSize?.([node.size[0], node.computeSize()[1]]);
  node.setDirtyCanvas?.(true, true);
}

// what a randomize choice leaves open; closest to input sets the orientation itself
function randomized(node) {
  const aspect = value(node, "aspect") === RANDOM;
  const orientation = value(node, "orientation") === RANDOM && value(node, "aspect") !== CLOSEST;
  return [aspect && "aspect", orientation && "orientation"].filter(Boolean).join(" and ");
}

// the seed and its after-generate mode show only while something is random; picking randomize starts it changing
function randomSeed(node, active, refresh) {
  const seed = widget(node, "seed");
  if (!seed) return () => {};
  const control = seed.linkedWidgets?.[0];
  for (const name of ["aspect", "orientation"]) {
    const target = widget(node, name);
    if (!target) continue;
    const callback = target.callback;
    target.callback = function () {
      const result = callback?.apply(this, arguments);
      if (control) control.value = active() ? RANDOM : "fixed";
      refresh();
      return result;
    };
  }
  return () => { hide(seed, !active()); hide(control, !active()); };
}

// the VAE cell of each family: a latent cannot be finer
const CELL = { krea2: 8, anima: 8, moss_image: 16, minimax_image: 16 };

/** The size an Image & Image & Video Size node gives, in words, whatever its fields for the other ways of sizing hold. */
export const pictureSize = (node, family) => imageSize(node, MODES.includes(value(node, "sizing")) ? value(node, "sizing") : "megapixels", Object.hasOwn(CELL, family) ? family : FAMILY_DEFAULT);

function imageSize(node, mode, family) {
  if (linked(node, ["sizing", "preset", "aspect", "megapixels", "orientation", "width", "height", "divisible_by"])) return "Size comes from a connected input";
  const step = Math.max(Number(value(node, "divisible_by") ?? 32), CELL[family]);
  const generates = (width, height) => `Generates ${describe(snap(width, step, step), snap(height, step, step))}`;
  const entry = (mode === "generic" ? GENERIC : PRESETS)[value(node, "preset")];
  if ((mode === "presets" || mode === "generic") && entry) return generates(entry.width, entry.height);
  const aspect = value(node, "aspect");
  if (mode === "megapixels" && aspect === CLOSEST) return `Ratio nearest to the reference at ${value(node, "megapixels")} MP, chosen on run`;
  if (mode === "megapixels" && randomized(node)) return `Random ${randomized(node)} at ${value(node, "megapixels")} MP, picked from the seed on run`;
  if (mode !== "custom" && aspect !== "custom") {
    const [a, b] = aspect.split(":").map(Number);
    const ratio = value(node, "orientation") === "portrait" ? b / a : a / b;
    const area = value(node, "megapixels") * 1_000_000;
    return generates(Math.sqrt(area * ratio), Math.sqrt(area / ratio));
  }
  return generates(value(node, "width"), value(node, "height"));
}

export function h3Size(node) {
  if (linked(node, ["width", "height", "seconds", "aspect", "megapixels", "orientation", "divisible_by"])) return "Size comes from a connected input";
  let width = value(node, "width"), height = value(node, "height");
  const aspect = value(node, "aspect"), orientation = value(node, "orientation");
  // a saved size preset outranks the megapixels widget, exactly as it does in the backend
  const preset = SIZE_PRESETS[value(node, "size_preset")];
  const megapixels = preset ?? (Number(value(node, "megapixels")) || 1);
  if (typeof aspect === "string" && aspect !== "custom" && aspect !== CLOSEST) {
    const [a, b] = aspect.split(":").map(Number);
    const ratio = Math.max(a, b) / Math.min(a, b);
    height = Math.sqrt(megapixels * 1024 * 1024 / ratio);
    width = height * ratio;
    if (orientation === "portrait") [width, height] = [height, width];
  } else if (preset && width > 0 && height > 0) {
    const scale = Math.sqrt(preset * 1024 * 1024 / (width * height));
    width *= scale;
    height *= scale;
  }
  const step = Number(value(node, "divisible_by") ?? 32);
  width = snap(width, step, step);
  height = snap(height, step, step);
  let frames = Math.max(5, Math.ceil((Number(value(node, "seconds")) || 5) * 24));
  while (frames % 17 !== 5) frames++;
  const timing = `${frames} frames, ${(frames / 24).toFixed(2)} s`;
  if (aspect === CLOSEST) return `Ratio nearest to the reference at ${value(node, "megapixels")} MP, chosen on run\n${timing}`;
  if (aspect !== "custom" && randomized(node)) return `Random ${randomized(node)} at ${value(node, "megapixels")} MP, picked from the seed on run\n${timing}`;
  const lines = [`Generates ${describe(width, height)}`, timing];
  if (preset) lines.push(`Saved size preset "${value(node, "size_preset")}" is still in force; picking a size here clears it`);
  const upscale = downstream(node, H3_UPSCALE);
  const latent = downstream(node, H3_LATENT_UPSCALE);
  if (upscale && value(upscale, "enabled") && (!latent || value(latent, "enabled"))) {
    const mode = value(upscale, "mode");
    const percent = value(upscale, "percent") / 100;
    const scale = mode === "percent per side" ? percent : Math.sqrt(mode === "percent simplified" ? percent : value(upscale, "megapixels") * 1_000_000 / (width * height));
    lines.push(`Second pass ${describe(snap(width * scale, step, 64), snap(height * scale, step, 64))}`);
  } else if (upscale) lines.push("Second pass off");
  const references = downstream(node, H3_REFERENCES);
  if (references && ["i2v", "l2v", "fl2v"].includes(value(references, "mode")) && value(references, "frame_fit") === "match first frame") {
    lines.push("The input frame replaces this aspect (frame_fit)");
  }
  return lines.join("\n");
}

// widgets here and downstream change the result, so the line is re-read on a short timer
function sizeLine(node, text, repaint) {
  const line = element("div");
  line.style.cssText = "white-space:pre-line;line-height:1.35;opacity:.9";
  const update = () => {
    if (!node.graph) return;
    const next = text();
    if (line.textContent !== next) line.textContent = next;
    repaint?.();
  };
  const timer = setInterval(() => { if (onScreen(node)) update(); }, 500);
  const removed = node.onRemoved;
  node.onRemoved = function () { clearInterval(timer); return removed?.apply(this, arguments); };
  return { line, update };
}

// workflows saved with upright ratios (9:16) or "as selected" get the widescreen ratio and a plain orientation
// a workflow saved before a setting or the size chips were added has a node too short to show them
function fitHeight(node) {
  const height = node.computeSize()[1];
  if (node.size[1] < height) node.setSize([node.size[0], height]);
}

// a workflow saved before divisible_by puts the empty slot of the panel there
function healDivisible(node) {
  const divisible = widget(node, "divisible_by");
  if (divisible?.value === "") divisible.value = "32";
}

export function upgradeH3Format(node) {
  const [aspect, orientation, width, height] = ["aspect", "orientation", "width", "height"].map((name) => widget(node, name));
  if (!aspect || !orientation) return;
  if (aspect.value === RANDOM || orientation.value === RANDOM && aspect.value !== "custom") return;
  const known = ["landscape", "portrait", RANDOM].includes(orientation.value);
  if (aspect.value === "custom") {
    if (!width || !height) return;
    if (known && (orientation.value === "portrait" ? width.value > height.value : width.value < height.value)) [width.value, height.value] = [height.value, width.value];
    orientation.value = height.value > width.value ? "portrait" : "landscape";
    return;
  }
  const [a, b] = String(aspect.value).split(":").map(Number);
  if (!known) orientation.value = a < b ? "portrait" : "landscape";
  if (a < b) aspect.value = `${b}:${a}`;
}

function h3FormatUI(node) {
  const aspect = widget(node, "aspect");
  const orientation = widget(node, "orientation");
  const megapixels = widget(node, "megapixels");
  // a saved size preset outranks the numbers; once the size is picked here it must stop doing that
  const presetWidget = widget(node, "size_preset");
  const settle = () => { if (presetWidget && presetWidget.value !== "custom") presetWidget.value = "custom"; };
  let lastAspect = "16:9";
  // named video sizes: aspect plus area, so the backend's own maths places the frame
  const VIDEO_PRESETS = [
    ["16:9 0.5 MP", { aspect: "16:9", orientation: "landscape", megapixels: 0.5 }],
    ["16:9 1 MP", { aspect: "16:9", orientation: "landscape", megapixels: 1 }],
    ["16:9 1.5 MP", { aspect: "16:9", orientation: "landscape", megapixels: 1.5 }],
    ["16:9 2 MP", { aspect: "16:9", orientation: "landscape", megapixels: 2 }],
    ["9:16 0.5 MP", { aspect: "9:16", orientation: "portrait", megapixels: 0.5 }],
    ["9:16 1 MP", { aspect: "9:16", orientation: "portrait", megapixels: 1 }],
    ["9:16 1.5 MP", { aspect: "9:16", orientation: "portrait", megapixels: 1.5 }],
    ["9:16 2 MP", { aspect: "9:16", orientation: "portrait", megapixels: 2 }],
    ["4:3 1 MP", { aspect: "4:3", orientation: "landscape", megapixels: 1 }],
    ["4:3 1.5 MP", { aspect: "4:3", orientation: "landscape", megapixels: 1.5 }],
    ["1:1 1 MP", { aspect: "1:1", orientation: "landscape", megapixels: 1 }],
  ];
  const active = () => VIDEO_PRESETS.find(([, values]) =>
    Object.entries(values).every(([name, next]) => String(widget(node, name)?.value) === String(next)))?.[0] || "";
  const mode = () => active() ? "presets" : aspect.value === "custom" ? "custom" : "megapixels";
  const root = panel(node, "format_controls", 300);
  const modes = modeRow([["presets", "Presets"], ["megapixels", "Megapixels"], ["custom", "Custom"]], mode, (picked) => {
    if (picked === mode()) return;
    change(node, () => {
      if (picked === "custom") { aspect.value = "custom"; }
      else if (picked === "megapixels") { aspect.value = lastAspect; }
      else { const [, values] = VIDEO_PRESETS[0]; apply(values); }
      aspect.callback?.(aspect.value);
    });
  });
  const apply = (values) => {
    settle();
    for (const [name, next] of Object.entries(values)) {
      const target = widget(node, name);
      if (!target) continue;
      target.value = next;
      target.callback?.(next);
    }
  };
  // its own scrolling box, the same shape the image format presets use
  const rows = new Map();
  const list = element("div", "display:none;flex-direction:column;gap:2px;height:120px;overflow-y:auto;padding:3px;border:1px solid #46545f;border-radius:4px;background:#161d23;box-sizing:border-box");
  for (const [name, values] of VIDEO_PRESETS) {
    const [aw, ah] = values.aspect.split(":").map(Number);
    const ratio = Math.max(aw, ah) / Math.min(aw, ah);
    const width = Math.sqrt(values.megapixels * 1024 * 1024 * ratio), height = Math.sqrt(values.megapixels * 1024 * 1024 / ratio);
    const row = element("button", "cursor:pointer;text-align:left;padding:3px 6px;border:1px solid #46545f;border-radius:4px;background:#1b232a;color:#e7eef5;font:11px sans-serif;white-space:nowrap");
    row.textContent = `${name}  ·  ${Math.round(width / 32) * 32}×${Math.round(height / 32) * 32}`;
    row.addEventListener("click", () => change(node, () => { apply(values); lastAspect = values.aspect; refresh(); }));
    rows.set(name, row);
    list.append(row);
  }
  root.append(list);
  const size = sizeLine(node, () => h3Size(node));
  let showSeed = () => {};
  function refresh() {
    const picked = active(), custom = mode() === "custom";
    for (const [name, row] of rows) {
      row.style.outline = name === picked ? "2px solid #e0a030" : "none";
      row.style.background = name === picked ? "#2c3a46" : "#1b232a";
    }
    if (aspect.value !== "custom") lastAspect = aspect.value;
    const usePresets = Boolean(picked);
    list.style.display = usePresets ? "flex" : "none";
    hide(aspect, usePresets || custom);
    hide(megapixels, usePresets || custom);
    hide(orientation, usePresets || custom || aspect.value === CLOSEST);
    hide(widget(node, "width"), !custom);
    hide(widget(node, "height"), !custom);
    showSeed();
    modes.paint();
    size.update();
    node.setDirtyCanvas?.(true, true);
  }
  showSeed = randomSeed(node, () => mode() !== "custom" && Boolean(randomized(node)), refresh);
  root.append(modes.row, size.line);
  refresh();
  return refresh;
}

// which VAE file turns the latent into frames, read from the H3 Model node and this node's own switch
function decodeLine(node) {
  const models = node.graph?._nodes?.filter((entry) => typeOf(entry) === H3_MODEL) || [];
  if (models.length !== 1) return "";
  const main = value(models[0], "vae_name"), chosen = value(models[0], "decode_vae_name");
  const separate = value(node, "decode_with") !== "video vae" && chosen !== "same";
  const name = String(separate ? chosen : main).split("/").pop();
  return `${typeOf(node) === H3_FIRST_PASS ? "First pass" : "Final video"} decodes with ${separate ? "the decode VAE" : "the video VAE"}:\n${name}`
    + (!separate && linked(node, ["vae"]) ? "\n(a different VAE wired into vae takes its place)" : "");
}

function decodeUI(node) {
  const root = panel(node, "decode_vae_line", 40);
  const line = sizeLine(node, () => decodeLine(node));
  line.line.style.overflowWrap = "anywhere";
  root.append(line.line);
  return line.update;
}

function formatUI(node) {
  const sizing = widget(node, "sizing");
  const preset = widget(node, "preset");
  const mode = () => (MODES.includes(sizing?.value) ? sizing.value : "megapixels");
  const family = () => {
    const model = upstreamNodes(node).find((entry) => typeOf(entry) === MODEL);
    const value = model && widget(model, "family")?.value;
    return Object.hasOwn(FAMILY_PREFIX, value) ? value : FAMILY_DEFAULT;
  };
  const options = () => mode() === "generic" ? Object.keys(GENERIC) : Object.keys(PRESETS).filter((name) => name.startsWith(FAMILY_PREFIX[family()]));
  const apply = (name) => {
    const entry = PRESETS[name] || GENERIC[name];
    if (!entry) return;
    change(node, () => {
      for (const [key, value] of Object.entries(entry)) {
        const target = widget(node, key);
        if (!target) continue;
        target.value = value;
        target.callback?.(value);
      }
    });
  };

  const assign = (target, values) => {
    for (const [name, next] of Object.entries(values)) {
      const entry = target && widget(target, name);
      if (!entry) continue;
      entry.value = next;
      entry.callback?.(next);
    }
  };
  const holds = (target, values) => target && Object.entries(values).every(([name, wanted]) => value(target, name) === wanted);
  const currentRecipe = () => {
    if (mode() !== "megapixels") return "";
    const sampling = downstream(node, SAMPLING), upscale = downstream(node, LATENT_UPSCALE), decode = downstream(node, DECODE);
    return RECIPES[family()]?.find(([, first, second, scale]) => Number(value(node, "megapixels")) === first
      && holds(sampling, sampled(family(), second)) && (!second || holds(upscale, enlarged(first, second)))
      && (!decode || Number(value(decode, "output_scale") ?? 1) === scale))?.[0] || "";
  };
  const applyRecipe = ([, first, second, scale]) => change(node, () => {
    // aspect "custom" would keep width and height in place of the recipe's area
    assign(node, { sizing: "megapixels", ...(value(node, "aspect") === "custom" && { aspect: "1:1" }), megapixels: first });
    assign(downstream(node, SAMPLING), sampled(family(), second));
    if (second) assign(downstream(node, LATENT_UPSCALE), enlarged(first, second));
    assign(downstream(node, DECODE), { output_scale: scale });
    refresh();
  });
  const pickSize = (name) => change(node, () => {
    if (!sizing || !preset) return;
    preset.value = name;
    assign(node, { sizing: mode() === "generic" ? "generic" : "presets" });
  });

  const list = element("div", { role: "listbox" });
  list.style.cssText = "position:relative;flex:1 1 0;min-height:200px;overflow-y:auto;display:flex;flex-direction:column;gap:2px;padding:3px;border:1px solid #65717c;border-radius:5px;background:#1b2025";
  let rows = [], listed = "", lit = "";
  const heading = (text) => {
    const line = element("div", { textContent: text });
    line.style.cssText = "flex:none;padding:3px 4px 1px;font-weight:600;opacity:.7";
    return line;
  };
  const choice = (name, title, note, pick) => {
    const control = button("", pick);
    control.setAttribute("role", "option");
    control.dataset.choice = name;
    const detail = element("div", { textContent: note });
    detail.style.cssText = "font-size:11px;opacity:.75";
    control.append(element("div", { textContent: title }), detail);
    rows.push(control);
    return control;
  };
  function paintList() {
    const current = family(), generic = mode() === "generic";
    if (listed !== `${current} ${generic}`) {
      listed = `${current} ${generic}`;
      rows = [];
      lit = "";
      const recipes = (RECIPES[current] || []).map((recipe) => {
        const [name, first, second, scale, note] = recipe;
        return choice(name, name, [passes(second, scale, first), note].filter(Boolean).join(" \u00b7 "), () => applyRecipe(recipe));
      });
      const named = Object.entries(generic ? GENERIC : PRESETS).filter(([name]) => generic || name.startsWith(FAMILY_PREFIX[current]))
        .map(([name, { width, height, aspect, orientation, megapixels }]) => choice(name, `${width}\u00d7${height}`,
          `${aspect === "1:1" ? "square" : `${aspect} ${orientation}`} \u00b7 ${megapixels.toFixed(2)} MP`, () => pickSize(name)));
      list.replaceChildren(...(recipes.length ? [heading("Recipes: size and passes"), ...recipes] : []),
        heading(generic ? "Generic sizes" : "Sizes: passes stay as they are"), ...named);
      list.scrollTop = 0;
    }
    const active = mode() === "presets" || generic ? preset?.value : currentRecipe();
    for (const control of rows) {
      const selected = control.dataset.choice === active;
      if (control.getAttribute("aria-selected") === String(selected)) continue;
      control.setAttribute("aria-selected", String(selected));
      control.style.cssText = `flex:none;text-align:left;cursor:pointer;font:12px/1.35 sans-serif;padding:3px 7px;border:1px solid ${selected ? "#78c9ff" : "transparent"};border-radius:4px;background:${selected ? "#24445a" : "#252b31"};color:#eef5fa`;
    }
    // a newly lit choice is brought into view once the list has a size; scrollIntoView would move the canvas overlay too
    const control = list.clientHeight && lit !== active && rows.find((entry) => entry.dataset.choice === active);
    if (!control) return;
    lit = active;
    list.scrollTop = Math.max(Math.min(list.scrollTop, control.offsetTop), control.offsetTop + control.offsetHeight - list.clientHeight);
  }

  const root = panel(node, "format_controls", 240);
  const size = sizeLine(node, () => imageSize(node, mode(), family()), paintList);
  let showSeed = () => {};
  function refresh() {
    // heal a missing or stale sizing value so the widget and the backend never disagree
    if (sizing && !MODES.includes(sizing.value)) sizing.value = "megapixels";
    const active = mode();
    hide(preset, active !== "presets" && active !== "generic");
    hide(widget(node, "aspect"), active !== "megapixels");
    hide(widget(node, "megapixels"), active !== "megapixels");
    hide(widget(node, "orientation"), active !== "megapixels" || value(node, "aspect") === CLOSEST);
    hide(widget(node, "width"), active !== "custom");
    hide(widget(node, "height"), active !== "custom");
    showSeed();
    // a family change only changes the list: the picked size stays until the user picks another
    if (preset?.options) preset.options.values = options();
    size.update();
    node.setDirtyCanvas?.(true, true);
  }
  function bindFamily() {
    const model = upstreamNodes(node).find((entry) => typeOf(entry) === MODEL);
    const target = model && widget(model, "family");
    if (!target || target.samuraiforgeFormatBound) return;
    target.samuraiforgeFormatBound = true;
    const callback = target.callback;
    target.callback = function () {
      const result = callback?.apply(this, arguments);
      refresh();
      return result;
    };
  }

  root.append(size.line, list);
  showSeed = randomSeed(node, () => mode() === "megapixels" && Boolean(randomized(node)), refresh);
  const callback = preset?.callback;
  if (preset) preset.callback = function (value) {
    apply(value);
    return callback?.apply(this, arguments);
  };
  if (sizing) {
    const switched = sizing.callback;
    sizing.callback = function (picked) {
      const result = switched?.apply(this, arguments);
      change(node, () => {
        refresh();
        if (picked !== "presets" && picked !== "generic") return;
        if (preset && !options().includes(preset.value)) preset.value = options()[0];
        apply(preset?.value);
      });
      return result;
    };
  }
  for (const name of ["aspect", "megapixels", "orientation"]) {
    const target = widget(node, name);
    if (!target) continue;
    const changed = target.callback;
    target.callback = function () {
      const result = changed?.apply(this, arguments);
      // a hand-picked size is no longer one of the presets: the list must not claim it
      if (sizing && (sizing.value === "presets" || sizing.value === "generic") &&
          (name === "megapixels" || (name === "aspect" && value(node, "aspect") !== CLOSEST))) sizing.value = "megapixels";
      size.update();
      return result;
    };
  }
  refresh();
  bindFamily();
  return () => { bindFamily(); refresh(); };
}

app.registerExtension({
  name: "Samurai Forge.V2SecondStage",
  afterConfigureGraph() {
    showSecondStage(app.graph);
    for (const node of app.graph._nodes.filter((entry) => typeOf(entry) === SAMPLING)) showSampling(node);
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (![SAMPLING, LATENT_UPSCALE, REFINE].includes(nodeData.name)) return;
    const connections = nodeType.prototype.onConnectionsChange;
    nodeType.prototype.onConnectionsChange = function () {
      const result = connections?.apply(this, arguments);
      requestAnimationFrame(() => showSecondStage(this.graph));
      return result;
    };
    if (nodeData.name !== SAMPLING) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      for (const name of ["second_stage", "refine_mode", "use_nag", "easycache"]) {
        const target = widget(this, name), callback = target?.callback;
        if (target) target.callback = (...args) => {
          const switched = callback?.apply(target, args);
          if (name === "second_stage") showSecondStage(this.graph);
          showSampling(this);
          return switched;
        };
      }
      requestAnimationFrame(() => showSampling(this));
      return result;
    };
    const menu = nodeType.prototype.getExtraMenuOptions;
    nodeType.prototype.getExtraMenuOptions = function (canvas, options) {
      const result = menu?.apply(this, arguments);
      const all = this.properties?.samuraiforgeAllFields;
      options.push({ content: all ? "Show only the fields in use" : "Show every field", callback: () => { (this.properties ||= {}).samuraiforgeAllFields = !all; showSampling(this); } });
      return result;
    };
  },
});

app.registerExtension({
  name: "Samurai Forge.V2Format",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name === H3_DECODE || nodeData.name === H3_FIRST_PASS) {
      const created = nodeType.prototype.onNodeCreated;
      nodeType.prototype.onNodeCreated = function () {
        const result = created?.apply(this, arguments);
        if (!this.samuraiforgeDecodeLine) this.samuraiforgeDecodeLine = decodeUI(this);
        return result;
      };
      if (nodeData.name === H3_FIRST_PASS) {
        // the decode line's DOM widget shifts the generic restore, so the saved switches are put back by name
        const ORDER = ["enabled", "save", "filename_prefix", "decode_with", "show_preview", "loop_preview", "autoplay_preview"];
        const configure = nodeType.prototype.onConfigure;
        nodeType.prototype.onConfigure = function (info) {
          const result = configure?.apply(this, arguments);
          const values = info?.widgets_values;
          if (Array.isArray(values)) ORDER.forEach((name, index) => {
            const target = this.widgets?.find((entry) => entry.name === name);
            if (target && values[index] !== undefined) target.value = values[index];
          });
          return result;
        };
      }
      return;
    }
    if (nodeData.name === H3_NODE) {
      const created = nodeType.prototype.onNodeCreated;
      nodeType.prototype.onNodeCreated = function () {
        const result = created?.apply(this, arguments);
        if (!this.samuraiforgeH3Format) this.samuraiforgeH3Format = h3FormatUI(this);
        return result;
      };
      const configure = nodeType.prototype.onConfigure;
      nodeType.prototype.onConfigure = function () {
        const result = configure?.apply(this, arguments);
        upgradeH3Format(this);
        healDivisible(this);
        requestAnimationFrame(() => {
          this.samuraiforgeH3Format?.();
          fitHeight(this);
        });
        return result;
      };
      return;
    }
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      if (!this.samuraiforgeV2Format) this.samuraiforgeV2Format = formatUI(this);
      return result;
    };
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function (info) {
      // workflows saved before the sizing widget hold [aspect, megapixels, orientation, width, height, batch_size]
      const values = info?.widgets_values;
      const legacy = Array.isArray(values) && values.length === 6 && !MODES.includes(values[0]);
      const result = configure?.apply(this, arguments);
      requestAnimationFrame(() => {
        if (legacy) {
          ["aspect", "megapixels", "orientation", "width", "height", "batch_size"].forEach((name, index) => {
            const target = widget(this, name);
            if (target) target.value = values[index];
          });
          const sizing = widget(this, "sizing");
          if (sizing) sizing.value = "megapixels";
        }
        healDivisible(this);
        this.samuraiforgeV2Format?.();
        fitHeight(this);
      });
      return result;
    };
    const connections = nodeType.prototype.onConnectionsChange;
    nodeType.prototype.onConnectionsChange = function () {
      const result = connections?.apply(this, arguments);
      this.samuraiforgeV2Format?.();
      return result;
    };
  },
});

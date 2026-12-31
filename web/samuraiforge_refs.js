import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { pickFrame } from "./samuraiforge_frame.js";
import { createLibrary } from "./samuraiforge_library.js";
import { pasteNode, pasteWindow, readClipboard } from "./samuraiforge_paste.js";

const NODE = "SAMURAI_V2_REFERENCES_MANAGER";
const CARD = "application/x-samuraiforge-reference"; // the drag type of a card being reordered
const LANES = [["image", "Pictures", ".png,.jpg,.jpeg,.webp,video/*", "picture"], ["video", "Videos", "video/*", "video"], ["audio", "Voices", "audio/*", "voice"]];
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const element = (tag, props = {}) => Object.assign(document.createElement(tag), props);

function read(node) {
  try {
    const value = JSON.parse(widget(node, "items")?.value || "[]");
    return Array.isArray(value) ? value.filter((item) => item && item.kind) : [];
  } catch {
    return [];
  }
}

function write(node, items) {
  const store = widget(node, "items");
  if (!store) return;
  store.value = JSON.stringify(items);
  store.callback?.(store.value);
  node.graph?.beforeChange();
  node.graph?.afterChange();
  node.setDirtyCanvas?.(true, true);
  // the Prompt node draws the same pictures: tell the page they changed
  window.dispatchEvent(new CustomEvent("samuraiforge:references", { detail: { node } }));
}

const megabytes = (bytes) => `${(bytes / 2 ** 20).toFixed(bytes < 10 * 2 ** 20 ? 1 : 0)} MB`;

// a card at the bottom right with every file on its way up; fetch has no upload progress, XMLHttpRequest has
let uploads = null;
function uploadCard(file) {
  if (!uploads?.isConnected) {
    uploads = document.createElement("div");
    uploads.style.cssText = "position:fixed;right:16px;bottom:16px;z-index:10050;width:300px;display:flex;flex-direction:column;gap:8px;padding:10px;background:var(--comfy-menu-bg,#222);border:1px solid #555;border-radius:8px;box-shadow:0 4px 16px #0008;font-size:12px;color:#ddd";
    document.body.append(uploads);
  }
  const row = document.createElement("div");
  const label = document.createElement("div");
  label.style.cssText = "overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
  const track = document.createElement("div");
  track.style.cssText = "height:6px;margin-top:4px;background:#333;border-radius:3px;overflow:hidden";
  const bar = document.createElement("div");
  bar.style.cssText = "height:100%;width:0;background:#4caf7d";
  track.append(bar);
  row.append(label, track);
  uploads.append(row);
  const show = (text, share) => { label.textContent = text; bar.style.width = `${Math.round(share * 100)}%`; };
  show(`Uploading ${file.name}: 0% of ${megabytes(file.size)}`, 0);
  return {
    progress: (sent, total) => show(sent < total ? `Uploading ${file.name}: ${Math.round(sent / total * 100)}% of ${megabytes(total)}` : `Saving ${file.name}…`, sent / total),
    done: (error) => {
      if (error) { show(`Upload of ${file.name} failed: ${error}`, 1); bar.style.background = "#c0504d"; }
      setTimeout(() => { row.remove(); if (!uploads.childElementCount) uploads.remove(); }, error ? 6000 : 600);
    },
  };
}

export function upload(file, subfolder = "", type = "input", overwrite = false) {
  const body = new FormData();
  body.append("image", file, file.name);
  body.append("type", type);
  if (overwrite) body.append("overwrite", "true");
  if (subfolder) body.append("subfolder", subfolder);
  const card = uploadCard(file);
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("POST", api.apiURL("/upload/image"));
    if (api.user) request.setRequestHeader("Comfy-User", api.user);
    request.upload.onprogress = (event) => event.lengthComputable && card.progress(event.loaded, event.total);
    request.onload = () => {
      if (request.status !== 200) { card.done(request.statusText || request.status); return reject(new Error(request.responseText || `Upload failed (${request.status})`)); }
      card.done();
      const data = JSON.parse(request.responseText);
      resolve(data.subfolder ? `${data.subfolder}/${data.name}` : data.name);
    };
    request.onerror = () => { card.done("connection lost"); reject(new Error("Upload failed: connection lost")); };
    request.send(body);
  });
}

const isVideo = (file) => file.type.startsWith("video/");

// A file for a place that takes a picture: of a video one frame is picked, and only that frame is kept. Null when cancelled.
export const uploadPicture = async (file) => (isVideo(file) ? pickFrame(await upload(file, "", "temp"), "temp") : upload(file));

// a frame of a video in the input or output folder, or of one from this computer
export function chooseFrame(take) {
  const close = openMediaLibrary("video", "Click the video to take a frame from.", async (name, status, root) => {
    const picture = await pickFrame(name, root);
    if (!picture) return;
    close();
    await take(picture);
  }, true);
}

const ASPECTS = [["free", 0], ["1:1", 1], ["4:3", 4 / 3], ["3:4", 3 / 4], ["3:2", 3 / 2], ["2:3", 2 / 3], ["16:9", 16 / 9], ["9:16", 9 / 16]];

// A window to cut a picture by hand: draw the frame, move it from inside, resize it from an edge or corner. Saving uploads
// the cut next to the original as "<name> crop.png" and resolves with its path; the original stays. Cancel resolves null.
export function cropImage(file) {
  return new Promise((resolve) => {
    const backdrop = element("div");
    backdrop.style.cssText = "position:fixed;inset:0;z-index:10040;background:#000c;display:flex;align-items:center;justify-content:center";
    const box = element("div");
    box.style.cssText = "width:min(1200px,96vw);height:min(860px,94vh);display:flex;flex-direction:column;gap:8px;padding:12px;box-sizing:border-box;background:var(--comfy-menu-bg,#222);border:1px solid #555;border-radius:8px;color:#ddd;font:13px sans-serif";
    const stage = element("div");
    stage.style.cssText = "position:relative;flex:1;min-height:0;display:flex;align-items:center;justify-content:center;overflow:hidden;background:#111;border-radius:4px;user-select:none;touch-action:none;cursor:crosshair";
    const holder = element("div");
    holder.style.cssText = "position:relative;line-height:0";
    const picture = element("img", { src: viewUrl(file), draggable: false });
    picture.style.cssText = "max-width:100%;max-height:100%;display:block";
    const frame = element("div");
    frame.style.cssText = "position:absolute;border:2px solid #9bd4ff;box-shadow:0 0 0 9999px #0009;box-sizing:border-box;cursor:move;display:none";
    holder.append(picture, frame);
    stage.append(holder);
    const bar = element("div");
    bar.style.cssText = "display:flex;gap:8px;align-items:center;flex-wrap:wrap";
    const aspect = element("select");
    for (const [label, ratio] of ASPECTS) aspect.append(new Option(label, String(ratio)));
    const size = element("span", { textContent: "Drag over the picture to draw the frame." });
    size.style.cssText = "opacity:.8;margin-right:auto";
    const cancel = element("button", { textContent: "Cancel" });
    const save = element("button", { textContent: "Save crop" });
    save.disabled = true;
    bar.append(element("span", { textContent: "Shape" }), aspect, size, cancel, save);
    box.append(stage, bar);
    backdrop.append(box);
    document.body.append(backdrop);

    // the frame in the picture's own pixels
    let rect = null, drag = null;
    const scale = () => picture.clientWidth / picture.naturalWidth;
    const clamp = (value, low, high) => Math.min(Math.max(value, low), high);
    function paint() {
      if (!rect) return;
      const s = scale();
      Object.assign(frame.style, { display: "block", left: `${rect.x * s}px`, top: `${rect.y * s}px`, width: `${rect.w * s}px`, height: `${rect.h * s}px` });
      size.textContent = `${Math.round(rect.w)} × ${Math.round(rect.h)} px of ${picture.naturalWidth} × ${picture.naturalHeight}`;
      save.disabled = rect.w < 8 || rect.h < 8;
    }
    // a locked shape follows the width, then shrinks to fit inside the picture
    function shaped(next, anchorX, anchorY) {
      const ratio = Number(aspect.value);
      let { x, y, w, h } = next;
      if (ratio) {
        h = w / ratio;
        const room = { w: anchorX === "right" ? x + w : picture.naturalWidth - x, h: anchorY === "bottom" ? y + h : picture.naturalHeight - y };
        if (h > room.h) { h = room.h; w = h * ratio; }
        if (w > room.w) { w = room.w; h = w / ratio; }
        if (anchorX === "right") x = next.x + next.w - w;
        if (anchorY === "bottom") y = next.y + next.h - h;
      }
      return { x, y, w, h };
    }
    const point = (event) => {
      const bounds = picture.getBoundingClientRect(), s = scale();
      return [clamp((event.clientX - bounds.left) / s, 0, picture.naturalWidth), clamp((event.clientY - bounds.top) / s, 0, picture.naturalHeight)];
    };
    stage.addEventListener("pointerdown", (event) => {
      if (!picture.naturalWidth) return;
      const [px, py] = point(event), edge = 10 / scale();
      stage.setPointerCapture(event.pointerId);
      if (rect && px > rect.x - edge && px < rect.x + rect.w + edge && py > rect.y - edge && py < rect.y + rect.h + edge) {
        const sides = { left: Math.abs(px - rect.x) < edge, right: Math.abs(px - rect.x - rect.w) < edge, top: Math.abs(py - rect.y) < edge, bottom: Math.abs(py - rect.y - rect.h) < edge };
        drag = { mode: Object.values(sides).some(Boolean) ? "resize" : "move", sides, start: [px, py], from: { ...rect } };
      } else {
        drag = { mode: "draw", start: [px, py] };
      }
    });
    stage.addEventListener("pointermove", (event) => {
      if (!drag) return;
      const [px, py] = point(event), [sx, sy] = drag.start;
      if (drag.mode === "draw") {
        rect = shaped({ x: Math.min(sx, px), y: Math.min(sy, py), w: Math.abs(px - sx), h: Math.abs(py - sy) }, px < sx ? "right" : "left", py < sy ? "bottom" : "top");
      } else if (drag.mode === "move") {
        const { from } = drag;
        rect = { ...from, x: clamp(from.x + px - sx, 0, picture.naturalWidth - from.w), y: clamp(from.y + py - sy, 0, picture.naturalHeight - from.h) };
      } else {
        const { from, sides } = drag;
        let left = from.x, top = from.y, right = from.x + from.w, bottom = from.y + from.h;
        if (sides.left) left = Math.min(px, right - 8);
        if (sides.right) right = Math.max(px, left + 8);
        if (sides.top) top = Math.min(py, bottom - 8);
        if (sides.bottom) bottom = Math.max(py, top + 8);
        rect = shaped({ x: left, y: top, w: right - left, h: bottom - top }, sides.left ? "right" : "left", sides.top ? "bottom" : "top");
      }
      paint();
    });
    stage.addEventListener("pointerup", () => { drag = null; });
    aspect.addEventListener("change", () => { if (rect) { rect = shaped(rect, "left", "top"); paint(); } });
    new ResizeObserver(paint).observe(picture);

    function close(result) {
      document.removeEventListener("keydown", keys, true);
      backdrop.remove();
      resolve(result);
    }
    function keys(event) {
      if (event.key === "Escape") { event.stopPropagation(); close(null); }
      if (event.key === "Enter" && !save.disabled) { event.stopPropagation(); save.click(); }
    }
    document.addEventListener("keydown", keys, true);
    cancel.onclick = () => close(null);
    backdrop.addEventListener("pointerdown", (event) => { if (event.target === backdrop) close(null); });
    save.onclick = () => {
      const x = Math.round(rect.x), y = Math.round(rect.y), w = Math.round(rect.w), h = Math.round(rect.h);
      const canvas = element("canvas", { width: w, height: h });
      canvas.getContext("2d").drawImage(picture, x, y, w, h, 0, 0, w, h);
      save.disabled = true;
      size.textContent = "Saving…";
      const slash = file.lastIndexOf("/");
      const stem = file.slice(slash + 1).replace(/\.[^.]+$/, "");
      canvas.toBlob(async (blob) => {
        try { close(await upload(new File([blob], `${stem} crop.png`, { type: "image/png" }), slash < 0 ? "" : file.slice(0, slash))); }
        catch (error) { size.textContent = `Could not save: ${error.message}`; save.disabled = false; }
      }, "image/png");
    };
  });
}

export function viewUrl(file, type = "input") {
  const slash = file.lastIndexOf("/");
  return api.apiURL(`/view?filename=${encodeURIComponent(file.slice(slash + 1))}&subfolder=${encodeURIComponent(slash < 0 ? "" : file.slice(0, slash))}&type=${type}`);
}

/** A small still of a picture or video in the input folder; what the server cannot shrink is shown itself. */
export function still(kind, file, css, root = "input") {
  const picture = element("img", { src: api.apiURL(`/samuraiforge/browser/thumb?root=${root}&path=${encodeURIComponent(file)}&size=256`), loading: "lazy", draggable: false });
  picture.style.cssText = css;
  picture.addEventListener("error", () => {
    if (kind === "image") { picture.src = viewUrl(file, root); return; }
    const video = element("video", { src: `${viewUrl(file, root)}#t=0.1`, muted: true, preload: "metadata", playsInline: true });
    video.style.cssText = css;
    picture.replaceWith(video);
  }, { once: true });
  return picture;
}

export async function waveform(canvas, url) {
  const g = canvas.getContext("2d");
  try {
    const context = new (window.AudioContext || window.webkitAudioContext)();
    const data = await context.decodeAudioData(await (await fetch(url)).arrayBuffer());
    context.close();
    const samples = data.getChannelData(0), step = Math.max(1, Math.floor(samples.length / canvas.width)), mid = canvas.height / 2;
    g.fillStyle = "#4fb3c8";
    const peaks = Array.from({ length: canvas.width }, (_, x) => {
      let peak = 0;
      for (let k = 0; k < step; k++) peak = Math.max(peak, Math.abs(samples[x * step + k] || 0));
      return peak;
    });
    const loudest = Math.max(...peaks, 1e-6);
    peaks.forEach((peak, x) => g.fillRect(x, mid - (peak / loudest) * mid, 1, Math.max(1, (peak / loudest) * canvas.height)));
  } catch { g.fillStyle = "#fff8"; g.font = "20px sans-serif"; g.fillText("♪ waveform unavailable", 16, canvas.height / 2); }
}

function thumb(item) {
  const url = viewUrl(item.file);
  const box = element("div");
  box.style.cssText = "position:relative;width:100%;aspect-ratio:16/10;border-radius:7px;overflow:hidden;background:#0d1013";
  if (item.kind === "image") {
    const img = element("img", { src: url, loading: "lazy" });
    img.style.cssText = "width:100%;height:100%;object-fit:contain;display:block";
    box.append(img);
  } else if (item.kind === "video") {
    const video = element("video", { src: url + "#t=0.1", muted: true, preload: "metadata", controls: true, playsInline: true });
    video.style.cssText = "width:100%;height:100%;object-fit:contain;display:block";
    box.append(video);
  } else {
    const wave = element("canvas", { width: 600, height: 150 });
    wave.style.cssText = "width:100%;height:calc(100% - 34px);display:block";
    const audio = element("audio", { src: url, controls: true, preload: "metadata" });
    audio.style.cssText = "width:100%;height:34px;display:block";
    box.append(wave, audio);
    waveform(wave, url);
  }
  if (item.enabled === false) box.style.filter = "grayscale(1) brightness(.5)";
  return box;
}

function iconButton(glyph, title, action, danger = false) {
  const button = element("button", { textContent: glyph, type: "button", title });
  button.style.cssText = `padding:0;width:30px;height:28px;line-height:26px;font-size:15px;border-radius:5px;border:1px solid #fff3;background:#0005;color:${danger ? "#ff9a9a" : "#fff"};cursor:pointer`;
  button.addEventListener("click", (event) => { event.stopPropagation(); action(); });
  return button;
}

const FOCUS = [["", "Whole picture"], ["face, hair, neck", "Face and hair"], ["face", "Face only"], ["person", "Whole person"], ["custom", "Own words…"]];
const FOCUS_NUMBERS = [["focus_padding", "Margin", 0.15, 0.05], ["focus_threshold", "Threshold", 0.5, 0.01], ["focus_grow", "Grow px", 0, 1], ["focus_feather", "Feather px", 2, 1]];
const FOCUS_NAMES = ["focus", "focus_crop", "focus_background", ...FOCUS_NUMBERS.map(([name]) => name)];
const CONTROL = "font:12px sans-serif;padding:4px 6px;border-radius:5px;border:1px solid #fff2;background:#0004;color:inherit;min-width:0";

export async function previewFocus(node, item) {
  const backdrop = element("div");
  backdrop.style.cssText = "position:fixed;inset:0;z-index:10002;background:#000c;display:flex;flex-direction:column;gap:10px;align-items:center;justify-content:center;color:#eee;font:14px sans-serif;cursor:pointer";
  const status = element("div", { textContent: "Masking… the first time loads SAM3." });
  backdrop.append(status);
  backdrop.addEventListener("pointerdown", (event) => event.stopPropagation());
  let url = null;
  backdrop.addEventListener("click", () => { if (url) URL.revokeObjectURL(url); backdrop.remove(); });
  document.body.append(backdrop);
  const settings = Object.fromEntries(FOCUS_NAMES.filter((name) => item[name] !== undefined).map((name) => [name, item[name]]));
  for (const name of ["mask_mode", "crop_padding", "mask_grow", "mask_feather", "fill_holes", "clear_disconnected", "min_island"]) {
    // an empty per-picture value means "node default", so the preview sees what the run will use
    const value = item[name] !== undefined && item[name] !== "" ? item[name] : widget(node, name)?.value;
    if (value !== undefined) settings[name] = value;
  }
  try {
    const response = await api.fetchApi("/samuraiforge/v2/focus-preview", { method: "POST", body: JSON.stringify({ file: item.file, settings, checkpoint: widget(node, "sam3_checkpoint")?.value || "auto" }) });
    if (!response.ok) throw new Error(await response.text());
    url = URL.createObjectURL(await response.blob());
    const picture = element("img", { src: url, alt: "What the model receives" });
    picture.style.cssText = "max-width:92vw;max-height:85vh;object-fit:contain;border:1px solid #fff4";
    status.textContent = "This is what the model receives. Click to close.";
    backdrop.append(picture);
  } catch (error) { status.textContent = `${error.message} (click to close)`; }
}

// A picture's description is edited on its card and on the Prompt node: both are one value, kept in step while typing
const describers = new Map();

export function describe(refs, index, text) {
  const store = widget(refs, "items");
  const items = read(refs);
  if (!store || !items[index]) return;
  items[index].description = text;
  store.value = JSON.stringify(items);
  store.callback?.(store.value);
  for (const [field, at] of describers) {
    if (!field.isConnected) describers.delete(field);
    else if (at.refs === refs && at.index === index && field !== document.activeElement) {
      field.value = text;
      field.dispatchEvent(new Event("input"));
    }
  }
}

export function watchDescription(refs, index, field) {
  describers.set(field, { refs, index });
  field.addEventListener("input", (event) => { if (event.isTrusted) describe(refs, index, field.value); });
}

const IMAGE_NODES = ["SAMURAI_V2_IMAGE_REFERENCES", "SAMURAI_V2_IMAGE_CHARACTER"];
// what each family makes of the pictures: how many it reads at most and what the prompt calls them. Krea has its own A and B
const FAMILY_PICTURES = {
  krea2: { label: "Krea 2", most: 2 },
  moss_image: { label: "MOSS Image", most: 4, call: (number) => `image ${number}` },
  anima: { label: "Anima", most: 3, call: (number) => `image ${number}` },
  minimax_image: { label: "MiniMax H3 Image", most: 16, call: (number) => `picture ${number}` },
};

/** The model family and edit job a picture list feeds, from the Load Image Model node on its pipe; {} for any other list. */
export function pictureJob(node) {
  if (!IMAGE_NODES.includes(node.type)) return {};
  const graph = node.graph || app.graph;
  let model = node;
  for (let depth = 0; depth < 40 && model && model.type !== "SAMURAI_V2_IMAGE_MODEL"; depth += 1) {
    const link = model.inputs?.find((entry) => entry.name === "pipe" && entry.link != null)?.link;
    model = link == null ? null : graph?.getNodeById?.((graph.getLink?.(link) ?? graph.links?.get?.(link) ?? graph.links?.[link])?.origin_id);
  }
  const family = model && widget(model, "family")?.value;
  if (!FAMILY_PICTURES[family]) return {};
  const character = node.type === "SAMURAI_V2_IMAGE_CHARACTER";
  return { family, character: character || widget(model, "edit_mode")?.value === "person into scene", slots: family === "krea2" && !character, single: family === "krea2" && character };
}

// A and B are Krea's. In another family's list the old picks become what they meant: the order of the cards, and off
function orderInstead(node) {
  const items = read(node);
  if (!items.some((item) => item.slot)) return;
  const place = (item) => ({ a: 0, b: 1 })[item.slot] ?? 2;
  const pictures = items.filter((item) => item.kind === "image").sort((one, two) => place(one) - place(two));
  for (const item of pictures) {
    if (item.slot === "none") item.enabled = false;
    delete item.slot;
  }
  write(node, items.map((item) => (item.kind === "image" ? pictures.shift() : item)));
}

/** What a card's picture is for this model, in its own words: [text, whether it is left out]. */
function pictureRole(node, index, job) {
  const items = read(node), item = items[index], { label, most, call } = FAMILY_PICTURES[job.family];
  if (item.enabled === false) return ["off", true];
  const number = items.slice(0, index + 1).filter((entry) => entry.kind === "image" && entry.enabled !== false).length;
  if (job.single) return number === 1 ? ["the character", false] : ["not read: Krea takes one picture of the character", true];
  if (number > most) return [`not read: ${label} takes ${most}`, true];
  if (job.character) return [`${call(number)} · ${number === 1 ? "the character" : "the same one again, or someone else"}`, false];
  return [`${call(number)} · ${number === 1 ? "the one being edited" : "lends something"}`, false];
}

function pictureHint(job) {
  if (job.slots) return "Krea 2: image A is the picture being edited, image B lends a person, a place or a thing. The Edit row on Image Prompt says how many the job takes.";
  if (job.single) return "Krea 2 reads one picture of the character: a sharp one with the face large.";
  const { label, most, call } = FAMILY_PICTURES[job.family];
  if (job.character) return `${label}: up to ${most} pictures. The same character from more sides, or a second one: "the man from ${call(2)}". Drag a card to reorder.`;
  return `${label}: ${call(1)} is edited, up to ${most - 1} more can lend something: "she wears the jacket from ${call(2)}". Drag a card to reorder.`;
}

// Krea edit pictures are A, B or not used: rows from the old auto order take the free slots in list order
function kreaSlots(node) {
  const items = read(node);
  let changed = false;
  for (const entry of items) {
    if (entry.kind !== "image" || (entry.enabled === false && !entry.auto_off) || entry.slot === "a" || entry.slot === "b" || entry.slot === "none") continue;
    entry.slot = ["a", "b"].find((name) => !items.some((other) => other.slot === name)) || "none";
    changed = true;
  }
  if (changed) write(node, items);
}

export function focusControls(node, item, index, redraw) {
  const box = element("div");
  box.style.cssText = "display:flex;flex-direction:column;gap:4px;min-width:0";
  const set = (changes) => {
    const items = read(node);
    Object.assign(items[index], changes);
    write(node, items);
    redraw();
  };
  const labelled = (text, control) => {
    const label = element("label");
    label.style.cssText = "display:flex;gap:5px;align-items:center;justify-content:space-between;white-space:nowrap;min-width:0";
    const caption = element("span", { textContent: text });
    caption.style.cssText = "overflow:hidden;text-overflow:ellipsis";
    label.append(caption, control);
    return label;
  };
  const job = pictureJob(node);
  if (job.slots) {
    // which of Krea's two places this picture fills: ten rows in the list, one or two in the run
    const slot = element("select");
    slot.style.cssText = `${CONTROL};flex:1;max-width:100%`;
    for (const [value, title] of [["a", "image A (edited)"], ["b", "image B"], ["none", "not used"]]) slot.append(new Option(title, value));
    slot.value = item.slot || "none";
    slot.addEventListener("change", () => {
      const items = read(node);
      // one picture is A and one is B: the picture that had the slot gives it up
      if (slot.value !== "none") for (const [other, entry] of items.entries()) if (other !== index && entry.slot === slot.value) entry.slot = "none";
      items[index].slot = slot.value;
      write(node, items);
      redraw();
    });
    box.append(labelled("Krea slot", slot));
  } else if (job.family) {
    const [text, out] = pictureRole(node, index, job);
    const role = element("div", { textContent: text });
    role.style.cssText = `font:600 12px sans-serif;color:${out ? "#ffb870" : "#9fd6b4"}`;
    box.append(role);
  }
  const preset = element("select");
  preset.style.cssText = `${CONTROL};flex:1;max-width:100%`;
  for (const [value, title] of FOCUS) preset.append(new Option(title, value));
  const current = item.focus || "";
  const own = item.focus_own || (current && !FOCUS.some(([value]) => value === current));
  preset.value = own ? "custom" : current;
  preset.addEventListener("change", () => set(preset.value === "custom" ? { focus_own: true } : { focus_own: false, focus: preset.value }));
  box.append(labelled("Focus", preset));
  if (own) {
    const words = element("input", { value: current, placeholder: "what to keep, e.g. torso, red jacket, dog" });
    words.style.cssText = CONTROL;
    words.addEventListener("change", () => set({ focus: words.value }));
    box.append(words);
  }
  if (!current) return box;
  const details = element("details", { open: Boolean(item.focus_open) });
  const summary = element("summary", { textContent: "Crop options" });
  summary.style.cssText = "cursor:pointer;opacity:.8";
  // remembered without a redraw, which would rebuild the card under the pointer
  summary.addEventListener("click", () => { const items = read(node); items[index].focus_open = !details.open; write(node, items); });
  const grid = element("div");
  grid.style.cssText = "display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:4px 10px;padding-top:4px;overflow:hidden";
  const crop = element("input", { type: "checkbox", checked: item.focus_crop === true });
  crop.addEventListener("change", () => set({ focus_crop: crop.checked }));
  const background = element("select");
  background.style.cssText = `${CONTROL};width:100%;max-width:100%`;
  for (const [value, title] of [["keep", "keep (crop only)"], ["grey", "cut out on grey"], ["white", "cut out on white"], ["black", "cut out on black"]]) background.append(new Option(title, value));
  background.value = item.focus_background || "keep";
  background.addEventListener("change", () => set({ focus_background: background.value }));
  grid.append(labelled("Crop", crop), labelled("Background", background));
  // mask refinement per picture; empty falls back to the node's own value
  const maskMode = element("select");
  maskMode.style.cssText = `${CONTROL};width:100%`;
  for (const [value, title] of [["", "node default"], ["no mask", "no mask"], ["mask only", "mask only"], ["crop to mask", "crop to mask"]]) maskMode.append(new Option(title, value));
  maskMode.value = item.mask_mode || "";
  maskMode.addEventListener("change", () => set({ mask_mode: maskMode.value }));
  grid.append(labelled("Mask", maskMode));
  for (const [name, title, fallback, step] of [["mask_grow", "Grow mask px", 0, 1], ["mask_feather", "Feather mask px", 0, 1],
                                                ["min_island", "Island %", 0.5, 0.1], ["crop_padding", "Crop margin", 0.15, 0.05]]) {
    const input = element("input", { type: "number", step, placeholder: String(fallback), value: item[name] ?? "" });
    input.style.cssText = `${CONTROL};width:100%`;
    input.addEventListener("change", () => set({ [name]: input.value === "" ? undefined : Number(input.value) }));
    grid.append(labelled(title, input));
  }
  const fill = element("input", { type: "checkbox", checked: item.fill_holes === true });
  fill.addEventListener("change", () => set({ fill_holes: fill.checked }));
  const clear = element("input", { type: "checkbox", checked: item.clear_disconnected === true });
  clear.addEventListener("change", () => set({ clear_disconnected: clear.checked }));
  grid.append(labelled("Fill holes", fill), labelled("Clear islands", clear));
  // the mask edge only shows when the subject is cut out
  const numbers = background.value === "keep" ? FOCUS_NUMBERS.filter(([name]) => name !== "focus_grow" && name !== "focus_feather") : FOCUS_NUMBERS;
  for (const [name, title, fallback, step] of numbers) {
    const input = element("input", { type: "number", step, value: item[name] ?? fallback });
    input.style.cssText = `${CONTROL};width:100%`;
    input.addEventListener("change", () => set({ [name]: input.value === "" ? fallback : Number(input.value) }));
    grid.append(labelled(title, input));
  }
  details.append(summary, grid);
  const preview = element("button", { type: "button", textContent: "Preview what the model receives" });
  preview.style.cssText = `${CONTROL};cursor:pointer;width:100%;max-width:100%`;
  preview.addEventListener("click", () => previewFocus(node, read(node)[index]));
  box.append(details, preview);
  return box;
}

function card(node, item, index, redraw) {
  const box = element("div");
  box.style.cssText = "display:flex;flex-direction:column;gap:4px;padding:5px;border-radius:8px;background:#0003;border:1px solid #fff2;min-width:0";
  // a card drags only from its picture or its empty space: on text and controls the mouse selects as usual
  box.addEventListener("pointerdown", (event) => { box.draggable = !event.target.closest("input, select, summary, label, button, video, audio, [data-text]"); });
  box.addEventListener("dragstart", (event) => { if (box.draggable) event.dataTransfer.setData(CARD, String(index)); });
  box.addEventListener("dragend", () => { box.draggable = false; });
  box.addEventListener("pointerup", () => { box.draggable = false; });
  // a click on the picture or the card's empty space selects it: a pasted file then takes its place
  box.addEventListener("click", (event) => {
    if (event.target.closest("input, select, summary, label, button, video, audio, [data-text], details")) return;
    node.samuraiforgeRefSelected = node.samuraiforgeRefSelected === index ? null : index;
    redraw();
  });
  const selected = node.samuraiforgeRefSelected === index;
  if (selected) box.style.outline = "2px solid #6aa8d8";
  box.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes(CARD)) event.preventDefault(); });
  box.addEventListener("drop", (event) => {
    const data = event.dataTransfer.getData(CARD);
    if (!data) return;
    event.preventDefault();
    const from = Number(data);
    if (from === index) return;
    const items = read(node);
    const [moved] = items.splice(from, 1);
    items.splice(from < index ? index - 1 : index, 0, moved);
    node.samuraiforgeRefSelected = null;
    write(node, items);
    redraw();
  });

  const tools = element("div");
  tools.style.cssText = "display:flex;gap:3px;justify-content:flex-end";
  const toggle = iconButton(item.enabled === false ? "◻" : "◼", "Enabled", () => {
    const items = read(node);
    items[index].enabled = items[index].enabled === false;
    delete items[index].auto_off;
    write(node, items);
    redraw();
  });
  tools.append(
    iconButton("↑", "Move up", () => {
      const items = read(node);
      if (index === 0) return;
      [items[index - 1], items[index]] = [items[index], items[index - 1]];
      node.samuraiforgeRefSelected = null;
      write(node, items);
      redraw();
    }),
    iconButton("↓", "Move down", () => {
      const items = read(node);
      if (index >= items.length - 1) return;
      [items[index + 1], items[index]] = [items[index], items[index + 1]];
      node.samuraiforgeRefSelected = null;
      write(node, items);
      redraw();
    }),
    toggle,
    iconButton("✕", "Remove", () => {
      const items = read(node);
      items.splice(index, 1);
      node.samuraiforgeRefSelected = null;
      write(node, items);
      redraw();
    }, true),
  );

  const name = element("input", { value: item.name || "", placeholder: "name" });
  name.style.cssText = "font:600 13px sans-serif;padding:6px 8px;border-radius:5px;border:1px solid #fff2;background:#0004;color:inherit;min-width:0";
  name.addEventListener("change", () => {
    const items = read(node);
    items[index].name = name.value;
    write(node, items);
  });

  const description = element("input", { value: item.description || "", placeholder: "what it shows" });
  description.style.cssText = "font:12px sans-serif;padding:6px 8px;border-radius:5px;border:1px solid #fff2;background:#0004;color:inherit;min-width:0;opacity:.9";
  watchDescription(node, index, description);
  description.addEventListener("change", () => write(node, read(node)));

  const file = element("div", { textContent: item.file, title: item.file });
  file.dataset.text = "";
  file.style.cssText = "font:10px monospace;opacity:.55;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;cursor:text";

  const preview = thumb(item);
  const swap = iconButton("⇄", "Replace this file; name and description stay", () => replace(node, index, item.kind, redraw));
  swap.style.cssText += ";position:absolute;top:5px;right:5px;background:#000a;z-index:2";
  preview.append(swap);
  if (item.kind === "image") {
    const cut = iconButton("✂", "Crop by hand: saves a cut copy next to the original and uses it here; name and description stay", async () => {
      const path = await cropImage(item.file);
      if (!path) return;
      const items = read(node);
      items[index].original ??= items[index].file;
      items[index].file = path;
      write(node, items);
      redraw();
    });
    cut.style.cssText += ";position:absolute;top:5px;right:36px;background:#000a;z-index:2";
    preview.append(cut);
    if (item.original) {
      const back = iconButton("↺", `Back to the uncropped picture (${item.original})`, () => {
        const items = read(node);
        items[index].file = items[index].original;
        delete items[index].original;
        write(node, items);
        redraw();
      });
      back.style.cssText += ";position:absolute;top:5px;right:67px;background:#000a;z-index:2";
      preview.append(back);
    }
  }
  const chosen = element("div", { textContent: "Selected: Ctrl+V puts a new file here, everything else stays. Click again to deselect." });
  chosen.style.cssText = "font:11px sans-serif;color:#9fc7e4";
  box.append(preview, tools, ...(selected ? [chosen] : []), name, description, ...(item.kind === "image" ? [focusControls(node, item, index, redraw)] : []), file);
  return box;
}

function replace(node, index, kind, redraw) {
  const set = (path) => {
    const items = read(node);
    items[index].file = path;
    write(node, items);
    redraw();
  };
  if (kind !== "image") {
    const close = openMediaLibrary(kind, "Click one to use instead.", (name) => { set(name); close(); });
    return;
  }
  const close = openLibrary("Click the picture to use instead, or paste one with Ctrl+V.", (name) => { set(name); close(); },
    async ([file]) => { set(await upload(file)); close(); });
}

// Upload… and Paste side by side, for every picker window; both hand over the chosen files
function fileButtons(kinds, accept, take, status) {
  const picker = element("input", { type: "file", accept, multiple: true });
  picker.addEventListener("change", async () => {
    try { if (picker.files.length) await take([...picker.files]); }
    catch (error) { status.textContent = error.message; }
    picker.value = "";
  });
  const own = element("button", { textContent: "Upload…", type: "button", title: "Upload files from this computer" });
  const paste = element("button", { textContent: "Paste from clipboard", type: "button", title: "Use the file on the clipboard (Ctrl+V works too)" });
  for (const control of [own, paste]) control.style.cssText = "padding:7px 14px;font:13px sans-serif";
  own.addEventListener("click", () => picker.click());
  paste.addEventListener("click", async () => {
    try { await take([await readClipboard(kinds)]); }
    catch (error) { status.textContent = error.message; }
  });
  return [own, paste];
}

// The nodes read their files from the input folder, so a result that is picked is copied there, under from_output and its own folder; picking it again gives the same copy.
async function fromOutput(name) {
  const blob = await (await fetch(viewUrl(name, "output"))).blob(), slash = name.lastIndexOf("/");
  return upload(new File([blob], name.slice(slash + 1), { type: blob.type }), `from_output${slash < 0 ? "" : `/${name.slice(0, slash)}`}`, "input", true);
}

// the videos or voices of the input folder, or the finished ones of the output folder: search, hover a video to preview it, press ▶ to hear a voice
// a video from this computer goes to the temp folder when only a frame of it is wanted. Pictures are listed here from the output folder only; the input folder has its own library
export function openMediaLibrary(kind, hint, onPick, forFrame = false) {
  const WORD = { video: "videos", audio: "voices", image: "pictures" }[kind];
  const backdrop = element("div");
  backdrop.style.cssText = "position:fixed;inset:0;z-index:10001;background:#0009;display:flex;align-items:center;justify-content:center";
  const card = element("div");
  card.style.cssText = "width:min(1180px,95vw);height:min(800px,92vh);display:flex;flex-direction:column;gap:8px;padding:12px;box-sizing:border-box;background:var(--comfy-menu-bg,#222);color:var(--input-text,#ddd);border:1px solid #555;border-radius:8px;font:13px sans-serif";
  const bar = element("div");
  bar.style.cssText = "display:flex;gap:8px;align-items:center;flex-wrap:wrap";
  const close = element("button", { textContent: "Close", type: "button" });
  close.style.cssText = "padding:7px 14px;font:13px sans-serif";
  const search = element("input", { type: "search", placeholder: `Search ${WORD} by name or folder` });
  search.style.cssText = "flex:1 1 220px;min-width:140px;padding:7px;font:13px sans-serif;background:var(--comfy-input-bg,#333);color:inherit;border:1px solid var(--border-color,#555);border-radius:4px";
  const status = element("span", { textContent: hint });
  status.style.cssText = "opacity:.75";
  const folder = element("select");
  folder.style.cssText = "padding:7px;font:13px sans-serif";
  folder.append(...(kind === "image" ? [] : [new Option("Input folder", "input")]), new Option("Output folder (your results)", "output"));
  const own = forFrame ? "temp" : "input";
  const files = kind === "image" ? [] : fileButtons([kind], `${kind}/*`, async (chosen) => { for (const file of chosen) await onPick(await upload(file, "", own), status, own); }, status);
  // a frame is cut from the video where it lies; anything else is used from the input folder
  const pick = async (name) => {
    if (forFrame || folder.value !== "output") return onPick(name, status, folder.value);
    status.textContent = `Copying ${name.split("/").pop()} to the input folder…`;
    return onPick(await fromOutput(name), status, "input");
  };
  bar.append(close, folder, search, ...files, status);
  const grid = element("div");
  grid.style.cssText = `flex:1;min-height:0;overflow:auto;display:grid;gap:8px;align-content:start;grid-template-columns:repeat(auto-fill,minmax(${{ video: 240, audio: 320, image: 160 }[kind]}px,1fr))`;
  card.append(bar, grid);
  backdrop.append(card);

  const sound = new Audio();
  let playing = null;
  const cleanup = () => { sound.pause(); unpaste(); backdrop.remove(); };
  close.onclick = cleanup;
  const unpaste = kind === "image" ? () => {} : pasteWindow([kind], async ([file]) => onPick(await upload(file, "", own), status, own));

  let names = [];
  const draw = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const shown = names.filter((name) => words.every((word) => name.toLowerCase().includes(word)));
    status.textContent = `${shown.length} of ${names.length} ${WORD}, newest first. ${hint}`;
    grid.replaceChildren(...shown.map((name) => {
      const tile = element("div", { title: name });
      tile.style.cssText = "display:flex;flex-direction:column;gap:4px;padding:5px;border:1px solid var(--border-color,#555);border-radius:6px;cursor:pointer;min-width:0";
      const label = element("div", { textContent: name.split("/").pop() });
      label.style.cssText = "overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
      const below = name.includes("/") ? element("div", { textContent: name.slice(0, name.lastIndexOf("/")) }) : null;
      if (below) below.style.cssText = "font-size:12px;opacity:.7;overflow:hidden;text-overflow:ellipsis;white-space:nowrap";
      if (kind === "image") {
        tile.append(still("image", name, "width:100%;aspect-ratio:1/1;object-fit:contain;background:#0d1013;border-radius:4px", folder.value), label, ...(below ? [below] : []));
        tile.addEventListener("click", () => pick(name));
        return tile;
      }
      if (kind === "video") {
        const box = element("div");
        box.style.cssText = "position:relative;width:100%;aspect-ratio:16/10;background:#0d1013;border-radius:4px;overflow:hidden";
        box.append(still("video", name, "width:100%;height:100%;object-fit:contain", folder.value));
        // the file itself is fetched only for the tile the pointer is on
        let video = null;
        tile.addEventListener("mouseenter", () => {
          video = element("video", { src: viewUrl(name, folder.value), muted: true, loop: true, playsInline: true });
          video.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:contain";
          box.append(video);
          video.play().catch(() => {});
        });
        tile.addEventListener("mouseleave", () => { video?.removeAttribute("src"); video?.load(); video?.remove(); });
        tile.append(box);
      } else {
        const play = element("button", { textContent: "▶", type: "button", title: "Listen" });
        play.style.cssText = "padding:6px 12px;font:13px sans-serif;flex:none";
        play.addEventListener("click", (event) => {
          event.stopPropagation();
          const stop = playing === play;
          sound.pause();
          if (playing) playing.textContent = "▶";
          playing = null;
          if (stop) return;
          sound.src = viewUrl(name, folder.value);
          sound.play().catch(() => {});
          play.textContent = "■";
          playing = play;
          sound.onended = () => { play.textContent = "▶"; playing = null; };
        });
        const row = element("div");
        row.style.cssText = "display:flex;gap:8px;align-items:center;min-width:0";
        const text = element("div");
        text.style.cssText = "min-width:0;flex:1";
        text.append(label, ...(below ? [below] : []));
        row.append(play, text);
        tile.append(row);
        tile.addEventListener("click", () => pick(name));
        return tile;
      }
      tile.append(label, ...(below ? [below] : []));
      tile.addEventListener("click", () => pick(name));
      return tile;
    }));
    if (!shown.length) grid.textContent = names.length ? "Nothing matches that search." : `No ${kind} files in the ${folder.value} folder yet${kind === "image" ? "." : "; use Upload."}`;
  };
  search.addEventListener("input", draw);
  const list = () => {
    const root = folder.value;
    api.fetchApi(`/samuraiforge/v2/media?kind=${kind}&root=${root}`).then((response) => response.json()).then((data) => { if (root === folder.value) { names = data.newest || data.files || []; draw(); } })
      .catch(() => { grid.textContent = "The file list could not be loaded."; });
  };
  folder.addEventListener("change", list);
  list();
  backdrop.addEventListener("pointerdown", (event) => event.stopPropagation());
  backdrop.addEventListener("click", (event) => { if (event.target === backdrop) cleanup(); });
  document.body.append(backdrop);
  return cleanup;
}

// pictures in the input folder; onFiles takes uploaded or pasted pictures. A frame of a video is saved there first and picked like any other
export function openLibrary(hint, onPick, onFiles) {
  const backdrop = element("div");
  backdrop.style.cssText = "position:fixed;inset:0;z-index:10001;background:#0009;display:flex;align-items:center;justify-content:center";
  const card = element("div");
  card.style.cssText = "width:min(1180px,95vw);height:min(800px,92vh);display:flex;flex-direction:column;padding:12px;box-sizing:border-box;background:var(--comfy-menu-bg,#222);border:1px solid #555;border-radius:8px";
  const bar = element("div");
  bar.style.cssText = "display:flex;gap:8px;align-items:center;margin-bottom:7px";
  const count = element("span", { textContent: hint });
  const close = element("button", { textContent: "Close", type: "button" });
  close.style.cssText = "padding:7px 14px;font:13px sans-serif";
  bar.append(close, count);
  card.append(bar);
  backdrop.append(card);
  let library;
  const take = async (files) => {
    const pictures = files.filter((file) => !isVideo(file));
    if (pictures.length) await onFiles(pictures, count);
    for (const file of files.filter(isVideo)) {
      const name = await uploadPicture(file);
      if (name) await onPick(name, count);
    }
  };
  const unpaste = pasteWindow(["image", "video"], take);
  const cleanup = () => { library?.destroy(); unpaste(); backdrop.remove(); };
  close.onclick = cleanup;
  const frame = element("button", { textContent: "Frame from a video…", type: "button", title: "Pick one frame of a video and use it as the picture" });
  frame.style.cssText = "padding:7px 14px;font:13px sans-serif";
  frame.addEventListener("click", () => chooseFrame((name) => onPick(name, count)));
  const results = element("button", { textContent: "From your results…", type: "button", title: "Pick a finished picture from the output folder; it is copied to the input folder for you" });
  results.style.cssText = "padding:7px 14px;font:13px sans-serif";
  results.addEventListener("click", () => { const shut = openMediaLibrary("image", "Click a result to use it.", async (name) => { shut(); await onPick(name, count); }); });
  const extraControls = [...fileButtons(["image", "video"], "image/*,video/*", take, count), frame, results];
  library = createLibrary(card, { current: "", extraControls, onPick: (name) => onPick(name, count) });
  backdrop.addEventListener("pointerdown", (event) => event.stopPropagation());
  backdrop.addEventListener("click", (event) => { if (event.target === backdrop) cleanup(); });
  document.body.append(backdrop);
  return cleanup;
}

function append(node, kind, file, description = "") {
  const items = read(node);
  items.push({ kind, file, name: `${kind} ${items.filter((item) => item.kind === kind).length + 1}`, description, enabled: true });
  write(node, items);
}

function laneOf(file, kinds) {
  if (file.type.startsWith("video")) return kinds.includes("video") ? "video" : "image";
  return file.type.startsWith("audio") ? "audio" : "image";
}

// dropped and pasted files go to the lane of their own type; where only pictures are taken, a video gives one frame
async function addFiles(node, files, redraw, kinds = LANES.map(([name]) => name)) {
  for (const file of files) {
    const kind = laneOf(file, kinds);
    if (!kinds.includes(kind)) continue;
    const path = kind === "image" ? await uploadPicture(file) : await upload(file);
    if (path) append(node, kind, path);
  }
  redraw();
}

function pickFromLibrary(node, redraw) {
  const add = (name, status) => {
    append(node, "image", name);
    redraw();
    status.textContent = `Added ${name}. Click more, paste with Ctrl+V or Close.`;
  };
  openLibrary("Click pictures to add them, or paste with Ctrl+V; Close when done.", add,
    async (files, status) => { for (const file of files) add(await upload(file), status); });
}

/** A saved character's pictures as references: the pinned ones first, each with what it shows. */
async function pickPerson(node, redraw) {
  const { openPeople } = await import("./samuraiforge_people.js");
  openPeople({
    onUse: (person) => {
      for (const picture of [...person.pictures].sort((one, other) => Number(other.pin) - Number(one.pin))) append(node, "image", picture.file, picture.note);
      redraw();
    },
  });
}

function pickFromMedia(node, kind, redraw) {
  openMediaLibrary(kind, "Click to add; Close when done.", (name, status) => {
    append(node, kind, name);
    redraw();
    status.textContent = `Added ${name.split("/").pop()}. Click more or Close.`;
  });
}

export function referenceBoard(node, options = {}) {
  const kinds = options.kinds || LANES.map(([name]) => name);
  const root = element("div");
  root.style.cssText = "position:relative;width:100%;height:100%;min-width:0;overflow:hidden;contain:layout paint;border-radius:8px;background:linear-gradient(180deg,#0006,#0002)";
  const list = element("div");
  list.style.cssText = "position:absolute;inset:0;overflow:auto;display:flex;flex-direction:column;gap:10px;padding:8px;color:var(--input-text);font:12px sans-serif;user-select:text";
  root.append(list);
  root.addEventListener("pointerdown", (event) => event.stopPropagation());
  root.addEventListener("wheel", (event) => event.stopPropagation());
  // the browser's own right-click menu (copy, paste) instead of the graph's
  root.addEventListener("contextmenu", (event) => event.stopPropagation());
  root.addEventListener("dragover", (event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); });
  root.addEventListener("drop", async (event) => {
    if (!event.dataTransfer.files.length) return;
    event.preventDefault();
    await addFiles(node, event.dataTransfer.files, redraw, kinds);
  });
  pasteNode(node, root, kinds.includes("video") ? kinds : [...kinds, "video"], async (files) => {
    const items = read(node), index = node.samuraiforgeRefSelected, held = items[index];
    // with a card selected one pasted file of its kind replaces its file; name, description and focus settings stay
    if (held && files.length === 1 && laneOf(files[0], kinds) === held.kind) {
      const path = held.kind === "image" ? await uploadPicture(files[0]) : await upload(files[0]);
      if (!path) return;
      const fresh = read(node);
      fresh[index].file = path;
      write(node, fresh);
      redraw();
      return;
    }
    await addFiles(node, files, redraw, kinds);
  });

  const redraw = () => {
    const job = pictureJob(node);
    if (job.slots) kreaSlots(node);
    else if (job.family) orderInstead(node);
    root.dataset.job = JSON.stringify(job);
    list.replaceChildren();
    const items = read(node);
    for (const [kind, lane, accept] of LANES.filter(([name]) => kinds.includes(name))) {
      const group = element("div");
      group.style.cssText = "display:flex;flex-direction:column;gap:6px;border:1px solid #fff2;border-radius:9px;padding:6px;background:#ffffff08";
      const head = element("div");
      head.style.cssText = "display:flex;align-items:center;justify-content:space-between;font:600 12px sans-serif;letter-spacing:.02em";
      head.append(element("span", { textContent: `${lane} · ${items.filter((item) => item.kind === kind).length}` }));
      const picker = element("input", { type: "file", accept, multiple: true });
      picker.style.display = "none";
      const add = iconButton("＋ " + lane.slice(0, -1), kind === "image" ? "Add pictures, or a video to take one frame from" : `Add ${lane}`, () => picker.click());
      add.style.width = "auto";
      add.style.padding = "0 8px";
      add.textContent = `+ ${lane.slice(0, -1)}`;
      picker.addEventListener("change", async () => {
        for (const file of picker.files || []) {
          const path = kind === "image" ? await uploadPicture(file) : await upload(file);
          if (path) append(node, kind, path);
        }
        redraw();
      });
      head.append(add, picker);
      const library = iconButton("Library…", `Add ${lane.toLowerCase()} from the input folder`, () => (kind === "image" ? pickFromLibrary(node, redraw) : pickFromMedia(node, kind, redraw)));
      library.style.width = "auto"; library.style.padding = "0 10px"; library.style.marginLeft = "6px";
      head.append(library);
      if (kind === "image" && !kinds.includes("video")) {
        const saved = iconButton("Saved character…", "Add the pictures of a character saved in the pack. The Director and the sidebar use the same ones", () => pickPerson(node, redraw));
        saved.style.width = "auto"; saved.style.padding = "0 10px"; saved.style.marginLeft = "6px";
        head.append(saved);
      }
      group.append(head);

      const grid = element("div");
      grid.style.cssText = "display:grid;grid-template-columns:repeat(auto-fill,minmax(var(--pfr-card,260px),1fr));gap:6px";
      const entries = items.map((item, index) => ({ item, index })).filter(({ item }) => item.kind === kind);
      for (const entry of entries) grid.append(card(node, entry.item, entry.index, redraw));
      const hint = element("div", { textContent: kinds.includes("video") ? "drop files here or paste with Ctrl+V" : "drop pictures, or a video to take a frame from, or paste with Ctrl+V" });
      hint.style.cssText = "grid-column:1/-1;text-align:center;font:11px sans-serif;opacity:.45;border:1px dashed #fff3;border-radius:6px;padding:8px";
      group.append(grid, entries.length ? hint : hint);
      list.append(group);
    }
    const tags = [["image", "<Picture N>"], ["video", "<Video N>"], ["audio", "<Audio N>"]].filter(([name]) => kinds.includes(name)).map(([, tag]) => tag).join(", ");
    const note = element("div", { textContent: job.family ? pictureHint(job) : `The order fills ${tags}. Drag a card to reorder.` });
    note.style.cssText = "font:11px sans-serif;opacity:.55;text-align:center";
    list.append(note);
  };

  const store = widget(node, "items");
  if (store) {
    store.computeSize = () => [0, -4];
    store.hidden = true;
    for (const holder of [store.element, store.inputEl]) if (holder) holder.style.display = "none";
  }
  redraw();
  // the cards say what the model on the pipe makes of them: drawn again when that is another one
  const follow = () => { if (JSON.stringify(pictureJob(node)) !== root.dataset.job && !root.contains(document.activeElement)) redraw(); };
  return { root, redraw, follow };
}

app.registerExtension({
  name: "Samurai Forge.V2.References",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      created?.apply(this, arguments);
      this.size = [980, 1180];
      const board = referenceBoard(this);
      this.addDOMWidget("reference_lanes", "samuraiforge_refs", board.root, { serialize: false, getMinHeight: () => 760 });
      this.samuraiforgeRefsRedraw = board.redraw;
    };
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      requestAnimationFrame(() => this.samuraiforgeRefsRedraw?.());
      return result;
    };
  },
});

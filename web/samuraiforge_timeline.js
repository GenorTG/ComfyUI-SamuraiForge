// The Video Director's timeline: the prompt track (one block per rendered part) over picture, video, audio and sound tracks.
import { still, viewUrl, waveform } from "./samuraiforge_refs.js";
import { C, keepFocus, pressable } from "./samuraiforge_theme.js";

export const FPS = 24;
export const ASSET = "application/x-samuraiforge-asset"; // the drag type of an asset card
export const TRACKS = [
  { id: "parts", label: "Prompt", height: 108 },
  { id: "picture", label: "Pictures", height: 66, kind: "image", hint: "drop a picture on its moment" },
  { id: "video", label: "Video", height: 58, kind: "video", hint: "drop a video to follow or to go on from" },
  { id: "audio", label: "Audio", height: 58, kind: "audio", hint: "drop sound or music where it plays" },
  { id: "sound", label: "Soundscape", height: 40 },
];
export const TRACK_OF = { image: "picture", video: "video", audio: "audio" };
const LABEL = 96, PICTURE = 84;
const PART_COLOURS = ["#2d5f86", "#2f6e63"];

export function element(tag, style = "", props = {}) {
  const result = Object.assign(document.createElement(tag), props);
  result.style.cssText = style;
  return result;
}
export const clock = (seconds) => {
  const sign = seconds < 0 ? "-" : "", value = Math.abs(seconds);
  return `${sign}${String(Math.floor(value / 60)).padStart(2, "0")}:${(value % 60).toFixed(2).padStart(5, "0")}`;
};

const align = (frames) => { while (frames % 17 !== 5) frames += 1; return frames; };
function carried(count, available) {
  const held = Math.max(1, Math.min(count, available));
  return held < 5 ? 1 : held - ((held - 5) % 17);
}

// the same numbers the render uses: every part's first new frame, new frames and replayed frames
export function layout(parts, continuity, lead, fallback) {
  let start = 0, previous = lead, surplus = 0;
  return parts.map((part, index) => {
    const carries = previous > 1 && (index === 0 || ((continuity.mode ?? "continue") === "continue" && !part.new_scene));
    let overlap = carries ? carried(continuity.carried_frames ?? 22, previous) : 0;
    if (overlap <= 1) overlap = 0;
    // a part comes out up to 16 frames longer than asked, so the next one asks for that much less
    const asked = Math.ceil((Number(part.seconds ?? fallback) || 5) * FPS);
    const frames = align(Math.max(5, asked - surplus + overlap));
    surplus += frames - overlap - asked;
    const span = { start, frames: frames - overlap, overlap };
    start += span.frames;
    previous = frames;
    return span;
  });
}

export function partAt(spans, frame) {
  const found = spans.findIndex((span) => frame < span.start + span.frames);
  return found < 0 ? spans.length - 1 : found;
}

// how the model is given a part, from what the timeline holds
export function partMode(model, index) {
  const { parts, spans, clips, assets, continuity, lead } = model;
  const referenced = assets.some((item) => item.ref !== false && item.enabled !== false);
  const joins = index > 0 && !parts[index].new_scene && (continuity.mode ?? "continue") !== "independent";
  if (referenced) return joins ? "references, continues" : lead && index === 0 ? "references, goes on" : "references";
  if (joins) return "continues";
  if (index === 0 && lead) return "goes on from video";
  const span = spans[index], frames = clips.filter((clip) => clip.track === "picture").map((clip) => Math.round(clip.start * FPS) - span.start);
  const first = frames.some((frame) => frame >= 0 && frame <= 1), last = frames.some((frame) => frame >= span.frames - 2 && frame < span.frames);
  return first && last ? "first + last frame" : first ? "image to video" : last ? "to last frame" : "text to video";
}

export function timeline(actions) {
  const root = element("div", "display:flex;flex-direction:column;flex:none;border:1px solid #fff2;border-radius:8px;background:#101418;overflow:hidden");
  const body = element("div", "display:flex;min-width:0");
  const labels = element("div", `flex:none;width:${LABEL}px;border-right:1px solid #fff2;background:#171c22`);
  const scroll = element("div", "flex:1;min-width:0;overflow-x:auto;overflow-y:hidden;position:relative");
  const canvas = element("div", "position:relative;user-select:none");
  scroll.append(canvas);
  body.append(labels, scroll);
  root.append(body);
  const head = element("div", "position:absolute;top:0;bottom:0;width:2px;background:#ff5d5d;pointer-events:none;z-index:6");
  head.append(element("div", "position:absolute;top:0;left:-5px;width:12px;height:10px;background:#ff5d5d;clip-path:polygon(0 0,100% 0,50% 100%)"));

  let pps = 0, model = null, lead = 0;
  // thumbnails and waveforms are kept between redraws: typing in a prompt redraws the timeline
  const drawn = new Map();
  const cached = (key, make) => { if (!drawn.has(key)) drawn.set(key, make()); return drawn.get(key); };
  // the canvas is scaled with the graph, so pointer distances are measured in its own pixels
  const scale = () => canvas.getBoundingClientRect().width / canvas.offsetWidth || 1;
  const x = (seconds) => (seconds + lead) * pps;
  const secondsAt = (event) => (event.clientX - canvas.getBoundingClientRect().left) / scale() / pps - lead;
  const total = () => model.spans.reduce((sum, span) => sum + span.frames, 0) / FPS;

  function snapped(seconds, event, skip) {
    if (event.altKey) return seconds;
    const marks = [0, total(), model.playhead, ...model.spans.map((span) => span.start / FPS),
      ...model.clips.filter((clip) => clip.id !== skip).flatMap((clip) => [clip.start, clip.start + (clip.length || 0)])];
    const near = marks.reduce((best, mark) => (Math.abs(mark - seconds) < Math.abs(best - seconds) ? mark : best), Infinity);
    return Math.abs(near - seconds) * pps < 9 ? near : Math.round(seconds * FPS) / FPS;
  }

  function drag(event, move, done) {
    event.preventDefault();
    const from = event.clientX, factor = scale();
    let moved = false;
    const track = (next) => {
      const delta = (next.clientX - from) / factor;
      if (!moved && Math.abs(delta) < 3) return;
      moved = true;
      move(delta / pps, next);
    };
    const end = (next) => {
      window.removeEventListener("pointermove", track, true);
      window.removeEventListener("pointerup", end, true);
      done(moved, next);
    };
    window.addEventListener("pointermove", track, true);
    window.addEventListener("pointerup", end, true);
  }

  function ruler() {
    const bar = element("div", "position:relative;height:24px;background:#1b2128;border-bottom:1px solid #fff2;cursor:ew-resize");
    const step = [0.5, 1, 2, 5, 10, 15, 30, 60].find((value) => value * pps >= 54) || 120;
    for (let at = -Math.floor(lead / step) * step; at <= total() + 0.001; at += step) {
      bar.append(element("div", `position:absolute;left:${x(at)}px;top:0;bottom:0;border-left:1px solid #fff3;padding:5px 0 0 4px;font:12px monospace;color:#9fb0bf;pointer-events:none`,
        { textContent: `${Math.round(at * 10) / 10}s` }));
    }
    bar.addEventListener("pointerdown", (event) => {
      actions.seek(secondsAt(event));
      drag(event, (_, next) => actions.seek(secondsAt(next)), () => {});
    });
    return bar;
  }

  function block(left, width, colour, selected) {
    return element("div", `position:absolute;left:${left}px;width:${Math.max(6, width - 2)}px;top:3px;bottom:3px;box-sizing:border-box;border-radius:6px;overflow:hidden;`
      + `background:${colour};border:2px solid ${selected ? "#ffd45e" : "#ffffff30"};cursor:grab`);
  }
  const grip = (side) => element("div", `position:absolute;${side}:0;top:0;bottom:0;width:8px;cursor:ew-resize;background:#ffffff38`);

  function partBlock(part, index, lane) {
    const span = model.spans[index];
    const box = block(x(span.start / FPS), (span.frames / FPS) * pps, PART_COLOURS[index % 2], model.selected?.type === "part" && model.selected.index === index);
    const title = element("div", "display:flex;gap:6px;align-items:center;padding:4px 8px 2px;font:600 12px sans-serif;white-space:nowrap;overflow:hidden");
    title.append(element("span", "", { textContent: `Part ${index + 1}` }), element("span", "opacity:.75;font-weight:400", { textContent: `${(span.frames / FPS).toFixed(1)} s` }),
      element("span", "background:#0006;border-radius:3px;padding:1px 5px;font-weight:400;min-width:0;overflow:hidden;text-overflow:ellipsis", { textContent: partMode(model, index) }));
    if (part.source && part.source !== "raw") title.append(element("span", "background:#7a4fb0;border-radius:3px;padding:1px 5px;font-size:12px", { textContent: "writer" }));
    const text = element("div", "padding:2px 14px 4px 8px;font:12px/1.35 sans-serif;overflow:hidden;display:-webkit-box;-webkit-line-clamp:4;-webkit-box-orient:vertical;white-space:pre-wrap",
      { textContent: part.text || "Planned from your video prompt when the video runs." });
    if (!part.text) text.style.opacity = ".55";
    box.append(title, text);
    if (index && part.new_scene) {
      box.style.borderLeft = "4px solid #ff9f43";
      box.title = "Cuts to a new scene";
    }
    box.addEventListener("pointerdown", () => actions.select({ type: "part", index }));
    lane.append(pressable(box, `part${index}`, () => actions.select({ type: "part", index })));
  }

  function clipBlock(clip, lane) {
    const item = model.assets.find((entry) => entry.id === clip.asset);
    if (!item) return;
    const picture = clip.track === "picture", leading = clip.use === "continue";
    const left = leading ? x(-clip.length) : x(clip.start);
    const box = block(left, picture ? PICTURE : clip.length * pps, picture ? "#222a33" : clip.track === "video" ? "#4b3f72" : "#235c41",
      model.selected?.type === "clip" && model.selected.id === clip.id);
    if (item.enabled === false) box.style.filter = "grayscale(1) brightness(.6)";
    const name = element("div", "position:absolute;left:0;right:0;bottom:0;padding:1px 9px;font:12px sans-serif;background:#000a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;pointer-events:none",
      { textContent: `${item.name}${leading ? " · go on from this" : clip.use === "exact" ? " · plays as is" : ""}` });
    if (picture) {
      box.append(cached(clip.id + item.file, () => still("image", item.file, "width:100%;height:100%;object-fit:cover;pointer-events:none")));
      box.style.borderLeft = "3px solid #ffd45e";
    } else if (clip.track === "video") {
      const count = Math.max(1, Math.min(12, Math.floor((clip.length * pps) / 80)));
      box.append(cached([clip.id, item.file, clip.trim, clip.length, count].join("|"), () => {
        const strip = element("div", "display:flex;height:100%;pointer-events:none;overflow:hidden");
        for (let step = 0; step < count; step++) {
          strip.append(element("video", "flex:1 1 0;min-width:0;height:100%;object-fit:cover", { muted: true, preload: "metadata", src: `${viewUrl(item.file)}#t=${((clip.trim || 0) + (clip.length * step) / count + 0.05).toFixed(2)}` }));
        }
        return strip;
      }));
    } else {
      const length = model.durations[item.file] || clip.length;
      const wave = cached(`${clip.id}|${item.file}|${length}`, () => {
        const canvas = element("canvas", "", { width: Math.min(3000, Math.max(100, Math.round(length * 80))), height: 60 });
        waveform(canvas, viewUrl(item.file));
        return canvas;
      });
      wave.style.cssText = `position:absolute;top:0;height:100%;left:${-(clip.trim || 0) * pps}px;width:${length * pps}px;pointer-events:none;opacity:.9`;
      box.append(wave);
    }
    box.append(name);
    const move = (event) => {
      event.stopPropagation();
      if (leading) return actions.select({ type: "clip", id: clip.id });
      const before = clip.start;
      let value = before;
      drag(event, (delta, next) => {
        value = Math.max(0, Math.min(total() - 1 / FPS, snapped(before + delta, next, clip.id)));
        box.style.left = `${x(value)}px`;
      }, (moved) => (moved ? actions.changeClip(clip.id, { start: value }) : actions.select({ type: "clip", id: clip.id })));
    };
    box.addEventListener("pointerdown", move);
    if (!picture && !leading) {
      const limit = model.durations[item.file] || Infinity;
      for (const side of ["left", "right"]) {
        const edge = grip(side);
        edge.title = "Drag to trim";
        edge.addEventListener("pointerdown", (event) => {
          event.stopPropagation();
          const before = { start: clip.start, trim: clip.trim || 0, length: clip.length };
          let next = before;
          drag(event, (delta, pointer) => {
            if (side === "left") {
              const by = Math.max(-Math.min(before.trim, before.start), Math.min(before.length - 0.25, snapped(before.start + delta, pointer, clip.id) - before.start));
              next = { start: before.start + by, trim: before.trim + by, length: before.length - by };
            } else {
              const end = snapped(before.start + before.length + delta, pointer, clip.id);
              next = { ...before, length: Math.max(0.25, Math.min(limit - before.trim, end - before.start)) };
            }
            box.style.left = `${x(next.start)}px`;
            box.style.width = `${next.length * pps - 2}px`;
          }, (moved) => { if (moved) actions.changeClip(clip.id, next); });
        });
        box.append(edge);
      }
    }
    lane.append(pressable(box, clip.id, () => actions.select({ type: "clip", id: clip.id })));
  }

  function soundBlock(part, index, lane) {
    const span = model.spans[index];
    const box = block(x(span.start / FPS), (span.frames / FPS) * pps, "#3a3f2a", false);
    box.style.cursor = "pointer";
    const words = [part.sound, part.music && `music: ${part.music}`].filter(Boolean).join(" · ");
    box.append(element("div", "padding:7px 8px;font:12px sans-serif;white-space:nowrap;overflow:hidden;text-overflow:ellipsis", { textContent: words || "as the whole video" }));
    if (!words) box.style.opacity = ".5";
    box.addEventListener("pointerdown", () => actions.select({ type: "part", index }));
    lane.append(box);
  }

  function lane(track) {
    const row = element("div", `position:relative;height:${track.height}px;border-bottom:1px solid #ffffff14`);
    model.spans.forEach((span, index) => {
      if (index) row.append(element("div", `position:absolute;left:${x(span.start / FPS) - 1}px;top:0;bottom:0;border-left:1px dashed #ffffff30;pointer-events:none`));
    });
    if (track.id === "parts") model.parts.forEach((part, index) => partBlock(part, index, row));
    else if (track.id === "sound") model.parts.forEach((part, index) => soundBlock(part, index, row));
    else {
      const clips = model.clips.filter((clip) => clip.track === track.id);
      if (!clips.length) row.append(element("div", `position:absolute;left:${x(0) + 10}px;top:50%;transform:translateY(-50%);font:12px sans-serif;color:${C.muted};pointer-events:none`, { textContent: track.hint }));
      for (const clip of clips) clipBlock(clip, row);
      row.addEventListener("dragover", (event) => {
        if (![...event.dataTransfer.types].some((type) => type === ASSET || type === "Files")) return;
        event.preventDefault();
        row.style.background = "#ffffff12";
      });
      row.addEventListener("dragleave", () => { row.style.background = ""; });
      row.addEventListener("drop", (event) => {
        event.preventDefault();
        event.stopPropagation();
        row.style.background = "";
        const at = Math.max(0, Math.min(total() - 1 / FPS, snapped(secondsAt(event), event)));
        const id = event.dataTransfer.getData(ASSET);
        if (id) actions.place(id, at);
        else if (event.dataTransfer.files.length) actions.drop([...event.dataTransfer.files], at);
      });
      row.addEventListener("pointerdown", (event) => { if (event.target === row) { actions.seek(secondsAt(event)); actions.select(null); } });
    }
    return row;
  }

  function render(next) {
    model = next;
    const leading = model.clips.find((clip) => clip.use === "continue");
    lead = leading ? leading.length : 0;
    const wide = Math.max(300, scroll.clientWidth || 1000);
    pps = model.zoom || (wide - 70) / (total() + lead);
    const keep = scroll.scrollLeft;
    labels.replaceChildren(element("div", "height:24px;border-bottom:1px solid #fff2"), ...TRACKS.map((track) => {
      const cell = element("div", `height:${track.height}px;box-sizing:border-box;border-bottom:1px solid #ffffff14;display:flex;flex-direction:column;align-items:flex-start;justify-content:center;gap:4px;padding:0 8px;font:600 12px sans-serif`);
      cell.append(element("span", "", { textContent: track.label }));
      if (track.kind) {
        const add = element("button", "font:12px sans-serif;cursor:pointer;background:#ffffff14;color:inherit;border:1px solid #fff3;border-radius:4px;padding:1px 7px", { type: "button", textContent: "+ add", title: "Pick a file and put it at the playhead" });
        add.addEventListener("click", () => actions.pick(track.kind, model.playhead));
        cell.append(add);
      }
      return cell;
    }));
    canvas.style.width = `${x(total()) + 60}px`;
    keepFocus(canvas, () => canvas.replaceChildren(ruler(), ...TRACKS.map(lane), head));
    scroll.scrollLeft = keep;
    cursor(model.playhead);
  }

  function cursor(seconds) {
    model.playhead = seconds;
    head.style.left = `${x(seconds) - 1}px`;
  }

  return { root, render, cursor, scale: () => pps, width: () => scroll.clientWidth };
}

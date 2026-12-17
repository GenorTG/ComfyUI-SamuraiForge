// Picks the stretches of a video to edit. What is outside of them is neither read nor in the finished video.
import { viewUrl } from "./samuraiforge_refs.js";

const LENGTHS = [3, 5, 8, 10, 15]; // whole seconds offered for a stretch
const SHORTEST = 1; // seconds: the model makes nothing useful from less
const tidy = (seconds) => Math.round(seconds * 100) / 100;

export const keptSeconds = (keep) => keep.reduce((sum, [start, end]) => sum + end - start, 0);
export const keptWords = (keep) => keep.map(([start, end]) => `${tidy(start)}–${tidy(end)} s`).join(", ");

/** The stretches in order, overlapping ones made one; null when they are the whole video. */
export function settled(stretches, duration) {
  const result = [];
  for (const [start, end] of stretches.map(([from, to]) => [Math.max(0, tidy(from)), Math.min(duration, tidy(to))]).sort((a, b) => a[0] - b[0])) {
    const last = result.at(-1);
    if (last && start <= last[1]) last[1] = Math.max(last[1], end);
    else result.push([start, end]);
  }
  return result.length === 1 && result[0][0] < 0.05 && result[0][1] > duration - 0.05 ? null : result;
}

const CSS = `.sftrim{position:fixed;inset:0;z-index:10002;background:#000c;display:flex;align-items:center;justify-content:center;color:#eee;font:13px sans-serif}
.sftrim-box{display:flex;flex-direction:column;gap:10px;width:min(900px,94vw);max-height:94vh;overflow:auto;padding:14px;border-radius:10px;background:#1b232a;border:1px solid #3a4853;box-sizing:border-box}
.sftrim video{width:100%;max-height:52vh;background:#000;border-radius:6px}
.sftrim button{cursor:pointer;font:12px sans-serif;padding:5px 10px;border-radius:5px;color:#eef5fa;border:1px solid #65717c;background:#252b31}
.sftrim button:disabled{opacity:.35;cursor:default}
.sftrim button.on{background:#2d6da3;border-color:#9bd4ff}
.sftrim input{width:80px;font:12px sans-serif;padding:4px 6px;border-radius:4px;border:1px solid #55626d;background:#11171c;color:#eee}
.sftrim-line{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.sftrim-bar{position:relative;height:44px;border-radius:6px;background:#0d1216;border:1px solid #3a4853;touch-action:none;cursor:pointer;overflow:hidden;flex:none}
.sftrim-keep{position:absolute;top:0;bottom:0;background:#2a5d9a99;border:0 solid #78c9ff;border-width:0 5px;box-sizing:border-box;cursor:ew-resize}
.sftrim-keep.on{background:#3b7cc9aa}
.sftrim-head{position:absolute;top:0;bottom:0;width:2px;background:#ffd45e;pointer-events:none}`;

function make(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

export function openTrim(item, done) {
  if (!document.getElementById("sftrim-css")) document.head.append(make("style", { id: "sftrim-css", textContent: CSS }));
  let stretches = (item.keep || []).map((stretch) => [...stretch]), chosen = 0, until = null;
  const video = make("video", { src: viewUrl(item.file), controls: true, preload: "auto" });
  const bar = make("div", { className: "sftrim-bar" }), head = make("div", { className: "sftrim-head" }), list = make("div");
  list.style.cssText = "display:flex;flex-direction:column;gap:6px";
  const sum = make("span"), duration = () => video.duration || 0;
  const overlay = make("div", { className: "sftrim" });
  const close = () => { video.pause(); video.removeAttribute("src"); overlay.remove(); };
  const button = (textContent, title, action) => make("button", { type: "button", textContent, title, onclick: action });
  const move = (index, side, seconds) => {
    const [start, end] = stretches[index];
    stretches[index] = side ? [start, tidy(Math.min(duration(), Math.max(seconds, start + SHORTEST)))] : [tidy(Math.max(0, Math.min(seconds, end - SHORTEST))), end];
    video.currentTime = stretches[index][side];
  };
  function paint() {
    const total = duration() || 1;
    bar.replaceChildren(...stretches.map(([start, end], index) => {
      const block = make("div", { className: `sftrim-keep${index === chosen ? " on" : ""}` });
      block.style.left = `${start / total * 100}%`;
      block.style.width = `${(end - start) / total * 100}%`;
      return block;
    }), head);
    list.replaceChildren(...stretches.map((stretch, index) => {
      const field = (side) => make("input", { type: "number", min: 0, max: total, step: 0.1, value: tidy(stretch[side]), onchange: (event) => { chosen = index; move(index, side, Number(event.target.value) || 0); paint(); } });
      const row = make("div", { className: "sftrim-line" }, make("b", { textContent: `Stretch ${index + 1}` }), field(0), "to", field(1), `s (${tidy(stretch[1] - stretch[0])} s)`,
        button("▶ Play", "Play this stretch", () => { chosen = index; video.currentTime = stretch[0]; until = stretch[1]; video.play(); paint(); }),
        ...(stretches.length > 1 ? [button("Remove", "Leave this stretch out", () => { stretches.splice(index, 1); chosen = 0; paint(); })] : []));
      // the end is set from the start, in whole seconds
      const long = stretch[1] - stretch[0], lasts = (seconds) => { chosen = index; move(index, 1, stretch[0] + seconds); paint(); };
      const length = (label, title, seconds) => {
        const pick = button(label, title, () => lasts(seconds));
        pick.disabled = seconds < SHORTEST || stretch[0] + seconds > total + 0.01;
        if (pick.disabled) pick.title = seconds < SHORTEST ? "A stretch is at least one second long" : "The video ends before that";
        pick.classList.toggle("on", !/^[+−]/.test(label) && Math.abs(long - seconds) < 0.005);
        return pick;
      };
      row.append(make("span", { textContent: "Length:" }), length("− 1 s", "One whole second shorter, from the same start", Math.ceil(tidy(long)) - 1),
        ...LENGTHS.map((seconds) => length(`${seconds} s`, `Ends ${seconds} seconds after its start`, seconds)),
        length("+ 1 s", "One whole second longer, from the same start", Math.floor(tidy(long)) + 1));
      if (stretches.length > 1) row.style.opacity = index === chosen ? 1 : 0.7;
      row.addEventListener("pointerdown", (event) => { if (event.target.closest("input, button") || index === chosen) return; chosen = index; paint(); });
      return row;
    }));
    const kept = settled(stretches, total);
    sum.textContent = kept ? `Keeps ${tidy(keptSeconds(kept))} of ${tidy(total)} s` : `The whole video, ${tidy(total)} s`;
  }
  bar.addEventListener("pointerdown", (event) => {
    const box = bar.getBoundingClientRect(), at = (pointer) => Math.max(0, Math.min(1, (pointer.clientX - box.left) / box.width)) * duration();
    const near = 9 / box.width * duration(), now = at(event);
    // the closest end of a stretch under the pointer, else only the playhead moves
    const [gap, index, side] = stretches.flatMap(([start, end], place) => [[Math.abs(now - start), place, 0], [Math.abs(now - end), place, 1]]).sort((a, b) => a[0] - b[0])[0];
    const drag = gap <= near, inside = stretches.findIndex(([start, end]) => now >= start && now <= end);
    if (drag || inside >= 0) chosen = drag ? index : inside;
    until = null;
    video.pause();
    const follow = (pointer) => { if (drag) move(index, side, at(pointer)); else video.currentTime = at(pointer); paint(); };
    bar.setPointerCapture(event.pointerId);
    if (drag) paint(); else follow(event);
    bar.onpointermove = follow;
    bar.onpointerup = bar.onpointercancel = () => { bar.onpointermove = null; };
  });
  video.addEventListener("loadedmetadata", () => { if (!stretches.length) stretches = [[0, duration()]]; paint(); });
  video.addEventListener("error", () => { sum.textContent = "The browser cannot play this video."; });
  const tick = () => {
    if (!overlay.isConnected) return;
    head.style.left = `${video.currentTime / (duration() || 1) * 100}%`;
    if (until !== null && video.currentTime >= until) { video.pause(); until = null; }
    requestAnimationFrame(tick);
  };
  const add = () => {
    const start = Math.min(video.currentTime, duration() - SHORTEST), next = Math.min(duration(), ...stretches.map(([from]) => from).filter((from) => from > start));
    if (duration() < SHORTEST || stretches.some(([from, to]) => start >= from && start < to) || next - start < SHORTEST) {
      sum.textContent = "Move the yellow line to a free place first: there is no room for another stretch here.";
      return;
    }
    stretches.push([tidy(start), tidy(Math.min(next, start + 5))]);
    stretches.sort((a, b) => a[0] - b[0]);
    chosen = stretches.findIndex(([from]) => from === tidy(start));
    paint();
  };
  const ready = (action) => () => { if (duration() && stretches.length) action(); };
  const gap = make("span");
  gap.style.marginRight = "auto";
  overlay.append(make("div", { className: "sftrim-box" },
    make("b", { textContent: "Which parts of the video to edit" }), video, bar,
    make("div", { className: "sftrim-line" },
      button("Start here", "The chosen stretch starts at the yellow line", ready(() => { move(chosen, 0, video.currentTime); paint(); })),
      button("End here", "The chosen stretch ends at the yellow line", ready(() => { move(chosen, 1, video.currentTime); paint(); })),
      button("+ Another stretch", "Adds a stretch at the yellow line. Several stretches are edited one by one and joined with a cut", ready(add)), sum),
    list,
    make("div", { className: "sftrim-line" }, button("Use the whole video", "", () => { close(); done(null); }), gap, button("Cancel", "", close),
      button("Done", "", ready(() => { const keep = settled(stretches, duration()); close(); done(keep); })))));
  // the graph behind must not react to what is done here
  for (const name of ["pointerdown", "wheel", "keydown"]) overlay.addEventListener(name, (event) => { event.stopPropagation(); if (name === "keydown" && event.key === "Escape") close(); });
  document.body.append(overlay);
  tick();
}

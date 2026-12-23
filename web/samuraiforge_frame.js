// Picks one frame of a video to use as a picture. The server cuts it out of the file at full size; this window only finds it.
import { api } from "../../scripts/api.js";

const CSS = `.sfframe{position:fixed;inset:0;z-index:10040;background:#000c;display:flex;align-items:center;justify-content:center;color:#eee;font:13px sans-serif}
.sfframe-box{display:flex;flex-direction:column;gap:10px;width:min(1100px,96vw);height:min(860px,94vh);padding:14px;border-radius:10px;background:#1b232a;border:1px solid #3a4853;box-sizing:border-box}
.sfframe-stage{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;background:#000;border-radius:6px;overflow:hidden}
.sfframe-stage>*{width:100%;height:100%;object-fit:contain}
.sfframe button{cursor:pointer;font:13px sans-serif;padding:7px 12px;border-radius:5px;color:#eef5fa;border:1px solid #65717c;background:#252b31}
.sfframe button:disabled{opacity:.35;cursor:default}
.sfframe button.main{background:#2d6da3;border-color:#9bd4ff}
.sfframe input[type=number]{width:84px;font:13px sans-serif;padding:5px 6px;border-radius:4px;border:1px solid #55626d;background:#11171c;color:#eee}
.sfframe input[type=range]{width:100%;margin:0;accent-color:#78c9ff}
.sfframe-line{display:flex;gap:8px;align-items:center;flex-wrap:wrap}`;

function make(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

/** Opens the window on a video of the input, output or temp folder. Resolves with the saved picture's name in the input folder, or null when cancelled. */
export function pickFrame(path, root = "input") {
  if (!document.getElementById("sfframe-css")) document.head.append(make("style", { id: "sfframe-css", textContent: CSS }));
  return new Promise((resolve) => {
    const query = `root=${root}&path=${encodeURIComponent(path)}`, slash = path.lastIndexOf("/");
    let times = [], index = 0, playable = true, loading = false, saving = false;
    const video = make("video", { muted: true, playsInline: true, preload: "auto" });
    const picture = make("img", { alt: "The chosen frame", draggable: false });
    const stage = make("div", { className: "sfframe-stage" }, video);
    const slider = make("input", { type: "range", min: 0, max: 0, step: 1, value: 0 });
    const seconds = make("input", { type: "number", min: 0, step: 0.1, value: 0, title: "Go to this second" });
    const label = make("span", { textContent: "Reading the video…" });
    label.style.marginRight = "auto";
    const button = (textContent, title, onclick) => make("button", { type: "button", textContent, title, onclick, disabled: true });

    // a browser that cannot decode the file (10-bit HEVC in most) gets each frame from the server
    function load() {
      if (loading) return;
      loading = true;
      const wanted = index;
      const next = (failed) => { loading = false; if (failed) label.textContent = "This frame could not be read."; if (wanted !== index) load(); };
      picture.onload = () => next(false);
      picture.onerror = () => next(true);
      picture.src = api.apiURL(`/samuraiforge/v2/video-frame/view?${query}&index=${wanted}`);
    }
    function unplayable() {
      if (!playable) return;
      playable = false;
      video.removeAttribute("src");
      stage.replaceChildren(picture);
      play.disabled = true;
      play.title = "This browser cannot play the video, but every frame can be looked at and used";
      if (times.length) load();
    }
    function paint() {
      slider.value = index;
      if (document.activeElement !== seconds) seconds.value = times[index].toFixed(2);
      label.textContent = `Frame ${index + 1} of ${times.length}`;
    }
    function go(to) {
      if (!times.length || saving) return;
      video.pause();
      index = Math.max(0, Math.min(times.length - 1, to));
      paint();
      // the middle of the frame, so that rounding cannot land on its neighbour
      if (playable) video.currentTime = (times[index] + (times[index + 1] ?? times[index] + 0.02)) / 2;
      else load();
    }
    // the frame on screen at this second
    const at = (time) => Math.max(0, times.findLastIndex((start) => start <= time + 0.0005));
    const follow = () => {
      if (!overlay.isConnected || video.paused) return;
      index = at(video.currentTime);
      paint();
      requestAnimationFrame(follow);
    };
    const play = button("▶ Play", "Play or pause (Space)", () => (video.paused ? video.play().catch(() => {}) : go(at(video.currentTime))));
    video.addEventListener("play", () => { play.textContent = "❚❚ Pause"; follow(); });
    video.addEventListener("pause", () => { play.textContent = "▶ Play"; });
    video.addEventListener("ended", () => go(times.length - 1));
    video.addEventListener("error", unplayable);
    // sound without a picture: the browser knows the file but not its video codec
    video.addEventListener("loadedmetadata", () => { if (!video.videoWidth) unplayable(); });
    slider.addEventListener("input", () => go(Number(slider.value)));
    seconds.addEventListener("change", () => go(at(Number(seconds.value) || 0)));

    function close(result) {
      document.removeEventListener("keydown", keys, true);
      video.pause();
      video.removeAttribute("src");
      video.load();
      overlay.remove();
      resolve(result);
    }
    const use = button("Use this frame", "Saves the frame as a PNG in the input folder and uses it (Enter)", async () => {
      if (!video.paused) go(at(video.currentTime));
      saving = use.disabled = true;
      label.textContent = "Saving the frame…";
      try {
        const response = await api.fetchApi("/samuraiforge/v2/video-frame/save", { method: "POST", body: JSON.stringify({ root, path, index }) });
        if (!response.ok) throw new Error(await response.text());
        close((await response.json()).name);
      } catch (error) { saving = use.disabled = false; label.textContent = `Could not save: ${error.message}`; }
    });
    use.className = "main";
    const cancel = button("Cancel", "", () => close(null));
    cancel.disabled = false;
    const steps = [["First", "The first frame", () => go(0)], ["−10", "Ten frames back (Shift+←)", () => go(index - 10)], ["◀", "One frame back (←)", () => go(index - 1)]].map((step) => button(...step));
    const ahead = [["▶|", "One frame on (→)", () => go(index + 1)], ["+10", "Ten frames on (Shift+→)", () => go(index + 10)], ["Last", "The last frame", () => go(times.length - 1)]].map((step) => button(...step));
    const overlay = make("div", { className: "sfframe" }, make("div", { className: "sfframe-box" },
      make("b", { textContent: `Pick the frame to use as a picture: ${path.slice(slash + 1)}` }), stage, slider,
      make("div", { className: "sfframe-line" }, ...steps, play, ...ahead, seconds, "s", label, cancel, use)));

    function keys(event) {
      // typing a second keeps its keys; Escape still closes
      if (event.key !== "Escape" && event.target === seconds) return;
      const jump = event.shiftKey ? 10 : 1;
      const action = { Escape: () => close(null), Enter: () => use.click(), ArrowLeft: () => go(index - jump), ArrowRight: () => go(index + jump), " ": () => play.click() }[event.key];
      event.stopPropagation();
      if (!action || saving) return;
      event.preventDefault();
      action();
    }
    document.addEventListener("keydown", keys, true);
    for (const name of ["pointerdown", "wheel", "contextmenu"]) overlay.addEventListener(name, (event) => event.stopPropagation());
    document.body.append(overlay);
    video.src = api.apiURL(`/view?filename=${encodeURIComponent(path.slice(slash + 1))}&subfolder=${encodeURIComponent(slash < 0 ? "" : path.slice(0, slash))}&type=${root}`);

    (async () => {
      try {
        const response = await api.fetchApi(`/samuraiforge/v2/video-frame/times?${query}`);
        if (!response.ok) throw new Error(await response.text());
        times = (await response.json()).times;
      } catch (error) { label.textContent = `The video could not be read: ${error.message}`; return; }
      slider.max = times.length - 1;
      seconds.max = times.at(-1);
      for (const control of [...steps, ...ahead, use]) control.disabled = false;
      play.disabled = !playable;
      go(0);
    })();
  });
}

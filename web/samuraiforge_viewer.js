import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { graphOf, inGraph, onScreen } from "./samuraiforge_runs.js";

// The Result Preview node: one viewer for the passes of a run. Each saved pass (first pass, final, full size when the final is downscaled) is a button;
// a second one can be laid over it and the mouse wipes between the two, videos playing in step.
// It also shows the sampling live, only for runs this page queued. A new run leaves the last result on screen until its first
// frame arrives, and keeps it as "previous result" after that.
const PREVIEW = "SAMURAI_V2_PREVIEW";
const LIVE = "live", PREVIOUS = "previous result";
// a result that has just arrived stays this long before the next run's frames take its place
const GRACE = 4000;
const BUTTON = "padding:3px 9px;border-radius:4px;border:1px solid #555;background:#222;color:#ddd;font-size:12px;cursor:pointer";
const PICKED = "padding:3px 9px;border-radius:4px;border:1px solid #9bd4ff;background:#2d6da3;color:#fff;font-size:12px;cursor:pointer;font-weight:600";
const LAYER = "position:absolute;inset:0;width:100%;height:100%;object-fit:contain";
const TAG = "position:absolute;top:6px;padding:1px 6px;font-size:12px;border-radius:3px;background:rgba(0,0,0,.6);color:#fff;pointer-events:none;z-index:3";

// the run of this page that is going on: live frames of anyone else's run are not shown here
let current = "", watching = [];
const viewers = new Set();

const fileURL = (view) => api.apiURL(`/view?filename=${encodeURIComponent(view.filename)}&type=${view.type}&subfolder=${encodeURIComponent(view.subfolder || "")}`);

function element(tag, style, props = {}) {
  const node = Object.assign(document.createElement(tag), props);
  node.style.cssText = style;
  return node;
}

function addViewer(node) {
  const root = element("div", "display:flex;flex-direction:column;gap:6px;width:100%;height:100%;box-sizing:border-box");
  const bar = element("div", "display:flex;flex-wrap:wrap;gap:4px;align-items:center");
  const stage = element("div", "position:relative;flex:1;min-height:240px;background:#000;border-radius:4px;overflow:hidden;cursor:col-resize;touch-action:none");
  const blank = element("div", "position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#888;font-size:13px;text-align:center;padding:12px",
    { textContent: "Run the workflow: the sampling shows here, then each pass." });
  const line = element("div", "position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:#fff;box-shadow:0 0 3px #000;display:none;pointer-events:none;z-index:2");
  const leftTag = element("div", TAG + ";left:6px"), rightTag = element("div", TAG + ";right:6px");
  stage.append(blank, line, leftTag, rightTag);
  root.append(bar, stage);
  root.addEventListener("pointerdown", (event) => event.stopPropagation());

  // `chosen` is the view the user picked last; every run comes back to it. `before` are the views of the last run while the next
  // one is going, `hold` keeps them on screen past its first frame because the user picked one
  const state = { views: [], before: null, previous: null, running: false, hold: false, since: 0, base: null, over: "", share: 1, liveURL: "", chosen: null, muted: false, volume: 1, playing: false };
  let layers = [], turn = 0;
  const listed = () => state.running && state.before ? state.before.map((view) => ({ ...view, name: earlier(view.name) })) : [...state.views, ...(state.previous ? [state.previous] : [])];
  const earlier = (name) => name === LIVE || name === PREVIOUS ? name : name === "final" ? PREVIOUS : `previous ${name}`;
  // two videos over each other: `state.playing` is what the user asked for, the sync loop drives both from it
  const paired = () => layers[0]?.tagName === "VIDEO" && layers[1]?.tagName === "VIDEO";

  const layer = (source, video) => {
    const media = video
      ? element("video", LAYER, { src: source, muted: true, loop: true, preload: "auto", playsInline: true })
      : element("img", LAYER, { src: source, draggable: false });
    stage.insertBefore(media, line);
    return media;
  };
  const wipe = (share) => {
    state.share = share;
    if (layers[1]) layers[1].style.clipPath = `inset(0 0 0 ${share * 100}%)`;
    line.style.left = `${share * 100}%`;
  };

  function paint(fresh = false) {
    // another pass of the same run goes on where the last one was, playing only if that one was
    const before = layers[0]?.tagName === "VIDEO" ? { time: layers[0].currentTime, playing: paired() ? state.playing : !layers[0].paused } : null;
    for (const media of layers) {
      media.remove();
      if (media.tagName !== "VIDEO") continue;
      media.pause();
      media.removeAttribute("src");
      media.load();
    }
    layers = [];
    const base = state.base === LIVE ? null : listed().find((view) => view.name === state.base);
    const over = listed().find((view) => view.name === state.over && view.name !== state.base);
    if (state.base === LIVE && state.liveURL) layers.push(layer(state.liveURL, false));
    if (base) layers.push(layer(fileURL(base), base.kind === "video"));
    if (base && over) layers.push(layer(fileURL(over), over.kind === "video"));
    // a finished video waits for the user; its sound and volume stay as they were last set
    const viewed = layers[0];
    if (viewed?.tagName === "VIDEO") {
      viewed.muted = state.muted;
      viewed.volume = state.volume;
      viewed.addEventListener("volumechange", () => {
        if (viewed === layers[0]) Object.assign(state, { muted: viewed.muted, volume: viewed.volume });
      });
      if (before && !fresh) {
        viewed.currentTime = before.time;
        if (before.playing && !paired()) viewed.play().catch(() => {});
      }
      state.playing = Boolean(before?.playing && !fresh);
      // the sync loop restarts a pair together, so neither wraps around alone
      if (paired()) for (const media of layers) media.loop = false;
    }
    stage.title = layers[1]?.tagName === "VIDEO" ? "Click to play or pause" : "";
    blank.style.display = layers.length ? "none" : "flex";
    // the base plays with sound control; the laid-over copy follows its clock
    if (layers[0]?.tagName === "VIDEO") layers[0].controls = !layers[1];
    leftTag.textContent = layers[1] ? base.name : "";
    rightTag.textContent = layers[1] ? over.name : "";
    leftTag.style.display = rightTag.style.display = layers[1] ? "" : "none";
    line.style.display = "none";
    wipe(layers[1] ? 0.5 : 1);
    if (layers[1]) line.style.display = "";
    paintBar();
  }

  function paintBar() {
    bar.replaceChildren();
    const names = [LIVE, ...listed().map((view) => view.name)];
    for (const name of names) {
      const button = element("button", state.base === name ? PICKED : BUTTON, { textContent: name });
      button.onclick = () => {
        state.base = name;
        if (state.over === name) state.over = "";
        state.hold = name !== LIVE && (state.running || state.hold);
        if (!state.running) state.chosen = { base: name, over: state.over };
        paint();
      };
      bar.append(button);
    }
    const others = listed().filter((view) => view.name !== state.base);
    if (state.base !== LIVE && others.length) {
      const pick = element("select", "margin-left:auto;background:#222;color:#ddd;border:1px solid #555;border-radius:4px;font-size:12px;padding:2px 4px");
      pick.append(element("option", "", { value: "", textContent: "compare with…" }), ...others.map((view) => element("option", "", { value: view.name, textContent: view.name })));
      pick.value = state.over;
      pick.onchange = () => { state.over = pick.value; if (state.running) state.hold = true; else state.chosen = { base: state.base, over: state.over }; paint(); };
      bar.append(pick);
    }
  }

  // Keeps a pair on the same frame. Paused: the laid-over video sits exactly at the base's time. Playing: both start only
  // once both are ready at the same time, a small drift is steered away, and a stall of either one holds the other too.
  const ready = (media) => !media.seeking && (media.readyState >= 3 || media.duration - media.currentTime < 0.1);
  const sync = () => {
    if (!paired() || !root.isConnected) return;
    const [base, over] = layers;
    if (base.readyState < 1 || over.readyState < 1) return;
    if (state.playing && (base.ended || over.ended)) {
      base.pause();
      over.pause();
      base.currentTime = over.currentTime = 0;
      return;
    }
    const drift = over.currentTime - Math.min(base.currentTime, over.duration);
    const running = !base.paused && !over.paused;
    if (state.playing && running && ready(base) && ready(over) && Math.abs(drift) < 0.4) {
      over.playbackRate = Math.abs(drift) < 0.015 ? 1 : 1 - Math.min(Math.max(drift * 3, -0.5), 0.5);
      return;
    }
    if (!base.paused) base.pause();
    if (!over.paused) over.pause();
    if (base.seeking || over.seeking) return;
    if (Math.abs(drift) > 0.001) over.currentTime = Math.min(base.currentTime, over.duration);
    else if (state.playing && ready(base) && ready(over)) {
      over.playbackRate = 1;
      for (const media of layers) media.play().catch((error) => { if (error.name === "NotAllowedError") state.playing = false; });
    }
  };
  const follow = () => {
    sync();
    if (viewers.has(viewer)) requestAnimationFrame(follow);
  };

  stage.addEventListener("pointermove", (event) => {
    if (!layers[1]) return;
    const box = stage.getBoundingClientRect();
    wipe(Math.min(Math.max((event.clientX - box.left) / box.width, 0), 1));
  });
  // a click plays or pauses both
  stage.addEventListener("click", () => {
    if (paired()) {
      state.playing = !state.playing;
      sync();
    } else if (layers[1] && layers[0].tagName === "VIDEO") {
      if (layers[0].paused) layers[0].play().catch(() => {});
      else layers[0].pause();
    }
  });

  const widget = node.addDOMWidget("viewer", "samuraiforge_viewer", root, { serialize: false, hideOnZoom: false, getMinHeight: () => 320 });
  Object.defineProperty(widget, "width", { get: () => node.size[0], set: () => {}, configurable: true });

  const viewer = {
    node,
    show(views) {
      if (!views?.length) return;
      // the page replays the last result when it redraws the node: the player goes on undisturbed
      if (JSON.stringify(views) === JSON.stringify(state.running && state.before ? state.before : state.views) && (state.running || state.base !== LIVE)) return;
      clearTimeout(turn);
      const last = (state.running ? state.before : state.views)?.find((view) => view.name === "final");
      if (last && !views.some((view) => fileURL(view) === fileURL(last))) state.previous = { ...last, name: PREVIOUS };
      Object.assign(state, { views, before: null, running: false, since: Date.now() });
      const has = (name) => listed().some((view) => view.name === name);
      const chosen = state.chosen && ![LIVE, PREVIOUS].includes(state.chosen.base) && has(state.chosen.base) ? state.chosen : null;
      state.base = chosen ? chosen.base : has("final") ? "final" : views[0].name;
      state.over = chosen && has(chosen.over) && chosen.over !== state.base ? chosen.over : "";
      paint(true);
    },
    started() {
      clearTimeout(turn);
      if (state.liveURL) URL.revokeObjectURL(state.liveURL);
      state.liveURL = "";
      state.running = true;
      state.before = state.views.length ? state.views : null;
      if (!state.before) {
        state.base = LIVE;
        paint();
        return;
      }
      // the same pictures under their new names: a video on screen plays on
      const redraw = state.base === LIVE || state.base === PREVIOUS || state.over === PREVIOUS;
      state.base = state.base === LIVE ? earlier(state.views.some((view) => view.name === "final") ? "final" : state.views[0].name) : earlier(state.base);
      state.over = state.over === PREVIOUS ? "" : state.over && earlier(state.over);
      if (redraw) paint();
      else {
        if (layers[1]) [leftTag.textContent, rightTag.textContent] = [state.base, state.over];
        paintBar();
      }
    },
    frame(url) {
      if (state.liveURL) URL.revokeObjectURL(state.liveURL);
      state.liveURL = url;
      if (state.base === LIVE) {
        if (layers[0]) layers[0].src = url;
        else paint();
        return;
      }
      clearTimeout(turn);
      if (!state.running || state.hold) return;
      turn = setTimeout(() => { Object.assign(state, { base: LIVE, over: "" }); paint(); }, Math.max(0, state.since + GRACE - Date.now()));
    },
    // a run that ended without a new result (stopped, failed, nothing to do) gives the last one its names back
    ended(done) {
      clearTimeout(turn);
      if (!state.running) return;
      const kept = state.before;
      Object.assign(state, { running: false, before: null });
      if (!kept) return paintBar();
      const own = (name) => kept.find((view) => earlier(view.name) === name)?.name || "";
      if (state.base !== LIVE) Object.assign(state, { base: own(state.base), over: own(state.over) });
      else if (done) Object.assign(state, { base: own(PREVIOUS) || kept[0].name, over: "" });
      paint();
    },
  };
  paintBar();
  viewers.add(viewer);
  requestAnimationFrame(follow);
  return viewer;
}

// the server keeps the newest sampling frames for every page; only this page's runs are taken from it
let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  let stamp = "";
  while (current) {
    const shown = watching.filter((viewer) => onScreen(viewer.node));
    if (shown.length) try {
      const reply = await api.fetchApi(`/samuraiforge/live.webp?t=${Date.now()}`, { cache: "no-store" });
      const time = reply.headers.get("X-Preview-Time") || "";
      if (reply.status === 200 && reply.headers.get("X-Preview-Prompt") === current && time !== stamp) {
        stamp = time;
        const blob = await reply.blob();
        for (const viewer of shown) viewer.frame(URL.createObjectURL(blob));
      } else {
        reply.body?.cancel?.();
      }
    } catch { /* the server is restarting */ }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  polling = false;
}

app.registerExtension({
  name: "Samurai Forge.Viewer",
  setup() {
    api.addEventListener("execution_start", async ({ detail }) => {
      current = detail.prompt_id;
      const graph = await graphOf(current);
      if (current !== detail.prompt_id) return;
      watching = [...viewers].filter((viewer) => inGraph(viewer.node, graph));
      for (const viewer of watching) viewer.started();
      if (watching.length) poll();
    });
    for (const name of ["execution_success", "execution_error", "execution_interrupted"]) api.addEventListener(name, () => {
      current = "";
      for (const viewer of watching) viewer.ended(name === "execution_success");
    });
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== PREVIEW) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      this.samuraiforgeViewer = addViewer(this);
      this.setSize([Math.max(this.size[0], 640), Math.max(this.size[1], 560)]);
      const removed = this.onRemoved;
      this.onRemoved = function () { viewers.delete(this.samuraiforgeViewer); return removed?.apply(this, arguments); };
      return result;
    };
    const executed = nodeType.prototype.onExecuted;
    nodeType.prototype.onExecuted = function (message) {
      executed?.apply(this, arguments);
      // zooming out replays onExecuted with an empty message: the last views stay
      if (message?.samuraiforge_views?.length) this.samuraiforgeViewer.show(message.samuraiforge_views);
    };
  },
});

import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// The Preview node and the image Save node: one viewer for the passes of a run. Each saved pass (first pass, final,
// downscaled) is a button; a second one can be laid over it and the mouse wipes between the two, videos playing in step.
// The Preview node also shows the sampling live, only for runs this page queued.
const PREVIEW = "SAMURAI_V2_PREVIEW";
const SAVE = "SAMURAI_V2_IMAGE_SAVE";
const LIVE = "live";
const BUTTON = "padding:3px 9px;border-radius:4px;border:1px solid #555;background:#222;color:#ddd;font-size:12px;cursor:pointer";
const PICKED = "padding:3px 9px;border-radius:4px;border:1px solid #9bd4ff;background:#2d6da3;color:#fff;font-size:12px;cursor:pointer;font-weight:600";
const LAYER = "position:absolute;inset:0;width:100%;height:100%;object-fit:contain";
const TAG = "position:absolute;top:6px;padding:1px 6px;font-size:11px;border-radius:3px;background:rgba(0,0,0,.6);color:#fff;pointer-events:none;z-index:3";

// the prompts this page queued: live frames of anyone else's run are not shown here
const ownRuns = new Set();
const viewers = new Set();

const fileURL = (view) => api.apiURL(`/view?filename=${encodeURIComponent(view.filename)}&type=${view.type}&subfolder=${encodeURIComponent(view.subfolder || "")}`);

function element(tag, style, props = {}) {
  const node = Object.assign(document.createElement(tag), props);
  node.style.cssText = style;
  return node;
}

function addViewer(node, live) {
  const root = element("div", "display:flex;flex-direction:column;gap:6px;width:100%;height:100%;box-sizing:border-box");
  const bar = element("div", "display:flex;flex-wrap:wrap;gap:4px;align-items:center");
  const stage = element("div", "position:relative;flex:1;min-height:240px;background:#000;border-radius:4px;overflow:hidden;cursor:col-resize;touch-action:none");
  const blank = element("div", "position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#888;font-size:13px;text-align:center;padding:12px",
    { textContent: live ? "Run the workflow: the sampling shows here, then each pass." : "The saved picture shows here." });
  const line = element("div", "position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:#fff;box-shadow:0 0 3px #000;display:none;pointer-events:none;z-index:2");
  const leftTag = element("div", TAG + ";left:6px"), rightTag = element("div", TAG + ";right:6px");
  stage.append(blank, line, leftTag, rightTag);
  root.append(bar, stage);
  root.addEventListener("pointerdown", (event) => event.stopPropagation());

  const state = { views: [], base: null, over: "", share: 1, liveURL: "" };
  let layers = [];

  const layer = (source, video) => {
    const media = video
      ? element("video", LAYER, { src: source, muted: true, loop: true, autoplay: true, playsInline: true })
      : element("img", LAYER, { src: source, draggable: false });
    stage.insertBefore(media, line);
    return media;
  };
  const wipe = (share) => {
    state.share = share;
    if (layers[1]) layers[1].style.clipPath = `inset(0 0 0 ${share * 100}%)`;
    line.style.left = `${share * 100}%`;
  };

  function paint() {
    for (const media of layers) { media.pause?.(); media.remove(); }
    layers = [];
    const base = state.base === LIVE ? null : state.views.find((view) => view.name === state.base);
    const over = state.views.find((view) => view.name === state.over && view.name !== state.base);
    if (state.base === LIVE && state.liveURL) layers.push(layer(state.liveURL, false));
    if (base) layers.push(layer(fileURL(base), base.kind === "video"));
    if (base && over) layers.push(layer(fileURL(over), over.kind === "video"));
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
    const names = [...(live ? [LIVE] : []), ...state.views.map((view) => view.name)];
    for (const name of names) {
      const button = element("button", state.base === name ? PICKED : BUTTON, { textContent: name });
      button.onclick = () => { state.base = name; if (state.over === name) state.over = ""; paint(); };
      bar.append(button);
    }
    const others = state.views.filter((view) => view.name !== state.base);
    if (state.base !== LIVE && others.length) {
      const pick = element("select", "margin-left:auto;background:#222;color:#ddd;border:1px solid #555;border-radius:4px;font-size:12px;padding:2px 4px");
      pick.append(element("option", "", { value: "", textContent: "compare with…" }), ...others.map((view) => element("option", "", { value: view.name, textContent: view.name })));
      pick.value = state.over;
      pick.onchange = () => { state.over = pick.value; paint(); };
      bar.append(pick);
    }
  }

  // the laid-over video keeps to the base's time, so a wipe always compares the same frame
  const follow = () => {
    const [base, over] = layers;
    if (base?.tagName === "VIDEO" && over?.tagName === "VIDEO") {
      if (Math.abs(over.currentTime - base.currentTime) > 0.06) over.currentTime = base.currentTime;
      if (base.paused !== over.paused) (base.paused ? over.pause() : over.play().catch(() => {}));
    }
    if (root.isConnected) requestAnimationFrame(follow);
  };
  requestAnimationFrame(follow);

  stage.addEventListener("pointermove", (event) => {
    if (!layers[1]) return;
    const box = stage.getBoundingClientRect();
    wipe(Math.min(Math.max((event.clientX - box.left) / box.width, 0), 1));
  });
  // a click plays or pauses both
  stage.addEventListener("click", () => {
    const base = layers[0];
    if (base?.tagName === "VIDEO" && layers[1]) (base.paused ? base.play().catch(() => {}) : base.pause());
  });

  // on Save the viewer is there only while its viewer switch says compare
  const shown = () => live || node.widgets?.find((entry) => entry.name === "viewer")?.value === "compare with first pass";
  const widget = node.addDOMWidget("viewer", "samuraiforge_viewer", root, { serialize: false, hideOnZoom: false, getMinHeight: () => (shown() ? 320 : 0) });
  const switcher = node.widgets?.find((entry) => entry.name === "viewer");
  if (switcher) {
    const callback = switcher.callback;
    switcher.callback = function () {
      const answer = callback?.apply(this, arguments);
      root.style.display = shown() ? "flex" : "none";
      node.setSize([node.size[0], node.computeSize()[1]]);
      node.setDirtyCanvas(true, true);
      return answer;
    };
  }
  Object.defineProperty(widget, "width", { get: () => node.size[0], set: () => {}, configurable: true });

  const viewer = {
    node,
    live,
    fit() { root.style.display = shown() ? "flex" : "none"; },
    show(views) {
      if (!views?.length) return;
      state.views = views;
      state.base = views.some((view) => view.name === "final") ? "final" : views[0].name;
      state.over = views.some((view) => view.name === "first pass") && state.base !== "first pass" ? "first pass" : "";
      // a still image compares straight away; videos start plain and the list offers the other passes
      if (views[0].kind === "video") state.over = "";
      paint();
    },
    started() {
      if (!live) return;
      state.base = LIVE;
      state.liveURL = "";
      paint();
    },
    frame(url) {
      if (state.liveURL) URL.revokeObjectURL(state.liveURL);
      state.liveURL = url;
      if (state.base !== LIVE) return;
      if (layers[0]) layers[0].src = url;
      else paint();
    },
  };
  paintBar();
  root.style.display = shown() ? "flex" : "none";
  return viewer;
}

// the server keeps the newest sampling frames for every page; only this page's runs are taken from it
let polling = false;
async function poll() {
  if (polling) return;
  polling = true;
  let stamp = "";
  while (polling) {
    try {
      const reply = await api.fetchApi(`/samuraiforge/live.webp?t=${Date.now()}`, { cache: "no-store" });
      const time = reply.headers.get("X-Preview-Time") || "";
      if (reply.status === 200 && ownRuns.has(reply.headers.get("X-Preview-Prompt")) && time !== stamp) {
        stamp = time;
        const blob = await reply.blob();
        for (const viewer of viewers) if (viewer.live) viewer.frame(URL.createObjectURL(blob));
      } else {
        reply.body?.cancel?.();
      }
    } catch { /* the server is restarting */ }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
}

app.registerExtension({
  name: "Samurai Forge.Viewer",
  setup() {
    api.addEventListener("execution_start", ({ detail }) => {
      ownRuns.add(detail.prompt_id);
      const watching = [...viewers].filter((viewer) => viewer.live && app.graph.getNodeById(viewer.node.id) === viewer.node);
      for (const viewer of watching) viewer.started();
      if (watching.length) poll();
    });
    for (const name of ["execution_success", "execution_error", "execution_interrupted"]) api.addEventListener(name, () => { polling = false; });
  },
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== PREVIEW && nodeData.name !== SAVE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      this.samuraiforgeViewer = addViewer(this, nodeData.name === PREVIEW);
      viewers.add(this.samuraiforgeViewer);
      if (nodeData.name === PREVIEW) this.setSize([Math.max(this.size[0], 640), Math.max(this.size[1], 560)]);
      const removed = this.onRemoved;
      this.onRemoved = function () { viewers.delete(this.samuraiforgeViewer); return removed?.apply(this, arguments); };
      return result;
    };
    // a loaded workflow sets the viewer switch without its callback
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      this.samuraiforgeViewer?.fit();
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

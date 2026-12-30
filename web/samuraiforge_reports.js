// Final Prompt Report, Run Report & Versions and Show Text: the node's markdown report, white on black, in one scrolling view.
import { app } from "../../scripts/app.js";

const TYPES = new Set(["SAMURAI_V2_PROMPT_INSPECT", "SAMURAI_V2_RUN_INSPECT", "SAMURAI_V2_SHOW_TEXT"]);
const element = (tag, css = "", props = {}) => Object.assign(document.createElement(tag), props, css ? { style: css } : {});

// **bold**, `code` and _emphasis_ inside a line, built as nodes so nothing in the text is read as HTML
function inline(text) {
  const holder = element("span");
  for (const piece of String(text).split(/(\*\*[^*]+\*\*|`[^`]+`|_[^_]+_)/)) {
    if (/^\*\*.+\*\*$/.test(piece)) holder.append(element("b", "color:#fff", { textContent: piece.slice(2, -2) }));
    else if (/^`.+`$/.test(piece)) holder.append(element("code", "background:#1d1d1d;border-radius:3px;padding:0 4px;font:12px ui-monospace,monospace", { textContent: piece.slice(1, -1) }));
    else if (/^_.+_$/.test(piece)) holder.append(element("i", "opacity:.7", { textContent: piece.slice(1, -1) }));
    else if (piece) holder.append(piece);
  }
  return holder;
}

export function render(view, raw) {
  view.replaceChildren();
  const lines = String(raw).split("\n");
  let list = null, firstCode = null;
  for (let index = 0; index < lines.length; index++) {
    const line = lines[index];
    if (line.startsWith("```")) {
      const body = [];
      while (++index < lines.length && !lines[index].startsWith("```")) body.push(lines[index]);
      const block = element("pre", "margin:4px 0 10px;padding:10px 12px;background:#141414;border:1px solid #2c2c2c;border-radius:6px;white-space:pre-wrap;word-break:break-word;font:12.5px/1.5 ui-monospace,monospace;color:#f2f2f2;user-select:text",
        { textContent: body.join("\n") });
      firstCode ??= block.textContent;
      view.append(block);
      list = null;
      continue;
    }
    const heading = /^(#{1,3}) (.*)$/.exec(line);
    if (heading) {
      const size = { 1: "17px", 2: "14px", 3: "12.5px" }[heading[1].length];
      view.append(element("div", `font:600 ${size} sans-serif;color:#fff;margin:${heading[1].length === 1 ? "0 0 2px" : "12px 0 4px"};${heading[1].length === 2 ? "border-bottom:1px solid #333;padding-bottom:3px" : "opacity:.85"}`,
        { textContent: heading[2] }));
      list = null;
    } else if (line.startsWith("- ")) {
      if (!list) view.append(list = element("ul", "margin:2px 0 6px;padding-left:18px;display:flex;flex-direction:column;gap:3px"));
      const item = element("li");
      item.append(inline(line.slice(2)));
      list.append(item);
    } else if (line.trim()) {
      const paragraph = element("div", "margin:2px 0 6px;white-space:pre-wrap");
      paragraph.append(inline(line));
      view.append(paragraph);
      list = null;
    } else list = null;
  }
  if (firstCode) {
    const copy = element("button", "position:sticky;top:0;float:right;cursor:pointer;padding:3px 10px;border-radius:5px;border:1px solid #555;background:#222;color:#fff;font:600 11px sans-serif",
      { type: "button", textContent: "Copy prompt", title: "Copy the prompt sent to the model" });
    copy.addEventListener("click", () => navigator.clipboard?.writeText(firstCode));
    view.prepend(copy);
  }
}

app.registerExtension({
  name: "Samurai Forge.V2.Reports",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (!TYPES.has(nodeData.name)) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      created?.apply(this, arguments);
      const frame = element("div", "position:relative;width:100%;height:100%;min-width:0;overflow:hidden;contain:layout paint");
      const view = element("div", "position:absolute;inset:0;overflow:auto;padding:12px 14px;background:#000;color:#e8e8e8;font:13px/1.5 sans-serif;border-radius:6px;user-select:text");
      view.append(element("div", "opacity:.5", { textContent: "The report appears here after a run." }));
      frame.append(view);
      for (const name of ["pointerdown", "wheel"]) frame.addEventListener(name, (event) => event.stopPropagation());
      this.addDOMWidget("report_view", "samuraiforge_report", frame, { serialize: false, getMinHeight: () => 340 });
      this.size = [620, 560];
      const executed = this.onExecuted;
      this.onExecuted = function (message) {
        executed?.apply(this, arguments);
        const raw = message?.text?.[0];
        if (typeof raw === "string") render(view, raw);
      };
    };
  },
});

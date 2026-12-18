import { app } from "../../scripts/app.js";

// ComfyUI hides a DOM widget in its low-quality (zoomed out) draw mode when its options ask for it, and the default is
// to hide. Our panels carry the whole UI of a node, so every Samurai Forge DOM widget stays on screen at every zoom.
// The side panel also draws a selected node's widgets and stores its own width on the shared widget object; the canvas
// then sizes the DOM panel from that value (about half the node), so these widgets always follow the node.
// While the canvas is dragged or zoomed the panels get their own layer, so the browser slides and scales the picture it
// already has instead of painting every panel again each frame (which made them trail the canvas); 256 ms after it
// stops they are painted sharp again, as the frontend does for its own node mode.
const style = document.createElement("style");
style.textContent = ".samuraiforge-moving .dom-widget:has(> .samuraiforge-panel){will-change:transform,clip-path!important}";
document.head.append(style);
let settle = 0;
function moving(event) {
  if (event.target !== app.canvas?.canvas || (event.type === "pointermove" && !event.buttons)) return;
  document.documentElement.classList.add("samuraiforge-moving");
  clearTimeout(settle);
  settle = setTimeout(() => document.documentElement.classList.remove("samuraiforge-moving"), 256);
}
document.addEventListener("pointermove", moving, { capture: true, passive: true });
document.addEventListener("wheel", moving, { capture: true, passive: true });

app.registerExtension({
  name: "Samurai Forge.DomWidgetWidth",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!nodeData.name.startsWith("SAMURAI")) return;
    const add = nodeType.prototype.addDOMWidget;
    nodeType.prototype.addDOMWidget = function () {
      const options = arguments[3] || (arguments[3] = {});
      if (options.hideOnZoom !== true) options.hideOnZoom = false;
      const widget = add.apply(this, arguments);
      widget.element?.classList.add("samuraiforge-panel");
      if (widget.options) widget.options.hideOnZoom = false;
      widget.hideOnZoom = false;
      Object.defineProperty(widget, "width", { configurable: true, enumerable: true, get: () => undefined, set: () => {} });
      return widget;
    };
  },
});

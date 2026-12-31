// Image References and Same Character: the same reference cards as the Video Reference List, pictures only.
import { app } from "../../scripts/app.js";
import { referenceBoard } from "./samuraiforge_refs.js";
import { onScreen } from "./samuraiforge_runs.js";

const SIZES = { SAMURAI_V2_IMAGE_REFERENCES: [980, 900], SAMURAI_V2_IMAGE_CHARACTER: [620, 760] };

app.registerExtension({
  name: "Samurai Forge.V2.ImageReferences",
  beforeRegisterNodeDef(nodeType, nodeData) {
    const size = SIZES[nodeData.name];
    if (!size) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      this.size = [...size];
      const board = referenceBoard(this, { kinds: ["image"] });
      this.addDOMWidget("image_reference_lanes", "samuraiforge_refs", board.root, { serialize: false, hideOnZoom: false, getMinHeight: () => size[1] - 280 });
      this.samuraiforgeRefsRedraw = board.redraw;
      const timer = setInterval(() => { if (onScreen(this)) board.follow(); }, 1000), removed = this.onRemoved;
      this.onRemoved = function () { clearInterval(timer); return removed?.apply(this, arguments); };
      return result;
    };
    const configure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = configure?.apply(this, arguments);
      requestAnimationFrame(() => this.samuraiforgeRefsRedraw?.());
      return result;
    };
  },
});

import { app } from "../../scripts/app.js";

// Only the Save node is the workflow's formal result, and the server reports only its file, so the queue and
// assets show the final. On the page, the other nodes' run results are dropped so the results panel shows one
// thing, and the image Save keeps ComfyUI's own preview only while its viewer is "result".
const FORMAL = new Set([
  "SAMURAI_V2_IMAGE_SAVE",
  "SAMURAI_V2_H3_PREVIEW_SAVE",
]);

function filterResults() {
  const nodes = app._nodeOutputs || app.nodeOutputsData;
  if (!nodes) return;
  for (const id of Object.keys(nodes)) {
    const node = app.graph?.getNodeById(+id);
    if (!node) continue;
    if (!FORMAL.has(node.type) && node.type.startsWith("SAMURAI")) {
      delete nodes[id];
    } else if (node.type === "SAMURAI_V2_IMAGE_SAVE" && nodes[id]?.images
               && node.widgets?.find((widget) => widget.name === "viewer")?.value !== "result") {
      delete nodes[id].images;
      node.imgs = undefined;
      node.setDirtyCanvas(true, true);
    }
  }
}

app.registerExtension({
  name: "Samurai Forge.FinalResult",
  async setup() {
    const { api } = await import("../../scripts/api.js");
    api.addEventListener("executed", () => {
      requestAnimationFrame(() => requestAnimationFrame(filterResults));
    });
    api.addEventListener("execution_success", () => requestAnimationFrame(filterResults));
  },
});

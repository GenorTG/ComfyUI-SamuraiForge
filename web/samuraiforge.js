import { app } from "../../scripts/app.js";

// Workflows saved by older versions keep input slots that a node no longer has.
app.registerExtension({
  name: "Samurai Forge.StaleInputs",
  async beforeRegisterNodeDef(nodeType, nodeData) {
    if (!nodeData.name.startsWith("SAMURAI_")) return;
    const known = new Set(Object.keys({ ...nodeData.input?.required, ...nodeData.input?.optional }));
    const onConfigure = nodeType.prototype.onConfigure;
    nodeType.prototype.onConfigure = function () {
      const result = onConfigure?.apply(this, arguments);
      for (let index = (this.inputs?.length ?? 0) - 1; index >= 0; index--) {
        if (!known.has(this.inputs[index].name)) this.removeInput(index);
      }
      return result;
    };
  },
});

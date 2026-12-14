// External writer API: one button on the writer nodes loads the endpoint's model list into the api_model picker.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODES = ["SAMURAI_PromptEnhancer", "SAMURAI_V2_IMAGE_PROMPT_WRITER", "SAMURAI_V2_H3_PROMPT_WRITER"];
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);

async function loadModels(node, button) {
  const url = String(widget(node, "api_url")?.value || "").trim();
  const key = String(widget(node, "api_key")?.value || "").trim();
  const type = String(widget(node, "api_type")?.value || "auto");
  if (!url) {
    alert("Set the API endpoint URL first.");
    return;
  }
  const label = button.name;
  button.name = "Loading models...";
  node.setDirtyCanvas?.(true, true);
  try {
    const response = await api.fetchApi("/samuraiforge/api/models", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, key, type }),
    });
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(answer.error || `the endpoint returned ${response.status}`);
    const models = answer.models || [];
    const target = widget(node, "api_model");
    if (target) {
      target.options ||= {};
      target.options.values = models.length ? models : ["auto"];
      if (!target.options.values.includes(target.value)) {
        target.value = target.options.values[0];
        target.callback?.(target.value);
      }
    }
    button.name = models.length ? `Loaded ${models.length} models` : "No models listed";
    setTimeout(() => { button.name = label; node.setDirtyCanvas?.(true, true); }, 2500);
  } catch (error) {
    button.name = label;
    alert(error.message || String(error));
  }
  node.setDirtyCanvas?.(true, true);
}

function addApiControls(node) {
  const button = node.addWidget("button", "Connect and load models", null, () => loadModels(node, button));
  button.serialize = false;
}

app.registerExtension({
  name: "Samurai Forge.ExternalAPI",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!NODES.includes(nodeData.name)) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      addApiControls(this);
      return result;
    };
  },
});

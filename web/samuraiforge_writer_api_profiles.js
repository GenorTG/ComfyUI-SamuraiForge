// The writer nodes pick a saved API profile; the address and key are set up in the profiles window and never sit in the workflow.
import { app } from "../../scripts/app.js";
import { adopt, CHANGED, fetchProfiles, openProfiles } from "./samuraiforge_api_profiles.js";

const NODES = ["SAMURAI_V2_IMAGE_PROMPT_WRITER", "SAMURAI_V2_H3_PROMPT_WRITER", "SAMURAI_PromptEnhancer"];
// the profile holds these; the widgets stay for workflows saved before profiles, whose values are stored by position
const HELD = ["api_url", "api_key", "api_type", "api_model", "api_sampling"];
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const typedKey = (node) => String(widget(node, "api_key")?.value || "").trim().replace(/^\*+$/, "");
const say = (detail) => app.extensionManager?.toast?.add({ severity: "info", summary: "API profile", detail, life: 7000 });

function pick(node, name) {
  const values = { llm_backend: true, api_profile: name, api_url: "", api_key: "", api_type: "auto", api_model: "auto", api_model_custom: "", api_sampling: "provider" };
  for (const [field, value] of Object.entries(values)) if (widget(node, field)) widget(node, field).value = value;
  node.setDirtyCanvas?.(true, true);
}

function fill(node, names) {
  const target = widget(node, "api_profile");
  if (!Array.isArray(target?.options?.values)) return;
  // a name this server does not have stays visible instead of turning into another one
  target.options.values = ["", ...(target.value && !names.includes(target.value) ? [target.value] : []), ...names];
  node.setDirtyCanvas?.(true, true);
}

/** A workflow from before profiles holds its own connection: it moves into a profile. */
async function moveConnection(node) {
  const value = (name) => String(widget(node, name)?.value || "").trim();
  const key = typedKey(node);
  if (!value("api_url") || (!key && (value("api_profile") || !widget(node, "llm_backend")?.value))) return;
  const model = value("api_model_custom") || (value("api_model") === "auto" ? "" : value("api_model")), on = widget(node, "llm_backend").value;
  try {
    const name = await adopt({ url: value("api_url"), key, type: value("api_type"), sampling: value("api_sampling"), model });
    pick(node, name);
    widget(node, "llm_backend").value = on;
    widget(node, "api_model_custom").value = model;
    say(key ? `The API key in this workflow was moved into the encrypted profile "${name}". Save the workflow to remove it from the file too.` : `This workflow's API connection is now the profile "${name}".`);
  } catch (error) { say(error.message); }
}

function attach(node) {
  if (!widget(node, "api_profile") || node.samuraiforgeApiProfiles) return;
  node.samuraiforgeApiProfiles = true;
  for (const name of HELD) {
    const item = widget(node, name);
    if (!item) continue;
    item.hidden = true;
    item.computeSize = () => [0, -4];
    if (item.inputEl) item.inputEl.style.display = "none";
  }
  const manage = node.addWidget("button", "API profiles…", null, () => openProfiles((name) => { pick(node, name); refresh(node); }));
  manage.serialize = false;
  const target = widget(node, "api_profile"), callback = target.callback;
  target.callback = function (value) {
    const result = callback?.apply(this, arguments);
    if (value) pick(node, value);
    return result;
  };
  // whatever happens before the move is done, a saved file never gets the key
  const serialize = node.serialize;
  node.serialize = function () {
    const data = serialize.apply(this, arguments), key = typedKey(node);
    if (!key) return data;
    if (Array.isArray(data.widgets_values)) data.widgets_values = data.widgets_values.map((value) => (value === key ? "" : value));
    if (data.widgets_values_named) data.widgets_values_named = { ...data.widgets_values_named, api_key: "" };
    return data;
  };
  const configure = node.onConfigure;
  node.onConfigure = function () {
    const result = configure?.apply(this, arguments);
    moveConnection(node).then(() => refresh(node));
    return result;
  };
  node.setSize?.([node.size[0], node.computeSize()[1]]);
  moveConnection(node).then(() => refresh(node));
}

const refresh = (node) => fetchProfiles().then((data) => fill(node, Object.keys(data.profiles))).catch(() => {});

app.registerExtension({
  name: "Samurai Forge.WriterApiProfiles",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (!NODES.includes(nodeData.name)) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      attach(this);
      return result;
    };
  },
  setup() {
    for (const node of app.graph?._nodes || []) if (NODES.includes(node.type)) attach(node);
    window.addEventListener(CHANGED, ({ detail }) => {
      for (const node of app.graph?._nodes || []) {
        if (!NODES.includes(node.type)) continue;
        const target = widget(node, "api_profile");
        if (detail.renamed && target.value === detail.renamed) target.value = detail.saved;
        fill(node, Object.keys(detail.profiles));
      }
    });
  },
});

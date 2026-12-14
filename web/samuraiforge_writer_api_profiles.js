// Saved external endpoint connections for the writer: address, key, kind, model and sampling mode under one pick.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

const NODES = ["SAMURAI_V2_IMAGE_PROMPT_WRITER", "SAMURAI_V2_H3_PROMPT_WRITER"];
const URL = "/samuraiforge/v2/api-profiles";
const MASK = "*****";

const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const set = (node, name, value) => {
  const target = widget(node, name);
  if (!target || value === undefined || value === null) return;
  const listed = target.options?.values;
  if (Array.isArray(listed) && value !== "" && !listed.includes(value)) return;
  target.value = value;
  target.callback?.(value);
};

function say(summary, detail = "") {
  const toast = app.extensionManager?.toast;
  if (toast) toast.add({ severity: "info", summary, detail, life: 5000 });
  else console.info(`[Samurai Forge] ${summary}: ${detail}`);
}

async function fetchProfiles() {
  try {
    const response = await api.fetchApi(URL);
    return response.ok ? await response.json() : { profiles: {}, env: {} };
  } catch { return { profiles: {}, env: {} }; }
}

function attach(node) {
  if (!widget(node, "api_url") || !widget(node, "api_profile") || node.samuraiforgeApiProfiles) return false;
  node.samuraiforgeApiProfiles = true;
  const save = node.addWidget("button", "Save API profile", null, () => store(node));
  const remove = node.addWidget("button", "Delete API profile", null, () => drop(node));
  const fromEnv = node.addWidget("button", "API key from .env", null, () => envFill(node));
  save.serialize = false;
  remove.serialize = false;
  fromEnv.serialize = false;

  node.samuraiforgeApiFill = (data) => {
    const pick = widget(node, "api_profile");
    if (!pick) return;
    const names = Object.keys(data.profiles || {});
    const chosen = pick.value;
    // keep a profile name saved in the workflow even before the list has loaded
    const listed = chosen && !names.includes(chosen) ? ["", chosen, ...names] : ["", ...names];
    pick.options.values = listed;
    if (chosen) pick.value = chosen;
  };
  // the node's own change handler applies the pick, mask included
  const pick = widget(node, "api_profile");
  const callback = pick.callback;
  pick.callback = function (value) {
    const result = callback?.apply(this, arguments);
    if (value) apply(node, value);
    return result;
  };
  fetchProfiles().then((data) => node.samuraiforgeApiFill(data));
  const size = node.computeSize?.();
  if (size && (node.size?.[1] || 0) < size[1]) node.setSize?.([node.size[0], size[1]]);
  node.setDirtyCanvas?.(true, true);
  return true;
}

async function apply(node, name) {
  const data = await fetchProfiles();
  const profile = data.profiles?.[name];
  if (!profile) return;
  set(node, "llm_backend", true);
  set(node, "api_url", profile.url || "");
  set(node, "api_key", profile.has_key ? MASK : "");
  set(node, "api_type", profile.type || "auto");
  set(node, "api_sampling", profile.sampling || "node");
  const custom = widget(node, "api_model_custom");
  if (custom) { custom.value = profile.model || ""; custom.callback?.(custom.value); }
  node.setDirtyCanvas?.(true, true);
  say("API profile", `${name} applied; the key stays in the profile, the workflow only keeps the mask.`);
}

async function envFill(node) {
  const response = await api.fetchApi(`${URL}/env`);
  const env = response.ok ? await response.json() : {};
  if (!env.key) return say("API profile", `No key found in ${env.file || "the env file"}.`);
  if (env.url) set(node, "api_url", env.url);
  set(node, "api_key", env.key);
  set(node, "llm_backend", true);
  node.setDirtyCanvas?.(true, true);
  say("API profile", "Address and key filled from the env file; save it as a profile to keep them.");
}

// the key field holds the mask on a loaded profile: reuse the stored key instead of saving asterisks
async function keyToSave(node) {
  const typed = String(widget(node, "api_key")?.value || "");
  const name = String(widget(node, "api_profile")?.value || "");
  if (name && (!typed || !typed.replace(/\*/g, ""))) {
    // the server keeps the key for this profile and fills it in when the name is sent back empty
    return "";
  }
  return typed;
}

async function store(node) {
  const name = window.prompt("Name for this connection", widget(node, "api_profile")?.value
    || (widget(node, "api_url")?.value || "").replace(/^https?:\/\//, "").split("/")[0]);
  if (!name?.trim()) return;
  const body = {
    name: name.trim(),
    url: String(widget(node, "api_url")?.value || "").trim(),
    key: await keyToSave(node),
    type: String(widget(node, "api_type")?.value || "auto"),
    model: String(widget(node, "api_model_custom")?.value || "").trim() || String(widget(node, "api_model")?.value || ""),
    sampling: String(widget(node, "api_sampling")?.value || "node"),
  };
  const response = await api.fetchApi(URL, { method: "POST", body: JSON.stringify(body) });
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) return say("API profile", answer.error || "Could not save the profile.");
  node.samuraiforgeApiFill?.(answer);
  const pick = widget(node, "api_profile");
  if (pick) pick.value = answer.saved;
  set(node, "api_key", MASK);
  say("API profile", `Saved "${answer.saved}": key encrypted in the profile, mask in the workflow.`);
}

async function drop(node) {
  const name = widget(node, "api_profile")?.value;
  if (!name) return say("API profile", "Pick a saved profile first.");
  const response = await api.fetchApi(`${URL}?name=${encodeURIComponent(name)}`, { method: "DELETE" });
  if (!response.ok) return say("API profile", "Could not delete the profile.");
  node.samuraiforgeApiFill?.(await response.json());
  say("API profile", "Deleted.");
}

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
  // nodes that were already on the canvas when the page loaded never ran onNodeCreated
  setup() {
    const walk = () => {
      for (const node of app.graph?._nodes || []) if (NODES.includes(node.type)) attach(node);
    };
    walk();
    const timer = setInterval(walk, 2000);
    setTimeout(() => clearInterval(timer), 30000);
  },
});

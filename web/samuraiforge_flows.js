import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

// Workflow files for the chat: which there are, a new one from a template or from the open one, and opening and saving them.
const ROOT = "workflows/";
const store = () => app.extensionManager?.workflow;
const nameOf = (flow) => flow.path.slice(ROOT.length).replace(/\.json$/i, "");
const cleaned = (name) => String(name || "").replace(/\.json$/i, "").replace(/[\\/:*?"<>|]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 80);
// nodes finish loading a frame or two later; a page in the background draws no frames
const drawn = () => new Promise((done) => { requestAnimationFrame(() => requestAnimationFrame(done)); setTimeout(done, 400); });

/** The name of the open workflow's file, or nothing while it was never saved. */
export const openFlow = () => { const flow = store()?.activeWorkflow; return flow?.isPersisted ? nameOf(flow) : ""; };

export async function listFlows() {
  await store().syncWorkflows();
  return store().workflows.filter((flow) => flow.isPersisted).sort((a, b) => b.lastModified - a.lastModified).map(nameOf);
}

export async function listTemplates() {
  const response = await api.fetchApi("/samuraiforge/browser/templates");
  if (!response.ok) throw new Error("The templates could not be read.");
  return (await response.json()).groups.flatMap((group) => group.templates.map((entry) => ({ file: entry.name, title: `${group.family}: ${entry.title}` })));
}

/** Saves the open workflow's file. */
export async function saveFlow() {
  const flow = store().activeWorkflow;
  if (!flow?.isPersisted) return "";
  flow.changeTracker?.captureCanvasState?.();
  await store().saveWorkflow(flow);
  return nameOf(flow);
}

/** Opens a new workflow in a tab of its own and saves it: a template, or a copy of the open one. */
export async function createFlow(name, template) {
  const wanted = cleaned(name);
  if (!wanted) throw new Error("Give the new workflow a name.");
  if ((await listFlows()).some((entry) => entry.toLowerCase() === wanted.toLowerCase())) throw new Error(`There is already a workflow "${wanted}". Pick another name.`);
  let graph = app.graph.serialize();
  if (template) {
    const response = await api.fetchApi(`/samuraiforge/browser/template?name=${encodeURIComponent(template)}`);
    if (!response.ok) throw new Error("That template could not be read.");
    graph = await response.json();
  }
  store().activeWorkflow?.changeTracker?.captureCanvasState?.();
  // results are matched to their workflow by this id, so a copy needs one of its own
  await app.loadGraphData({ ...structuredClone(graph), id: crypto.randomUUID() }, true, true, wanted);
  await drawn();
  await store().saveWorkflow(store().activeWorkflow);
  return nameOf(store().activeWorkflow);
}

export async function showFlow(name) {
  const names = await listFlows(), wanted = String(name || "").replace(/\.json$/i, "").toLowerCase();
  const hits = names.filter((entry) => entry.toLowerCase() === wanted), near = hits.length ? hits : names.filter((entry) => entry.toLowerCase().includes(wanted));
  if (!wanted || near.length !== 1) throw new Error(near.length ? `Several workflows fit "${name}": ${near.slice(0, 30).join("; ")}` : `There is no workflow "${name}". Use list_saved.`);
  const flow = store().getWorkflowByPath(`${ROOT}${near[0]}.json`);
  if (store().isActive(flow)) return near[0];
  store().activeWorkflow?.changeTracker?.captureCanvasState?.();
  await flow.load();
  await app.loadGraphData(structuredClone(JSON.parse(JSON.stringify(flow.activeState))), true, true, flow);
  await drawn();
  return near[0];
}

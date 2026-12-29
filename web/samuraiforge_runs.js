// Which open workflow a run belongs to. ComfyUI keeps the nodes of every open tab alive, and workflows made from one
// template hold the same node ids, so the id alone says nothing about whose event it is.
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";

export const REFUSED = "samuraiforge-run-refused";
const runs = new Map(), sending = new Set();
let running = "";

const queue = api.queuePrompt;
api.queuePrompt = function (...args) {
  const graph = new WeakRef(app.graph), sent = queue.apply(this, args);
  // a refused run sends no execution event: whoever waits for one is told here
  const known = sent.then((reply) => { if (reply?.prompt_id) runs.set(reply.prompt_id, graph); }, () => window.dispatchEvent(new CustomEvent(REFUSED))).finally(() => sending.delete(known));
  sending.add(known);
  return sent;
};
api.addEventListener("execution_start", ({ detail }) => { running = detail?.prompt_id || ""; });
for (const name of ["execution_success", "execution_error", "execution_interrupted"]) api.addEventListener(name, () => { running = ""; });

/** The workflow this page queued a run from: nothing for a run from another page or from before a reload, `false` once that workflow is closed. */
export async function queuedFrom(id = running) {
  // a run can start before the answer that names it has arrived
  if (id && !runs.has(id)) await Promise.all(sending);
  return runs.has(id) ? runs.get(id).deref() || false : null;
}
/** The workflow an event of a run is about; for a run this page does not know, the one on screen. */
export async function graphOf(id = running) { return (await queuedFrom(id)) ?? app.graph; }

const rootOf = (node) => node.graph?.rootGraph || node.graph;
export const inGraph = (node, graph) => Boolean(graph) && rootOf(node) === graph;
/** Whether a node is in the tab on screen: the panels of the others wait until theirs is opened again. */
export const onScreen = (node) => !document.hidden && inGraph(node, app.graph);

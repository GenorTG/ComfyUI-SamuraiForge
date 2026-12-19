import { api } from "../../scripts/api.js";

// The chat's "Organize LoRAs" task: the chat's model sorts each LoRA from what is known about it, the user checks the plan, the server moves the files.
const NAME = /^[A-Za-z0-9 _\-().+]{3,60}$/;
const element = (tag, css = "", props = {}) => Object.assign(document.createElement(tag), props, css ? { style: css } : {});
const FIELD = "background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:5px;font:11px system-ui,sans-serif;padding:3px 5px;box-sizing:border-box;min-width:0";

/** The folders as they are, with the notes of every LoRA that has one: the plan is checked against those for overlaps. */
export async function scanLoras() {
  const [response, notes] = await Promise.all([api.fetchApi("/samuraiforge/v2/lora-tidy/scan"), api.fetchApi("/samuraiforge/v2/auto-loras")]);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "The LoRA folders could not be read. Restart ComfyUI.");
  data.library = notes.ok ? (await notes.json()).entries || [] : [];
  return data;
}

const stem = (file) => file.split("/").pop().replace(/\.safetensors$/i, "");
const short = (file) => file.split("/").slice(-2).join("/");
/** Where a LoRA that is already sorted stays: its category and name as they are. */
function placed(item, scan) {
  const folder = item.file.split("/")[1];
  return { category: Object.keys(scan.categories).find((key) => scan.categories[key].folder === folder) || "unknown", name: stem(item.file) };
}

/** What is wrong with a row, or "". A row that stays where it is only needs its notes. */
function problem(row, scan, plan) {
  if (!row.move || row.remove) return "";
  if (!scan.categories[row.category]) return `the category is one of: ${Object.keys(scan.categories).join(", ")}`;
  if (!NAME.test(row.name || "")) return "the name is 3 to 60 characters: letters, digits, spaces and - _ ( ) . + only";
  const wanted = row.name.toLowerCase(), twin = plan.find((other) => other !== row && other.include !== false && other.family === row.family && other.name.toLowerCase() === wanted);
  if (twin) return `"${row.name}" is already the name of ${short(twin.file)}`;
  if ((scan.names?.[row.family] || []).some((taken) => taken.toLowerCase() === wanted) && stem(row.file).toLowerCase() !== wanted) return `"${row.name}" is already the name of another LoRA of this model`;
  return "";
}

function answerOf(text) {
  const body = text.replace(/<think>[\s\S]*?(<\/think>|$)/g, "");
  for (const match of [...body.matchAll(/\{[\s\S]*\}/g)].reverse()) {
    try { return JSON.parse(match[0]); } catch { /* the next candidate */ }
  }
  throw new Error("the answer was not one JSON object");
}

/** One LoRA through the model: its row of the plan, checked, with at most two corrections. `ask(messages)` returns the model's text. */
export async function sortOne(item, scan, plan, ask) {
  // a LoRA of a model without its own folder keeps its place and only gets notes; one with notes already keeps its place too
  const fixed = !scan.families[item.family], keep = fixed || (item.note && !item.move) ? placed(item, scan) : null;
  const messages = [{ role: "system", content: scan.rules },
    { role: "user", content: `${fixed ? "This LoRA is of a model the pack does not sort into folders: it stays where it is, write only its notes, with enabled false.\n" : keep ? `This LoRA is sorted already: keep category "${keep.category}" and name "${keep.name}" and write only its notes.\n` : ""}What is known about it:\n${JSON.stringify(item, null, 1)}\n\nAnswer with the JSON object only.` }];
  let error = "";
  for (let attempt = 0; attempt < 3; attempt++) {
    const text = await ask(messages);
    try {
      const answer = answerOf(text);
      const row = { file: item.file, family: item.family, move: item.move && !fixed, fixed, include: true, category: String(answer.category || "").trim(), name: String(answer.name || "").trim().replace(/\.safetensors$/i, ""),
        does: String(answer.does || ""), when: String(answer.when || ""), triggers: Array.isArray(answer.triggers) ? answer.triggers.join(", ") : String(answer.triggers || ""),
        strength: Number.isFinite(Number(answer.strength)) ? Number(answer.strength) : 0.8, enabled: answer.enabled === true, ...(keep || {}) };
      if (item.family === "ace") row.category = "music";
      // it moves when its folder or name change
      if (!fixed) row.move = item.move || scan.categories[row.category]?.folder !== item.file.split("/")[1] || row.name !== stem(item.file);
      error = problem(row, scan, plan);
      if (!error) return row;
    } catch (failed) { error = failed.message; }
    messages.push({ role: "assistant", content: text }, { role: "user", content: `That cannot be used: ${error}. Answer again with the whole JSON object.` });
  }
  return { file: item.file, family: item.family, move: item.move && !fixed, fixed, include: false, ...(keep || { category: "unknown", name: stem(item.file).replace(/[^A-Za-z0-9 _\-().+]+/g, " ").trim().slice(0, 60) }), does: "", when: "", triggers: "", strength: 0.8, enabled: false, error };
}

/** The plan as the chat's model reads it. */
export function planText(plan) {
  if (!plan?.length) return "There is no plan yet: the user starts it with the “Find unsorted LoRAs” button.";
  return plan.map((row, index) => `${index + 1}. ${row.include === false ? "(skipped) " : ""}${row.remove ? "(TO BE REMOVED) " : ""}${row.existing ? "(sorted before) " : ""}${row.file} → ${row.category}/${row.name}${row.enabled ? " (offered to the writer)" : ""}; does: ${row.does || "-"}; when: ${row.when || "-"}; triggers: ${row.triggers || "-"}; strength ${row.strength}${row.error ? `; PROBLEM: ${row.error}` : ""}`).join("\n");
}

/** The LoRAs that have notes already, of the models in the plan (of all when there is no plan), one line each. */
function libraryText(scan, plan) {
  const families = new Set((plan || []).map((row) => row.family)), inPlan = new Set((plan || []).map((row) => row.file));
  const rows = (scan?.library || []).filter((entry) => !inPlan.has(entry.file) && (!families.size || families.has(entry.family)));
  return rows.map((entry) => `- ${entry.file} (${entry.enabled ? "offered to the writer" : "not offered"}, strength ${entry.strength}): ${(entry.does || "").slice(0, 110)}${entry.when ? ` | when: ${entry.when.slice(0, 90)}` : ""}`).join("\n") || "(none)";
}

export function loraInstructions(guide, scan, plan) {
  return `${guide.loras || ""}

# Categories
${Object.entries(scan?.categories || {}).map(([key, entry]) => `- ${key} (folder ${entry.folder}): ${entry.about}`).join("\n")}

# Actions
To change the plan, write an action block and stop; the result comes back to you. Several may stand in one block, one per line:
\`\`\`action
{"tool":"set_row","number":2,"category":"position_act","name":"Standing doggy - krea2doggy"}
\`\`\`
- set_row: change one row by its number: any of category, name, does, when, triggers, strength, enabled (offered to the writer), include (false skips it), remove (true: the file leaves the models folder for a backup folder; only when the user said so). Leave out what stays.
- To change a LoRA that is not in the plan yet, name it by its file instead of a number: {"tool":"set_row","file":"Krea 2/positions/Missionary POV - kreamissionary.safetensors","enabled":false}. It joins the plan.
Only the user moves or removes files, with the button under the plan. Never say a file was moved or removed.

# LoRAs sorted before, with their notes
${libraryText(scan, plan)}

# The plan now
${planText(plan)}`;
}

export function setRow(action, plan, scan) {
  if (action.tool !== "set_row") return { text: `There is no action "${action.tool}". The only action is set_row.`, failed: true };
  let row = action.file ? plan.find((entry) => entry.file === action.file) : plan?.[Number(action.number) - 1];
  if (!row && action.file) {
    const entry = (scan?.library || []).find((known) => known.file === action.file);
    if (!entry) return { text: `There is no LoRA "${action.file}" among the sorted ones; use the file exactly as listed.`, failed: true };
    row = { file: entry.file, family: entry.family, move: false, existing: true, fixed: !scan.families[entry.family], include: true, ...placed(entry, scan),
      does: entry.does || "", when: entry.when || "", triggers: entry.triggers || "", strength: entry.strength ?? 0.8, enabled: Boolean(entry.enabled) };
    plan.push(row);
  }
  if (!row) return { text: `There is no row ${action.number}; the plan has ${plan?.length || 0}.`, failed: true };
  const before = { ...row };
  for (const name of ["category", "name", "does", "when", "triggers"]) if (action[name] !== undefined) row[name] = String(action[name]).trim();
  if (Number.isFinite(Number(action.strength)) && action.strength !== undefined) row.strength = Number(action.strength);
  for (const name of ["enabled", "include", "remove"]) if (action[name] !== undefined) row[name] = action[name] === true || /^(true|yes|on)$/i.test(String(action[name]));
  if (row.fixed && (row.category !== before.category || row.name !== before.name)) { Object.assign(row, before); return { text: `Row ${action.number} stays where it is: the pack does not sort LoRAs of its model. Change only its notes.`, failed: true }; }
  if (!row.move && (row.category !== before.category || row.name !== before.name)) row.move = true;
  const error = problem(row, scan, plan);
  if (error && row.include !== false) { Object.assign(row, before); return { text: `Row ${action.number} not changed: ${error}.`, failed: true }; }
  delete row.error;
  return { text: `Row ${plan.indexOf(row) + 1} (${short(row.file)}): ${row.remove ? "to be removed" : `${row.category}/${row.name}${row.enabled ? ", offered to the writer" : ", not offered"}`}${row.include === false ? ", skipped" : ""}.` };
}

/** The plan as rows to check and change by hand; `changed` is called after every edit. */
export function planCard(plan, scan, changed) {
  // `changed(true)` asks for the card to be drawn again
  const card = element("div", "display:flex;flex-direction:column;gap:5px");
  const categories = Object.keys(scan?.categories || {});
  plan.forEach((row, index) => {
    const box = element("div", `border:1px solid ${row.error ? "#a55" : "#3d4a55"};border-radius:6px;padding:5px 6px;display:flex;flex-direction:column;gap:4px;opacity:${row.include === false ? .5 : 1}`);
    const head = element("div", "display:flex;gap:5px;align-items:center");
    const take = element("input", "", { type: "checkbox", checked: row.include !== false, title: "Include this LoRA" });
    const drop = element("label", "display:flex;gap:3px;align-items:center;font-size:11px;color:#e99;cursor:pointer", { title: "Move the file out of the models folder into lora_backup_removed beside ComfyUI" });
    const dropped = element("input", "", { type: "checkbox", checked: Boolean(row.remove) });
    drop.append(dropped, "remove");
    head.append(take, element("span", "font-size:11px;opacity:.75;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1", { textContent: `${index + 1}. ${row.existing ? "(sorted before) " : ""}${short(row.file)}`, title: row.file }), drop);
    const place = element("div", "display:flex;gap:4px");
    const category = element("select", `${FIELD};flex:0 0 96px`, { title: "Category, the folder it goes to" });
    category.append(...categories.map((key) => new Option(scan.categories[key].folder, key)));
    category.value = row.category;
    const name = element("input", `${FIELD};flex:1`, { value: row.name, title: "New file name, without .safetensors" });
    category.disabled = name.disabled = Boolean(row.fixed);
    if (row.fixed) name.title = category.title = "The pack does not sort LoRAs of this model into folders: it stays where it is and only gets its notes";
    place.append(category, name);
    const notes = element("details", "font-size:11px");
    const lines = element("div", "display:flex;flex-direction:column;gap:3px;margin-top:3px");
    const field = (key, label) => { const input = element("input", FIELD, { value: row[key] ?? "", placeholder: label, title: label }); input.addEventListener("change", () => { row[key] = input.value.trim(); changed(); }); return input; };
    const auto = element("label", "display:flex;gap:4px;align-items:center", { title: "The prompt writer may add it by itself when a request fits" });
    const on = element("input", "", { type: "checkbox", checked: row.enabled });
    const strength = element("input", `${FIELD};width:56px`, { type: "number", step: "0.05", value: row.strength, title: "Strength" });
    auto.append(on, "offered to the writer, strength", strength);
    lines.append(field("does", "what it does"), field("when", "when it fits"), field("triggers", "trigger words, comma separated"), auto);
    notes.append(element("summary", "cursor:pointer;opacity:.8", { textContent: row.error ? `Not sorted: ${row.error}` : row.does || "notes" }), lines);
    box.append(head, place, notes);
    if (row.remove) { place.style.display = notes.style.display = "none"; box.style.borderColor = "#a55"; }
    dropped.addEventListener("change", () => { row.remove = dropped.checked; changed(true); });
    card.append(box);
    take.addEventListener("change", () => { row.include = take.checked; box.style.opacity = take.checked ? 1 : .5; changed(); });
    category.addEventListener("change", () => { row.category = category.value; row.move = true; changed(); });
    name.addEventListener("change", () => { row.name = name.value.trim(); row.move = true; changed(); });
    on.addEventListener("change", () => { row.enabled = on.checked; changed(); });
    strength.addEventListener("change", () => { row.strength = Number(strength.value) || 0; changed(); });
  });
  return card;
}

/** Checks every included row; the first problem, or "". */
export function planProblem(plan, scan) {
  for (const [index, row] of plan.entries()) {
    const error = row.include === false ? "" : problem(row, scan, plan);
    if (error) return `Row ${index + 1}: ${error}.`;
  }
  return "";
}

/** Moves, renames and notes the included rows; returns the server's results. */
export async function applyPlan(plan) {
  const items = plan.filter((row) => row.include !== false).map((row) => row.remove ? { file: row.file, remove: true } : ({ file: row.file, ...(row.move ? { category: row.category, name: row.name } : {}),
    note: { does: row.does, when: row.when, triggers: row.triggers, strength: row.strength, enabled: row.enabled } }));
  const response = await api.fetchApi("/samuraiforge/v2/lora-tidy/apply", { method: "POST", body: JSON.stringify({ items }) }), data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "The LoRAs could not be moved.");
  return data;
}

/** The pairs closest in meaning, as lines for the review: each overlap once, with what the other one does. */
export async function overlaps(plan, scan) {
  const rows = plan.filter((row) => row.include !== false && !row.remove).map(({ file, family, name, does, when, triggers }) => ({ file, family, name, does, when, triggers }));
  const response = await api.fetchApi("/samuraiforge/v2/lora-tidy/similar", { method: "POST", body: JSON.stringify({ rows }) });
  if (!response.ok) return "";
  const notes = new Map([...(scan?.library || []), ...plan].map((entry) => [entry.file, entry])), told = new Set();
  const pairs = (await response.json()).pairs.sort((a, b) => Number(Boolean(b.same_file)) - Number(Boolean(a.same_file)));
  const lines = pairs.filter(({ file, other }) => {
    const key = [file, other].sort().join("|");
    return !told.has(key) && told.add(key);
  }).map(({ file, other, score, same_file: same }) => {
    const row = plan.findIndex((entry) => entry.file === other);
    return `- row ${plan.findIndex((entry) => entry.file === file) + 1} (${short(file)}) and ${row >= 0 ? `row ${row + 1}` : "the sorted"} ${other}${notes.get(other)?.enabled ? ", offered to the writer" : ""} (${same ? "THE VERY SAME FILE, a copy under another name" : `closeness ${score}`}): ${(notes.get(other)?.does || "").slice(0, 120)}`;
  });
  return lines.length ? `Pairs close in meaning, found by comparing their notes (1 is the same; above 0.85 is very close):\n${lines.join("\n")}` : "No pair is close in meaning to another LoRA of its model.";
}

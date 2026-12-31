// The profile browser of the model loaders: every settings profile of the model's family, what was changed by hand since one was picked, and the values themselves.

const CSS = `
.pfprof{display:flex;flex-direction:column;gap:6px;height:100%;min-height:0;box-sizing:border-box;color:var(--input-text,#e7eef5);font:12px/1.35 system-ui,sans-serif}
.pfprof[hidden],.pfprof [hidden]{display:none!important}
.pfprof>*{flex:0 0 auto}
.pfprof-bar{display:flex;flex-wrap:wrap;gap:5px;align-items:center}
.pfprof-btn{cursor:pointer;padding:3px 9px;border-radius:4px;border:1px solid #46545f;background:#28323a;color:#e7eef5;font:inherit;white-space:nowrap}
.pfprof-btn:hover:not(:disabled){background:#33414c}
.pfprof-btn:disabled{opacity:.45;cursor:default}
.pfprof-btn[aria-pressed="true"]{background:#2e5f86;border-color:#4a86b8;color:#fff}
.pfprof-switch{padding:6px 14px;font-weight:700}
.pfprof-switch[aria-pressed="true"]{background:#2f7d4f;border-color:#59c386}
.pfprof-newer{border-color:#c78a3a;color:#ffd9a0;white-space:normal;text-align:left}
.pfprof-gap{flex:1}
.pfprof-card{display:flex;flex-direction:column;gap:6px;padding:9px 10px;border:1px solid #35506a;border-radius:6px;background:#18222b}
.pfprof-card.pfprof-dirty{border-color:#c78a3a}
.pfprof-title{font-size:14px;font-weight:700;overflow-wrap:anywhere}
.pfprof-sub{opacity:.7;overflow-wrap:anywhere}
.pfprof-state{font-weight:600;color:#7fd6a0}
.pfprof-dirty .pfprof-state{color:#ffb870}
.pfprof-changes{display:grid;grid-template-columns:minmax(90px,auto) 1fr 1fr auto;gap:2px 10px;align-items:center;max-height:150px;overflow-y:auto;padding:5px 7px;border-radius:4px;background:#2a2118}
.pfprof-changes>*{overflow-wrap:anywhere;min-width:0}
.pfprof-head{opacity:.6;font-size:11px}
.pfprof-now{color:#ffcf99;font-weight:600}
.pfprof-fields{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:4px 12px;max-height:230px;overflow-y:auto}
.pfprof-fields label{display:flex;gap:6px;align-items:center;min-width:0}
.pfprof-fields span{flex:0 0 92px;opacity:.75}
.pfprof-fields input,.pfprof-fields select,.pfprof-search{min-width:0;box-sizing:border-box;background:#0b1014;color:#e7eef5;border:1px solid #46545f;border-radius:4px;padding:3px 6px;font:inherit}
.pfprof-fields input:not([type=checkbox]),.pfprof-fields select{flex:1 1 0;width:0}
.pfprof-changed input,.pfprof-changed select{border-color:#c78a3a}
.pfprof-search{flex:1 1 140px}
.pfprof-list{flex:1 1 0;min-height:80px;overflow-y:auto;overflow-x:hidden;border:1px solid #33414c;border-radius:5px;background:#13191e}
.pfprof-group{position:sticky;top:0;z-index:1;padding:4px 8px;background:#22303c;color:#cfe6fa;font-size:11px;font-weight:600}
.pfprof-row{display:flex;gap:6px;align-items:center;padding:5px 8px;border-bottom:1px solid #26323b;border-left:3px solid transparent;background:#1b232a;cursor:pointer}
.pfprof-row:hover{background:#24303a}
.pfprof-row[aria-selected="true"]{border-left-color:#58a6ff;background:#203647}
.pfprof-name{flex:1 1 0;min-width:0;overflow-wrap:anywhere}
.pfprof-name small{display:block;opacity:.6;font-size:11px}
.pfprof-tag{flex:0 0 auto;padding:1px 7px;border-radius:8px;background:#2c3a45;color:#b9d3e4;font-size:10px;white-space:nowrap}
.pfprof-tag-turbo{background:#2f5d41;color:#c9f2d8}
.pfprof-icon{flex:0 0 auto;cursor:pointer;border:0;background:none;color:#9fb4c4;font:14px/1 system-ui,sans-serif;padding:2px 4px}
.pfprof-icon:hover{color:#fff}
.pfprof-icon[aria-pressed="true"]{color:#ffd36b;cursor:default}
.pfprof-empty{padding:14px;opacity:.7;text-align:center}
.pfprof-status{min-height:16px;font-size:11px;color:#9fc7e4;overflow-wrap:anywhere}
`;

const LABELS = {
  turbo: "Turbo", second_pass: "Second pass", steps: "Steps", cfg: "CFG", sampler_name: "Sampler", scheduler: "Scheduler", refine_steps: "2nd pass steps", refine_denoise: "2nd pass denoise",
  refine_cfg: "2nd pass CFG", refine_sampler: "2nd sampler", refine_scheduler: "2nd scheduler", start_sigma: "2nd start sigma", shift_video: "Video shift", shift_audio: "Sound shift", audio_from: "Sound from",
  sol_attention: "Sol attention", sol_when: "Sol when", sol_tau: "Sol tau", sol_start_percent: "Sol start", sol_end_percent: "Sol end", sol_extra_tokens: "Sol extra tokens", attention_backend: "Attention",
  sparse_attention: "Sparse attention", keep_percent: "Sparse keep %", vsa_start: "Sparse start", vsa_end: "Sparse end", turbo_lora: "Turbo LoRA", turbo_strength: "Turbo strength",
};
const labelOf = (name) => LABELS[name] || name.replaceAll("_", " ");
const shown = (value) => (typeof value === "boolean" ? (value ? "on" : "off") : typeof value === "number" ? String(+value.toFixed(4)) : String(value ?? "").split("/").pop().replace(/\.safetensors$/i, ""));

function el(tag, className = "", props = {}, ...children) {
  const made = Object.assign(document.createElement(tag), props);
  made.className = className;
  made.append(...children);
  return made;
}

/** The main values of a profile in one line, without those its name says already. */
function summary(settings, label) {
  const two = settings.second_pass && settings.refine_steps;
  return [settings.steps != null && `${settings.steps}${two ? ` + ${settings.refine_steps}` : ""} steps`, settings.cfg != null && `CFG ${shown(settings.cfg)}`,
    settings.sampler_name && `${settings.sampler_name} / ${settings.scheduler}`, settings.sparse_attention && `sparse ${shown(settings.keep_percent)}%`,
    settings.turbo_lora && `${shown(settings.turbo_lora)} at ${shown(settings.turbo_strength)}`]
    .filter((part) => part && !label.toLowerCase().includes(part.toLowerCase())).join(" · ");
}

/**
 * `actions`: pick(name), revert(), set(field, value), save(), saveAs(), makeDefault(name), rename(name), remove(name).
 * `extra` are ready buttons for the top bar. `paint` takes what the loader knows and redraws only what changed.
 */
export function profilePanel(actions, extra) {
  if (!document.getElementById("pfprof-css")) document.head.append(el("style", "", { id: "pfprof-css", textContent: CSS }));
  const button = (text, title, act, className = "") => {
    const made = el("button", `pfprof-btn ${className}`, { type: "button", textContent: text, title });
    made.addEventListener("click", act);
    return made;
  };
  const top = el("div", "pfprof-bar", {}, ...extra);
  const title = el("div", "pfprof-title"), sub = el("div", "pfprof-sub"), state = el("div", "pfprof-state");
  const changes = el("div", "pfprof-changes"), fields = el("div", "pfprof-fields", { hidden: true });
  const revert = button("Revert to profile", "Puts every setting back to what the picked profile says", () => actions.revert());
  const save = button("Save changes", "", () => actions.save());
  const saveAs = button("Save as…", "Keep the settings as they are now as a new profile every model of this family can use", () => actions.saveAs());
  const values = button("Edit values", "Shows every setting of the profile. What you change here changes the workflow; Save keeps it in the profile.", () => { fields.hidden = !fields.hidden; values.setAttribute("aria-pressed", String(!fields.hidden)); });
  const card = el("div", "pfprof-card", {}, title, sub, state, changes, el("div", "pfprof-bar", {}, revert, save, saveAs, values), fields);
  const search = el("input", "pfprof-search", { type: "search", placeholder: "Search profiles: euler, 8 steps, turbo…" });
  let filter = "All", last = null, listed = "", changed = "", held = "";
  const filters = ["All", "Normal", "Turbo", "Yours"].map((name) => button(name, "", () => { filter = name; listed = ""; paint(last); }));
  const list = el("div", "pfprof-list", { role: "listbox" }), status = el("div", "pfprof-status");
  const root = el("div", "pfprof", {}, top, card, el("div", "pfprof-bar", {}, search, ...filters), list, status);
  search.addEventListener("input", () => { listed = ""; paint(last); });
  for (const name of ["pointerdown", "wheel", "keydown", "contextmenu"]) root.addEventListener(name, (event) => event.stopPropagation());

  function drawList({ entries, picked }) {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    const groups = new Map([["Default of this model", []], ["Yours", []], ["Normal", []], ["Turbo", []], ["Saved prompts & settings", []]]);
    for (const entry of entries) {
      const text = `${entry.name} ${entry.sub}`.toLowerCase();
      if (!words.every((word) => text.includes(word)) || (filter === "Normal" && entry.turbo) || (filter === "Turbo" && !entry.turbo) || (filter === "Yours" && !entry.user)) continue;
      groups.get(entry.set ? "Saved prompts & settings" : entry.isDefault ? "Default of this model" : entry.user ? "Yours" : entry.turbo ? "Turbo" : "Normal").push(entry);
    }
    const kept = list.scrollTop;
    list.replaceChildren(...[...groups].filter(([, rows]) => rows.length).flatMap(([name, rows]) => [el("div", "pfprof-group", { textContent: `${name} (${rows.length})` }), ...rows.map((entry) => {
      const row = el("div", "pfprof-row", { title: entry.source || "Use this profile" }, el("div", "pfprof-name", {}, entry.label, ...(entry.sub ? [el("small", "", { textContent: entry.sub })] : [])));
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", String(entry.name === picked));
      if (entry.turbo) row.append(el("span", "pfprof-tag pfprof-tag-turbo", { textContent: "turbo" }));
      if (entry.user) row.append(el("span", "pfprof-tag", { textContent: "yours" }));
      const icon = (text, hint, act) => {
        const made = el("button", "pfprof-icon", { type: "button", textContent: text, title: hint, ariaLabel: hint });
        made.addEventListener("click", (event) => { event.stopPropagation(); act(); });
        row.append(made);
        return made;
      };
      if (!entry.set) {
        const star = icon(entry.isDefault ? "★" : "☆", entry.isDefault ? "This model starts with this one" : `Make this the model's default${entry.turbo ? " with turbo on" : ""}`, () => { if (!entry.isDefault) actions.makeDefault(entry.name); });
        star.setAttribute("aria-pressed", String(entry.isDefault));
      }
      if (entry.user) {
        icon("✎", "Rename", () => actions.rename(entry.name));
        icon("✕", "Delete, for every model of the family", () => actions.remove(entry.name));
      }
      row.addEventListener("click", () => actions.pick(entry.name));
      return row;
    })]));
    if (!list.children.length) list.append(el("div", "pfprof-empty", { textContent: entries.length ? "No profile fits this search." : "No profiles for this model yet: set its sampling settings, then press Save as…" }));
    list.scrollTop = kept;
  }

  function drawChanges(rows) {
    changes.hidden = !rows.length;
    changes.replaceChildren(...["Setting", "Profile", "Now", ""].map((text) => el("span", "pfprof-head", { textContent: text })), ...rows.flatMap(({ name, was, now }) => {
      const back = el("button", "pfprof-icon", { type: "button", textContent: "↺", title: `Put ${labelOf(name)} back`, ariaLabel: `Put ${labelOf(name)} back` });
      back.addEventListener("click", () => actions.set(name, was));
      return [el("span", "", { textContent: labelOf(name) }), el("span", "", { textContent: shown(was) }), el("span", "pfprof-now", { textContent: shown(now) }), back];
    }));
  }

  function drawFields(rows, dirty) {
    fields.replaceChildren(...rows.map(({ name, value, options, fixed }) => {
      const input = options ? el("select") : el("input", "", typeof value === "boolean" ? { type: "checkbox" } : { type: typeof value === "number" ? "number" : "text", step: "any" });
      if (options) input.append(...(options.includes(value) ? options : [value, ...options]).map((each) => new Option(shown(each), each)));
      if (typeof value === "boolean") input.checked = value; else input.value = value;
      input.disabled = fixed;
      if (fixed) input.title = "Set by a wire in the workflow";
      input.addEventListener("change", () => {
        const next = typeof value === "boolean" ? input.checked : typeof value === "number" ? input.valueAsNumber : input.value;
        if (!Number.isNaN(next)) actions.set(name, next);
      });
      return el("label", dirty.has(name) ? "pfprof-changed" : "", { title: labelOf(name) }, el("span", "", { textContent: labelOf(name) }), input);
    }));
  }

  function paint(next) {
    if (!next) return;
    last = next;
    const entry = next.entries.find(({ name }) => name === next.picked), rows = entry ? next.changes : [];
    title.textContent = entry?.label || (next.entries.length ? "No profile picked" : "No profiles yet");
    sub.textContent = entry ? [entry.turbo ? "turbo" : "normal", entry.user ? "yours" : entry.set ? "saved set" : "came with the pack", entry.isDefault && "default of this model", entry.sub].filter(Boolean).join(" · ") : "Pick one from the list, or set your own values and save them.";
    state.textContent = !entry ? "" : rows.length ? `${rows.length} setting${rows.length > 1 ? "s" : ""} changed by hand, not saved` : "Settings are as this profile has them";
    card.classList.toggle("pfprof-dirty", rows.length > 0);
    revert.hidden = !rows.length;
    save.hidden = !rows.length || entry.set;
    save.title = entry?.user ? `Updates "${entry.label}" for every ${next.family} model` : "Keeps your version under the same name. The one that came with the pack stays.";
    filters.forEach((each) => each.setAttribute("aria-pressed", String(each.textContent === filter)));
    // the lists are rebuilt only when they say something else, so a click or a wheel in progress keeps its element
    const listKey = JSON.stringify([next.entries, next.picked]), changeKey = JSON.stringify(rows), fieldKey = JSON.stringify([next.fields, rows]);
    if (listKey !== listed) { listed = listKey; drawList(next); }
    if (changeKey !== changed) { changed = changeKey; drawChanges(rows); }
    if (fieldKey !== held) { held = fieldKey; drawFields(next.fields, new Set(rows.map(({ name }) => name))); }
  }
  drawChanges([]);
  return { root, paint, summary, say: (text) => { status.textContent = status.title = text; } };
}

// External LLM connections (address, encrypted key, kind, model): one list, opened from the writer nodes, the Director, the chat or the sidebar's API tab.
import { api } from "../../scripts/api.js";

const URL = "/samuraiforge/v2/api-profiles";
const FIELD = "background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:6px;font:12px system-ui,sans-serif;padding:6px 8px;box-sizing:border-box;width:100%";
const BUTTON = "cursor:pointer;font:12px system-ui,sans-serif;padding:5px 11px;border-radius:6px;color:#eef5fa;border:1px solid #65717c;background:#252b31;white-space:nowrap";
export const CHANGED = "samuraiforge-api-profiles";

const element = (tag, css = "", props = {}) => Object.assign(document.createElement(tag), props, css ? { style: css } : {});
const button = (label, title, action, css = "") => {
  const control = element("button", BUTTON + css, { type: "button", textContent: label, title });
  control.addEventListener("click", action);
  return control;
};

async function request(path = "", options) {
  const response = await api.fetchApi(URL + path, options);
  const answer = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(answer.error || "The API profiles could not be reached.");
  return answer;
}
export const fetchProfiles = () => request();
const changed = (data) => { window.dispatchEvent(new CustomEvent(CHANGED, { detail: data })); return data; };

/** Puts a connection that was typed into a workflow into a profile and returns the profile's name. */
export const adopt = async (connection) => changed(await request("/adopt", { method: "POST", body: JSON.stringify(connection) })).saved;

// what a profile's model can look at
const SEES = [["video", "pictures and videos"], ["pictures", "pictures only"], ["text", "text only"]];
/** "video", "pictures" or "text"; Anthropic's models take no video. */
export const sight = (entry) => (entry?.sees === "video" && (entry.type === "anthropic" || /anthropic\.com/.test(entry.url)) ? "pictures" : entry?.sees || "video");
export const sightWords = (entry) => SEES.find(([key]) => key === sight(entry))[1];

const host = (url) => String(url || "").replace(/^https?:\/\//, "").split("/")[0];

/** The list with its form. With `onPick` each profile can also be chosen. */
export function profilesView(onPick) {
  const view = element("div", "display:flex;flex-direction:column;gap:8px;font:12px system-ui,sans-serif;color:var(--input-text,#e7eef5)");
  const list = element("div", "display:flex;flex-direction:column;gap:5px"), form = element("form", "display:none;flex-direction:column;gap:7px;border:1px solid #46545f;border-radius:8px;padding:10px", { autocomplete: "off" });
  const status = element("div", "min-height:15px;color:#9fc7e4;overflow-wrap:anywhere");
  const add = button("+ Add a profile", "", () => edit("", {}), ";align-self:flex-start;background:#2d6da3");
  view.append(element("div", "opacity:.7;line-height:1.45", { textContent: "Connections to outside LLMs, for the Prompt Writer and the chat. Keys are stored encrypted on this server; workflows and pictures only hold the profile's name." }), list, add, form, status);
  let data = { profiles: {} }, editing = null, envKey = false;

  const input = (props = {}) => {
    const field = element("input", FIELD, { type: "text", autocomplete: "off", spellcheck: false, ...props });
    field.addEventListener("keydown", (event) => event.stopPropagation());
    return field;
  };
  const choice = (options) => { const field = element("select", FIELD); field.append(...options.map(([value, label]) => new Option(label, value))); return field; };
  const name = input({ maxLength: 60, placeholder: "e.g. OpenAI" }), url = input({ placeholder: "https://api.openai.com/v1" });
  const key = input({ type: "password", autocomplete: "new-password" }), model = input({ placeholder: "Type it, or load the list" });
  const type = choice([["auto", "detect from the address"], ["chat completions", "OpenAI-compatible (chat completions)"], ["anthropic", "Anthropic (messages)"]]);
  const sampling = choice([["node", "send the node's temperature and so on"], ["provider", "leave it to the model"]]);
  const sees = choice(SEES);
  const models = element("datalist", "", { id: `samuraiforge-api-models-${Math.random().toString(36).slice(2)}` });
  model.setAttribute("list", models.id);
  const guarded = (action) => async () => { try { await action(); } catch (error) { status.textContent = error.message; } };
  const load = button("Load models", "Ask the endpoint for its models, with the key above or the stored one", guarded(async () => {
    status.textContent = "Asking the endpoint…";
    const response = await api.fetchApi("/samuraiforge/api/models", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ url: url.value.trim(), key: key.value.trim(), type: type.value, profile: editing || "", from_env: envKey }) });
    const answer = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(answer.error || `The endpoint returned ${response.status}.`);
    models.replaceChildren(...(answer.models || []).map((entry) => new Option(entry, entry)));
    status.textContent = answer.models?.length ? `It works: ${answer.models.length} models. Click the model field to pick one.` : "The endpoint answered but listed no models; type the name.";
    if (!model.value) model.focus();
  }));
  const fromEnv = button("Key from .env", "Use the address and key in the pack's env file; the key stays on the server", () => {
    if (data.env.url) url.value = data.env.url;
    key.value = "";
    key.placeholder = `from ${data.env.file}`;
    envKey = true;
    status.textContent = "Save to keep it.";
  });
  const row = (label, ...fields) => {
    const line = element("label", "display:flex;flex-direction:column;gap:3px"), box = element("div", "display:flex;gap:5px");
    box.append(...fields);
    line.append(element("span", "opacity:.75", { textContent: label }), box);
    return line;
  };
  const foot = element("div", "display:flex;gap:6px;justify-content:flex-end");
  const save = element("button", BUTTON + ";background:#2d6da3", { type: "submit", textContent: "Save" });
  foot.append(button("Cancel", "", () => close()), save);
  form.append(row("Name", name), row("Address", url), row("API key", key, fromEnv), row("Model", model, load), models, row("Kind", type), row("Sampling", sampling), row("The model can see", sees), foot);

  function close() {
    editing = null;
    envKey = false;
    key.value = "";
    form.style.display = "none";
    add.style.display = "";
    status.textContent = "";
  }
  function edit(profile, entry) {
    editing = profile;
    envKey = false;
    name.value = profile;
    url.value = entry.url || "";
    key.value = "";
    key.placeholder = entry.has_key ? "stored; leave empty to keep it" : "empty for a local server that needs none";
    model.value = entry.model && entry.model !== "auto" ? entry.model : "";
    type.value = entry.type || "auto";
    sampling.value = entry.sampling || "node";
    sees.value = entry.sees || "video";
    models.replaceChildren();
    fromEnv.style.display = data.env?.has_key ? "" : "none";
    form.style.display = "flex";
    add.style.display = "none";
    status.textContent = "";
    (profile ? model : name).focus();
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    guarded(async () => {
      const answer = await request("", { method: "POST", body: JSON.stringify({ name: name.value, rename_from: editing, url: url.value, key: key.value, type: type.value, model: model.value, sampling: sampling.value, sees: sees.value, from_env: envKey }) });
      const fresh = !editing, renamed = editing;
      close();
      status.textContent = `Saved ${answer.saved}.`;
      changed({ ...answer, renamed });
      if (fresh) onPick?.(answer.saved);
    })();
  });

  function paint() {
    const names = Object.keys(data.profiles || {});
    list.replaceChildren(...names.map((profile) => {
      const entry = data.profiles[profile];
      const line = element("div", `display:flex;gap:6px;align-items:center;padding:7px 9px;border-radius:7px;border:1px solid #ffffff1f;background:#ffffff08${onPick ? ";cursor:pointer" : ""}`, { title: onPick ? "Use this profile" : "" });
      const words = element("div", "flex:1;min-width:0");
      words.append(element("div", "font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", { textContent: profile }),
        element("div", "opacity:.65;font-size:11px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap", { textContent: [host(entry.url), entry.model && entry.model !== "auto" ? entry.model : "no model set", `sees ${sightWords(entry)}`, entry.has_key ? "key stored" : "no key"].join(" · ") }));
      const quiet = (action) => (event) => { event.stopPropagation(); action(); };
      line.append(words, button("Edit", "", quiet(() => edit(profile, entry))), button("×", "Delete this profile and its key", quiet(guarded(async () => {
        if (!confirm(`Delete the API profile "${profile}" and its stored key?`)) return;
        changed(await request(`?name=${encodeURIComponent(profile)}`, { method: "DELETE" }));
        if (editing === profile) close();
      })), ";padding:5px 9px"));
      if (onPick) line.addEventListener("click", () => onPick(profile));
      return line;
    }));
    if (!names.length) list.append(element("div", "opacity:.6", { textContent: "No profiles yet." }));
  }
  const update = ({ detail }) => { data = detail; paint(); };
  window.addEventListener(CHANGED, update);
  view.dispose = () => window.removeEventListener(CHANGED, update);
  view.load = guarded(async () => { data = await fetchProfiles(); paint(); });
  return view;
}

/** The same list in a window over the page. */
export function openProfiles(onPick) {
  const back = element("div", "position:fixed;inset:0;z-index:10050;background:#0009;display:flex;align-items:center;justify-content:center");
  const box = element("div", "width:min(480px,94vw);max-height:88vh;overflow:auto;background:var(--comfy-menu-bg,#202020);border:1px solid #46545f;border-radius:10px;padding:14px;box-shadow:0 12px 40px #000a");
  const head = element("div", "display:flex;align-items:center;margin-bottom:10px;font:600 14px system-ui,sans-serif;color:var(--input-text,#e7eef5)");
  const view = profilesView(onPick && ((name) => { close(); onPick(name); }));
  const escape = (event) => { if (event.key === "Escape") { event.stopPropagation(); close(); } };
  function close() {
    view.dispose();
    back.remove();
    window.removeEventListener("keydown", escape, true);
  }
  head.append(element("span", "flex:1", { textContent: "API profiles" }), button("×", "Close", close));
  box.append(head, view);
  back.append(box);
  // a press that starts in a field and ends outside is a text selection, not a click on the backdrop
  back.addEventListener("pointerdown", (event) => { if (event.target === back) close(); });
  window.addEventListener("keydown", escape, true);
  document.body.append(back);
  view.load();
}

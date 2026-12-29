import { api } from "../../scripts/api.js";
import { CHANGED, sightWords } from "./samuraiforge_api_profiles.js";

const FIELD = "background:var(--comfy-input-bg,#1b2026);color:var(--input-text,#e7eef5);border:1px solid #46545f;border-radius:6px;font:12px system-ui,sans-serif;padding:5px 7px;box-sizing:border-box";
const element = (tag, css = "", props = {}) => Object.assign(document.createElement(tag), props, css ? { style: css } : {});

// pack-wide settings: stored with the other Samurai Forge data, so every page and the server read the same
export function settingsView() {
  const view = element("div", "display:flex;flex-direction:column;gap:12px");
  const status = element("div", "min-height:15px;font-size:11px;color:#9fc7e4");
  const row = (title, note, control) => {
    const box = element("label", "display:flex;flex-direction:column;gap:4px");
    box.append(element("span", "font-weight:600", { textContent: title }), control, element("span", "opacity:.65;line-height:1.4;font-size:11px", { textContent: note }));
    return box;
  };
  const shortlist = element("input", FIELD + ";width:90px", { type: "number", min: 1, max: 50, step: 1 });
  const chatModel = element("select", FIELD);
  const tags = element("button", FIELD + ";cursor:pointer;align-self:flex-start", { type: "button", textContent: "Update tag list" });
  const tagState = element("span", "font-size:11px;opacity:.8");
  view.append(
    row("Auto LoRAs: LoRAs offered to the writer", "How many of your LoRAs closest in meaning to the prompt the writer may pick from, plus any whose trigger word the prompt names. More finds more, and costs a little more reading.", shortlist),
    row("New chats: model", "The model a new chat starts on. Unset, a new chat keeps the one picked last.", chatModel),
    row("Anime tags (Danbooru)", "The writer for Anima looks up tags, shows, characters, artists and styles in this list. It is fetched from danbooru.donmai.us on first use; update it for newer tags. Nothing of yours is sent.", tags),
    tagState, status);
  const showTags = (state) => { tagState.textContent = state.tags ? `${state.tags.toLocaleString()} tags, fetched ${new Date(state.updated * 1000).toLocaleDateString()}.` : "Not fetched yet."; };
  tags.addEventListener("click", async (event) => {
    event.preventDefault();
    tags.disabled = true;
    tagState.textContent = "Fetching from Danbooru, a minute or two…";
    try {
      const response = await api.fetchApi("/samuraiforge/v2/tags/update", { method: "POST" });
      const answer = await response.json();
      if (!response.ok) throw new Error(answer.error);
      showTags(answer);
    } catch (error) {
      tagState.textContent = error.message;
    }
    tags.disabled = false;
  });

  const save = async (values) => {
    try {
      const response = await api.fetchApi("/samuraiforge/v2/settings", { method: "POST", body: JSON.stringify(values) });
      if (!response.ok) throw new Error("not saved");
      const saved = await response.json();
      shortlist.value = saved.auto_lora_shortlist;
      status.textContent = "Saved.";
    } catch (error) {
      status.textContent = `Could not save: ${error.message}`;
    }
  };
  shortlist.addEventListener("change", () => save({ auto_lora_shortlist: Number(shortlist.value) || 12 }));
  chatModel.addEventListener("change", () => save({ chat_model: chatModel.value }));

  const fill = (select, options, wanted, unset) => {
    select.replaceChildren(new Option(unset, ""), ...options.map(([value, label]) => new Option(label, value)));
    // a model that is gone stays listed, so the setting is not lost by opening this tab
    if (wanted && !options.some(([value]) => value === wanted)) select.append(new Option(`${wanted} (not found)`, wanted));
    select.value = wanted || "";
  };
  view.load = async () => {
    status.textContent = "";
    try {
      const [settings, models] = await Promise.all(["/samuraiforge/v2/settings", "/samuraiforge/chat/models"].map(async (url) => (await api.fetchApi(url)).json()));
      const apis = Object.entries(models.api || {}).map(([name, entry]) => [`api: ${name}`, `API: ${name} (sees ${sightWords(entry)})`]);
      const local = (models.local || []).map((option) => [option, option.replace(/^\[gguf\]\s*/, "")]);
      shortlist.value = settings.auto_lora_shortlist;
      fill(chatModel, [...local, ...apis], settings.chat_model, "the one picked last");
      showTags(await (await api.fetchApi("/samuraiforge/v2/tags")).json());
    } catch (error) {
      status.textContent = `Restart ComfyUI to use these settings (${error.message}).`;
    }
  };
  window.addEventListener(CHANGED, () => { if (view.isConnected && view.style.display !== "none") view.load(); });
  return view;
}

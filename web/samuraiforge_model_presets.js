import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { parsePresets } from "./samuraiforge_v2_presets.js";

const NODE = "SAMURAI_V2_IMAGE_MODEL";
const PRESET_NODE = "SAMURAI_V2_PRESETS";
const SAMPLING = "SAMURAI_V2_IMAGE_SAMPLING_SETTINGS";
const H3_NODE = "SAMURAI_V2_H3_MODEL";
const H3_SAMPLING = "SAMURAI_V2_H3_SAMPLING_SETTINGS";
const H3_UPSCALE = "SAMURAI_V2_H3_UPSCALE_SETTINGS";
const SPEEDUP = "SAMURAI_V2_H3_SPEEDUP";
const PERFORMANCE = "SAMURAI_V2_PERFORMANCE";
const TAG = /\[[a-z]+\]\s+/gi;

// marks the profiles this model starts with in the menu, with turbo off and on
const defaultName = (turbo, edit) => `this model's ${turbo ? "turbo " : ""}default${edit ? " for edits" : ""}`;

/** Sent when a video model's profile menu may show something else. */
export const PROFILES_SHOWN = "samuraiforge-profiles-shown";

// A model only brings its sampling values: size, format, upscalers and prompts stay the user's.
const FIELDS = new Map([
  [NODE, ["turbo_lora", "turbo_strength"]],
  [SAMPLING, ["steps", "cfg", "sampler_name", "scheduler", "refine_steps", "refine_denoise", "refine_cfg", "refine_sampler", "refine_scheduler"]],
  [H3_SAMPLING, ["steps", "cfg", "sampler_name", "scheduler", "shift_video", "shift_audio", "refine_steps", "refine_cfg", "refine_sampler", "refine_scheduler", "start_sigma"]],
  [H3_UPSCALE, ["audio_from"]],
  [SPEEDUP, ["sol_attention", "sol_when", "sol_tau", "sol_start_percent", "sol_end_percent", "sol_extra_tokens", "attention_backend"]],
  [PERFORMANCE, ["sparse_attention", "keep_percent", "vsa_start", "vsa_end"]],
]);
// a video profile holds the whole way a model is run: these too
const VIDEO = [H3_SAMPLING, H3_UPSCALE, SPEEDUP, PERFORMANCE];

const CSS = `
.pfmp-tools{display:flex;flex-wrap:wrap;gap:4px;align-items:center;flex:1 1 auto}
.pfmp-tools[hidden]{display:none}
.pfmp-use{cursor:pointer;padding:3px 6px;border-radius:4px;border:1px solid #4b6b84;background:#23384a;color:#cfe8fb;font:11px system-ui,sans-serif;white-space:nowrap}

.pfmp-switch[aria-pressed="true"]{background:#2f7d4f;border-color:#59c386;color:#fff}
.pfmp-status{flex:0 0 100%;font:11px/1.25 system-ui,sans-serif;color:#9fc7e4;white-space:normal;overflow-wrap:anywhere}
.pfmp-status[hidden],.pfmp-newer[hidden]{display:none}
.pfmp-newer{border-color:#c78a3a!important;color:#ffd9a0!important}
`;

const typeOf = (node) => node.comfyClass || node.type;
// auto-apply is per workflow: on for H3 models until you untick it, off for image models until you tick it
const autoOn = (node) => node?.properties?.samuraiforgeProfileAuto ?? typeOf(node) === H3_NODE;
const widget = (node, name) => node.widgets?.find((entry) => entry.name === name);
const tagless = (value) => String(value || "").replace(TAG, "").trim();
const pathOf = (value) => tagless(value).replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
const baseOf = (value) => tagless(value).split("/").pop() || tagless(value);
const turboOn = (node) => widget(node, "turbo")?.value === true;
const editOn = (node) => widget(node, "edit_model")?.value === true;
const connected = (node, name) => node.inputs?.some((input) => (input.name === name || input.widget?.name === name) && input.link != null);

function element(tag, props = {}) {
  return Object.assign(document.createElement(tag), props);
}
function style() {
  if (document.getElementById("pfmp-css")) return;
  document.head.append(element("style", { id: "pfmp-css", textContent: CSS }));
}

// A snapshot names its checkpoint in the captured IMAGE_MODEL widgets, which
// is the shape capturePreset writes. settings.models is the pipe's field name,
// so hand-written stores that use it are read too.
function modelOf(preset) {
  const listed = preset.settings?.models?.model;
  if (typeof listed === "string" && listed.trim()) return listed;
  const saved = preset.nodes.find((entry) => entry.type === NODE)?.widgets?.model;
  return typeof saved === "string" ? saved : "";
}

// Match on the normalized file path suffix: the store may keep a full path
// while the widget keeps the folder-relative one, or the reverse.
function sameModel(saved, current) {
  const a = pathOf(saved);
  const b = pathOf(current);
  if (!a || !b) return false;
  return a === b || b.endsWith(`/${a}`) || a.endsWith(`/${b}`);
}

function matchesFor(store, current) {
  let data;
  try { data = parsePresets(store); }
  catch { return []; }
  // a set saved with turbo on switches it on
  const side = (preset) => preset.nodes.find((entry) => entry.type === NODE)?.widgets?.turbo === true;
  return Object.entries(data.presets).filter(([, preset]) => sameModel(modelOf(preset), current)).map(([name, preset]) => [name, { ...preset, turbo: side(preset) }]);
}

// Prefer the capture role so two encodes or two sampling nodes stay apart;
// fall back to the only node of that type, and skip ambiguous ones.
function targetOf(nodes, saved) {
  // a Director holds these settings on its own panel
  const typed = nodes.flatMap((entry) => [entry, ...(entry.samuraiforgeSettings || [])]).filter((entry) => entry && typeOf(entry) === saved.type);
  if (saved.role) {
    const roled = typed.filter((entry) => entry.properties?.samuraiforge_role === saved.role);
    if (roled.length === 1) return roled[0];
  }
  return typed.length === 1 ? typed[0] : null;
}

function applySettings(node, name, preset) {
  const graph = node.graph;
  const nodes = graph?._nodes || [];
  let written = 0;
  graph?.beforeChange?.();
  try {
    const turbo = widget(node, "turbo");
    if (turbo && !connected(node, "turbo") && turbo.value !== preset.turbo) {
      turbo.value = preset.turbo;
      turbo.callback?.(turbo.value);
    }
    for (const [type, fields] of FIELDS) {
      const saved = preset.nodes.find((entry) => entry.type === type);
      if (!saved || (type === NODE && !turboOn(node))) continue;
      const target = type === NODE ? node : targetOf(nodes, saved);
      if (!target) continue;
      for (const field of fields) {
        if (!saved.widgets || !Object.hasOwn(saved.widgets, field)) continue;
        const value = saved.widgets[field];
        if (connected(target, field)) continue;
        const control = target.widgets?.find((entry) => entry.name === field && entry.options?.serialize !== false);
        if (!control) continue;
        // a turbo LoRA whose file is gone is still written: the run then says so, in place of using the one of another model
        if (field !== "turbo_lora" && control.type === "combo" && Array.isArray(control.options?.values) && !control.options.values.includes(value)) continue;
        control.value = value;
        control.callback?.(value);
        written++;
      }
    }
    const second = preset.secondPass, sampling = preset.nodes[0];
    if (second !== undefined) {
      const target = targetOf(nodes, sampling), upscale = targetOf(nodes, { type: H3_UPSCALE }), enabled = upscale && widget(upscale, "enabled");
      if (target?.secondPass) target.secondPass(second);
      else if (enabled && !connected(upscale, "enabled")) { enabled.value = second; enabled.callback?.(second); }
    }
  } finally { graph?.afterChange?.(); }

  node.setDirtyCanvas?.(true, true);
  graph?.setDirtyCanvas?.(true, true);
  const status = node.samuraiforgeModelPresets?.status;
  if (status) {
    status.hidden = false;
    status.textContent = written
      ? `applied "${name}" to ${baseOf(widget(node, node.samuraiforgeModelPresets.field)?.value)}`
      : `no replaceable settings in "${name}"`;
    status.title = preset.source || status.textContent;
    node.samuraiforgeModelPresets.shownFor = widget(node, node.samuraiforgeModelPresets.field)?.value;
  }
}

// Creator-recommended or saved sampler settings, as a preset the apply code already understands.
function profileEntry(profile, current, type = SAMPLING, isDefault = false) {
  if (!profile) return null;
  // a saved profile arrives either as {settings: {...}} or with its sampler fields on the object itself
  const widgets = profile.settings || profile;
  const strength = profile.turbo && widgets.turbo_strength != null ? ` · LoRA strength ${widgets.turbo_strength}` : "";
  const label = (profile.label || profile.name || "profile") + strength;
  const name = (profile.turbo ? "turbo: " : "") + (profile.user ? `yours: ${label}` : label) + (isDefault ? ` · ${defaultName(profile.turbo, profile.edit)}` : "");
  return [name, { turbo: Boolean(profile.turbo), profile: { name: profile.name || "", label: profile.label || profile.name || "profile", user: Boolean(profile.user), isDefault }, settings: { models: { model: current } }, source: profile.source, secondPass: widgets.second_pass ?? profile.second_pass, nodes: [...(type === H3_SAMPLING ? VIDEO : [type]).map((each) => ({ type: each, widgets })), ...(profile.turbo ? [{ type: NODE, widgets }] : [])] }];
}

async function fetchProfile(node, current) {
  const controls = node.samuraiforgeModelPresets;
  controls.fetching = current;
  let profile = null;
  try {
    const response = await api.fetchApi(`/samuraiforge/v2/model-profile?model=${encodeURIComponent(current)}`);
    if (response.ok) {
      const data = await response.json();
      profile = data.profile;
      controls.profiles = data.profiles || [];
      controls.shipped = data.shipped;
      controls.turbo = data.turbo;
      controls.edit_profile = data.edit_profile;
      controls.turboBuiltIn = data.turbo_built_in;
      controls.newer = data.newer;
      controls.family = data.family;
    }
  } catch { /* no profile service: the saved-settings path still works */ }
  controls.fetching = null;
  controls.profileFor = current;
  controls.profile = profile;
  refresh(node);
}

// every profile of the family: the normal ones, then the turbo ones, each side with the model's default first
function profileList(node, current) {
  const { profile, edit_profile, profiles, shipped, sampling, turbo } = node.samuraiforgeModelPresets;
  const side = (own, on) => {
    const edit = editOn(node), first = (edit && own.edit_profile) || own.profile, others = [...(own.profiles || []), ...(own.shipped || [])].filter((item) => item.name !== first?.name || item.user !== first.user);
    return [...(first ? [first] : []), ...others].map((item) => profileEntry({ ...item, turbo: on, edit }, current, sampling, item === first));
  };
  return [...side({ profile, edit_profile, profiles, shipped }, false), ...(turbo && widget(node, "turbo") ? side(turbo, true) : [])];
}

// the values a profile of this side holds, as they stand in the workflow now
function currentSettings(node, turbo) {
  const { sampling } = node.samuraiforgeModelPresets;
  const target = targetOf(node.graph?._nodes || [], { type: sampling });
  if (!target) return null;
  const read = (holder, type) => FIELDS.get(type).map((name) => [name, widget(holder, name)?.value]);
  const rest = sampling === H3_SAMPLING ? VIDEO.slice(1).flatMap((type) => { const holder = targetOf(node.graph._nodes, { type }); return holder ? read(holder, type) : []; }) : [];
  const upscale = sampling === H3_SAMPLING && targetOf(node.graph._nodes, { type: H3_UPSCALE });
  return Object.fromEntries([...read(target, sampling), ...rest, ["second_pass", upscale ? widget(upscale, "enabled")?.value : null], ...(turbo ? read(node, NODE) : [])].filter(([, value]) => value != null));
}

/** The fields that no longer stand as this profile, or the one in the menu, has them. */
export function changedFrom(node, picked = node.samuraiforgeModelPresets?.matches.find(([name]) => name === node.samuraiforgeModelPresets.pick.value)?.[1]) {
  const now = picked && currentSettings(node, turboOn(node)), saved = picked?.nodes[0].widgets;
  if (picked && picked.turbo !== turboOn(node)) return ["turbo"];
  return now ? Object.keys(now).filter((name) => saved[name] != null && saved[name] !== now[name] && !(name.startsWith("sol_") && name !== "sol_attention" && !now.sol_attention)
    && !(["keep_percent", "vsa_start", "vsa_end"].includes(name) && !now.sparse_attention)) : [];
}

// Turbo or Edit was switched by hand: this model's default for that.
function switchSide(node) {
  const controls = node.samuraiforgeModelPresets, on = turboOn(node);
  const next = profileList(node, widget(node, controls.field).value).find(([, preset]) => preset.turbo === on && preset.profile.isDefault);
  controls.pick.value = next?.[0] || "";
  if (next) applySettings(node, ...next);
  else say(node, on ? "turbo on, but no turbo profile for this model yet: pick a turbo LoRA, set the values, then press Save as…" : "turbo off, no default for this model: the values stay");
  refresh(node);
}

function say(node, text) {
  const controls = node.samuraiforgeModelPresets, { status } = controls;
  controls.shownFor = widget(node, controls.field)?.value;
  status.hidden = false;
  status.textContent = status.title = text;
}

// what can be done with the profile the menu shows
const chosen = (controls) => controls.matches.find(([name]) => name === controls.pick.value)?.[1].profile;
function showButtons(controls) {
  const entry = chosen(controls), turbo = controls.matches.find(([name]) => name === controls.pick.value)?.[1].turbo;
  controls.forget.hidden = !entry?.user;
  controls.saveHere.disabled = !entry;
  controls.saveHere.title = !entry ? "No profile in the menu to update: use Save as…" : entry.user
    ? `Update "${entry.name}" with the settings as they are now, for every ${controls.family} model`
    : `Keep the settings as they are now as your own "${entry.label}". The one that came with the pack stays in the menu.`;
  // always in view, so it is found: greyed while the menu shows the default already
  controls.makeDefault.hidden = !entry;
  controls.makeDefault.disabled = Boolean(entry?.isDefault);
  controls.makeDefault.textContent = `${entry?.isDefault ? "This" : "Make this"}${defaultName(turbo, controls.edit).slice(4)}${entry?.isDefault ? " ✓" : ""}`;
}

function refresh(node) {
  const controls = node.samuraiforgeModelPresets;
  if (!controls) return;
  // saved sets in a Saved Prompts & Settings node name image checkpoints only
  const presetsNode = controls.field === "model" ? node.graph?._nodes?.find((entry) => typeOf(entry) === PRESET_NODE) : null;
  const current = widget(node, controls.field)?.value || "";
  const entry = presetsNode && widget(presetsNode, "presets");
  // typing in the presets JSON is a plain textarea edit, hook its callback once
  if (entry && !entry.samuraiforgeModelPresetsBound) {
    entry.samuraiforgeModelPresetsBound = true;
    const callback = entry.callback;
    entry.callback = function () {
      const result = callback?.apply(this, arguments);
      refresh(node);
      return result;
    };
  }
  const store = entry?.value;
  const real = current && !current.startsWith("(") && !current.startsWith("<");
  if (real && controls.profileFor !== current && controls.fetching !== current) fetchProfile(node, current);
  const known = real && controls.profileFor === current, turbo = widget(node, "turbo");
  // a model picked by hand takes its profile once it is known; loading a workflow never does
  if (controls.autoPending && known) {
    const how = controls.autoPending;
    controls.autoPending = false;
    // the same names are in every model's menu: what the last one had picked says nothing about this one
    controls.pick.value = "";
    // turbo stays as it is, unless this model has it built in or has no turbo LoRA to put on
    const was = turboOn(node), on = was && !controls.turboBuiltIn && Boolean(controls.turbo?.profile);
    if (was !== on) turbo.value = on;
    const first = profileList(node, current).find(([, preset]) => preset.turbo === on && preset.profile.isDefault);
    if (first && (was || (how === "model" && autoOn(node)))) applySettings(node, ...first);
  }
  // the default comes first: it is what the menu shows and what a newly picked model gets
  const matches = [...(known ? profileList(node, current) : []), ...(store && real ? matchesFor(store, current) : [])];
  controls.matches = matches;
  controls.tools.hidden = !real;
  for (const paint of controls.switches) paint();
  controls.edit = editOn(node);
  const names = matches.map(([key]) => key);
  const options = controls.pick.options || (controls.pick.options = {});
  const listed = options.values || [];
  const changed = names.join("\0") !== listed.join("\0");
  if (changed) options.values = names;
  if (known && controls.showNext) {
    controls.pick.value = matches.find(([, preset]) => preset.turbo === turboOn(node) && preset.profile?.user && preset.profile.name === controls.showNext)?.[0] || controls.pick.value;
    controls.showNext = null;
  }
  // the one whose values stand in the workflow, else this model's default; settings that match none of a model without a default show none
  const on = turboOn(node), side = matches.filter(([, preset]) => preset.turbo === on);
  if (!side.some(([name]) => name === controls.pick.value)) {
    // the one the workflow stands closest to: a value or two changed by hand still leaves it that profile
    const near = currentSettings(node, on) ? side.filter(([, preset]) => preset.profile).map((found) => [changedFrom(node, found[1]).length, found]).sort((a, b) => a[0] - b[0])[0] : null;
    const standing = near?.[0] < 3 && near[1];
    controls.pick.value = (standing || side.find(([, preset]) => preset.profile?.isDefault || !preset.profile))?.[0] || "";
  }
  const newer = known && controls.newer;
  controls.upgrade.hidden = !newer;
  if (newer) {
    controls.upgrade.textContent = `${newer.missing ? "This file is gone. Use" : "Newer version here: use"} ${baseOf(newer.value)}`;
    controls.upgrade.title = "Switches to this version and brings its sampling settings. Profiles you saved for the old version come along.";
  }
  controls.use.hidden = matches.length === 0;
  showButtons(controls);
  controls.showPick?.(real && names.length > 0);
  if (controls.sampling === H3_SAMPLING) window.dispatchEvent(new CustomEvent(PROFILES_SHOWN));
  if (changed) node.setDirtyCanvas?.(true, true);
  // keep a fresh confirmation visible; otherwise say whether this checkpoint has a profile at all
  if (controls.field === "model") { if (!matches.length && controls.shownFor !== current) controls.status.hidden = true; return; }
  if (controls.shownFor === current || !real || controls.profileFor !== current) return;
  controls.shownFor = current;
  controls.status.hidden = false;
  controls.status.textContent = controls.pick.value || (matches.length ? "no default for this model yet: pick a profile, then press Make this model's default" : "no profile for this family: set Sampling Settings, then press Save as…");
}

// Widget callbacks refresh directly; a redraw also catches node adds/removes,
// so the cheap signature compare keeps the last resort in sync.
function refreshIfChanged(node) {
  const controls = node.samuraiforgeModelPresets;
  if (!controls) return;
  const presetsNode = node.graph?._nodes?.find((entry) => typeOf(entry) === PRESET_NODE);
  const store = presetsNode ? widget(presetsNode, "presets")?.value : null;
  const model = widget(node, controls.field)?.value;
  const last = controls.signature, switched = controls.switches.map((paint) => paint()).join();
  if (last && last.node === presetsNode && last.store === store && last.model === model && last.switched === switched) return;
  controls.signature = { node: presetsNode, store, model, switched };
  refresh(node);
}

function unbind(node) {
  node.graph?.samuraiforgeModelPresetWatchers?.delete(node);
}

// Node add/remove is the only reliable signal for the presets node appearing
// or leaving, including when the model node itself is off screen.
function watchGraph(node) {
  const graph = node.graph;
  if (!graph) return;
  graph.samuraiforgeModelPresetWatchers ||= new Set();
  graph.samuraiforgeModelPresetWatchers.add(node);
  if (graph.samuraiforgeModelPresetHooked) return;
  graph.samuraiforgeModelPresetHooked = true;
  for (const key of ["onNodeAdded", "onNodeRemoved"]) {
    const callback = graph[key];
    graph[key] = function () {
      const result = callback?.apply(this, arguments);
      for (const watcher of this.samuraiforgeModelPresetWatchers) if (watcher.graph) refresh(watcher);
      return result;
    };
  }
}

// `row` holds the buttons; `field` names the checkpoint widget and `sampling` the node type the values go to
function bind(node, row, field = "model", sampling = SAMPLING) {
  if (node.samuraiforgeModelPresets || !row) return;
  style();

  const tools = element("span", { className: "pfmp-tools" });
  const use = element("button", { type: "button", textContent: "Apply", title: "Write this model's sampler settings (profile or saved set) into this workflow" });
  use.className = "pfmp-use";
  // a normal ComfyUI combo at the bottom of the node, not a select inside the picker row
  const pick = node.addWidget("combo", "profile", "", (value) => {
    const found = node.samuraiforgeModelPresets?.matches.find(([name]) => name === value);
    if (found) applySettings(node, ...found);
    showButtons(node.samuraiforgeModelPresets);
  }, { values: [] });
  pick.serialize = false;
  if (!pick.pfSize) pick.pfSize = pick.computeSize;
  let pickShown = true;
  const showPick = (shown) => {
    const next = Boolean(shown);
    if (pickShown === next) return;
    pickShown = next;
    pick.hidden = !next;
    pick.computeSize = next ? pick.pfSize : () => [0, -4];
    const size = node.computeSize?.();
    if (size && next && (node.size?.[1] || 0) < size[1]) node.setSize?.([node.size[0], size[1]]);
    node.setDirtyCanvas?.(true, true);
  };
  showPick(false);
  const auto = element("label", { title: "Apply the model's sampler settings as soon as you pick it. Prompts, LoRAs and every other setting stay as they are." });
  const autoBox = element("input", { type: "checkbox", checked: autoOn(node) });
  auto.className = "pfmp-use";
  auto.append(autoBox, " auto");
  const save = element("button", { type: "button", textContent: "Save as…", title: "Keep the settings as they are now as a profile every model of this family can use" });
  save.className = "pfmp-use";
  const makeDefault = element("button", { type: "button", textContent: "Make this model's default", title: "This model starts with the profile shown in the menu whenever it is picked. Other models keep theirs." });
  makeDefault.className = "pfmp-use";
  makeDefault.hidden = true;
  // the node's own switches, as buttons beside the profile they go with
  const switches = [
    ["turbo", "Turbo", "On: the turbo LoRA with this model's turbo default. Off: this model's normal default. Picking a profile switches it too."],
    ["edit_model", "Edit", "On for changing a picture or drawing the same character again, off for a new picture from words"],
  ].filter(([name]) => widget(node, name)).map(([name, label, title]) => {
    const own = widget(node, name), button = element("button", { type: "button", title });
    button.className = "pfmp-use pfmp-switch";
    own.hidden = true;
    own.computeSize = () => [0, -4];
    button.addEventListener("click", () => {
      node.graph?.beforeChange?.();
      own.value = !own.value;
      own.callback?.(own.value, app.canvas, node);
      const { profile, edit_profile, turbo } = controls();
      // an edit has settings of its own on some models
      if (name === "edit_model" && (turboOn(node) ? turbo : { profile, edit_profile })?.edit_profile?.name !== (turboOn(node) ? turbo : { profile })?.profile?.name) switchSide(node);
      node.graph?.afterChange?.();
      refresh(node);
    });
    tools.append(button);
    return () => {
      button.disabled = connected(node, name);
      button.textContent = `${label}: ${own.value ? "on" : "off"}`;
      button.setAttribute("aria-pressed", String(own.value === true));
      return own.value === true;
    };
  });
  const forget = element("button", { type: "button", textContent: "Delete", title: "Delete this profile of yours, for every model of the family" });
  forget.className = "pfmp-use";
  forget.hidden = true;
  const saveHere = element("button", { type: "button", textContent: "Save" });
  saveHere.className = "pfmp-use";
  const upgrade = element("button", { type: "button", hidden: true });
  upgrade.className = "pfmp-use pfmp-newer";
  tools.append(use, auto, saveHere, save, makeDefault, forget);
  const status = element("div", { className: "pfmp-status", hidden: true });

  // the row's own 48px leaves room for the confirmation line
  row.style.flexWrap = "wrap";
  row.style.rowGap = "2px";
  row.append(tools, upgrade, status);

  node.samuraiforgeModelPresets = { field, sampling, tools, use, pick, saveHere, upgrade, makeDefault, forget, status, showPick, switches, matches: [], profiles: [], shipped: null, turbo: null, turboBuiltIn: false, signature: null, profile: null, profileFor: null, fetching: null, autoPending: false };

  use.addEventListener("click", () => {
    const found = node.samuraiforgeModelPresets.matches.find(([name]) => name === pick.value) || node.samuraiforgeModelPresets.matches[0];
    if (found) applySettings(node, ...found);
  });
  autoBox.addEventListener("change", () => {
    node.properties ||= {};
    node.properties.samuraiforgeProfileAuto = autoBox.checked;
    node.graph?.setDirtyCanvas?.(true, true);
  });
  const report = (text) => say(node, text);
  save.addEventListener("click", async () => {
    const current = widget(node, field)?.value || "";
    const turbo = turboOn(node), settings = currentSettings(node, turbo);
    if (!settings) return report("no single Image Sampling Settings node in this workflow to read");
    const name = window.prompt(turbo ? "Turbo profile name" : "Profile name", turbo ? "turbo" : "profile");
    if (!name) return;
    if (controls().matches.some(([, preset]) => preset.turbo === turbo && preset.profile?.user && preset.profile.name === name) && !window.confirm(`Replace your profile "${name}"?`)) return;
    const response = await api.fetchApi("/samuraiforge/v2/model-profile", { method: "POST", body: JSON.stringify({ model: current, name, settings, turbo }) });
    if (!response.ok) return report("could not save the profile");
    controls().profileFor = null;
    controls().showNext = name;
    refresh(node);
    report(`saved ${turbo ? "turbo profile " : ""}"${name}" for every ${controls().family} model`);
  });
  saveHere.addEventListener("click", async () => {
    const current = widget(node, field)?.value || "", entry = chosen(controls()), turbo = turboOn(node), settings = currentSettings(node, turbo);
    if (!entry) return;
    if (!settings) return report("no single sampling settings node in this workflow to read");
    const name = entry.user ? entry.name : entry.label;
    // the default stays what it was, unless it is the one being updated
    const response = await api.fetchApi("/samuraiforge/v2/model-profile", { method: "POST", body: JSON.stringify({ model: current, name, settings, turbo, pin: entry.isDefault, edit: editOn(node) }) });
    if (!response.ok) return report("could not save the profile");
    controls().profileFor = null;
    controls().showNext = name;
    refresh(node);
    report(`${entry.user ? "updated" : "saved as your own"} "${name}" for every ${controls().family} model`);
  });
  upgrade.addEventListener("click", () => {
    const target = widget(node, field), next = controls().newer?.value;
    if (!next) return;
    node.graph?.beforeChange?.();
    target.value = next;
    // its settings come along: the profile of the new version, or the one carried over
    controls().autoPending = "model";
    target.callback?.(next);
    node.graph?.afterChange?.();
    refresh(node);
  });
  makeDefault.addEventListener("click", async () => {
    const current = widget(node, field)?.value || "", shown = pick.value, entry = chosen(controls());
    if (!entry) return;
    const response = await api.fetchApi("/samuraiforge/v2/model-profile/default", { method: "POST", body: JSON.stringify({ model: current, name: entry.name, user: entry.user, turbo: turboOn(node), edit: editOn(node) }) });
    if (!response.ok) return report("could not set the default profile");
    // the menu goes to the new default
    pick.value = "";
    controls().profileFor = null;
    refresh(node);
    report(`"${shown.replace(/^(turbo: )?(yours: )?/, "")}" is now ${defaultName(turboOn(node), editOn(node))}: ${baseOf(current)}`);
  });
  forget.addEventListener("click", async () => {
    const current = widget(node, field)?.value || "";
    const entry = chosen(controls()), name = entry?.user ? entry.name : "";
    if (!name) return report("select one of your saved profiles first");
    if (!window.confirm(`Delete "${name}" for every ${controls().family} model?`)) return;
    await api.fetchApi(`/samuraiforge/v2/model-profile?model=${encodeURIComponent(current)}&name=${encodeURIComponent(name)}${turboOn(node) ? "&turbo=1" : ""}`, { method: "DELETE" });
    controls().profileFor = null;
    refresh(node);
    report(`deleted "${name}"`);
  });
  const controls = () => node.samuraiforgeModelPresets;
  // the model select lives in this row and bubbles its change: only a hand pick auto-applies
  row.addEventListener("change", (event) => {
    if (event.target?.tagName === "SELECT" && event.target !== pick) controls().autoPending = "model";
    refresh(node);
  });

  // programmatic model writes (family filter, configure) do not touch the DOM
  const model = widget(node, field);
  const callback = model.callback;
  model.callback = function () {
    const result = callback?.apply(this, arguments);
    refresh(node);
    return result;
  };

  // Only a hand passes the canvas along: an opened work or preset writes its own sampling values and must keep them
  const turbo = widget(node, "turbo");
  if (turbo) {
    const switched = turbo.callback;
    turbo.callback = function (value, canvas) {
      const result = switched?.apply(this, arguments);
      if (canvas && controls().profileFor === model.value) switchSide(node);
      else refresh(node);
      return result;
    };
    // another family brings another model, and the turbo LoRA of the last one does not fit it
    const family = widget(node, "family"), changed = family.callback;
    family.callback = function (value, canvas) {
      const before = model.value, result = changed?.apply(this, arguments);
      if (canvas && model.value !== before) { controls().autoPending = "family"; refresh(node); }
      return result;
    };
  }

  const configure = node.onConfigure;
  node.onConfigure = function () {
    const result = configure?.apply(this, arguments);
    requestAnimationFrame(() => { autoBox.checked = autoOn(node); refresh(node); });
    return result;
  };
  watchGraph(node);
  refresh(node);
}

// The H3 model node is a plain combo, so its buttons get a row of their own; picking a checkpoint by hand applies its profile.
app.registerExtension({
  name: "Samurai Forge.V2H3ModelProfiles",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== H3_NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      const node = this;
      const control = widget(node, "model_name");
      if (!control || node.samuraiforgeModelPresets) return result;
      const row = element("div");
      row.style.cssText = "display:flex;gap:4px;width:100%;overflow:hidden";
      row.addEventListener("pointerdown", (event) => event.stopPropagation());
      node.addDOMWidget("model_profiles", "samuraiforge_v2", row, { serialize: false, getMinHeight: () => 76 });
      bind(node, row, "model_name", H3_SAMPLING);
      const callback = control.callback;
      control.callback = function () {
        node.samuraiforgeModelPresets.autoPending = "model";
        const value = callback?.apply(this, arguments);
        refresh(node);
        return value;
      };
      const configure = node.onConfigure;
      node.onConfigure = function () {
        const configured = configure?.apply(this, arguments);
        requestAnimationFrame(() => refresh(node));
        return configured;
      };
      return result;
    };
    const draw = nodeType.prototype.onDrawForeground;
    nodeType.prototype.onDrawForeground = function () {
      refreshIfChanged(this);
      return draw?.apply(this, arguments);
    };
    const removed = nodeType.prototype.onRemoved;
    nodeType.prototype.onRemoved = function () {
      unbind(this);
      return removed?.apply(this, arguments);
    };
  },
});

app.registerExtension({
  name: "Samurai Forge.V2ImageModelPresets",
  beforeRegisterNodeDef(nodeType, nodeData) {
    if (nodeData.name !== NODE) return;
    const created = nodeType.prototype.onNodeCreated;
    nodeType.prototype.onNodeCreated = function () {
      const result = created?.apply(this, arguments);
      const node = this;
      // the picker row comes from the model UI, which may not have run yet
      let tries = 0;
      const attach = () => {
        bind(node, widget(node, "model_picker")?.element);
        if (!node.samuraiforgeModelPresets && ++tries < 40) requestAnimationFrame(attach);
      };
      attach();
      return result;
    };
    // off-screen nodes never draw, so the draw hook is only a late fallback
    const draw = nodeType.prototype.onDrawForeground;
    nodeType.prototype.onDrawForeground = function () {
      bind(this, widget(this, "model_picker")?.element);
      refreshIfChanged(this);
      return draw?.apply(this, arguments);
    };
    const removed = nodeType.prototype.onRemoved;
    nodeType.prototype.onRemoved = function () {
      unbind(this);
      return removed?.apply(this, arguments);
    };
  },
});

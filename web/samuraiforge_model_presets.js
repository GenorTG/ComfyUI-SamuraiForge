import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import { parsePresets } from "./samuraiforge_v2_presets.js";
import { profilePanel } from "./samuraiforge_profile_panel.js";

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

// the widget a setting of a profile stands on
function controlOf(node, name) {
  const { sampling } = node.samuraiforgeModelPresets, nodes = node.graph?._nodes || [];
  if (name === "second_pass") { const holder = targetOf(nodes, { type: H3_UPSCALE }); return { holder, field: "enabled", control: holder && widget(holder, "enabled") }; }
  const type = [...(sampling === H3_SAMPLING ? VIDEO : [sampling]), NODE].find((each) => FIELDS.get(each).includes(name));
  const holder = type === NODE ? node : targetOf(nodes, { type });
  return { holder, field: name, control: holder && widget(holder, name) };
}

function setField(node, name, value) {
  const { holder, field, control } = controlOf(node, name);
  if (!control || connected(holder, field)) return;
  node.graph?.beforeChange?.();
  const sampling = name === "second_pass" && targetOf(node.graph._nodes, { type: H3_SAMPLING });
  if (sampling?.secondPass) sampling.secondPass(value);
  else { control.value = value; control.callback?.(value); }
  node.graph?.afterChange?.();
  node.graph?.setDirtyCanvas?.(true, true);
  paintPanel(node);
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
  if (preset.profile) remember(node, preset);
  const { field } = node.samuraiforgeModelPresets;
  say(node, written ? `Applied to ${baseOf(widget(node, field)?.value)}` : "This profile found no settings to write in this workflow");
}

// the workflow keeps which profile it was given, so it can say later what was changed by hand
function remember(node, { turbo, profile: { name, user } }) {
  node.properties ||= {};
  node.properties.samuraiforgeProfile = { name, user, turbo };
}
const isProfile = (preset, wanted) => Boolean(wanted && preset.profile) && preset.turbo === wanted.turbo && preset.profile.name === wanted.name && preset.profile.user === wanted.user;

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
      controls.parts = data.parts || {};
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

/** The choice of one part of a profile (sampler, steps or speed-up) that stands in the workflow now, or "". */
export function partOf(node, choices) {
  const now = currentSettings(node, false) || {};
  return Object.keys(choices).find((name) => Object.entries(choices[name].settings).every(([field, value]) => now[field] === value)) || "";
}

/** Writes one such choice; the rest of the profile stays. */
export function setPart(node, settings) {
  for (const [name, value] of Object.entries(settings)) setField(node, name, value);
}

// Turbo or Edit was switched by hand: this model's default for that.
function switchSide(node) {
  const controls = node.samuraiforgeModelPresets, on = turboOn(node);
  const next = profileList(node, widget(node, controls.field).value).find(([, preset]) => preset.turbo === on && preset.profile.isDefault);
  controls.pick.value = next?.[0] || "";
  if (next) applySettings(node, ...next);
  else say(node, on ? "Turbo is on, but this model has no turbo profile yet: pick a turbo LoRA under Edit values, set the rest, then press Save as…" : "Turbo is off. This model has no default, so the values stay.");
  refresh(node);
}

function say(node, text) {
  node.samuraiforgeModelPresets.panel.say(text);
}

// what can be done with the profile the menu shows
const picked = (controls) => controls.matches.find(([name]) => name === controls.pick.value)?.[1];
function showButtons(controls) {
  const preset = picked(controls), entry = preset?.profile;
  controls.makeDefault.hidden = !entry;
  controls.makeDefault.disabled = Boolean(entry?.isDefault);
  controls.makeDefault.textContent = `${entry?.isDefault ? "This" : "Make this"}${defaultName(preset?.turbo, controls.edit).slice(4)}${entry?.isDefault ? " ✓" : ""}`;
}

function paintPanel(node) {
  const controls = node.samuraiforgeModelPresets;
  if (!controls || !node.graph) return;
  const preset = picked(controls), saved = preset?.nodes[0].widgets, now = currentSettings(node, turboOn(node)) || {};
  controls.panel.paint({
    family: controls.family || "", picked: controls.pick.value, entries: controls.entries,
    changes: changedFrom(node).map((name) => (name === "turbo" ? { name, was: preset.turbo, now: turboOn(node) } : { name, was: saved[name], now: now[name] })),
    fields: Object.entries(now).map(([name, value]) => {
      const { holder, field, control } = controlOf(node, name), listed = control?.type === "combo" && control.options?.values;
      return { name, value, options: Array.isArray(listed) ? listed : null, fixed: !control || connected(holder, field) };
    }),
  });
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
  controls.entries = matches.map(([name, preset]) => {
    const { profile } = preset, settings = preset.nodes[0]?.widgets || {}, label = profile?.label || name;
    return { name, label, sub: controls.panel.summary(settings, label), turbo: preset.turbo, user: Boolean(profile?.user), isDefault: Boolean(profile?.isDefault), set: !profile, source: preset.source };
  });
  for (const paint of controls.switches) paint();
  controls.edit = editOn(node);
  const names = matches.map(([key]) => key);
  const options = controls.pick.options || (controls.pick.options = {});
  const listed = options.values || [];
  const changed = names.join("\0") !== listed.join("\0");
  if (changed) options.values = names;
  if (known && controls.showNext) {
    controls.pick.value = matches.find(([, preset]) => isProfile(preset, controls.showNext))?.[0] || controls.pick.value;
    controls.showNext = null;
  }
  // the one whose values stand in the workflow, else this model's default; settings that match none of a model without a default show none
  const on = turboOn(node), side = matches.filter(([, preset]) => preset.turbo === on);
  if (!side.some(([name]) => name === controls.pick.value)) {
    const given = side.find(([, preset]) => isProfile(preset, node.properties?.samuraiforgeProfile));
    // the one the workflow stands closest to: a value or two changed by hand still leaves it that profile
    const near = currentSettings(node, on) ? side.filter(([, preset]) => preset.profile).map((found) => [changedFrom(node, found[1]).length, found]).sort((a, b) => a[0] - b[0])[0] : null;
    const standing = near?.[0] < 3 && near[1];
    controls.pick.value = (given || standing || side.find(([, preset]) => preset.profile?.isDefault || !preset.profile))?.[0] || "";
  }
  const newer = known && controls.newer;
  controls.upgrade.hidden = !newer;
  if (newer) {
    controls.upgrade.textContent = `${newer.missing ? "This file is gone. Use" : "Newer version here: use"} ${baseOf(newer.value)}`;
    controls.upgrade.title = "Switches to this version and brings its sampling settings. Profiles you saved for the old version come along.";
  }
  showButtons(controls);
  paintPanel(node);
  if (controls.sampling === H3_SAMPLING) window.dispatchEvent(new CustomEvent(PROFILES_SHOWN));
  if (changed) node.setDirtyCanvas?.(true, true);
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
  clearInterval(node.samuraiforgeModelPresets?.watch);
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

// `row` holds the model picker, if the node has one of its own; `field` names the checkpoint widget and `sampling` the node type the values go to
function bind(node, row, field = "model", sampling = SAMPLING) {
  if (node.samuraiforgeModelPresets || (!row && field === "model")) return;

  // the menu the Director and older scripts read; the panel below shows it
  const pick = node.addWidget("combo", "profile", "", (value) => {
    const found = controls().matches.find(([name]) => name === value);
    if (found) applySettings(node, ...found);
    refresh(node);
  }, { values: [] });
  pick.serialize = false;
  pick.hidden = true;
  pick.computeSize = () => [0, -4];
  const button = (textContent, title, className = "") => Object.assign(element("button", { type: "button", textContent, title }), { className: `pfprof-btn ${className}` });
  const auto = button("Auto", "On: a model you pick brings its default profile along. Off: the settings stay as they are. Prompts and LoRAs are never touched.");
  const paintAuto = () => { auto.textContent = `Auto: ${autoOn(node) ? "on" : "off"}`; auto.setAttribute("aria-pressed", String(autoOn(node))); };
  const makeDefault = button("", "");
  // the node's own switches, as buttons over the profiles they go with
  const bar = [];
  const switches = [
    ["turbo", "Turbo", "On: the turbo LoRA with this model's turbo default. Off: this model's normal default. Picking a profile switches it too."],
    ["edit_model", "Edit", "On for changing a picture or drawing the same character again, off for a new picture from words"],
  ].filter(([name]) => widget(node, name)).map(([name, label, title]) => {
    const own = widget(node, name), press = button("", title, "pfprof-switch");
    own.hidden = true;
    own.computeSize = () => [0, -4];
    press.addEventListener("click", () => {
      node.graph?.beforeChange?.();
      own.value = !own.value;
      own.callback?.(own.value, app.canvas, node);
      const { profile, edit_profile, turbo } = controls();
      // an edit has settings of its own on some models
      if (name === "edit_model" && (turboOn(node) ? turbo : { profile, edit_profile })?.edit_profile?.name !== (turboOn(node) ? turbo : { profile })?.profile?.name) switchSide(node);
      node.graph?.afterChange?.();
      refresh(node);
    });
    bar.push(press);
    return () => {
      press.disabled = connected(node, name);
      press.textContent = `${label}: ${own.value ? "on" : "off"}`;
      press.setAttribute("aria-pressed", String(own.value === true));
      return own.value === true;
    };
  });
  const upgrade = button("", "", "pfprof-newer");
  upgrade.hidden = true;
  const gap = Object.assign(element("span"), { className: "pfprof-gap" });

  const report = (text) => say(node, text), modelName = () => widget(node, field)?.value || "";
  const send = async (path, body, options = { method: "POST", body: JSON.stringify({ model: modelName(), ...body }) }) => {
    const response = await api.fetchApi(`/samuraiforge/v2/model-profile${path}`, options);
    if (response.ok) controls().profileFor = null;
    return response.ok;
  };
  const named = (name) => controls().matches.find(([key]) => key === name)?.[1];
  // the profile keeps its place in the menu when its name there changes
  const hold = (preset) => { controls().showNext = preset?.profile && { ...preset.profile, turbo: preset.turbo }; };
  const keep = async (name, extra, done) => {
    const turbo = turboOn(node), settings = currentSettings(node, turbo);
    if (!settings) return report("There is no single sampling settings node in this workflow to read");
    if (!await send("", { name, settings, turbo, ...extra })) return report("Could not save the profile");
    remember(node, { turbo, profile: { name, user: true } });
    controls().showNext = { name, user: true, turbo };
    refresh(node);
    report(`${done} "${name}" for every ${controls().family} model`);
  };
  const pinned = async (preset) => {
    const { name, user, label } = preset.profile;
    hold(picked(controls()));
    if (!await send("/default", { name, user, turbo: preset.turbo, edit: editOn(node) })) return report("Could not set the default profile");
    refresh(node);
    report(`"${label}" is now ${defaultName(preset.turbo, editOn(node))}: ${baseOf(modelName())}`);
  };
  const panel = profilePanel({
    pick: (name) => { pick.value = name; pick.callback(name); },
    revert: () => { const preset = picked(controls()); if (preset) { applySettings(node, pick.value, preset); refresh(node); } },
    set: (name, value) => setField(node, name, value),
    save: () => {
      const { profile } = picked(controls());
      // the default stays what it was, unless it is the one being updated
      return keep(profile.user ? profile.name : profile.label, { pin: profile.isDefault, edit: editOn(node) }, profile.user ? "Updated" : "Saved as your own");
    },
    saveAs: () => {
      const turbo = turboOn(node), name = window.prompt(turbo ? "Turbo profile name" : "Profile name", turbo ? "turbo" : "profile")?.trim();
      if (!name || (controls().matches.some(([, preset]) => isProfile(preset, { name, user: true, turbo })) && !window.confirm(`Replace your profile "${name}"?`))) return;
      return keep(name, {}, "Saved");
    },
    makeDefault: (name) => pinned(named(name)),
    rename: async (key) => {
      const { turbo, profile } = named(key), name = window.prompt("New name", profile.name)?.trim();
      if (!name || name === profile.name) return;
      const current = picked(controls()), own = isProfile(current || {}, { ...profile, turbo });
      hold(current);
      if (!await send("/rename", { name: profile.name, to: name, turbo })) return report(`Could not rename it: is there a "${name}" already?`);
      if (own) { controls().showNext = { name, user: true, turbo }; }
      if (isProfile({ turbo, profile }, node.properties?.samuraiforgeProfile)) remember(node, { turbo, profile: { name, user: true } });
      refresh(node);
      report(`Renamed to "${name}"`);
    },
    remove: async (key) => {
      const { turbo, profile } = named(key);
      if (!window.confirm(`Delete "${profile.name}" for every ${controls().family} model?`)) return;
      hold(picked(controls()));
      if (!await send(`?model=${encodeURIComponent(modelName())}&name=${encodeURIComponent(profile.name)}${turbo ? "&turbo=1" : ""}`, null, { method: "DELETE" })) return report("Could not delete the profile");
      refresh(node);
      report(`Deleted "${profile.name}"`);
    },
  }, [...bar, gap, auto, upgrade]);
  const panelWidget = node.addDOMWidget("profile_panel", "samuraiforge_v2", panel.root, { serialize: false, getMinHeight: () => 420 });
  panelWidget.serialize = false;

  const controls = () => node.samuraiforgeModelPresets;
  node.samuraiforgeModelPresets = { field, sampling, panel, pick, upgrade, makeDefault, switches, entries: [], matches: [], profiles: [], shipped: null, turbo: null, turboBuiltIn: false, signature: null, profile: null, profileFor: null, fetching: null, autoPending: false };
  // values typed on other nodes or on a Director reach the panel too
  node.samuraiforgeModelPresets.watch = setInterval(() => { if (!document.hidden) paintPanel(node); }, 700);

  auto.addEventListener("click", () => {
    node.properties ||= {};
    node.properties.samuraiforgeProfileAuto = !autoOn(node);
    paintAuto();
    node.graph?.setDirtyCanvas?.(true, true);
  });
  paintAuto();
  makeDefault.addEventListener("click", () => { const preset = picked(controls()); if (preset?.profile) pinned(preset); });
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
  // the model select lives in this row and bubbles its change: only a hand pick auto-applies
  row?.addEventListener("change", (event) => {
    if (event.target?.tagName === "SELECT") controls().autoPending = "model";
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
    const family = widget(node, "family"), changed = family?.callback;
    if (family) family.callback = function (value, canvas) {
      const before = model.value, result = changed?.apply(this, arguments);
      if (canvas && model.value !== before) { controls().autoPending = "family"; refresh(node); }
      return result;
    };
  }

  const configure = node.onConfigure;
  node.onConfigure = function () {
    const result = configure?.apply(this, arguments);
    requestAnimationFrame(() => { paintAuto(); refresh(node); });
    return result;
  };
  watchGraph(node);
  refresh(node);
}

// The H3 model node is a plain combo, so it has the panel only; picking a checkpoint by hand applies its profile.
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
      bind(node, null, "model_name", H3_SAMPLING);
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

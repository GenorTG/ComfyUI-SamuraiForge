// Guided work for a local chat model. A small model cannot be trusted to drive twenty tools in free text: it mixes up numbers,
// writes that it did what it did not, and loses the request. Here it only decides, one small thing at a time and in a fixed form:
// a plan of the request, which of a few pictures fits, one line about a picture, the words of the prompt, a verdict on a result.
// Code makes every change through the same actions the free chat uses, and writes the report from what really happened.
import { candidates, familyNow, lastResult, perform, pictureOf, planChoices, planState, promptKind, promptRules, referencesOn, seen, sheetOf, snapshot, wordsNow, writeWords } from "./samuraiforge_agent.js";

const STARTS_NEW = /\b(new|another|fresh|separate|second)\b[^.!?\n]{0,40}\b(scene|work|workflow|video|director|project|profile|preset|version|save|clip|picture|image|one)\b|\b(from scratch|start over|start again|clean (one|start|slate))\b/i;
const LOOKS = /\b(hair|haired|curls?|curly|freckle[sd]?|freckled|beard(ed)?|mustache|stubble|eyes|eyed|lips|skin|complexion|brunette|blonde|redhead|nose ring|piercings?)\b/i;
const SETTING = /\b(\d+\s*steps?|steps?\s*(?:to|=|:)?\s*\d+|cfg|sampler|scheduler|seed|denoise|lora|shift|megapixels?|\d+\s*mp|second (?:stage|pass)|upscale|frame rate|fps)\b/i;
const MASKS = ["", "whole picture", "face and hair", "face", "person"];
const text = { type: "string" };

function planForm(choices) {
  const properties = { intent: { enum: ["work", "talk"] }, new_work: { type: "boolean" }, name: text,
    ...(choices.director ? { mode: { enum: ["", "t2v", "i2v", "fl2v", "l2v", "continue", "ref2v", "edit"] } } : {}),
    ...(choices.references ? { references: { type: "array", maxItems: 6, items: { type: "object", properties: { do: { enum: ["find", "on", "off", "remove"] }, number: { type: "integer", minimum: 0, maximum: 12 }, search: text, gives: text,
      ...(choices.slots.length ? { slot: { enum: ["", ...choices.slots] } } : {}), mask: { enum: MASKS } }, required: ["do", "number", "search", "gives", ...(choices.slots.length ? ["slot"] : []), "mask"] } } } : {}),
    ...(choices.jobs.length ? { edit_job: { enum: ["", ...choices.jobs] } } : {}),
    prompt: { enum: ["write", "keep"] }, wishes: text, negative: text, shape: { enum: ["", "portrait", "landscape", "square"] }, ratio: { enum: ["", "1:1", "5:4", "4:3", "3:2", "16:9", "2:1", "21:9"] }, ...(choices.director ? { seconds: { type: "number" } } : {}), other: text };
  return { type: "object", properties, required: Object.keys(properties) };
}

const planRules = (choices, guide) => `You plan one piece of work in Samurai Forge, a tool that makes pictures and videos with local AI models. The user wrote a request; the open workflow is described under it. Answer with one JSON object that says what has to be done. Code does the work from your plan and nothing else, so plan exactly what the request asks for; whatever it does not mention stays as it is.
- intent: "work" when the request wants something set, changed, picked, made or run in the workflow; "talk" when it only asks a question or wants ideas talked over.
- new_work: true only when the user asks for something new beside what is open (a new scene, work, profile, preset, "another one", "start over", "from scratch"); the open one is saved and a clean one started. false when they want what is open changed, or just say what the picture or video should be. name: a short name for the new one, else "".${choices.director ? `
- mode: the Director's mode when the request needs another one: only words t2v; a picture the video starts on i2v; a first and a last picture fl2v; a picture it ends on l2v; a video to go on from continue; people, places or voices that appear in it ref2v; a video to change edit. "" keeps the mode.` : ""}${choices.references ? `
- references: one entry for each reference the request is about, [] when it is about none. The numbers are those of the list "References now".
  do "find": a picture has to be looked for in the input folder. search: the user's own criteria as plain words for what must be visible, or the name they gave the picture ("woman long red hair freckles", "chris"). number: the reference whose picture it replaces, or 0 to add it as a new one. Use it whenever the user asks for a picture that is not in the list yet, and never for one that is.
  do "on" / "off" / "remove": for a reference of the list, by its number; search "". A reference that is off and that the request wants used is "on".
  gives: what the picture is there to give, in a few words ("the woman: face, hair and build", "the place", "the first frame").${choices.slots.length ? `
  slot: where the mode wants it (${choices.slots.join(", ")}), "" for a plain reference.` : ""}
  mask: "face and hair" when the person gets new clothes or a new place, "person" when their clothes come along, "whole picture" for a place or a picture that is kept whole, "" to leave it.` : ""}${choices.jobs.length ? `
- edit_job: the job that fits the pictures the request uses, "" to keep the one that is set. A request that puts the person of a picture somewhere else, in other clothes or in a new picture ("make a picture of her in a kitchen") is a new scene around them: the job for one person in a new scene, or for two people. A job that keeps the given picture and changes one thing in it is only for "change her jacket", "remove the cup", "make it a painting". ${guide[`${familyNow()} edit`] || ""}` : ""}
- prompt: "write" when the words the picture or video is made from have to be written or changed, "keep" when they stay. A request that only changes the shape, a setting, a LoRA or which references are on keeps them.
- ratio: the sides of the picture when the request names them ("16:9"; "9:16" is 16:9 with shape portrait), else "".
- wishes: with "write", everything the user wants to see in the new picture or video, restated in plain full sentences: who, doing what, wearing what, where, how it is framed. Every thing they named, nothing they did not. The shape and size of the picture ("portrait", "wide", "16:9") go into shape, never into wishes. A setting of the workflow ("10 steps", "cfg 3", a sampler, a seed, a LoRA) goes into other, never into wishes: it is not a thing to see. What they said only to say which picture to pick (her hair, her face, "the photo with the dog") goes into search and stays out of wishes: there she is "the woman from the reference", and her looks come from the picture. "" with "keep".
- negative: what the user says must not appear, as comma separated things without "no"; "" when they name nothing.
- shape: only when the request names one, else "".${choices.director ? `
- seconds: the length of the video when the request names one, else 0.` : ""}
- other: whatever else the request asks for that no field above covers (a LoRA, a sampling or size setting, a question on the side), in the user's words; "" when there is nothing. Running, generating or rendering it is never put here: the program starts the run by itself.`;

/** The first JSON object of an answer, or null. */
function read(answer) {
  const from = answer.indexOf("{"), to = answer.lastIndexOf("}");
  try { return from < 0 ? null : JSON.parse(answer.slice(from, to + 1)); } catch { return null; }
}

/**
 * Does a request in the open workflow. `model(system, content, { schema, max_tokens, temperature })` returns the answer's text;
 * `tell(shown, hidden)` puts a line of progress into the chat. Returns { handled, report, changed, missing, rest }:
 * `rest` is what the plan could not cover and the free chat has to do, `missing` what stops the run.
 */
export async function guidedWork({ request, model, changes, guide, tell, status }) {
  const choices = planChoices(), decide = async (system, content, schema, tokens = 500) => {
    for (let attempt = 0; attempt < 2; attempt++) {
      const data = read(await model(system, content, { schema, max_tokens: tokens, temperature: attempt ? 0.5 : 0.2 }));
      if (data) return data;
    }
    throw new Error("The model did not answer in the form asked for.");
  };
  status("Planning…");
  const plan = await decide(planRules(choices, guide), `The request: ${JSON.stringify(request)}\n\nThe open workflow:\n${planState()}`, planForm(choices), 700);
  if (plan.intent !== "work") return { handled: false };
  const done = [], missing = [], act = async (action) => {
    const result = await perform(action, changes, request);
    return result;
  };
  // a small model starts something new at any "make me a picture"; only the user's own words for it count
  if (plan.new_work && choices.works && STARTS_NEW.test(request)) {
    const made = await act({ tool: "new_work", name: plan.name || (plan.wishes || request).replace(/["“”]/g, "").split(/\s+/).filter((word) => word.length > 3 && !/^(make|create|start|scene|video|picture|image|with|from|that|this|another|using|photo|reference)$/i.test(word)).slice(0, 4).join(" "), ...(plan.mode ? { mode: plan.mode } : {}) });
    done.push(made.failed ? `✕ New work: ${made.text}` : "✓ Started a new one, clean; the one before is saved.");
  } else if (plan.mode && choices.director) {
    const set = await act({ tool: "set_mode", mode: plan.mode });
    done.push(set.failed ? `✕ Mode: ${set.text}` : `✓ Mode ${plan.mode}.`);
  }
  // the references: switches first, then the pictures that have to be found, the ones to take out last and from the end
  const entries = plan.references || [], count = () => planChoices().count;
  // "switch the picture to …" trades the one picture that is there; a small model plans it as one more
  const trades = /\b(switch|swap|replace|change|trade|instead)\b/i.test(request), plain = choices.states.map((state, index) => (state.image && state.plain && state.on ? index + 1 : 0)).filter(Boolean), finds = entries.filter((item) => item.do === "find");
  if (trades && plain.length === 1 && finds.length === 1 && !(finds[0].number >= 1 && finds[0].number <= choices.count) && !finds[0].slot) finds[0].number = plain[0];
  // a reference goes off or away only on the user's own word for it
  const drops = /\b(off|disable|remove|delete|drop|without|take out|get rid|no (reference|picture|photo)s?|only)\b/i.test(request);
  for (const entry of entries.filter((item) => item.do === "on" || (item.do === "off" && drops))) {
    if (entry.number < 1 || entry.number > count() || planChoices().states[entry.number - 1].on === (entry.do === "on")) continue;
    const set = await act({ tool: "set_reference", number: entry.number, enabled: entry.do === "on" });
    done.push(set.failed ? `✕ Reference ${entry.number}: ${set.text}` : `✓ Reference ${entry.number} switched ${entry.do}.`);
  }
  for (const entry of entries.filter((item) => item.do === "find")) {
    status(`Looking for ${entry.search}…`);
    const found = await candidates(entry.search);
    if (!found.all.length) { missing.push(`no picture in the input folder matches "${entry.search}"${found.untagged ? ` (${found.untagged} pictures have no tags yet and cannot be searched by what they show)` : ""}`); continue; }
    // the model always looks before a picture is taken: at the sheet when several matched, then at the chosen one in full
    let order = found.all;
    if (found.all.length > 1) {
      const listed = found.all.map((file, index) => `${index + 1}. ${file.notes || "(no notes)"}${file.lacks.length ? ` [its notes say nothing about: ${file.lacks.join(", ")}]` : ""}`).join("\n");
      const choice = await decide("You choose a reference picture for a picture or video the user wants made. The candidates are attached as one sheet, numbered left to right, top to bottom, and listed with what is noted about each. Look at the sheet and go by what you see first, by the notes second. Answer in JSON: \"sees\" says in a few words what the best one shows, \"pick\" is its number, or 0 when none of them shows what is wanted.",
        [{ type: "text", text: `Wanted: ${entry.search} (${entry.gives}).\nThe user's request: ${JSON.stringify(request)}\n\nCandidates:\n${listed}` }, { type: "image_url", image_url: { url: await sheetOf(found.all.map((file) => file.path)) } }],
        { type: "object", properties: { sees: text, pick: { type: "integer", minimum: 0, maximum: found.all.length } }, required: ["sees", "pick"] }, 200);
      if (!choice.pick) { missing.push(`none of the ${found.total} pictures found for "${entry.search}" shows it`); continue; }
      order = [found.all[choice.pick - 1], ...found.all.filter((file, index) => index !== choice.pick - 1)];
    }
    let picked = null;
    for (const file of order.slice(0, 3)) {
      status(`Looking at ${file.path.split("/").pop()}…`);
      const look = await decide("You check one picture before it is used as a reference. Look at it and say what it really shows; its file name and notes may be wrong. Answer in JSON: \"shows\" is one sentence of what you see, \"fits\" is true when it shows what is wanted, false when something that was asked for is plainly not there.",
        [{ type: "text", text: `Wanted: ${entry.search} (${entry.gives}).` }, { type: "image_url", image_url: { url: await pictureOf(file.path) } }], { type: "object", properties: { shows: text, fits: { type: "boolean" } }, required: ["shows", "fits"] }, 160);
      if (look.fits) { picked = file; break; }
    }
    if (!picked) { missing.push(`the pictures found for "${entry.search}" do not show it when looked at`); continue; }
    const replaces = entry.number >= 1 && entry.number <= count();
    const put = replaces ? await act({ tool: "set_reference", number: entry.number, file: picked.path, enabled: true, description: "" })
      : await act({ tool: "add_reference", file: picked.path, ...(entry.slot ? { slot: entry.slot } : {}) });
    if (put.failed) { missing.push(`${picked.path} could not be used: ${put.text}`); continue; }
    const number = replaces ? entry.number : count();
    seen.add(picked.path);
    // one line about what it gives, written from the picture itself
    status("Describing the picture…");
    const said = await decide(`You write the description of a reference picture: one short line of what this picture is there to give, and nothing else of it. A person: "the woman:" or "the man:" and then the shape of the face, the colour, length and kind of the hair, and the build, each as you see it in this picture. The room behind them, the furniture, the light, the pose and the clothes are left out: every word of them would be drawn into the new picture. A place: the place, not who stands in it. An object: the object alone. Write only what you see here; a thing you cannot make out is left out. One short line, at most fifteen words. Answer in JSON.`,
      [{ type: "text", text: `This picture is there to give: ${entry.gives}.` }, { type: "image_url", image_url: { url: await pictureOf(picked.path) } }], { type: "object", properties: { description: { type: "string", maxLength: 110 } }, required: ["description"] }, 160);
    await act({ tool: "set_reference", number, description: String(said.description).slice(0, 240), ...(entry.mask ? { mask: entry.mask } : {}) });
    done.push(`✓ Reference ${number}: ${picked.path}, ${said.description}${found.total > 1 ? ` (looked at and chosen from ${found.total} that matched "${entry.search}")` : " (looked at)"}`);
    tell(`✓ Reference ${number} is ${picked.path}`, "", await pictureOf(picked.path));
  }
  for (const entry of entries.filter((item) => item.do === "remove" && drops).sort((a, b) => b.number - a.number)) {
    if (entry.number < 1 || entry.number > count()) continue;
    const gone = await act({ tool: "remove_reference", number: entry.number });
    done.push(gone.failed ? `✕ Reference ${entry.number}: ${gone.text}` : `✓ Reference ${entry.number} removed.`);
  }
  if (plan.edit_job && choices.jobs.includes(plan.edit_job) && plan.edit_job !== planChoices().job) {
    const set = await act({ tool: "set_fields", node: "image_model", values: { edit_mode: plan.edit_job } });
    // the hints in it are written for a model that acts on them
    done.push(...set.text.split("\n").filter(Boolean).map((line) => `${set.failed ? "✕" : "✓"} ${line.replace(/ If the request is about another one[\s\S]*$/, "")}`));
  }
  if (plan.shape || plan.ratio || plan.seconds) {
    if (plan.shape || plan.ratio) { const set = await act({ tool: "set_shape", ...(plan.shape ? { shape: plan.shape } : {}), ...(plan.ratio ? { ratio: plan.ratio } : {}) }); done.push(`${set.failed ? "✕" : "✓"} ${set.text}`); }
    if (plan.seconds > 0 && choices.director) { const set = await act({ tool: "set_video", seconds: plan.seconds }); done.push(`${set.failed ? "✕" : "✓"} ${set.text}`); }
  }
  if (plan.prompt === "write") {
    status("Writing the prompt…");
    // a text that is there and stays the same piece of work is changed, not written anew
    // with another person in it, the old text would keep the looks of the one before
    const before = plan.new_work || finds.length ? "" : wordsNow().text, change = before ? { before, wrong: "" } : {};
    const written = await writeText({ request, wishes: plan.wishes, model, guide, ...change });
    let set = await writeWords(changes, { text: written, ...(plan.negative ? { negative: plan.negative } : {}) }, request).catch((error) => ({ failed: true, text: error.message }));
    if (set.failed) {
      // too thin for the length, say: written once more with what was wrong
      const again = await writeText({ request, wishes: plan.wishes, model, guide, ...change, wrong: set.text });
      set = await writeWords(changes, { text: again, ...(plan.negative ? { negative: plan.negative } : {}) }, request).catch((error) => ({ failed: true, text: error.message }));
    }
    done.push(set.failed ? `✕ Prompt: ${set.text}` : `✓ Prompt written:\n${wordsNow().text}`, ...(plan.negative && !set.failed ? [`✓ Negative: ${wordsNow().negative}`] : []));
  } else if (plan.negative) {
    const set = await writeWords(changes, { negative: plan.negative }, request).catch((error) => ({ failed: true, text: error.message }));
    done.push(set.failed ? `✕ Negative: ${set.text}` : `✓ Negative: ${wordsNow().negative}`);
  }
  // the run is started by code; left to the free chat, a small model says it runs and does not
  let rest = String(plan.other || "").replace(/\b(?:and |then |now |please |just )*(?:run|generate|render|queue|start|go)\b(?: (?:it|this|that|the (?:workflow|picture|image|video|run)))?(?: (?:now|again|please))?/gi, "").replace(/^[\s,.;:!-]+|[\s,.;:!-]+$/g, "").trim();
  // settings and LoRAs are decided in one small step and set by code: left to the free chat, a small model talks about them and sets nothing
  if (!rest && SETTING.test(request)) rest = request;
  if (rest) {
    const state = snapshot(), fields = state.split("\n").filter((line) => (choices.director ? /^- |^[a-z0-9_]+: \w+=/ : /^[a-z0-9_]+: \w+=/).test(line) && !/^image_prompt:|^h3_director:|^image_format:/.test(line)).join("\n").slice(0, 6000),
      nodes = [...new Set([...(choices.director ? ["h3_director"] : []), ...fields.split("\n").map((line) => /^([a-z0-9_]+): /.exec(line)?.[1]).filter(Boolean)])], loras = /LoRAs:[\s\S]*$/.exec(state)?.[0].slice(0, 5000) || "";
    const wanted = await decide(`You change settings of a Samurai Forge workflow. The user's request is given and the part of it still to do. Answer in JSON with only what that part asks for: "fields" holds each field to change, with its node (the word before the colon in the list${choices.director ? '; for a setting from the lines that start with "- " the node is "h3_director"' : ""}), its name exactly as listed, and the new value as text; "loras" holds each LoRA to switch, by a part of its name from the list. Both are empty when the part asks for none. The prompt text, the references, the shape and the run are not yours: they are done.`,
      `Still to do: ${JSON.stringify(rest)}\nThe whole request: ${JSON.stringify(request)}\n\nThe fields:\n${fields}\n\n${loras}`,
      { type: "object", properties: { fields: { type: "array", maxItems: 6, items: { type: "object", properties: { node: { enum: nodes }, name: text, value: text }, required: ["node", "name", "value"] } },
        loras: { type: "array", maxItems: 4, items: { type: "object", properties: { name: text, enabled: { type: "boolean" }, strength: { type: "number" } }, required: ["name", "enabled", "strength"] } } }, required: ["fields", "loras"] }, 400);
    const before = done.length, typed = (value) => (/^-?\d+(\.\d+)?$/.test(value) ? Number(value) : /^(true|false)$/i.test(value) ? /^true$/i.test(value) : value);
    for (const field of wanted.fields || []) {
      const set = await act({ tool: "set_fields", node: field.node, values: { [field.name]: typed(String(field.value).trim()) } });
      done.push(...set.text.split("\n").filter(Boolean).map((line) => `${set.failed ? "✕" : "✓"} ${line}`));
    }
    for (const lora of wanted.loras || []) {
      const set = await act({ tool: "set_lora", name: lora.name, enabled: lora.enabled, ...(lora.enabled && lora.strength > 0 ? { strength: lora.strength } : {}) });
      done.push(`${set.failed ? "✕" : "✓"} ${set.text.split("\n")[0]}`);
    }
    // only a request that is nothing but a side question still goes to the free chat
    if (done.length === before && done.length) done.push(`✕ Not done: ${rest}.`);
    rest = done.length ? "" : rest;
  }
  return { handled: true, changed: done.some((line) => line.startsWith("✓")), report: [...done, ...missing.map((line) => `✕ Not done: ${line}.`)].join("\n"), missing, rest };
}

/** The words the picture or video is made from, written for the request by the rules of the open workflow. */
async function writeText({ request, wishes, model, guide, wrong = "", before = "" }) {
  const family = familyNow(), kind = promptKind(), idea = kind.source !== "raw";
  // the writer's own template is only for a text nobody rewrites; shown with an idea, a small model copies its labels and sections
  const parts = [guide.prompt, guide[family], kind.mode && guide[`${family} ${kind.mode}`], referencesOn().length ? guide.edit : "", referencesOn().length ? guide[`${family} edit`] : "", idea ? "" : await promptRules()].filter(Boolean).join("\n\n");
  const refs = referencesOn().slice(0, 3), named = refs.map((item) => `Reference ${item.number}: ${String(item.description || item.name || "a picture").split(":")[0]}`).join("\n");
  const form = idea ? `It is an idea for the Prompt Writer, which makes the finished prompt from it: plain running sentences, ${kind.family === "minimax_h3" ? "what happens in order, with the spoken lines in quotes" : "two to five of them"}, and no labels, sections, tags, brackets or lists.` : "It is the finished prompt, in the form the rules give.";
  const task = before ? `Change the text below so that it does what the user now asks, and nothing more: every sentence the request does not touch stays word for word, and what it asks for is put in or changed where it belongs.${wrong ? ` ${wrong}` : ""}\n\nThe text as it is now:\n${before}` : `Write the text for this now.${wrong ? ` Your last text was not taken: ${wrong}` : ""}`;
  const content = [{ type: "text", text: `${task}\n\n${form} Answer with the text alone: no title, no quotes around it, no word to the user before or after. Words about the size or shape of the picture do not belong in the text.${named ? '\nA person who comes from a reference is called by it ("the woman from the first photo", "the man from the second photo") and nothing else is said of how they look: no word about their hair, face, freckles, eyes, beard, skin, age or build, also none taken from the request. The picture gives all of that. Their clothes, pose and what they do are written.' : ""}\n\nWhat the user wants: ${wishes || request}\nTheir request in their own words: ${JSON.stringify(request)}${named ? `\n\nThe references it is made from, attached in this order:\n${named}` : ""}` },
    ...await Promise.all(refs.map(async (item) => ({ type: "image_url", image_url: { url: await pictureOf(item.file) } })))];
  const tidy = (answer) => answer.replace(/^```\w*\n?|```$/g, "").replace(/^\s*(?:prompt|idea|text)\s*:\s*/i, "").trim().replace(/^"([\s\S]*)"$/, "$1");
  const written = tidy(await model(`You write the words a picture or a video is made from in Samurai Forge.\n\n${parts}`, content, { max_tokens: 1400, temperature: 0.6 }));
  // a small model describes the person of a reference all the same, and those words fight the picture: they are taken out in a pass of their own
  // a correction after a result may name what the picture lost
  if (!refs.length || wrong || !LOOKS.test(written)) return written;
  const cleaned = tidy(await model("You edit a text. Take out every word about how a person looks who comes from a reference photo: hair, face, freckles, eyes, lips, beard, skin, piercings, age and build, wherever in a sentence they stand. Clothes, pose, what they do, the place and the light stay. Mend each sentence so it still reads well, and keep every other word exactly as it is. Answer with the text alone.", written, { max_tokens: 1400, temperature: 0.2 }));
  return cleaned.length > written.length * 0.5 ? cleaned : written;
}

/**
 * Looks at the newest result against the request and corrects the words it was made from. Returns { good, report, changed }.
 * `last` is true for the check after the final run, which changes nothing.
 */
export async function guidedRefine({ request, model, changes, guide, status, last }) {
  status("Looking at the result…");
  const result = await lastResult(), refs = referencesOn().slice(0, 2), words = wordsNow();
  const content = [{ type: "text", text: `The user asked: ${JSON.stringify(request)}\nThe text it was made from: ${JSON.stringify(words.text.slice(0, 2500))}${refs.length ? `\nAfter the result come the references, in this order: ${refs.map((item) => `reference ${item.number} (${item.description || item.name || "no description"})`).join("; ")}.` : ""}\n\nThe first picture attached is the result${result.video ? ", a video shown as four of its frames in order" : ""}.` },
    { type: "image_url", image_url: { url: result.picture } }, ...await Promise.all(refs.map(async (item) => ({ type: "image_url", image_url: { url: await pictureOf(item.file) } })))];
  const verdict = read(await model(`You check a finished ${result.video ? "video" : "picture"} against what the user asked for, in Samurai Forge. Look at the result first and say what it really shows. Then compare it with the request part by part${refs.length ? ", and each person with their reference: face, hair colour and length, build" : ""}.
A fault is only something clearly wrong that the user did not ask for: someone or something asked for is missing, or there is one too many; the wrong act, pose, clothes, place or framing; a face or hair that does not match the reference; broken hands, limbs or faces; writing or a watermark; a cut or a change nobody asked for. Taste, small differences in light or colour, and details the request left open are not faults. The looks of a person who comes from a reference are judged against that reference picture alone, never against words of the request that only said which picture to pick.
Answer in JSON: "shows" is one or two sentences of what the result shows; "faults" lists each fault in a few plain words, [] when there is none; "unwanted" lists things in it that must not be there, as comma separated things, "" when there are none; "verdict" is "good" when faults is empty and "fix" otherwise.`, content,
  { schema: { type: "object", properties: { shows: text, faults: { type: "array", maxItems: 4, items: text }, unwanted: text, verdict: { enum: ["good", "fix"] } }, required: ["shows", "faults", "unwanted", "verdict"] }, max_tokens: 400, temperature: 0.2 }));
  if (!verdict) throw new Error("The model did not answer the check in the form asked for.");
  const faults = (verdict.faults || []).map((fault) => String(fault).trim()).filter(Boolean);
  if (verdict.verdict === "good" || !faults.length) return { good: true, changed: false, report: `✓ It shows: ${verdict.shows}\nNothing is clearly wrong.` };
  const found = `It shows: ${verdict.shows}\nWrong: ${faults.join("; ")}.`;
  if (last) return { good: false, changed: false, report: `${found}\nThat was the last run, so nothing more is changed.` };
  status("Correcting the prompt…");
  const fix = () => writeText({ request, wishes: "", model, guide, before: words.text,
    wrong: `The result made from it had these faults: ${faults.join("; ")}. Write the text again so that each of them is put right: say plainly and early what was missing or wrong, and take out or reword what led to it. Keep every other sentence as it is and every thing the user asked for.` });
  let written = await fix();
  if (written === words.text) written = await fix();
  const unwanted = String(verdict.unwanted || "").split(/[,;]+/).map((part) => part.trim().replace(/^(?:no|not|without)\s+/i, "")).filter(Boolean);
  const negative = [...new Set([...words.negative.split(/,\s*/).filter(Boolean), ...unwanted])].join(", ");
  const set = await writeWords(changes, { text: written, ...(unwanted.length ? { negative } : {}) }, `${request}\n${written}`).catch((error) => ({ failed: true, text: error.message }));
  if (set.failed || written === words.text) return { good: false, changed: false, report: `${found}\n✕ The prompt could not be corrected${set.failed ? `: ${set.text}` : ": the model wrote the same text again"}.` };
  return { good: false, changed: true, report: `${found}\n✓ Prompt corrected:\n${wordsNow().text}${unwanted.length ? `\n✓ Negative: ${negative}` : ""}` };
}

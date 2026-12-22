// The Director's chat check: what the chat is asked about a plan or a clip's prompt, and what its answer does to them.
const SHARED = ["about", "characters", "place", "look", "soundscape", "music"];
const label = (detail) => detail.stage === "edit" ? "the edit" : detail.stage === "plan" ? `the plan of ${detail.parts.length} clip${detail.parts.length > 1 ? "s" : ""}`
  : detail.picture ? "the written picture prompt" : detail.total === 1 ? "the written video prompt" : `the prompt of clip ${detail.index + 1} of ${detail.total}`;
export const checkable = (detail) => Boolean(detail.check) && ["plan", "prompt", "edit"].includes(detail.stage);
export const checkLabel = label;

// each edit LoRA was trained on one way of wording it
const EDITS = {
  character: "The whole person in the video is replaced by the one in the picture of the new character. The text describes only that new person, as one comma-separated list from head to toe that starts with the gender: no scene, no action, no camera. Check every item against the picture.",
  head: "Only the head of the person in the video is replaced by the one in the picture of the new character. The text describes only that head and face, as one comma-separated list that starts with the gender. Check every item against the picture.",
  vfx: "The text is one instruction: first what changes, then what is kept. Watch the video and check that what it names is really there, that nobody could mistake which person or thing is meant, that the change lasts for the whole video, and that what must stay (identity, pose, motion, framing, light, background) is named.",
  style: "The text is one instruction: the new look, then what is kept. Watch the video and check that the kept things are the ones in it, and that the style is told by what the eye sees: lines, colours, texture, light.",
};

function editRequest({ kind, text, check: { idea } }) {
  return `[The run is paused and waits for your check of the words for an edit of the video you were shown. ${EDITS[kind] || EDITS.vfx}
${idea ? `The user wrote: ${JSON.stringify(idea)}. What they want stays; only its wording gets clearer.` : "The user wrote nothing; the Prompt Writer made this from the picture."}
The text: ${JSON.stringify(text)}
To fix it: {"tool":"check","verdict":"fix","why":"what was wrong","text":"the whole new text"}
If it is right: {"tool":"check","verdict":"ok"}
It cannot be sent back, so fix what matters yourself. Tell the user in one line what you see in the video, then what you found.]`;
}

/** What the model reads: the idea, what was made of it, and which answers are open to it. */
export function checkRequest(detail) {
  if (detail.stage === "edit") return editRequest(detail);
  const { idea, loras, seconds, carried, rewrites } = detail.check, lines = [`[The run is paused and waits for your check of ${label(detail)}.`, `The user's video idea: ${JSON.stringify(idea)}`, ...(loras ? [loras] : [])];
  if (detail.stage === "plan") {
    lines.push("The plan:", ...SHARED.filter((name) => detail[name]).map((name) => `${name}: ${detail[name]}`));
    for (const [name, words] of Object.entries(detail.references || {})) lines.push(`reference "${name}": ${words}`);
    detail.parts.forEach((part, index) => lines.push(`clip ${index + 1} (${part.seconds} s): ${part.text}${part.sound ? `\n  sound: ${part.sound}` : ""}`));
    lines.push(`To fix it: {"tool":"check","verdict":"fix","why":"what was wrong","clips":[{"number":1,"text":"the whole new text of that clip"}],"characters":"..."} with only what changes; the shared fields are ${SHARED.join(", ")}.`);
  } else {
    if (detail.picture) lines.push("It is the prompt of one picture, written from the user's request above.", "The prompt:", detail.text);
    else lines.push(`This clip is ${seconds} s long${carried ? `; its first ${carried} s repeat the end of the clip before, so its own action starts after that` : ""}. Times in the prompt count from its start. The plan for it: ${JSON.stringify(detail.beat)}`, ...(detail.notice ? [`Its last version could not be used: ${detail.notice}`] : []), "The prompt:", detail.text);
    lines.push('To fix it: {"tool":"check","verdict":"fix","why":"what was wrong","replace":[{"find":"words exactly as they stand in the prompt","with":"the new words"}]}. Headings, [Shot 1] and tags such as <Subject 1> stay as they are.');
  }
  lines.push('If it is right: {"tool":"check","verdict":"ok"}', rewrites > 0 ? 'If most of it is wrong: {"tool":"check","verdict":"rewrite","reason":"what is wrong and how it must be instead"}' : "It cannot be written again, so fix what matters yourself.");
  return `${lines.join("\n")}]`;
}

/** The answer to the run that the model's verdict stands for, and what `detail` looks like with its changes. */
export function decide(detail, actions) {
  const action = actions.find((entry) => entry.tool === "check");
  if (!action) throw new Error(actions[0]?.error || "there was no check action in it.");
  if (action.verdict === "ok") return { verdict: "ok", detail };
  if (action.verdict === "rewrite") {
    if (!(detail.check.rewrites > 0)) throw new Error("it cannot be written again; answer with ok or fix.");
    if (!String(action.reason || "").trim()) throw new Error("a rewrite needs a reason.");
    return { verdict: "rewrite", detail, reason: String(action.reason).trim() };
  }
  if (action.verdict !== "fix") throw new Error('the verdict is "ok", "fix" or "rewrite".');
  // the user reads why and what changed, not only that it did
  const why = String(action.why || "").trim();
  if (!why) throw new Error('a fix needs "why": what was wrong.');
  const changes = [];
  if (detail.stage === "edit") {
    const text = String(action.text || "").trim();
    if (!text || text === detail.text) throw new Error("the fix needs the whole new text.");
    return { verdict: "fix", detail: { ...detail, text }, why, changes: [`${JSON.stringify(detail.text)} → ${JSON.stringify(text)}`] };
  }
  if (detail.stage === "plan") {
    const next = { ...detail, parts: detail.parts.map((part) => ({ ...part })) };
    let changed = 0;
    for (const name of SHARED) if (typeof action[name] === "string" && action[name].trim() && action[name].trim() !== (detail[name] || "")) {
      changes.push(`${name}: ${JSON.stringify(detail[name] || "")} → ${JSON.stringify(action[name].trim())}`);
      next[name] = action[name].trim();
      changed++;
    }
    for (const clip of action.clips || []) {
      const part = next.parts[Number(clip.number) - 1];
      if (!part) throw new Error(`there is no clip ${clip.number}.`);
      for (const name of ["text", "sound"]) if (typeof clip[name] === "string" && clip[name].trim() && clip[name].trim() !== (part[name] || "")) {
        changes.push(`clip ${clip.number} ${name}: ${JSON.stringify(part[name] || "")} → ${JSON.stringify(clip[name].trim())}`);
        part[name] = clip[name].trim();
        changed++;
      }
    }
    if (!changed) throw new Error("the fix changes nothing.");
    return { verdict: "fix", detail: next, why, changes };
  }
  let { text } = detail;
  for (const { find, with: words } of action.replace || []) {
    if (!find || typeof words !== "string" || text.split(find).length !== 2) throw new Error(`these words do not stand in the prompt exactly once: ${JSON.stringify(String(find).slice(0, 120))}`);
    text = text.split(find).join(words);
    changes.push(`${JSON.stringify(find)} → ${JSON.stringify(words)}`);
  }
  if (text === detail.text) throw new Error("the fix changes nothing.");
  return { verdict: "fix", detail: { ...detail, text }, why, changes };
}

/** The body of the reply to the run. */
export function checkReply({ verdict, detail, reason }) {
  if (verdict === "rewrite") return { action: "rewrite", change: reason, by: "chat" };
  if (detail.stage !== "plan") return { action: "render", text: detail.text };
  return { action: "approve", plan: { ...Object.fromEntries(SHARED.map((name) => [name, detail[name] || ""])), references: detail.references || {}, parts: detail.parts } };
}

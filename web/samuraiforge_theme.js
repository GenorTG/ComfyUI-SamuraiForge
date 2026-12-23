// The pack's look in one place: colours, controls and keyboard helpers. Panels on ComfyUI's own surfaces follow its theme;
// one that paints its own dark surface puts DARK on its root, so its fields and words stay readable in the light theme too.
export const C = { text: "#e7eef5", muted: "#a9b6c2", line: "#46545f", surface: "#14181d", raised: "#1b2229", field: "#1b2026",
  accent: "#9bd4ff", on: "#2d6da3", picked: "#24445a", pickedLine: "#4a86b8", warn: "#ffcf70", danger: "#7a2a2a" };
export const DARK = `--comfy-input-bg:${C.field};--input-text:${C.text};--border-color:${C.line};--comfy-menu-bg:${C.surface};color-scheme:dark;background:${C.surface};color:${C.text}`;
export const FIELD = `background:var(--comfy-input-bg,${C.field});color:var(--input-text,${C.text});border:1px solid var(--border-color,${C.line});border-radius:5px;font:12px sans-serif;box-sizing:border-box;padding:4px 6px;min-width:0`;
export const BUTTON = "cursor:pointer;font:12px sans-serif;padding:4px 10px;border-radius:5px;color:#eef5fa;border:1px solid #65717c;background:#252b31;white-space:nowrap";
export const PRIMARY = `${BUTTON};background:#2a5d9a;border-color:#78c9ff;font-weight:600`;
// a selected tab: filled, bold and underlined, so it reads as "you are here"
export const ON = `;border-color:${C.accent};background:${C.on};color:#fff;font-weight:600;box-shadow:inset 0 -3px 0 ${C.accent}`;
export const PICKED = `;background:${C.picked};border-color:${C.pickedLine}`;
export const PANEL = "border:1px solid #fff2;border-radius:8px;background:#ffffff08;min-width:0;min-height:0;display:flex;flex-direction:column;overflow:hidden";
export const HINT = `color:${C.muted};font-size:12px;line-height:1.4`;

const style = document.createElement("style");
style.textContent = `.samuraiforge-ui :focus-visible{outline:2px solid ${C.accent};outline-offset:1px}`;
document.head.append(style);

/** Makes a drawn card or block work like a button: Tab reaches it, Enter and Space press it. `key` finds it again after a redraw. */
export function pressable(item, key, press = () => item.click()) {
  item.tabIndex = 0;
  item.setAttribute("role", "button");
  item.dataset.key = key;
  item.addEventListener("keydown", (event) => {
    if (event.target !== item || (event.key !== "Enter" && event.key !== " ")) return;
    event.preventDefault();
    event.stopPropagation();
    press();
  });
  return item;
}
/** Redraws a part of a panel and leaves the keyboard on the same card. */
export function keepFocus(root, redraw) {
  const key = root.contains(document.activeElement) && document.activeElement.dataset.key;
  redraw();
  if (key) root.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus({ preventScroll: true });
}

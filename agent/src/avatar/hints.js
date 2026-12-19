// @ts-check
/**
 * Guesses from file names. Images are often named after what they show
 * ("grin.jpeg", "eyes closed.png"), which tells the agent where to look first.
 * A hint is only an ordering aid: every candidate is still checked.
 */

/** Words in a file name that suggest a role. */
export const HINTS = {
  mouth_B: ["teeth", "parted", "ee", "smile_teeth"],
  mouth_C: ["open", "eh", "talk"],
  mouth_D: ["wide", "ah", "shout", "yell"],
  mouth_E: ["oh", "round"],
  mouth_F: ["oo", "pucker", "kiss", "whistle"],
  mouth_G: ["bite", "fv", "f_v"],
  mouth_H: ["tongue", "ll"],
  eyes_closed: ["closed", "blink", "sleep"],
  eyes_half: ["half", "sleepy", "drowsy", "squint"],
  brows_up: ["brow", "brows", "raised", "curious"],
  expr_smile: ["smile", "grin", "happy", "joy"],
  expr_sad: ["sad", "unhappy", "cry", "upset"],
  expr_surprised: ["surprise", "surprised", "wow", "amazed"],
  expr_thinking: ["think", "thinking", "ponder", "hmm"],
  expr_angry: ["angry", "anger", "mad", "annoyed"],
};

/**
 * @param {string} file
 * @returns {string[]} lower-case words of a file name, without the extension
 */
function words(file) {
  return file.toLowerCase().replace(/\.[a-z0-9]+$/, "").split(/[^a-z]+/).filter(Boolean);
}

/**
 * How strongly a file name suggests a role: 3 for the role's own name
 * ("mouth_D.png", "eyes closed.jpg"), 1 for a related word, 0 for nothing.
 * @param {string} role
 * @param {string} file
 * @returns {number}
 */
export function hintScore(role, file) {
  const w = words(file);
  const own = role.toLowerCase().split("_");
  if (own.every((p) => w.includes(p))) return 3;
  const custom = role.startsWith("expr_") ? [role.slice(5)] : [];
  const hints = [...(HINTS[/** @type {keyof typeof HINTS} */ (role)] ?? []), ...custom].map((h) => h.replace(/[^a-z]/g, ""));
  return hints.some((h) => w.includes(h) || w.join("").includes(h) && h.length >= 5) ? 1 : 0;
}

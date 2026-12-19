// @ts-check
/** System prompts and task texts for the avatar agent. Kept short: local models follow short prompts better. */

/**
 * @typedef {import("./tools.js").RoleInfo} RoleInfo
 */

export const ROLE_SYSTEM = `You assemble a 2D talking-head avatar from images of one character that were generated separately.
The avatar is a neutral base image; each role is a small region (mouth, eyes, brows, or a whole expression) copied from another image onto it.
Your job: pick the image that best fills ONE role.

How to work:
1. Call list_candidates. File names are hints, not facts.
2. Call check_candidate on promising files. It aligns the image, runs automatic checks and returns a preview: base | candidate | result.
3. Finish with accept_candidate (only for a file whose check PASSED) or skip_role.

Judge the "result" tile: it must clearly show what the role asks for, look like the same character, with no doubled lines, ghosting, visible patch edges or hands.
Prefer a passed check with no warnings. Don't check more files than needed. Keep your messages short.`;

/**
 * @param {string} role
 * @param {RoleInfo} info
 * @param {{ rejected?: { file: string, reason: string }[], budget: { checks: number, generations: number }, canGenerate: boolean }} extra
 */
export function roleTask(role, info, { rejected = [], budget, canGenerate }) {
  const lines = [
    `Role: ${role}`,
    `Region: ${info.region}`,
    `Should show: ${info.prompt}`,
    info.required
      ? "This role is REQUIRED for lip sync or blinking: try hard to find a usable image."
      : "This role is optional: skip it unless an image clearly fits.",
    `Budget: ${budget.checks} checks${canGenerate ? `, ${budget.generations} generations (generate_candidate) if no existing image works` : ""}.`,
  ];
  if (rejected.length) {
    lines.push("Rejected earlier, don't use again:", ...rejected.map((r) => `- ${r.file}: ${r.reason}`));
  }
  return lines.join("\n");
}

export const REVIEW_SYSTEM = `You review a finished 2D avatar. Each tile of the contact sheet is the base face with one layer applied, labelled with its role.
Mouth roles (mouth_B..mouth_H) are lip-sync shapes: B lips apart with teeth clenched, C half open, D wide open, E slightly rounded "aw", F puckered "oo", G upper teeth on lower lip, H open with the tongue raised ("l").
eyes_closed / eyes_half are blinks. expr_<name> is an expression's eyes and brows; exprm_<name> is its mouth.
Flag a role (flag_role) only if its tile clearly shows the wrong thing or looks broken (doubled features, ghosting, visible patch, misplaced mouth).
Then call finish_review with a one-sentence summary.`;

export const REVIEW_TASK = "Review the built avatar: call view_sheet, flag any broken roles, then finish_review.";

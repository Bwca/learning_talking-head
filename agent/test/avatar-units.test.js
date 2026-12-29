// @ts-check
import assert from "node:assert/strict";
import { test } from "node:test";
import { hintScore, namedForOther } from "../src/avatar/hints.js";
import { splitWords } from "../src/avatar/generators.js";
import { avatarPolicy } from "../src/avatar/rules-policy.js";
import { imagePrompt, resolveFile } from "../src/avatar/tools.js";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

test("file names hint at roles", () => {
  assert.equal(hintScore("mouth_D", "mouth_D.jpeg"), 3);
  assert.equal(hintScore("eyes_closed", "eyes closed.png"), 3);
  assert.equal(hintScore("expr_smile", "grin.webp"), 1);
  assert.equal(hintScore("expr_scared", "Scared-2.png"), 1);
  assert.equal(hintScore("mouth_D", "mouth_B.jpeg"), 0);
  assert.equal(hintScore("eyes_closed", "neutral.jpeg"), 0);
});

test("generator templates split like a shell, without running one", () => {
  assert.deepEqual(splitWords(`sd -p "{prompt}" --x 'a b' ""`), ["sd", "-p", "{prompt}", "--x", "a b", ""]);
  assert.throws(() => splitWords(`sd "oops`), /unbalanced/);
});

// --- rules policy, fed with fake tool results -------------------------------

const roleTools = new Map(["list_candidates", "check_candidate", "accept_candidate", "skip_role"].map((n) => [n, /** @type {any} */ ({})]));

/** @param {string} role @param {{file: string, hint: number, assigned_to?: string, named_for?: string}[]} candidates @param {any[]} checks @param {any[]} extra */
function history(role, candidates, checks = [], extra = [], required = true) {
  const results = [
    { name: "list_candidates", isError: false, content: "", data: { role, required, prompt: "p", candidates } },
    ...checks.map((c) => ({ name: "check_candidate", isError: false, content: "", data: c })),
    ...extra,
  ];
  return /** @type {any} */ ([{ role: "user", text: "task" }, ...results.map((r) => ({ role: "tool", results: [r] }))]);
}
const check = (/** @type {string} */ file, ok = true, warns = 0, align = 500) => ({
  file, ok, metrics: { align_error: align },
  problems: [...Array(warns)].map(() => ({ level: "warn", code: "tone", message: "" })).concat(ok ? [] : [{ level: "error", code: "leak", message: "" }]),
});
const decide = (/** @type {any} */ messages, tools = roleTools) => avatarPolicy({ messages, tools })?.calls?.[0];

test("rules: list first, then check likely candidates first", () => {
  assert.equal(decide([{ role: "user", text: "t" }])?.name, "list_candidates");
  const c = [{ file: "b.png", hint: 3 }, { file: "a.png", hint: 0 }];
  assert.deepEqual(decide(history("mouth_D", c)), { name: "check_candidate", arguments: { file: "b.png" } });
});

test("rules: accept a clean pass at once", () => {
  const c = [{ file: "b.png", hint: 3 }, { file: "a.png", hint: 0 }];
  assert.deepEqual(decide(history("mouth_D", c, [check("b.png")]))?.arguments.file, "b.png");
});

test("rules: with only warned passes, keep checking, then take the best", () => {
  const c = [{ file: "a.png", hint: 1 }, { file: "b.png", hint: 1 }, { file: "c.png", hint: 1 }];
  assert.equal(decide(history("mouth_D", c, [check("a.png", true, 2)]))?.arguments.file, "b.png");
  const all = [check("a.png", true, 2), check("b.png", true, 1, 900), check("c.png", false)];
  assert.deepEqual(decide(history("mouth_D", c, all)), { name: "accept_candidate", arguments: { file: "b.png", reason: "best of 3 checked; warnings: tone" } });
});

test("rules: a passing file named after the role beats a cleaner stranger", () => {
  const c = [{ file: "mouth_C.png", hint: 3 }, { file: "mouth_G.png", hint: 0 }];
  const r = decide(history("mouth_C", c, [check("mouth_C.png", true, 2)]));
  assert.equal(r?.name, "accept_candidate");
  assert.equal(r?.arguments.file, "mouth_C.png");
});

test("rules: unnamed images are checked for mouths but not for expressions", () => {
  const c = [{ file: "img1.png", hint: 0 }, { file: "img2.png", hint: 0, assigned_to: "mouth_C" }];
  assert.equal(decide(history("mouth_E", c))?.arguments.file, "img1.png");
  assert.equal(decide(history("expr_smile", c))?.name, "skip_role");
});

test("rules: images named after another role are left to it", () => {
  // the surprised face's open mouth measured like an "l" mouth and was taken for mouth_H
  const c = [{ file: "expr_surprised.jpg", hint: 0, named_for: "expr_surprised" }, { file: "img1.png", hint: 0 }];
  assert.equal(decide(history("mouth_H", c))?.arguments.file, "img1.png");
  assert.equal(decide(history("mouth_H", c, [check("img1.png", false)]))?.name, "skip_role");
});

test("rules: an optional role isn't filled with a stranger that has warnings", () => {
  const c = [{ file: "img1.png", hint: 0 }];
  const d = decide(history("mouth_H", c, [check("img1.png", true, 1)], [], false));
  assert.equal(d?.name, "skip_role");
  assert.match(String(d?.arguments.reason), /img1\.png, passed only with warnings/);
  // a required one still takes the best it has
  assert.equal(decide(history("mouth_D", c, [check("img1.png", true, 1)]))?.name, "accept_candidate");
});

test("namedForOther: files named after another role, custom expressions included", () => {
  assert.equal(namedForOther("mouth_H", "expr_surprised.jpg"), "expr_surprised");
  assert.equal(namedForOther("mouth_H", "expr_wink.png"), "expr_wink");
  assert.equal(namedForOther("mouth_H", "mouth_H.png"), undefined);
  assert.equal(namedForOther("mouth_H", "img1.png"), undefined);
});

test("rules: generate when nothing passed and a generator exists; stop at the budget", () => {
  const tools = new Map([...roleTools, ["generate_candidate", /** @type {any} */ ({})]]);
  const c = [{ file: "a.png", hint: 1 }];
  assert.equal(decide(history("mouth_D", c, [check("a.png", false)]), tools)?.name, "generate_candidate");
  const gen = { name: "generate_candidate", isError: false, content: "", data: { generated: "gen1.png" } };
  assert.deepEqual(decide(history("mouth_D", c, [check("a.png", false)], [gen]), tools)?.arguments, { file: "gen1.png" });
  const out = { name: "check_candidate", isError: true, content: "Error: check budget used up (1)." };
  const d = decide(history("mouth_D", c, [check("a.png", false)], [out]), tools);
  assert.equal(d?.name, "skip_role");
  assert.match(String(d?.arguments.reason), /a\.png \(leak\)/);
});

test("resolveFile forgives spaces, underscores and case, and suggests close names", () => {
  const dir = mkdtempSync(join(tmpdir(), "resolve-"));
  for (const f of ["eyes closed.jpeg", "mouth_D.jpeg", "mouth_B.jpeg", "notes.txt"]) writeFileSync(join(dir, f), "");
  assert.equal(resolveFile(dir, "mouth_D.jpeg"), "mouth_D.jpeg");
  assert.equal(resolveFile(dir, "eyes_closed.jpeg"), "eyes closed.jpeg");
  assert.equal(resolveFile(dir, "Mouth-d.JPEG"), "mouth_D.jpeg");
  assert.throws(() => resolveFile(dir, "mouth_X.jpeg"), /Closest: "mouth_[BD].jpeg"/);
  assert.throws(() => resolveFile(dir, "notes.txt"), /no image called/);
});

test("imagePrompt removes sounds and quoted words that image models would draw as text", () => {
  assert.equal(imagePrompt("rounded mouth, medium open, as when saying 'oh'"), "rounded mouth, medium open");
  assert.equal(imagePrompt("upper teeth resting on the lower lip, as when saying 'f' or 'v'"), "upper teeth resting on the lower lip");
  assert.equal(imagePrompt('small round mouth "O" shape, no teeth'), "small round mouth shape, no teeth");
  assert.equal(imagePrompt("eyes fully closed, relaxed"), "eyes fully closed, relaxed");
});

test("madeLayers: layers the build made, with how", async () => {
  const { madeLayers } = await import("../src/avatar/orchestrator.js");
  const built = {
    layers: ["mouth_C", "mouth_H", "brow_l", "brow_r", "brows_bare", "iris_l", "iris_r", "white_eyes_empty"],
    roles: {
      mouth_C: { ok: true, problems: [] },
      mouth_H: { ok: true, problems: [{ level: "info", code: "auto", message: "made from mouth_C" }] },
      // sets a value, makes no layer of its own
      brows_up: { ok: true, problems: [{ level: "info", code: "auto", message: "default lift" }] },
      brows: { ok: true, made: ["brow_l", "brow_r", "brows_bare"], problems: [{ level: "info", code: "auto", message: "brows move" }] },
      eyes_half: { ok: false, problems: [{ level: "info", code: "auto", message: "not built" }] },
      // not a layer itself: the layers it made are listed
      gaze: { ok: true, made: ["iris_l", "iris_r", "white_eyes_empty"], problems: [{ level: "info", code: "auto", message: "irises move" }] },
    },
  };
  assert.deepEqual(madeLayers(built), { mouth_H: "made from mouth_C", brows: "brows move", gaze: "irises move" });
  assert.deepEqual(madeLayers(undefined), {});
});

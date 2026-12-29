// @ts-check
/**
 * End to end with the real avatarkit and the rules provider, on a copy of the
 * female images (avatars/female). Skipped when they or the venv aren't there.
 */
import assert from "node:assert/strict";
import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { buildAvatar, ROOT } from "../src/avatar/index.js";

const SET = join(ROOT, "avatars", "female");
const available = existsSync(join(SET, "neutral.jpeg")) && existsSync(join(ROOT, ".venv/bin/python"));

test("rules provider fills roles, builds and reviews", { skip: !available && "avatars/female or .venv missing", timeout: 300_000 }, async () => {
  const tmp = mkdtempSync(join(tmpdir(), "avatar-it-"));
  try {
    const dir = join(tmp, "set");
    cpSync(SET, dir, { recursive: true });
    const cfg = JSON.parse(readFileSync(join(dir, "avatar.json"), "utf8"));
    writeFileSync(join(dir, "avatar.json"), JSON.stringify({ ...cfg, name: "ittest", roles: { mouth_B: { file: "mouth_B.jpg" } } }));
    /** @type {any[]} */
    const events = [];
    const summary = await buildAvatar({
      config: dir,
      provider: "rules",
      roles: ["mouth_F", "eyes_closed", "expr_thinking"],
      spritesDir: join(tmp, "sprites"),
      onEvent: (e) => events.push(e),
    });
    assert.deepEqual(summary.outcomes.mouth_F, { status: "accepted", file: "mouth_F.jpg", reason: "passed every check with no warnings" });
    assert.equal(summary.outcomes.eyes_closed.file, "eyes_closed.jpg");
    assert.equal(summary.outcomes.expr_thinking.file, "expr_thinking.jpg");
    // the moving brows are made from the base, eyes_half from the base and eyes_closed
    // (no mouth_C here, so no mouth_H)
    assert.deepEqual(summary.layers, ["brow_l", "brow_r", "brows_bare", "brows_hair", "expr_thinking", "exprm_thinking", "eyes_closed", "eyes_half", "mouth_B", "mouth_F"]);
    assert.ok(existsSync(join(tmp, "sprites", "ittest", "manifest.json")));
    const saved = JSON.parse(readFileSync(join(dir, "avatar.json"), "utf8"));
    assert.equal(saved.roles.mouth_F.file, "mouth_F.jpg");
    assert.match(saved.roles.expr_thinking.note, /^agent:/);
    assert.ok(events.some((e) => e.type === "review_done"));
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

test("mouth files labelled the wrong way round get swapped", { skip: !available && "avatars/female or .venv missing", timeout: 300_000 }, async () => {
  // the image editor's mouth_D.jpg / mouth_E.jpg are swapped: each passes its own
  // checks, only the set shows that "D" is less open than "E"
  const tmp = mkdtempSync(join(tmpdir(), "avatar-it-"));
  try {
    const dir = join(tmp, "set");
    cpSync(SET, dir, { recursive: true });
    const cfg = JSON.parse(readFileSync(join(dir, "avatar.json"), "utf8"));
    writeFileSync(join(dir, "avatar.json"), JSON.stringify({ ...cfg, name: "ittest-swap", roles: { mouth_C: { file: "mouth_C.jpg" } } }));
    /** @type {any[]} */
    const events = [];
    const summary = await buildAvatar({
      config: dir,
      provider: "rules",
      roles: ["mouth_D", "mouth_E"],
      review: false,
      spritesDir: join(tmp, "sprites"),
      onEvent: (e) => events.push(e),
    });
    assert.equal(summary.outcomes.mouth_D.file, "mouth_E.jpg");
    assert.equal(summary.outcomes.mouth_E.file, "mouth_D.jpg");
    assert.ok(events.some((e) => e.type === "swap"));
    const saved = JSON.parse(readFileSync(join(dir, "avatar.json"), "utf8"));
    assert.equal(saved.roles.mouth_D.file, "mouth_E.jpg");
    assert.match(saved.roles.mouth_D.note, /^agent: swapped with mouth_E/);
    assert.equal(saved.roles.mouth_C.file, "mouth_C.jpg");   // assigned by hand: left alone
    // who decided is recorded with each decision, and the run in the folder's history
    assert.deepEqual(Object.keys(saved.roles.mouth_D.by), ["provider", "model", "run"]);
    assert.equal(saved.roles.mouth_D.by.provider, "rules");
    const runs = readFileSync(join(dir, "agent-runs.jsonl"), "utf8").trim().split("\n").map((l) => JSON.parse(l));
    const last = runs.at(-1);
    assert.equal(last.provider, "rules");
    assert.equal(last.run, saved.roles.mouth_D.by.run);
    assert.deepEqual(last.roles, ["mouth_D", "mouth_E"]);
    assert.deepEqual(last.swaps, [{ roles: ["mouth_D", "mouth_E"], files: ["mouth_E.jpg", "mouth_D.jpg"] }]);
    assert.equal(typeof last.code.avatarkit, "number");
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

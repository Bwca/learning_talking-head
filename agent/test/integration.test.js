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
    assert.deepEqual(summary.layers, ["expr_thinking", "exprm_thinking", "eyes_closed", "mouth_B", "mouth_F"]);
    assert.ok(existsSync(join(tmp, "sprites", "ittest", "manifest.json")));
    const saved = JSON.parse(readFileSync(join(dir, "avatar.json"), "utf8"));
    assert.equal(saved.roles.mouth_F.file, "mouth_F.jpg");
    assert.match(saved.roles.expr_thinking.note, /^agent:/);
    assert.ok(events.some((e) => e.type === "review_done"));
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

// @ts-check
/**
 * End to end with the real avatarkit and the rules provider, on a copy of the
 * elf images. Skipped when they aren't there (they aren't committed).
 */
import assert from "node:assert/strict";
import { cpSync, existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { buildAvatar, ROOT } from "../src/avatar/index.js";

const ELF = join(ROOT, "elf");
const available = existsSync(join(ELF, "neutral.jpeg")) && existsSync(join(ROOT, ".venv/bin/python"));

test("rules provider fills roles, builds and reviews", { skip: !available && "elf images or .venv missing", timeout: 300_000 }, async () => {
  const tmp = mkdtempSync(join(tmpdir(), "avatar-it-"));
  try {
    const dir = join(tmp, "set");
    cpSync(ELF, dir, { recursive: true });
    const cfg = JSON.parse(readFileSync(join(dir, "avatar.json"), "utf8"));
    writeFileSync(join(dir, "avatar.json"), JSON.stringify({ ...cfg, name: "ittest", roles: { mouth_B: { file: "mouth_B.jpeg" } } }));
    /** @type {any[]} */
    const events = [];
    const summary = await buildAvatar({
      config: dir,
      provider: "rules",
      roles: ["mouth_D", "eyes_closed", "expr_thinking"],
      spritesDir: join(tmp, "sprites"),
      onEvent: (e) => events.push(e),
    });
    assert.deepEqual(summary.outcomes.mouth_D, { status: "accepted", file: "mouth_D.jpeg", reason: "passed every check with no warnings" });
    assert.equal(summary.outcomes.eyes_closed.file, "eyes closed.jpeg");
    assert.equal(summary.outcomes.expr_thinking.status, "skipped");
    assert.deepEqual(summary.layers, ["eyes_closed", "mouth_B", "mouth_D"]);
    assert.ok(existsSync(join(tmp, "sprites", "ittest", "manifest.json")));
    const saved = JSON.parse(readFileSync(join(dir, "avatar.json"), "utf8"));
    assert.equal(saved.roles.mouth_D.file, "mouth_D.jpeg");
    assert.match(saved.roles.expr_thinking.skipped, /^agent:/);
    assert.ok(events.some((e) => e.type === "review_done"));
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

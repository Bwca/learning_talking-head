// @ts-check
/**
 * Image generators: where new candidates come from when the folder has none.
 *
 * The command generator runs any inpainting tool you have, from a template:
 *
 *   --gen-cmd 'sd-cli -M img_gen -m flux1-schnell-q4_0.gguf ... -i {base} --mask {mask} -p {prompt} -o {out} -s {seed}'
 *
 * Placeholders: {base} base image, {mask} white-where-to-redraw mask for the role's
 * region, {prompt} style + role description, {out} where to write the PNG, {seed},
 * {width}, {height}, {role}. The command runs without a shell, so a prompt can't
 * inject commands; quote arguments in the template as you would in a shell.
 */

import { execFile } from "node:child_process";
import { existsSync, mkdirSync } from "node:fs";
import { basename, join } from "node:path";
import { promisify } from "node:util";
import { kit, ROOT } from "./avatarkit.js";

const run = promisify(execFile);

/**
 * @typedef {import("./tools.js").Generator} Generator
 */

/**
 * Split a command line into words, honouring single and double quotes.
 * @param {string} line
 * @returns {string[]}
 */
export function splitWords(line) {
  /** @type {string[]} */
  const words = [];
  let cur = "";
  let quote = "";
  let any = false;
  for (const ch of line) {
    if (quote) {
      if (ch === quote) quote = "";
      else cur += ch;
    } else if (ch === "'" || ch === '"') {
      quote = ch;
      any = true;
    } else if (/\s/.test(ch)) {
      if (cur || any) words.push(cur);
      cur = "";
      any = false;
    } else {
      cur += ch;
    }
  }
  if (quote) throw new Error("unbalanced quote in --gen-cmd");
  if (cur || any) words.push(cur);
  return words;
}

/**
 * @param {string} template
 * @param {{ timeoutMs?: number }} [options]
 * @returns {Generator}
 */
export function commandGenerator(template, { timeoutMs = 30 * 60_000 } = {}) {
  const words = splitWords(template);
  if (!words.length) throw new Error("--gen-cmd is empty");
  return {
    name: basename(words[0]),
    async generate({ role, prompt, config, index }) {
      const status = await kit(["status", config]);
      const maskDir = join(ROOT, ".cache", "avatars", status.name, "masks");
      mkdirSync(maskDir, { recursive: true });
      const mask = join(maskDir, `${role}.png`);
      await kit(["mask", config, role, mask]);
      const size = await kit(["size", config]);
      const file = `gen_${role}_${Date.now().toString(36)}_${index}.png`;
      const out = join(config, file);
      /** @type {Record<string, string>} */
      const vars = {
        base: join(config, status.base),
        mask,
        prompt,
        out,
        role,
        seed: String(Math.floor(Math.random() * 2 ** 31)),
        width: String(size.width),
        height: String(size.height),
      };
      const args = words.map((w) => w.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)));
      try {
        await run(args[0], args.slice(1), { timeout: timeoutMs, maxBuffer: 64 << 20 });
      } catch (e) {
        const err = /** @type {{ stderr?: string, message: string }} */ (e);
        throw new Error(`generator failed: ${(err.stderr || err.message).trim().split("\n").slice(-3).join(" | ")}`);
      }
      if (!existsSync(out)) throw new Error(`generator finished but wrote no ${file}`);
      return file;
    },
  };
}

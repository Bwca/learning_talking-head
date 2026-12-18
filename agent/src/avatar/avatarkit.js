// @ts-check
/**
 * Bridge to the Python avatarkit CLI (python -m avatarkit ...), which prints JSON.
 *
 * The Python side does all image work; this side only decides what to call.
 */

import { execFile } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { promisify } from "node:util";

const run = promisify(execFile);

/** The project root (where the avatarkit package lives). */
export const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../../..");

/** @returns {string} */
export function python() {
  if (process.env.AVATARKIT_PYTHON) return process.env.AVATARKIT_PYTHON;
  const venv = resolve(ROOT, ".venv/bin/python");
  return existsSync(venv) ? venv : "python3";
}

/**
 * Run one avatarkit command and return its parsed JSON output.
 * Failures throw an Error with avatarkit's own message, which tools pass on to the model.
 * @param {string[]} args
 * @returns {Promise<any>}
 */
export async function kit(args) {
  try {
    const { stdout } = await run(python(), ["-m", "avatarkit", ...args], { cwd: ROOT, maxBuffer: 16 << 20 });
    return JSON.parse(stdout);
  } catch (e) {
    const err = /** @type {{ stdout?: string, stderr?: string, message: string }} */ (e);
    let message = err.message;
    try {
      message = JSON.parse(err.stdout ?? "").error ?? message;
    } catch {
      if (err.stderr) message = err.stderr.trim().split("\n").at(-1) ?? message;
    }
    throw new Error(message);
  }
}

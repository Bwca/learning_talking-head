#!/usr/bin/env node
// @ts-check
/**
 * Fill an avatar's roles from its image folder, build it, and review it.
 *
 *   node agent/bin/avatar-agent.js avatars/female                          (offline rules provider)
 *   node agent/bin/avatar-agent.js avatars/female --provider ollama --model qwen2.5vl:7b
 *   node agent/bin/avatar-agent.js avatars/female --provider openai-compatible --base-url http://localhost:8080/v1 --model any
 *   node agent/bin/avatar-agent.js avatars/female --roles mouth_C,eyes_half --redo
 *
 * See docs/agent.md.
 */

import { createInterface } from "node:readline/promises";
import { join } from "node:path";
import { parseArgs } from "node:util";
import { buildAvatar, isProviderName, PROVIDERS } from "../src/index.js";
import { ROOT } from "../src/avatar/index.js";
import { commandGenerator } from "../src/avatar/generators.js";

const HELP = `Usage: avatar-agent FOLDER [options]

FOLDER is an avatar folder with avatar.json (create one with: python -m avatarkit init).

  --provider NAME     ${Object.keys(PROVIDERS).filter((p) => p !== "mock").join(" | ")} (default: rules, offline)
  --model NAME        model name for the provider
  --base-url URL      server URL (openai-compatible; ollama defaults to http://localhost:11434/v1)
  --no-vision         don't send images (for text-only models)
  --roles A,B         only these roles (default: every missing role)
  --redo              with --roles: redo them even if already assigned
  --required-only     skip missing optional roles
  --checks N          check budget per role (default 6)
  --generations N     generation budget per role (default 2; needs --gen-cmd)
  --gen-cmd CMD       image generator command template, see docs/agent.md
  --no-review         don't run the final review
  --no-build          only fill roles
  --sprites-dir DIR   build into DIR/<name>/ instead of web/sprites/
  --max-turns N       per agent run (default: budget + 6, at least 12)
  --temperature T
  --ask               let the agent ask you questions
  --quiet             only print the summary
  --json              print the summary as JSON
`;

const { values, positionals } = parseArgs({
  allowPositionals: true,
  options: {
    provider: { type: "string", default: "rules" },
    model: { type: "string" },
    "base-url": { type: "string" },
    "no-vision": { type: "boolean", default: false },
    roles: { type: "string" },
    redo: { type: "boolean", default: false },
    "required-only": { type: "boolean", default: false },
    checks: { type: "string", default: "6" },
    generations: { type: "string", default: "2" },
    "gen-cmd": { type: "string" },
    "no-review": { type: "boolean", default: false },
    "no-build": { type: "boolean", default: false },
    "sprites-dir": { type: "string" },
    "max-turns": { type: "string" },
    temperature: { type: "string" },
    ask: { type: "boolean", default: false },
    quiet: { type: "boolean", default: false },
    json: { type: "boolean", default: false },
    help: { type: "boolean", short: "h", default: false },
  },
});

if (values.help || positionals.length !== 1) {
  console.log(HELP);
  process.exit(values.help ? 0 : 2);
}
if (!isProviderName(values.provider)) {
  console.error(`Unknown provider '${values.provider}'. Choose from: ${Object.keys(PROVIDERS).join(", ")}.`);
  process.exit(2);
}

/** @param {string} s @param {string} name */
function int(s, name) {
  const n = Number(s);
  if (!Number.isInteger(n) || n < 0) {
    console.error(`--${name} needs a whole number`);
    process.exit(2);
  }
  return n;
}

const rl = values.ask ? createInterface({ input: process.stdin, output: process.stdout }) : null;
const stamp = new Date().toISOString().replace(/[:.]/g, "-");

/** @param {import("../src/avatar/orchestrator.js").AgentEvent} e */
function show(e) {
  if (values.quiet || values.json) return;
  const who = e.role ? `[${e.role}] ` : "";
  switch (e.type) {
    case "plan":
      console.log(`Provider: ${e.provider}${e.model ? `  Model: ${e.model}` : ""}\nRoles to fill: ${/** @type {string[]} */ (e.roles).join(", ") || "(none)"}`);
      break;
    case "role_start":
      console.log(`\n${who}start${Number(e.attempt) > 1 ? ` (attempt ${e.attempt})` : ""}`);
      break;
    case "say":
      console.log(`${who}says: ${String(e.text).slice(0, 400)}`);
      break;
    case "tool": {
      const first = String(e.content).split("\n")[0];
      console.log(`${who}${e.ok ? "" : "!"}${e.name}(${JSON.stringify(e.args)}) -> ${first.slice(0, 160)}`);
      break;
    }
    case "role_done":
      console.log(`${who}${e.status}${e.file ? `: ${e.file}` : ""}${e.reason ? ` (${e.reason})` : ""}`);
      break;
    case "role_unfinished":
      console.log(`${who}no decision (${e.reason})`);
      break;
    case "swap": {
      const [a, b] = /** @type {string[]} */ (e.roles);
      const [fa, fb] = /** @type {string[]} */ (e.files);
      console.log(`\nMouth set: swapped ${a} <-> ${b} (now ${a}: ${fa}, ${b}: ${fb}; relation warnings ${e.before} -> ${e.after})`);
      break;
    }
    case "mouth_warnings":
      for (const [role, msgs] of Object.entries(/** @type {Record<string, string[]>} */ (e.warnings))) {
        for (const m of msgs) console.log(`[${role}] mouth set: ${m}`);
      }
      break;
    case "build":
      console.log(`\nBuilt ${e.path}: ${/** @type {string[]} */ (e.layers).length} layers`);
      for (const [role, how] of Object.entries(/** @type {Record<string, string>} */ (e.made ?? {}))) {
        console.log(`[${role}] ${how}`);
      }
      break;
    case "review_done":
      console.log(`Review: ${Object.keys(/** @type {object} */ (e.flagged)).length ? `flagged ${JSON.stringify(e.flagged)}` : "nothing flagged"}`);
      break;
    case "note":
      console.log(`${who}${e.text}`);
      break;
  }
}

async function main() {
  const folder = positionals[0];
  const summary = await buildAvatar({
    config: folder,
    provider: values.provider,
    model: values.model,
    vision: values["no-vision"] ? false : undefined,
    settings: {
      ...(values["base-url"] && { baseURL: values["base-url"] }),
      ...(values.temperature !== undefined && { temperature: Number(values.temperature) }),
    },
    roles: values.roles?.split(",").map((r) => r.trim()).filter(Boolean),
    redo: values.redo,
    optional: !values["required-only"],
    budget: { checks: int(values.checks, "checks"), generations: int(values.generations, "generations") },
    maxTurns: values["max-turns"] === undefined ? undefined : int(values["max-turns"], "max-turns"),
    review: !values["no-review"],
    build: !values["no-build"],
    spritesDir: values["sprites-dir"],
    generator: values["gen-cmd"] ? commandGenerator(values["gen-cmd"]) : undefined,
    askUser: rl ? async (q) => (await rl.question(`\nagent asks: ${q}\nyou> `)).trim() || "(no answer)" : undefined,
    onEvent: show,
    logFile: join(ROOT, ".cache", "agent-logs", `${stamp}.jsonl`),
  });
  rl?.close();
  if (values.json) return console.log(JSON.stringify(summary, null, 2));
  console.log(`\n${summary.complete ? "Avatar is complete." : `Still missing required roles: ${summary.missing_required.join(", ")}`}`);
  if (summary.layers && !values["sprites-dir"]) console.log(`Open http://localhost:8000/?avatar=${summary.name}`);
  console.log(`Log: .cache/agent-logs/${stamp}.jsonl`);
}

main().catch((error) => {
  rl?.close();
  console.error(`Error: ${error instanceof Error ? error.message : error}`);
  process.exit(1);
});

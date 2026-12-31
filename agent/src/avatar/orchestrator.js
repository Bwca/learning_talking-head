// @ts-check
/**
 * The flow, in code: which roles to fill, in what order, how often to retry,
 * when to build and review. The model only makes the judgement calls inside
 * each step (which image, accept or skip, what looks broken), through tools.
 *
 *   status ──> for each missing role: role task (fresh agent, own budget, retried if unfinished)
 *          ──> mouth set check (swap images between mouth roles if that fixes the set)
 *          ──> build ──> review task ──> redo flagged roles without the rejected image ──> rebuild
 *
 * The mouth set check is plain code, not a model decision: each image passes its own
 * checks, but only the whole set shows that two files were labelled the wrong way
 * round (D less open than E). It only swaps the agent's own assignments.
 *
 * Every decision is written to avatar.json by the tools, so an interrupted run
 * loses nothing and a second run only does what's left.
 */

import { execFileSync } from "node:child_process";
import { appendFileSync, mkdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { createAgent } from "../factory.js";
import { kit, ROOT } from "./avatarkit.js";
import { REVIEW_SYSTEM, REVIEW_TASK, ROLE_SYSTEM, roleTask } from "./prompts.js";
import { avatarPolicy } from "./rules-policy.js";
import { reviewTools, roleTools } from "./tools.js";

/**
 * @typedef {import("./tools.js").RoleInfo} RoleInfo
 * @typedef {import("./tools.js").Generator} Generator
 * @typedef {{ type: string, role?: string, [key: string]: unknown }} AgentEvent
 * @typedef {{ status: "accepted" | "skipped" | "unfinished", file?: string, reason?: string }} RoleOutcome
 *
 * @typedef {object} BuildOptions
 * @property {string} config           avatar folder (or its avatar.json)
 * @property {string} provider
 * @property {string} [model]
 * @property {Record<string, unknown>} [settings]  provider settings (baseURL, temperature, ...)
 * @property {boolean} [vision]        send previews to the model (default: on for model providers)
 * @property {string[]} [roles]        only these roles (default: every missing one)
 * @property {boolean} [redo]          with roles: forget their current assignment first
 * @property {boolean} [optional]      also fill missing optional roles (default true)
 * @property {{ checks: number, generations: number }} [budget]  per role
 * @property {number} [maxTurns]       per agent run (default: enough for the budget)
 * @property {number} [attempts]       runs per role when the agent doesn't finish
 * @property {boolean} [review]        review the built avatar (default true)
 * @property {number} [reviewRounds]
 * @property {boolean} [build]         build web/sprites/<name>/ (default true)
 * @property {string} [spritesDir]     build into this folder instead of web/sprites
 * @property {Generator} [generator]
 * @property {(question: string) => Promise<string>} [askUser]
 * @property {(event: AgentEvent) => void} [onEvent]
 * @property {string} [logFile]        append every event as JSON lines
 * @property {boolean} [history]       append a summary of the run to <folder>/agent-runs.jsonl (default true)
 */

/**
 * @param {BuildOptions} options
 */
/**
 * Layers the build made itself rather than from an assigned image (raised brows from the
 * base, an "l" mouth from mouth_C), with how: their report entry has an "auto" note.
 * @param {any} built avatarkit build output
 * @returns {Record<string, string>}
 */
export function madeLayers(built) {
  /** @type {Record<string, string>} */
  const out = {};
  for (const [role, r] of Object.entries(built?.roles ?? {})) {
    const note = (/** @type {any} */ (r).problems ?? []).find((/** @type {any} */ p) => p.code === "auto");
    // a role's own layer, or (gaze) the layers an entry says it made
    const made = /** @type {any} */ (r).made ?? [role];
    if (note && made.some((/** @type {string} */ l) => built.layers?.includes(l))) out[role] = note.message;
  }
  return out;
}

export async function buildAvatar(options) {
  const {
    provider,
    model,
    vision = !["rules", "mock"].includes(options.provider),
    optional = true,
    budget = { checks: 6, generations: 2 },
    attempts = 2,
    review = true,
    reviewRounds = 1,
    build = true,
    generator,
    askUser,
  } = options;
  // one check or generation per turn, plus listing, deciding and some slack
  const maxTurns = options.maxTurns ?? Math.max(12, budget.checks + 2 * budget.generations + 6);
  const config = resolve(options.config).replace(/\/avatar\.json$/, "");
  const buildArgs = options.spritesDir ? ["--out-root", resolve(options.spritesDir)] : [];
  const settings = { ...(provider === "rules" && { policy: avatarPolicy }), ...options.settings };

  /** @param {AgentEvent} event */
  const emit = (event) => {
    options.onEvent?.(event);
    if (options.logFile) {
      mkdirSync(dirname(options.logFile), { recursive: true });
      appendFileSync(options.logFile, JSON.stringify({ time: new Date().toISOString(), ...event }) + "\n");
    }
  };

  const started = new Date();
  const runId = started.toISOString();
  // who made the decisions, written with each one into avatar.json
  const by = { provider, model: model ?? null, run: runId };
  /** @type {{ roles: string[], files: string[] }[]} */
  const swaps = [];

  let status = await kit(["status", config]);
  if (!status.landmarks) {
    throw new Error(`landmarks are not set for ${config}. Open http://localhost:8000/studio.html, or run: python -m avatarkit landmarks ...`);
  }
  const workDir = join(ROOT, ".cache", "avatars", status.name, "agent");
  /** @type {Record<string, RoleInfo>} */
  const catalogue = await kit(["roles"]);
  /** @param {string} role @returns {RoleInfo} */
  const info = (role) =>
    catalogue[role] ?? {
      region: role.startsWith("expr_") ? "expr" : role.split("_")[0],
      prompt: role.startsWith("expr_") ? `a ${role.slice(5)} facial expression` : role.replace(/_/g, " "),
      required: false,
    };

  /** @type {string[]} */
  let plan;
  if (options.roles?.length) {
    plan = options.roles;
    for (const role of plan) {
      if (options.redo) await kit(["unassign", config, role]);
      else if (status.assigned[role] || status.skipped?.[role]) emit({ type: "note", role, text: "already done; use --redo to redo it" });
    }
    if (!options.redo) plan = plan.filter((r) => !status.assigned[r] && !status.skipped?.[r]);
  } else {
    plan = [...status.missing_required, ...(optional ? status.missing_optional : [])];
  }
  emit({ type: "plan", run: runId, avatar: status.name, folder: relative(ROOT, config), roles: plan, provider, model: model ?? null });

  /** @type {Record<string, RoleOutcome>} */
  const outcomes = {};

  /**
   * One role, with retries when the agent runs out of turns without deciding.
   * @param {string} role
   * @param {{ file: string, reason: string }[]} rejected
   * @returns {Promise<RoleOutcome>}
   */
  async function fillRole(role, rejected = []) {
    const roleInfo = info(role);
    let task = roleTask(role, roleInfo, { rejected, budget, canGenerate: !!generator });
    for (let attempt = 1; attempt <= attempts; attempt++) {
      emit({ type: "role_start", role, attempt });
      const tools = roleTools({
        config, workDir, role, info: roleInfo, style: status.style ?? "", budget, generator, askUser, vision, by,
        exclude: rejected.map((r) => r.file),
      });
      const agent = createAgent(provider, { model, tools, system: ROLE_SYSTEM, maxTurns, vision, settings });
      const res = await agent.run(task, {
        onTurn: (turn) => turn.text.trim() && emit({ type: "say", role, text: turn.text.trim() }),
        onToolCall: (call, result) =>
          emit({ type: "tool", role, name: call.name, args: call.arguments, ok: !result.isError, content: result.content }),
      });
      const data = /** @type {{ decision?: string, file?: string, reason?: string } | undefined} */ (res.final?.data);
      if (data?.decision === "accept") return { status: "accepted", file: data.file, reason: data.reason };
      if (data?.decision === "skip") return { status: "skipped", reason: data.reason };
      emit({ type: "role_unfinished", role, attempt, reason: res.reason, text: res.text });
      task += "\nA previous attempt ended without a decision. Be decisive: check at most a few files, then accept or skip.";
    }
    return { status: "unfinished", reason: `no decision after ${attempts} attempt(s)` };
  }

  for (const role of plan) {
    outcomes[role] = await fillRole(role);
    emit({ type: "role_done", role, ...outcomes[role] });
  }

  /** Swap mouth images between the agent's roles while that clears relation warnings. */
  async function fixMouthSet() {
    const res = await kit(["relations", config, "--fix", "--by", JSON.stringify(by)]);
    for (const sw of res.swaps) {
      swaps.push({ roles: sw.roles, files: sw.files });
      emit({ type: "swap", roles: sw.roles, files: sw.files, before: sw.warnings_before, after: sw.warnings_after });
      for (const [i, role] of sw.roles.entries()) {
        if (outcomes[role]?.status === "accepted") {
          outcomes[role] = { ...outcomes[role], file: sw.files[i], reason: `swapped with ${sw.roles[1 - i]} to fix the mouth set` };
        }
      }
    }
    if (Object.keys(res.warnings).length) emit({ type: "mouth_warnings", warnings: res.warnings });
  }

  if (plan.some((r) => r.startsWith("mouth_"))) await fixMouthSet();

  /** @type {any} */
  let built = null;
  /** @type {Record<string, string>} */
  let flaggedAll = {};
  if (build) {
    built = await kit(["build", config, ...buildArgs]);
    emit({ type: "build", layers: built.layers, path: built.path, made: madeLayers(built) });

    for (let round = 1; review && round <= reviewRounds; round++) {
      const roles = Object.keys((await kit(["status", config])).assigned);
      if (!roles.length) break;
      const { tools, flagged } = reviewTools({ config, workDir, roles, askUser, vision });
      const agent = createAgent(provider, { model, tools, system: REVIEW_SYSTEM, maxTurns, vision, settings });
      emit({ type: "review_start", round });
      const res = await agent.run(REVIEW_TASK, {
        onTurn: (turn) => turn.text.trim() && emit({ type: "say", role: "review", text: turn.text.trim() }),
        onToolCall: (call, result) =>
          emit({ type: "tool", role: "review", name: call.name, args: call.arguments, ok: !result.isError, content: result.content }),
      });
      emit({ type: "review_done", round, reason: res.reason, flagged: Object.fromEntries(flagged) });
      if (!flagged.size) break;
      flaggedAll = { ...flaggedAll, ...Object.fromEntries(flagged) };
      const assigned = (await kit(["status", config])).assigned;
      for (const [role, reason] of flagged) {
        const file = assigned[role]?.file;
        await kit(["unassign", config, role]);
        outcomes[role] = await fillRole(role, file ? [{ file, reason }] : []);
        emit({ type: "role_done", role, redo: true, ...outcomes[role] });
      }
      if ([...flagged.keys()].some((r) => r.startsWith("mouth_"))) await fixMouthSet();
      built = await kit(["build", config, ...buildArgs]);
      emit({ type: "build", layers: built.layers, path: built.path, made: madeLayers(built) });
    }
  }

  status = await kit(["status", config]);
  const summary = {
    name: status.name,
    outcomes,
    flagged: flaggedAll,
    layers: built?.layers ?? null,
    missing_required: status.missing_required,
    complete: status.missing_required.length === 0,
  };
  emit({ type: "done", ...summary });

  if (options.history ?? true) {
    // The run's record, kept with the images (and committed with them): which
    // provider and model decided, what they decided, on which code. The detailed
    // turn-by-turn log is in .cache and may be cleared; this file stays.
    const finished = new Date();
    const record = {
      run: runId,
      finished: finished.toISOString(),
      duration_s: Math.round((finished.getTime() - started.getTime()) / 100) / 10,
      provider,
      model: model ?? null,
      server: provider === "ollama" ? (options.settings?.baseURL ?? "http://localhost:11434/v1")
        : provider === "openai-compatible" ? (options.settings?.baseURL ?? null) : null,
      vision,
      generator: generator?.name ?? null,
      budget,
      roles: plan,
      outcomes,
      swaps,
      flagged: flaggedAll,
      layers: built?.layers?.length ?? null,
      made: built ? madeLayers(built) : {},
      complete: summary.complete,
      code: codeVersion(),
      log: options.logFile ? relative(ROOT, options.logFile) : null,
    };
    appendFileSync(join(config, "agent-runs.jsonl"), JSON.stringify(record) + "\n");
  }
  return summary;
}

/** The git commit and avatarkit cache version the run used, for its record. */
function codeVersion() {
  /** @type {{ commit: string | null, dirty: boolean | null, avatarkit: number | null }} */
  const out = { commit: null, dirty: null, avatarkit: null };
  try {
    out.commit = execFileSync("git", ["rev-parse", "--short", "HEAD"], { cwd: ROOT, encoding: "utf8" }).trim();
    out.dirty = execFileSync("git", ["status", "--porcelain", "--", "avatarkit", "agent"], { cwd: ROOT, encoding: "utf8" }).trim() !== "";
  } catch {
    // not a git checkout
  }
  const m = /^VERSION = (\d+)/m.exec(readFileSync(join(ROOT, "avatarkit", "pipeline.py"), "utf8"));
  out.avatarkit = m ? Number(m[1]) : null;
  return out;
}

// @ts-check
/**
 * The tools the agent gets, built per task.
 *
 * Role task:   list_candidates, check_candidate, [generate_candidate], [ask_user],
 *              accept_candidate (terminal), skip_role (terminal)
 * Review task: view_sheet, flag_role, [ask_user], finish_review (terminal)
 *
 * Budgets are enforced here, in code, not left to the model: once the checks or
 * generations for a role are used up, the tool says so and the model has to decide.
 */

import { mkdirSync, readdirSync } from "node:fs";
import { join } from "node:path";
import { kit } from "./avatarkit.js";
import { hintScore, namedForOther } from "./hints.js";

/**
 * @typedef {import("../core/index.js").Tool} Tool
 * @typedef {{ region: string, prompt: string, required: boolean }} RoleInfo
 * @typedef {{ file: string, hint: number, assigned_to?: string, named_for?: string }} Candidate
 * @typedef {{ role: string, required: boolean, prompt: string, candidates: Candidate[] }} CandidateList
 * @typedef {{ role: string, file: string, ok: boolean, problems: { level: string, code: string, message: string }[], metrics: Record<string, unknown>, preview?: string }} CheckResult
 * @typedef {object} Generator
 * @property {string} name
 * @property {(req: { role: string, region: string, prompt: string, config: string, outDir: string, index: number }) => Promise<string>} generate
 *   Make one candidate image in the avatar folder; returns its file name
 * @typedef {object} RoleContext
 * @property {string} config     avatar folder (contains avatar.json)
 * @property {string} workDir    where previews go
 * @property {string} role
 * @property {RoleInfo} info
 * @property {string} style      style prompt from avatar.json
 * @property {{ checks: number, generations: number }} budget
 * @property {string[]} [exclude]  files rejected earlier (e.g. by the review)
 * @property {Generator} [generator]
 * @property {(question: string) => Promise<string>} [askUser]
 * @property {boolean} [vision]
 * @property {{ provider: string, model: string | null, run: string }} [by]  recorded with each decision
 */

const IMAGE = /\.(png|jpe?g|webp)$/i;

/** @param {string} name */
const loose = (name) => name.toLowerCase().replace(/[\s_-]+/g, "");

/**
 * Map a file name the model wrote to an image in the folder. Models often get
 * spaces, underscores and case wrong ("eyes_closed.jpeg" for "eyes closed.jpeg"),
 * so those are forgiven when exactly one file matches; otherwise the error lists
 * the closest names, and no check budget is spent.
 * @param {string} folder
 * @param {string} name
 */
export function resolveFile(folder, name) {
  const files = readdirSync(folder).filter((f) => IMAGE.test(f));
  if (files.includes(name)) return name;
  const same = files.filter((f) => loose(f) === loose(name));
  if (same.length === 1) return same[0];
  const want = loose(name).replace(/\.\w+$/, "");
  const near = files
    .map((f) => ({ f, d: distance(loose(f).replace(/\.\w+$/, ""), want) }))
    .sort((a, b) => a.d - b.d)
    .slice(0, 3)
    .map(({ f }) => JSON.stringify(f));
  throw new Error(`no image called ${JSON.stringify(name)}. Closest: ${near.join(", ")}. Use a name exactly as list_candidates gives it.`);
}

/** Levenshtein distance. @param {string} a @param {string} b */
function distance(a, b) {
  let prev = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    prev = cur;
  }
  return prev[b.length];
}

/**
 * @param {RoleContext} ctx
 * @returns {Tool[]}
 */
export function roleTools(ctx) {
  mkdirSync(ctx.workDir, { recursive: true });
  /** @type {Map<string, CheckResult>} */
  const checked = new Map();
  let checks = 0;
  let generations = 0;

  /** @type {Tool[]} */
  const tools = [
    {
      name: "list_candidates",
      description:
        "List the images in the avatar folder that could fill this role, most likely first (by file name). " +
        "Also returns a contact sheet of their faces when images can be shown.",
      parameters: { type: "object", properties: {}, additionalProperties: false },
      async run() {
        const status = await kit(["status", ctx.config]);
        /** @type {Record<string, string>} */
        const owner = {};
        for (const [r, spec] of Object.entries(status.assigned)) if (r !== ctx.role) owner[/** @type {any} */ (spec).file] = r;
        const files = [...status.unused_images, ...Object.keys(owner), ...Object.values(status.assigned).map((s) => /** @type {any} */ (s).file)]
          .filter((f, i, a) => IMAGE.test(f) && a.indexOf(f) === i && f !== status.base && !(ctx.exclude ?? []).includes(f));
        /** @type {Candidate[]} */
        const candidates = files
          .map((file) => {
            // a file named after another role ("expr_surprised.jpg") is meant for that one
            const namedFor = namedForOther(ctx.role, file);
            return { file, hint: hintScore(ctx.role, file), ...(owner[file] && { assigned_to: owner[file] }), ...(namedFor && { named_for: namedFor }) };
          })
          .sort((a, b) => b.hint - a.hint || Number(!!a.assigned_to) - Number(!!b.assigned_to) || a.file.localeCompare(b.file));
        const lines = candidates.map(
          (c) => `- ${c.file}${c.hint >= 3 ? "  (named after this role)" : c.hint ? "  (name suggests this role)" : ""}${c.named_for ? `  (named after ${c.named_for})` : ""}${c.assigned_to ? `  (already used for ${c.assigned_to})` : ""}`,
        );
        const text = candidates.length
          ? `Candidates for ${ctx.role}:\n${lines.join("\n")}`
          : `No candidate images for ${ctx.role} in the folder.`;
        /** @type {CandidateList} */
        const data = { role: ctx.role, required: ctx.info.required, prompt: ctx.info.prompt, candidates };
        if (!candidates.length || ctx.vision === false) return { text, data };
        const sheet = join(ctx.workDir, `${ctx.role}-candidates.png`);
        await kit(["thumbs", ctx.config, sheet, ...candidates.slice(0, 24).map((c) => c.file)]);
        return { text: `${text}\nThe contact sheet shows the base first, then each candidate's face as drawn.`, images: [{ path: sheet, label: "candidates" }], data };
      },
    },
    {
      name: "check_candidate",
      description:
        `Align one image to the base, cut out its ${ctx.info.region} region and run the automatic checks. ` +
        "Returns ok/problems, measurements and a preview: base | candidate aligned | result. " +
        `Budget: ${ctx.budget.checks} checks for this role.`,
      parameters: {
        type: "object",
        properties: { file: { type: "string", description: "file name from list_candidates" } },
        required: ["file"],
        additionalProperties: false,
      },
      async run({ file }) {
        if (typeof file !== "string" || !file) throw new Error("pass the file name to check");
        file = resolveFile(ctx.config, file);
        const done = checked.get(file);
        if (done) return describeCheck(done, true);
        if (checks >= ctx.budget.checks) {
          throw new Error(`check budget used up (${ctx.budget.checks}). Accept the best candidate that passed, or skip the role.`);
        }
        checks++;
        const preview = join(ctx.workDir, `${ctx.role}-${file.replace(/[^\w.-]+/g, "_")}.png`);
        /** @type {CheckResult} */
        const res = await kit(["check", ctx.config, ctx.role, file, ...(ctx.vision === false ? [] : ["--preview", preview])]);
        checked.set(file, res);
        return describeCheck(res, false);
      },
    },
    {
      name: "accept_candidate",
      description: "Final decision: use this checked image for the role. Only images whose check passed (ok) can be accepted.",
      terminal: true,
      parameters: {
        type: "object",
        properties: {
          file: { type: "string" },
          reason: { type: "string", description: "one sentence: why this image" },
        },
        required: ["file", "reason"],
        additionalProperties: false,
      },
      async run({ file, reason }) {
        file = resolveFile(ctx.config, String(file ?? ""));
        const res = checked.get(file);
        if (!res) throw new Error(`check ${file} with check_candidate before accepting it`);
        if (!res.ok) throw new Error(`${file} failed its checks (${errors(res)}); it can't be used`);
        await kit(["assign", ctx.config, ctx.role, file, "--note", `agent: ${String(reason ?? "").slice(0, 300)}`,
          ...(ctx.by ? ["--by", JSON.stringify(ctx.by)] : [])]);
        return { text: `Accepted ${file} for ${ctx.role}.`, data: { decision: "accept", role: ctx.role, file, reason } };
      },
    },
    {
      name: "skip_role",
      description: ctx.info.required
        ? "Final decision: no usable image for this role. The role is REQUIRED, so the avatar stays incomplete until someone provides one."
        : "Final decision: no usable image for this optional role; the avatar works without it.",
      terminal: true,
      parameters: {
        type: "object",
        properties: { reason: { type: "string", description: "what was wrong with the candidates, or what image is needed" } },
        required: ["reason"],
        additionalProperties: false,
      },
      async run({ reason }) {
        const why = String(reason ?? "").slice(0, 300) || "no usable image";
        // Optional roles are recorded as skipped so later runs don't retry them;
        // required ones stay missing so the next run tries again.
        if (!ctx.info.required) {
          await kit(["skip", ctx.config, ctx.role, "--reason", `agent: ${why}`, ...(ctx.by ? ["--by", JSON.stringify(ctx.by)] : [])]);
        }
        return { text: `Skipped ${ctx.role}.`, data: { decision: "skip", role: ctx.role, reason: why } };
      },
    },
  ];

  if (ctx.generator) {
    const gen = ctx.generator;
    tools.push({
      name: "generate_candidate",
      description:
        `Generate a new image for this role with ${gen.name}: the base image with only the ${ctx.info.region} region redrawn. ` +
        `Describe how that region should look (shape, size, what shows), not the sound: quoted words get drawn as text. Budget: ${ctx.budget.generations} generations. Check the result before accepting it.`,
      parameters: {
        type: "object",
        properties: { prompt: { type: "string", description: `what the ${ctx.info.region} should look like` } },
        required: ["prompt"],
        additionalProperties: false,
      },
      async run({ prompt }) {
        if (generations >= ctx.budget.generations) throw new Error(`generation budget used up (${ctx.budget.generations}).`);
        generations++;
        const full = [ctx.style, imagePrompt(String(prompt || ctx.info.prompt))].filter(Boolean).join(", ");
        const file = await gen.generate({ role: ctx.role, region: ctx.info.region, prompt: full, config: ctx.config, outDir: ctx.config, index: generations });
        return { text: `Generated ${file}. Check it with check_candidate.`, data: { generated: file } };
      },
    });
  }
  if (ctx.askUser) tools.push(askUserTool(ctx.askUser));
  return tools;
}

/**
 * Make a description safe for an image model. Role descriptions name sounds
 * ("as when saying 'oh'"), and image models such as FLUX draw quoted words as
 * text inside the picture; so drop "as when saying ..." clauses and quoted words.
 * @param {string} text
 */
export function imagePrompt(text) {
  return text
    .replace(/,?\s*as (?:when|if) (?:saying|pronouncing)[^,;.]*/gi, "")
    .replace(/(["'‘’“”])[^"'‘’“”]{0,30}\1/g, "")
    .replace(/\s+([,.;])/g, "$1")
    .replace(/\s{2,}/g, " ")
    .replace(/[,;\s]+$/, "")
    .trim();
}

/**
 * @param {CheckResult} res
 * @param {boolean} again
 */
function describeCheck(res, again) {
  const m = res.metrics;
  const problems = res.problems.map((p) => `  - ${p.level}: ${p.message}`).join("\n");
  const keys = ["align_error", "change_ratio", "tone_shift", "leak", "eye_open_ratio", "mouth_open", "teeth"];
  const measured = keys.filter((k) => m[k] !== undefined).map((k) => `${k}=${m[k]}`).join(", ");
  const text =
    `${again ? "(already checked) " : ""}${res.file} for ${res.role}: ${res.ok ? "PASSED" : "FAILED"}` +
    `${res.problems.length ? `\n${problems}` : " with no warnings"}\nmeasurements: ${measured}`;
  return { text, images: res.preview && !again ? [{ path: res.preview, label: `${res.file}: base | candidate | result` }] : [], data: res };
}

/** @param {CheckResult} res */
function errors(res) {
  return res.problems.filter((p) => p.level === "error").map((p) => p.code).join(", ");
}

/**
 * @param {(question: string) => Promise<string>} ask
 * @returns {Tool}
 */
function askUserTool(ask) {
  return {
    name: "ask_user",
    description: "Ask the person running the agent a short question, e.g. when two candidates are equally good. Use sparingly.",
    parameters: { type: "object", properties: { question: { type: "string" } }, required: ["question"], additionalProperties: false },
    async run({ question }) {
      return `The user answered: ${await ask(String(question))}`;
    },
  };
}

/**
 * @typedef {object} ReviewContext
 * @property {string} config
 * @property {string} workDir
 * @property {string[]} roles roles that were built
 * @property {(question: string) => Promise<string>} [askUser]
 * @property {boolean} [vision]
 */

/**
 * Tools for the final look at the built avatar. Flagged roles are redone by the orchestrator.
 * @param {ReviewContext} ctx
 * @returns {{ tools: Tool[], flagged: Map<string, string> }}
 */
export function reviewTools(ctx) {
  mkdirSync(ctx.workDir, { recursive: true });
  /** @type {Map<string, string>} */
  const flagged = new Map();
  /** @type {Tool[]} */
  const tools = [
    {
      name: "view_sheet",
      description: "Show every built layer composited onto the base, labelled with its role.",
      parameters: { type: "object", properties: {}, additionalProperties: false },
      async run() {
        const path = join(ctx.workDir, "review-sheet.png");
        const res = await kit(["sheet", ctx.config, path]);
        return { text: `Contact sheet with tiles: ${res.tiles.join(", ")}.`, images: [{ path, label: "built avatar layers" }], data: res };
      },
    },
    {
      name: "flag_role",
      description: "Mark a role as wrong (shows the wrong thing, ghosting, visible patch). It will be redone without that image.",
      parameters: {
        type: "object",
        properties: { role: { type: "string", enum: ctx.roles }, reason: { type: "string" } },
        required: ["role", "reason"],
        additionalProperties: false,
      },
      async run({ role, reason }) {
        const r = String(role).replace(/^exprm_/, "expr_");
        if (!ctx.roles.includes(r)) throw new Error(`unknown role ${role}; built roles: ${ctx.roles.join(", ")}`);
        flagged.set(r, String(reason ?? ""));
        return `Flagged ${r}.`;
      },
    },
    {
      name: "finish_review",
      description: "Final decision: the review is done (after flagging any wrong roles).",
      terminal: true,
      parameters: { type: "object", properties: { summary: { type: "string" } }, required: ["summary"], additionalProperties: false },
      async run({ summary }) {
        return { text: `Review finished: ${summary}`, data: { flagged: Object.fromEntries(flagged), summary } };
      },
    },
  ];
  if (ctx.askUser) tools.push(askUserTool(ctx.askUser));
  return { tools, flagged };
}

// @ts-check
/**
 * The offline policy for the rules provider: what a careful person would do
 * with only the automatic checks to go on.
 *
 * Role task:
 *   1. list the candidates
 *   2. check them in order (likely names first). Images whose name doesn't suggest
 *      the role are only checked for mouth and eye roles, which the automatic
 *      content checks can judge; expressions and brows need a name hint (or a
 *      vision model). Images named after another role ("expr_surprised.jpg") are
 *      left to that role: an expression's open mouth isn't a speech mouth
 *   3. accept the first one that passes with no warnings, or the image named after
 *      the role if it passes (the person who named it has seen it; warnings are
 *      heuristics, so a passing own-name file beats a cleaner-measuring stranger);
 *      once the candidates or
 *      the check budget run out, accept the best that passed (fewest warnings,
 *      then lowest alignment error) -- except for an optional role, where a
 *      stranger with warnings is worse than none (a missing L falls back to C)
 *   4. if none passed and a generator is available, generate and check new ones
 *   5. otherwise skip, saying why the candidates failed
 * Review task: it can't see images, so it finishes and relies on the checks.
 */

/**
 * @typedef {import("../providers/rules.js").Policy} Policy
 * @typedef {import("../providers/rules.js").RulesMessage} RulesMessage
 * @typedef {import("../core/index.js").ToolResult} ToolResult
 * @typedef {import("./tools.js").Candidate} Candidate
 * @typedef {import("./tools.js").CheckResult} CheckResult
 */

/** @type {Policy} */
export function avatarPolicy({ messages, tools }) {
  if (tools.has("finish_review")) {
    return { calls: [{ name: "finish_review", arguments: { summary: "rules provider: no image judgement, relying on the automatic checks" } }] };
  }
  if (!tools.has("accept_candidate")) return { text: "The rules provider has no policy for this task." };

  const results = messages.flatMap((m) => (m.role === "tool" ? m.results : []));
  const list = /** @type {import("./tools.js").CandidateList | undefined} */ (
    results.findLast((r) => r.name === "list_candidates" && !r.isError)?.data
  );
  if (!list) return { calls: [{ name: "list_candidates", arguments: {} }] };

  /** @type {CheckResult[]} */
  const checks = results.filter((r) => r.name === "check_candidate" && !r.isError).map((r) => /** @type {CheckResult} */ (r.data));
  const checkedFiles = new Set(checks.map((c) => c.file));
  const outOfChecks = results.some((r) => r.name === "check_candidate" && r.isError && r.content.includes("budget"));
  const generated = results.filter((r) => r.name === "generate_candidate" && !r.isError).map((r) => /** @type {{ generated: string }} */ (r.data).generated);
  const outOfGenerations = results.some((r) => r.name === "generate_candidate" && r.isError);
  const failedAccept = results.findLast((r) => r.name === "accept_candidate" && r.isError);
  if (failedAccept) return { calls: [{ name: "skip_role", arguments: { reason: `accepting failed: ${failedAccept.content}` } }] };

  const measurable = /^(mouth|eyes)_/.test(list.role);
  const passed = checks.filter((c) => c.ok);
  const warnings = (/** @type {CheckResult} */ c) => c.problems.filter((p) => p.level === "warn").length;
  const clean = passed.find((c) => warnings(c) === 0);
  if (clean) return accept(clean, "passed every check with no warnings");
  const ownNames = new Set(list.candidates.filter((c) => c.hint >= 3).map((c) => c.file));
  const own = passed.find((c) => ownNames.has(c.file));
  if (own) {
    const warns = own.problems.filter((p) => p.level === "warn").map((p) => p.code).join(", ");
    return accept(own, `named after the role and passed the checks; warnings: ${warns}`);
  }

  if (!outOfChecks) {
    const queue = [
      ...generated,
      ...list.candidates.filter((c) => c.hint > 0 || (measurable && !c.assigned_to && !c.named_for)).map((c) => c.file),
    ].filter((f) => !checkedFiles.has(f));
    if (queue.length) return { calls: [{ name: "check_candidate", arguments: { file: queue[0] } }] };
  }

  if (passed.length) {
    const best = [...passed].sort((a, b) => warnings(a) - warnings(b) || num(a.metrics.align_error) - num(b.metrics.align_error))[0];
    const warns = best.problems.filter((p) => p.level === "warn").map((p) => p.code).join(", ");
    if (list.required || generated.includes(best.file)) return accept(best, `best of ${checks.length} checked; warnings: ${warns}`);
  }

  if (tools.has("generate_candidate") && !outOfGenerations && !outOfChecks) {
    return { calls: [{ name: "generate_candidate", arguments: { prompt: list.prompt } }] };
  }

  const closest = passed.length
    ? [...passed].sort((a, b) => warnings(a) - warnings(b) || num(a.metrics.align_error) - num(b.metrics.align_error))[0]
    : null;
  const reason = closest
    ? `no image of its own; the closest, ${closest.file}, passed only with warnings (${closest.problems.filter((p) => p.level === "warn").map((p) => p.code).join(", ")}), and a wrong image is worse than none for an optional role`
    : checks.length
    ? `no candidate passed: ${checks.map((c) => `${c.file} (${c.problems.filter((p) => p.level === "error").map((p) => p.code).join(", ")})`).join("; ")}`
    : measurable
      ? "no candidate images left to check"
      : "no image is named like this role; the rules provider can't judge expressions by eye (name the file after the role, or use a vision model)";
  return { calls: [{ name: "skip_role", arguments: { reason } }] };
}

/**
 * @param {CheckResult} c
 * @param {string} reason
 */
function accept(c, reason) {
  return { calls: [{ name: "accept_candidate", arguments: { file: c.file, reason } }] };
}

/** @param {unknown} v */
function num(v) {
  return typeof v === "number" ? v : Infinity;
}

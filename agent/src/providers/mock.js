// @ts-check
/**
 * A scripted provider for tests: replays a fixed list of turns, then answers "done".
 * Each script entry is a reply, or a function of the history returning one.
 */

import { RulesAgent } from "./rules.js";

/**
 * @typedef {import("../core/index.js").AgentOptions} AgentOptions
 * @typedef {import("./rules.js").Policy} Policy
 * @typedef {ReturnType<Policy> | Policy} ScriptStep
 */

export class MockAgent extends RulesAgent {
  /** @type {string | undefined} */
  static defaultModel = "mock";

  /** @param {AgentOptions} options */
  constructor(options) {
    const script = /** @type {ScriptStep[]} */ ([...(/** @type {any} */ (options.settings?.script) ?? [])]);
    /** @type {Policy} */
    const policy = (state) => {
      const step = script.shift();
      if (step === undefined) return { text: "(mock) done" };
      return typeof step === "function" ? step(state) : step;
    };
    super({ ...options, settings: { ...options.settings, policy } });
  }
}

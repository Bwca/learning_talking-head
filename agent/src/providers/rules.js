// @ts-check
/**
 * An offline "model": a policy function written in code decides each turn.
 *
 * It works through the same Agent loop and tools as a real model, so the whole
 * flow (tools, retries, terminal decisions, logging) runs with no model server.
 * The policy reads the structured `data` of tool results, not their text.
 * The avatar policy lives in ../avatar/rules-policy.js.
 */

import { Agent } from "../core/index.js";

/**
 * @typedef {import("../core/index.js").AgentOptions} AgentOptions
 * @typedef {import("../core/index.js").ImageRef} ImageRef
 * @typedef {import("../core/index.js").ToolResult} ToolResult
 * @typedef {import("../core/index.js").Turn} Turn
 * @typedef {import("../core/index.js").Tool} Tool
 * @typedef {{ role: "user", text: string } | { role: "assistant", turn: Turn } | { role: "tool", results: ToolResult[] }} RulesMessage
 * @typedef {{ name: string, arguments: Record<string, unknown> }} Call
 * @typedef {(state: { messages: RulesMessage[], tools: Map<string, Tool> }) => { text?: string, calls?: Call[] }} Policy
 */

export class RulesAgent extends Agent {
  /** @type {string | undefined} */
  static defaultModel = "rules";

  /** @param {AgentOptions} options */
  constructor(options) {
    super(options);
    /** @type {RulesMessage[]} */
    this.messages = [];
    const policy = /** @type {Policy | undefined} */ (this.settings.policy);
    if (typeof policy !== "function") throw new Error("The rules provider needs a policy (settings.policy).");
    this.policy = policy;
  }

  /** @param {string} text */
  addUserMessage(text) {
    this.messages.push({ role: "user", text });
  }

  /** @returns {Promise<Turn>} */
  async callModel() {
    const { text = "", calls = [] } = this.policy({ messages: this.messages, tools: this.tools });
    /** @type {Turn} */
    const turn = { text, toolCalls: calls.map((c, i) => ({ id: `rules_${this.messages.length}_${i}`, ...c })) };
    this.messages.push({ role: "assistant", turn });
    return turn;
  }

  /** @param {ToolResult[]} results */
  addToolResults(results) {
    this.messages.push({ role: "tool", results });
  }
}

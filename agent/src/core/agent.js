// @ts-check
/**
 * The abstract Agent: the agent loop, written once for every provider.
 *
 * Nothing in this file mentions a specific provider. Each provider extends
 * `Agent` and implements three hooks that translate between the domain model
 * (./types.js) and its own API format.
 */

/**
 * @typedef {import("./types.js").AgentOptions} AgentOptions
 * @typedef {import("./types.js").ImageRef} ImageRef
 * @typedef {import("./types.js").RunHooks} RunHooks
 * @typedef {import("./types.js").RunResult} RunResult
 * @typedef {import("./types.js").Tool} Tool
 * @typedef {import("./types.js").ToolCall} ToolCall
 * @typedef {import("./types.js").ToolResult} ToolResult
 * @typedef {import("./types.js").Turn} Turn
 */

/** How often to remind a model that answered in text instead of finishing with a terminal tool. */
const MAX_REMINDERS = 2;

/** @abstract */
export class Agent {
  /** @param {AgentOptions} options */
  constructor({ model, tools, system = "", maxTurns = 16, vision = true, settings = {} }) {
    if (new.target === Agent) throw new TypeError("Agent is abstract; use a provider subclass.");
    this.model = model;
    /** @type {Map<string, Tool>} */
    this.tools = new Map(tools.map((tool) => [tool.name, tool]));
    this.system = system;
    this.maxTurns = maxTurns;
    this.vision = vision;
    this.settings = settings;
    /**
     * Conversation history in the provider's own format. Only the subclass
     * reads or writes the entries.
     * @type {unknown[]}
     */
    this.messages = [];
  }

  // --- Hooks: each provider implements these three ------------------------

  /**
   * Append a user message (with optional images) to this.messages.
   * @abstract
   * @param {string} text
   * @param {ImageRef[]} [images]
   * @returns {void}
   */
  addUserMessage(text, images) {
    throw new Error(`${this.constructor.name} must implement addUserMessage()`);
  }

  /**
   * Send this.messages to the model, append its reply, return it as a Turn.
   * @abstract
   * @returns {Promise<Turn>}
   */
  async callModel() {
    throw new Error(`${this.constructor.name} must implement callModel()`);
  }

  /**
   * Append the tool results (including their images) to this.messages.
   * @abstract
   * @param {ToolResult[]} results
   * @returns {void}
   */
  addToolResults(results) {
    throw new Error(`${this.constructor.name} must implement addToolResults()`);
  }

  // --- The loop, shared by every provider ---------------------------------

  /** Names of the tools that end a run. */
  get terminalTools() {
    return [...this.tools.values()].filter((t) => t.terminal).map((t) => t.name);
  }

  /**
   * Give the model a task and let it use tools until it finishes.
   *
   * If the agent has terminal tools, the task is only finished when one of them
   * succeeds; a plain text answer gets a reminder (up to MAX_REMINDERS times).
   * Tools run one after another, in the order the model asked, because they
   * change shared state (files, avatar.json).
   *
   * History is kept between calls, so calling run() again continues the same
   * conversation.
   *
   * @param {string} task
   * @param {{ images?: ImageRef[] } & RunHooks} [options]
   * @returns {Promise<RunResult>}
   */
  async run(task, { images, onToolCall, onTurn } = {}) {
    this.addUserMessage(task, images);
    const terminal = this.terminalTools;
    let reminders = 0;
    for (let i = 1; i <= this.maxTurns; i++) {
      const turn = await this.callModel();
      onTurn?.(turn);
      if (turn.toolCalls.length === 0) {
        if (terminal.length > 0 && reminders < MAX_REMINDERS) {
          reminders++;
          this.addUserMessage(`You haven't finished the task. Use the tools, and finish by calling one of: ${terminal.join(", ")}.`);
          continue;
        }
        return { reason: "answer", text: turn.text, final: null, turns: i };
      }
      /** @type {ToolResult[]} */
      const results = [];
      for (const call of turn.toolCalls) {
        const result = await this.#execute(call);
        results.push(result);
        onToolCall?.(call, result);
        if (result.stop) break; // ignore anything the model queued after its final decision
      }
      // every call needs an answer in the history, even the ones skipped after a stop
      for (const call of turn.toolCalls.slice(results.length)) {
        results.push(toolResult(call, "Not run: the task was already finished.", { isError: true }));
      }
      this.addToolResults(results);
      const final = results.find((r) => r.stop);
      if (final) return { reason: "stop", text: final.content, final, turns: i };
    }
    return { reason: "max_turns", text: `(stopped after ${this.maxTurns} turns without finishing)`, final: null, turns: this.maxTurns };
  }

  /**
   * @param {ToolCall} call
   * @returns {Promise<ToolResult>}
   */
  async #execute(call) {
    const tool = this.tools.get(call.name);
    if (!tool) {
      return toolResult(call, `Error: no tool named '${call.name}'. Available: ${[...this.tools.keys()].join(", ")}.`, { isError: true });
    }
    try {
      const out = await tool.run(call.arguments);
      if (typeof out === "string") return toolResult(call, out, { stop: !!tool.terminal });
      return toolResult(call, out.text, { images: out.images, data: out.data, stop: !!tool.terminal });
    } catch (e) {
      // Report the failure to the model so it can retry or change course.
      const message = e instanceof Error ? e.message : String(e);
      return toolResult(call, `Error: ${message}`, { isError: true });
    }
  }
}

/**
 * @param {ToolCall} call
 * @param {string} content
 * @param {{ isError?: boolean, images?: ImageRef[], data?: unknown, stop?: boolean }} [extra]
 * @returns {ToolResult}
 */
function toolResult(call, content, { isError = false, images = [], data, stop = false } = {}) {
  return { callId: call.id, name: call.name, content, isError, images, data, stop: stop && !isError };
}

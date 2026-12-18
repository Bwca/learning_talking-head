// @ts-check
/**
 * The domain model: the provider-neutral vocabulary every layer shares.
 *
 * Same shape as a plain tool-calling agent, plus two things this project needs:
 * images (tools return previews the model should look at) and terminal tools
 * (calling one ends the task, e.g. "accept this candidate").
 *
 * This file only declares types (JSDoc typedefs) and has no runtime code.
 */

/**
 * An image on disk, attached to a message or tool result.
 * @typedef {object} ImageRef
 * @property {string} path
 * @property {string} [label] Short caption shown to the model next to the image
 */

/**
 * What a tool's run() returns: plain text, or text plus images and structured data.
 * `data` is for code (the rules provider, the orchestrator); models only see `text`.
 * @typedef {string | { text: string, images?: ImageRef[], data?: unknown }} ToolOutput
 */

/**
 * A function plus the description a model needs to call it.
 * @typedef {object} Tool
 * @property {string} name
 * @property {string} description
 * @property {Record<string, unknown>} parameters JSON Schema for the arguments; every provider accepts this
 * @property {(args: any) => ToolOutput | Promise<ToolOutput>} run
 * @property {boolean} [terminal] A successful call ends the run (the task's final decision)
 */

/**
 * The model asking to run one tool.
 * @typedef {object} ToolCall
 * @property {string} id Lets the provider match a result to its call
 * @property {string} name
 * @property {Record<string, unknown>} arguments Always a parsed object
 */

/**
 * The outcome of running one ToolCall, ready to send back to the model.
 * @typedef {object} ToolResult
 * @property {string} callId
 * @property {string} name The tool that ran
 * @property {string} content
 * @property {boolean} isError
 * @property {ImageRef[]} images
 * @property {unknown} [data]
 * @property {boolean} stop A terminal tool succeeded
 */

/**
 * One reply from the model, in neutral form.
 * @typedef {object} Turn
 * @property {string} text
 * @property {ToolCall[]} toolCalls Empty means the model is done and `text` is the answer
 */

/**
 * @typedef {object} AgentOptions
 * @property {string} model
 * @property {Tool[]} tools
 * @property {string} [system]
 * @property {number} [maxTurns]
 * @property {boolean} [vision] Send images to the model (default true). Off for text-only models.
 * @property {Record<string, unknown>} [settings] Provider-specific extras (base URL, temperature, ...)
 */

/**
 * How a run ended.
 *  - "stop":      a terminal tool succeeded; `final` is its result
 *  - "answer":    the model replied without tool calls
 *  - "max_turns": the turn budget ran out
 * @typedef {object} RunResult
 * @property {"stop" | "answer" | "max_turns"} reason
 * @property {string} text The model's last text, or the terminal tool's output
 * @property {ToolResult | null} final
 * @property {number} turns
 */

/**
 * Optional callbacks for progress output and logging.
 * @typedef {object} RunHooks
 * @property {(call: ToolCall, result: ToolResult) => void} [onToolCall]
 * @property {(turn: Turn) => void} [onTurn]
 */

export {};

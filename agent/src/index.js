// @ts-check
/** Public API. */
export { Agent } from "./core/index.js";
export { createAgent, isProviderName, PROVIDERS } from "./factory.js";
export { buildAvatar } from "./avatar/index.js";

/**
 * @typedef {import("./core/index.js").Tool} Tool
 * @typedef {import("./core/index.js").ToolCall} ToolCall
 * @typedef {import("./core/index.js").ToolResult} ToolResult
 * @typedef {import("./core/index.js").RunResult} RunResult
 * @typedef {import("./factory.js").ProviderName} ProviderName
 */

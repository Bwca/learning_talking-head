// @ts-check
/**
 * Any server that speaks the OpenAI chat-completions API: Ollama, llama.cpp's
 * llama-server, vLLM, LocalAI, ... Plain fetch, no SDK.
 *
 * Images: the API has no images in "tool" messages, so images returned by tools
 * are sent in one user message right after the tool results, as data URLs.
 */

import { Agent, readImage } from "../core/index.js";

/**
 * @typedef {import("../core/index.js").AgentOptions} AgentOptions
 * @typedef {import("../core/index.js").ImageRef} ImageRef
 * @typedef {import("../core/index.js").ToolResult} ToolResult
 * @typedef {import("../core/index.js").Turn} Turn
 * @typedef {{ type: "text", text: string } | { type: "image_url", image_url: { url: string } }} Part
 * @typedef {{ id: string, type: "function", function: { name: string, arguments: string } }} WireToolCall
 * @typedef {{ role: "system" | "user", content: string | Part[] }
 *   | { role: "assistant", content: string, tool_calls?: WireToolCall[] }
 *   | { role: "tool", tool_call_id: string, content: string }} Message
 */

export class OpenAICompatibleAgent extends Agent {
  /** No default: the model depends on the server. @type {string | undefined} */
  static defaultModel = undefined;

  /** @param {AgentOptions} options */
  constructor(options) {
    super(options);
    /** @type {Message[]} */
    this.messages = [];
    if (this.system) this.messages.push({ role: "system", content: this.system });
    this.toolSpecs = options.tools.map((t) => ({
      type: "function",
      function: { name: t.name, description: t.description, parameters: t.parameters },
    }));
    this.calls = 0;
  }

  /** @returns {string} */
  baseURL() {
    const url = /** @type {string | undefined} */ (this.settings.baseURL) ?? process.env.AGENT_BASE_URL;
    if (!url) throw new Error("Set the server URL with --base-url or AGENT_BASE_URL (e.g. http://localhost:8080/v1).");
    return url.replace(/\/+$/, "");
  }

  /** @returns {string} */
  apiKey() {
    return /** @type {string | undefined} */ (this.settings.apiKey) ?? process.env.AGENT_API_KEY ?? "none";
  }

  /**
   * @param {string} text
   * @param {ImageRef[]} [images]
   */
  addUserMessage(text, images = []) {
    this.messages.push({ role: "user", content: images.length ? [{ type: "text", text }, ...this.#imageParts(images)] : text });
  }

  /** @returns {Promise<Turn>} */
  async callModel() {
    const keep = /** @type {number} */ (this.settings.keepImages ?? 2);
    const body = {
      model: this.model,
      messages: pruneImages(this.messages, keep),
      ...(this.toolSpecs.length > 0 && { tools: this.toolSpecs }),
      ...(this.settings.temperature !== undefined && { temperature: this.settings.temperature }),
    };
    const res = await fetch(`${this.baseURL()}/chat/completions`, {
      method: "POST",
      headers: { "content-type": "application/json", authorization: `Bearer ${this.apiKey()}` },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(/** @type {number} */ (this.settings.timeoutMs ?? 15 * 60_000)),
    });
    if (!res.ok) throw new Error(`${this.baseURL()} answered ${res.status}: ${(await res.text()).slice(0, 300)}`);
    const data = await res.json();
    const message = data.choices?.[0]?.message ?? {};
    /** @type {WireToolCall[]} */
    let calls = (message.tool_calls ?? []).filter((/** @type {any} */ c) => c.type === "function" || c.function);
    let text = message.content ?? "";
    // Small local models sometimes write the call as JSON text instead of using the tool API.
    if (calls.length === 0) {
      const inline = parseInlineCall(text, this.tools);
      if (inline) {
        calls = [inline];
        text = "";
      }
    }
    calls = calls.map((c) => ({ ...c, type: "function", id: c.id || `call_${++this.calls}` }));
    this.messages.push({ role: "assistant", content: text, ...(calls.length > 0 && { tool_calls: calls }) });
    return {
      text,
      toolCalls: calls.map((c) => ({ id: c.id, name: c.function.name, arguments: parseArgs(c.function.arguments) })),
    };
  }

  /** @param {ToolResult[]} results */
  addToolResults(results) {
    // No error flag in this API: the "Error: ..." text is how the model finds out.
    for (const r of results) {
      const note = r.images.length && !this.vision ? "\n(images were attached, but this model can't see them)" : "";
      this.messages.push({ role: "tool", tool_call_id: r.callId, content: r.content + note });
    }
    const images = this.vision ? results.flatMap((r) => r.images) : [];
    if (images.length) {
      this.messages.push({ role: "user", content: [{ type: "text", text: "Images returned by the tools above:" }, ...this.#imageParts(images)] });
    }
  }

  /**
   * @param {ImageRef[]} images
   * @returns {Part[]}
   */
  #imageParts(images) {
    if (!this.vision) return [{ type: "text", text: `(${images.length} image(s) not shown: this model can't see images)` }];
    return images.flatMap((img) => {
      const { mime, base64 } = readImage(img.path);
      /** @type {Part[]} */
      const parts = [{ type: "image_url", image_url: { url: `data:${mime};base64,${base64}` } }];
      return img.label ? [{ type: "text", text: img.label }, ...parts] : parts;
    });
  }
}

/** Ollama's OpenAI-compatible endpoint, with its usual local address as the default. */
export class OllamaAgent extends OpenAICompatibleAgent {
  /** A FOSS (Apache-2.0) vision model; see docs/agent.md for alternatives. */
  static defaultModel = "qwen2.5vl:7b";

  baseURL() {
    const url = /** @type {string | undefined} */ (this.settings.baseURL) ?? process.env.OLLAMA_BASE_URL ?? "http://localhost:11434/v1";
    return url.replace(/\/+$/, "");
  }
}

/**
 * Keep only the images of the last `keep` messages that have any; older ones
 * become a short text note. Vision models on CPU slow down a lot with every
 * image in the context, and old previews are rarely needed.
 * @param {Message[]} messages
 * @param {number} keep
 * @returns {Message[]}
 */
export function pruneImages(messages, keep) {
  let seen = 0;
  const out = [...messages];
  for (let i = out.length - 1; i >= 0; i--) {
    const m = out[i];
    if (!Array.isArray(m.content) || !m.content.some((p) => p.type === "image_url")) continue;
    if (++seen <= keep) continue;
    const parts = /** @type {Part[]} */ (m.content);
    out[i] = { ...m, role: /** @type {"user"} */ (m.role), content: parts.map((p) => (p.type === "image_url" ? { type: "text", text: "(earlier image removed)" } : p)) };
  }
  return out;
}

/**
 * Invalid or empty JSON becomes {}, which yields a readable error from the tool.
 * @param {string | Record<string, unknown> | undefined} raw
 * @returns {Record<string, unknown>}
 */
export function parseArgs(raw) {
  if (raw && typeof raw === "object") return raw;
  try {
    const args = JSON.parse(raw || "{}");
    return args && typeof args === "object" && !Array.isArray(args) ? args : {};
  } catch {
    return {};
  }
}

/**
 * A reply that is only `{"name": "<tool>", "arguments": {...}}` (optionally in a
 * code fence) is treated as a tool call.
 * @param {string} text
 * @param {Map<string, unknown>} tools
 * @returns {WireToolCall | null}
 */
export function parseInlineCall(text, tools) {
  const m = text.trim().match(/^(?:```(?:json)?\s*)?(\{[\s\S]*\})(?:\s*```)?$/);
  if (!m) return null;
  try {
    const obj = JSON.parse(m[1]);
    const name = obj.name ?? obj.tool ?? obj.function?.name;
    const args = obj.arguments ?? obj.parameters ?? obj.function?.arguments ?? {};
    if (typeof name !== "string" || !tools.has(name)) return null;
    return { id: "", type: "function", function: { name, arguments: typeof args === "string" ? args : JSON.stringify(args) } };
  } catch {
    return null;
  }
}

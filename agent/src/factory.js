// @ts-check
/**
 * The factory: turns a provider name into a ready-to-use Agent.
 *
 * This is the only module that knows the full list of providers.
 */

import { MockAgent, OllamaAgent, OpenAICompatibleAgent, RulesAgent } from "./providers/index.js";

/**
 * @typedef {import("./core/index.js").Agent} Agent
 * @typedef {import("./core/index.js").AgentOptions} AgentOptions
 */

// To add a provider: write an Agent subclass in providers/ and register it here.
export const PROVIDERS = {
  rules: RulesAgent,
  ollama: OllamaAgent,
  "openai-compatible": OpenAICompatibleAgent,
  mock: MockAgent,
};

/** @typedef {keyof typeof PROVIDERS} ProviderName */

/**
 * @param {string} name
 * @returns {name is ProviderName}
 */
export function isProviderName(name) {
  return Object.hasOwn(PROVIDERS, name);
}

/**
 * Build an agent for `provider`, using its default model unless `model` is given.
 * @param {string} provider
 * @param {Omit<AgentOptions, "model"> & { model?: string }} options
 * @returns {Agent}
 */
export function createAgent(provider, options) {
  if (!isProviderName(provider)) {
    throw new Error(`Unknown provider '${provider}'. Choose from: ${Object.keys(PROVIDERS).join(", ")}.`);
  }
  const AgentClass = PROVIDERS[provider];
  const model = options.model ?? AgentClass.defaultModel;
  if (!model) throw new Error(`Provider '${provider}' has no default model; pass one with --model.`);
  return new AgentClass({ ...options, model });
}

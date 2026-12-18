// @ts-check
import assert from "node:assert/strict";
import { test } from "node:test";
import { createAgent } from "../src/index.js";

/** @typedef {import("../src/index.js").Tool} Tool */

/** @type {Tool[]} */
const tools = [
  { name: "echo", description: "", parameters: {}, run: ({ text }) => `echo: ${text}` },
  { name: "boom", description: "", parameters: {}, run: () => { throw new Error("it broke"); } },
  { name: "done", description: "", parameters: {}, terminal: true, run: ({ answer }) => ({ text: `final ${answer}`, data: { answer } }) },
];

/** @param {any[]} script @param {Partial<import("../src/core/types.js").AgentOptions>} [extra] */
const mock = (script, extra = {}) => createAgent("mock", { tools, settings: { script }, ...extra });

test("a terminal tool ends the run and returns its result", async () => {
  const agent = mock([{ calls: [{ name: "echo", arguments: { text: "hi" } }] }, { calls: [{ name: "done", arguments: { answer: 42 } }] }]);
  /** @type {string[]} */
  const seen = [];
  const res = await agent.run("task", { onToolCall: (c, r) => seen.push(`${c.name}:${r.content}`) });
  assert.equal(res.reason, "stop");
  assert.equal(res.turns, 2);
  assert.deepEqual(res.final?.data, { answer: 42 });
  assert.deepEqual(seen, ["echo:echo: hi", "done:final 42"]);
});

test("tool errors go back to the model instead of throwing", async () => {
  const agent = mock([{ calls: [{ name: "boom", arguments: {} }, { name: "nope", arguments: {} }] }, { calls: [{ name: "done", arguments: {} }] }]);
  /** @type {import("../src/index.js").ToolResult[]} */
  const results = [];
  await agent.run("task", { onToolCall: (_c, r) => results.push(r) });
  assert.equal(results[0].isError, true);
  assert.equal(results[0].content, "Error: it broke");
  assert.match(results[1].content, /no tool named 'nope'/);
  assert.equal(results[0].stop, false);
});

test("a text answer gets reminders while terminal tools exist", async () => {
  const agent = mock([{ text: "I think it's fine" }, { calls: [{ name: "done", arguments: { answer: 1 } }] }]);
  const res = await agent.run("task");
  assert.equal(res.reason, "stop");
  const reminder = /** @type {any[]} */ (agent.messages).find((m, i) => i > 0 && m.role === "user");
  assert.match(reminder.text, /finish by calling one of: done/);
});

test("after the reminders run out, the text answer ends the run", async () => {
  const agent = mock([{ text: "a" }, { text: "b" }, { text: "c" }]);
  const res = await agent.run("task");
  assert.deepEqual([res.reason, res.text, res.turns], ["answer", "c", 3]);
});

test("calls queued after a terminal call are not run, but answered", async () => {
  let ran = false;
  const agent = createAgent("mock", {
    tools: [...tools, { name: "side", description: "", parameters: {}, run: () => { ran = true; return "x"; } }],
    settings: { script: [{ calls: [{ name: "done", arguments: {} }, { name: "side", arguments: {} }] }] },
  });
  const res = await agent.run("task");
  assert.equal(res.reason, "stop");
  assert.equal(ran, false);
  const last = /** @type {any[]} */ (agent.messages).at(-1);
  assert.equal(last.results.length, 2);
  assert.match(last.results[1].content, /Not run/);
});

test("the turn budget is enforced", async () => {
  const loop = Array.from({ length: 10 }, () => ({ calls: [{ name: "echo", arguments: { text: "again" } }] }));
  const res = await mock(loop, { maxTurns: 3 }).run("task");
  assert.equal(res.reason, "max_turns");
  assert.equal(res.turns, 3);
});

test("the factory rejects unknown providers and missing models", () => {
  assert.throws(() => createAgent("nope", { tools }), /Unknown provider/);
  assert.throws(() => createAgent("openai-compatible", { tools }), /no default model/);
  assert.throws(() => createAgent("rules", { tools }), /needs a policy/);
});

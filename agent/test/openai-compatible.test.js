// @ts-check
import assert from "node:assert/strict";
import { writeFileSync, mkdtempSync } from "node:fs";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { createAgent } from "../src/index.js";
import { parseInlineCall, pruneImages } from "../src/providers/openai-compatible.js";

const dir = mkdtempSync(join(tmpdir(), "agent-test-"));
const png = join(dir, "p.png");
writeFileSync(png, Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==", "base64"));

/**
 * A fake chat-completions server that replays replies and records requests.
 * @param {any[]} replies
 */
async function fakeServer(replies) {
  /** @type {any[]} */
  const requests = [];
  const server = createServer((req, res) => {
    let body = "";
    req.on("data", (c) => (body += c));
    req.on("end", () => {
      requests.push({ url: req.url, auth: req.headers.authorization, body: JSON.parse(body) });
      res.setHeader("content-type", "application/json");
      res.end(JSON.stringify({ choices: [{ message: replies.shift() }] }));
    });
  });
  await new Promise((r) => server.listen(0, "127.0.0.1", () => r(null)));
  const port = /** @type {import("node:net").AddressInfo} */ (server.address()).port;
  return { requests, baseURL: `http://127.0.0.1:${port}/v1`, close: () => server.close() };
}

/** @type {import("../src/index.js").Tool[]} */
const tools = [
  { name: "look", description: "returns a picture", parameters: { type: "object", properties: {} }, run: () => ({ text: "here", images: [{ path: png, label: "pic" }] }) },
  { name: "finish", description: "", parameters: { type: "object", properties: {} }, terminal: true, run: () => "ok" },
];

test("tools, tool results and images are sent in the OpenAI format", async () => {
  const srv = await fakeServer([
    { content: "", tool_calls: [{ id: "c1", type: "function", function: { name: "look", arguments: "{}" } }] },
    { content: "", tool_calls: [{ id: "c2", type: "function", function: { name: "finish", arguments: "not json" } }] },
  ]);
  try {
    const agent = createAgent("openai-compatible", { model: "m", tools, system: "sys", settings: { baseURL: srv.baseURL, apiKey: "k" } });
    const res = await agent.run("go");
    assert.equal(res.reason, "stop");
    const [first, second] = srv.requests;
    assert.equal(first.url, "/v1/chat/completions");
    assert.equal(first.auth, "Bearer k");
    assert.equal(first.body.model, "m");
    assert.deepEqual(first.body.messages.map((/** @type {any} */ m) => m.role), ["system", "user"]);
    assert.equal(first.body.tools[0].function.name, "look");
    const msgs = second.body.messages;
    assert.deepEqual(msgs.map((/** @type {any} */ m) => m.role), ["system", "user", "assistant", "tool", "user"]);
    assert.equal(msgs[3].tool_call_id, "c1");
    const parts = msgs[4].content;
    assert.equal(parts[1].text, "pic");
    assert.match(parts[2].image_url.url, /^data:image\/png;base64,/);
  } finally {
    srv.close();
  }
});

test("without vision, images are replaced by a note", async () => {
  const srv = await fakeServer([
    { content: "", tool_calls: [{ id: "c1", type: "function", function: { name: "look", arguments: "{}" } }] },
    { content: "", tool_calls: [{ id: "c2", type: "function", function: { name: "finish", arguments: "{}" } }] },
  ]);
  try {
    const agent = createAgent("openai-compatible", { model: "m", tools, vision: false, settings: { baseURL: srv.baseURL } });
    await agent.run("go");
    const msgs = srv.requests[1].body.messages;
    assert.equal(msgs.length, 3);
    assert.match(msgs[2].content, /can't see them/);
  } finally {
    srv.close();
  }
});

test("a tool call written as JSON text is recognised", async () => {
  const srv = await fakeServer([{ content: '```json\n{"name": "finish", "arguments": {}}\n```' }]);
  try {
    const agent = createAgent("ollama", { tools, settings: { baseURL: srv.baseURL } });
    const res = await agent.run("go");
    assert.equal(res.reason, "stop");
    assert.equal(srv.requests[0].body.model, "qwen2.5vl:7b");
  } finally {
    srv.close();
  }
});

test("server errors surface with the status", async () => {
  const server = createServer((_req, res) => { res.statusCode = 404; res.end("model not found"); });
  await new Promise((r) => server.listen(0, "127.0.0.1", () => r(null)));
  const port = /** @type {import("node:net").AddressInfo} */ (server.address()).port;
  try {
    const agent = createAgent("openai-compatible", { model: "m", tools, settings: { baseURL: `http://127.0.0.1:${port}/v1` } });
    await assert.rejects(agent.run("go"), /404: model not found/);
  } finally {
    server.close();
  }
});

test("pruneImages keeps only the newest image messages", () => {
  const img = (/** @type {string} */ n) => ({ role: /** @type {const} */ ("user"), content: [{ type: /** @type {const} */ ("text"), text: n }, { type: /** @type {const} */ ("image_url"), image_url: { url: n } }] });
  const out = pruneImages([img("a"), { role: "user", content: "x" }, img("b"), img("c")], 2);
  assert.equal(/** @type {any} */ (out[0].content)[1].text, "(earlier image removed)");
  assert.equal(/** @type {any} */ (out[2].content)[1].type, "image_url");
  assert.equal(/** @type {any} */ (out[3].content)[1].type, "image_url");
});

test("parseInlineCall ignores unknown tools and prose", () => {
  const known = new Map([["finish", {}]]);
  assert.equal(parseInlineCall("I will call finish now", known), null);
  assert.equal(parseInlineCall('{"name": "other", "arguments": {}}', known), null);
  assert.equal(parseInlineCall('{"name": "finish", "arguments": {"a": 1}}', known)?.function.arguments, '{"a":1}');
});

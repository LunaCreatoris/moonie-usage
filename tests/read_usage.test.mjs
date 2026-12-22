// The usage reader: the options it passes to the SDK and how it picks the report.
// Runs with `node --test`, through `just test`, against a fake SDK query.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { readUsage, usageOptions } from "../sdk/read_usage.mjs";

function fakeQuery(messages, seen, accountInfo) {
  return (call) => {
    seen.push(call);
    const stream = (async function* stream() {
      yield* messages;
    })();
    if (accountInfo) {
      stream.accountInfo = accountInfo;
    }
    return stream;
  };
}

test("a reading never leaves a session transcript behind", () => {
  assert.equal(usageOptions("/tmp/x").persistSession, false);
});

test("a reading loads no settings, no tools and takes one turn at most", () => {
  const options = usageOptions("/tmp/x");
  assert.deepEqual(options.settingSources, []);
  assert.deepEqual(options.allowedTools, []);
  assert.equal(options.maxTurns, 1);
  assert.equal(options.cwd, "/tmp/x");
});

test("the /usage command is sent with those options", async () => {
  const seen = [];
  await readUsage(fakeQuery([], seen), "/tmp/x");
  assert.equal(seen[0].prompt, "/usage");
  assert.deepEqual(seen[0].options, usageOptions("/tmp/x"));
});

test("the report and the cost are taken from the stream", async () => {
  const report = { rate_limits: { limits: [] } };
  const messages = [
    { type: "system", subtype: "init" },
    { type: "assistant", message: { model: "<synthetic>" }, usage_report: report },
    { type: "result", subtype: "success", total_cost_usd: 0 },
  ];
  assert.deepEqual(await readUsage(fakeQuery(messages, []), "/tmp/x"), { report, cost: 0, plan: null });
});

test("no report in the stream gives null, never an empty reading", async () => {
  const messages = [{ type: "assistant", message: {} }, { type: "result", total_cost_usd: 0 }];
  assert.deepEqual(await readUsage(fakeQuery(messages, []), "/tmp/x"), { report: null, cost: 0, plan: null });
});

test("the SDK version is pinned exactly", () => {
  const manifest = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
  assert.match(manifest.dependencies["@anthropic-ai/claude-agent-sdk"], /^\d+\.\d+\.\d+$/);
});

const STREAM = [
  { type: "system", subtype: "init" },
  { type: "assistant", message: {}, usage_report: { rate_limits: { limits: [] } } },
  { type: "result", total_cost_usd: 0 },
];

test("the plan's name is read once from the account", async () => {
  let calls = 0;
  const info = async () => {
    calls += 1;
    return { subscriptionType: "Claude Ultra", email: "never@example.com" };
  };
  const found = await readUsage(fakeQuery(STREAM, [], info), "/tmp/x");
  assert.equal(found.plan, "Claude Ultra");
  assert.equal(calls, 1);
  assert.ok(!JSON.stringify(found).includes("example.com"));
});

test("a failing account call leaves the plan null and keeps the report", async () => {
  const info = async () => {
    throw new Error("no account");
  };
  const found = await readUsage(fakeQuery(STREAM, [], info), "/tmp/x");
  assert.equal(found.plan, null);
  assert.deepEqual(found.report, { rate_limits: { limits: [] } });
});

test("an account with no plan name gives null", async () => {
  const found = await readUsage(fakeQuery(STREAM, [], async () => ({ subscriptionType: 3 })), "/tmp/x");
  assert.equal(found.plan, null);
});

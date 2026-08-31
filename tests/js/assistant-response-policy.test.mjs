import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/assistant-response-policy.js",
    import.meta.url,
  ),
  "utf8",
);
const policy = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);
const { isReadableAssistantResponse } = policy;

test("allows only a finished ordinary chat response without approvals", () => {
  assert.equal(
    isReadableAssistantResponse({
      finished: true,
      pendingApprovals: [],
      response: "Hello",
      source: "chat",
    }),
    true,
  );
});

test("rejects unfinished, approval, action and empty responses", () => {
  const baseline = {
    finished: true,
    pendingApprovals: [],
    response: "Câu trả lời",
    source: "chat",
  };
  for (const override of [
    { finished: false },
    { finished: undefined },
    { pendingApprovals: [{}] },
    { pendingApprovals: undefined },
    { response: "   " },
    { response: null },
    { source: "action" },
    { source: "voice" },
  ]) {
    assert.equal(
      isReadableAssistantResponse({ ...baseline, ...override }),
      false,
    );
  }
});

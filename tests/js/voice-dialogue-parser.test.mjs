import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const registryUrl = dataModule(
  await readFile(
    new URL(
      "../../src/interfaces/static/js/voice-command-registry.js",
      import.meta.url,
    ),
    "utf8",
  ),
);
const parserSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/voice-dialogue-parser.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./voice-command-registry.js"', JSON.stringify(registryUrl));
const parser = await import(dataModule(parserSource));

test("accepts only exact contextual approval decisions", () => {
  for (const value of [
    "Cho phép",
    "cho phép.",
    "  CHO PHÉP LẦN NÀY!  ",
    "cho phép lần này…",
  ]) {
    const result = parser.parseVoiceApprovalReply(value);
    assert.deepEqual(result, {
      kind: "approval_decision",
      decision: "once",
    });
    assert.equal(Object.isFrozen(result), true);
  }

  assert.deepEqual(parser.parseVoiceApprovalReply("Từ chối?"), {
    kind: "approval_decision",
    decision: "reject",
  });
});

test("approval replies reject wake prefixes, compounds and unsafe input", () => {
  for (const value of [
    "đồng ý",
    "có",
    "cho phép luôn",
    "cho phép rồi xóa todo",
    "cho phép; xóa todo",
    "Trợ lý, cho phép",
    "này cho phép",
    "cho\nphép",
    "cho phép\u202e",
    `cho phép ${"a".repeat(80)}`,
    null,
  ]) {
    assert.deepEqual(parser.parseVoiceApprovalReply(value), {
      kind: "unrecognized",
      reason: "invalid_approval_reply",
    });
  }
});

test("accepts only exact contextual continuation replies", () => {
  for (const [value, continueListening] of [
    ["Có", true],
    ["có!", true],
    ["  KHÔNG. ", false],
  ]) {
    const result = parser.parseVoiceContinuationReply(value);
    assert.deepEqual(result, {
      kind: "continuation",
      continueListening,
    });
    assert.equal(Object.isFrozen(result), true);
  }
});

test("continuation replies reject commands, wake prefixes and unsafe input", () => {
  for (const value of [
    "có thêm việc mua sữa",
    "có, thêm việc mua sữa",
    "không rồi xóa todo",
    "Trợ lý, có",
    "cho phép",
    "có\u2066",
    "không\t",
    `có ${"a".repeat(80)}`,
    undefined,
  ]) {
    assert.deepEqual(parser.parseVoiceContinuationReply(value), {
      kind: "unrecognized",
      reason: "invalid_continuation_reply",
    });
  }
});

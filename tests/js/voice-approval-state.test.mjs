import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const approvalState = await import(
  dataModule(
    await readFile(
      new URL(
        "../../src/interfaces/static/js/voice-approval-state.js",
        import.meta.url,
      ),
      "utf8",
    ),
  )
);

function approval(id = "action-1", canApprove = true) {
  return {
    id,
    presentation: { can_approve: canApprove },
  };
}

test("selects and freezes exactly one new approvable action", () => {
  for (const beforeIds of [[], new Set()]) {
    const selected = approvalState.selectVoiceApprovalCandidate(
      beforeIds,
      [approval()],
    );
    assert.deepEqual(selected, { actionId: "action-1" });
    assert.equal(Object.isFrozen(selected), true);
  }
});

test("never binds a voice decision when an older approval exists", () => {
  assert.equal(
    approvalState.selectVoiceApprovalCandidate(
      ["older-action"],
      [approval("action-2")],
    ),
    null,
  );
  assert.equal(
    approvalState.selectVoiceApprovalCandidate(
      new Set(["older-action"]),
      [approval("action-2")],
    ),
    null,
  );
  assert.equal(
    approvalState.selectVoiceApprovalCandidate(null, [approval()]),
    null,
  );
});

test("requires exactly one pending approval", () => {
  for (const pending of [
    [],
    [approval("action-1"), approval("action-2")],
    null,
    {},
  ]) {
    assert.equal(
      approvalState.selectVoiceApprovalCandidate([], pending),
      null,
    );
  }
});

test("rejects malformed or non-approvable pending items", () => {
  const malformed = [
    null,
    [],
    {},
    { id: 7, presentation: { can_approve: true } },
    approval("", true),
    approval(" action-1", true),
    approval("action-1 ", true),
    approval("a".repeat(129), true),
    { id: "action-1" },
    { id: "action-1", presentation: null },
    { id: "action-1", presentation: [] },
    approval("action-1", false),
    { id: "action-1", presentation: { can_approve: 1 } },
  ];
  for (const item of malformed) {
    assert.equal(
      approvalState.selectVoiceApprovalCandidate([], [item]),
      null,
    );
  }
});

test("rejects control and bidirectional characters in action IDs", () => {
  for (const id of [
    "action\u0000-1",
    "action\u001f-1",
    "action\u007f-1",
    "action\u061c-1",
    "action\u200e-1",
    "action\u200f-1",
    "action\u202e-1",
    "action\u2066-1",
  ]) {
    assert.equal(
      approvalState.selectVoiceApprovalCandidate([], [approval(id)]),
      null,
    );
    assert.equal(
      approvalState.matchesBoundVoiceApproval(id, [approval(id)]),
      false,
    );
  }
});

test("matches only the one still-pending bound approvable action", () => {
  assert.equal(
    approvalState.matchesBoundVoiceApproval(
      "action-1",
      [approval("action-1")],
    ),
    true,
  );
  for (const pending of [
    [],
    [approval("action-2")],
    [approval("action-1", false)],
    [approval("action-1"), approval("action-2")],
    null,
  ]) {
    assert.equal(
      approvalState.matchesBoundVoiceApproval("action-1", pending),
      false,
    );
  }
  assert.equal(
    approvalState.matchesBoundVoiceApproval(7, [approval("7")]),
    false,
  );
});

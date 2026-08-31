import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/mentor-todo-controller.js",
    import.meta.url,
  ),
  "utf8",
);
const source = rawSource
  .replace('"./api.js"', stub("export const api = async () => {};"))
  .replace(
    '"./session.js"',
    stub("export const rememberActiveSession = () => {};"),
  )
  .replace(
    '"./mentor-todo-view.js"',
    stub(`
      export const setMentorTodoProposalHandler = () => {};
      export const setMentorTodoProposalStatus = () => {};
      export const showMentorTodoProposalPreview = () => {};
    `),
  );
const module = await import(dataModule(source));

function harness({ failure = null } = {}) {
  const calls = [];
  const approvals = [];
  const failures = [];
  const sessions = [];
  const statuses = [];
  const previews = [];
  let handler = null;
  const controller = module.createMentorTodoController({
    approvalPort: {
      render(...args) {
        approvals.push(args);
      },
    },
    async apiRequest(path, options) {
      calls.push({ options, path });
      if (failure) throw failure;
      return {
        pending_approvals: [{ id: "todo-approval" }],
        proposals: [{ source_identity: `mentor_todo.v1.${"b".repeat(64)}` }],
        session_id: "mentor-session",
      };
    },
    onFailure(error) {
      failures.push(error);
    },
    rememberSession(...args) {
      sessions.push(args);
    },
    view: {
      setHandler(value) {
        handler = value;
      },
      setStatus(...args) {
        statuses.push(args);
      },
      showPreview(value) {
        previews.push(value);
      },
    },
  });
  return {
    approvals,
    calls,
    controller,
    failures,
    handler: () => handler,
    previews,
    sessions,
    statuses,
  };
}

test("stages only bounded source selectors and keeps every Todo approval separate", async () => {
  const testHarness = harness();
  assert.equal(testHarness.controller.initialize(), true);
  assert.equal(testHarness.controller.initialize(), false);
  assert.equal(typeof testHarness.handler(), "function");

  await testHarness.handler()({
    executionId: "a".repeat(32),
    selections: [
      { stage_id: "p1", activity_index: 0, due_at: "2026-08-20T09:30" },
    ],
  });

  assert.equal(testHarness.calls.length, 1);
  assert.equal(
    testHarness.calls[0].path,
    `/orchestrator/cloud/handoffs/${"a".repeat(32)}/mentor-todo-proposals`,
  );
  assert.deepEqual(JSON.parse(testHarness.calls[0].options.body), {
    selections: [
      { stage_id: "p1", activity_index: 0, due_at: "2026-08-20T09:30" },
    ],
  });
  assert.deepEqual(testHarness.sessions, [["mentor-session", "local_assistant"]]);
  assert.deepEqual(testHarness.approvals, [
    [[{ id: "todo-approval" }], { focus: true }],
  ]);
  assert.equal(testHarness.previews.length, 1);
  assert.equal(testHarness.failures.length, 0);
});

test("duplicate or malformed selection fails closed without retry or approval", async () => {
  const duplicate = new Error("Todo source identity đã tồn tại.");
  const duplicateHarness = harness({ failure: duplicate });
  await duplicateHarness.controller.propose({
    executionId: "a".repeat(32),
    selections: [{ stage_id: "p1", activity_index: 0, due_at: null }],
  });
  assert.equal(duplicateHarness.calls.length, 1);
  assert.equal(duplicateHarness.approvals.length, 0);
  assert.deepEqual(duplicateHarness.failures, [duplicate]);

  const malformedHarness = harness();
  await malformedHarness.controller.propose({
    executionId: "a".repeat(32),
    selections: [
      {
        stage_id: "p1",
        activity_index: 0,
        due_at: null,
        title: "Browser không có authority",
      },
    ],
  });
  assert.equal(malformedHarness.calls.length, 0);
  assert.equal(malformedHarness.approvals.length, 0);
  assert.equal(malformedHarness.failures.length, 1);
});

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
    "../../src/interfaces/static/js/mentor-project-execution-controller.js",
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
    '"./mentor-project-execution-view.js"',
    stub(`
      export const renderMentorProjectOptions = () => {};
      export const renderMentorProjectWorkflow = () => {};
      export const setMentorProjectExecutionHandler = () => {};
      export const setMentorProjectExecutionStatus = () => {};
    `),
  );
const module = await import(dataModule(source));

function harness({ terminalStatus = "approval_required" } = {}) {
  const apiCalls = [];
  const approvals = [];
  const failures = [];
  const options = [];
  const sessions = [];
  const statuses = [];
  const todoStages = [];
  const workflows = [];
  let handler = null;
  const controller = module.createMentorProjectExecutionController({
    approvalPort: {
      render(...args) {
        approvals.push(args);
      },
    },
    async apiRequest(path, requestOptions) {
      apiCalls.push({ options: requestOptions, path });
      if (path.includes("/projects?status=active")) {
        return { items: [{ id: 7, status: "active", title: "Active" }] };
      }
      if (path.includes("/projects?status=paused")) {
        return { items: [{ id: 8, status: "paused", title: "Paused" }] };
      }
      if (path.includes("?project_id=")) {
        return {
          project: { id: 7, status: "active", title: "Active" },
          schema_version: "mentor_project_execution.v1",
        };
      }
      return {
        pending_approval: { id: "project-approval" },
        session_id: "project-session",
        status: terminalStatus,
      };
    },
    mentorTodoController: {
      async stage(value) {
        todoStages.push(value);
      },
    },
    onFailure(error) {
      failures.push(error);
    },
    rememberSession(...args) {
      sessions.push(args);
    },
    view: {
      renderOptions(value) {
        options.push(value);
      },
      renderWorkflow(value) {
        workflows.push(value);
      },
      setHandler(value) {
        handler = value;
      },
      setStatus(...args) {
        statuses.push(args);
      },
    },
  });
  return {
    apiCalls,
    approvals,
    controller,
    failures,
    handler: () => handler,
    options,
    sessions,
    statuses,
    todoStages,
    workflows,
  };
}

test("loads and recomputes the exact Project workflow for refresh and resume", async () => {
  const testHarness = harness();
  assert.equal(testHarness.controller.initialize(), true);
  assert.equal(typeof testHarness.handler(), "function");
  await testHarness.controller.execute({
    action: "load_projects",
    executionId: "a".repeat(32),
  });
  await testHarness.controller.execute({
    action: "load_workflow",
    executionId: "a".repeat(32),
    projectId: 7,
  });

  assert.deepEqual(
    testHarness.options[0].map(({ id, status }) => ({ id, status })),
    [{ id: 7, status: "active" }, { id: 8, status: "paused" }],
  );
  assert.equal(testHarness.workflows[0].schema_version, "mentor_project_execution.v1");
  assert.equal(testHarness.apiCalls.filter(({ options }) => options).length, 0);
});

test("stages milestone, Todo and relation independently without auto-next", async () => {
  const testHarness = harness();
  const common = {
    executionId: "a".repeat(32),
    projectId: 7,
    stageId: "p1",
  };
  await testHarness.controller.execute({
    ...common,
    action: "stage_milestone",
    activityIndex: null,
    sequence: 7,
    dueAt: "2026-09-30T23:59:00+07:00",
  });
  assert.equal(testHarness.apiCalls.length, 1);
  assert.deepEqual(JSON.parse(testHarness.apiCalls[0].options.body), {
    action: "create_project_milestone",
    project_id: 7,
    stage_id: "p1",
    sequence: 7,
    due_at: "2026-09-30T23:59:00+07:00",
  });
  assert.equal(testHarness.approvals.length, 1);

  await testHarness.controller.execute({
    ...common,
    action: "stage_todo",
    activityIndex: 0,
  });
  assert.equal(testHarness.apiCalls.length, 1);
  assert.deepEqual(testHarness.todoStages, [
    {
      executionId: "a".repeat(32),
      selections: [{ stage_id: "p1", activity_index: 0, due_at: null }],
    },
  ]);
  assert.equal(testHarness.approvals.length, 1);

  await testHarness.controller.execute({
    ...common,
    action: "stage_relation",
    activityIndex: 0,
  });
  assert.equal(testHarness.apiCalls.length, 2);
  assert.deepEqual(JSON.parse(testHarness.apiCalls[1].options.body), {
    action: "link_todo_to_project",
    project_id: 7,
    stage_id: "p1",
    activity_index: 0,
  });
  assert.equal(testHarness.approvals.length, 2);
  assert.deepEqual(testHarness.sessions, [
    ["project-session", "local_assistant"],
    ["project-session", "local_assistant"],
  ]);
});

test("already imported or linked returns no duplicate approval", async () => {
  const imported = harness({ terminalStatus: "already_imported" });
  await imported.controller.execute({
    action: "stage_milestone",
    executionId: "a".repeat(32),
    projectId: 7,
    stageId: "p1",
    sequence: 1,
    dueAt: null,
  });
  assert.equal(imported.apiCalls.length, 1);
  assert.equal(imported.approvals.length, 0);
  assert.match(imported.statuses.at(-1)[0], /không tạo approval trùng/u);

  const linked = harness({ terminalStatus: "already_linked" });
  await linked.controller.execute({
    action: "stage_relation",
    executionId: "a".repeat(32),
    projectId: 7,
    stageId: "p1",
    activityIndex: 0,
  });
  assert.equal(linked.apiCalls.length, 1);
  assert.equal(linked.approvals.length, 0);
  assert.match(linked.statuses.at(-1)[0], /không tạo approval trùng/u);
});

test("rejects browser-owned content and internal IDs before any request", async () => {
  for (const forbidden of [
    { title: "Browser title" },
    { objective: "Browser objective" },
    { todoId: 99 },
    { milestone_id: 88 },
    { relationId: 77 },
    { sourceIdentity: "untrusted" },
  ]) {
    const testHarness = harness();
    await testHarness.controller.execute({
      action: "stage_relation",
      executionId: "a".repeat(32),
      projectId: 7,
      stageId: "p1",
      activityIndex: 0,
      ...forbidden,
    });
    assert.equal(testHarness.apiCalls.length, 0);
    assert.equal(testHarness.approvals.length, 0);
    assert.equal(testHarness.failures.length, 1);
  }
});

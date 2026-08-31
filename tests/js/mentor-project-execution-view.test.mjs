import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/mentor-project-execution-view.js",
    import.meta.url,
  ),
  "utf8",
);
const view = await import(dataModule(source));

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.textContent = "";
    this.type = "";
    this.value = "";
    this.disabled = false;
    this.listeners = new Map();
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  append(...children) {
    this.children.push(...children);
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  addEventListener(name, callback) {
    const callbacks = this.listeners.get(name) || [];
    callbacks.push(callback);
    this.listeners.set(name, callbacks);
  }

  async dispatch(name) {
    for (const callback of this.listeners.get(name) || []) {
      await callback({target: this});
    }
  }

  matches(selector) {
    if (!selector.includes("[")) return this.tagName === selector.toUpperCase();
    for (const match of selector.matchAll(/\[data-([a-z-]+)(?:="([^"]+)")?\]/gu)) {
      const key = match[1].replace(/-([a-z])/gu, (_, value) => value.toUpperCase());
      if (!(key in this.dataset)) return false;
      if (match[2] !== undefined && this.dataset[key] !== match[2]) return false;
    }
    return true;
  }

  querySelectorAll(selector) {
    const values = [];
    for (const child of this.children) {
      if (child.matches(selector)) values.push(child);
      values.push(...child.querySelectorAll(selector));
    }
    return values;
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
}

class FakeDocument {
  createElement(tagName) {
    return new FakeElement(tagName, this);
  }
}

function snapshot() {
  return {
    execution_id: "a".repeat(32),
    execution_channel: "local",
    state: "completed",
    workflow: "learning_plan",
    result: {schema_version: "learning_plan_result.v1"},
  };
}

function workflow() {
  return {
    schema_version: "mentor_project_execution.v1",
    execution_id: "a".repeat(32),
    project: {id: 7, title: '<img src=x onerror="alert(1)">', status: "active"},
    stages: [
      {
        stage_id: "p1",
        title: "Nền tảng",
        objective: "Hiểu cú pháp",
        source_identity: "mentor_project_stage.v1." + "b".repeat(64),
        milestone: {
          title: "Nền tảng · Mentor p1-bbbbbbbbbbbb",
          sequence: 1,
          state: "ready",
        },
        activities: [
          {
            activity_index: 0,
            title: '<script>alert("x")</script>',
            source_identity: "mentor_todo.v1." + "c".repeat(64),
            todo_state: "ready",
            relation_state: "ready",
          },
        ],
      },
    ],
  };
}

test("renders recomputed workflow and never sends Todo or milestone ID", async () => {
  const documentRef = new FakeDocument();
  const container = documentRef.createElement("div");
  const calls = [];
  view.setMentorProjectExecutionHandler(async (value) => calls.push(value));

  assert.equal(view.renderMentorProjectExecutionLauncher(container, snapshot()), true);
  assert.deepEqual(calls.shift(), {
    action: "load_projects",
    executionId: "a".repeat(32),
  });
  assert.equal(
    view.renderMentorProjectOptions([
      {id: 7, title: "Project active", status: "active"},
      {id: 8, title: "Project archived", status: "archived"},
    ]),
    true,
  );
  const select = container.querySelector("[data-mentor-project-select]");
  assert.equal(select.children.length, 1);
  select.value = "7";
  const load = container.querySelectorAll(
    '[data-mentor-project-action="load_workflow"]',
  )[0];
  await load.dispatch("click");
  assert.deepEqual(calls.shift(), {
    action: "load_workflow",
    executionId: "a".repeat(32),
    projectId: 7,
    stageId: null,
    activityIndex: null,
  });

  assert.equal(view.renderMentorProjectWorkflow(workflow()), true);
  assert.equal(container.querySelectorAll("script").length, 0);
  const sequenceInput = container.querySelector('[data-mentor-project-sequence="p1"]');
  const dueInput = container.querySelector('[data-mentor-project-due-at="p1"]');
  assert.equal(sequenceInput.value, "1");
  sequenceInput.value = "7";
  dueInput.value = "2026-09-30T23:59:00+07:00";
  const milestoneButton = container.querySelector(
    '[data-mentor-project-action="stage_milestone"]',
  );
  await milestoneButton.dispatch("click");
  assert.deepEqual(calls.shift(), {
    action: "stage_milestone",
    executionId: "a".repeat(32),
    projectId: 7,
    stageId: "p1",
    activityIndex: null,
    sequence: 7,
    dueAt: "2026-09-30T23:59:00+07:00",
  });

  for (const [action, expected] of [
    ["stage_todo", {stageId: "p1", activityIndex: 0}],
    ["stage_relation", {stageId: "p1", activityIndex: 0}],
  ]) {
    const button = container.querySelector(
      `[data-mentor-project-action="${action}"]`,
    );
    await button.dispatch("click");
    const payload = calls.shift();
    assert.equal(payload.action, action);
    assert.equal(payload.executionId, "a".repeat(32));
    assert.equal(payload.projectId, 7);
    assert.equal(payload.stageId, expected.stageId);
    assert.equal(payload.activityIndex, expected.activityIndex);
    assert.equal("todoId" in payload, false);
    assert.equal("milestoneId" in payload, false);
    assert.equal("title" in payload, false);
    assert.equal("objective" in payload, false);
    assert.equal("sourceIdentity" in payload, false);
  }
});

test("blocks invalid milestone sequence without calling the handler", async () => {
  const documentRef = new FakeDocument();
  const container = documentRef.createElement("div");
  const calls = [];
  view.setMentorProjectExecutionHandler(async (value) => calls.push(value));
  view.renderMentorProjectExecutionLauncher(container, snapshot());
  view.renderMentorProjectOptions([{id: 7, title: "Project", status: "paused"}]);
  container.querySelector("[data-mentor-project-select]").value = "7";
  view.renderMentorProjectWorkflow(workflow());

  container.querySelector('[data-mentor-project-sequence="p1"]').value = "1.5";
  await container
    .querySelector('[data-mentor-project-action="stage_milestone"]')
    .dispatch("click");

  assert.equal(calls.length, 1);
  assert.equal(calls[0].action, "load_projects");
  assert.match(
    container.querySelector("[data-mentor-project-status]").textContent,
    /số nguyên từ 1 đến 10000/u,
  );
});

test("requires an existing active or paused Project", () => {
  const documentRef = new FakeDocument();
  const container = documentRef.createElement("div");
  view.setMentorProjectExecutionHandler(async () => {});
  view.renderMentorProjectExecutionLauncher(container, snapshot());

  assert.equal(view.renderMentorProjectOptions([]), false);
  const select = container.querySelector("[data-mentor-project-select]");
  assert.equal(select.disabled, true);
  assert.match(
    container.querySelector("[data-mentor-project-status]").textContent,
    /flow Mục tiêu hiện có/u,
  );
});

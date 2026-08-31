import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const source = await readFile(
  new URL("../../src/interfaces/static/js/mentor-todo-view.js", import.meta.url),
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
    this.checked = false;
    this.indeterminate = false;
    this.disabled = false;
    this.listeners = new Map();
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  addEventListener(name, callback) {
    const callbacks = this.listeners.get(name) || [];
    callbacks.push(callback);
    this.listeners.set(name, callbacks);
  }

  async dispatch(name, target = this) {
    for (const callback of this.listeners.get(name) || []) {
      await callback({ target });
    }
  }

  matches(selector) {
    if (!selector.includes("[")) return this.tagName === selector.toUpperCase();
    if (selector.includes(":checked") && !this.checked) return false;
    for (const match of selector.matchAll(/\[data-([a-z-]+)(?:="([^"]+)")?\]/g)) {
      const key = match[1].replace(/-([a-z])/g, (_, value) => value.toUpperCase());
      if (!(key in this.dataset)) return false;
      if (match[2] !== undefined && this.dataset[key] !== match[2]) return false;
    }
    return true;
  }

  querySelectorAll(selector) {
    const found = [];
    for (const child of this.children) {
      if (child.matches(selector)) found.push(child);
      found.push(...child.querySelectorAll(selector));
    }
    return found;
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
    result: {
      schema_version: "learning_plan_result.v1",
      stages: [
        {
          stage_id: "p1",
          title: "Nền tảng",
          activities: ["Đọc tài liệu", '<img src=x onerror="alert(1)">'],
        },
      ],
    },
  };
}

test("renders stage and activity checkboxes only for eligible local Mentor result", () => {
  const documentRef = new FakeDocument();
  const container = documentRef.createElement("div");

  assert.equal(view.renderMentorTodoSelector(container, snapshot()), true);
  assert.equal(container.querySelectorAll("[data-mentor-stage]").length, 1);
  assert.equal(container.querySelectorAll("[data-mentor-activity]").length, 2);
  assert.equal(container.querySelectorAll("img").length, 0);

  const denied = snapshot();
  denied.execution_channel = "cloud";
  assert.equal(view.renderMentorTodoSelector(container, denied), false);
});

test("submits identities and renders the exact server preview as literal text", async () => {
  const documentRef = new FakeDocument();
  const container = documentRef.createElement("div");
  let submitted = null;
  view.setMentorTodoProposalHandler(async (value) => {
    submitted = value;
  });
  view.renderMentorTodoSelector(container, snapshot());
  const section = container.children[0];
  const fieldset = section.children[2];
  const activity = section.querySelectorAll("[data-mentor-activity]")[1];
  activity.checked = true;
  await fieldset.dispatch("change", activity);
  const due = section.querySelectorAll("[data-mentor-due]")[1];
  due.value = "2026-08-20T09:30";
  const submit = section.querySelector("[data-mentor-submit]");
  assert.equal(submit.disabled, false);
  await submit.dispatch("click");

  assert.deepEqual(submitted, {
    executionId: "a".repeat(32),
    selections: [
      { stage_id: "p1", activity_index: 1, due_at: "2026-08-20T09:30" },
    ],
  });

  view.setMentorTodoProposalStatus("Đề xuất đang chờ duyệt.", "success");
  assert.match(section.textContent + section.children.map((item) => item.textContent).join(""), /Đề xuất/u);

  const attack = '<script>alert("x")</script>';
  assert.equal(
    view.showMentorTodoProposalPreview([
      {
        title: attack,
        description: attack,
        due_at: null,
        source_identity: "mentor_todo.v1." + "b".repeat(64),
      },
    ]),
    true,
  );
  assert.equal(container.querySelectorAll("script").length, 0);
  assert.equal(
    container.querySelectorAll("strong").some((node) => node.textContent === attack),
    true,
  );
});

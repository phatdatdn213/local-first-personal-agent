import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const uiSource = await readFile(
  new URL("../../src/interfaces/static/js/ui.js", import.meta.url),
  "utf8",
);
const uiUrl = dataModule(uiSource);
const viewSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/todo-view.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./ui.js"', JSON.stringify(uiUrl));
const view = await import(dataModule(viewSource));

class FakeNode {
  constructor(tagName = "div") {
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.tagName = tagName;
    this.textContent = "";
  }

  append(...children) {
    this.children.push(...children);
  }

  replaceChildren(...children) {
    this.children = [...children];
  }
}

const todoList = { innerHTML: "" };
globalThis.document = {
  getElementById(id) {
    return id === "todos-list" ? todoList : null;
  },
};

test("offers the same approval-backed deletion for every Todo status", () => {
  view.renderTodos([
    { id: 1, title: "Đang làm", status: "active" },
    { id: 2, title: "Đã xong", status: "completed" },
    { id: 3, title: "Đã archive", status: "archived" },
  ]);

  assert.equal(
    (todoList.innerHTML.match(/data-todo-action="delete_todo"/g) || [])
      .length,
    3,
  );
  assert.doesNotMatch(todoList.innerHTML, /delete_completed_todo/);
});

test("status filters show counts and deletion management appears only when enabled", () => {
  const items = [
    { id: 1, title: "Việc mới", status: "active" },
    { id: 2, title: "Việc cũ", status: "archived" },
  ];
  view.renderTodos(items);
  assert.doesNotMatch(todoList.innerHTML, /data-open-todo-deletion/u);
  view.renderTodos(items, { allowDeleteManagement: true });
  assert.match(todoList.innerHTML, /data-todo-filter-choice="all"[^>]*>Tất cả <span>2</u);
  assert.match(todoList.innerHTML, /data-todo-filter-choice="completed"[^>]*>Đã hoàn thành <span>0</u);
  assert.match(todoList.innerHTML, /data-open-todo-deletion/u);
});

test("escapes Todo content in the generated cards", () => {
  view.renderTodos([
    {
      id: 7,
      title: "<script>alert(1)</script>",
      description: '<img src=x onerror="alert(2)">',
      status: "active",
    },
  ]);

  assert.doesNotMatch(todoList.innerHTML, /<script>/);
  assert.doesNotMatch(todoList.innerHTML, /<img/);
  assert.match(todoList.innerHTML, /&lt;script&gt;alert\(1\)&lt;\/script&gt;/);
});

test("labels the reminder field and gives its action an explicit button type", () => {
  view.renderTodos([
    { id: 7, title: "Nhắc việc", status: "active" },
  ]);

  assert.match(
    todoList.innerHTML,
    /<label class="todo-reminder-field" for="todo-reminder-7">/,
  );
  assert.match(todoList.innerHTML, />\s*Nhắc lúc\s*</);
  assert.match(
    todoList.innerHTML,
    /data-set-todo-reminder="7" type="button"/,
  );
});

test("empty Tasks state has one focus-only creation route", () => {
  view.renderTodos([]);

  assert.match(todoList.innerHTML, /Bạn chưa có công việc nào\./u);
  assert.match(todoList.innerHTML, /Tạo công việc đầu tiên/u);
  assert.equal((todoList.innerHTML.match(/<button/gu) || []).length, 1);
  assert.match(todoList.innerHTML, /data-todo-empty-action="create"/u);
  assert.doesNotMatch(todoList.innerHTML, /data-todo-action=/u);
});

test("bounded remote-write rendering hides unrelated Todo mutations", () => {
  view.renderTodos(
    [{ id: 9, title: "Reviewed", status: "active" }],
    { allowCreate: true, allowMutations: false },
  );

  assert.doesNotMatch(todoList.innerHTML, /data-todo-action=/u);
  assert.doesNotMatch(todoList.innerHTML, /data-set-todo-reminder=/u);
});

test("renders negative vault projections without mutation controls", () => {
  view.renderTodos([
    {
      id: -42,
      title: "BK-2026-004",
      description: "Từ Work Knowledge · Đang làm · Chỉ đọc",
      source: "vault:work_knowledge",
      read_only: true,
      status: "active",
    },
  ]);

  assert.match(todoList.innerHTML, /BK-2026-004/u);
  assert.match(todoList.innerHTML, /Từ Vault · Chỉ đọc/u);
  assert.doesNotMatch(todoList.innerHTML, /data-todo-action|data-set-todo-reminder/u);
});

test("Phase 23 remote Todo renders exact lifecycle controls without permanent delete", () => {
  view.renderTodos(
    [
      { id: 1, title: "Active", status: "active" },
      { id: 2, title: "Done", status: "completed" },
      { id: 3, title: "Archived", status: "archived" },
    ],
    { allowCreate: true, allowMutations: true, remoteMutations: true },
  );
  for (const action of ["update_todo", "complete_todo", "archive_todo", "restore_todo"]) {
    assert.match(todoList.innerHTML, new RegExp(`data-todo-action="${action}"`, "u"));
  }
  assert.doesNotMatch(todoList.innerHTML, /delete_todo|delete_completed_todo/u);
  assert.doesNotMatch(todoList.innerHTML, /data-set-todo-reminder/u);
});

test("mount owns the complete static Tasks structure and supports rollback destroy", () => {
  const documentRef = { createElement: (tag) => new FakeNode(tag) };
  const panel = new FakeNode("section");
  panel.ownerDocument = documentRef;
  panel.querySelector = () => null;
  const mounted = view.mountTodoView(panel);
  const notifications = panel.children.find(
    (node) => node.tagName === "details" && node.id !== view.TODO_VIEW_IDS.repeatRules,
  );
  assert.equal(notifications.children[0].textContent, "Thông báo nhắc việc");
  const toolbar = notifications.children[1];
  const ids = [...panel.children, ...toolbar.children].map((node) => node.id);

  for (const id of [
    view.TODO_VIEW_IDS.enableNotificationsButton,
    view.TODO_VIEW_IDS.notificationStatus,
    view.TODO_VIEW_IDS.reminderAlerts,
    view.TODO_VIEW_IDS.todoList,
    view.TODO_VIEW_IDS.createForm,
    view.TODO_VIEW_IDS.repeatRules,
  ]) {
    assert.ok(ids.includes(id));
  }
  const form = panel.children.find((node) => node.id === view.TODO_VIEW_IDS.createForm);
  for (const id of [
    view.TODO_VIEW_IDS.createTitle,
    view.TODO_VIEW_IDS.createDescription,
    view.TODO_VIEW_IDS.createDue,
    view.TODO_VIEW_IDS.createStatus,
    view.TODO_VIEW_IDS.repeatWeekday,
    view.TODO_VIEW_IDS.repeatMonthday,
  ]) {
    assert.match(form.innerHTML, new RegExp(`id="${id}"`, "u"));
  }
  assert.equal(panel.dataset.featureView, "tasks");
  assert.equal(mounted.destroy(), true);
  assert.deepEqual(panel.children, []);
  assert.equal(mounted.destroy(), false);
});

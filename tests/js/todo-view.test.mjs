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

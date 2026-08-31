import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const sourcePath = new URL(
  "../../src/interfaces/static/js/todo-catalog.js",
  import.meta.url,
);
const source = await readFile(sourcePath, "utf8");
const catalog = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

const { getTodoById, listActiveTodoOptions, replaceTodoCatalog } = catalog;

test("catalog exposes only immutable active Todo projections", () => {
  replaceTodoCatalog([
    {
      id: 1,
      title: "Báo cáo",
      status: "active",
      description: "Không được đưa sang Focus Session",
      remind_at: "2026-07-28T09:00:00+07:00",
    },
    { id: 2, title: "Đã xong", status: "completed" },
    { id: -1, title: "ID lỗi", status: "active" },
    { id: true, title: "Boolean ID", status: "active" },
    { id: [3], title: "Array ID", status: "active" },
    { id: 4, title: "Status lỗi", status: "unknown" },
  ]);

  const options = listActiveTodoOptions();
  assert.deepEqual(options, [{ id: 1, title: "Báo cáo" }]);
  assert.equal("description" in options[0], false);
  assert.equal("remind_at" in options[0], false);
  assert.ok(Object.isFrozen(options));
  assert.ok(Object.isFrozen(options[0]));
});

test("lookup returns an immutable minimal snapshot", () => {
  replaceTodoCatalog([{ id: 7, title: "Todo", status: "active" }]);

  const todo = getTodoById(7);
  assert.deepEqual(todo, { id: 7, title: "Todo", status: "active" });
  assert.ok(Object.isFrozen(todo));
  assert.equal(getTodoById("invalid"), undefined);
});

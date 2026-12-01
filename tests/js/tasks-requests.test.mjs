import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/tasks/requests.js",
    import.meta.url,
  ),
  "utf8",
);
const apiUrl = dataModule(`
  export const api = (...args) => {
    globalThis.__tasksRequests.push(args);
    return { items: [] };
  };
`);
const requests = await import(
  dataModule(rawSource.replace('"../../api.js"', JSON.stringify(apiUrl)))
);

test("Tasks request adapter keeps exact read and reviewed-write endpoints", () => {
  globalThis.__tasksRequests = [];
  assert.deepEqual(requests.fetchTodos(), { items: [] });
  assert.deepEqual(globalThis.__tasksRequests, [["/todos?status=all"]]);
  globalThis.__tasksRequests = [];
  const payload = { title: "Reviewed Todo", description: "", due_at: null };
  assert.deepEqual(requests.stageTodoProposal(payload), { items: [] });
  assert.deepEqual(globalThis.__tasksRequests, [[
    "/todos/proposals",
    {
      method: "POST",
      isolatedProposal: true,
      body: JSON.stringify(payload),
      omitSession: true,
    },
  ]]);
  assert.doesNotMatch(rawSource, /method:\s*["'](?:PUT|PATCH|DELETE)["']/u);
});

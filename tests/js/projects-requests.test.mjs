import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/projects/requests.js",
    import.meta.url,
  ),
  "utf8",
);
const apiUrl = dataModule(`
  export const api = (...args) => {
    globalThis.__projectRequests.push(args);
    return args;
  };
`);
const requests = await import(
  dataModule(rawSource.replace('"../../api.js"', JSON.stringify(apiUrl)))
);

test("Projects request adapter preserves exact bounded read and staging contracts", () => {
  globalThis.__projectRequests = [];
  requests.fetchProjectSchema();
  requests.fetchProjectPage({ limit: 25, offset: 50, status: "paused" });
  requests.fetchProjectPage({ limit: 25, offset: 0, status: "" });
  requests.fetchProjectDetail(7);
  requests.fetchProjectTodos();
  requests.stageProjectAction({ action: "create_project", title: "Synthetic" });

  assert.deepEqual(globalThis.__projectRequests, [
    ["/projects/schema-status"],
    ["/projects?limit=25&offset=50&status=paused"],
    ["/projects?limit=25&offset=0"],
    ["/projects/7"],
    ["/todos?status=all"],
    [
      "/projects/actions",
      {
        method: "POST",
        isolatedProposal: true,
        body: JSON.stringify({ action: "create_project", title: "Synthetic" }),
      },
    ],
  ]);
  assert.equal((rawSource.match(/method:\s*"POST"/gu) || []).length, 1);
  assert.doesNotMatch(rawSource, /method:\s*"(?:PUT|PATCH|DELETE)"/u);
});

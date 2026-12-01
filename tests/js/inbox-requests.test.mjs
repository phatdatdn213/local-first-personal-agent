import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/inbox/requests.js",
    import.meta.url,
  ),
  "utf8",
);
const apiUrl = dataModule(
  "export const api = (...args) => globalThis.__inboxRequestsTest(...args);",
);
const requests = await import(
  dataModule(rawSource.replace('"../../api.js"', JSON.stringify(apiUrl))),
);

test("Inbox request adapter preserves exact read and staging contracts", async () => {
  const calls = [];
  globalThis.__inboxRequestsTest = async (...args) => {
    calls.push(args);
    return {};
  };
  await requests.fetchInboxSchema();
  await requests.fetchInboxPage({ limit: 25, offset: 50, state: "reviewed" });
  await requests.fetchInboxProjects();
  await requests.stageInboxAction({
    action: "archive_inbox_item",
    item_id: 7,
  });

  assert.deepEqual(calls, [
    ["/inbox/schema-status"],
    ["/inbox?limit=25&offset=50&state=reviewed"],
    ["/projects?limit=50&offset=0"],
    [
      "/inbox/actions",
      {
        method: "POST",
        isolatedProposal: true,
        body: JSON.stringify({ action: "archive_inbox_item", item_id: 7 }),
      },
    ],
  ]);
});

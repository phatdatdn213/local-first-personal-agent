import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const apiUrl = moduleUrl(
  "export const api = (...args) => globalThis.__resourceRequestCalls.push(args);",
);
const source = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/features/resources/requests.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"../../api.js"', JSON.stringify(apiUrl));
const requests = await import(moduleUrl(source));

test("resource request adapter keeps five exact reads and one Calendar proposal", async () => {
  globalThis.__resourceRequestCalls = [];
  requests.fetchCalendarEvents();
  requests.fetchScheduledTasks();
  requests.fetchMemories();
  await requests.fetchNotes();
  await requests.fetchNote("mục ghi chú");
  requests.fetchProfile();
  requests.stageCalendarAction({ action: "delete_local_calendar_event", event_id: 7 });
  assert.deepEqual(globalThis.__resourceRequestCalls, [
    ["/calendar?days_ahead=14&limit=50&offset=0"],
    ["/scheduled"],
    ["/memories"],
    ["/notes?limit=25&offset=0"],
    ["/notes/m%E1%BB%A5c%20ghi%20ch%C3%BA"],
    ["/profile"],
    [
      "/calendar/actions",
      {
        method: "POST",
        isolatedProposal: true,
        body: JSON.stringify({ action: "delete_local_calendar_event", event_id: 7 }),
      },
    ],
  ]);
  assert.equal((source.match(/method:\s*"POST"/gu) || []).length, 1);
  assert.doesNotMatch(source, /method:\s*["'](?:PUT|PATCH|DELETE)["']/u);
});

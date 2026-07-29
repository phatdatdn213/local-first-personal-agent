import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/resource-actions.js",
    import.meta.url,
  ),
  "utf8",
);
const actions = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("builds only whitelisted canonical commands", () => {
  const expected = [
    "archive_todo",
    "cancel_scheduled_task",
    "clear_todo_reminder",
    "complete_todo",
    "delete_calendar_event",
    "delete_memory",
    "delete_note",
    "delete_scheduled_task",
    "delete_todo",
    "restore_archived_todo",
  ];
  for (const action of expected) {
    assert.equal(actions.resourceCommand(action, "7"), `${action} #7`);
  }

  assert.equal(actions.resourceCommand("delete_everything", "7"), null);
  assert.equal(actions.resourceCommand("__proto__", "7"), null);
  assert.equal(actions.resourceCommand("", "7"), null);
});

test("rejects ambiguous, unsafe, and non-positive resource IDs", () => {
  for (const value of [
    true,
    false,
    0,
    -1,
    1.5,
    "0",
    "-1",
    "01",
    "1.5",
    "1; delete",
    [],
    [1],
    Number.MAX_SAFE_INTEGER + 1,
  ]) {
    assert.equal(actions.positiveResourceId(value), null);
    assert.equal(actions.resourceCommand("delete_todo", value), null);
  }

  assert.equal(
    actions.positiveResourceId(Number.MAX_SAFE_INTEGER),
    Number.MAX_SAFE_INTEGER,
  );
});

test("maps scheduled statuses to cancel or terminal deletion", () => {
  for (const status of ["pending", "running", "blocked"]) {
    assert.equal(
      actions.scheduledResourceAction(status),
      "cancel_scheduled_task",
    );
  }
  for (const status of ["cancelled", "completed", "failed"]) {
    assert.equal(
      actions.scheduledResourceAction(status),
      "delete_scheduled_task",
    );
  }

  assert.equal(actions.scheduledResourceAction("unknown"), null);
  assert.equal(actions.scheduledResourceAction(null), null);
});

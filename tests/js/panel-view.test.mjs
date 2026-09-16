import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const actionsSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/resource-actions.js",
    import.meta.url,
  ),
  "utf8",
);
const actionsUrl = dataModule(actionsSource);
const capabilitiesUrl = dataModule(
  "export const dashboardRequestAllowed = () => true; export const currentAccessCapabilities = () => null;",
);
const viewSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/panel-view.js",
      import.meta.url,
    ),
    "utf8",
  )
)
  .replace('"./resource-actions.js"', JSON.stringify(actionsUrl))
  .replace(
    '"./access-capabilities.js?v=20260916-todo-preview-1"',
    JSON.stringify(capabilitiesUrl),
  );
const view = await import(dataModule(viewSource));

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.textContent = "";
    this.attributes = new Map();
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  setAttribute(name, value) {
    this.attributes.set(name, value);
  }
}

class FakeDocument {
  createElement(tagName) {
    return new FakeElement(tagName, this);
  }
}

function container() {
  const ownerDocument = new FakeDocument();
  return new FakeElement("div", ownerDocument);
}

function descendants(node, tagName) {
  const normalized = tagName.toUpperCase();
  const found = [];
  for (const child of node.children) {
    if (child.tagName === normalized) found.push(child);
    found.push(...descendants(child, normalized));
  }
  return found;
}

test("renders untrusted content as text and exposes a canonical action", () => {
  const target = container();
  view.renderNotes(target, [
    {
      id: 7,
      title: "<img src=x onerror=alert(1)>",
      slug: 'private-"idea"',
    },
  ]);

  assert.equal(descendants(target, "h3")[0].textContent, "<img src=x onerror=alert(1)>");
  const buttons = descendants(target, "button");
  assert.equal(buttons.length, 1);
  assert.equal(buttons[0].dataset.resourceAction, "delete_note");
  assert.equal(buttons[0].dataset.resourceId, "7");
});

test("does not create an action for an unsafe resource ID", () => {
  const target = container();
  view.renderMemories(target, [
    { id: "7; delete", content: "Không có action" },
  ]);

  assert.equal(descendants(target, "button").length, 0);
});

test("read-only Notes renders canonical content without edit or delete controls", () => {
  const target = container();
  view.renderNotes(
    target,
    [{ id: 8, title: "Knowledge", slug: "knowledge", content: "<b>plain text</b>" }],
    false,
  );

  assert.equal(descendants(target, "pre")[0].textContent, "<b>plain text</b>");
  assert.equal(descendants(target, "button").length, 0);
});

test("does not offer local deletion for an external calendar row", () => {
  const target = container();
  view.renderCalendarEvents(target, [
    { id: 7, title: "Google event", source: "google" },
  ]);

  assert.equal(descendants(target, "button").length, 0);
});

test("read-only Calendar renders local events without deletion", () => {
  const target = container();
  view.renderCalendarEvents(
    target,
    [{ id: 7, title: "Local event", source: "local" }],
    false,
  );
  assert.equal(descendants(target, "button").length, 0);
});

test("Phase 23 Calendar renders update/delete but scheduled state stays read-only", () => {
  const calendar = container();
  view.renderCalendarEvents(
    calendar,
    [{ id: 7, title: "Local event", start_at: "2026-08-29T10:00:00Z", source: "local" }],
    "remote",
  );
  assert.deepEqual(
    descendants(calendar, "button").map((button) => button.dataset.resourceAction),
    ["delete_local_calendar_event", "update_local_calendar_event"],
  );
  const instant = new Date("2026-08-29T10:00:00Z");
  const expectedLocal = new Date(
    instant.getTime() - instant.getTimezoneOffset() * 60_000,
  ).toISOString().slice(0, 16);
  assert.equal(
    descendants(calendar, "input").find(
      (input) => input.dataset.calendarEdit === "start_at",
    ).value,
    expectedLocal,
  );

  const scheduled = container();
  view.renderScheduledTasks(scheduled, [{ id: 1, title: "Pending", status: "pending" }], false);
  assert.equal(descendants(scheduled, "button").length, 0);
});

test("separates scheduled cancellation from terminal record deletion", () => {
  const target = container();
  view.renderScheduledTasks(target, [
    { id: 1, title: "Đang chờ", status: "pending" },
    { id: 2, title: "Đã hủy", status: "cancelled" },
    { id: 3, title: "Không rõ", status: "unknown" },
  ]);

  const buttons = descendants(target, "button");
  assert.deepEqual(
    buttons.map((button) => button.dataset.resourceAction),
    ["cancel_scheduled_task", "delete_scheduled_task"],
  );
  assert.deepEqual(
    buttons.map((button) => button.textContent),
    ["Yêu cầu hủy", "Yêu cầu xóa"],
  );
});

test("renders stable empty states for malformed collections", () => {
  const target = container();
  view.renderCalendarEvents(target, null);

  assert.equal(target.children.length, 1);
  assert.equal(target.children[0].className, "empty");
  assert.match(target.children[0].textContent, /Chưa có sự kiện/);
});

test("Profile presentation keeps existing local context and empty behavior", () => {
  const target = container();
  view.renderProfile(target, { context: "Tên: Synthetic\nƯu tiên: local-first" });
  const contexts = descendants(target, "pre");
  assert.equal(contexts.length, 1);
  assert.equal(contexts[0].textContent, "Tên: Synthetic\nƯu tiên: local-first");

  view.renderProfile(target, { context: "" });
  assert.equal(target.children.length, 1);
  assert.equal(target.children[0].className, "empty");
  assert.match(target.children[0].textContent, /Hồ sơ chưa có nội dung/u);
});

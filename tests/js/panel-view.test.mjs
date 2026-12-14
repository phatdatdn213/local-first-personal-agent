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

  assert.equal(descendants(target, "summary")[0].textContent, "<img src=x onerror=alert(1)>");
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

test("filters memories locally, preserves the filter on refresh, and clears denied content", () => {
  const target = container();
  const search = { value: "so thich" };
  const status = { textContent: "" };
  const browser = {
    hidden: true,
    querySelector: (selector) => ({ "#memorySearch": search, "#memorySearchStatus": status })[selector],
  };
  target.parentElement = browser;
  target.querySelectorAll = () => descendants(target, "article");
  const items = [
    { id: 7, category: "preference", content: "<b>Cà phê</b>\nÍt đường", created_at: "2026-12-01T08:00:00Z" },
    { id: 8, category: "work", content: "Chuẩn bị báo cáo" },
  ];

  view.renderMemories(target, items);
  assert.equal(browser.hidden, false);
  assert.deepEqual(target.children.map((card) => card.hidden), [false, true]);
  assert.equal(target.children[0].children[0].textContent, "Sở thích · 01/12/2026 · #7");
  assert.equal(target.children[0].children[1].textContent, "<b>Cà phê</b>\nÍt đường");
  assert.equal(descendants(target, "button")[0].dataset.resourceAction, "delete_memory");
  assert.equal(status.textContent, "1 / 2 ký ức");

  search.value = "#8";
  view.renderMemories(target, items);
  assert.deepEqual(target.children.map((card) => card.hidden), [true, false]);
  search.value = "không khớp";
  search.oninput();
  assert.equal(status.textContent, "Không tìm thấy ký ức phù hợp.");

  view.renderMemories(target, items, false);
  assert.equal(descendants(target, "button").length, 0);
  view.renderMemories(target, null);
  assert.equal(browser.hidden, true);
  assert.deepEqual(target.children, []);
  assert.equal(search.value, "");
  assert.equal(search.oninput, null);
  assert.equal(status.textContent, "");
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

test("notes read details only after opening and display literal text", async () => {
  const target = container();
  const read = [];
  view.renderNotes(target, [{ id: 9, title: "Ghi chú", slug: "ghi-chu" }], false, async (slug) => {
    read.push(slug);
    return { content: "<img src=x onerror=alert(1)>" };
  });
  const entry = target.children[0];
  assert.equal(entry.open, false);
  assert.equal(descendants(target, "button").length, 0);
  assert.deepEqual(read, []);
  entry.open = true;
  await entry.ontoggle();
  await entry.ontoggle();
  assert.deepEqual(read, ["ghi-chu"]);
  assert.equal(descendants(target, "pre")[0].textContent, "<img src=x onerror=alert(1)>");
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
  const event = descendants(calendar, "article")[0];
  assert.equal(event.children[0].className, "calendar-event-time");
  const disclosure = descendants(calendar, "details")[0];
  assert.equal(disclosure.open, false);
  assert.equal(disclosure.children[0].textContent, "Sửa hoặc xóa");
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

test("Vault Calendar projection is labelled all-day and remains read-only", () => {
  const calendar = container();
  view.renderCalendarEvents(
    calendar,
    [{
      id: -7,
      title: "Hạn từ Vault",
      start_at: "2026-12-14T00:00:00+07:00",
      end_at: "2026-12-15T00:00:00+07:00",
      source: "vault:work_knowledge",
      all_day: true,
    }],
    "remote",
  );
  const event = descendants(calendar, "article")[0];
  assert.match(event.children[0].textContent, /Cả ngày/);
  assert.match(event.children[2].textContent, /Từ Vault · Chỉ đọc/);
  assert.equal(descendants(calendar, "button").length, 0);
  assert.equal(descendants(calendar, "details").length, 0);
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

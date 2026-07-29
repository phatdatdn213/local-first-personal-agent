import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../../src/interfaces/static/js/today-view.js", import.meta.url),
  "utf8",
);
const view = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

const NOW = Date.parse("2026-07-28T08:00:00+07:00");

test("renders at most three active todo projections and escapes titles", () => {
  const html = view.renderTodayTodos([
    { id: 1, title: "<script>one</script>" },
    { id: 2, title: "two" },
    { id: 3, title: "three" },
    { id: 4, title: "four" },
  ]);

  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;one&lt;\/script&gt;/);
  assert.match(html, /two/);
  assert.match(html, /three/);
  assert.doesNotMatch(html, /four/);
});

test("selects the next upcoming calendar event", () => {
  const html = view.renderTodayNextEvent(
    [
      { title: "Later", start_at: "2026-07-28T11:00:00+07:00" },
      { title: "Next", start_at: "2026-07-28T09:00:00+07:00" },
      { title: "Past", start_at: "2026-07-28T07:00:00+07:00" },
    ],
    NOW,
  );

  assert.match(html, /Next/);
  assert.doesNotMatch(html, /Later/);
  assert.doesNotMatch(html, /Past/);
});

test("keeps an ongoing calendar event visible", () => {
  const html = view.renderTodayNextEvent(
    [
      {
        title: "In progress",
        start_at: "2026-07-28T07:30:00+07:00",
        end_at: "2026-07-28T08:30:00+07:00",
      },
    ],
    NOW,
  );

  assert.match(html, /In progress/);
  assert.match(html, /Đang diễn ra/);
});

test("shows only the briefing for the current local date", () => {
  const html = view.renderTodayBriefing(
    [
      {
        local_date: "2026-07-27",
        event_count: 10,
        notification_status: "delivered",
      },
      {
        local_date: "2026-07-28",
        event_count: 2,
        notification_status: "pending",
      },
    ],
    NOW,
  );

  assert.match(html, /2 lịch trong ngày/);
  assert.match(html, /Đang chờ thông báo local/);
  assert.doesNotMatch(html, /10 lịch/);
});

test("renders useful empty states for missing local data", () => {
  assert.match(view.renderTodayTodos([]), /Không có Todo active/);
  assert.match(view.renderTodayNextEvent([], NOW), /Không có lịch sắp tới/);
  assert.match(view.renderTodayBriefing([], NOW), /Chưa có bản tin/);
});

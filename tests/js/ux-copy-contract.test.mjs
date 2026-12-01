import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);

async function source(path) {
  return readFile(new URL(path, STATIC_ROOT), "utf8");
}

const [dashboard, todoView, inboxView, reviewView, responsiveCss] =
  await Promise.all([
    source("dashboard.html"),
    source("js/todo-view.js"),
    source("js/inbox-view.js"),
    source("js/handoff-review-view.js"),
    source("css/ux-responsive.css"),
  ]);

test("daily destinations with five primary tabs use stable Vietnamese presentation copy", () => {
  for (const [panel, label] of [
    ["today", "Hôm nay"],
    ["inbox", "Hộp nhận"],
    ["todos", "Công việc"],
    ["projects", "Mục tiêu"],
    ["pomodoro", "Tập trung"],
    ["chat", "Trò chuyện"],
  ]) {
    assert.match(
      dashboard,
      new RegExp(`data-panel="${panel}"[\\s\\S]{0,400}>${label}<`, "u"),
    );
  }
  assert.match(responsiveCss, /grid-template-columns: repeat\(5, minmax\(0, 1fr\)\)/u);
  assert.doesNotMatch(dashboard, />Review</u);
  assert.doesNotMatch(dashboard, />Public Research</u);
  assert.doesNotMatch(dashboard, />NEEDS_REVIEW</u);
});

test("common daily actions avoid implementation vocabulary", () => {
  assert.match(todoView, /Tạo công việc/u);
  assert.match(todoView, /Kiểm tra trước khi tạo/u);
  assert.match(todoView, /Lưu trữ/u);
  assert.doesNotMatch(todoView, /Tạo Todo|Xem trước Todo|>Archive</u);

  assert.match(inboxView, /Ghi nhanh/u);
  assert.match(inboxView, /Kiểm tra trước khi lưu/u);
  assert.doesNotMatch(
    inboxView,
    /Local Inbox|Capture mới|Xem preview|Project link|Tiêu đề Todo|Tiêu đề Note/u,
  );
});

test("advanced labels translate state while preserving code-owned values", () => {
  assert.match(dashboard, /<option value="needs_review">Cần xem lại<\/option>/u);
  assert.match(dashboard, /<option value="public_research">Tra cứu nguồn công khai<\/option>/u);
  assert.match(reviewView, /needs_review: "Cần xem lại"/u);
  assert.match(reviewView, /<details|createElement\("details"\)/u);
  assert.doesNotMatch(reviewView, /Provider:|Model:|Operator outcome/u);
});

test("connection copy states impact, safety, and a next step", async () => {
  const recovery = await source("js/connection-recovery-view.js");
  assert.match(recovery, /không bị thay đổi/u);
  assert.match(recovery, /Hãy nhập mã kết nối/u);
  assert.match(recovery, /Hãy kiểm tra trợ lý đang chạy trên Mac/u);
  assert.doesNotMatch(recovery, /Dashboard chưa kết nối/u);
});

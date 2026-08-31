import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);

async function source(path) {
  return readFile(new URL(path, STATIC_ROOT), "utf8");
}

const [
  activityView,
  approvalRuntime,
  auth,
  chat,
  cloudHandoff,
  dailyFocusView,
  dashboard,
  focusSessionView,
  projectView,
  todayView,
] = await Promise.all([
  source("js/activity-history-view.js"),
  source("js/approval-runtime.js"),
  source("js/auth.js"),
  source("js/chat.js"),
  source("js/cloud-handoff.js"),
  source("js/daily-focus-view.js"),
  source("dashboard.html"),
  source("js/focus-session-view.js"),
  source("js/project-view.js"),
  source("js/features/today/view.js"),
]);

function technicalDetails(sourceText) {
  return [...sourceText.matchAll(
    /<details class="technical-details">[\s\S]*?<\/details>/gu,
  )].map((match) => match[0]);
}

test("required plain-language labels replace the Phase 13 technical copy", () => {
  for (const copy of [
    "Việc quan trọng nhất",
    "Mục tiêu và cột mốc",
    "Mục tiêu hôm nay",
    "Kế hoạch tập trung trên máy",
    "Phiên tập trung",
    "Chỉ xử lý trên máy",
    "Chọn giao diện",
    "Tổng quan hôm nay",
    "Mã kết nối dashboard",
  ]) {
    assert.match(dashboard, new RegExp(copy, "u"), copy);
  }
  for (const oldCopy of [
    "Todo quan trọng nhất",
    "Project &amp; Milestone",
    "Daily target",
    "Daily Focus local",
    "Focus Session",
    "Theme đang có",
    "API Key của dashboard",
  ]) {
    assert.doesNotMatch(dashboard, new RegExp(oldCopy, "u"), oldCopy);
  }
});

test("technical auth terms remain available only inside closed details", () => {
  const details = technicalDetails(dashboard);
  assert.equal(details.length, 2);
  assert.ok(details.every((item) => item.includes("<summary>Chi tiết kỹ thuật</summary>")));
  const technicalCopy = details.join("\n");
  for (const term of ["API key", "sessionStorage", "polling", "local-only"]) {
    assert.match(technicalCopy, new RegExp(term, "u"), term);
  }
  const mainCopy = dashboard.replace(
    /<details class="technical-details">[\s\S]*?<\/details>/gu,
    "",
  );
  assert.doesNotMatch(mainCopy, /API key|sessionStorage|polling|local-only/iu);
});

test("auth, chat, and approval states use connection language without secrets", () => {
  assert.match(auth, /● Chưa kết nối/u);
  assert.match(auth, /Tự động cập nhật đã tạm dừng/u);
  assert.match(auth, /Mã kết nối đang thiếu hoặc không đúng/u);
  assert.doesNotMatch(auth, /● Chưa xác thực|Polling đã tạm dừng|API key/u);
  assert.match(chat, /mã kết nối hợp lệ trước khi gửi/u);
  assert.match(approvalRuntime, /mã kết nối hợp lệ trước khi duyệt hành động/u);
  const canary = "plain-language-secret-canary";
  assert.doesNotMatch(
    [auth, chat, approvalRuntime, dashboard].join("\n"),
    new RegExp(canary, "u"),
  );
});

test("Today, Focus, Projects, and Activity views keep plain empty and error copy", () => {
  assert.match(todayView, /Tổng quan hôm nay không tự chọn ưu tiên/u);
  assert.match(todayView, /Mục tiêu và lịch sử/u);
  assert.match(todayView, /không tự thực hiện hành động/u);
  assert.match(projectView, /cột mốc hoàn thành/u);
  assert.match(projectView, /Chưa có mục tiêu/u);
  assert.match(activityView, /Phiên tập trung/u);
  assert.match(activityView, /Mục tiêu và cột mốc/u);
  assert.match(focusSessionView, /Không gắn việc/u);
  assert.match(dailyFocusView, /Chọn một việc đang làm/u);
  assert.doesNotMatch(
    [todayView, projectView, activityView, focusSessionView, dailyFocusView].join("\n"),
    /"[^"\n]*(?:Daily Focus local|Daily target|Focus Session|Project \/ milestone|Todo không còn active)[^"\n]*"/u,
  );
});

test("plain Cloud copy preserves egress, no-fallback, and advisory boundaries", () => {
  const specialistPanel = dashboard.match(
    /<section id="cloud-handoff"[\s\S]*?<section id="todos"/u,
  )?.[0];
  assert.ok(specialistPanel);
  assert.match(specialistPanel, /Cloud vẫn bị khóa/u);
  assert.match(specialistPanel, /Chỉ nhập dữ liệu công khai/u);
  assert.match(specialistPanel, /nội dung công khai sẽ rời khỏi máy/iu);
  assert.match(specialistPanel, /lỗi trên máy không tự chuyển sang Cloud/iu);
  assert.match(cloudHandoff, /Lỗi trên máy không tự chuyển sang Cloud/u);
  assert.match(cloudHandoff, /Hãy kiểm tra bản xem trước trước khi xác nhận/u);
  assert.match(
    dashboard,
    /AI\s+không\s+thể\s+thay\s+đổi\s+số\s+liệu\s+hoặc\s+trạng\s+thái/u,
  );
  assert.match(dashboard, /Trợ lý chưa thay đổi dữ liệu cho tới khi bạn cho phép/u);
});

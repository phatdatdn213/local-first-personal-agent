import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const STATIC = new URL("../../src/interfaces/static/", import.meta.url);

async function source(path) {
  return readFile(new URL(path, STATIC), "utf8");
}

const [
  app,
  auth,
  chat,
  components,
  dashboard,
  focus,
  inbox,
  inboxController,
  projects,
  projectsController,
  tasks,
  today,
] = await Promise.all([
  source("js/app.js"),
  source("js/auth.js"),
  source("js/chat.js"),
  source("css/components.css"),
  source("dashboard.html"),
  source("js/focus-session-view.js"),
  source("js/inbox-view.js"),
  source("js/inbox.js"),
  source("js/project-view.js"),
  source("js/projects.js"),
  source("js/todo-view.js"),
  source("js/features/today/view.js"),
]);

test("all six guided empty states keep the approved copy and one primary CTA", () => {
  const contracts = [
    [today, "Bạn chưa có kế hoạch cho hôm nay.", "Chọn việc quan trọng"],
    [inbox, "Hộp nhận đang trống.", "Ghi lại điều đầu tiên"],
    [tasks, "Bạn chưa có công việc nào.", "Tạo công việc đầu tiên"],
    [projects, "Bạn chưa có mục tiêu đang thực hiện.", "Tạo mục tiêu đầu tiên"],
    [focus, "Chưa có phiên tập trung.", "Chọn việc để tập trung"],
    [
      dashboard,
      "Bạn có thể bắt đầu bằng một câu hỏi hoặc yêu cầu đơn giản.",
      "Nhập yêu cầu đầu tiên",
    ],
  ];
  for (const [value, title, action] of contracts) {
    assert.ok(value.includes(title), title);
    assert.ok(value.includes(action), action);
  }
  const assistantEmpty = dashboard.match(
    /id="chatEmptyState"[\s\S]*?<\/section>/u,
  )?.[0] || "";
  assert.equal((assistantEmpty.match(/<li>/gu) || []).length, 3);
  assert.equal((assistantEmpty.match(/<button/gu) || []).length, 1);
});

test("connection state owns blocked and offline precedence over every guided empty", () => {
  const guidedSources = `${dashboard}\n${today}\n${inbox}\n${tasks}\n${projects}\n${focus}`;
  for (const feature of ["today", "inbox", "tasks", "projects", "focus", "assistant"]) {
    assert.ok(
      guidedSources.includes(`guidedEmptyState = "${feature}"`) ||
      guidedSources.includes(`data-guided-empty-state="${feature}"`),
      feature,
    );
  }
  assert.match(
    components,
    /html:not\(\[data-dashboard-connection-state="ready"\]\) \.guided-empty-state\s*\{[\s\S]*?display:\s*none;/u,
  );
  assert.match(auth, /dataset\.dashboardConnectionState\s*=\s*nextState/u);
});

test("empty rendering and CTA presentation have no request or write authority", () => {
  for (const value of [today, inbox, projects, focus]) {
    assert.doesNotMatch(value, /\bfetch\s*\(|\bapi\s*\(|method:\s*["']POST/u);
  }
  assert.match(app, /showPanel\("chat",\s*\{ focus: true \}\);[\s\S]*?chatInput[\s\S]*?\.focus\(\)/u);
  assert.match(chat, /chatEmptyAction[\s\S]*?chatInput[\s\S]*?\.focus\(\)/u);
  assert.doesNotMatch(tasks, /data-todo-empty-action="create"[\s\S]*?data-todo-action=/u);
});

test("feature request failures suppress guided empty presentation", () => {
  assert.match(inboxController, /catch \(error\) \{\s*hideInboxEmptyState\(\)/u);
  assert.match(projectsController, /catch \(error\) \{\s*if \(!initialized \|\| revision !== pageRevision\) return false;\s*hideProjectEmptyState\(\)/u);
  assert.match(today, /dataReady/u);
});

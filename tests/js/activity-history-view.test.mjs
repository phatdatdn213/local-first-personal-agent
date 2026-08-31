import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

class FakeNode {
  constructor(tag = "div") {
    this.tagName = tag;
    this.children = [];
    this.className = "";
    this.disabled = false;
    this.hidden = false;
    this.textContent = "";
    this.value = "";
  }
  append(...nodes) { this.children.push(...nodes); }
  appendChild(node) { this.children.push(node); return node; }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  set innerHTML(_) { throw new Error("innerHTML is forbidden"); }
}

const nodes = new Map();
globalThis.document = {
  createElement(tag) { return new FakeNode(tag); },
  getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, new FakeNode());
    return nodes.get(id);
  },
};

const uiUrl = dataModule(
  "export const element = (id) => globalThis.document.getElementById(id);",
);
const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/activity-history-view.js", import.meta.url),
  "utf8",
);
const view = await import(dataModule(rawSource.replace('"./ui.js"', JSON.stringify(uiUrl))));

function flatten(node) {
  return [node.textContent, ...node.children.flatMap(flatten)].join(" ");
}

test("renders report numbers and untrusted reflection only as literal text", () => {
  view.renderActivityReview({
    start_date: "2026-08-12",
    end_date: "2026-08-12",
    timezone: "Asia/Ho_Chi_Minh",
    todos: {
      completed_count: 1,
      overdue_count: 1,
      deferred_count: 1,
      completed: [{ id: 1, title: "<img src=x onerror=alert(1)>" }],
      overdue: [],
      deferred: [],
    },
    focus: {
      completed_sessions: 1,
      abandoned_sessions: 0,
      total_seconds: 1500,
      sessions: [{
        local_date: "2026-08-12",
        todo_title: "Synthetic",
        project_title: null,
        duration_seconds: 1500,
        end_status: "completed",
        reflection: "<script>do not execute</script>",
      }],
    },
    projects: [{
      id: 1,
      title: "Project",
      todo_completed: 1,
      todo_total: 2,
      milestone_completed: 0,
      milestone_total: 1,
    }],
    daily_goals: [{
      local_date: "2026-08-12",
      target_sessions: 1,
      completed_sessions: 1,
      status: "met",
    }],
    missing_data: [
      "legacy_completed_todos_missing_completed_at",
      "legacy_browser_focus_history_not_imported",
    ],
  });
  const rendered = flatten(nodes.get("activityReviewDetails"));
  assert.match(rendered, /<img src=x onerror=alert\(1\)>/u);
  assert.match(rendered, /<script>do not execute<\/script>/u);
  assert.match(rendered, /việc 1\/2/u);
  assert.match(flatten(nodes.get("activityMissingData")), /không được tự nhập/u);
  assert.match(flatten(nodes.get("activityMissingData")), /thiếu thời điểm hoàn thành/u);
  assert.doesNotMatch(rawSource, /\.innerHTML\s*=/u);
});

test("coverage states the saved-data start and refuses to imply browser import", () => {
  view.renderActivityCoverage({
    ready: true,
    history_started_at: "2026-08-12T07:00:00Z",
  });
  assert.match(nodes.get("activityCoverage").textContent, /chỉ tính dữ liệu được lưu trên máy từ/u);
  assert.match(nodes.get("activityCoverage").textContent, /không được tự nhập/u);
});

test("read and write Activity permissions are projected independently", () => {
  view.setActivityPermissions({ readEnabled: true, writeEnabled: false });

  assert.equal(nodes.get("activityReviewPeriod").disabled, false);
  assert.equal(nodes.get("activityReviewAnchor").disabled, false);
  assert.equal(nodes.get("refreshActivityReviewButton").disabled, false);
  assert.equal(nodes.get("saveActivityFocusButton").disabled, true);
  assert.equal(nodes.get("saveDailyTargetButton").disabled, true);
  assert.equal(nodes.get("activityFocusWriteSection").hidden, true);
  assert.equal(nodes.get("activityTargetWriteSection").hidden, true);
  assert.equal(nodes.get("activityWriteCapabilityNotice").hidden, false);
});

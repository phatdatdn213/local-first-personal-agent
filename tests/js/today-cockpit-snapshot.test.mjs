import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/today/snapshot.js",
    import.meta.url,
  ),
  "utf8",
);
const moduleUrl = `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
const { buildTodayCockpitSnapshot, localDateKey } = await import(moduleUrl);

const NOW = Date.parse("2026-08-17T08:00:00+07:00");

test("Today Cockpit builds one deterministic local snapshot around explicit priority", () => {
  const snapshot = buildTodayCockpitSnapshot({
    activity: {
      daily_goals: [{
        completed_sessions: 1,
        local_date: "2026-08-17",
        status: "in_progress",
        target_sessions: 3,
      }],
    },
    calendar: [
      { start_at: "2026-08-17T11:00:00+07:00", title: "Lịch sau" },
      { start_at: "2026-08-17T09:00:00+07:00", title: "Lịch kế tiếp" },
    ],
    focus: {
      dailyFocus: { summary: { targetSessions: 2 } },
      focusSession: {
        activeSession: { todoTitle: "Todo A" },
        today: { sessions: 1 },
      },
      pomodoro: { mode: "focus", remainingSeconds: 900, running: true },
    },
    projects: [{
      id: 2,
      milestones: [{ id: 5, sequence: 1, status: "pending", title: "Mốc A" }],
      status: "active",
      title: "Project A",
      todos: [{ id: 7, milestone_id: 5 }],
    }],
    selectedTodoId: 7,
    todos: [{ due_at: "2026-08-18", id: 7, title: "Todo A" }],
  }, { now: NOW, timezone: "Asia/Ho_Chi_Minh" });

  assert.equal(snapshot.localDate, "2026-08-17");
  assert.equal(snapshot.selectedTodo.id, 7);
  assert.equal(snapshot.calendar.title, "Lịch kế tiếp");
  assert.deepEqual(snapshot.dailyTarget, {
    completedSessions: 1,
    status: "in_progress",
    targetSessions: 3,
  });
  assert.equal(snapshot.focus.running, true);
  assert.equal(snapshot.focus.dailyPlanTarget, 2);
  assert.deepEqual(snapshot.relatedProjects, [{
    id: 2,
    milestone: { id: 5, sequence: 1, status: "pending", title: "Mốc A" },
    status: "active",
    title: "Project A",
  }]);
});

test("Today Cockpit never chooses priority and bounds untrusted context", () => {
  const snapshot = buildTodayCockpitSnapshot({
    projects: Array.from({ length: 20 }, (_, index) => ({
      id: index + 1,
      status: "active",
      title: `Project ${index + 1}`,
      todos: [{ id: 7 }],
    })),
    todos: [{ id: 7, title: "Todo đầu tiên" }],
  }, { now: NOW, timezone: "Asia/Ho_Chi_Minh" });

  assert.equal(snapshot.selectedTodo, null);
  assert.deepEqual(snapshot.relatedProjects, []);
  assert.equal(localDateKey(NOW, "Asia/Ho_Chi_Minh"), "2026-08-17");
  assert.equal(source.includes("fetch("), false);
  assert.doesNotMatch(source, /POST|cloud|ollama|model/iu);
});

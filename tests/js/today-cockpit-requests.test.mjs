import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/today/requests.js",
    import.meta.url,
  ),
  "utf8",
);
const projectUrl = dataModule(`
  export const fetchProjectSchema = () => {};
  export const fetchProjectPage = () => {};
  export const fetchProjectDetail = () => {};
`);
const activityUrl = dataModule(`
  export const fetchActivitySchema = () => {};
  export const fetchActivityReview = () => {};
`);
const apiUrl = dataModule("export async function api() { return {}; }");
const accessUrl = dataModule("export const dashboardRequestAllowed = () => true;");
const requests = await import(dataModule(
  rawSource
    .replace('"../projects/requests.js"', JSON.stringify(projectUrl))
    .replace('"../activity-history/requests.js"', JSON.stringify(activityUrl))
    .replace('"../../api.js?v=20260916-todo-preview-1"', JSON.stringify(apiUrl))
    .replace('"../../access-capabilities.js?v=20260916-todo-preview-1"', JSON.stringify(accessUrl)),
));

test("Today read port uses only bounded current endpoints", async () => {
  const calls = [];
  const context = await requests.loadTodayCockpitContext(
    { localDate: "2026-08-17", timezone: "Asia/Ho_Chi_Minh" },
    {
      async fetchActivityReview(options) {
        calls.push(["activity-review", options]);
        return { daily_goals: [] };
      },
      async fetchActivitySchema() {
        calls.push(["activity-schema"]);
        return { ready: true };
      },
      async fetchProjectDetail(id) {
        calls.push(["project-detail", id]);
        return { id, status: "active", todos: [] };
      },
      async fetchProjectPage(options) {
        calls.push(["project-page", options]);
        return options.status === "active"
          ? { items: [{ id: 2 }, { id: 3 }] }
          : { items: [{ id: 4 }] };
      },
      async fetchProjectSchema() {
        calls.push(["project-schema"]);
        return { ready: true };
      },
      async fetchDailyBriefing(options) {
        calls.push(["daily-briefing", options]);
        return {
          schema_version: "assistant_daily_briefing.v1",
          suggestions: [], work_results: [],
          categories: { research_needs_review: [] },
        };
      },
      async fetchAutomationStatus() {
        calls.push(["automation-status"]);
        return { schema_version: "secretary_automation_status.v1", workflows: [] };
      },
    },
  );

  assert.deepEqual(context.projects.projects.map((item) => item.id), [2, 3, 4]);
  assert.equal(context.activity.review.daily_goals.length, 0);
  assert.deepEqual(calls.filter(([name]) => name === "project-page"), [
    ["project-page", { limit: 6, offset: 0, status: "active" }],
    ["project-page", { limit: 4, offset: 0, status: "paused" }],
  ]);
  assert.deepEqual(calls.find(([name]) => name === "activity-review"), [
    "activity-review",
    {
      anchorDate: "2026-08-17",
      period: "daily",
      timezone: "Asia/Ho_Chi_Minh",
    },
  ]);
  assert.equal((rawSource.match(/method:\s*["']POST["']/gu) || []).length, 0);
  assert.doesNotMatch(rawSource, /cloud|ollama|model/iu);
});

test("Today does not request sources excluded by the current profile", async () => {
  const context = await requests.loadTodayCockpitContext(
    { localDate: "2026-08-17", timezone: "UTC" },
    { requestAllowed: () => false },
  );
  assert.deepEqual(context.activity, { available: false });
  assert.deepEqual(context.projects, { available: false });
  assert.deepEqual(context.secretary.briefing, { available: false });
  assert.deepEqual(context.secretary.automationStatus, { available: false });
});

test("Today read lanes fail independently without fallback", async () => {
  const context = await requests.loadTodayCockpitContext(
    { localDate: "2026-08-17", timezone: "UTC" },
    {
      async fetchActivitySchema() { throw new Error("activity unavailable"); },
      async fetchProjectSchema() { return { ready: false }; },
      async fetchDailyBriefing() { throw new Error("secretary unavailable"); },
      async fetchAutomationStatus() { return { workflows: [] }; },
    },
  );
  assert.deepEqual(context.projects, { available: false, projects: [] });
  assert.deepEqual(context.activity, {
    available: false,
    failed: true,
    review: null,
  });
  assert.equal(context.secretary.briefing.failed, true);
  assert.equal(context.secretary.suggestions.failed, true);
});

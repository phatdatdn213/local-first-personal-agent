import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const rawSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/features/activity-history/requests.js",
    import.meta.url,
  ),
  "utf8",
);
const apiUrl = dataModule(`
  export const api = (...args) => {
    globalThis.__activityRequests.push(args);
    return args;
  };
`);
const requests = await import(
  dataModule(rawSource.replace('"../../api.js"', JSON.stringify(apiUrl)))
);

test("Activity request adapter preserves exact deterministic endpoints", () => {
  globalThis.__activityRequests = [];
  requests.fetchActivitySchema();
  requests.fetchActivityProjects();
  requests.fetchActivityReview({
    period: "weekly",
    anchorDate: "2026-08-20",
    timezone: "Asia/Ho_Chi_Minh",
  });
  requests.stageActivityAction({
    action: "set_daily_focus_target",
    local_date: "2026-08-20",
    timezone: "Asia/Ho_Chi_Minh",
    target_sessions: 3,
  });

  assert.deepEqual(globalThis.__activityRequests, [
    ["/activity-history/schema-status"],
    ["/projects?limit=50&offset=0"],
    [
      "/activity-history/review?period=weekly&anchor_date=2026-08-20&timezone=Asia%2FHo_Chi_Minh",
    ],
    [
      "/activity-history/actions",
      {
        method: "POST",
        isolatedProposal: true,
        omitSession: true,
        body: JSON.stringify({
          action: "set_daily_focus_target",
          local_date: "2026-08-20",
          timezone: "Asia/Ho_Chi_Minh",
          target_sessions: 3,
        }),
      },
    ],
  ]);
  assert.equal((rawSource.match(/method:\s*"POST"/gu) || []).length, 1);
  assert.doesNotMatch(rawSource, /method:\s*"(?:PUT|PATCH|DELETE)"/u);
});

import {
  fetchProjectDetail,
  fetchProjectPage,
  fetchProjectSchema,
} from "../projects/requests.js";
import {
  fetchActivityReview,
  fetchActivitySchema,
} from "../activity-history/requests.js";
import { api } from "../../api.js?v=20260916-todo-preview-1";
import { dashboardRequestAllowed } from "../../access-capabilities.js?v=20260916-todo-preview-1";

export const TODAY_PROJECT_LIMIT = 6;

const DEFAULT_REQUESTS = Object.freeze({
  requestAllowed: dashboardRequestAllowed,
  fetchActivityReview,
  fetchActivitySchema,
  fetchProjectDetail,
  fetchProjectPage,
  fetchProjectSchema,
  fetchDailyBriefing({ localDate, timezone }) {
    const query = new URLSearchParams({ date: localDate, timezone });
    return api(`/secretary/automation/daily-briefing?${query.toString()}`);
  },
  fetchAutomationStatus() {
    return api("/secretary/automation/status?limit=50");
  },
});

function safeProjectId(value) {
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
}

function uniqueProjectIds(items, limit) {
  const result = [];
  const seen = new Set();
  for (const item of Array.isArray(items) ? items : []) {
    const projectId = safeProjectId(item?.id);
    if (projectId === null || seen.has(projectId)) continue;
    seen.add(projectId);
    result.push(projectId);
    if (result.length >= limit) break;
  }
  return result;
}

async function loadProjectContext(requests) {
  const schema = await requests.fetchProjectSchema();
  if (schema?.ready !== true) {
    return Object.freeze({ available: false, projects: [] });
  }
  const active = await requests.fetchProjectPage({
    limit: TODAY_PROJECT_LIMIT,
    offset: 0,
    status: "active",
  });
  const activeIds = uniqueProjectIds(active?.items, TODAY_PROJECT_LIMIT);
  const remaining = TODAY_PROJECT_LIMIT - activeIds.length;
  let pausedIds = [];
  if (remaining > 0) {
    const paused = await requests.fetchProjectPage({
      limit: remaining,
      offset: 0,
      status: "paused",
    });
    pausedIds = uniqueProjectIds(paused?.items, remaining);
  }
  const projects = await Promise.all(
    [...activeIds, ...pausedIds].map((projectId) =>
      requests.fetchProjectDetail(projectId),
    ),
  );
  return Object.freeze({ available: true, projects: Object.freeze(projects) });
}

async function loadActivityContext(requests, { localDate, timezone }) {
  const schema = await requests.fetchActivitySchema();
  if (schema?.ready !== true) {
    return Object.freeze({ available: false, review: null });
  }
  const review = await requests.fetchActivityReview({
    anchorDate: localDate,
    period: "daily",
    timezone,
  });
  return Object.freeze({ available: true, review });
}

function laneResult(result, emptyValue) {
  if (result.status === "fulfilled") return result.value;
  return Object.freeze({ ...emptyValue, failed: true });
}

export async function loadTodayCockpitContext(
  { localDate, timezone },
  requests = DEFAULT_REQUESTS,
) {
  const allowed = requests.requestAllowed ?? (() => true);
  const unavailable = Object.freeze({ available: false });
  const [projects, activity, briefing, automationStatus] = await Promise.allSettled([
    allowed("/projects/schema-status") && allowed("/projects")
      ? loadProjectContext(requests) : unavailable,
    allowed("/activity-history/schema-status") && allowed("/activity-history/review")
      ? loadActivityContext(requests, { localDate, timezone }) : unavailable,
    allowed("/secretary/automation/daily-briefing")
      ? requests.fetchDailyBriefing({ localDate, timezone }) : unavailable,
    allowed("/secretary/automation/status") ? requests.fetchAutomationStatus() : unavailable,
  ]);
  const briefingLane = laneResult(briefing, {
    suggestions: [], work_results: [], categories: { research_needs_review: [] },
  });
  return Object.freeze({
    activity: laneResult(activity, { available: false, review: null }),
    projects: laneResult(projects, { available: false, projects: [] }),
    secretary: {
      automationStatus: laneResult(automationStatus, { workflows: [] }),
      briefing: briefingLane,
      researchResults: {
        failed: briefingLane.failed === true,
        items: briefingLane.categories?.research_needs_review || [],
      },
      suggestions: {
        failed: briefingLane.failed === true,
        items: briefingLane.suggestions || [],
      },
      workResults: {
        failed: briefingLane.failed === true,
        items: briefingLane.work_results || [],
      },
    },
  });
}

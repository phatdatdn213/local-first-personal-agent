import { api } from "../../api.js";

export function fetchActivitySchema() {
  return api("/activity-history/schema-status");
}

export function fetchActivityProjects() {
  return api("/projects?limit=50&offset=0");
}

export function fetchActivityReview({ period, anchorDate, timezone }) {
  const query = new URLSearchParams({
    period,
    anchor_date: anchorDate,
    timezone,
  });
  return api(`/activity-history/review?${query}`);
}

export function stageActivityAction(payload) {
  return api("/activity-history/actions", {
    method: "POST",
    omitSession: true,
    body: JSON.stringify(payload),
  });
}

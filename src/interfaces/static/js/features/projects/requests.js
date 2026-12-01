import { api } from "../../api.js";

export function fetchProjectSchema() {
  return api("/projects/schema-status");
}

export function fetchProjectPage({ limit, offset, status = "" }) {
  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (status) query.set("status", status);
  return api(`/projects?${query}`);
}

export function fetchProjectDetail(projectId) {
  return api(`/projects/${projectId}`);
}

export function fetchProjectTodos() {
  return api("/todos?status=all");
}

export function stageProjectAction(payload) {
  return api("/projects/actions", {
    method: "POST",
    isolatedProposal: true,
    body: JSON.stringify(payload),
  });
}

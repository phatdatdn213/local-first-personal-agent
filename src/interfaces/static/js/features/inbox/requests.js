import { api } from "../../api.js";

export function fetchInboxSchema() {
  return api("/inbox/schema-status");
}

export function fetchInboxPage({ limit, offset, state = "" }) {
  const query = new URLSearchParams({
    limit: String(limit),
    offset: String(offset),
  });
  if (state) query.set("state", state);
  return api(`/inbox?${query}`);
}

export function fetchInboxProjects() {
  return api("/projects?limit=50&offset=0");
}

export function stageInboxAction(payload) {
  return api("/inbox/actions", {
    method: "POST",
    isolatedProposal: true,
    body: JSON.stringify(payload),
  });
}

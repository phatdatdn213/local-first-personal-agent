import { api } from "../../api.js";

export function fetchTodos() {
  return api("/todos?status=all");
}

export function fetchRepeatRules() {
  return api("/todos/repeat-rules");
}

export function stageTodoProposal(payload) {
  return api("/todos/proposals", {
    method: "POST",
    isolatedProposal: true,
    body: JSON.stringify(payload),
    omitSession: true,
  });
}

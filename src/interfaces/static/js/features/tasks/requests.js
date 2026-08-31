import { api } from "../../api.js";

export function fetchTodos() {
  return api("/todos?status=all");
}

export function stageTodoProposal(payload) {
  return api("/todos/proposals", {
    method: "POST",
    body: JSON.stringify(payload),
    omitSession: true,
  });
}

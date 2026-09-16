import { api } from "../../api.js?v=20260916-todo-preview-1";

export function stageSecretarySuggestion(proposal) {
  if (proposal?.kind !== "todo" || typeof proposal?.payload !== "object") {
    throw new Error("Đề xuất không hợp lệ.");
  }
  return api("/secretary/proposals/todo", {
    method: "POST",
    omitSession: true,
    body: JSON.stringify(proposal.payload),
  });
}

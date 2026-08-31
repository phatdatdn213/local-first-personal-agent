export function isReadableAssistantResponse({
  finished,
  pendingApprovals,
  response,
  source,
} = {}) {
  return (
    source === "chat" &&
    finished === true &&
    Array.isArray(pendingApprovals) &&
    pendingApprovals.length === 0 &&
    typeof response === "string" &&
    response.trim().length > 0
  );
}

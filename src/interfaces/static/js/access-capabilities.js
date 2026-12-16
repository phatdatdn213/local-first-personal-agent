const PROFILES = new Set([
  "local_full",
  "tailnet_read_only",
  "tailnet_todo_write",
  "tailnet_work_write",
]);
const METHODS = new Set(["GET", "HEAD", "POST", "DELETE"]);
const REMOTE_CAPABILITIES = Object.freeze([
  "todo_create", "todo_edit", "todo_complete", "todo_archive", "todo_restore",
  "projects", "calendar_local", "inbox_read", "inbox_capture",
  "inbox_triage", "inbox_to_todo", "inbox_to_note", "inbox_to_project",
  "notes_read", "knowledge_save", "notes_metadata_review", "activity_write", "morning_briefing_read", "scheduled_read",
  "local_ai_status_read",
  "research_read",
  "secretary_read", "secretary_proposal", "context_exchange",
]);
let current = null;

function validPath(value) {
  return (
    typeof value === "string" &&
    value.startsWith("/") &&
    value.length <= 200 &&
    !value.includes("*")
  );
}

function normalize(value) {
  if (
    value?.schema_version !== "access_capabilities.v1" ||
    !PROFILES.has(value?.profile) ||
    typeof value?.read_only !== "boolean" ||
    !Array.isArray(value?.allowed_api_requests) ||
    value.allowed_api_requests.length > 100
  ) {
    throw new Error("Invalid access capability projection.");
  }
  const allowed = value.allowed_api_requests.map((item) => {
    const method = String(item?.method || "").toUpperCase();
    const path = item?.path;
    if (!METHODS.has(method) || !validPath(path)) {
      throw new Error("Invalid access capability route.");
    }
    return Object.freeze({ method, path });
  });
  const remoteCapabilities = Object.assign(
    Object.fromEntries(REMOTE_CAPABILITIES.map((key) => [
      key,
      key === "todo_create" && value.profile === "tailnet_todo_write",
    ])),
    value.remote_write_capabilities ?? {},
  );
  if (
    (value.profile === "tailnet_work_write" &&
      value.remote_write_capabilities === undefined) ||
    typeof remoteCapabilities !== "object" ||
    remoteCapabilities === null ||
    !REMOTE_CAPABILITIES.every(
      (key) => typeof remoteCapabilities[key] === "boolean",
    )
  ) {
    throw new Error("Invalid remote write capability projection.");
  }
  return Object.freeze({
    runtimeCapabilities: Object.freeze({
      chat: value.runtime_capabilities?.chat !== false,
      personalOsLocal: value.runtime_capabilities?.personal_os_local === true,
      timezone: value.runtime_capabilities?.timezone || "Asia/Ho_Chi_Minh",
    }),
    schemaVersion: value.schema_version,
    profile: value.profile,
    readOnly: value.read_only,
    persistentApprovalAllowed: value.persistent_approval_allowed === true,
    remoteWriteDomain:
      value.remote_write_domain === "todo_create" ? "todo_create" : null,
    remoteWriteCapabilities: Object.freeze(Object.fromEntries(
      REMOTE_CAPABILITIES.map((key) => [
        key.replace(/_./gu, (part) => part[1].toUpperCase()),
        remoteCapabilities[key],
      ]),
    )),
    allowedRequests: Object.freeze(allowed),
  });
}

function matchesPath(template, requestPath) {
  const templateParts = template.split("/");
  const requestParts = requestPath.split("/");
  if (templateParts.length !== requestParts.length) return false;
  return templateParts.every((part, index) =>
    part.startsWith("{") && part.endsWith("}")
      ? Boolean(requestParts[index])
      : part === requestParts[index]
  );
}

export function applyAccessCapabilities(value) {
  current = null;
  current = normalize(value);
  return current;
}

export function currentAccessCapabilities() {
  return current;
}

export function dashboardRequestAllowed(path, options = {}) {
  if (current === null) return true;
  const method = String(options.method || "GET").toUpperCase();
  const requestPath = String(path || "").split("?", 1)[0];
  return current.allowedRequests.some(
    (item) => item.method === method && matchesPath(item.path, requestPath),
  );
}

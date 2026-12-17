import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../../src/interfaces/static/js/access-capabilities.js", import.meta.url),
  "utf8",
);
const capabilities = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);
const {
  applyAccessCapabilities,
  currentAccessCapabilities,
  dashboardRequestAllowed,
} = capabilities;

function dataModule(value) {
  return `data:text/javascript;base64,${Buffer.from(value).toString("base64")}`;
}

test("TAILNET_READ_ONLY blocks browser requests outside the exact server projection", () => {
  const value = applyAccessCapabilities({
    schema_version: "access_capabilities.v1",
    profile: "tailnet_read_only",
    read_only: true,
    allowed_api_requests: [
      { method: "GET", path: "/access-capabilities" },
      { method: "GET", path: "/health" },
      { method: "GET", path: "/todos" },
    ],
  });

  assert.equal(value.readOnly, true);
  assert.equal(currentAccessCapabilities().profile, "tailnet_read_only");
  assert.equal(dashboardRequestAllowed("/todos"), true);
  assert.equal(dashboardRequestAllowed("/todos?include_completed=true"), true);
  assert.equal(
    dashboardRequestAllowed("/research-notes/search", { method: "POST" }),
    false,
  );
  assert.equal(dashboardRequestAllowed("/notes"), false);
  assert.equal(dashboardRequestAllowed("/session", { method: "DELETE" }), false);
});

test("LOCAL_FULL preserves requests present in its exact projection", () => {
  applyAccessCapabilities({
    schema_version: "access_capabilities.v1",
    profile: "local_full",
    read_only: false,
    allowed_api_requests: [
      { method: "POST", path: "/chat" },
      { method: "GET", path: "/projects/{project_id}" },
      { method: "DELETE", path: "/session" },
    ],
  });

  assert.equal(dashboardRequestAllowed("/chat", { method: "POST" }), true);
  assert.equal(dashboardRequestAllowed("/projects/42"), true);
  assert.equal(dashboardRequestAllowed("/session", { method: "DELETE" }), true);
  assert.equal(dashboardRequestAllowed("/unknown"), false);
});

test("TAILNET_TODO_WRITE permits only Todo preview and one-time approval routes", () => {
  const value = applyAccessCapabilities({
    schema_version: "access_capabilities.v1",
    profile: "tailnet_todo_write",
    read_only: false,
    persistent_approval_allowed: false,
    remote_write_domain: "todo_create",
    allowed_api_requests: [
      { method: "GET", path: "/todos" },
      { method: "POST", path: "/todos/proposals" },
      { method: "GET", path: "/approvals" },
      { method: "POST", path: "/approvals/{action_id}/approve" },
      { method: "POST", path: "/approvals/{action_id}/reject" },
    ],
  });

  assert.equal(value.profile, "tailnet_todo_write");
  assert.equal(value.persistentApprovalAllowed, false);
  assert.equal(value.remoteWriteDomain, "todo_create");
  assert.equal(
    dashboardRequestAllowed("/todos/proposals", { method: "POST" }),
    true,
  );
  assert.equal(dashboardRequestAllowed("/chat", { method: "POST" }), false);
  assert.equal(
    dashboardRequestAllowed("/projects/actions", { method: "POST" }),
    false,
  );
});

test("TAILNET_WORK_WRITE keeps Project and Calendar capabilities independent", () => {
  const value = applyAccessCapabilities({
    schema_version: "access_capabilities.v1",
    profile: "tailnet_work_write",
    read_only: false,
    persistent_approval_allowed: false,
    remote_write_domain: null,
    remote_write_capabilities: {
      todo_create: false,
      projects: true,
      calendar_local: true,
      inbox_read: true,
      inbox_capture: true,
      inbox_triage: true,
      inbox_to_todo: true,
      inbox_to_note: true,
      inbox_to_project: true,
      notes_read: true,
      local_ai_status_read: true,
      research_read: true,
    },
    allowed_api_requests: [
      { method: "GET", path: "/projects" },
      { method: "GET", path: "/calendar" },
      { method: "POST", path: "/research-notes/search" },
      { method: "POST", path: "/projects/actions" },
      { method: "POST", path: "/calendar/actions" },
      { method: "GET", path: "/approvals" },
      { method: "POST", path: "/approvals/{action_id}/approve" },
      { method: "POST", path: "/approvals/{action_id}/reject" },
    ],
  });

  assert.deepEqual(value.remoteWriteCapabilities, {
    todoCreate: false,
    todoEdit: false,
    todoComplete: false,
    todoArchive: false,
    todoRestore: false,
    projects: true,
    calendarLocal: true,
    inboxRead: true,
    inboxCapture: true,
    inboxTriage: true,
    inboxToTodo: true,
    inboxToNote: true,
    inboxToProject: true,
    notesRead: true,
    knowledgeSave: false,
    notesMetadataReview: false,
    activityWrite: false,
    morningBriefingRead: false,
    scheduledRead: false,
    localAiStatusRead: true,
    researchRead: true,
    secretaryRead: false,
    secretaryProposal: false,
    contextExchange: false,
  });
  assert.equal(
    dashboardRequestAllowed("/projects/actions", { method: "POST" }),
    true,
  );
  assert.equal(
    dashboardRequestAllowed("/calendar/actions", { method: "POST" }),
    true,
  );
  assert.equal(dashboardRequestAllowed("/chat", { method: "POST" }), false);
});

test("malformed capability data fails closed and cannot retain stale authority", () => {
  assert.throws(
    () =>
      applyAccessCapabilities({
        schema_version: "access_capabilities.v1",
        profile: "tailnet_read_only",
        read_only: true,
        allowed_api_requests: [{ method: "POST", path: "/unsafe/*" }],
      }),
    /Invalid access capability route/u,
  );
  assert.equal(currentAccessCapabilities(), null);
});

test("dashboard API emits no blocked POST after loading TAILNET_READ_ONLY", async () => {
  let apiSource = await readFile(
    new URL("../../src/interfaces/static/js/api.js", import.meta.url),
    "utf8",
  );
  apiSource = apiSource
    .replace(
      '"./state.js"',
      JSON.stringify(
        dataModule(
          "export const state = {apiKey: 'key', sessionId: '', authRevision: 0}; export const expireApiKeyIfNeeded = () => false;",
        ),
      ),
    )
    .replace(
      '"./api-error.js"',
      JSON.stringify(
        dataModule(
          "export const apiErrorMessage = (body, status) => `${status}:${body}`;",
        ),
      ),
    )
    .replace(
      '"./access-capabilities.js?v=20260916-todo-preview-1"',
      JSON.stringify(dataModule(source)),
    );
  const dashboardApi = await import(dataModule(apiSource));
  const calls = [];
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (path, options) => {
    calls.push({ options, path });
    return {
      ok: true,
      async json() {
        return {
          schema_version: "access_capabilities.v1",
          profile: "tailnet_read_only",
          read_only: true,
          allowed_api_requests: [
            { method: "GET", path: "/access-capabilities" },
            { method: "GET", path: "/todos" },
          ],
        };
      },
    };
  };
  try {
    await dashboardApi.loadAccessCapabilities();
    await assert.rejects(
      dashboardApi.api("/research-notes/search", {
        method: "POST",
        body: JSON.stringify({ query: "synthetic" }),
      }),
      (error) => error?.status === 403,
    );
  } finally {
    globalThis.fetch = originalFetch;
  }

  assert.deepEqual(calls.map((call) => call.path), ["/access-capabilities"]);
});

test("dashboard loads capability before Todo and optional POST refreshes", async () => {
  const appSource = await readFile(
    new URL("../../src/interfaces/static/js/app.js", import.meta.url),
    "utf8",
  );
  const capabilityIndex = appSource.indexOf("await loadAccessCapabilities()");
  const todoIndex = appSource.indexOf("await fetchTodos()", capabilityIndex);
  const optionalIndex = appSource.indexOf("refreshLibrary", todoIndex);

  assert.ok(capabilityIndex > 0);
  assert.ok(todoIndex > capabilityIndex);
  assert.ok(optionalIndex > todoIndex);
});

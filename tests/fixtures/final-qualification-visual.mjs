const EXPECTED_SYNTHETIC_KEY = "phase145-visual-key";
const allowedStates = new Set([
  "action",
  "empty",
  "error",
  "loading",
  "locked",
  "offline",
  "populated",
  "vault_drift",
]);
const requestedState = new URLSearchParams(location.search).get("visualState");
const visualState = allowedStates.has(requestedState) ? requestedState : "empty";

const evidence = {
  cloudCalls: 0,
  domainWrites: 0,
  embeddingCalls: 0,
  externalRequests: 0,
  migrationCalls: 0,
  modelCalls: 0,
  realCredentials: 0,
  realUserData: 0,
  requests: [],
};

function publishEvidence() {
  document.documentElement.dataset.visualSafety = JSON.stringify({
    cloudCalls: evidence.cloudCalls,
    domainWrites: evidence.domainWrites,
    embeddingCalls: evidence.embeddingCalls,
    externalRequests: evidence.externalRequests,
    migrationCalls: evidence.migrationCalls,
    modelCalls: evidence.modelCalls,
    realCredentials: evidence.realCredentials,
    realUserData: evidence.realUserData,
  });
}

if (visualState === "action") {
  sessionStorage.setItem("tro-li-session-id", "phase145-synthetic-session");
  sessionStorage.setItem("tro-li-session-mode", "local_assistant");
} else {
  sessionStorage.removeItem("tro-li-session-id");
  sessionStorage.removeItem("tro-li-session-mode");
}

function json(value, status = 200) {
  return new Response(JSON.stringify(value), {
    headers: { "Content-Type": "application/json" },
    status,
  });
}

function boundedInteger(value, fallback) {
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed >= 0 ? parsed : fallback;
}

function emptyPage(url, defaultLimit) {
  return {
    has_more: false,
    items: [],
    limit: boundedInteger(url.searchParams.get("limit"), defaultLimit),
    offset: boundedInteger(url.searchParams.get("offset"), 0),
  };
}

const syntheticTodos = Object.freeze([
  Object.freeze({
    created_at: "2026-08-18T08:00:00+07:00",
    description: "Dữ liệu synthetic cho qualification giao diện.",
    due_at: "2026-08-19T17:00:00+07:00",
    id: 14501,
    status: "active",
    title: "Chuẩn bị kế hoạch synthetic hôm nay",
  }),
  Object.freeze({
    completed_at: "2026-08-18T09:30:00+07:00",
    created_at: "2026-08-17T08:00:00+07:00",
    id: 14502,
    status: "completed",
    title: "Rà soát giao diện synthetic",
  }),
]);

const syntheticProject = Object.freeze({
  created_at: "2026-08-18T08:00:00+07:00",
  data_class: "local_only",
  description: "Dữ liệu synthetic để kiểm tra bố cục Mục tiêu.",
  due_at: "2026-09-30",
  goal: "Hoàn thiện trải nghiệm dashboard trên Mac và iPhone",
  id: 14501,
  milestones: Object.freeze([
    Object.freeze({
      due_at: "2026-09-15",
      id: 14511,
      sequence: 1,
      status: "pending",
      title: "Rà soát giao diện",
      todo_completed: 0,
      todo_total: 1,
    }),
  ]),
  milestones_has_more: false,
  progress: Object.freeze({
    milestone_completed: 0,
    milestone_total: 1,
    todo_completed: 0,
    todo_total: 1,
  }),
  status: "active",
  title: "Mục tiêu synthetic",
  todos: Object.freeze([
    Object.freeze({
      completed: false,
      id: 14501,
      milestone_title: "Rà soát giao diện",
      title: "Chuẩn bị kế hoạch synthetic hôm nay",
    }),
  ]),
  todos_has_more: false,
  updated_at: "2026-09-01T22:00:00+07:00",
});

const syntheticApproval = Object.freeze({
  allow_always: false,
  id: "phase145-synthetic-approval",
  presentation: Object.freeze({
    can_approve: true,
    description: "Minh họa một hành động đang chờ trong dữ liệu synthetic.",
    fields: Object.freeze([
      Object.freeze({ label: "Công việc", value: "Kế hoạch synthetic" }),
    ]),
    impact: "Không có dữ liệu nào thay đổi trong qualification read-only.",
    title: "Hành động synthetic đang chờ",
  }),
});

const syntheticSuggestions = Object.freeze([
  Object.freeze({
    id: "31313131313131313131313131313131",
    kind: "overdue_todo",
    priority: "high",
    proposal: null,
    summary: "Việc synthetic đã quá hạn; trợ lý chỉ nhắc, không tự sửa.",
    title: "Công việc đã quá hạn",
  }),
  Object.freeze({
    id: "32323232323232323232323232323232",
    kind: "pending_decision",
    priority: "medium",
    proposal: null,
    summary: "Một đề xuất synthetic đang chờ bạn xem xét.",
    title: "Đề xuất đang chờ quyết định",
  }),
  Object.freeze({
    id: "34343434343434343434343434343434",
    kind: "work_result_action_item",
    priority: "medium",
    proposal: Object.freeze({
      kind: "todo",
      payload: Object.freeze({
        client_request_id: "secretary-suggestion:34343434343434343434343434343434",
        data_class: "local_only",
        title: "Thực hiện bước tiếp theo synthetic",
      }),
    }),
    summary: "Bước tiếp theo được lấy từ Work Result; nút chỉ tạo đề xuất.",
    title: "Bước tiếp theo từ kết quả công việc",
  }),
]);

const syntheticWorkResults = Object.freeze([Object.freeze({
  provenance: Object.freeze({
    execution_channel: "local",
    model_id: "synthetic-local-model",
    provider_id: "synthetic-local-provider",
    workflow: "learning_plan",
  }),
  relations: Object.freeze({
    execution_id: "33333333333333333333333333333333",
    knowledge_note: "specialist-33333333333333333333333333333333",
  }),
  schema_version: "assistant_work_result.v1",
  status: "completed",
  summary: "Đã tạo kế hoạch synthetic và lưu một managed Markdown body.",
  title: "Kế hoạch học tập",
})]);

const syntheticAllowedRequests = Object.freeze([
  "/access-capabilities",
  "/health",
  "/todos",
  "/calendar",
  "/memories",
  "/notes",
  "/notes/vault-health",
  "/notes/{note_id}",
  "/scheduled",
  "/profile",
  "/approvals",
  "/inbox/schema-status",
  "/inbox",
  "/inbox/{item_id}",
  "/projects/schema-status",
  "/projects",
  "/projects/{project_id}",
  "/activity-history/schema-status",
  "/activity-history/review",
  "/secretary/automation/daily-briefing",
  "/secretary/automation/status",
  "/morning-briefings",
  "/ask-my-knowledge/status",
  "/orchestrator/cloud/status",
  "/orchestrator/cloud/executions",
  "/orchestrator/cloud/executions/{execution_id}",
].map((path) => Object.freeze({ method: "GET", path })));

globalThis.fetch = async (input, options = {}) => {
  const url = new URL(String(input), globalThis.location.origin);
  const method = String(options.method || "GET").toUpperCase();
  evidence.requests.push({ method, path: url.pathname });

  if (url.origin !== globalThis.location.origin) {
    evidence.cloudCalls += 1;
    evidence.externalRequests += 1;
    publishEvidence();
    return json({ detail: "external_request_blocked" }, 451);
  }
  if (/embed/iu.test(url.pathname)) evidence.embeddingCalls += 1;
  if (/\/migrat/iu.test(url.pathname)) evidence.migrationCalls += 1;
  if (method === "POST" && /\/orchestrator\//u.test(url.pathname)) {
    evidence.modelCalls += 1;
  }

  const readOnlyPost =
    method === "POST" && url.pathname === "/research-notes/search";
  if (method !== "GET" && !readOnlyPost) {
    evidence.domainWrites += 1;
    publishEvidence();
    return json({ detail: "visual_fixture_is_read_only" }, 405);
  }

  const headers = new Headers(options.headers || {});
  if (headers.get("X-API-Key") !== EXPECTED_SYNTHETIC_KEY) {
    publishEvidence();
    return json({ detail: "Invalid API key" }, 401);
  }
  if (visualState === "offline") {
    publishEvidence();
    throw new TypeError("synthetic_offline");
  }

  publishEvidence();
  if (url.pathname === "/health") {
    return json({ status: "ok", version: "phase14.5-visual" });
  }
  if (url.pathname === "/access-capabilities") {
    const locked = visualState === "locked";
    return json({
      allowed_api_requests: (locked ? syntheticAllowedRequests : [
        ...syntheticAllowedRequests,
        { method: "POST", path: "/research-notes/search" },
        { method: "POST", path: "/todos/proposals" },
        { method: "POST", path: "/inbox/actions" },
        { method: "POST", path: "/projects/actions" },
        { method: "POST", path: "/calendar/actions" },
        { method: "POST", path: "/activity-history/actions" },
        { method: "POST", path: "/notes/actions" },
        { method: "POST", path: "/approvals/{action_id}/approve" },
        { method: "POST", path: "/approvals/{action_id}/reject" },
      ]),
      persistent_approval_allowed: false,
      profile: locked ? "tailnet_read_only" : "tailnet_work_write",
      read_only: locked,
      remote_write_capabilities: {
        activity_write: !locked,
        calendar_local: !locked,
        inbox_capture: !locked,
        inbox_read: !locked,
        inbox_to_note: !locked,
        inbox_to_project: !locked,
        inbox_to_todo: !locked,
        inbox_triage: !locked,
        knowledge_save: !locked,
        local_ai_status_read: !locked,
        morning_briefing_read: !locked,
        notes_read: !locked,
        notes_metadata_review: !locked,
        projects: !locked,
        scheduled_read: !locked,
        todo_archive: !locked,
        todo_complete: !locked,
        todo_create: !locked,
        todo_edit: !locked,
        todo_restore: !locked,
      },
      schema_version: "access_capabilities.v1",
    });
  }
  if (visualState === "loading") {
    return new Promise(() => {});
  }
  if (visualState === "error") {
    throw new TypeError("synthetic_domain_unavailable");
  }
  if (url.pathname === "/todos") {
    return json(visualState === "populated" ? syntheticTodos : []);
  }
  if (url.pathname === "/calendar") {
    return json(
      visualState === "populated"
        ? [
            {
              end_at: "2026-08-18T15:00:00+07:00",
              start_at: "2026-08-18T14:00:00+07:00",
              title: "Review synthetic",
            },
          ]
        : [],
    );
  }
  if (["/memories", "/notes", "/scheduled"].includes(url.pathname)) {
    return json([]);
  }
  if (url.pathname === "/notes/vault-health") {
    const changed = visualState === "vault_drift";
    return json({
      status: changed ? "review_required" : "healthy",
      managed_count: changed ? 3 : 2,
      healthy_count: 2,
      drift_count: changed ? 1 : 0,
      error_count: 0,
      orphan_count: 0,
      items: changed
        ? [{
            slug: "synthetic-note",
            status: "metadata_review_required",
            fingerprint: "a".repeat(64),
            candidate_title: "Tiêu đề đã sửa trong Obsidian",
            candidate_tags: ["synthetic"],
          }]
        : [],
    });
  }
  if (url.pathname === "/profile") {
    return json({
      context:
        visualState === "populated" ? "Hồ sơ synthetic cho qualification." : "",
    });
  }
  if (url.pathname === "/approvals") {
    return json(visualState === "action" ? [syntheticApproval] : []);
  }
  if (url.pathname === "/inbox/schema-status") {
    return json({
      current_version: 1,
      migration_required: false,
      ready: true,
      target_version: 1,
    });
  }
  if (url.pathname === "/inbox") return json(emptyPage(url, 25));
  if (url.pathname === "/projects/schema-status") {
    return json({
      current_version: 2,
      migration_required: false,
      ready: true,
      target_version: 2,
    });
  }
  if (url.pathname === "/projects") {
    const page = emptyPage(url, 25);
    if (visualState === "populated") page.items = [syntheticProject];
    return json(page);
  }
  if (url.pathname === `/projects/${syntheticProject.id}`) {
    return json(syntheticProject);
  }
  if (url.pathname === "/activity-history/schema-status") {
    return json({
      current_version: 0,
      migration_required: true,
      ready: false,
      target_version: 1,
    });
  }
  if (url.pathname === "/secretary/automation/daily-briefing") {
    return json({
      schema_version: "assistant_daily_briefing.v1",
      canonical_fingerprint: "a".repeat(64),
      fresh_until: "2099-01-01T00:00:00+00:00",
      suggestions: ["populated", "action"].includes(visualState)
        ? syntheticSuggestions
        : [],
      work_results: visualState === "populated" ? syntheticWorkResults : [],
      categories: {
        research_needs_review: [],
      },
    });
  }
  if (url.pathname === "/secretary/automation/status") {
    return json({
      schema_version: "secretary_automation_status.v1",
      checked_at: "2026-09-08T00:00:00+00:00",
      workflows: [
        "morning_briefing", "daily_review", "weekly_review",
        "work_result_capture", "notification",
      ].map((workflow) => ({
        workflow,
        freshness: visualState === "offline" ? "offline" : "fresh",
        last_state: visualState === "offline" ? null : "completed",
        last_finished_at: "2026-09-08T00:00:00+00:00",
        outcome_code: visualState === "offline" ? null : "automation_completed",
        retry_allowed: false,
      })),
    });
  }
  if (url.pathname === "/ask-my-knowledge/status") {
    return json({ enabled: false });
  }
  if (url.pathname === "/research-notes/search") {
    return json(emptyPage(url, 50));
  }
  if (url.pathname === "/orchestrator/cloud/status") {
    return json({
      api_available: false,
      available: false,
      local_available: false,
      local_workflows: [],
      manual_available: false,
      message: "Synthetic fixture không kích hoạt specialist.",
    });
  }
  if (url.pathname === "/orchestrator/cloud/executions") {
    return json({
      items: [],
      limit: boundedInteger(url.searchParams.get("limit"), 10),
      next_offset: null,
      offset: boundedInteger(url.searchParams.get("offset"), 0),
      schema_version: "specialist_lifecycle_page.v1",
      state_filter: url.searchParams.get("state"),
    });
  }
  return json({ detail: "synthetic_route_not_found" }, 404);
};

publishEvidence();
await import("/static/js/app.js?v=20260908-phase33-1");
document.documentElement.dataset.visualReady = "true";
document.documentElement.dataset.visualState = visualState;
publishEvidence();

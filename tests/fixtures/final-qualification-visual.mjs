const EXPECTED_SYNTHETIC_KEY = "phase145-visual-key";
const allowedStates = new Set(["empty", "offline", "populated", "action"]);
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
      current_version: 1,
      migration_required: false,
      ready: true,
      target_version: 1,
    });
  }
  if (url.pathname === "/projects") return json(emptyPage(url, 25));
  if (url.pathname === "/activity-history/schema-status") {
    return json({
      current_version: 0,
      migration_required: true,
      ready: false,
      target_version: 1,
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
await import("/static/js/app.js?v=20260827-phase20-inbox-triage-3");
document.documentElement.dataset.visualReady = "true";
document.documentElement.dataset.visualState = visualState;
publishEvidence();

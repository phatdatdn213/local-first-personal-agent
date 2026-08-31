const EXPECTED_SYNTHETIC_KEY = "phase143-visual-key";

const evidence = {
  domainWriteAttempts: 0,
  externalRequests: 0,
  requests: [],
};
globalThis.__guidedEmptyVisualEvidence = evidence;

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

globalThis.fetch = async (input, options = {}) => {
  const url = new URL(String(input), globalThis.location.origin);
  const method = String(options.method || "GET").toUpperCase();
  evidence.requests.push({ method, path: url.pathname });

  if (url.origin !== globalThis.location.origin) {
    evidence.externalRequests += 1;
    return json({ detail: "external_request_blocked" }, 451);
  }

  const headers = new Headers(options.headers || {});
  if (headers.get("X-API-Key") !== EXPECTED_SYNTHETIC_KEY) {
    return json({ detail: "Invalid API key" }, 401);
  }

  const readOnlyPost =
    method === "POST" && url.pathname === "/research-notes/search";
  if (method !== "GET" && !readOnlyPost) {
    evidence.domainWriteAttempts += 1;
    return json({ detail: "visual_fixture_is_read_only" }, 405);
  }

  if (url.pathname === "/health") {
    return json({ status: "ok", version: "phase14.3-visual" });
  }
  if (
    [
      "/calendar",
      "/memories",
      "/morning-briefings",
      "/notes",
      "/scheduled",
      "/todos",
    ].includes(url.pathname)
  ) {
    return json([]);
  }
  if (url.pathname === "/profile") return json({ context: "" });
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
  if (url.pathname === "/approvals") return json([]);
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
      message: "Synthetic visual fixture không kích hoạt specialist.",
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

await import("/static/js/app.js?v=20260827-phase20-inbox-triage-3");
evidence.appImported = true;

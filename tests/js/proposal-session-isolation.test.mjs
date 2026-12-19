import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const url = (source) => `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
const stateUrl = url("export const state = {sessionId: 'todo-session', authRevision: 1}; export const expireApiKeyIfNeeded = () => false;");
const { state } = await import(stateUrl);
const source = (await readFile(new URL("../../src/interfaces/static/js/api.js", import.meta.url), "utf8"))
  .replace('"./state.js"', JSON.stringify(stateUrl))
  .replace('"./api-error.js"', JSON.stringify(url("export const apiErrorMessage = body => body;")))
  .replace('"./access-capabilities.js?v=20260916-todo-preview-1"', JSON.stringify(url(
    "export const applyAccessCapabilities = x => x; export const dashboardRequestAllowed = path => path !== '/denied';",
  )));
const { api } = await import(url(source));
const options = { method: "POST", body: "{}", isolatedProposal: true };
const ok = (value) => ({ ok: true, json: async () => value });

test("cross-domain proposals use new sessions while approval reads retain the exact owner", async (t) => {
  state.sessionId = "todo-session";
  const calls = [];
  t.mock.method(globalThis, "fetch", async (path, request) => {
    calls.push({ path, request });
    if (path === "/approvals") {
      assert.equal(request.headers["X-Session-ID"], state.sessionId);
      return ok([]);
    }
    assert.equal(request.headers["X-Session-ID"], undefined);
    assert.equal(request.isolatedProposal, undefined);
    assert.equal(request.omitSession, undefined);
    return ok({ session_id: `${path}-session` });
  });
  for (const path of ["/calendar/actions", "/inbox/actions", "/projects/actions", "/activity-history/actions", "/todos/proposals"]) {
    const response = await api(path, options);
    state.sessionId = response.session_id;
  }
  assert.equal(calls.length, 10);
});

test("a pending decision blocks replacement, preserving its session and avoiding POST", async (t) => {
  state.sessionId = "pending-todo";
  const calls = [];
  t.mock.method(globalThis, "fetch", async (path) => {
    calls.push(path);
    return ok([{ id: "pending-decision" }]);
  });
  await assert.rejects(api("/inbox/actions", options), (e) => e.status === 409);
  assert.deepEqual(calls, ["/approvals"]);
  assert.equal(state.sessionId, "pending-todo");
});

test("expired or unreadable pending state fails closed without clearing or replaying", async (t) => {
  state.sessionId = "expired-session";
  let calls = 0;
  t.mock.method(globalThis, "fetch", async () => {
    calls++;
    return { ok: false, status: 404, text: async () => "session_not_found" };
  });
  await assert.rejects(api("/projects/actions", options), (e) => e.status === 404);
  assert.equal(calls, 1);
  assert.equal(state.sessionId, "expired-session");
});

test("invalid pending response and changed authentication prevent proposal submission", async (t) => {
  state.sessionId = "existing-session";
  let calls = 0;
  t.mock.method(globalThis, "fetch", async () => {
    calls++;
    return ok({ unexpected: true });
  });
  await assert.rejects(api("/calendar/actions", options), (e) => e.status === 409);
  assert.equal(calls, 1);
  t.mock.restoreAll();
  t.mock.method(globalThis, "fetch", async () => {
    state.authRevision++;
    return ok([]);
  });
  await assert.rejects(api("/calendar/actions", options), (e) => e.status === 409);
});

test("overlapping proposals are blocked and an uncertain POST is never retried", async (t) => {
  state.sessionId = "";
  let release;
  let calls = 0;
  t.mock.method(globalThis, "fetch", async () => {
    calls++;
    await new Promise((resolve) => { release = resolve; });
    throw new Error("transport lost");
  });
  const first = api("/inbox/actions", options);
  await assert.rejects(api("/projects/actions", options), (e) => e.status === 409);
  release();
  await assert.rejects(first, (e) => e.status === 0);
  assert.equal(calls, 1);
});

test("capability denial precedes pending probes; ordinary approval calls retain session", async (t) => {
  state.sessionId = "approval-owner";
  const calls = [];
  t.mock.method(globalThis, "fetch", async (path, request) => {
    calls.push(path);
    assert.equal(request.headers["X-Session-ID"], "approval-owner");
    return ok({ response: "rejected" });
  });
  await assert.rejects(api("/denied", options), (e) => e.status === 403);
  assert.equal(calls.length, 0);
  await api("/approvals/synthetic/reject", { method: "POST" });
  assert.deepEqual(calls, ["/approvals/synthetic/reject"]);
});

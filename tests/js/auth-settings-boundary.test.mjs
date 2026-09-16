import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

class FakeNode {
  constructor() {
    this.dataset = {};
    this.listeners = new Map();
    this.textContent = "";
    this.value = "";
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  removeEventListener(type, callback) {
    if (this.listeners.get(type) === callback) this.listeners.delete(type);
  }

  dispatch(type, extra = {}) {
    this.listeners.get(type)?.({ type, ...extra });
  }
}

const apiUrl = dataModule(`
  export const isApiKeyFailure = (error) =>
    error?.status === 401 || error?.status === 503;
  export const isAccessDenied = (error) => error?.status === 403;
`);
const stateUrl = dataModule(`
  export const state = {
    apiKey: "",
    authBlocked: false,
    authRevision: 0,
  };
  export function saveApiKey(value) {
    state.apiKey = String(value || "");
    state.authRevision += 1;
  }
  export function clearApiKey() {
    state.apiKey = "";
    state.authRevision += 1;
  }
`);
const uiUrl = dataModule(`
  export const element = (id) => globalThis.__authNodes.get(id);
`);
const authSource = (
  await readFile(
    new URL("../../src/interfaces/static/js/auth.js", import.meta.url),
    "utf8",
  )
)
  .replace('"./api.js?v=20260916-todo-preview-1"', JSON.stringify(apiUrl))
  .replace('"./state.js"', JSON.stringify(stateUrl))
  .replace('"./ui.js"', JSON.stringify(uiUrl));

test("API key stays in the password control and auth listeners are removable", async () => {
  const ids = [
    "apiKey",
    "api-key-status",
    "status",
    "applyApiKeyButton",
    "forgetApiKeyButton",
  ];
  const nodes = new Map(ids.map((id) => [id, new FakeNode()]));
  globalThis.__authNodes = nodes;
  const documentElement = { dataset: {} };
  globalThis.document = {
    documentElement,
    getElementById: (id) => nodes.get(id) ?? null,
  };
  const auth = await import(dataModule(authSource));
  let reloads = 0;
  const recoveryStates = [];
  let recoveryDestroyed = 0;
  const connectionView = {
    destroy() {
      recoveryDestroyed += 1;
    },
    renderAuthBlocked() {
      recoveryStates.push("auth_blocked");
    },
    renderOffline() {
      recoveryStates.push("offline");
    },
    renderReady() {
      recoveryStates.push("ready");
    },
  };
  const controller = auth.createAuthController({
    connectionView,
    async reloadAll() {
      reloads += 1;
    },
  });
  assert.equal(controller.initialize(), true);
  assert.deepEqual(recoveryStates, ["ready"]);
  const secret = "canary-key-never-render";
  nodes.get("apiKey").value = secret;
  nodes.get("apiKey").dispatch("input");
  assert.equal(auth.getConnectionState(), auth.CONNECTION_STATES.authBlocked);
  assert.equal(auth.isBackgroundRefreshBlocked(), true);
  assert.equal(recoveryStates.at(-1), "auth_blocked");
  assert.equal(documentElement.dataset.dashboardConnectionState, "auth_blocked");
  auth.handleApiFailure({ authRevision: 0, status: 401 });
  assert.equal(nodes.get("apiKey").value, secret, "late initial 401 must not erase typed key");
  nodes.get("applyApiKeyButton").dispatch("click");
  await Promise.resolve();
  assert.equal(reloads, 1);
  assert.equal(
    [...nodes.values()].some((node) => node.textContent.includes(secret)),
    false,
  );
  auth.handleApiFailure({ authRevision: 2, status: 401 });
  assert.equal(nodes.get("apiKey").value, "");
  assert.equal(recoveryStates.at(-1), "auth_blocked");

  nodes.get("apiKey").value = "replacement-canary";
  nodes.get("applyApiKeyButton").dispatch("click");
  await Promise.resolve();
  auth.handleApiFailure({ authRevision: 4, status: 0 });
  assert.equal(auth.getConnectionState(), auth.CONNECTION_STATES.offline);
  assert.equal(recoveryStates.at(-1), "offline");
  assert.equal(documentElement.dataset.dashboardConnectionState, "offline");
  assert.equal(auth.isBackgroundRefreshBlocked(), true);

  auth.markConnectionReady();
  assert.equal(auth.getConnectionState(), auth.CONNECTION_STATES.ready);
  assert.equal(auth.isBackgroundRefreshBlocked(), false);
  assert.equal(recoveryStates.at(-1), "ready");
  assert.equal(documentElement.dataset.dashboardConnectionState, "ready");
  assert.equal(auth.handleApiFailure({ authRevision: 4, status: 403 }), true);
  assert.equal(auth.getConnectionState(), auth.CONNECTION_STATES.ready);
  assert.equal(nodes.get("status").textContent, "● Trực tuyến");
  assert.equal(controller.destroy(), true);
  assert.equal(recoveryDestroyed, 1);
  assert.equal(nodes.get("apiKey").listeners.size, 0);
  assert.equal(nodes.get("applyApiKeyButton").listeners.size, 0);
  delete globalThis.__authNodes;
  delete globalThis.document;
});

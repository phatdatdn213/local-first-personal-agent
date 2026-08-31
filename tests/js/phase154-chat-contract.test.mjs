import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const ADVISORY_MESSAGE =
  "Phase 15.4 synthetic check: reply with the number four only.";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function fakeElement(value = "") {
  return {
    addEventListener(name, callback) { this.listeners.set(name, callback); },
    contains() { return true; },
    disabled: false,
    focus() { this.focused = true; },
    hidden: false,
    listeners: new Map(),
    textContent: "",
    value,
  };
}

test("Phase 15.4 browser request is one exact local Assistant payload", async () => {
  const source = await readFile(
    new URL("../../src/interfaces/static/js/chat.js", import.meta.url),
    "utf8",
  );
  const fixtureKey = "__phase154ChatContractFixture";
  const requests = [];
  const elements = new Map([
    ["chatInput", fakeElement(`  ${ADVISORY_MESSAGE}  `)],
    ["chat-response", fakeElement()],
    ["chatEmptyState", fakeElement()],
    ["chatEmptyAction", fakeElement()],
    ["sendChatButton", fakeElement()],
    ["newSessionButton", fakeElement()],
  ]);
  globalThis[fixtureKey] = {
    async api(path, options) {
      requests.push({ options, path });
      return {
        finished: true,
        pending_approvals: [],
        response: "synthetic advisory result",
        session_id: "synthetic-session",
        session_mode: "local_assistant",
      };
    },
    element(id) { return elements.get(id) ?? fakeElement(); },
    state: { authBlocked: false, sessionId: "" },
  };

  const mockUrl = dataModule(`
    const fixture = globalThis.${fixtureKey};
    export const api = (...args) => fixture.api(...args);
    export const element = (id) => fixture.element(id);
    export const state = fixture.state;
    export const pendingApprovalNotice = () => "pending";
    export const isReadableAssistantResponse = () => false;
    export const handleApiFailure = () => false;
    export const showToast = () => {};
    export const getCurrentPanel = () => "chat";
    export const requestedSessionMode = () => "local_assistant";
    export const rememberActiveSession = () => {};
    export const resetActiveSession = () => {};
  `);
  let transformed = source;
  for (const path of [
    "./api.js",
    "./approval-runtime.js",
    "./assistant-response-policy.js",
    "./auth.js",
    "./feedback.js",
    "./navigation.js",
    "./session.js",
    "./state.js",
    "./ui.js",
  ]) {
    transformed = transformed.replace(JSON.stringify(path), JSON.stringify(mockUrl));
  }

  const previousDocument = globalThis.document;
  globalThis.document = {
    activeElement: null,
    getElementById(id) { return elements.get(id); },
  };
  try {
    const chat = await import(dataModule(`${transformed}\n// phase154 contract`));
    const approvalPort = {
      beginInteraction() { return true; },
      finishInteraction() {},
      getPendingIds() { return []; },
      render() { return 0; },
    };
    chat.initializeChat({ approvalPort, reloadAll: async () => {} });

    elements.get("sendChatButton").listeners.get("click")();
    await new Promise((resolve) => setImmediate(resolve));

    assert.equal(requests.length, 1);
    assert.equal(requests[0].path, "/chat");
    assert.equal(requests[0].options.method, "POST");
    assert.deepEqual(JSON.parse(requests[0].options.body), {
      message: ADVISORY_MESSAGE,
      session_mode: "local_assistant",
    });
  } finally {
    globalThis.document = previousDocument;
    delete globalThis[fixtureKey];
  }
});

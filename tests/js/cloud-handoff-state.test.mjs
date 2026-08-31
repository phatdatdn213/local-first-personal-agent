import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-handoff-state.js",
    import.meta.url,
  ),
  "utf8",
);
const state = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

class MemoryStorage {
  constructor() {
    this.values = new Map();
  }

  getItem(key) {
    return this.values.get(key) || null;
  }

  setItem(key, value) {
    this.values.set(key, String(value));
  }

  removeItem(key) {
    this.values.delete(key);
  }
}

test("stores only a valid v2 execution ID in session storage", () => {
  globalThis.sessionStorage = new MemoryStorage();
  const executionId = "a".repeat(32);

  state.rememberCloudExecutionId(executionId);

  assert.equal(state.activeCloudExecutionId(), executionId);
  assert.deepEqual(
    [...globalThis.sessionStorage.values.entries()],
    [[state.cloudExecutionStorageKey, executionId]],
  );
  state.clearCloudExecutionId();
  assert.equal(state.activeCloudExecutionId(), "");
});

test("restores the exact expected channel from one versioned session record", () => {
  globalThis.sessionStorage = new MemoryStorage();
  const executionId = "c".repeat(32);

  assert.deepEqual(
    state.rememberSpecialistExecution(executionId, "manual"),
    { executionId, expectedChannel: "manual" },
  );
  assert.deepEqual(state.activeSpecialistExecution(), {
    executionId,
    expectedChannel: "manual",
  });
  assert.equal(state.activeCloudExecutionId(), executionId);
  assert.deepEqual(
    JSON.parse(
      globalThis.sessionStorage.getItem(state.cloudExecutionStorageKey),
    ),
    {
      schema_version: state.specialistWorkspaceSessionSchemaVersion,
      execution_id: executionId,
      expected_channel: "manual",
    },
  );
  assert.throws(
    () => state.rememberSpecialistExecution(executionId, "fallback"),
    /channel.*invalid/iu,
  );
});

test("does not restore a legacy v1 handoff ID as a v2 execution", () => {
  globalThis.sessionStorage = new MemoryStorage();
  globalThis.sessionStorage.setItem("tro-li-cloud-handoff-id", "b".repeat(32));

  assert.equal(state.activeCloudExecutionId(), "");
});

test("rejects invalid IDs and generates 128-bit request IDs", () => {
  globalThis.sessionStorage = new MemoryStorage();
  assert.throws(() => state.rememberCloudExecutionId("unsafe"), /invalid/i);

  const generated = state.createCloudClientRequestId({
    randomUUID: () => "00112233-4455-6677-8899-aabbccddeeff",
  });
  assert.equal(generated, "00112233445566778899aabbccddeeff");
});

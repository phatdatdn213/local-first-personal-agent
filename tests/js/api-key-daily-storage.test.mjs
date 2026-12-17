import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

class MemoryStorage {
  constructor() {
    this.values = new Map();
  }

  getItem(key) {
    return this.values.get(key) ?? null;
  }

  setItem(key, value) {
    this.values.set(key, String(value));
  }

  removeItem(key) {
    this.values.delete(key);
  }
}

const source = await readFile(
  new URL("../../src/interfaces/static/js/state.js", import.meta.url),
  "utf8",
);

function moduleUrl() {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}#${Math.random()}`;
}

test("API key is restored before 24 hours and expires closed", async () => {
  const originalNow = Date.now;
  const start = 2_000_000_000_000;
  globalThis.localStorage = new MemoryStorage();
  globalThis.sessionStorage = new MemoryStorage();
  Date.now = () => start;
  try {
    const first = await import(moduleUrl());
    first.saveApiKey("daily-secret-canary");
    assert.equal(first.state.apiKeyExpiresAt, start + first.apiKeyTtlMs);
    assert.equal(globalThis.sessionStorage.getItem(first.storageKeys.apiKey), null);

    Date.now = () => start + first.apiKeyTtlMs - 1;
    const restored = await import(moduleUrl());
    assert.equal(restored.state.apiKey, "daily-secret-canary");

    assert.equal(restored.expireApiKeyIfNeeded(start + first.apiKeyTtlMs), true);
    assert.equal(restored.state.apiKey, "");
    assert.equal(globalThis.localStorage.getItem(first.storageKeys.apiKey), null);
  } finally {
    Date.now = originalNow;
    delete globalThis.localStorage;
    delete globalThis.sessionStorage;
  }
});

test("invalid or overlong stored API key lifetime is rejected", async () => {
  const originalNow = Date.now;
  const start = 2_000_000_000_000;
  globalThis.localStorage = new MemoryStorage();
  globalThis.sessionStorage = new MemoryStorage();
  Date.now = () => start;
  try {
    globalThis.localStorage.setItem(
      "tro-li-api-key-daily",
      JSON.stringify({ value: "stale-secret-canary", expiresAt: start + 86_400_001 }),
    );
    const state = await import(moduleUrl());
    assert.equal(state.state.apiKey, "");
    assert.equal(globalThis.localStorage.getItem(state.storageKeys.apiKey), null);
  } finally {
    Date.now = originalNow;
    delete globalThis.localStorage;
    delete globalThis.sessionStorage;
  }
});

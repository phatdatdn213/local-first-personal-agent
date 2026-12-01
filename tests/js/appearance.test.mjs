import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { runInNewContext } from "node:vm";

import { importModuleGraph } from "./helpers/import-module-graph.mjs";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);
const state = await importModuleGraph(
  new URL("js/appearance-state.js", STATIC_ROOT),
);
const appearance = await importModuleGraph(
  new URL("js/appearance.js", STATIC_ROOT),
);
const bootstrapSource = await readFile(
  new URL("js/appearance-bootstrap.js", STATIC_ROOT),
  "utf8",
);
const appearanceSource = await readFile(
  new URL("js/appearance.js", STATIC_ROOT),
  "utf8",
);
const settingsFeatureSource = await readFile(
  new URL("js/features/settings/index.js", STATIC_ROOT),
  "utf8",
);

class FakeDocumentElement {
  constructor() {
    this.attributes = new Map();
    this.writes = 0;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
    this.writes += 1;
  }
}

class FakeEventTarget {
  constructor() {
    this.listeners = new Map();
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  dispatch(type, event) {
    this.listeners.get(type)?.(event);
  }

  removeEventListener(type, callback) {
    if (this.listeners.get(type) === callback) this.listeners.delete(type);
  }
}

class FakeStorage {
  constructor(initial = {}) {
    this.values = new Map(Object.entries(initial));
    this.removeCalls = 0;
    this.setCalls = 0;
  }

  getItem(key) {
    return this.values.get(key) ?? null;
  }

  removeItem(key) {
    this.removeCalls += 1;
    this.values.delete(key);
  }

  setItem(key, value) {
    this.setCalls += 1;
    this.values.set(key, String(value));
  }
}

test("theme registry exposes and activates clean, cloudy plus focus", () => {
  assert.equal(state.APPEARANCE_STORAGE_KEY, "tro-li-appearance-theme-v1");
  assert.equal(state.DEFAULT_APPEARANCE_THEME_ID, "clean");
  assert.deepEqual(
    state.APPEARANCE_THEME_REGISTRY.map((theme) => theme.id),
    ["clean", "cloudy", "focus"],
  );
  assert.deepEqual(
    state.listAvailableAppearanceThemes().map((theme) => theme.id),
    ["clean", "cloudy", "focus"],
  );
  for (const value of [
    undefined,
    null,
    "",
    "unknown",
    1,
    {},
  ]) {
    assert.equal(state.normalizeAppearanceThemeId(value), "clean");
  }
  assert.equal(state.normalizeAppearanceThemeId(" clean "), "clean");
  assert.equal(state.normalizeAppearanceThemeId(" cloudy "), "cloudy");
  assert.equal(state.normalizeAppearanceThemeId(" focus "), "focus");
});

test("appearance initializes once, persists clean and resets local preference", () => {
  const documentElement = new FakeDocumentElement();
  const eventTarget = new FakeEventTarget();
  const storage = new FakeStorage();
  const controller = appearance.createAppearanceController({
    documentElement,
    eventTarget,
    storage,
  });
  const snapshots = [];
  const unsubscribe = controller.subscribe((snapshot) => snapshots.push(snapshot));

  assert.equal(controller.initialize().themeId, "clean");
  assert.equal(controller.initialize().themeId, "clean");
  assert.equal(eventTarget.listeners.size, 1);
  assert.equal(documentElement.attributes.get("data-appearance-theme"), "clean");
  assert.equal(storage.setCalls, 0);

  const persisted = controller.persist("cloudy");
  assert.equal(persisted.themeId, "cloudy");
  assert.equal(persisted.persistence, "stored");
  assert.equal(storage.getItem(state.APPEARANCE_STORAGE_KEY), "cloudy");
  assert.equal(storage.setCalls, 1);

  const reset = controller.reset();
  assert.equal(reset.themeId, "clean");
  assert.equal(reset.persistence, "reset");
  assert.equal(storage.getItem(state.APPEARANCE_STORAGE_KEY), null);
  assert.equal(storage.removeCalls, 1);
  assert.ok(snapshots.length >= 4);
  unsubscribe();
  assert.equal(controller.destroy(), true);
  assert.equal(controller.destroy(), false);
  assert.equal(eventTarget.listeners.size, 0);
});

test("storage events synchronize without persistence loops and stop after destroy", () => {
  const documentElement = new FakeDocumentElement();
  const eventTarget = new FakeEventTarget();
  const storage = new FakeStorage({
    [state.APPEARANCE_STORAGE_KEY]: "clean",
  });
  const controller = appearance.createAppearanceController({
    documentElement,
    eventTarget,
    storage,
  });
  controller.initialize();
  const writesBeforeSync = documentElement.writes;
  eventTarget.dispatch("storage", {
    key: state.APPEARANCE_STORAGE_KEY,
    newValue: "cloudy",
    storageArea: storage,
  });
  assert.equal(controller.getSnapshot().themeId, "cloudy");
  assert.equal(controller.getSnapshot().source, "storage");
  assert.equal(controller.getSnapshot().persistence, "synchronized");
  assert.equal(storage.setCalls, 0);
  assert.equal(documentElement.writes, writesBeforeSync + 1);

  eventTarget.dispatch("storage", {
    key: "unrelated-key",
    newValue: "clean",
    storageArea: storage,
  });
  assert.equal(documentElement.writes, writesBeforeSync + 1);

  eventTarget.dispatch("storage", {
    key: state.APPEARANCE_STORAGE_KEY,
    newValue: "focus",
    storageArea: storage,
  });
  assert.equal(controller.getSnapshot().themeId, "focus");
  assert.equal(documentElement.writes, writesBeforeSync + 2);

  controller.destroy();
  eventTarget.dispatch("storage", {
    key: state.APPEARANCE_STORAGE_KEY,
    newValue: "clean",
    storageArea: storage,
  });
  assert.equal(documentElement.writes, writesBeforeSync + 2);
});

test("storage failures and corrupt values fail closed to clean", () => {
  const documentElement = new FakeDocumentElement();
  const storage = {
    getItem() {
      throw new Error("synthetic read denial");
    },
    removeItem() {
      throw new Error("synthetic remove denial");
    },
    setItem() {
      throw new Error("synthetic write denial");
    },
  };
  const controller = appearance.createAppearanceController({
    documentElement,
    eventTarget: new FakeEventTarget(),
    storage,
  });
  assert.equal(controller.initialize().themeId, "clean");
  assert.equal(controller.getSnapshot().persistence, "unavailable");
  assert.equal(controller.persist("unknown").themeId, "clean");
  assert.equal(controller.reset().themeId, "clean");
  assert.equal(documentElement.attributes.get("data-appearance-theme"), "clean");
});

test("external bootstrap applies clean before modules for every stored value", () => {
  function boot(storedValue, { denyStorage = false } = {}) {
    const attributes = new Map();
    const context = {
      document: {
        documentElement: {
          setAttribute(name, value) {
            attributes.set(name, String(value));
          },
        },
      },
      localStorage: {
        getItem() {
          if (denyStorage) throw new Error("synthetic denial");
          return storedValue;
        },
      },
      Set,
    };
    runInNewContext(bootstrapSource, context);
    return attributes.get("data-appearance-theme");
  }

  assert.equal(boot(null), "clean");
  assert.equal(boot("clean"), "clean");
  assert.equal(boot("cloudy"), "cloudy");
  assert.equal(boot("focus"), "focus");
  assert.equal(boot("corrupt"), "clean");
  assert.equal(boot(null, { denyStorage: true }), "clean");
});

test("appearance remains browser-local and Settings owns lifecycle composition", () => {
  assert.doesNotMatch(
    [appearanceSource, bootstrapSource].join("\n"),
    /\b(?:fetch|XMLHttpRequest|WebSocket)\b|\bapi\s*\(|approval|sessionStorage/iu,
  );
  assert.doesNotMatch(
    settingsFeatureSource,
    /\b(?:fetch|XMLHttpRequest|WebSocket)\b|\bapi\s*\(|sessionStorage/iu,
  );
  assert.match(settingsFeatureSource, /mountDataDeletion\(deletionRoot, approvalPort\)/u);
  assert.match(settingsFeatureSource, /createAppearanceController\(\)/u);
  assert.match(settingsFeatureSource, /appearanceController\.initialize\(\)/u);
  assert.match(settingsFeatureSource, /appearanceController\?\.destroy\(\)/u);
});

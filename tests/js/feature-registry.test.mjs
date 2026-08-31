import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const registrySource = await readFile(
  new URL("../../src/interfaces/static/js/feature-registry.js", import.meta.url),
  "utf8",
);
const registryModule = await import(
  `data:text/javascript;base64,${Buffer.from(registrySource).toString("base64")}`
);
const { createFeatureRegistry } = registryModule;

function featureDefinition(id = "today", mountPoint = "#today") {
  const calls = [];
  return {
    calls,
    feature: {
      id,
      mountPoint,
      initialize(context) {
        calls.push(["initialize", context]);
      },
      refresh(payload) {
        calls.push(["refresh", payload]);
        return payload;
      },
      destroy() {
        calls.push(["destroy"]);
      },
    },
  };
}

function documentFixture(elements = {}) {
  const selectors = [];
  return {
    selectors,
    documentRef: {
      querySelector(selector) {
        selectors.push(selector);
        return elements[selector] ?? null;
      },
    },
  };
}

test("requires an explicit bounded feature lifecycle contract", () => {
  const documentRef = documentFixture().documentRef;
  assert.throws(
    () => createFeatureRegistry({ documentRef, features: {} }),
    /explicit feature list/,
  );
  assert.throws(
    () =>
      createFeatureRegistry({
        documentRef,
        features: [{ id: "Today", mountPoint: "#today" }],
      }),
    /Feature id is invalid/,
  );
  assert.throws(
    () =>
      createFeatureRegistry({
        documentRef,
        features: [
          {
            id: "today",
            mountPoint: ".panel",
            initialize() {},
            refresh() {},
            destroy() {},
          },
        ],
      }),
    /explicit DOM id/,
  );
});

test("rejects duplicate ids and missing lifecycle methods", () => {
  const documentRef = documentFixture().documentRef;
  const first = featureDefinition().feature;
  assert.throws(
    () =>
      createFeatureRegistry({
        documentRef,
        features: [first, featureDefinition().feature],
      }),
    /Duplicate feature id/,
  );
  assert.throws(
    () =>
      createFeatureRegistry({
        documentRef,
        features: [{ ...first, destroy: null }],
      }),
    /must define destroy/,
  );
});

test("mounts an explicit element once and refreshes only while mounted", () => {
  const mountElement = { id: "today" };
  const documentView = documentFixture({ "#today": mountElement });
  const view = featureDefinition();
  const registry = createFeatureRegistry({
    documentRef: documentView.documentRef,
    features: [view.feature],
  });

  assert.throws(() => registry.refresh("today"), /not mounted/);
  registry.mount("today", { source: "app" });
  registry.mount("today", { source: "duplicate" });
  assert.deepEqual(documentView.selectors, ["#today"]);
  assert.equal(view.calls.length, 1);
  assert.equal(view.calls[0][0], "initialize");
  assert.equal(view.calls[0][1].mountElement, mountElement);
  assert.equal(view.calls[0][1].source, "app");
  assert.deepEqual(registry.refresh("today", { value: 1 }), { value: 1 });
  assert.equal(registry.isMounted("today"), true);
  assert.deepEqual(registry.list(), [
    { id: "today", mountPoint: "#today", mounted: true },
  ]);
});

test("destroy is idempotent and remount initializes a clean lifecycle", () => {
  const view = featureDefinition();
  const registry = createFeatureRegistry({
    documentRef: documentFixture({ "#today": {} }).documentRef,
    features: [view.feature],
  });

  registry.mount("today");
  assert.equal(registry.destroy("today"), true);
  assert.equal(registry.destroy("today"), false);
  registry.mount("today");
  assert.deepEqual(
    view.calls.map(([name]) => name),
    ["initialize", "destroy", "initialize"],
  );
});

test("missing or unknown features fail closed and destroyAll reverses mount order", () => {
  const order = [];
  const today = featureDefinition("today", "#today").feature;
  const inbox = featureDefinition("inbox", "#inbox").feature;
  today.destroy = () => order.push("today");
  inbox.destroy = () => order.push("inbox");
  const registry = createFeatureRegistry({
    documentRef: documentFixture({ "#today": {}, "#inbox": {} }).documentRef,
    features: [today, inbox],
  });

  assert.throws(() => registry.mount("missing"), /Unknown feature/);
  const missingMount = createFeatureRegistry({
    documentRef: documentFixture().documentRef,
    features: [featureDefinition().feature],
  });
  assert.throws(() => missingMount.mount("today"), /was not found/);

  registry.mount("today");
  registry.mount("inbox");
  registry.destroyAll();
  assert.deepEqual(order, ["inbox", "today"]);
});

import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

function stub(source) {
  return JSON.stringify(dataModule(source));
}

async function loadFeature(path, importPath, factoryName) {
  const rawSource = await readFile(new URL(path, import.meta.url), "utf8");
  const controllerStub = stub(`
    export const ${factoryName} = () => {
      const controller = {
        destroy: () => globalThis.__featureOwnership.push("destroy"),
        initialize: () => globalThis.__featureOwnership.push("initialize"),
        refresh: (value) => {
          globalThis.__featureOwnership.push(["refresh", value]);
          return value;
        },
      };
      globalThis.__featureController = controller;
      return controller;
    };
  `);
  return import(dataModule(rawSource.replace(importPath, controllerStub)));
}

test("Projects feature owns one explicit registry lifecycle", async () => {
  globalThis.__featureOwnership = [];
  const module = await loadFeature(
    "../../src/interfaces/static/js/features/projects/index.js",
    '"../../projects.js?v=20260901-ux-refresh-1"',
    "createProjectsController",
  );
  const panel = { dataset: {} };
  const feature = module.createProjectsFeature({ approvalPort: { render() {} } });

  assert.equal(feature.id, "projects");
  assert.equal(feature.mountPoint, "#projects");
  feature.initialize({ mountElement: panel });
  assert.equal(panel.dataset.featureView, "projects");
  assert.deepEqual(feature.refresh({ background: true }), { background: true });
  feature.destroy();
  assert.equal(panel.dataset.featureView, undefined);
  assert.deepEqual(globalThis.__featureOwnership, [
    "initialize",
    ["refresh", { background: true }],
    "destroy",
  ]);
});

test("Activity History feature owns one explicit registry lifecycle", async () => {
  globalThis.__featureOwnership = [];
  const module = await loadFeature(
    "../../src/interfaces/static/js/features/activity-history/index.js",
    '"../../activity-history.js?v=20260829-phase23-daily-work-4"',
    "createActivityHistoryController",
  );
  const panel = { dataset: {} };
  const feature = module.createActivityHistoryFeature({
    approvalPort: { render() {} },
  });

  assert.equal(feature.id, "activity-history");
  assert.equal(feature.mountPoint, "#activityHistory");
  feature.initialize({ mountElement: panel });
  assert.equal(panel.dataset.featureView, "activity-history");
  assert.deepEqual(feature.refresh({ background: true }), { background: true });
  feature.destroy();
  assert.equal(panel.dataset.featureView, undefined);
  assert.deepEqual(globalThis.__featureOwnership, [
    "initialize",
    ["refresh", { background: true }],
    "destroy",
  ]);
});

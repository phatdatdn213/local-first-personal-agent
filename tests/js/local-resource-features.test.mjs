import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const STATIC = new URL("../../src/interfaces/static/", import.meta.url);

const [app, dashboard, panelSource, resourceFeature, morningFeature] = await Promise.all([
  readFile(new URL("js/app.js", STATIC), "utf8"),
  readFile(new URL("dashboard.html", STATIC), "utf8"),
  readFile(new URL("js/panels.js", STATIC), "utf8"),
  readFile(new URL("js/features/resources/index.js", STATIC), "utf8"),
  readFile(new URL("js/features/morning-briefings/index.js", STATIC), "utf8"),
]);

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

test("five local resource panels expose explicit feature ownership", () => {
  for (const [id, group] of [
    ["calendar", "calendar-notes"],
    ["notes", "calendar-notes"],
    ["morning-briefings", "calendar-notes"],
    ["memories", "settings-profile"],
    ["profile", "settings-profile"],
  ]) {
    assert.match(
      dashboard,
      new RegExp(
        `id="${id}"[\\s\\S]*?data-feature-group="${group}"[\\s\\S]*?` +
          `data-feature-mount="${id}"`,
      ),
    );
    assert.match(app, new RegExp(`featureRegistry\\.mount\\("${id}"\\)`));
  }
  assert.match(app, /createCalendarFeature/u);
  assert.match(app, /createNotesFeature/u);
  assert.match(app, /createMemoriesFeature/u);
  assert.match(app, /createSettingsFeature/u);
  assert.match(app, /createMorningBriefingsFeature/u);
  assert.doesNotMatch(app, /\binitializePanels\(/u);
  assert.doesNotMatch(app, /\binitializeMorningBriefings\(/u);
});

test("navigation groups Calendar/Notes/Briefing and Memory/Profile exactly", () => {
  function targetsFor(groupId) {
    const body = dashboard.match(
      new RegExp(
        `class="nav-menu-group"[\\s\\S]*?aria-labelledby="${groupId}"[\\s\\S]*?` +
          `<strong[\\s\\S]*?<\\/strong>([\\s\\S]*?)<\\/div>`,
      ),
    )?.[1];
    assert.ok(body, groupId);
    return [...body.matchAll(/data-panel="([^"]+)"/gu)].map((match) => match[1]);
  }

  assert.deepEqual(targetsFor("planningNavigationGroup"), [
    "calendar",
    "notes",
    "morning-briefings",
  ]);
  assert.deepEqual(targetsFor("settingsNavigationGroup"), [
    "memories",
    "profile",
  ]);
  assert.deepEqual(targetsFor("knowledgeNavigationGroup"), ["knowledge-search"]);
  assert.deepEqual(targetsFor("reviewNavigationGroup"), ["cloud-handoff"]);
});

test("generic loading and presentation ownership stay separated", () => {
  assert.match(panelSource, /from "\.\/panel-loader\.js"/u);
  assert.match(
    panelSource,
    /from "\.\/panel-view\.js\?v=20260829-phase23-daily-work-3"/u,
  );
  assert.doesNotMatch(panelSource, /export function initializePanels/u);
  assert.doesNotMatch(panelSource, /export function destroyPanels/u);
  assert.match(resourceFeature, /createCalendarPanelController/u);
  assert.match(resourceFeature, /createProfilePanelController/u);
  assert.match(morningFeature, /createMorningBriefingsController/u);
});

test("Today receives only successful Calendar and Morning Briefing values", () => {
  assert.match(app, /\["calendar", "calendar"\]/u);
  assert.match(app, /\["morning-briefings", "briefings"\]/u);
  assert.match(app, /Promise\.allSettled\(/u);
  assert.match(app, /result\.value\?\.failures\?\.length/u);
  assert.match(app, /hasOwnProperty\.call\(result\.value\?\.values/u);
});

test("resource feature lifecycle binds and clears its exact mount", async () => {
  globalThis.__localResourceFeatureCalls = [];
  const controllerModule = moduleUrl(`
    function controller(name, options) {
      return {
        initialize(context) { globalThis.__localResourceFeatureCalls.push([name, "initialize", context, options]); },
        refresh(value) { globalThis.__localResourceFeatureCalls.push([name, "refresh", value]); return value; },
        destroy() { globalThis.__localResourceFeatureCalls.push([name, "destroy"]); },
      };
    }
    export const createCalendarPanelController = (options) => controller("calendar", options);
    export const createMemoriesPanelController = (options) => controller("memories", options);
    export const createNotesPanelController = (options) => controller("notes", options);
    export const createProfilePanelController = (options) => controller("profile", options);
  `);
  const linked = resourceFeature.replace(
    '"../../panels.js?v=20260829-phase23-daily-work-3"',
    JSON.stringify(controllerModule),
  );
  const resources = await import(moduleUrl(linked));
  const feature = resources.createCalendarFeature({ marker: "synthetic" });
  const mountElement = { dataset: {} };

  assert.equal(feature.id, "calendar");
  assert.equal(feature.mountPoint, "#calendar");
  feature.initialize({ mountElement });
  assert.equal(mountElement.dataset.featureView, "calendar");
  assert.deepEqual(feature.refresh({ background: true }), { background: true });
  feature.destroy();
  assert.equal(mountElement.dataset.featureView, undefined);
  assert.deepEqual(
    globalThis.__localResourceFeatureCalls.map((call) => call.slice(0, 2)),
    [
      ["calendar", "initialize"],
      ["calendar", "refresh"],
      ["calendar", "destroy"],
    ],
  );
});

test("Morning Briefing feature lifecycle remains independently optional", async () => {
  globalThis.__morningFeatureCalls = [];
  const controllerModule = moduleUrl(`
    export function createMorningBriefingsController(options) {
      return {
        initialize() { globalThis.__morningFeatureCalls.push(["initialize", options]); },
        refresh(value) { globalThis.__morningFeatureCalls.push(["refresh", value]); return value; },
        destroy() { globalThis.__morningFeatureCalls.push(["destroy"]); },
      };
    }
  `);
  const linked = morningFeature.replace(
    '"../../morning-briefings.js"',
    JSON.stringify(controllerModule),
  );
  const module = await import(moduleUrl(linked));
  const feature = module.createMorningBriefingsFeature({ marker: "optional" });
  const mountElement = { dataset: {} };

  feature.initialize({ mountElement });
  assert.equal(mountElement.dataset.featureView, "morning-briefings");
  assert.deepEqual(feature.refresh({ background: true }), { background: true });
  feature.destroy();
  assert.equal(mountElement.dataset.featureView, undefined);
  assert.deepEqual(
    globalThis.__morningFeatureCalls.map((call) => call[0]),
    ["initialize", "refresh", "destroy"],
  );
});

import assert from "node:assert/strict";
import { readdir, readFile, stat } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);
const CSS_ROOT = new URL("css/", STATIC_ROOT);
const JAVASCRIPT_ROOT = new URL("js/", STATIC_ROOT);
const THEME_ASSET_ROOT = new URL("assets/themes/", STATIC_ROOT);

const APPEARANCE_CONTRACT = Object.freeze({
  themeIds: Object.freeze(["clean", "cloudy", "focus"]),
  storageKey: "tro-li-appearance-theme-v1",
  allowedCssProperties: Object.freeze([
    "--native-color-scheme",
    "--bg",
    "--card",
    "--surface-raised",
    "--surface-soft",
    "--border",
    "--text",
    "--muted",
    "--accent",
    "--accent-hover",
    "--success",
    "--green",
    "--info",
    "--warning",
    "--danger",
    "--danger-strong",
    "--on-accent",
    "--focus-ring",
    "--focus-preview-background",
    "--focus-preview-border",
    "--focus-preview-text",
    "--focus-preview-muted",
    "--focus-preview-accent",
    "--clean-preview-background",
    "--clean-preview-border",
    "--clean-preview-accent",
    "--warning-soft",
    "--danger-soft",
    "--danger-border",
    "--accent-soft",
    "--border-strong",
    "--info-soft",
    "--warning-border",
    "--warning-surface-soft",
    "--success-surface-soft",
    "--success-border",
    "--success-soft",
    "--on-warning",
    "--page-background-color",
    "--page-background-image",
    "--page-background-position",
    "--page-background-repeat",
    "--page-background-size",
    "--card-background",
    "--card-border-color",
    "--card-shadow",
    "--todo-surface",
    "--todo-border",
    "--todo-stripe-shadow",
    "--inbox-surface",
    "--inbox-border",
    "--project-surface",
    "--project-border",
    "--project-progress-background",
    "--focus-surface",
    "--focus-border",
    "--focus-card-background",
    "--today-focus-background",
    "--approval-surface",
    "--approval-card-background",
    "--approval-border",
    "--approval-shadow",
    "--transparent-surface",
    "--brand-background",
    "--brand-shadow",
    "--navigation-background",
    "--navigation-mobile-background",
    "--warning-stripe-shadow",
    "--radius-small",
    "--radius-medium",
    "--radius-large",
    "--radius-icon",
    "--radius-feature",
    "--radius-brand",
    "--radius-feature-rem",
    "--radius-feature-wide",
    "--radius-pill",
    "--shadow-large",
  ]),
});

const CLEAN_TOKEN_BASELINE = Object.freeze({
  "--native-color-scheme": "dark",
  "color-scheme": "var(--native-color-scheme)",
  "--bg": "#111827",
  "--card": "#1b2638",
  "--surface-raised": "#243249",
  "--surface-soft": "#162033",
  "--border": "#34445c",
  "--text": "#f1f5f9",
  "--muted": "#b5c1d1",
  "--accent": "#3b82f6",
  "--accent-hover": "#2563eb",
  "--success": "#86efac",
  "--green": "#22c55e",
  "--info": "#93c5fd",
  "--warning": "#fbbf24",
  "--danger": "#b91c1c",
  "--danger-strong": "#7f1d1d",
  "--on-accent": "#ffffff",
  "--focus-ring": "#93c5fd",
  "--shell-width": "1180px",
  "--radius-small": "9px",
  "--radius-medium": "11px",
  "--radius-large": "16px",
  "--control-height": "44px",
  "--shadow-large": "0 24px 80px rgb(0 0 0 / 35%)",
});

const FEATURE_CSS_FILES = Object.freeze([
  "ux-action-center.css",
  "ux-activity-history.css",
  "ux-cloud-handoff.css",
  "ux-focus.css",
  "ux-inbox.css",
  "ux-knowledge-workspace.css",
  "ux-local-capabilities.css",
  "ux-mentor-project-execution.css",
  "ux-projects.css",
  "ux-research-library.css",
  "ux-responsive.css",
  "ux-settings.css",
  "ux-shell.css",
  "ux-speech-input.css",
  "ux-today.css",
]);

const HARD_CODED_APPEARANCE_BASELINE = Object.freeze({
  color: Object.freeze({}),
  radius: Object.freeze({}),
  shadow: Object.freeze({}),
  background: Object.freeze({}),
});

const PHASE_12_10_ASSET_BASELINE = Object.freeze({
  dashboardHtmlBytes: 85_372,
  dashboardUxCssBytes: 1_225,
  modularCssFiles: 18,
  modularCssBytes: 51_806,
  javascriptFiles: 147,
  javascriptBytes: 699_737,
  totalBytes: 838_140,
});

const PHASE_13_1_ASSET_BASELINE = Object.freeze({
  dashboardHtmlBytes: 87_145,
  dashboardUxCssBytes: 1_225,
  modularCssFiles: 18,
  modularCssBytes: 52_898,
  javascriptFiles: 150,
  javascriptBytes: 706_965,
  totalBytes: 848_233,
});

const ASSET_SIZE_BUDGET = Object.freeze({
  modularCssFiles: 20,
  // Conversation layout and responsive navigation add up to 3 KiB of CSS.
  // Todo status filters and the decision drawer add up to 1.25 KiB of CSS.
  // The Inbox disclosure and touch controls add less than 0.75 KiB.
  // Calendar cards and edit disclosures add less than 0.5 KiB.
  // The Notes search and reading controls add less than 0.5 KiB.
  // The Projects detail navigation adds less than 0.5 KiB of CSS.
  // The Morning Briefing disclosures add less than 0.5 KiB.
  // Knowledge tabs and query forms reserve 0.5 KiB.
  // Compact settings controls and a keyboard focus ring reserve 0.25 KiB.
  // Memory search and card spacing share the resources stylesheet.
  // The persistent Focus clock and responsive header reserve 1 KiB.
  // The two-column Today view, summary, and dark priority card reserve 1.5 KiB.
  // Chat and Tasks share the Today palette and compact controls.
  // Inbox and Calendar add desktop columns and mobile reflow.
  // Focus and Projects share the dark palette and desktop timer layout.
  // Notes and Morning Briefing reuse the palette and add desktop columns.
  // Knowledge, Specialist, Memory, and Settings complete the dark desktop/mobile layouts.
  // Shared Clean palette and navigation icon spacing add less than 1 KiB.
  // Collapsible workspace group headings add less than 0.25 KiB.
  modularCssBytes: 87_976,
  // Focus soundscapes add one isolated, lifecycle-owned Web Audio module.
  javascriptFiles: 157,
  // Personal OS adds one local-human form module (+16 KiB ceiling).
  // Hybrid Storage adds bounded vault health and two approval-backed proposal
  // surfaces without a package or framework; keep a narrow reviewed ceiling.
  // Cross-domain preview isolation adds a pending/session/concurrency guard.
  // Reserve only 2 KiB; module count and all other asset limits stay fixed.
  // Focus readback and Today source-status handling add up to 3 KiB.
  // Quản lý dữ liệu adds one scoped deletion panel with a 6 KiB ceiling.
  // Keep 2 KiB for deletion receipts and workflow completion details.
  // The conversation summary and explicit playback controls add up to 3 KiB.
  // Todo status controls and decision receipts add up to 4 KiB.
  // The Today priority shortcut and approval badge add less than 0.5 KiB.
  // Keep Inbox conversion disclosure state within 0.5 KiB.
  // Focus adds a priority handoff and a scoped Todo completion preview.
  // Calendar previews and editable-state preservation add less than 2 KiB.
  // The Notes filter and detail loader add less than 2 KiB.
  // Projects selection, readback, and approval focus add less than 2 KiB.
  // The latest briefing and history disclosures add less than 1.5 KiB.
  // Knowledge tab keyboard navigation reserves 0.5 KiB.
  // Focus the preview after preparing a specialist request.
  // Memory search, approval visibility, and clearing inaccessible data reserve 2 KiB.
  // The global Focus clock reuses the existing Pomodoro view and timer.
  // Today adds a short context summary and an explicit Focus start action.
  // Tasks places the existing notification controls in a disclosure.
  // Personal OS adds status-based draft recovery after validation errors.
  // The local vault dashboard adds one module and a small application hook.
  // The local soundscape module includes synthesis, preferences, and suggested mixes.
  // Procedural wind chimes add at most 1.25 KiB, with no media asset.
  // The longer progressions and two synthesized instruments add at most 1,664 bytes.
  // The synthesized flute and its score add at most 1.25 KiB.
  // Seamless release tails for two music tracks add at most 0.5 KiB.
  // Read-only Vault Calendar labels and all-day presentation add at most 0.5 KiB.
  // Vault module projections and immutable-card controls add at most 1.25 KiB.
  // The two-way loopback workspace handoff adds less than 2 KiB.
  // Bounded 24-hour API-key persistence adds less than 2 KiB.
  // Work Knowledge proposal inbox integration adds less than 0.5 KiB.
  // Project details include read-only report disclosures.
  // Daily Todo setup and stop controls.
  // Weekday and month-day pickers plus management for schedules with no Todo yet.
  // Food booking progress in the Action Center and linked Todo notes.
  javascriptBytes: 876_060,
  themeAssetBytes: 150 * 1024,
  newProductionBytes: 250 * 1024,
});

async function namesAt(url, suffix, prefix = "") {
  const entries = await readdir(url, { withFileTypes: true });
  const names = [];
  for (const entry of entries) {
    const name = `${prefix}${entry.name}`;
    if (entry.isDirectory()) {
      names.push(
        ...await namesAt(new URL(`${entry.name}/`, url), suffix, `${name}/`),
      );
    } else if (name.endsWith(suffix)) {
      names.push(name);
    }
  }
  return names.sort();
}

function declarations(source) {
  return [...source.matchAll(/([\w-]+)\s*:\s*([^;{}]+);/gu)].map((match) => [
    match[1],
    match[2].replace(/\s+/gu, " ").trim(),
  ]);
}

function increment(inventory, fileName) {
  inventory[fileName] = (inventory[fileName] || 0) + 1;
}

function appearanceInventory(sources) {
  const inventory = {
    color: {},
    radius: {},
    shadow: {},
    background: {},
  };
  for (const [fileName, source] of sources) {
    for (const [property, value] of declarations(source)) {
      if (/(?:#[0-9a-f]{3,8}\b|\b(?:rgb|rgba|hsl|hsla)\()/iu.test(value)) {
        increment(inventory.color, fileName);
      }
      if (property === "border-radius" && !value.includes("var(")) {
        increment(inventory.radius, fileName);
      }
      if (
        ["box-shadow", "text-shadow"].includes(property)
        && !value.includes("var(")
      ) {
        increment(inventory.shadow, fileName);
      }
      if (
        ["background", "background-color"].includes(property)
        && !/^var\(--[a-z0-9-]+\)$/iu.test(value)
      ) {
        increment(inventory.background, fileName);
      }
    }
  }
  return inventory;
}

async function aggregateBytes(root, names) {
  const sizes = await Promise.all(
    names.map(async (name) => (await stat(new URL(name, root))).size),
  );
  return sizes.reduce((total, size) => total + size, 0);
}

const dashboard = await readFile(new URL("dashboard.html", STATIC_ROOT), "utf8");
const dashboardUx = await readFile(
  new URL("dashboard-ux.css", STATIC_ROOT),
  "utf8",
);
const appearanceBootstrap = await readFile(
  new URL("js/appearance-bootstrap.js", STATIC_ROOT),
  "utf8",
);
const appearanceState = await readFile(
  new URL("js/appearance-state.js", STATIC_ROOT),
  "utf8",
);
const tokens = await readFile(new URL("tokens.css", CSS_ROOT), "utf8");

test("Clean theme shares its mint accent with the shell and logo", () => {
  const cleanRoot = tokens.match(/:root\[data-appearance-theme="clean"\]\s*\{([^}]+)\}/u)?.[1];
  assert.ok(cleanRoot);
  assert.match(cleanRoot, /--accent:\s*#8ae1c4;/u);
  assert.match(cleanRoot, /--brand-background:[^;]*var\(--accent\)[^;]*var\(--accent-hover\)/u);
  assert.match(cleanRoot, /--navigation-background:[^;]+;/u);
});
const rootBlock = tokens.match(/:root\s*\{([^}]*)\}/u)?.[1];
assert.ok(rootBlock);
const cleanTokenInventory = Object.fromEntries(declarations(rootBlock));
const cssNames = await namesAt(CSS_ROOT, ".css");
const javascriptNames = await namesAt(JAVASCRIPT_ROOT, ".js");
const cssSources = new Map(
  await Promise.all(
    cssNames.map(async (name) => [
      name,
      await readFile(new URL(name, CSS_ROOT), "utf8"),
    ]),
  ),
);
const featureCssSources = new Map(
  await Promise.all(
    FEATURE_CSS_FILES.map(async (name) => [
      name,
      await readFile(new URL(name, CSS_ROOT), "utf8"),
    ]),
  ),
);

test("freezes the Phase 13 appearance IDs, storage key and CSS allowlist", () => {
  assert.deepEqual(APPEARANCE_CONTRACT.themeIds, ["clean", "cloudy", "focus"]);
  assert.equal(
    APPEARANCE_CONTRACT.storageKey,
    "tro-li-appearance-theme-v1",
  );
  assert.equal(
    new Set(APPEARANCE_CONTRACT.allowedCssProperties).size,
    APPEARANCE_CONTRACT.allowedCssProperties.length,
  );
  for (const property of APPEARANCE_CONTRACT.allowedCssProperties) {
    assert.ok(Object.hasOwn(cleanTokenInventory, property), property);
  }
  assert.equal(
    APPEARANCE_CONTRACT.allowedCssProperties.includes("--shell-width"),
    false,
  );
  assert.equal(
    APPEARANCE_CONTRACT.allowedCssProperties.includes("--control-height"),
    false,
  );
  assert.match(appearanceState, /APPEARANCE_STORAGE_KEY = "tro-li-appearance-theme-v1"/u);
  for (const themeId of APPEARANCE_CONTRACT.themeIds) {
    assert.match(appearanceState, new RegExp(`id: "${themeId}"`, "u"));
  }
});

test("freezes the complete clean semantic-token baseline", () => {
  for (const [property, value] of Object.entries(CLEAN_TOKEN_BASELINE)) {
    assert.equal(cleanTokenInventory[property], value, property);
  }
  assert.deepEqual(
    Object.keys(cleanTokenInventory).sort(),
    [
      ...APPEARANCE_CONTRACT.allowedCssProperties,
      "color-scheme",
      "--shell-width",
      "--control-height",
    ].sort(),
  );
});

test("inventories hard-coded feature appearance debt without changing it", () => {
  assert.deepEqual(
    [...featureCssSources.keys()].sort(),
    FEATURE_CSS_FILES,
  );
  const inventory = appearanceInventory(featureCssSources);
  assert.deepEqual(inventory, HARD_CODED_APPEARANCE_BASELINE);
  assert.deepEqual(
    Object.fromEntries(
      Object.entries(inventory).map(([kind, byFile]) => [
        kind,
        Object.values(byFile).reduce((total, count) => total + count, 0),
      ]),
    ),
    { color: 0, radius: 0, shadow: 0, background: 0 },
  );
});

test("boots an available theme before the stylesheet without inline code", () => {
  const bootstrapTag = dashboard.match(
    /<script src="\/static\/js\/appearance-bootstrap\.js\?v=[^"]+"><\/script>/u,
  )?.[0];
  assert.ok(bootstrapTag);
  assert.doesNotMatch(bootstrapTag, /\b(?:async|defer|type)=/u);
  assert.ok(
    dashboard.indexOf(bootstrapTag)
      < dashboard.indexOf('href="/static/dashboard-ux.css'),
  );
  assert.match(appearanceBootstrap, /tro-li-appearance-theme-v1/u);
  assert.match(appearanceBootstrap, /setAttribute\([\s\S]*"data-appearance-theme"/u);
  assert.doesNotMatch(appearanceBootstrap, /\b(?:fetch|XMLHttpRequest|WebSocket)\b/u);
  const bootstrapOptionalThemeIds = appearanceBootstrap.match(
    /new Set\(\[([^\]]+)\]\)/u,
  )?.[1].match(/"([a-z]+)"/gu).map((value) => value.slice(1, -1));
  assert.match(appearanceBootstrap, /const cleanTheme = "clean";/u);
  assert.deepEqual(
    ["clean", ...bootstrapOptionalThemeIds],
    APPEARANCE_CONTRACT.themeIds,
  );
  assert.equal(
    [...dashboard.matchAll(/name="appearanceTheme"/gu)].length,
    3,
  );
  assert.match(dashboard, /id="appearanceThemeClean"[\s\S]*value="clean"/u);
  assert.match(dashboard, /id="appearanceThemeCloudy"[\s\S]*value="cloudy"/u);
  assert.match(dashboard, /id="appearanceThemeFocus"[\s\S]*value="focus"/u);

  const importOrder = [...dashboardUx.matchAll(
    /@import url\("\.\/css\/([^?]+)\?v=[^"]+"\);/gu,
  )].map((match) => match[1]);
  assert.deepEqual(importOrder, [
    "tokens.css",
    "themes/cloudy.css",
    "themes/focus.css",
    "base.css",
    "components.css",
    "ux-shell.css",
    "ux-local-capabilities.css",
    "ux-today.css",
    "ux-action-center.css",
    "ux-focus.css",
    "ux-responsive.css",
    "ux-cloud-handoff.css",
    "ux-projects.css",
    "ux-activity-history.css",
    "ux-inbox.css",
    "ux-mentor-project-execution.css",
    "ux-research-library.css",
    "ux-knowledge-workspace.css",
    "ux-settings.css",
    "ux-speech-input.css",
  ]);
});

test("every semantic token and local theme asset has a production consumer", async () => {
  const allCss = [...cssSources.values()].join("\n");
  for (const property of Object.keys(cleanTokenInventory)) {
    if (!property.startsWith("--")) {
      continue;
    }
    assert.ok(allCss.includes(`var(${property})`), property);
  }

  const themeAssetNames = await namesAt(THEME_ASSET_ROOT, "");
  const productionPresentation = `${dashboard}\n${allCss}`;
  for (const assetName of themeAssetNames) {
    assert.ok(
      productionPresentation.includes(`/static/assets/themes/${assetName}`),
      assetName,
    );
  }
  const referencedThemeAssets = [...productionPresentation.matchAll(
    /\/static\/assets\/themes\/([^?"')\s]+)(?:\?[^"')\s]+)?/gu,
  )].map((match) => match[1]);
  assert.deepEqual(
    [...new Set(referencedThemeAssets)].sort(),
    themeAssetNames,
  );
});

test("retains the Phase 12.10 baseline and enforces the Phase 13 size budget", async () => {
  const actual = {
    dashboardHtmlBytes: (await stat(new URL("dashboard.html", STATIC_ROOT))).size,
    dashboardUxCssBytes: (await stat(
      new URL("dashboard-ux.css", STATIC_ROOT),
    )).size,
    modularCssFiles: cssNames.length,
    modularCssBytes: await aggregateBytes(CSS_ROOT, cssNames),
    javascriptFiles: javascriptNames.length,
    javascriptBytes: await aggregateBytes(JAVASCRIPT_ROOT, javascriptNames),
    themeAssetBytes: (await stat(
      new URL("assets/themes/cloudy-background.svg", STATIC_ROOT),
    )).size,
  };
  actual.totalBytes = actual.dashboardHtmlBytes
    + actual.dashboardUxCssBytes
    + actual.modularCssBytes
    + actual.javascriptBytes
    + actual.themeAssetBytes;

  assert.equal(PHASE_12_10_ASSET_BASELINE.totalBytes, 838_140);
  assert.equal(PHASE_13_1_ASSET_BASELINE.totalBytes, 848_233);
  assert.equal(actual.javascriptFiles, PHASE_13_1_ASSET_BASELINE.javascriptFiles + 7);
  assert.equal(actual.modularCssFiles, PHASE_13_1_ASSET_BASELINE.modularCssFiles + 2);
  assert.ok(actual.modularCssFiles <= ASSET_SIZE_BUDGET.modularCssFiles);
  assert.ok(actual.modularCssBytes <= ASSET_SIZE_BUDGET.modularCssBytes);
  assert.ok(actual.javascriptFiles <= ASSET_SIZE_BUDGET.javascriptFiles);
  assert.ok(actual.javascriptBytes <= ASSET_SIZE_BUDGET.javascriptBytes);
  assert.ok(actual.themeAssetBytes <= ASSET_SIZE_BUDGET.themeAssetBytes);
  assert.ok(
    actual.totalBytes - PHASE_13_1_ASSET_BASELINE.totalBytes
      <= ASSET_SIZE_BUDGET.newProductionBytes,
  );
});

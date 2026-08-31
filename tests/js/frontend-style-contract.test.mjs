import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);
const CSS_ROOT = new URL("css/", STATIC_ROOT);
const dashboard = await readFile(new URL("dashboard.html", STATIC_ROOT), "utf8");
const dashboardUx = await readFile(new URL("dashboard-ux.css", STATIC_ROOT), "utf8");
const cssNames = (await readdir(CSS_ROOT))
  .filter((name) => name.endsWith(".css"))
  .sort();
const sources = new Map([
  ["dashboard-ux.css", dashboardUx],
  ...await Promise.all(
    cssNames.map(async (name) => [
      name,
      await readFile(new URL(name, CSS_ROOT), "utf8"),
    ]),
  ),
]);

function escapeRegExp(value) {
  return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function selectorOwners(selector) {
  const pattern = new RegExp(
    `^\\s*${escapeRegExp(selector)}(?=\\s*(?:\\{|,|:|\\[))`,
    "m",
  );
  return [...sources]
    .filter(([, source]) => pattern.test(source))
    .map(([name]) => name);
}

test("dashboard loads one versioned design-system entrypoint without a legacy bundle", () => {
  const stylesheetOrder = [...dashboard.matchAll(
    /href="\/static\/(dashboard(?:-ux)?\.css)\?v=[^"]+"/g,
  )].map((match) => match[1]);
  assert.deepEqual(stylesheetOrder, ["dashboard-ux.css"]);
  assert.match(
    dashboard,
    /href="\/static\/dashboard-ux\.css\?v=20260818-phase144-mobile-nav-1"/u,
  );

  const importOrder = [...dashboardUx.matchAll(
    /@import url\("\.\/css\/([^?]+)\?v=[^"]+"\);/g,
  )].map((match) => match[1]);
  assert.deepEqual(importOrder.slice(0, 5), [
    "tokens.css",
    "themes/cloudy.css",
    "themes/focus.css",
    "base.css",
    "components.css",
  ]);
  for (const stylesheet of ["tokens", "themes/cloudy", "themes/focus"]) {
    assert.match(
      dashboardUx,
      new RegExp(
        `@import url\\("\\./css/${stylesheet.replace("/", "\\/")}\\.css\\?v=20260818-phase135-cleanup-1"\\);`,
        "u",
      ),
    );
  }
  assert.match(
    dashboardUx,
    /@import url\("\.\/css\/components\.css\?v=20260818-phase143-empty-1"\);/u,
  );
  assert.match(
    dashboardUx,
    /@import url\("\.\/css\/ux-local-capabilities\.css\?v=20260817-phase134-targets-2"\);/u,
  );
  assert.ok(importOrder.includes("ux-local-capabilities.css"));
});

test("global tokens and component selectors each have one owner", () => {
  const expectedOwners = new Map([
    [":root", "tokens.css"],
    [".button", "components.css"],
    [".panel", "components.css"],
    [".card", "components.css"],
    [".meta", "components.css"],
    ["button", "components.css"],
    ["input", "components.css"],
    ["select", "components.css"],
    ["textarea", "components.css"],
  ]);
  for (const [selector, owner] of expectedOwners) {
    assert.deepEqual(selectorOwners(selector), [owner], selector);
  }
});

test("responsive breakpoints and important usage stay bounded", () => {
  const allowedBreakpoints = new Set(["56.25rem", "48rem", "38.75rem"]);
  for (const [name, source] of sources) {
    for (const match of source.matchAll(/@media \(max-width:\s*([^)]+)\)/g)) {
      assert.ok(allowedBreakpoints.has(match[1]), `${name}: ${match[1]}`);
    }
  }

  const importantOwners = [...sources]
    .filter(([, source]) => source.includes("!important"))
    .map(([name]) => name);
  assert.deepEqual(importantOwners, ["base.css"]);
  assert.match(sources.get("base.css"), /\[hidden\][\s\S]*display: none !important/);
});

test("global focus treatment is visible and not color-only", () => {
  const components = sources.get("components.css");
  assert.match(
    components,
    /:where\(button, input, select, textarea, summary, \[tabindex\]\):focus-visible/,
  );
  assert.match(components, /outline: 3px solid var\(--focus-ring\)/);
  assert.match(components, /outline-offset: 2px/);
  assert.match(dashboard, /data-connection-state="connecting"[\s\S]*● Đang kết nối/);
});

test("global form controls and disclosure targets keep bounded hit areas", () => {
  const components = sources.get("components.css");
  assert.match(
    components,
    /input:not\(\[type="checkbox"\]\):not\(\[type="radio"\]\):not\(\[type="range"\]\),[\s\S]*select,[\s\S]*textarea \{[\s\S]*min-height: var\(--control-height\)/u,
  );
  assert.match(
    components,
    /input\[type="range"\],[\s\S]*summary \{[\s\S]*min-height: 24px/u,
  );
});

test("mobile Pomodoro sound toggle keeps a 24px hit target", () => {
  assert.match(
    sources.get("ux-local-capabilities.css"),
    /\.pomodoro-sound-toggle \{[\s\S]*min-height: 24px/u,
  );
});

test("mobile Focus controls collapse to one full-width control column", () => {
  const responsive = sources.get("ux-responsive.css");
  const mobile = responsive.match(
    /@media \(max-width:\s*48rem\) \{([\s\S]*)\}\s*$/u,
  )?.[1];
  assert.ok(mobile);
  assert.match(
    mobile,
    /\.pomodoro-actions,[\s\S]*\.daily-focus-actions,[\s\S]*grid-template-columns:\s*1fr/u,
  );
  assert.match(
    mobile,
    /\.pomodoro-actions \.button,[\s\S]*\.daily-focus-actions \.button,[\s\S]*width:\s*100%/u,
  );
  assert.match(mobile, /\.daily-focus-form,[\s\S]*grid-template-columns:\s*1fr/u);
  assert.match(dashboard, /id="pomodoroStatus"[\s\S]*aria-live="polite"/u);
  assert.match(dashboard, /id="dailyFocusStatus"[\s\S]*aria-live="polite"/u);
  assert.match(dashboard, /id="focusSessionStatus"[\s\S]*aria-live="polite"/u);
});

test("mobile navigation owns the only horizontal scrolling strip", () => {
  const responsive = sources.get("ux-responsive.css");
  const mobile = responsive.match(
    /@media \(max-width:\s*48rem\) \{([\s\S]*)\}\s*$/u,
  )?.[1];
  assert.ok(mobile);
  assert.match(
    mobile,
    /\.nav-primary-tabs \{[\s\S]*flex:\s*1 1 auto;[\s\S]*min-width:\s*0;[\s\S]*overflow-x:\s*auto;[\s\S]*overflow-y:\s*hidden;/u,
  );
  assert.match(
    mobile,
    /\.nav-primary-tabs > button \{[\s\S]*flex:\s*0 0 auto;[\s\S]*min-width:\s*5\.5rem;[\s\S]*white-space:\s*nowrap;[\s\S]*width:\s*auto;/u,
  );
  assert.match(
    mobile,
    /\.nav-more \{[\s\S]*flex:\s*0 0 auto;[\s\S]*margin-left:\s*0;/u,
  );
  assert.match(
    mobile,
    /\.nav-more > summary \{[\s\S]*min-width:\s*4\.25rem;[\s\S]*white-space:\s*nowrap;[\s\S]*width:\s*auto;/u,
  );
  assert.doesNotMatch(mobile, /scroll-behavior:\s*smooth/u);
});

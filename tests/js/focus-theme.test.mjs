import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);
const focusCss = await readFile(
  new URL("css/themes/focus.css", STATIC_ROOT),
  "utf8",
);
const tokensCss = await readFile(new URL("css/tokens.css", STATIC_ROOT), "utf8");
const componentsCss = await readFile(
  new URL("css/components.css", STATIC_ROOT),
  "utf8",
);
const actionCenterCss = await readFile(
  new URL("css/ux-action-center.css", STATIC_ROOT),
  "utf8",
);
const dashboard = await readFile(new URL("dashboard.html", STATIC_ROOT), "utf8");
const appearanceSources = await Promise.all(
  [
    "js/appearance-state.js",
    "js/appearance-bootstrap.js",
    "js/appearance.js",
    "js/settings.js",
  ].map((name) => readFile(new URL(name, STATIC_ROOT), "utf8")),
);

function declarations(source) {
  return Object.fromEntries(
    [...source.matchAll(/([\w-]+)\s*:\s*([^;{}]+);/gu)].map((match) => [
      match[1],
      match[2].replace(/\s+/gu, " ").trim(),
    ]),
  );
}

function relativeLuminance(hex) {
  assert.match(hex, /^#[0-9a-f]{6}$/iu);
  const channels = [1, 3, 5]
    .map((offset) => Number.parseInt(hex.slice(offset, offset + 2), 16) / 255)
    .map((value) => value <= 0.04045
      ? value / 12.92
      : ((value + 0.055) / 1.055) ** 2.4);
  return (0.2126 * channels[0])
    + (0.7152 * channels[1])
    + (0.0722 * channels[2]);
}

function contrastRatio(foreground, background) {
  const foregroundLuminance = relativeLuminance(foreground);
  const backgroundLuminance = relativeLuminance(background);
  return (Math.max(foregroundLuminance, backgroundLuminance) + 0.05)
    / (Math.min(foregroundLuminance, backgroundLuminance) + 0.05);
}

const focusBody = focusCss.match(
  /^:root\[data-appearance-theme="focus"\]\s*\{([\s\S]*)\}\s*$/u,
)?.[1];
assert.ok(focusBody);
const focusTokens = declarations(focusBody);
const cleanBody = tokensCss.match(/^:root\s*\{([\s\S]*?)\}/u)?.[1];
assert.ok(cleanBody);
const cleanTokens = declarations(cleanBody);

test("focus theme contains custom properties only and cannot hide features", () => {
  const declaredProperties = Object.keys(focusTokens);
  assert.ok(declaredProperties.length > 60);
  for (const property of declaredProperties) {
    assert.match(property, /^--[a-z][a-z0-9-]*$/u, property);
    assert.ok(Object.hasOwn(cleanTokens, property), property);
  }
  assert.doesNotMatch(
    focusCss,
    /::(?:before|after)|@(?:keyframes|media)/iu,
  );
  assert.equal(focusTokens["--page-background-image"], "none");
  assert.equal(focusTokens["--card-shadow"], "none");
  assert.equal(focusTokens["--approval-shadow"], "none");
  assert.doesNotMatch(focusTokens["--focus-card-background"], /gradient|url\(/iu);
  assert.doesNotMatch(focusTokens["--today-focus-background"], /gradient|url\(/iu);
});

test("focus theme is clearly distinct from clean and keeps emphasis bounded", () => {
  for (const token of [
    "--bg",
    "--card",
    "--border",
    "--accent",
    "--focus-ring",
    "--radius-large",
  ]) {
    assert.notEqual(focusTokens[token], cleanTokens[token], token);
  }
  assert.notEqual(focusTokens["--todo-surface"], focusTokens["--card-background"]);
  assert.notEqual(focusTokens["--focus-surface"], focusTokens["--card-background"]);
  assert.notEqual(focusTokens["--todo-stripe-shadow"], "none");
  assert.equal(focusTokens["--brand-shadow"], "none");
});

test("focus text, statuses, controls and ring meet contrast requirements", () => {
  const textPairs = [
    ["--text", "--page-background-color"],
    ["--text", "--card-background"],
    ["--text", "--todo-surface"],
    ["--text", "--focus-surface"],
    ["--text", "--approval-surface"],
    ["--muted", "--card-background"],
    ["--on-accent", "--accent"],
    ["--success", "--card-background"],
    ["--info", "--card-background"],
    ["--warning", "--card-background"],
    ["--danger-soft", "--card-background"],
  ];
  for (const [foreground, background] of textPairs) {
    const ratio = contrastRatio(focusTokens[foreground], focusTokens[background]);
    assert.ok(ratio >= 4.5, `${foreground}/${background}: ${ratio.toFixed(2)}`);
  }
  const ringRatio = contrastRatio(
    focusTokens["--focus-ring"],
    focusTokens["--page-background-color"],
  );
  assert.ok(ringRatio >= 3, `focus ring: ${ringRatio.toFixed(2)}`);
});

test("Todo, Focus and Action Center retain non-color boundaries", () => {
  for (const [foreground, background] of [
    ["--card-border-color", "--card-background"],
    ["--todo-border", "--todo-surface"],
    ["--focus-border", "--focus-surface"],
    ["--approval-border", "--approval-surface"],
  ]) {
    const ratio = contrastRatio(focusTokens[foreground], focusTokens[background]);
    assert.ok(ratio >= 3, `${foreground}/${background}: ${ratio.toFixed(2)}`);
  }
  assert.match(focusTokens["--todo-stripe-shadow"], /^inset 5px 0 0 /u);
  assert.match(componentsCss, /outline: 3px solid var\(--focus-ring\)/u);
  assert.match(componentsCss, /outline-offset: 2px/u);
});

test("hover, disabled and reduced-motion states remain explicit", () => {
  assert.match(
    componentsCss,
    /\.button:hover:not\(:disabled\)[\s\S]*background: var\(--accent-hover\)/u,
  );
  assert.match(
    componentsCss,
    /button:disabled,[\s\S]*cursor: not-allowed;[\s\S]*opacity: 0\.65/u,
  );
  assert.match(
    actionCenterCss,
    /@media \(prefers-reduced-motion: no-preference\)[\s\S]*animation: action-center-enter/u,
  );
});

test("Focus selection changes appearance only", () => {
  assert.match(dashboard, /id="appearanceThemeFocus"[\s\S]*value="focus"/u);
  assert.match(dashboard, /data-specialist-channel="cloud"/u);
  assert.match(dashboard, /id="researchStartCloudButton"[\s\S]*?disabled/u);
  const joinedSources = appearanceSources.join("\n");
  assert.doesNotMatch(
    joinedSources,
    /\b(?:fetch|XMLHttpRequest|WebSocket)\b|startPomodoro|startFocus/iu,
  );
});

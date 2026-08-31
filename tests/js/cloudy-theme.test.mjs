import assert from "node:assert/strict";
import { readFile, stat } from "node:fs/promises";
import test from "node:test";

const STATIC_ROOT = new URL("../../src/interfaces/static/", import.meta.url);
const CLOUDY_CSS_URL = new URL("css/themes/cloudy.css", STATIC_ROOT);
const CLOUDY_BACKGROUND_URL = new URL(
  "assets/themes/cloudy-background.svg",
  STATIC_ROOT,
);
const cloudyCss = await readFile(CLOUDY_CSS_URL, "utf8");
const cloudyBackground = await readFile(CLOUDY_BACKGROUND_URL, "utf8");
const tokensCss = await readFile(new URL("css/tokens.css", STATIC_ROOT), "utf8");
const componentsCss = await readFile(
  new URL("css/components.css", STATIC_ROOT),
  "utf8",
);
const featureSources = await Promise.all(
  [
    "ux-action-center.css",
    "ux-focus.css",
    "ux-inbox.css",
    "ux-local-capabilities.css",
    "ux-projects.css",
  ].map((name) => readFile(new URL(`css/${name}`, STATIC_ROOT), "utf8")),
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

const cloudyBody = cloudyCss.match(
  /^:root\[data-appearance-theme="cloudy"\]\s*\{([\s\S]*)\}\s*$/u,
)?.[1];
assert.ok(cloudyBody);
const cloudyTokens = declarations(cloudyBody);
const cleanBody = tokensCss.match(/^:root\s*\{([\s\S]*?)\}/u)?.[1];
assert.ok(cleanBody);
const cleanTokens = declarations(cleanBody);

test("cloudy theme contains custom properties only", () => {
  const declaredProperties = Object.keys(cloudyTokens);
  assert.ok(declaredProperties.length > 50);
  for (const property of declaredProperties) {
    assert.match(property, /^--[a-z][a-z0-9-]*$/u, property);
    assert.ok(Object.hasOwn(cleanTokens, property), property);
  }
  assert.doesNotMatch(cloudyCss, /::(?:before|after)|@keyframes/iu);
});

test("cloudy background is one bounded local static SVG", async () => {
  assert.equal(
    cloudyTokens["--page-background-image"],
    'url("/static/assets/themes/cloudy-background.svg?v=20260817-cloudy-1")',
  );
  assert.doesNotMatch(cloudyCss, /url\(["']?https?:|data:/iu);
  assert.match(cloudyBackground, /^<svg\b/u);
  assert.doesNotMatch(
    cloudyBackground,
    /<script|<foreignObject|\b(?:href|src)=["']https?:|<animate/iu,
  );
  const backgroundBytes = (await stat(CLOUDY_BACKGROUND_URL)).size;
  const themeBytes = (await stat(CLOUDY_CSS_URL)).size;
  assert.ok(backgroundBytes <= 150 * 1024, backgroundBytes);
  assert.ok(backgroundBytes + themeBytes <= 250 * 1024);
});

test("cloudy text and semantic status pairs meet WCAG AA contrast", () => {
  const textPairs = [
    ["--text", "--page-background-color"],
    ["--text", "--card-background"],
    ["--text", "--todo-surface"],
    ["--text", "--inbox-surface"],
    ["--text", "--project-surface"],
    ["--text", "--focus-surface"],
    ["--text", "--approval-surface"],
    ["--muted", "--card-background"],
    ["--on-accent", "--accent"],
    ["--success", "--card-background"],
    ["--info", "--card-background"],
    ["--warning", "--card-background"],
    ["--danger", "--card-background"],
  ];
  for (const [foreground, background] of textPairs) {
    const ratio = contrastRatio(cloudyTokens[foreground], cloudyTokens[background]);
    assert.ok(ratio >= 4.5, `${foreground}/${background}: ${ratio.toFixed(2)}`);
  }
});

test("cloudy boundaries keep feature and approval surfaces distinguishable", () => {
  const boundaryPairs = [
    ["--card-border-color", "--card-background"],
    ["--todo-border", "--todo-surface"],
    ["--inbox-border", "--inbox-surface"],
    ["--project-border", "--project-surface"],
    ["--focus-border", "--focus-surface"],
    ["--approval-border", "--approval-surface"],
  ];
  for (const [foreground, background] of boundaryPairs) {
    const ratio = contrastRatio(cloudyTokens[foreground], cloudyTokens[background]);
    assert.ok(ratio >= 3, `${foreground}/${background}: ${ratio.toFixed(2)}`);
  }
  assert.equal(
    new Set([
      cloudyTokens["--todo-surface"],
      cloudyTokens["--inbox-surface"],
      cloudyTokens["--project-surface"],
      cloudyTokens["--focus-surface"],
    ]).size,
    4,
  );
});

test("components consume semantic surfaces without layout rules in the theme", () => {
  assert.match(componentsCss, /background: var\(--card-background\)/u);
  assert.match(componentsCss, /border: 1px solid var\(--card-border-color\)/u);
  const joinedFeatures = featureSources.join("\n");
  for (const token of [
    "--todo-surface",
    "--inbox-surface",
    "--project-surface",
    "--focus-surface",
    "--approval-surface",
    "--approval-border",
  ]) {
    assert.ok(joinedFeatures.includes(`var(${token})`), token);
  }
});

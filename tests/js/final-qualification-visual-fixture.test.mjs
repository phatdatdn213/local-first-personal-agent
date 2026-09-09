import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../fixtures/final-qualification-visual.mjs", import.meta.url),
  "utf8",
);

test("final qualification fixture exposes eight deterministic synthetic states", () => {
  for (const state of ["empty", "offline", "populated", "action", "vault_drift"]) {
    assert.ok(source.includes(`"${state}"`), state);
  }
  assert.match(source, /visualState === "offline"/u);
  assert.match(source, /visualState === "populated"/u);
  assert.match(source, /visualState === "action"/u);
  assert.match(source, /phase145-synthetic-approval/u);
  assert.match(source, /phase145-synthetic-session/u);
  assert.match(source, /assistant_daily_briefing\.v1/u);
  assert.match(source, /secretary_automation_status\.v1/u);
  assert.match(source, /assistant_work_result\.v1/u);
});

test("final qualification fixture is database-free and fail-closed", () => {
  assert.doesNotMatch(source, /DataStore|sqlite|indexedDB/iu);
  assert.match(source, /visual_fixture_is_read_only/u);
  assert.match(source, /external_request_blocked/u);
  assert.match(source, /domainWrites \+= 1/u);
  assert.match(source, /externalRequests \+= 1/u);
  assert.doesNotMatch(source, /console\.(?:log|warn|error)/u);
});

test("final qualification publishes bounded zero-count safety evidence", () => {
  for (const field of [
    "cloudCalls",
    "domainWrites",
    "embeddingCalls",
    "externalRequests",
    "migrationCalls",
    "modelCalls",
    "realCredentials",
    "realUserData",
  ]) {
    assert.match(source, new RegExp(`${field}: evidence\\.${field}`, "u"));
  }
  assert.match(source, /dataset\.visualSafety = JSON\.stringify/u);
  assert.doesNotMatch(source, /evidence\.(?:key|headers|body|credential|token)/iu);
});

test("theme radios have explicit accessible names", async () => {
  const dashboard = await readFile(
    new URL("../../src/interfaces/static/dashboard.html", import.meta.url),
    "utf8",
  );
  for (const [id, name] of [
    ["appearanceThemeClean", "Gọn gàng"],
    ["appearanceThemeCloudy", "Mây Bông"],
    ["appearanceThemeFocus", "Tập Trung"],
  ]) {
    assert.match(
      dashboard,
      new RegExp(`aria-label="${name}"[\\s\\S]*id="${id}"`, "u"),
    );
  }
});

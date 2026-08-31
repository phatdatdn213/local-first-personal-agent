import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../fixtures/guided-empty-visual.mjs", import.meta.url),
  "utf8",
);

test("guided empty visual fixture is database-free and fail-closed for writes", () => {
  assert.doesNotMatch(source, /DataStore|migrate_|sqlite|indexedDB/iu);
  assert.match(source, /domainWriteAttempts \+= 1/u);
  assert.match(source, /visual_fixture_is_read_only/u);
  assert.match(source, /externalRequests \+= 1/u);
  assert.match(source, /external_request_blocked/u);
  assert.doesNotMatch(source, /console\.(?:log|warn|error)/u);
});

test("fixture reports schema-ready empty pages for Inbox and Projects", () => {
  for (const path of [
    "/inbox/schema-status",
    "/inbox",
    "/projects/schema-status",
    "/projects",
  ]) {
    assert.ok(source.includes(`url.pathname === "${path}"`), path);
  }
  assert.match(source, /has_more: false,[\s\S]*items: \[\]/u);
  assert.match(source, /await import\("\/static\/js\/app\.js\?v=20260827-phase20-inbox-triage-3"\)/u);
});

test("fixture records only safe request metadata and never stores the key", () => {
  assert.match(source, /evidence\.requests\.push\(\{ method, path: url\.pathname \}\)/u);
  assert.doesNotMatch(source, /evidence\.(?:key|headers|body|credential|token)/iu);
  assert.doesNotMatch(source, /sessionStorage|localStorage/u);
});

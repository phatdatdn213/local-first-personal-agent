import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const testDirectory = path.dirname(fileURLToPath(import.meta.url));
const staticRoot = path.resolve(testDirectory, "../../src/interfaces/static");
const javascriptRoot = path.join(staticRoot, "js");
const dashboardPath = path.join(staticRoot, "dashboard.html");

async function productionJavascript() {
  const absolutePaths = [];
  async function walk(directory) {
    for (const entry of await readdir(directory, { withFileTypes: true })) {
      const entryPath = path.join(directory, entry.name);
      if (entry.isDirectory()) await walk(entryPath);
      if (entry.isFile() && entry.name.endsWith(".js")) {
        absolutePaths.push(entryPath);
      }
    }
  }
  await walk(javascriptRoot);
  absolutePaths.sort();
  return new Map(
    await Promise.all(
      absolutePaths.map(async (absolutePath) => [
        path.relative(javascriptRoot, absolutePath),
        await readFile(absolutePath, "utf8"),
      ]),
    ),
  );
}

const sources = await productionJavascript();
const stateSource = sources.get("state.js");
const apiSource = sources.get("api.js");
const dashboard = await readFile(dashboardPath, "utf8");

test("API key has a bounded daily lifetime while session identity stays tab-local", () => {
  assert.match(stateSource, /apiKey:\s*"tro-li-api-key-daily"/u);
  assert.match(stateSource, /sessionId:\s*"tro-li-session-id"/u);
  assert.match(stateSource, /sessionStorage\.getItem\(key\)/u);
  assert.match(stateSource, /sessionStorage\.setItem\(key, value\)/u);
  assert.match(stateSource, /apiKeyTtlMs = 24 \* 60 \* 60 \* 1000/u);
  assert.match(stateSource, /localStorage\.setItem\(storageKeys\.apiKey/u);
  assert.match(stateSource, /saved\.expiresAt <= now/u);

  for (const [name, source] of sources) {
    if (name === "state.js") continue;
    assert.doesNotMatch(source, /tro-li-(?:api-key(?:-daily)?|session-id)/u, name);
    assert.doesNotMatch(
      source,
      /localStorage\.(?:getItem|setItem)\([^)]*(?:api.?key|session.?id)/iu,
      name,
    );
  }
});

test("dashboard and API requests stay relative to their serving origin", () => {
  assert.match(apiSource, /await fetch\(path,/u);
  assert.doesNotMatch(apiSource, /https?:\/\//iu);
  for (const [name, source] of sources) {
    assert.doesNotMatch(
      source,
      /(?:fetch|api)\(\s*["'`]https?:\/\//iu,
      name,
    );
  }
  assert.doesNotMatch(dashboard, /(?:src|href)=["']https?:\/\//iu);
  assert.match(dashboard, /src="\/static\/js\/app\.js\?v=/u);
  assert.match(dashboard, /href="\/static\/dashboard-ux\.css\?v=/u);
});

test("secret is not embedded in HTML, URL builders or logging", () => {
  const passwordInput = dashboard.match(/<input[^>]+id="apiKey"[^>]*>/u)?.[0];
  assert.ok(passwordInput);
  assert.match(passwordInput, /type="password"/u);
  assert.doesNotMatch(passwordInput, /\svalue=/u);
  assert.match(apiSource, /headers\["X-API-Key"\] = state\.apiKey/u);
  assert.doesNotMatch(apiSource, /console\./u);
  assert.doesNotMatch(apiSource, /[?&](?:api[_-]?key|token)=/iu);

  const allSources = [...sources.values()].join("\n");
  assert.doesNotMatch(allSources, /[?&](?:api[_-]?key|token)=\$?\{/iu);
  assert.doesNotMatch(allSources, /console\.(?:log|info|warn|error)\([^)]*apiKey/iu);
});

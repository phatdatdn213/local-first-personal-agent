import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/language-coach-registry.js",
    import.meta.url,
  ),
  "utf8",
);
const registry = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("publishes one immutable English v1 profile with generic level metadata", () => {
  const profiles = registry.listLanguageCoachLanguages();

  assert.equal(registry.LANGUAGE_COACH_REGISTRY_VERSION, "language_coach_languages.v1");
  assert.equal(profiles.length, 1);
  assert.equal(profiles[0].id, "en");
  assert.equal(profiles[0].label, "English");
  assert.equal(profiles[0].targetName, "tiếng Anh");
  assert.deepEqual(profiles[0].levelFramework, {
    id: "cefr",
    label: "CEFR",
  });
  assert.deepEqual(
    profiles[0].levels.map(({ id }) => id),
    ["pre_a1", "a1", "a2", "b1", "b2", "c1", "c2"],
  );
  assert.equal(Object.isFrozen(profiles), true);
  assert.equal(Object.isFrozen(profiles[0]), true);
  assert.equal(Object.isFrozen(profiles[0].levelFramework), true);
  assert.equal(Object.isFrozen(profiles[0].levels), true);
  assert.equal(
    profiles[0].levels.every((level) => Object.isFrozen(level)),
    true,
  );
  assert.throws(() => profiles.push({ id: "ja" }), TypeError);
});

test("resolves language-specific levels and fails closed for unknown ids", () => {
  assert.equal(registry.getLanguageCoachLanguage("en")?.label, "English");
  assert.equal(registry.getLanguageCoachLanguage("ja"), null);
  assert.equal(registry.getLanguageCoachLanguage(null), null);
  assert.deepEqual(registry.getLanguageCoachLevel("en", "b1"), {
    id: "b1",
    label: "B1",
    description: "trung cấp",
  });
  assert.equal(registry.getLanguageCoachLevel("en", "n1"), null);
  assert.equal(registry.getLanguageCoachLevel("ja", "n1"), null);
});

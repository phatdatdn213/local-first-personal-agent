import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-handoff-copy.js",
    import.meta.url,
  ),
  "utf8",
);
const clipboard = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("copies the exact full prompt, including rules and response schema", async () => {
  const fullPrompt =
    "Bản dễ đọc\nTASK_JSON\n{}\nRESPONSE_RULES\nQuy tắc" +
    "\nRESPONSE_SCHEMA\n{\"type\":\"object\"}";
  const copied = [];
  const promptElement = { value: fullPrompt };

  const result = await clipboard.copyCompleteCloudPrompt(promptElement, {
    navigatorRef: {
      clipboard: {
        writeText: async (value) => copied.push(value),
      },
    },
    documentRef: {},
  });

  assert.equal(result, true);
  assert.deepEqual(copied, [fullPrompt]);
  assert.match(copied[0], /RESPONSE_SCHEMA/);
});

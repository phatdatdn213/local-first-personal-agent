import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../../src/interfaces/static/js/api-error.js", import.meta.url),
  "utf8",
);
const errors = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("extracts a readable FastAPI detail instead of exposing raw JSON", () => {
  assert.equal(
    errors.apiErrorMessage('{"detail":"API key không hợp lệ"}', 401),
    "API key không hợp lệ",
  );
});

test("summarizes validation details", () => {
  assert.equal(
    errors.apiErrorMessage(
      '{"detail":[{"msg":"ID không hợp lệ"},{"msg":"Thiếu tiêu đề"}]}',
      422,
    ),
    "ID không hợp lệ; Thiếu tiêu đề",
  );
});

test("keeps bounded plain text and supplies an empty-body fallback", () => {
  assert.equal(errors.apiErrorMessage("temporary failure", 500), "temporary failure");
  assert.equal(
    errors.apiErrorMessage("", 503),
    "Server trả về lỗi HTTP 503.",
  );
  assert.equal(errors.apiErrorMessage("x".repeat(1500), 500).length, 1000);
});

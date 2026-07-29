import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../../src/interfaces/static/js/ui.js", import.meta.url),
  "utf8",
);
const ui = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("escapes all HTML-significant characters", () => {
  assert.equal(
    ui.escapeHtml(`<tag a="b">'&`),
    "&lt;tag a=&quot;b&quot;&gt;&#039;&amp;",
  );
});

test("accepts only positive integer Todo identifiers", () => {
  assert.equal(ui.validTodoId(1), true);
  assert.equal(ui.validTodoId("7"), true);
  assert.equal(ui.validTodoId(0), false);
  assert.equal(ui.validTodoId(-1), false);
  assert.equal(ui.validTodoId("invalid"), false);
});

test("renders a stable empty collection message", () => {
  const container = { innerHTML: "" };
  ui.renderList(container, [], () => "");
  assert.match(container.innerHTML, /Không có dữ liệu/);
});

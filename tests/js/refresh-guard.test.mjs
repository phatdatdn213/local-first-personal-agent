import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL("../../src/interfaces/static/js/refresh-guard.js", import.meta.url),
  "utf8",
);
const guard = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

function fixture({ value = "", defaultValue = "", focused = false } = {}) {
  const input = { value, defaultValue };
  const container = {
    contains(candidate) {
      return candidate === input;
    },
    querySelectorAll(selector) {
      assert.equal(selector, 'input[type="datetime-local"]');
      return [input];
    },
  };
  return {
    activeElement: focused ? input : null,
    container,
  };
}

test("protects a dirty input from background replacement", () => {
  const { container } = fixture({
    value: "2026-07-28T09:00",
    defaultValue: "",
  });

  assert.equal(
    guard.hasDirtyOrFocusedInput(container, {
      activeElement: null,
      selector: 'input[type="datetime-local"]',
    }),
    true,
  );
});

test("protects a focused input even before its value changes", () => {
  const { activeElement, container } = fixture({ focused: true });

  assert.equal(
    guard.hasDirtyOrFocusedInput(container, {
      activeElement,
      selector: 'input[type="datetime-local"]',
    }),
    true,
  );
});

test("allows refresh when inputs are idle and unchanged", () => {
  const { container } = fixture();

  assert.equal(
    guard.hasDirtyOrFocusedInput(container, {
      activeElement: null,
      selector: 'input[type="datetime-local"]',
    }),
    false,
  );
});

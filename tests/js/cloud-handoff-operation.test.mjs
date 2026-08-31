import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-handoff-operation.js",
    import.meta.url,
  ),
  "utf8",
);
const moduleUrl = `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
const { createExclusiveOperationGate } = await import(moduleUrl);

test("allows exactly one active handoff operation", () => {
  const gate = createExclusiveOperationGate();

  assert.equal(gate.active(), false);
  assert.equal(gate.begin(), true);
  assert.equal(gate.active(), true);
  assert.equal(gate.begin(), false);
  assert.equal(gate.active(), true);
});

test("finishes idempotently and can start the next operation", () => {
  const gate = createExclusiveOperationGate();

  assert.equal(gate.finish(), false);
  assert.equal(gate.begin(), true);
  assert.equal(gate.finish(), true);
  assert.equal(gate.finish(), false);
  assert.equal(gate.begin(), true);
});

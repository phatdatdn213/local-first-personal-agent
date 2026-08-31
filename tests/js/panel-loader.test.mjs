import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function moduleUrl(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const loader = await import(moduleUrl(
  await readFile(
    new URL("../../src/interfaces/static/js/panel-loader.js", import.meta.url),
    "utf8",
  ),
));

test("settled panel loader presents successes and isolates resource failure", async () => {
  const presented = [];
  const expectedError = new Error("scheduled unavailable");
  const panelLoader = loader.createPanelLoader({
    resources: [
      {
        label: "Lịch",
        name: "calendar",
        async request() { return [{ id: 1 }]; },
        present(value) { presented.push(["calendar", value]); },
      },
      {
        label: "Nhắc & tự động",
        name: "scheduled",
        async request() { throw expectedError; },
        present(value) { presented.push(["scheduled", value]); },
      },
    ],
  });

  const outcome = await panelLoader.load();

  assert.deepEqual(presented, [["calendar", [{ id: 1 }]]]);
  assert.deepEqual(outcome.values, { calendar: [{ id: 1 }] });
  assert.equal(outcome.failures.length, 1);
  assert.equal(outcome.failures[0].name, "scheduled");
  assert.equal(outcome.failures[0].error, expectedError);
});

test("concurrent panel loads share one exact request per resource", async () => {
  let calls = 0;
  let release;
  const pending = new Promise((resolve) => { release = resolve; });
  const panelLoader = loader.createPanelLoader({
    resources: [{
      name: "notes",
      label: "Ghi chú",
      async request() {
        calls += 1;
        await pending;
        return [];
      },
      present() {},
    }],
  });

  const first = panelLoader.load();
  const second = panelLoader.load();
  assert.equal(first, second);
  assert.equal(calls, 1);
  release();
  await first;
});

test("invalid or duplicate resource definitions fail closed", () => {
  assert.throws(() => loader.createPanelLoader({ resources: [] }), /at least one/u);
  assert.throws(
    () => loader.createPanelLoader({
      resources: [
        { name: "notes", request() {}, present() {} },
        { name: "notes", request() {}, present() {} },
      ],
    }),
    /Duplicate panel resource/u,
  );
});

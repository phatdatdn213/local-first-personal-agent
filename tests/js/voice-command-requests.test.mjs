import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const requests = await import(
  dataModule(
    await readFile(
      new URL(
        "../../src/interfaces/static/js/voice-command-requests.js",
        import.meta.url,
      ),
      "utf8",
    ),
  ),
);

test("builds only canonical code-owned voice requests", () => {
  assert.equal(
    requests.buildVoiceTodoRequest({ title: "mua sữa" }),
    "Thêm việc cần làm: mua sữa",
  );
  assert.equal(
    requests.buildVoiceCalendarRequest({
      startAt: "2026-08-10T09:30:00+07:00",
      title: "họp nhóm",
    }),
    'Tạo sự kiện "họp nhóm" bắt đầu lúc 2026-08-10T09:30:00+07:00, chỉ lưu trên máy',
  );
});

test("rejects unsafe titles and unbounded calendar time", () => {
  for (const title of ["", "x; y", 'x "y"', "x`y"]) {
    assert.throws(
      () => requests.buildVoiceTodoRequest({ title }),
      TypeError,
    );
  }
  assert.throws(
    () => requests.buildVoiceCalendarRequest({
      startAt: "2026-08-10 09:30",
      title: "họp nhóm",
    }),
    TypeError,
  );
});

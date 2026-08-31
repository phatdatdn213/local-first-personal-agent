import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/email-draft-request.js",
    import.meta.url,
  ),
  "utf8",
);
const email = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("builds only the exact advisory Email Draft request", () => {
  const request = email.buildEmailDraftRequest({
    constraintsText: "Ngắn gọn\nLịch sự",
    objective: "  Xác nhận lịch họp  ",
    recipient: "  Chị An  ",
  });

  assert.deepEqual(request, {
    workflow: "email_draft",
    objective: "Xác nhận lịch họp",
    constraints: ["Ngắn gọn", "Lịch sự"],
    recipient: "Chị An",
  });
  assert.equal(Object.isFrozen(request), true);
  assert.equal(Object.isFrozen(request.constraints), true);
  assert.equal("send" in request, false);
  assert.equal("action" in request, false);
  assert.equal("tool" in request, false);
});

test("preserves the exact Email Draft field and line limits", () => {
  const cases = [
    [{ objective: "", recipient: "An" }, "cloudObjective"],
    [{ objective: "x".repeat(1_201), recipient: "An" }, "cloudObjective"],
    [{ objective: "Draft", recipient: "" }, "cloudRecipient"],
    [{ objective: "Draft", recipient: "x".repeat(301) }, "cloudRecipient"],
    [
      {
        constraintsText: Array.from({ length: 9 }, (_, index) => `${index}`).join("\n"),
        objective: "Draft",
        recipient: "An",
      },
      "cloudConstraints",
    ],
    [
      {
        constraintsText: "x".repeat(501),
        objective: "Draft",
        recipient: "An",
      },
      "cloudConstraints",
    ],
  ];
  for (const [values, field] of cases) {
    assert.throws(
      () => email.buildEmailDraftRequest(values),
      (error) =>
        error instanceof email.CloudHandoffRequestValidationError &&
        error.field === field,
    );
  }
});

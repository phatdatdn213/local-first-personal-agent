import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/cloud-handoff-presentation.js",
    import.meta.url,
  ),
  "utf8",
);
const { cloudHandoffPresentation } = await import(
  `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`
);

test("uses action-oriented copy for every independent specialist", () => {
  assert.equal(
    cloudHandoffPresentation("public_research").prepareButtonLabel,
    "Chuẩn bị yêu cầu nghiên cứu",
  );
  assert.equal(
    cloudHandoffPresentation("learning_plan").prepareButtonLabel,
    "Chuẩn bị lộ trình",
  );
  assert.equal(
    cloudHandoffPresentation("learning_plan", "local").prepareButtonLabel,
    "Tạo lộ trình trên máy",
  );
  assert.equal(
    cloudHandoffPresentation("language_practice", "local").prepareButtonLabel,
    "Bắt đầu luyện trên máy",
  );
  assert.equal(
    cloudHandoffPresentation("language_practice", "cloud").prepareButtonLabel,
    "Bắt đầu luyện với dịch vụ bên ngoài",
  );
  assert.equal(
    cloudHandoffPresentation("email_draft").prepareButtonLabel,
    "Chuẩn bị bản nháp email",
  );
  assert.equal(
    cloudHandoffPresentation("email_draft", "local").prepareButtonLabel,
    "Soạn bản nháp trên máy",
  );
});

test("falls back to neutral copy for an unknown workflow", () => {
  const presentation = cloudHandoffPresentation("future_specialist");

  assert.equal(presentation.prepareButtonLabel, "Chuẩn bị yêu cầu");
  assert.equal(Object.isFrozen(presentation), true);
});

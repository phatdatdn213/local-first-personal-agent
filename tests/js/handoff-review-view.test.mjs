import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const uiSource = await readFile(
  new URL("../../src/interfaces/static/js/ui.js", import.meta.url),
  "utf8",
);
const viewSource = (
  await readFile(
    new URL(
      "../../src/interfaces/static/js/handoff-review-view.js",
      import.meta.url,
    ),
    "utf8",
  )
).replace('"./ui.js"', JSON.stringify(dataModule(uiSource)));
const view = await import(dataModule(viewSource));

class FakeElement {
  constructor(tagName, ownerDocument) {
    this.tagName = tagName.toUpperCase();
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.attributes = new Map();
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.focused = false;
    this.hidden = false;
    this.textContent = "";
  }

  appendChild(child) {
    this.children.push(child);
    return child;
  }

  replaceChildren(...children) {
    this.children = [...children];
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  focus() {
    this.focused = true;
  }
}

class FakeDocument {
  constructor() {
    this.nodes = new Map();
  }

  createElement(tagName) {
    return new FakeElement(tagName, this);
  }

  getElementById(id) {
    return this.nodes.get(id) || null;
  }

  add(id, tagName = "div") {
    const node = new FakeElement(tagName, this);
    this.nodes.set(id, node);
    return node;
  }
}

function descendants(node, tagName) {
  const normalized = tagName.toUpperCase();
  const found = [];
  for (const child of node.children) {
    if (child.tagName === normalized) found.push(child);
    found.push(...descendants(child, normalized));
  }
  return found;
}

function installDocument() {
  const documentRef = new FakeDocument();
  for (const [id, tag] of [
    ["handoffReviewList", "div"],
    ["handoffReviewStatus", "p"],
    ["handoffReviewRefresh", "button"],
    ["handoffReviewState", "select"],
    ["handoffReviewPrev", "button"],
    ["handoffReviewNext", "button"],
    ["handoffReviewPage", "span"],
    ["handoffReviewDetail", "article"],
    ["handoffReviewCloseDetail", "button"],
  ]) {
    documentRef.add(id, tag);
  }
  globalThis.document = documentRef;
  return documentRef;
}

test("renders only safe lifecycle metadata and emphasizes Cần xem lại", () => {
  const documentRef = installDocument();
  const attack = '<img src=x onerror="alert(1)">';
  view.renderHandoffReviewList([
    {
      execution_id: "a".repeat(32),
      state: "needs_review",
      workflow: "language_practice",
      execution_channel: "local",
      updated_at: "2026-08-10T10:00:00+07:00",
      failure_code: attack,
      prompt: "must not render",
      result: "must not render",
    },
  ]);

  const list = documentRef.getElementById("handoffReviewList");
  assert.equal(list.children[0].dataset.state, "needs_review");
  assert.equal(descendants(list, "img").length, 0);
  assert.equal(descendants(list, "button")[0].textContent, "Cần xem lại");
  assert.equal(descendants(list, "p")[1].textContent, `Mã lỗi an toàn: ${attack}`);
  assert.equal(list.textContent.includes?.("must not render") || false, false);
});

test("renders read-only detail without prompt or result controls", () => {
  const documentRef = installDocument();
  view.renderHandoffReviewDetail({
    execution_id: "b".repeat(32),
    state: "failed",
    workflow: "public_research",
    execution_channel: "manual",
    created_at: "2026-08-10T09:00:00+07:00",
    updated_at: "2026-08-10T10:00:00+07:00",
    failure_code: "safe_failure",
    completed_steps: 0,
    total_steps: 1,
    attempt_count: 1,
    prompt: "private prompt",
    result: "private result",
  });

  const detail = documentRef.getElementById("handoffReviewDetail");
  const rendered = descendants(detail, "p").map((node) => node.textContent).join(" ");
  assert.equal(detail.hidden, false);
  assert.equal(detail.focused, true);
  assert.match(rendered, /safe_failure/);
  assert.doesNotMatch(rendered, /private prompt|private result/);
  assert.equal(descendants(detail, "button").length, 0);
});

test("Cần xem lại keeps technical binding collapsed and explains the next action", () => {
  const documentRef = installDocument();
  view.renderHandoffReviewDetail({
    execution_id: "c".repeat(32),
    state: "needs_review",
    workflow: "language_practice",
    execution_channel: "local",
    provider_id: "ollama_local_language_coach",
    model_id: "qwen2.5:3b-instruct",
    created_at: "2026-08-29T10:00:00+07:00",
    updated_at: "2026-08-29T10:01:00+07:00",
    failure_code: "local_result_uncertain",
    completed_steps: 0,
    total_steps: 1,
    attempt_count: 1,
  });
  const detail = documentRef.getElementById("handoffReviewDetail");
  const text = descendants(detail, "p").map((node) => node.textContent).join("\n");
  assert.match(text, /Trên máy/u);
  assert.match(text, /ollama_local_language_coach/u);
  assert.match(text, /qwen2\.5:3b-instruct/u);
  assert.match(text, /không tự thử lại/u);
  assert.match(text, /tạo yêu cầu mới/u);
  assert.equal(descendants(detail, "details").length, 1);
  assert.equal(descendants(detail, "button").length, 0);
});

test("applies bounded pagination controls", () => {
  const documentRef = installDocument();
  view.renderHandoffReviewPagination({ offset: 10, count: 10, nextOffset: 20 });

  assert.equal(documentRef.getElementById("handoffReviewPrev").disabled, false);
  assert.equal(documentRef.getElementById("handoffReviewNext").disabled, false);
  assert.equal(documentRef.getElementById("handoffReviewPage").textContent, "Mục 11–20");
});

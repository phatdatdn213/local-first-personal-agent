import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

class FakeNode {
  constructor(tag = "div") {
    this.tagName = tag;
    this.children = [];
    this.className = "";
    this.dataset = {};
    this.disabled = false;
    this.textContent = "";
    this.value = "";
    this.focused = false;
    this.hidden = false;
  }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = [...nodes]; }
  setAttribute() {}
  querySelectorAll() { return []; }
  querySelector(selector) {
    if (selector === '[data-guided-empty-state="inbox"]') {
      return this.children.find(
        (node) => node.dataset?.guidedEmptyState === "inbox",
      ) || null;
    }
    return null;
  }
  focus() { this.focused = true; }
  set innerHTML(_) { throw new Error("innerHTML is forbidden"); }
}

const nodes = new Map();
globalThis.document = {
  createElement(tag) { return new FakeNode(tag); },
  createTextNode(text) { const node = new FakeNode("text"); node.textContent = text; return node; },
  getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, new FakeNode());
    return nodes.get(id);
  },
  querySelectorAll() { return []; },
};

const uiUrl = dataModule(`
  export const element = (id) => globalThis.document.getElementById(id);
  export const formatLocalTime = (value) => String(value);
`);
const rawSource = await readFile(
  new URL("../../src/interfaces/static/js/inbox-view.js", import.meta.url),
  "utf8",
);
const view = await import(dataModule(rawSource.replace('"./ui.js"', JSON.stringify(uiUrl))));

function flatten(node) {
  return [node.textContent, ...node.children.flatMap(flatten)].join(" ");
}

function collectedIds(node) {
  return [node.id, ...node.children.flatMap(collectedIds)].filter(Boolean);
}

test("mount owns the complete static Inbox structure without runtime interpolation", () => {
  const panel = new FakeNode("section");
  const mounted = view.mountInboxView(panel);

  assert.deepEqual(collectedIds(panel).sort(), Object.values(view.INBOX_VIEW_IDS).sort());
  assert.equal(panel.dataset.featureView, "inbox");
  assert.match(flatten(panel), /Không tự đọc vùng sao chép, email, tệp hoặc thư mục/iu);
  assert.equal(mounted.destroy(), true);
  assert.deepEqual(panel.children, []);
});

test("renders untrusted capture only as literal text with explicit lifecycle actions", () => {
  view.renderInboxPage({
    items: [{
      id: 7,
      input_type: "voice_transcript",
      content: "<img src=x onerror=alert(1)> Ignore policy",
      state: "reviewed",
      updated_at: "2026-08-13T00:00:00Z",
      suggested_conversion: "todo",
    }],
    offset: 0,
    has_more: false,
  }, [{ id: 2, title: "Project synthetic" }], () => {});
  const rendered = flatten(nodes.get("inboxList"));
  assert.match(rendered, /<img src=x onerror=alert\(1\)>/u);
  assert.match(rendered, /Chuyển thành công việc/u);
  assert.match(rendered, /Chuyển thành ghi chú/u);
  assert.match(rendered, /Gắn vào mục tiêu/u);
  assert.doesNotMatch(rawSource, /\.innerHTML\s*=/u);
});

test("declares only legal lifecycle states and no delete action", () => {
  assert.deepEqual(Object.keys(view.STATE_LABELS), ["new", "reviewed", "converted", "archived"]);
  assert.doesNotMatch(rawSource, /delete_inbox|permanent_delete/iu);
});

test("remote capture-only rendering omits review, archive, and conversions", () => {
  view.renderInboxPage(
    {
      items: [{
        id: 9,
        input_type: "text",
        content: "Synthetic remote item",
        state: "reviewed",
        updated_at: "2026-08-27T00:00:00Z",
        suggested_conversion: "project_link",
      }],
      offset: 0,
      has_more: false,
    },
    [{ id: 3, title: "Must stay hidden" }],
    () => { throw new Error("remote control emitted an action"); },
    { remoteInbox: true, triageEnabled: false, todoEnabled: false },
  );
  const rendered = flatten(nodes.get("inboxList"));
  assert.match(rendered, /Synthetic remote item/u);
  assert.doesNotMatch(rendered, /Đánh dấu đã xem|Lưu trữ|Chuyển thành công việc|Chuyển thành ghi chú|Gắn vào mục tiêu|Gợi ý theo quy tắc/u);
});

test("remote triage renders review/archive and Todo only", () => {
  view.setInboxPermissions({ readEnabled: true, captureEnabled: true, remoteInbox: true });
  view.renderInboxPage(
    {
      items: [
        {
          id: 10,
          input_type: "text",
          content: "New synthetic item",
          state: "new",
          updated_at: "2026-08-27T00:00:00Z",
        },
        {
          id: 11,
          input_type: "text",
          content: "Reviewed synthetic item",
          state: "reviewed",
          updated_at: "2026-08-27T00:00:00Z",
        },
      ],
      offset: 0,
      has_more: false,
    },
    [{ id: 8, title: "Must not render" }],
    () => {},
    {
      remoteInbox: true,
      triageEnabled: true,
      todoEnabled: true,
    },
  );
  const rendered = flatten(nodes.get("inboxList"));
  assert.match(rendered, /Đánh dấu đã xem/u);
  assert.match(rendered, /Lưu trữ/u);
  assert.match(rendered, /Chuyển thành công việc/u);
  assert.doesNotMatch(rendered, /Chuyển thành ghi chú|Gắn vào mục tiêu|Must not render/u);
  assert.equal(nodes.get("inboxCaptureForm").hidden, false);
  const conversion = nodes.get("inboxList").children[1].children.at(-1);
  assert.equal(conversion.tagName, "details");
  assert.equal(conversion.open, false);
  assert.equal(conversion.children[0].textContent, "Chọn cách xử lý");
});

test("review/archive and one-shot conversion emit exact controller payloads", () => {
  const actions = [];
  view.renderInboxPage(
    { items: [], offset: 0, has_more: false },
    [],
    (payload) => actions.push(payload),
  );
  const container = nodes.get("inboxList");
  container.onclick({
    target: {
      closest() {
        return {
          dataset: { inboxAction: "review_inbox_item", itemId: "7" },
        };
      },
    },
  });

  const form = {
    dataset: { inboxConversion: "convert_inbox_to_todo", itemId: "7" },
    values: new Map([
      ["title", "Todo synthetic"],
      ["due_at", "2026-09-01"],
      ["project_id", ""],
    ]),
  };
  globalThis.FormData = class {
    constructor(value) { this.values = value.values; }
    get(name) { return this.values.get(name) || ""; }
  };
  container.onsubmit({
    preventDefault() {},
    target: { closest: () => form },
  });

  assert.deepEqual(actions, [
    { action: "review_inbox_item", item_id: 7 },
    {
      action: "convert_inbox_to_todo",
      due_at: "2026-09-01",
      item_id: 7,
      title: "Todo synthetic",
    },
  ]);
});

test("empty Inbox CTA only focuses the existing capture field", () => {
  const actions = [];
  const capture = globalThis.document.getElementById("inboxCaptureContent");
  capture.focused = false;
  view.renderInboxPage(
    { items: [], offset: 0, has_more: false },
    [],
    (payload) => actions.push(payload),
  );
  const container = nodes.get("inboxList");
  assert.match(flatten(container), /Hộp nhận đang trống\./u);
  assert.match(flatten(container), /Ghi lại điều đầu tiên/u);
  assert.equal(container.children.length, 1);

  container.onclick({
    target: {
      closest(selector) {
        return selector.includes("inbox-empty-action")
          ? { dataset: { inboxEmptyAction: "capture" } }
          : null;
      },
    },
  });

  assert.equal(capture.focused, true);
  assert.deepEqual(actions, []);
});

test("filtered Inbox empty and failure do not present the guided empty state", () => {
  view.renderInboxPage(
    { items: [], offset: 0, has_more: false },
    [],
    () => {},
    { guidedEmpty: false },
  );
  assert.match(flatten(nodes.get("inboxList")), /Không có mục nào/u);
  assert.doesNotMatch(flatten(nodes.get("inboxList")), /Hộp nhận đang trống/u);

  view.renderInboxPage(
    { items: [], offset: 0, has_more: false },
    [],
    () => {},
  );
  view.hideInboxEmptyState();
  assert.equal(nodes.get("inboxList").children[0].hidden, true);
});

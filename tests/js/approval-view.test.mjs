import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

function dataModule(source) {
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const source = await readFile(
  new URL(
    "../../src/interfaces/static/js/approval-view.js",
    import.meta.url,
  ),
  "utf8",
);
const view = await import(dataModule(source));

function naturalPresentation(overrides = {}) {
  return {
    title: "Đánh dấu việc là đã hoàn thành",
    description: "Chuyển việc đã chọn sang danh sách hoàn thành.",
    impact: "Nếu bạn cho phép, dữ liệu lưu trên máy này sẽ được thay đổi.",
    fields: [{ label: "Việc cần làm", value: "Số 23" }],
    can_approve: true,
    ...overrides,
  };
}

test("renders only the natural-language approval presentation", () => {
  const html = view.renderApprovalMarkup([
    {
      id: "action-23",
      tool: "complete_todo",
      risk: "local_write",
      scope: "local",
      arguments: { todo_id: 23 },
      allow_always: true,
      persistent_scope: "complete_todo",
      policy_revision: 4,
      presentation: naturalPresentation(),
    },
  ]);

  assert.match(html, /Đánh dấu việc là đã hoàn thành/);
  assert.match(html, /Chuyển việc đã chọn sang danh sách hoàn thành/);
  assert.match(html, /<dt>Việc cần làm<\/dt><dd>Số 23<\/dd>/);
  assert.match(html, /dữ liệu lưu trên máy này sẽ được thay đổi/);
  assert.match(html, />Cho phép lần này<\/button>/);
  assert.match(html, />Luôn cho phép trên máy này<\/button>/);
  assert.match(html, />Từ chối<\/button>/);
  assert.match(html, /data-approval-decision="once"/);
  assert.match(html, /data-approval-decision="always"/);
  assert.match(html, /data-approval-decision="reject"/);
  assert.doesNotMatch(html, /Chi tiết kỹ thuật|<pre|<code|<details/);
  assert.doesNotMatch(
    html,
    /complete_todo|local_write|persistent_scope|policy_revision|todo_id/,
  );
});

test("does not offer a persistent grant when the policy disallows it", () => {
  const html = view.renderApprovalMarkup([
    {
      id: "delete-7",
      tool: "delete_todo",
      risk: "destructive",
      arguments: { todo_id: 7 },
      allow_always: false,
      presentation: naturalPresentation({
        title: "Xóa việc cần làm",
        description: "Xóa vĩnh viễn việc đã chọn.",
        impact:
          "Nếu bạn cho phép, dữ liệu nêu trên sẽ bị xóa vĩnh viễn.",
        fields: [{ label: "Việc cần làm", value: "Số 7" }],
      }),
    },
  ]);

  assert.match(html, /Xóa việc cần làm/);
  assert.match(html, /bị xóa vĩnh viễn/);
  assert.match(html, />Cho phép lần này<\/button>/);
  assert.doesNotMatch(html, /Luôn cho phép trên máy này/);
  assert.match(html, />Từ chối<\/button>/);
});

test("renders exact governed context source destination content and egress impact", () => {
  const html = view.renderApprovalMarkup([
    {
      id: "context-egress-action-synthetic",
      allow_always: false,
      presentation: naturalPresentation({
        title: "Cho phép gửi Context Package này",
        description:
          "Bản xem trước chưa gửi dữ liệu và chỉ đóng gói các trường hiển thị.",
        impact:
          "Backend tạo một receipt dùng một lần cho lần gửi kế tiếp tới ChatGPT.",
        fields: [
          { label: "Nguồn", value: "todo:7" },
          { label: "Phân loại backend", value: "personal" },
          { label: "Đích", value: "ChatGPT qua Secretary/n8n" },
          { label: "Chia sẻ: title", value: "Synthetic bounded title" },
        ],
      }),
    },
  ]);

  assert.match(html, /Cho phép gửi Context Package này/u);
  assert.match(html, /<dt>Nguồn<\/dt><dd>todo:7<\/dd>/u);
  assert.match(html, /<dt>Phân loại backend<\/dt><dd>personal<\/dd>/u);
  assert.match(html, /<dt>Đích<\/dt><dd>ChatGPT qua Secretary\/n8n<\/dd>/u);
  assert.match(html, /Synthetic bounded title/u);
  assert.match(html, /receipt dùng một lần/u);
  assert.doesNotMatch(html, /Luôn cho phép trên máy này/u);
});

test("renders an optional local context without exposing it as a machine field", () => {
  const html = view.renderApprovalMarkup([
    {
      id: "complete-7",
      tool: "complete_todo",
      arguments: { todo_id: 7 },
      display_context: "Việc cần làm số 7 — Báo cáo <nội bộ>",
      presentation: naturalPresentation({
        fields: [{ label: "Việc cần làm", value: "Số 7" }],
      }),
    },
  ]);

  assert.match(
    html,
    /class="approval-target">Việc cần làm số 7 — Báo cáo &lt;nội bộ&gt;/,
  );
  assert.doesNotMatch(html, /display_context/);
});

test("escapes presentation text and never renders raw machine fields", () => {
  const html = view.renderApprovalMarkup([
    {
      id: 'action"><script>alert("id")</script>',
      tool: '<img src=x onerror="alert(1)">',
      risk: "unknown",
      scope: "</pre><script>alert(2)</script>",
      arguments: {
        title: '</pre><script>alert("argument")</script>',
      },
      presentation: naturalPresentation({
        title: '<img src=x onerror="alert(3)">',
        description: '<script>alert("description")</script>',
        fields: [
          {
            label: '<b onmouseover="alert(4)">Nhãn</b>',
            value: '<svg onload="alert(5)">giá trị</svg>',
          },
        ],
      }),
    },
  ]);

  assert.doesNotMatch(html, /<script>/);
  assert.doesNotMatch(html, /<img/);
  assert.doesNotMatch(html, /<svg/);
  assert.doesNotMatch(html, /data-approval-id="action">/);
  assert.match(html, /&lt;script&gt;alert/);
  assert.match(html, /&lt;img src=x onerror=/);
  assert.match(html, /&lt;svg onload=/);
  assert.match(html, /data-approval-id="action&quot;&gt;&lt;script&gt;/);
  assert.doesNotMatch(html, /alert\(1\)|alert\(2\)|alert\("argument"\)/);
});

test("fails closed when a tool has no safe natural-language presentation", () => {
  const html = view.renderApprovalMarkup([
    {
      id: "unknown-action",
      tool: "future_privileged_tool",
      risk: "privileged",
      scope: "secret-scope",
      arguments: { command: "dangerous --flag" },
      allow_always: true,
    },
  ]);

  assert.match(html, /Hành động chưa có mô tả an toàn/);
  assert.match(html, /hãy từ chối/i);
  assert.doesNotMatch(html, />Cho phép lần này<\/button>/);
  assert.doesNotMatch(html, /Luôn cho phép trên máy này/);
  assert.match(html, />Từ chối<\/button>/);
  assert.doesNotMatch(
    html,
    /future_privileged_tool|secret-scope|dangerous --flag|privileged/,
  );
});

test("renders a stable empty state for malformed collections", () => {
  assert.match(view.renderApprovalMarkup(null), /Không có hành động nào/);
  assert.match(
    view.renderApprovalMarkup([{ id: "" }, null]),
    /Không có hành động nào/,
  );
});

class FakeContainer {
  constructor() {
    this.innerHTML = "";
    this.listeners = new Map();
  }

  addEventListener(type, callback) {
    this.listeners.set(type, callback);
  }

  removeEventListener(type, callback) {
    if (this.listeners.get(type) === callback) this.listeners.delete(type);
  }

  contains(node) {
    return node?.inside === true;
  }

  click(target) {
    this.listeners.get("click")?.({ target });
  }
}

function approvalButton(actionId, decision, inside = true) {
  const button = {
    inside,
    dataset: {
      approvalId: actionId,
      approvalDecision: decision,
    },
  };
  return {
    closest(selector) {
      assert.equal(
        selector,
        "button[data-approval-decision][data-approval-id]",
      );
      return button;
    },
  };
}

test("delegates a validated decision through the presenter callback", () => {
  const container = new FakeContainer();
  const decisions = [];
  const presenter = view.createApprovalPresenter(container, {
    onDecision(selection) {
      decisions.push(selection);
    },
  });

  presenter.render([
    {
      id: "action-23",
      presentation: naturalPresentation(),
    },
  ]);
  assert.match(container.innerHTML, /action-23/);

  container.click(approvalButton("action-23", "once"));
  container.click(approvalButton("action-23", "unsafe"));
  container.click(approvalButton("outside", "reject", false));

  assert.deepEqual(decisions, [
    { actionId: "action-23", decision: "once" },
  ]);

  presenter.destroy();
  container.click(approvalButton("action-23", "reject"));
  assert.equal(decisions.length, 1);
  assert.equal(container.listeners.has("click"), false);
});

test("requires explicit DOM and callback dependencies", () => {
  assert.throws(
    () => view.createApprovalPresenter(null, { onDecision() {} }),
    /container DOM hợp lệ/,
  );
  assert.throws(
    () => view.createApprovalPresenter(new FakeContainer(), {}),
    /callback onDecision/,
  );
});

test("diff preserves lines and content beyond ordinary field limit, escaping markup", () => {
  const diff = "--- note\n+++ note\n-Old\n+<script>inert</script>\n+" + "x".repeat(1500) + "END\n";
  const html = view.renderApprovalMarkup([{id: "diff", presentation: naturalPresentation({fields: [{label: "Exact diff", value: diff, format: "diff"}]})}]);
  assert.ok(html.includes('<pre class="approval-diff">--- note\n+++ note\n-Old\n+&lt;script&gt;inert&lt;/script&gt;'));
  assert.ok(html.includes("x".repeat(1500) + "END\n</pre>"));
  assert.ok(html.includes('data-approval-decision="once"'));
});

test("unrenderable diff cannot be approved or silently truncated", () => {
  for (const value of ["x".repeat(512 * 1024 + 1), "-old\n+bad\u202ehidden", ""]) {
    const html = view.renderApprovalMarkup([{id: "diff", allow_always: true, presentation: naturalPresentation({fields: [{label: "Exact diff", value, format: "diff"}]})}]);
    assert.ok(!html.includes('data-approval-decision="once"'));
    assert.ok(!html.includes('data-approval-decision="always"'));
    assert.ok(html.includes('data-approval-decision="reject"'));
  }
});

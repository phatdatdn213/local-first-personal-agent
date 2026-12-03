import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../../src/interfaces/static/js/workspace-vaults.js", import.meta.url));
const { createVaultWorkspace, renderVaultReminders } = await import(`data:text/javascript;base64,${source.toString("base64")}`);

class Node extends EventTarget {
  children = [];
  textContent = "";
  style = {};
  isConnected = true;
  setAttribute() {}
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
}

test("loads only when open, refreshes a changed source and clears on disconnect", async () => {
  const nodes = new Map();
  let tick;
  globalThis.document = Object.assign(new EventTarget(), {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, new Node());
      return nodes.get(id);
    },
    createDocumentFragment: () => new Node(),
    createElement: () => new Node(),
  });
  globalThis.window = {
    setInterval(callback, delay) {
      assert.equal(delay, 60_000);
      tick = callback;
    },
  };
  let open = false;
  let calls = 0;
  let detailCalls = 0;
  let title = "Việc cũ";
  const proposals = [];
  const picker = document.getElementById("workspaceVaultSource");
  const content = document.getElementById("workspaceVaultContent");
  picker.value = "work_knowledge";
  const workspace = createVaultWorkspace({
    active: () => open,
    blocked: () => false,
    onFailure: assert.fail,
    async stageReminder(body) { proposals.push(body); },
    async apiRequest(path) {
      if (path.startsWith("/workspace-vaults?")) {
        detailCalls += 1;
        if (path.includes("source=strategist_lab")) {
          return { body: "## Câu hỏi\n\n1. Câu thứ nhất?\n\n> [!abstract]- Đáp án tham chiếu\n> Đáp án mẫu.\n\n2. Câu thứ hai?\n\n## Lịch\n\nBỏ qua" };
        }
        assert.match(path, /source=rd_lab&note_id=demo/);
        return { body: "# Đầy đủ\n<script>dummy</script>" };
      }
      assert.equal(path, "/workspace-vaults");
      calls += 1;
      return {
        personal_os: { status: "ready", read_at: "2026-12-02T00:00:00Z", groups: {
          "Theo dõi chất lượng bot AI CRM": [{ title: "Chấm chất lượng", status: "Đang làm", date: "2026-12-02", url: "" }],
        } },
        work_knowledge: { status: "ready", read_at: "2026-12-02T00:00:00Z", groups: {
          "Việc đang mở": [{ title, status: "Đang làm", date: "", detail: "", url: "obsidian://open?file=demo", note_id: "demo", note_source: "rd_lab" }],
          "Hạn theo dõi": [{ title, status: "Đang làm", date: "2026-12-04", detail: "",
            url: "obsidian://open?file=demo", reminder_key: "sample-key", reminder_state: "new",
            reminder_timezone: "Asia/Ho_Chi_Minh" }],
        } },
        strategist_lab: { status: "ready", read_at: "2026-12-02T00:00:00Z", groups: {
          "Lộ trình học": [
            { title: "Mục tiêu chung", status: "", date: "", detail: "", url: "" },
            { title: "LU-002", status: "Đang học", date: "", detail: "", url: "", curriculum_stage: "Giai đoạn 1" },
          ],
          "Tài liệu · LU-002": [{ title: "Tự ôn", status: "", date: "", detail: "", url: "obsidian://open?file=review", note_id: "review", learning_kind: "retrieval" }],
        } },
        rd_lab: { status: "invalid_source" },
      };
    },
  });
  workspace.setAvailable(true);
  assert.equal(calls, 0);
  open = true;
  await workspace.refresh();
  assert.match(JSON.stringify(content.children), /Việc cũ/);
  assert.equal(detailCalls, 0);
  const row = content.children[0].children[0].children[1].children[0];
  const expanded = row.children.at(-1);
  expanded.open = true;
  expanded.dispatchEvent(new Event("toggle"));
  await Promise.resolve();
  assert.equal(detailCalls, 1);
  assert.equal(expanded.children.at(-1).textContent, "# Đầy đủ\n<script>dummy</script>");
  const deadline = content.children[0].children[1].children[1].children[0];
  const form = deadline.children.at(-1).children[1];
  form.children[0].children[0].value = "09:00";
  form.dispatchEvent(new Event("submit", { cancelable: true }));
  await Promise.resolve();
  assert.deepEqual(proposals, [{ source: "work_knowledge", key: "sample-key", day: "2026-12-04", time: "09:00" }]);
  assert.match(form.children.at(-1).textContent, /chờ bạn duyệt/);
  title = "Việc mới";
  tick();
  await Promise.resolve();
  assert.equal(calls, 2);
  assert.match(JSON.stringify(content.children), /Việc mới/);
  picker.value = "strategist_lab";
  picker.dispatchEvent(new Event("change"));
  const roadmap = content.children[0].children[0].children[1];
  assert.equal(roadmap.children[0].children[0].textContent, "Mục tiêu chung");
  const stage = roadmap.children[1].children[0];
  assert.equal(stage.children[0].textContent, "Giai đoạn 1");
  assert.equal(stage.children[1].children[0].children[0].textContent, "LU-002");
  const review = content.children[0].children[1].children[1].children[0].children.at(-1);
  assert.equal(review.children[0].textContent, "Tự ôn tại đây");
  review.open = true;
  review.dispatchEvent(new Event("toggle"));
  await Promise.resolve();
  const questions = review.children.at(-1).children[0].children;
  assert.equal(questions.length, 2);
  assert.equal(questions[0].children[0].textContent, "1. Câu thứ nhất?");
  assert.equal(questions[0].children[1].open, undefined);
  assert.equal(questions[0].children[1].children[1].textContent, "Đáp án mẫu.");
  picker.value = "rd_lab";
  picker.dispatchEvent(new Event("change"));
  assert.match(document.getElementById("workspaceVaultStatus").textContent, /định dạng/);
  picker.value = "overview";
  picker.dispatchEvent(new Event("change"));
  const cards = content.children[0].children[0].children;
  assert.equal(cards.length, 4);
  assert.equal(document.getElementById("workspaceVaultStatus").textContent, "3/4 vault đọc được");
  assert.match(JSON.stringify(cards[0].children), /Chấm chất lượng/);
  assert.match(JSON.stringify(cards[3].children), /định dạng/);
  cards[1].children.at(-1).dispatchEvent(new Event("click"));
  assert.equal(picker.value, "work_knowledge");
  assert.equal(calls, 2);
  workspace.setAvailable(false);
  assert.deepEqual(content.children, []);
  renderVaultReminders([{
    title: "Việc mới", status: "active", remind_at: "2026-12-04T09:00:00+07:00",
    description: `Nguồn Obsidian: obsidian://open?file=demo\nworkspace:work_knowledge:${"a".repeat(64)}`,
  }], "Asia/Ho_Chi_Minh");
  assert.equal(document.getElementById("workspaceCalendarReminders").hidden, false);
  assert.equal(document.getElementById("workspaceCalendarReminderList").children[0].children[0].href,
    "obsidian://open?file=demo");
});

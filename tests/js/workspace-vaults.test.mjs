import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const source = await readFile(new URL("../../src/interfaces/static/js/workspace-vaults.js", import.meta.url));
const {
  createVaultWorkspace,
  localWorkspaceHandoffUrl,
  mainDashboardHandoffUrl,
  renderVaultReminders,
} = await import(`data:text/javascript;base64,${source.toString("base64")}`);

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
          "Báo cáo tuần": [{ title: "Tuần 49", status: "Đã duyệt", date: "2026-12-01", url: "" }],
        } },
        work_knowledge: { status: "ready", read_at: "2026-12-02T00:00:00Z", groups: {
          "Đang làm": [{ title, status: "Đang làm", date: "", detail: "", url: "obsidian://open?file=demo", note_id: "demo", note_source: "rd_lab" }],
          "Đang chờ": [{ title: "Brand demo", status: "Đang chờ", date: "", detail: "",
            url: "obsidian://open?file=brand-demo", note_id: "brand-demo" }],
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
  const workSections = content.children[0].children;
  assert.equal(workSections.length, 3);
  for (const section of workSections) {
    assert.equal(section.children[0].children[1].textContent, "Mở rộng");
    assert.equal(section.children[1].hidden, true);
  }
  workSections[0].children[0].children[1].dispatchEvent(new Event("click"));
  const row = workSections[0].children[1].children[0].children[0];
  const expanded = row.children.at(-1);
  expanded.open = true;
  expanded.dispatchEvent(new Event("toggle"));
  await Promise.resolve();
  assert.equal(detailCalls, 1);
  assert.equal(expanded.children.at(-1).textContent, "# Đầy đủ\n<script>dummy</script>");
  workSections[2].children[0].children[1].dispatchEvent(new Event("click"));
  const deadline = workSections[2].children[1].children[0].children[0];
  const form = deadline.children.at(-1).children[1];
  form.children[0].children[0].value = "09:00";
  form.dispatchEvent(new Event("submit", { cancelable: true }));
  await Promise.resolve();
  assert.deepEqual(proposals, [{ source: "work_knowledge", key: "sample-key", day: "2026-12-04", time: "09:00" }]);
  assert.match(form.children.at(-1).textContent, /chờ bạn duyệt/);
  const waitingToggle = workSections[1].children[0].children[1];
  waitingToggle.dispatchEvent(new Event("click"));
  assert.equal(waitingToggle.textContent, "Thu nhỏ");
  assert.equal(workSections[1].children[1].hidden, false);
  waitingToggle.dispatchEvent(new Event("click"));
  assert.equal(waitingToggle.textContent, "Mở rộng");
  assert.equal(workSections[1].children[1].hidden, true);
  title = "Việc mới";
  tick();
  await Promise.resolve();
  assert.equal(calls, 2);
  assert.match(JSON.stringify(content.children), /Việc mới/);
  picker.value = "strategist_lab";
  picker.dispatchEvent(new Event("change"));
  const strategistSections = content.children[0].children;
  assert.equal(strategistSections[0].children[1].hidden, true);
  assert.equal(strategistSections[1].children[1].hidden, true);
  strategistSections[0].children[0].children[1].dispatchEvent(new Event("click"));
  const roadmap = strategistSections[0].children[1].children[0];
  assert.equal(roadmap.children[0].children[0].textContent, "Mục tiêu chung");
  const stage = roadmap.children[1].children[0];
  assert.equal(stage.children[0].textContent, "Giai đoạn 1");
  assert.equal(stage.children[1].children[0].children[0].textContent, "LU-002");
  strategistSections[1].children[0].children[1].dispatchEvent(new Event("click"));
  const review = strategistSections[1].children[1].children[0].children[0].children.at(-1);
  assert.equal(review.children[0].textContent, "Tự ôn tại đây");
  review.open = true;
  review.dispatchEvent(new Event("toggle"));
  await Promise.resolve();
  const questions = review.children.at(-1).children[0].children;
  assert.equal(questions.length, 2);
  assert.equal(questions[0].children[0].textContent, "1. Câu thứ nhất?");
  assert.equal(questions[0].children[1].open, undefined);
  assert.equal(questions[0].children[1].children[1].textContent, "Đáp án mẫu.");
  picker.value = "personal_os";
  picker.dispatchEvent(new Event("change"));
  const personalSections = content.children[0].children;
  assert.equal(personalSections.length, 2);
  assert.equal(personalSections[0].children[0].children[0].textContent, "Theo dõi chất lượng bot AI CRM");
  assert.equal(personalSections[1].children[0].children[0].textContent, "Báo cáo tuần");
  assert.equal(personalSections[0].children[1].hidden, true);
  assert.equal(personalSections[1].children[1].hidden, true);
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

test("offers the 8766 handoff only from the loopback 8000 dashboard", () => {
  assert.equal(localWorkspaceHandoffUrl({
    profile: "tailnet_work_write",
    locationRef: { protocol: "http:", hostname: "127.0.0.1", port: "8000" },
  }), "http://127.0.0.1:8766/dashboard#workspace-vaults");
  assert.equal(localWorkspaceHandoffUrl({
    profile: "tailnet_work_write",
    locationRef: { protocol: "http:", hostname: "localhost", port: "8000" },
  }), "http://127.0.0.1:8766/dashboard#workspace-vaults");
  for (const locationRef of [
    { protocol: "https:", hostname: "assistant.example.ts.net", port: "" },
    { protocol: "http:", hostname: "127.0.0.1", port: "8766" },
    { protocol: "https:", hostname: "127.0.0.1", port: "8000" },
  ]) {
    assert.equal(localWorkspaceHandoffUrl({ profile: "tailnet_work_write", locationRef }), "");
  }
  assert.equal(localWorkspaceHandoffUrl({
    profile: "local_full",
    locationRef: { protocol: "http:", hostname: "127.0.0.1", port: "8000" },
  }), "");
});

test("local handoff redirects without reading the workspace from port 8000", () => {
  const nodes = new Map();
  globalThis.document = Object.assign(new EventTarget(), {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, new Node());
      return nodes.get(id);
    },
    createDocumentFragment: () => new Node(),
    createElement: () => new Node(),
  });
  let redirected = "";
  globalThis.window = {
    location: { assign(value) { redirected = value; } },
    setInterval() {},
  };
  let calls = 0;
  const workspace = createVaultWorkspace({
    active: () => false,
    blocked: () => false,
    onFailure: assert.fail,
    async apiRequest() { calls += 1; },
  });
  workspace.setAccess({
    localHandoffUrl: "http://127.0.0.1:8766/dashboard#workspace-vaults",
  });
  const nav = document.getElementById("workspace-vaults-nav");
  assert.equal(nav.hidden, false);
  nav.dispatchEvent(new Event("click", { cancelable: true }));
  assert.equal(redirected, "http://127.0.0.1:8766/dashboard#workspace-vaults");
  assert.equal(calls, 0);
});

test("offers the main dashboard handoff only from the loopback 8766 runtime", () => {
  assert.equal(mainDashboardHandoffUrl({
    profile: "local_full",
    locationRef: { protocol: "http:", hostname: "127.0.0.1", port: "8766" },
  }), "http://127.0.0.1:8000/dashboard");
  for (const locationRef of [
    { protocol: "https:", hostname: "assistant.example.ts.net", port: "" },
    { protocol: "http:", hostname: "127.0.0.1", port: "8000" },
  ]) {
    assert.equal(mainDashboardHandoffUrl({ profile: "local_full", locationRef }), "");
  }
  assert.equal(mainDashboardHandoffUrl({
    profile: "tailnet_work_write",
    locationRef: { protocol: "http:", hostname: "127.0.0.1", port: "8766" },
  }), "");
});

test("8766 keeps workspace local and sends every other navigation panel to 8000", () => {
  const nodes = new Map();
  const today = Object.assign(new Node(), { dataset: { panel: "today" } });
  const workspaceNav = Object.assign(new Node(), { dataset: { panel: "workspace-vaults" } });
  const journeyNav = new Node();
  nodes.set("workspace-vaults-nav", workspaceNav);
  nodes.set("life-journey-nav", journeyNav);
  globalThis.document = Object.assign(new EventTarget(), {
    getElementById(id) {
      if (!nodes.has(id)) nodes.set(id, new Node());
      return nodes.get(id);
    },
    querySelectorAll: () => [today, workspaceNav],
    createDocumentFragment: () => new Node(),
    createElement: () => new Node(),
  });
  const redirects = [];
  globalThis.window = {
    location: { assign(value) { redirects.push(value); } },
    setInterval() {},
  };
  const workspace = createVaultWorkspace({
    active: () => false,
    blocked: () => false,
    onFailure: assert.fail,
    async apiRequest() {},
  });
  workspace.setAccess({
    direct: true,
    mainDashboardHandoffUrl: "http://127.0.0.1:8000/dashboard",
  });
  assert.equal(
    journeyNav.href,
    "http://127.0.0.1:8000/static/life-journey/index.html",
  );
  today.dispatchEvent(new Event("click", { cancelable: true }));
  assert.deepEqual(redirects, ["http://127.0.0.1:8000/dashboard#today"]);
  workspaceNav.dispatchEvent(new Event("click", { cancelable: true }));
  assert.equal(redirects.length, 1);
  workspace.setAccess({ direct: true });
  assert.equal(journeyNav.href, "/static/life-journey/index.html");
});

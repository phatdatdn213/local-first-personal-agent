const messages = Object.freeze({
  not_configured: "Vault này chưa được cấu hình.",
  unavailable: "Không đọc được nguồn vault. Kiểm tra đường dẫn, quyền đọc và các ghi chú nguồn.",
  invalid_source: "Dữ liệu nguồn thiếu mục bắt buộc hoặc định dạng đã thay đổi.",
});

const overviewSources = [
  ["personal_os", "Personal OS", "Kết quả gần đây", ["Theo dõi chất lượng bot AI CRM", "Báo cáo tuần", "Báo cáo kiểm thử"]],
  ["work_knowledge", "Work Knowledge v2", "Hạn theo dõi", ["Hạn theo dõi", "Đang làm", "Đang chờ"]],
  ["strategist_lab", "STRATEGIST_LAB", "Bài đang học", ["Đang học"]],
  ["rd_lab", "RD_LAB", "Đề tài cập nhật gần nhất", ["Đề tài nghiên cứu"]],
];

export function renderVaultReminders(todos, timezone) {
  const panel = document.getElementById("workspaceCalendarReminders");
  const list = document.getElementById("workspaceCalendarReminderList");
  const rows = [];
  for (const todo of todos ?? []) {
    if (todo.status !== "active" || !todo.remind_at) continue;
    const link = /^Nguồn Obsidian: (obsidian:\/\/open\?[^\s]+)\nworkspace:(?:work_knowledge|strategist_lab):[0-9a-f]{64}$/.exec(todo.description ?? "");
    if (link) rows.push({ todo, url: link[1] });
  }
  rows.sort((a, b) => Date.parse(a.todo.remind_at) - Date.parse(b.todo.remind_at));
  panel.hidden = !rows.length;
  list.replaceChildren(...rows.map(({ todo, url }) => {
    const item = document.createElement("li");
    const link = document.createElement("a");
    link.href = url;
    link.textContent = todo.title;
    const date = new Date(todo.remind_at).toLocaleString("vi-VN", { timeZone: timezone });
    item.append(link, ` · ${date}`);
    return item;
  }));
}

export function createVaultWorkspace({ apiRequest, active, blocked, onFailure, stageReminder }) {
  const nav = document.getElementById("workspace-vaults-nav");
  const journeyNav = document.getElementById("life-journey-nav");
  const picker = document.getElementById("workspaceVaultSource");
  const trigger = document.getElementById("workspaceVaultRefresh");
  const status = document.getElementById("workspaceVaultStatus");
  const content = document.getElementById("workspaceVaultContent");
  let available = false;
  let handoffUrl = "";
  let mainHandoffUrl = "";
  let revision = 0;
  let pending = false;
  let snapshot = null;
  let renderedGroups = null;

  function append(parent, tag, value, className = "") {
    const child = document.createElement(tag);
    child.textContent = value;
    child.className = className;
    parent.append(child);
    return child;
  }

  function renderReviewQuestions(body, text) {
    const content = text.match(/^## Câu hỏi[ \t]*\r?\n([\s\S]*?)(?=^## |(?![\s\S]))/m)?.[1] || "";
    const questions = [...content.matchAll(/^(\d+\. .+)[\r\n]([^]*?)(?=^\d+\. |(?![\s\S]))/gm)].slice(0, 30);
    if (!questions.length) return false;
    const list = append(body, "div", "");
    for (const [, question, rest] of questions) {
      const card = append(list, "section", "");
      append(card, "p", question.trim());
      const answer = rest.match(/^> \[!abstract\]- Đáp án tham chiếu[ \t]*\r?\n((?:^>[^\r\n]*(?:\r?\n|$))*)/m)?.[1];
      if (answer?.trim()) {
        const reveal = append(card, "details", "");
        append(reveal, "summary", "Xem đáp án tham chiếu");
        append(reveal, "p", answer.replace(/^> ?/gm, "").trim());
      }
    }
    return true;
  }

  function addNoteReader(item, source, noteId, kind) {
    const disclosure = append(item, "details", "");
    append(disclosure, "summary", kind === "retrieval" ? "Tự ôn tại đây" : "Đọc tại đây");
    const message = append(disclosure, "p", "", "meta");
    message.setAttribute("role", "status");
    const body = append(disclosure, "div", "");
    body.style.whiteSpace = "pre-wrap";
    body.style.overflowWrap = "anywhere";
    let request = 0;
    disclosure.addEventListener("toggle", async () => {
      const token = ++request;
      const started = revision;
      body.textContent = "";
      message.textContent = "";
      if (!disclosure.open || !available) return;
      message.textContent = "Đang đọc ghi chú…";
      const query = new URLSearchParams({ source, note_id: noteId });
      try {
        const note = await apiRequest(`/workspace-vaults?${query}`);
        if (started !== revision || token !== request || !disclosure.open || !disclosure.isConnected) return;
        if (kind === "retrieval") {
          message.textContent = renderReviewQuestions(body, note.body)
            ? "" : "Chưa nhận dạng được câu hỏi. Mở ghi chú gốc để ôn.";
        } else {
          message.textContent = note.body ? "" : "Ghi chú chưa có nội dung.";
          body.textContent = note.body;
        }
      } catch (error) {
        if (started !== revision || token !== request || !disclosure.isConnected) return;
        onFailure(error);
        message.textContent = "Chưa đọc được ghi chú. Bạn có thể mở ghi chú gốc trong Obsidian.";
      }
    });
  }

  function addReminder(item, source, row) {
    if (!row.reminder_state || !stageReminder) return;
    if (row.reminder_state === "closed") {
      append(item, "p", "Công việc nhắc đã đóng.", "meta");
      return;
    }
    if (row.remind_at) {
      const when = new Date(row.remind_at).toLocaleString("vi-VN", { timeZone: row.reminder_timezone });
      append(item, "p", `Lịch nhắc hiện tại · ${when}`, "meta");
    }
    const details = append(item, "details", "");
    const label = row.reminder_state === "new" ? "Tạo nhắc việc" : "Dời lịch nhắc";
    append(details, "summary", label);
    const form = append(details, "form", "", "workflow-form");
    const timeLabel = append(form, "label", `Giờ nhắc ngày ${row.date} (${row.reminder_timezone})`);
    const input = append(timeLabel, "input", "");
    input.type = "time";
    input.required = true;
    const button = append(form, "button", "Xem đề xuất", "button button-secondary");
    button.type = "submit";
    const message = append(form, "p", "", "meta");
    message.setAttribute("role", "status");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (button.disabled || !input.value) return;
      button.disabled = true;
      try {
        await stageReminder({ source, key: row.reminder_key, day: row.date, time: input.value }, button, message);
        message.textContent = "Đề xuất đang chờ bạn duyệt ở mục Cần quyết định.";
      } catch (error) {
        onFailure(error);
        message.textContent = error.message || "Chưa chuẩn bị được lời nhắc.";
      } finally {
        button.disabled = false;
      }
    });
  }

  function renderOverview() {
    const cards = overviewSources.map(([key, title, label, groups]) => {
      const source = snapshot[key];
      const selectedGroup = groups.find(group => source?.groups?.[group]?.length) || "";
      const rows = source?.groups?.[selectedGroup] || [];
      const row = key === "rd_lab"
        ? rows.reduce((latest, item) => item.date > latest.date ? item : latest, rows[0] || {})
        : rows[0];
      return {
        key, title, label, row, selectedGroup, status: source?.status,
        progress: key === "strategist_lab" ? source?.groups?.["Lộ trình học"]?.[0]?.status : "",
        usingDeadline: key === "work_knowledge" && Boolean(source?.groups?.["Hạn theo dõi"]?.length),
      };
    });
    status.textContent = `${cards.filter(card => card.status === "ready").length}/4 vault đọc được`;
    const signature = JSON.stringify(["overview", cards]);
    if (signature === renderedGroups) return;
    renderedGroups = signature;
    const fragment = document.createDocumentFragment();
    const grid = append(fragment, "div", "", "workspace-overview-grid");
    for (const card of cards) {
      const section = append(grid, "section", "", "card");
      append(section, "h3", card.title);
      if (card.status !== "ready") {
        append(section, "p", messages[card.status] || "Chưa có dữ liệu nguồn.", "meta");
        continue;
      }
      if (card.progress) append(section, "p", card.progress, "meta");
      if (card.row?.title) {
        const caption = card.key === "work_knowledge" && !card.usingDeadline
          ? card.selectedGroup
          : card.label;
        append(section, "p", caption, "meta");
        append(section, "p", card.row.title);
        const meta = [card.row.status, card.row.date].filter(Boolean).join(" · ");
        if (meta) append(section, "p", meta, "meta");
      } else {
        append(section, "p", "Chưa có mục để hiển thị.", "meta");
      }
      const openSource = append(section, "button", `Xem ${card.title}`, "button button-secondary");
      openSource.type = "button";
      openSource.addEventListener("click", () => {
        picker.value = card.key;
        render();
        picker.focus?.();
      });
    }
    content.replaceChildren(fragment);
  }

  function render() {
    if (picker.value === "overview" && snapshot) {
      renderOverview();
      return;
    }
    const source = snapshot?.[picker.value];
    status.textContent = messages[source?.status] || "";
    if (source?.status !== "ready") {
      renderedGroups = null;
      content.replaceChildren();
      return;
    }
    status.textContent = `Đã đọc lúc ${new Date(source.read_at).toLocaleTimeString("vi-VN")}`;
    const groups = JSON.stringify([picker.value, source.groups]);
    if (groups === renderedGroups) return;
    renderedGroups = groups;
    const fragment = document.createDocumentFragment();
    for (const [title, rows] of Object.entries(source.groups)) {
      const section = append(fragment, "section", "", "card");
      const heading = append(section, "div", "", "workspace-group-heading");
      append(heading, "h3", title);
      const groupBody = append(section, "div", "", "workspace-group-body");
      groupBody.hidden = true;
      const toggle = append(heading, "button", "Mở rộng", "button button-secondary");
      toggle.type = "button";
      toggle.setAttribute("aria-expanded", "false");
      toggle.addEventListener("click", () => {
        groupBody.hidden = !groupBody.hidden;
        toggle.textContent = groupBody.hidden ? "Mở rộng" : "Thu nhỏ";
        toggle.setAttribute("aria-expanded", String(!groupBody.hidden));
      });
      if (!rows.length) append(groupBody, "p", "Chưa có mục nào trong nguồn.", "meta");
      const list = append(groupBody, "ul", "");
      const stageLists = new Map();
      for (const row of rows) {
        let target = list;
        if (row.curriculum_stage) {
          if (!stageLists.has(row.curriculum_stage)) {
            const stage = append(append(list, "li", ""), "details", "");
            append(stage, "summary", row.curriculum_stage);
            stageLists.set(row.curriculum_stage, append(stage, "ol", ""));
          }
          target = stageLists.get(row.curriculum_stage);
        }
        const item = append(target, "li", "");
        const label = append(item, "strong", row.title);
        if (row.url.startsWith("obsidian://open?")) {
          const link = append(label, "a", " · Mở trong Obsidian");
          link.href = row.url;
        }
        const date = row.date || (title === "Việc đang mở" ? "Chưa chốt hạn" : "");
        const meta = [row.status, date].filter(Boolean).join(" · ");
        if (meta) append(item, "p", meta, "meta");
        if (row.detail) append(item, "p", row.detail);
        if (row.curriculum_stage && !row.note_id) append(item, "p", "Chưa có ghi chú riêng.", "meta");
        if (row.note_id) addNoteReader(item, row.note_source || picker.value, row.note_id, row.learning_kind);
        if (title === "Hạn theo dõi" || title === "Lịch ôn") addReminder(item, picker.value, row);
      }
    }
    content.replaceChildren(fragment);
  }

  async function refresh({ manual = false } = {}) {
    if (!available || !active() || pending || (!manual && (document.hidden || blocked()))) return;
    const started = revision;
    pending = true;
    trigger.disabled = true;
    status.textContent = "Đang đọc vault…";
    try {
      const data = await apiRequest("/workspace-vaults");
      if (started !== revision) return;
      snapshot = data;
      render();
    } catch (error) {
      if (started !== revision) return;
      onFailure(error);
      if (started === revision) status.textContent = "Chưa cập nhật được dữ liệu vault.";
    } finally {
      pending = false;
      trigger.disabled = false;
      if (started !== revision && available) void refresh();
    }
  }

  picker.addEventListener("change", render);
  trigger.addEventListener("click", () => void refresh({ manual: true }));
  nav.addEventListener("click", (event) => {
    if (!handoffUrl) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    window.location.assign(handoffUrl);
  }, true);
  for (const button of document.querySelectorAll?.("button[data-panel]") || []) {
    button.addEventListener("click", (event) => {
      const panel = button.dataset.panel;
      if (!mainHandoffUrl || panel === "workspace-vaults") return;
      event.preventDefault();
      event.stopImmediatePropagation();
      window.location.assign(`${mainHandoffUrl}#${panel}`);
    }, true);
  }
  document.addEventListener("visibilitychange", () => void refresh());
  window.setInterval(() => void refresh(), 60_000);
  return {
    refresh,
    setAccess({ direct = false, localHandoffUrl = "", mainDashboardHandoffUrl = "" } = {}) {
      const nextHandoff = direct ? "" : localHandoffUrl;
      if (
        direct === available &&
        nextHandoff === handoffUrl &&
        mainDashboardHandoffUrl === mainHandoffUrl
      ) return;
      available = direct;
      handoffUrl = nextHandoff;
      mainHandoffUrl = mainDashboardHandoffUrl;
      journeyNav.href = mainHandoffUrl
        ? new URL("/static/life-journey/index.html", mainHandoffUrl).href
        : "/static/life-journey/index.html";
      nav.hidden = !available && !handoffUrl;
      revision += 1;
      snapshot = null;
      render();
      if (available) void refresh();
    },
    setAvailable(value) {
      this.setAccess({ direct: value });
    },
  };
}

export function localWorkspaceHandoffUrl({ profile, locationRef = globalThis.location } = {}) {
  if (profile !== "tailnet_work_write") return "";
  if (!locationRef || locationRef.protocol !== "http:" || locationRef.port !== "8000") return "";
  if (!new Set(["127.0.0.1", "localhost"]).has(locationRef.hostname)) return "";
  return "http://127.0.0.1:8766/dashboard#workspace-vaults";
}

export function mainDashboardHandoffUrl({ profile, locationRef = globalThis.location } = {}) {
  if (profile !== "local_full") return "";
  if (!locationRef || locationRef.protocol !== "http:" || locationRef.port !== "8766") return "";
  if (!new Set(["127.0.0.1", "localhost"]).has(locationRef.hostname)) return "";
  return "http://127.0.0.1:8000/dashboard";
}

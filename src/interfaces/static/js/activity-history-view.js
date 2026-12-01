import { element } from "./ui.js";

const MISSING_LABELS = Object.freeze({
  period_starts_before_backend_history:
    "Một phần chu kỳ nằm trước mốc lưu lịch sử hoạt động.",
  legacy_completed_todos_missing_completed_at:
    "Có việc cũ thiếu thời điểm hoàn thành nên không được gán vào ngày.",
  daily_target_not_recorded:
    "Có ngày chưa lưu mục tiêu tập trung; ngày đó không bị coi là không đạt.",
  bounded_data_truncated:
    "Dữ liệu vượt giới hạn đọc; báo cáo này chưa bao phủ toàn bộ chu kỳ.",
  legacy_browser_focus_history_not_imported:
    "Lịch sử tập trung cũ không được tự nhập vào dữ liệu đã lưu.",
  project_progress_is_current_snapshot:
    "Tiến độ Mục tiêu là trạng thái hiện tại, không phải lịch sử tại cuối chu kỳ.",
});

function text(tag, value, className = "") {
  const node = document.createElement(tag);
  node.textContent = String(value ?? "");
  if (className) node.className = className;
  return node;
}

function dateTime(value) {
  if (typeof value !== "string" || !value) return "Không xác định";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? "Không xác định"
    : parsed.toLocaleString("vi-VN");
}

export function setActivityPermissions({ readEnabled, writeEnabled }) {
  for (const id of [
    "saveActivityFocusButton",
    "activityProjectSelect",
    "activityReflection",
    "dailyTargetDate",
    "dailyTargetSessions",
    "saveDailyTargetButton",
    "clearDailyTargetButton",
  ]) {
    element(id).disabled = !writeEnabled;
  }
  for (const id of [
    "activityReviewPeriod",
    "activityReviewAnchor",
    "refreshActivityReviewButton",
  ]) {
    element(id).disabled = !readEnabled;
  }
  element("activityFocusWriteSection").hidden = !writeEnabled;
  element("activityTargetWriteSection").hidden = !writeEnabled;
  element("activityWriteCapabilityNotice").hidden = writeEnabled;
}

export function renderActivityCoverage(schema) {
  element("activityCoverage").textContent = schema?.ready
    ? `Báo cáo chỉ tính dữ liệu được lưu trên máy từ ${dateTime(schema.history_started_at)}. ` +
      "Lịch sử tập trung cũ trong trình duyệt không được tự nhập."
    : "Lịch sử hoạt động chưa sẵn sàng; báo cáo chưa đủ dữ liệu nền.";
}

export function renderActivityFocusDraft(draft) {
  const container = element("activityFocusDraft");
  container.hidden = draft === null;
  if (draft === null) return;
  const target = draft.todoTitle
    ? `${draft.todoTitle} (#${draft.todoId})`
    : "Tập trung tự do";
  const status = draft.endStatus === "abandoned" ? "bỏ dở" : "hoàn thành";
  element("activityFocusSummary").textContent =
    `${target} · ${Math.round(draft.durationSeconds / 60)} phút · ${status} · ` +
    dateTime(new Date(draft.completedAt).toISOString());
}

export function renderActivityProjects(items) {
  const select = element("activityProjectSelect");
  const empty = text("option", "Không gắn mục tiêu");
  empty.value = "";
  select.replaceChildren(empty);
  for (const project of Array.isArray(items) ? items : []) {
    if (!Number.isInteger(project?.id) || project.status === "archived") continue;
    const option = text("option", `${project.title} (#${project.id})`);
    option.value = String(project.id);
    select.appendChild(option);
  }
}

function metric(label, value) {
  const card = text("div", "", "activity-metric");
  card.append(text("strong", value), text("span", label, "meta"));
  return card;
}

function renderTodoList(container, title, items) {
  const section = text("section", "", "activity-review-list");
  section.appendChild(text("h4", title));
  if (!Array.isArray(items) || !items.length) {
    section.appendChild(text("p", "Không có.", "meta"));
  } else {
    const list = document.createElement("ul");
    for (const item of items) {
      list.appendChild(text("li", `${item.title} (#${item.id})`));
    }
    section.appendChild(list);
  }
  container.appendChild(section);
}

export function renderActivityReview(report) {
  element("activityReviewRange").textContent =
    `${report.start_date} → ${report.end_date} · ${report.timezone}`;
  const summary = element("activityReviewSummary");
  summary.replaceChildren(
    metric("Việc hoàn thành", report.todos.completed_count),
    metric("Việc quá hạn", report.todos.overdue_count),
    metric("Việc trì hoãn", report.todos.deferred_count),
    metric("Phiên tập trung hoàn thành", report.focus.completed_sessions),
    metric("Phiên tập trung bỏ dở", report.focus.abandoned_sessions),
    metric("Phút tập trung", Math.round(report.focus.total_seconds / 60)),
  );

  const details = element("activityReviewDetails");
  details.replaceChildren();
  renderTodoList(details, "Việc hoàn thành", report.todos.completed);
  renderTodoList(details, "Việc quá hạn", report.todos.overdue);
  renderTodoList(details, "Việc trì hoãn", report.todos.deferred);

  const focuses = text("section", "", "activity-review-list");
  focuses.appendChild(text("h4", "Phiên tập trung"));
  if (!report.focus.sessions.length) {
    focuses.appendChild(text("p", "Không có.", "meta"));
  } else {
    const list = document.createElement("ul");
    for (const session of report.focus.sessions) {
      const target = session.todo_title || session.project_title || "Tập trung tự do";
      const status = session.end_status === "completed" ? "hoàn thành" : "bỏ dở";
      const reflection = session.reflection ? ` · ${session.reflection}` : "";
      list.appendChild(
        text(
          "li",
          `${session.local_date}: ${target} · ${Math.round(session.duration_seconds / 60)} ` +
            `phút · ${status}${reflection}`,
        ),
      );
    }
    focuses.appendChild(list);
  }
  details.appendChild(focuses);

  const goals = text("section", "", "activity-review-list");
  goals.appendChild(text("h4", "Ngày đạt / chưa đạt mục tiêu"));
  const goalList = document.createElement("ul");
  for (const day of report.daily_goals) {
    const status = {
      met: "Đạt",
      missed: "Chưa đạt",
      not_recorded: "Chưa ghi mục tiêu",
    }[day.status];
    goalList.appendChild(
      text(
        "li",
        `${day.local_date}: ${status} · ${day.completed_sessions}/` +
          `${day.target_sessions ?? "—"} phiên`,
      ),
    );
  }
  goals.appendChild(goalList);
  details.appendChild(goals);

  const projects = text("section", "", "activity-review-list");
  projects.appendChild(text("h4", "Mục tiêu và cột mốc — trạng thái hiện tại"));
  if (!report.projects.length) {
    projects.appendChild(text("p", "Chưa có mục tiêu.", "meta"));
  } else {
    const list = document.createElement("ul");
    for (const project of report.projects) {
      list.appendChild(
        text(
          "li",
          `${project.title}: việc ${project.todo_completed}/${project.todo_total} · ` +
            `cột mốc ${project.milestone_completed}/${project.milestone_total}`,
        ),
      );
    }
    projects.appendChild(list);
  }
  details.appendChild(projects);

  const missing = element("activityMissingData");
  missing.replaceChildren();
  for (const code of report.missing_data) {
    missing.appendChild(text("li", MISSING_LABELS[code] || "Có dữ liệu chưa được ghi nhận."));
  }
}

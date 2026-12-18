import { element, formatLocalTime } from "./ui.js";

const STATUS_LABELS = Object.freeze({
  active: "Đang thực hiện",
  paused: "Tạm dừng",
  completed: "Hoàn thành",
  archived: "Lưu trữ",
});

const TRANSITIONS = Object.freeze({
  active: Object.freeze(["paused", "completed", "archived"]),
  paused: Object.freeze(["active", "completed", "archived"]),
  completed: Object.freeze(["archived"]),
  archived: Object.freeze([]),
});

function clear(node) {
  node.replaceChildren();
}

function textNode(tag, text, className = "") {
  const node = document.createElement(tag);
  node.textContent = String(text ?? "");
  if (className) node.className = className;
  return node;
}

function optionalDate(value) {
  if (typeof value !== "string" || !value) return "Không đặt";
  return formatLocalTime(value);
}

function dateInputValue(value) {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}/u.test(value)
    ? value.slice(0, 10)
    : "";
}

export function allowedProjectTransitions(status) {
  return [...(TRANSITIONS[status] || [])];
}

export function projectProgressText(progress = {}) {
  const todoCompleted = Number(progress.todo_completed) || 0;
  const todoTotal = Number(progress.todo_total) || 0;
  const milestoneCompleted = Number(progress.milestone_completed) || 0;
  const milestoneTotal = Number(progress.milestone_total) || 0;
  return {
    milestones: `${milestoneCompleted}/${milestoneTotal} cột mốc hoàn thành`,
    todos: `${todoCompleted}/${todoTotal} việc hoàn thành`,
  };
}

function renderGuidedProjectEmpty(container, onCreate) {
  const empty = document.createElement("section");
  empty.className = "empty guided-empty-state";
  empty.dataset.guidedEmptyState = "projects";
  empty.append(
    textNode(
      "strong",
      "Bạn chưa có mục tiêu đang thực hiện.",
      "guided-empty-title",
    ),
    textNode(
      "p",
      "Tạo mục tiêu để nhóm công việc và theo dõi các cột mốc quan trọng.",
    ),
  );
  const action = document.createElement("button");
  action.type = "button";
  action.className = "button";
  action.textContent = "Tạo mục tiêu đầu tiên";
  action.addEventListener("click", onCreate);
  empty.append(action);
  container.append(empty);
}

export function hideProjectEmptyState() {
  const empty = element("projectsList").querySelector?.(
    '[data-guided-empty-state="projects"]',
  );
  if (empty) empty.hidden = true;
}

export function renderProjectPage(
  page,
  selectedProjectId,
  onSelect,
  { guidedEmpty = true, onCreate = () => {} } = {},
) {
  const container = element("projectsList");
  clear(container);
  const items = Array.isArray(page?.items) ? page.items : [];
  if (!items.length) {
    if (guidedEmpty) {
      renderGuidedProjectEmpty(container, onCreate);
    } else {
      container.append(
        textNode("p", "Chưa có mục tiêu trong bộ lọc này.", "meta"),
      );
    }
  }
  for (const project of items) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "project-list-button";
    button.dataset.projectId = String(project.id);
    button.setAttribute("aria-current", String(project.id === selectedProjectId));
    button.append(textNode("strong", project.title));
    button.append(textNode("span", project.goal, "meta"));
    const progress = projectProgressText(project.progress);
    button.append(
      textNode(
        "span",
        `${STATUS_LABELS[project.status] || project.status} · ${progress.todos} · ${progress.milestones}`,
        "meta",
      ),
    );
    button.addEventListener("click", () => onSelect(project.id));
    container.append(button);
  }

  const offset = Number(page?.offset) || 0;
  const limit = Number(page?.limit) || 25;
  const start = items.length ? offset + 1 : 0;
  element("projectsPageStatus").textContent = `Mục ${start}–${offset + items.length}`;
  element("projectsPreviousButton").disabled = offset === 0;
  element("projectsNextButton").disabled = page?.has_more !== true;
  return { hasMore: page?.has_more === true, limit, offset };
}

function renderProgress(progress) {
  const container = element("projectProgress");
  clear(container);
  const heading = textNode("strong", "Tiến độ");
  const grid = document.createElement("div");
  grid.className = "project-progress-grid";
  const labels = projectProgressText(progress);
  grid.append(textNode("span", labels.todos), textNode("span", labels.milestones));
  container.append(heading, grid);
}

function renderStatusActions(project, allowMutations) {
  const container = element("projectStatusActions");
  clear(container);
  for (const target of allowMutations ? allowedProjectTransitions(project.status) : []) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = target === "archived" ? "button button-secondary" : "button";
    button.dataset.projectStatus = target;
    button.textContent = `Chuyển sang ${STATUS_LABELS[target] || target}`;
    container.append(button);
  }
}

function renderMilestones(project, allowMutations) {
  const container = element("projectMilestoneList");
  clear(container);
  const milestones = Array.isArray(project.milestones) ? project.milestones : [];
  if (!milestones.length) {
    container.append(textNode("p", "Chưa có cột mốc.", "meta"));
  }
  for (const milestone of milestones) {
    const row = document.createElement("div");
    row.className = "project-milestone-item";
    const copy = document.createElement("div");
    copy.append(textNode("strong", `${milestone.sequence}. ${milestone.title}`));
    copy.append(
      textNode(
        "p",
        `${milestone.status === "pending" ? "Chưa hoàn thành" : STATUS_LABELS[milestone.status] || milestone.status} · ` +
          `${milestone.todo_completed}/${milestone.todo_total} việc · ` +
          `Hạn: ${optionalDate(milestone.due_at)}`,
        "meta",
      ),
    );
    row.append(copy);
    if (allowMutations && ["active", "paused"].includes(project.status)) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "button button-secondary";
      button.dataset.milestoneId = String(milestone.id);
      button.dataset.milestoneStatus =
        milestone.status === "completed" ? "pending" : "completed";
      button.textContent =
        milestone.status === "completed" ? "Mở lại cột mốc" : "Hoàn thành cột mốc";
      row.append(button);
    }
    container.append(row);
  }
}

function renderProjectTodos(project) {
  const container = element("projectTodoList");
  clear(container);
  const todos = Array.isArray(project.todos) ? project.todos : [];
  if (!todos.length) {
    container.append(textNode("p", "Chưa liên kết việc.", "meta"));
  }
  for (const todo of todos) {
    const row = document.createElement("div");
    row.className = "project-todo-item";
    row.append(
      textNode("strong", `${todo.completed ? "✓" : "○"} #${todo.id} ${todo.title}`),
      textNode("span", todo.milestone_title || "Không gắn cột mốc", "meta"),
    );
    container.append(row);
  }
}

function renderMilestoneOptions(project) {
  const select = element("projectMilestoneSelect");
  clear(select);
  const none = document.createElement("option");
  none.value = "";
  none.textContent = "Không gắn cột mốc";
  select.append(none);
  for (const milestone of project.milestones || []) {
    const option = document.createElement("option");
    option.value = String(milestone.id);
    option.textContent = `${milestone.sequence}. ${milestone.title}`;
    select.append(option);
  }
}

function renderVaultReports(reports = []) {
  element("projectVaultReports").hidden = reports.length === 0;
  const list = element("projectVaultReportList");
  clear(list);
  for (const report of reports) {
    const details = document.createElement("details");
    const summary = document.createElement("summary");
    summary.textContent = [report.group, report.day, report.title].filter(Boolean).join(" · ");
    const body = document.createElement("pre");
    body.className = "note-content";
    body.textContent = report.content || "Báo cáo chưa có mục kết quả.";
    details.append(summary, body);
    list.append(details);
  }
}

export function renderProjectDetail(project, { allowMutations = true } = {}) {
  const container = element("projectDetail");
  container.hidden = false;
  element("projectDetailStatus").textContent = STATUS_LABELS[project.status] || project.status;
  element("projectDetailTitle").textContent = project.title;
  element("projectDetailGoal").textContent = project.goal;
  element("projectDetailDescription").textContent = project.description || "";
  element("projectDetailDates").textContent = project.due_at ? `Hạn: ${optionalDate(project.due_at)}` : "";
  element("updateProjectTitle").value = project.title;
  element("updateProjectGoal").value = project.goal;
  element("updateProjectDescription").value = project.description || "";
  element("updateProjectDue").value = dateInputValue(project.due_at);
  element("projectDataClass").value = project.data_class || "local_only";
  const mutable = ["active", "paused"].includes(project.status);
  element("updateProjectForm").hidden = !mutable || !allowMutations;
  element("changeProjectDataClassForm").hidden = !mutable || !allowMutations;
  for (const id of ["createMilestoneForm", "linkProjectTodoForm"]) {
    const form = element(id);
    form.hidden = !mutable || !allowMutations;
    const disclosure = form.closest?.(".project-subsection-actions");
    if (disclosure) disclosure.hidden = form.hidden;
  }
  const management = container.querySelector?.(".project-management");
  if (management) management.hidden = !allowMutations || project.status === "archived";
  renderProgress(project.progress);
  renderStatusActions(project, allowMutations);
  renderMilestones(project, allowMutations);
  renderProjectTodos(project);
  renderVaultReports(project.vault_reports);
  renderMilestoneOptions(project);
}

export function renderProjectTodoOptions(todos) {
  const select = element("projectTodoSelect");
  clear(select);
  const values = Array.isArray(todos) ? todos : [];
  if (!values.length) {
    const option = document.createElement("option");
    option.value = "";
    option.textContent = "Chưa có việc để liên kết";
    select.append(option);
    select.disabled = true;
    return;
  }
  select.disabled = false;
  for (const todo of values) {
    const option = document.createElement("option");
    option.value = String(todo.id);
    option.textContent = `#${todo.id} ${todo.title} (${todo.status})`;
    select.append(option);
  }
}

export function hideProjectDetail() {
  element("projectDetail").hidden = true;
}

export function setProjectsEnabled(enabled) {
  const composer = document.getElementById("createProjectComposer");
  if (composer) composer.hidden = !enabled;
  for (const formId of [
    "createProjectForm",
    "updateProjectForm",
    "changeProjectDataClassForm",
    "createMilestoneForm",
    "linkProjectTodoForm",
  ]) {
    for (const control of element(formId).querySelectorAll("input, textarea, select, button")) {
      control.disabled = !enabled;
    }
  }
}

export { STATUS_LABELS };

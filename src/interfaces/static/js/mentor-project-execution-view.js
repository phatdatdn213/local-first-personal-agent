let executionHandler = async () => {};
let activeSection = null;
let activeExecutionId = null;

const STATE_LABELS = Object.freeze({
  ready: "Sẵn sàng tạo preview",
  already_imported: "Đã import",
  blocked: "Chờ bước trước",
  already_linked: "Đã liên kết",
  conflict: "Xung đột — bị khóa",
});

function node(documentRef, tagName, text = "", className = "") {
  const value = documentRef.createElement(tagName);
  value.textContent = String(text ?? "");
  if (className) value.className = className;
  return value;
}

function eligible(snapshot) {
  return (
    snapshot?.workflow === "learning_plan" &&
    snapshot?.state === "completed" &&
    snapshot?.execution_channel === "local" &&
    snapshot?.result?.schema_version === "learning_plan_result.v1" &&
    typeof snapshot?.execution_id === "string" &&
    /^[0-9a-f]{32}$/u.test(snapshot.execution_id)
  );
}

function actionButton(documentRef, label, action, values = {}, dynamicValues = null) {
  const button = node(documentRef, "button", label, "button button-secondary");
  button.type = "button";
  button.dataset.mentorProjectAction = action;
  for (const [key, value] of Object.entries(values)) {
    button.dataset[key] = String(value);
  }
  button.addEventListener("click", async () => {
    const projectId = Number(activeSection?.querySelector("[data-mentor-project-select]")?.value);
    if (!Number.isInteger(projectId) || projectId <= 0 || !activeExecutionId) return;
    const extraValues = typeof dynamicValues === "function" ? dynamicValues() : {};
    if (extraValues === null) return;
    await executionHandler({
      action,
      executionId: activeExecutionId,
      projectId,
      stageId: button.dataset.stageId || null,
      activityIndex:
        button.dataset.activityIndex === undefined
          ? null
          : Number(button.dataset.activityIndex),
      ...extraValues,
    });
  });
  return button;
}

function milestoneControls(documentRef, stage) {
  const controls = node(documentRef, "div", "", "mentor-project-milestone-controls");
  const sequenceLabel = node(documentRef, "label", "", "mentor-project-option-label");
  sequenceLabel.append(node(documentRef, "span", "Sequence milestone"));
  const sequenceInput = documentRef.createElement("input");
  sequenceInput.type = "number";
  sequenceInput.min = "1";
  sequenceInput.max = "10000";
  sequenceInput.step = "1";
  sequenceInput.value = String(stage.milestone?.sequence ?? "");
  sequenceInput.dataset.mentorProjectSequence = stage.stage_id;
  sequenceLabel.append(sequenceInput);

  const dueLabel = node(documentRef, "label", "", "mentor-project-option-label");
  dueLabel.append(node(documentRef, "span", "Hạn milestone (ISO 8601, không bắt buộc)"));
  const dueInput = documentRef.createElement("input");
  dueInput.type = "text";
  dueInput.maxLength = 64;
  dueInput.placeholder = "2026-09-30T23:59:00+07:00";
  dueInput.dataset.mentorProjectDueAt = stage.stage_id;
  dueLabel.append(dueInput);

  controls.append(
    sequenceLabel,
    dueLabel,
    actionButton(
      documentRef,
      "Xem preview milestone",
      "stage_milestone",
      {stageId: stage.stage_id},
      () => {
        const rawSequence = String(sequenceInput.value ?? "").trim();
        const sequence = Number(rawSequence);
        if (
          !/^\d+$/u.test(rawSequence) ||
          !Number.isInteger(sequence) ||
          sequence < 1 ||
          sequence > 10000
        ) {
          setMentorProjectExecutionStatus(
            "Sequence milestone phải là số nguyên từ 1 đến 10000.",
            "error",
          );
          return null;
        }
        const dueAt = String(dueInput.value ?? "").trim();
        return {sequence, dueAt: dueAt || null};
      },
    ),
  );
  return controls;
}

export function setMentorProjectExecutionHandler(handler) {
  executionHandler = typeof handler === "function" ? handler : async () => {};
}

export function setMentorProjectExecutionStatus(message, kind = "info") {
  const status = activeSection?.querySelector("[data-mentor-project-status]");
  if (!status) return;
  status.textContent = String(message || "");
  status.dataset.kind = kind;
}

export function renderMentorProjectExecutionLauncher(container, snapshot) {
  if (!eligible(snapshot)) return false;
  const documentRef = container.ownerDocument || document;
  activeExecutionId = snapshot.execution_id;
  activeSection = node(documentRef, "section", "", "mentor-project-execution");
  activeSection.append(
    node(documentRef, "h4", "Đưa lộ trình Mentor vào Project"),
    node(
      documentRef,
      "p",
      "Chọn Project active/paused đã có. Mỗi milestone, Todo và relation phải được xem preview và duyệt riêng; wizard không tự chạy bước kế tiếp.",
      "meta",
    ),
  );

  const controls = node(documentRef, "div", "", "mentor-project-controls");
  const label = node(documentRef, "label", "", "mentor-project-select-label");
  label.append(node(documentRef, "span", "Project đích"));
  const select = documentRef.createElement("select");
  select.dataset.mentorProjectSelect = "true";
  select.disabled = true;
  const loading = documentRef.createElement("option");
  loading.value = "";
  loading.textContent = "Đang tải Project active/paused…";
  select.append(loading);
  label.append(select);
  controls.append(
    label,
    actionButton(documentRef, "Tải / tiếp tục workflow", "load_workflow"),
    actionButton(documentRef, "Làm mới trạng thái", "load_workflow"),
  );
  activeSection.append(controls);
  const status = node(documentRef, "p", "Đang đọc danh sách Project local…", "meta");
  status.dataset.mentorProjectStatus = "true";
  status.dataset.kind = "info";
  activeSection.append(status);
  const workflow = node(documentRef, "div", "", "mentor-project-workflow");
  workflow.dataset.mentorProjectWorkflow = "true";
  activeSection.append(workflow);
  container.append(activeSection);
  void executionHandler({action: "load_projects", executionId: activeExecutionId});
  return true;
}

export function renderMentorProjectOptions(projects) {
  const select = activeSection?.querySelector("[data-mentor-project-select]");
  if (!select) return false;
  const documentRef = select.ownerDocument || document;
  const values = Array.isArray(projects)
    ? projects.filter((project) => ["active", "paused"].includes(project?.status))
    : [];
  select.replaceChildren();
  if (!values.length) {
    const option = documentRef.createElement("option");
    option.value = "";
    option.textContent = "Chưa có Project active/paused";
    select.append(option);
    select.disabled = true;
    setMentorProjectExecutionStatus(
      "Hãy tạo Project bằng flow Mục tiêu hiện có rồi quay lại và tải lại kết quả Mentor.",
      "warning",
    );
    return false;
  }
  for (const project of values) {
    const option = documentRef.createElement("option");
    option.value = String(project.id);
    option.textContent = `${project.title} · ${project.status}`;
    select.append(option);
  }
  select.disabled = false;
  setMentorProjectExecutionStatus(
    "Đã tải Project. Chọn đích rồi bấm “Tải / tiếp tục workflow”.",
    "success",
  );
  return true;
}

function stateBadge(documentRef, state) {
  const badge = node(
    documentRef,
    "span",
    STATE_LABELS[state] || "Trạng thái không hợp lệ",
    "mentor-project-state",
  );
  badge.dataset.state = String(state || "unknown");
  return badge;
}

function renderActivity(documentRef, stageId, activity) {
  const row = node(documentRef, "div", "", "mentor-project-activity");
  const copy = node(documentRef, "div", "", "mentor-project-activity-copy");
  copy.append(
    node(documentRef, "strong", activity?.title || "Hoạt động"),
    node(documentRef, "p", `Todo: ${STATE_LABELS[activity?.todo_state] || "Bị khóa"}`, "meta"),
    node(
      documentRef,
      "p",
      `Relation: ${STATE_LABELS[activity?.relation_state] || "Bị khóa"}`,
      "meta",
    ),
    node(documentRef, "p", `Identity: ${activity?.source_identity || ""}`, "meta"),
  );
  const actions = node(documentRef, "div", "", "mentor-project-actions");
  if (activity?.todo_state === "ready") {
    actions.append(
      actionButton(documentRef, "Xem preview Todo", "stage_todo", {
        stageId,
        activityIndex: activity.activity_index,
      }),
    );
  }
  if (activity?.relation_state === "ready") {
    actions.append(
      actionButton(documentRef, "Xem preview relation", "stage_relation", {
        stageId,
        activityIndex: activity.activity_index,
      }),
    );
  }
  row.append(copy, actions);
  return row;
}

export function renderMentorProjectWorkflow(workflow) {
  const container = activeSection?.querySelector("[data-mentor-project-workflow]");
  if (!container || workflow?.schema_version !== "mentor_project_execution.v1") {
    return false;
  }
  const documentRef = container.ownerDocument || document;
  container.replaceChildren();
  container.append(
    node(
      documentRef,
      "h5",
      `${workflow.project?.title || "Project"} · ${workflow.project?.status || "unknown"}`,
    ),
  );
  for (const stage of Array.isArray(workflow.stages) ? workflow.stages : []) {
    const card = node(documentRef, "article", "", "mentor-project-stage");
    const heading = node(documentRef, "div", "", "mentor-project-stage-heading");
    const copy = node(documentRef, "div");
    copy.append(
      node(documentRef, "strong", `${stage.stage_id} · ${stage.title}`),
      node(documentRef, "p", stage.objective, "meta"),
      node(documentRef, "p", `Identity: ${stage.source_identity}`, "meta"),
    );
    heading.append(copy, stateBadge(documentRef, stage.milestone?.state));
    card.append(heading);
    card.append(
      node(
        documentRef,
        "p",
        `Milestone preview: ${stage.milestone?.sequence ?? "—"}. ${stage.milestone?.title || ""}`,
        "meta mentor-project-milestone-preview",
      ),
    );
    if (stage.milestone?.state === "ready") {
      card.append(milestoneControls(documentRef, stage));
    }
    for (const activity of Array.isArray(stage.activities) ? stage.activities : []) {
      card.append(renderActivity(documentRef, stage.stage_id, activity));
    }
    container.append(card);
  }
  setMentorProjectExecutionStatus(
    "Trạng thái được recompute từ execution, Project, milestones, Todo identity và relations. Không bước nào tự chạy.",
    "success",
  );
  return true;
}

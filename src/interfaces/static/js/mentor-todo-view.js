const MAX_PROPOSALS = 8;

let proposalHandler = async () => {};
let activePreview = null;
let activeStatus = null;

function createNode(documentRef, tagName, text = "", className = "") {
  const node = documentRef.createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

export function setMentorTodoProposalHandler(handler) {
  proposalHandler = typeof handler === "function" ? handler : async () => {};
}

export function isMentorTodoEligible(snapshot) {
  return (
    snapshot?.workflow === "learning_plan" &&
    snapshot?.state === "completed" &&
    snapshot?.execution_channel === "local" &&
    snapshot?.result?.schema_version === "learning_plan_result.v1" &&
    typeof snapshot?.execution_id === "string" &&
    /^[0-9a-f]{32}$/.test(snapshot.execution_id)
  );
}

function selectedActivities(section) {
  return Array.from(
    section.querySelectorAll("[data-mentor-activity]:checked"),
  );
}

function syncSelectionStatus(section) {
  const selected = selectedActivities(section);
  const count = selected.length;
  activeStatus.textContent = count > MAX_PROPOSALS
    ? `Chỉ được chọn tối đa ${MAX_PROPOSALS} hoạt động mỗi lượt.`
    : `${count}/${MAX_PROPOSALS} hoạt động được chọn.`;
  activeStatus.dataset.kind = count > MAX_PROPOSALS ? "error" : "info";
  section.querySelector("[data-mentor-submit]").disabled =
    count < 1 || count > MAX_PROPOSALS;
}

function activityRow(documentRef, stageId, activity, activityIndex) {
  const row = createNode(documentRef, "div", "", "mentor-todo-activity");
  const label = createNode(documentRef, "label", "", "mentor-todo-choice");
  const checkbox = documentRef.createElement("input");
  checkbox.type = "checkbox";
  checkbox.dataset.mentorActivity = "true";
  checkbox.dataset.stageId = stageId;
  checkbox.dataset.activityIndex = String(activityIndex);
  label.appendChild(checkbox);
  label.appendChild(createNode(documentRef, "span", activity));
  row.appendChild(label);

  const dueLabel = createNode(documentRef, "label", "", "mentor-todo-due");
  dueLabel.appendChild(createNode(documentRef, "span", "Thời hạn (không bắt buộc)"));
  const dueInput = documentRef.createElement("input");
  dueInput.type = "datetime-local";
  dueInput.dataset.mentorDue = "true";
  dueInput.dataset.stageId = stageId;
  dueInput.dataset.activityIndex = String(activityIndex);
  dueLabel.appendChild(dueInput);
  row.appendChild(dueLabel);
  return row;
}

export function renderMentorTodoSelector(container, snapshot) {
  activePreview = null;
  activeStatus = null;
  if (!isMentorTodoEligible(snapshot)) return false;

  const documentRef = container.ownerDocument || document;
  const section = createNode(documentRef, "section", "", "mentor-todo-proposal");
  section.appendChild(createNode(documentRef, "h4", "Đề xuất Todo từ Mentor"));
  section.appendChild(
    createNode(
      documentRef,
      "p",
      "Chọn tối đa 8 hoạt động. Todo chỉ được ghi sau khi bạn duyệt trong mục Hành động.",
      "meta",
    ),
  );

  const stages = Array.isArray(snapshot.result?.stages)
    ? snapshot.result.stages
    : [];
  for (const stage of stages) {
    const stageId = String(stage?.stage_id || "");
    const activities = Array.isArray(stage?.activities)
      ? stage.activities
      : [];
    const fieldset = documentRef.createElement("fieldset");
    fieldset.className = "mentor-todo-stage";
    const legend = documentRef.createElement("legend");
    const stageChoice = createNode(
      documentRef,
      "label",
      "",
      "mentor-todo-choice mentor-todo-stage-choice",
    );
    const stageCheckbox = documentRef.createElement("input");
    stageCheckbox.type = "checkbox";
    stageCheckbox.dataset.mentorStage = stageId;
    stageChoice.appendChild(stageCheckbox);
    stageChoice.appendChild(
      createNode(
        documentRef,
        "span",
        `${stageId} · ${String(stage?.title || "Giai đoạn")}`,
      ),
    );
    legend.appendChild(stageChoice);
    fieldset.appendChild(legend);
    activities.forEach((activity, index) => {
      fieldset.appendChild(
        activityRow(documentRef, stageId, String(activity || ""), index),
      );
    });
    stageCheckbox.addEventListener("change", () => {
      for (const checkbox of fieldset.querySelectorAll("[data-mentor-activity]")) {
        checkbox.checked = stageCheckbox.checked;
      }
      syncSelectionStatus(section);
    });
    fieldset.addEventListener("change", (event) => {
      if (!event.target?.dataset?.mentorActivity) return;
      const activityBoxes = Array.from(
        fieldset.querySelectorAll("[data-mentor-activity]"),
      );
      stageCheckbox.checked = activityBoxes.every((item) => item.checked);
      stageCheckbox.indeterminate =
        !stageCheckbox.checked && activityBoxes.some((item) => item.checked);
      syncSelectionStatus(section);
    });
    section.appendChild(fieldset);
  }

  activeStatus = createNode(documentRef, "p", "0/8 hoạt động được chọn.", "meta");
  activeStatus.dataset.kind = "info";
  section.appendChild(activeStatus);
  const submit = createNode(documentRef, "button", "Xem trước và gửi duyệt", "button");
  submit.type = "button";
  submit.dataset.mentorSubmit = "true";
  submit.disabled = true;
  section.appendChild(submit);
  activePreview = createNode(documentRef, "div", "", "mentor-todo-preview");
  section.appendChild(activePreview);

  submit.addEventListener("click", async () => {
    const selected = selectedActivities(section);
    if (!selected.length || selected.length > MAX_PROPOSALS) {
      syncSelectionStatus(section);
      return;
    }
    const selections = selected.map((checkbox) => {
      const selector =
        `[data-mentor-due][data-stage-id="${checkbox.dataset.stageId}"]` +
        `[data-activity-index="${checkbox.dataset.activityIndex}"]`;
      const dueAt = section.querySelector(selector)?.value || null;
      return {
        stage_id: checkbox.dataset.stageId,
        activity_index: Number(checkbox.dataset.activityIndex),
        due_at: dueAt,
      };
    });
    submit.disabled = true;
    try {
      await proposalHandler({
        executionId: snapshot.execution_id,
        selections,
      });
    } finally {
      const currentCount = selectedActivities(section).length;
      submit.disabled = currentCount < 1 || currentCount > MAX_PROPOSALS;
    }
  });
  container.appendChild(section);
  return true;
}

export function setMentorTodoProposalStatus(message, kind = "info") {
  if (!activeStatus) return;
  activeStatus.textContent = String(message || "");
  activeStatus.dataset.kind = kind;
}

export function showMentorTodoProposalPreview(proposals) {
  if (!activePreview) return false;
  const documentRef = activePreview.ownerDocument || document;
  const values = Array.isArray(proposals) ? proposals : [];
  activePreview.replaceChildren();
  activePreview.appendChild(
    createNode(documentRef, "h5", "Bản xem trước chính xác đang chờ duyệt"),
  );
  const list = documentRef.createElement("ol");
  for (const proposal of values) {
    const item = documentRef.createElement("li");
    item.appendChild(createNode(documentRef, "strong", proposal?.title || ""));
    item.appendChild(createNode(documentRef, "pre", proposal?.description || ""));
    item.appendChild(
      createNode(
        documentRef,
        "p",
        proposal?.due_at ? `Thời hạn: ${proposal.due_at}` : "Không đặt thời hạn",
        "meta",
      ),
    );
    item.appendChild(
      createNode(
        documentRef,
        "p",
        `Identity: ${proposal?.source_identity || ""}`,
        "meta",
      ),
    );
    list.appendChild(item);
  }
  activePreview.appendChild(list);
  return values.length > 0;
}

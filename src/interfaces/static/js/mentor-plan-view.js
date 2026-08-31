import { renderMentorProjectExecutionLauncher } from "./mentor-project-execution-view.js";
import { renderMentorTodoSelector } from "./mentor-todo-view.js";

function textNode(container, tagName, text, className = "") {
  const node = (container.ownerDocument || document).createElement(tagName);
  if (className) node.className = className;
  node.textContent = String(text ?? "");
  return node;
}

function textItems(value) {
  return Array.isArray(value)
    ? value.filter((item) => typeof item === "string" && item.trim())
    : [];
}

function renderTextList(container, heading, values) {
  const items = textItems(values);
  if (!items.length) return;
  container.appendChild(textNode(container, "h4", heading));
  const list = (container.ownerDocument || document).createElement("ul");
  for (const item of items) {
    list.appendChild(textNode(container, "li", item));
  }
  container.appendChild(list);
}

function paceText(value) {
  const weeks = Number.isInteger(value?.weeks) ? value.weeks : null;
  const sessions = Number.isInteger(value?.sessions_per_week)
    ? value.sessions_per_week
    : null;
  const minutes = Number.isInteger(value?.minutes_per_session)
    ? value.minutes_per_session
    : null;
  if (weeks === null || sessions === null || minutes === null) return "";
  return `${weeks} tuần · ${sessions} phiên/tuần · ${minutes} phút/phiên`;
}

export function renderMentorPlanResult(container, value) {
  const result = value?.result;
  if (result?.schema_version !== "learning_plan_result.v1") return false;
  const documentReference = container.ownerDocument || document;
  container.appendChild(textNode(container, "h4", result?.title || "Lộ trình"));
  container.appendChild(textNode(container, "h4", "Mục tiêu"));
  container.appendChild(textNode(container, "p", result?.goal || ""));

  const pace = paceText(result?.pace);
  if (pace) {
    container.appendChild(textNode(container, "h4", "Nhịp thực hiện"));
    container.appendChild(textNode(container, "p", pace, "cloud-learning-pace"));
  }

  const stages = Array.isArray(result?.stages) ? result.stages : [];
  if (stages.length) {
    container.appendChild(textNode(container, "h4", "Các giai đoạn"));
    const stageList = documentReference.createElement("ol");
    stageList.className = "cloud-learning-stages";
    for (const stage of stages) {
      const item = documentReference.createElement("li");
      const stageId = String(stage?.stage_id || "").trim();
      const title = String(stage?.title || "Giai đoạn").trim();
      item.appendChild(
        textNode(container, "strong", stageId ? `${stageId} · ${title}` : title),
      );
      if (stage?.objective) {
        item.appendChild(textNode(container, "p", stage.objective));
      }
      if (Number.isInteger(stage?.estimated_sessions)) {
        item.appendChild(
          textNode(
            container,
            "p",
            `Dự kiến ${stage.estimated_sessions} phiên`,
            "meta",
          ),
        );
      }
      const activities = textItems(stage?.activities);
      if (activities.length) {
        item.appendChild(textNode(container, "h5", "Hoạt động"));
        const list = documentReference.createElement("ul");
        for (const activity of activities) {
          list.appendChild(textNode(container, "li", activity));
        }
        item.appendChild(list);
      }
      if (stage?.deliverable) {
        item.appendChild(textNode(container, "h5", "Kết quả đầu ra"));
        item.appendChild(textNode(container, "p", stage.deliverable));
      }
      const criteria = textItems(stage?.completion_criteria);
      if (criteria.length) {
        item.appendChild(textNode(container, "h5", "Điều kiện hoàn thành"));
        const list = documentReference.createElement("ul");
        for (const criterion of criteria) {
          list.appendChild(textNode(container, "li", criterion));
        }
        item.appendChild(list);
      }
      stageList.appendChild(item);
    }
    container.appendChild(stageList);
  }

  const firstSession = result?.first_session;
  if (firstSession && typeof firstSession === "object") {
    container.appendChild(textNode(container, "h4", "Phiên đầu tiên"));
    if (firstSession.objective) {
      container.appendChild(textNode(container, "p", firstSession.objective));
    }
    const steps = textItems(firstSession.steps);
    if (steps.length) {
      const list = documentReference.createElement("ol");
      for (const step of steps) {
        list.appendChild(textNode(container, "li", step));
      }
      container.appendChild(list);
    }
    if (firstSession.deliverable) {
      container.appendChild(textNode(container, "h5", "Kết quả của phiên"));
      container.appendChild(textNode(container, "p", firstSession.deliverable));
    }
  }

  renderTextList(container, "Giả định", result?.assumptions);
  renderTextList(container, "Câu hỏi tự đánh giá", result?.review_questions);
  renderTextList(
    container,
    "Câu hỏi cần nghiên cứu thêm",
    result?.research_questions,
  );
  renderTextList(container, "Lưu ý an toàn", result?.safety_notes);
  renderMentorTodoSelector(container, value);
  renderMentorProjectExecutionLauncher(container, value);
  return true;
}

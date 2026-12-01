import { element } from "../../ui.js";

const FOCUS_MODE_LABELS = Object.freeze({
  focus: "Tập trung",
  long_break: "Nghỉ dài",
  short_break: "Nghỉ ngắn",
});

const STATUS_LABELS = Object.freeze({
  active: "đang làm", archived: "đã lưu trữ", completed: "đã hoàn thành",
  in_progress: "đang làm", met: "đã đạt", missed: "chưa đạt",
  not_recorded: "chưa ghi nhận", paused: "tạm dừng", pending: "chưa xong",
});

const WORKFLOW_LABELS = Object.freeze({
  daily_review: "Báo cáo ngày",
  morning_briefing: "Bản tin sáng",
  notification: "Thông báo local",
  weekly_review: "Báo cáo tuần",
  work_result_capture: "Tiếp nhận kết quả",
});

const FRESHNESS_LABELS = Object.freeze({
  failed: "lỗi — cần xem lại",
  fresh: "mới",
  offline: "chưa có kết quả",
  running: "đang xử lý",
  stale: "đã cũ",
});

function statusLabel(value) {
  return STATUS_LABELS[value] || "chưa xác định";
}

function clear(node) {
  node.replaceChildren();
}

function textNode(documentRef, tag, text, className = "") {
  const node = documentRef.createElement(tag);
  node.textContent = String(text ?? "");
  if (className) node.className = className;
  return node;
}

function timeLabel(timestamp) {
  if (!Number.isFinite(timestamp)) return "Thời gian chưa xác định";
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    month: "2-digit",
  }).format(new Date(timestamp));
}

function durationLabel(seconds) {
  const value = Math.max(0, Math.ceil(Number(seconds) || 0));
  const minutes = Math.floor(value / 60);
  const remainder = value % 60;
  return `${String(minutes).padStart(2, "0")}:${String(remainder).padStart(2, "0")}`;
}

function updatedAtLabel(now) {
  return `Cập nhật lúc ${new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date(now))}`;
}

export function createTodayCockpitView({
  documentRef = globalThis.document,
  elementById = element,
} = {}) {
  let todoSignature = "";

  function renderTodoOptions(todos, selectedTodoId) {
    const select = elementById("todayPriorityTodo");
    const nextSignature = todos
      .map((todo) => `${todo.id}:${todo.title}`)
      .join("|");
    if (nextSignature !== todoSignature) {
      clear(select);
      const empty = documentRef.createElement("option");
      empty.value = "";
      empty.textContent = "Tự chọn một việc ưu tiên";
      select.append(empty);
      for (const todo of todos) {
        const option = documentRef.createElement("option");
        option.value = String(todo.id);
        option.textContent = `#${todo.id} ${todo.title}`;
        select.append(option);
      }
      todoSignature = nextSignature;
    }
    select.value = selectedTodoId === null ? "" : String(selectedTodoId);
    elementById("todayPriorityHint").textContent =
      selectedTodoId === null
        ? "Lựa chọn chỉ giữ trong tab này."
        : "";
  }

  function renderPlan(snapshot, { dataReady = true } = {}) {
    const container = elementById("todayPlanSummary");
    clear(container);
    if (snapshot.selectedTodo === null) {
      if (!dataReady) {
        container.append(
          textNode(documentRef, "p", "Đang đọc công việc hôm nay…", "meta"),
        );
        return;
      }
      const empty = documentRef.createElement("section");
      empty.className = "empty guided-empty-state";
      empty.dataset.guidedEmptyState = "today";
      empty.append(
        textNode(
          documentRef,
          "strong",
          "Bạn chưa có kế hoạch cho hôm nay.",
          "guided-empty-title",
        ),
        textNode(
          documentRef,
          "p",
          "Chọn một việc quan trọng để xem mục tiêu và cột mốc liên quan.",
        ),
      );
      const action = documentRef.createElement("button");
      action.type = "button";
      action.className = "button";
      if (snapshot.todos.length) {
        action.dataset.chooseTodayPriority = "";
        action.textContent = "Chọn việc quan trọng";
      } else {
        action.dataset.openPanel = "todos";
        action.textContent = "Mở Công việc";
      }
      empty.append(action);
      container.append(empty);
      return;
    }
    container.append(
      textNode(
        documentRef,
        "strong",
        snapshot.selectedTodo.title,
        "today-priority-title",
      ),
    );
    if (snapshot.selectedTodo.dueAt) {
      container.append(
        textNode(
          documentRef,
          "p",
          `Hạn việc: ${snapshot.selectedTodo.dueAt}`,
          "meta",
        ),
      );
    }
  }

  function renderProjects(snapshot) {
    const container = elementById("todayRelatedProjects");
    clear(container);
    if (snapshot.selectedTodo === null) {
      container.append(
        textNode(documentRef, "p", "Chưa chọn việc ưu tiên.", "meta"),
      );
      return;
    }
    if (!snapshot.relatedProjects.length) {
      container.append(
        textNode(
          documentRef,
          "p",
          "Việc này chưa liên kết mục tiêu hoặc cột mốc hôm nay.",
          "meta",
        ),
      );
      return;
    }
    const list = documentRef.createElement("ul");
    list.className = "today-context-list";
    for (const project of snapshot.relatedProjects) {
      const item = documentRef.createElement("li");
      item.append(
        textNode(documentRef, "strong", project.title),
        textNode(
          documentRef,
          "span",
          project.milestone === null
            ? `Mục tiêu ${statusLabel(project.status)} · không gắn cột mốc`
            : `${project.milestone.sequence}. ${project.milestone.title} · ${statusLabel(project.milestone.status)}`,
          "meta",
        ),
      );
      list.append(item);
    }
    container.append(list);
  }

  function renderCalendar(event) {
    const container = elementById("todayCockpitNextEvent");
    clear(container);
    if (event === null) {
      container.append(
        textNode(
          documentRef,
          "p",
          "Không có lịch sắp tới trong 14 ngày.",
          "meta",
        ),
      );
      return;
    }
    container.append(
      textNode(documentRef, "strong", event.title),
      textNode(
        documentRef,
        "p",
        event.ongoing ? "Đang diễn ra" : timeLabel(event.startAt),
        "meta",
      ),
    );
  }

  function renderFocus(snapshot) {
    const focus = snapshot.focus;
    elementById("todayFocusState").textContent = focus.running
      ? `${FOCUS_MODE_LABELS[focus.mode] || focus.mode} đang chạy · còn ${durationLabel(focus.remainingSeconds)}`
      : "Chưa có Pomodoro đang chạy.";
    elementById("todayFocusSessions").textContent =
      `${focus.completedSessions} phiên tập trung hoàn thành hôm nay`;
    elementById("todayFocusTarget").textContent =
      focus.dailyPlanTarget > 0
        ? `Kế hoạch tập trung trên máy: ${focus.dailyPlanTarget} phiên`
        : "Kế hoạch tập trung trên máy: chưa đặt số phiên.";
    elementById("todayFocusTodo").textContent = focus.sessionActive
      ? `Phiên hiện tại: ${focus.activeTodoTitle || "việc đã chọn"}`
      : "Không có phiên tập trung đang hoạt động.";
  }

  function renderDailyTarget(target) {
    elementById("todayDailyTarget").textContent = target === null
      ? "Mục tiêu hôm nay: chưa được ghi."
      : target.targetSessions === null
        ? "Mục tiêu hôm nay: dữ liệu lỗi."
        : `Mục tiêu hôm nay: ${target.completedSessions}/${target.targetSessions} phiên · ${statusLabel(target.status)}`;
  }

  let secretaryFailed = false;
  let automationFailed = false;

  function renderSecretary(snapshot) {
    const suggestions = elementById("todaySecretarySuggestions");
    const decisions = elementById("todaySecretaryDecisions");
    const workResults = elementById("todaySecretaryWorkResults");
    const researchResults = elementById("todaySecretaryResearchResults");
    const workflowStatus = elementById("todaySecretaryWorkflowStatus");
    for (const node of [suggestions, decisions, workResults, researchResults, workflowStatus]) {
      clear(node);
    }

    const decisionItems = snapshot.suggestions.filter((item) => item.kind === "pending_decision");
    const proposalItems = snapshot.suggestions.filter((item) => item.kind !== "pending_decision");
    const renderItems = (container, items, emptyText) => {
      if (!items.length) {
        container.append(textNode(documentRef, "p", emptyText, "meta"));
        return;
      }
      const list = documentRef.createElement("ul");
      list.className = "today-secretary-list";
      for (const item of items) {
        const row = documentRef.createElement("li");
        row.dataset.priority = item.priority;
        row.append(
          textNode(documentRef, "strong", item.title),
          textNode(documentRef, "span", item.summary, "meta"),
        );
        if (item.proposal) {
          const button = documentRef.createElement("button");
          button.type = "button";
          button.className = "button button-secondary";
          button.dataset.secretarySuggestion = item.id;
          button.textContent = "Tạo đề xuất";
          row.append(button);
        }
        list.append(row);
      }
      container.append(list);
    };
    renderItems(decisions, decisionItems, "Thư ký chưa báo đề xuất nào.");
    renderItems(suggestions, proposalItems, "Chưa có nhắc việc hoặc đề xuất mới.");
    renderItems(
      workResults,
      snapshot.workResults,
      "Chưa có kết quả công việc gần đây.",
    );
    renderItems(
      researchResults,
      snapshot.researchResults,
      "Không có kết quả nghiên cứu nào cần xem lại.",
    );
    const freshness = elementById("todaySecretaryFreshness");
    freshness.textContent = secretaryFailed
      ? "Bản tin đang offline; dữ liệu cũ được giữ nhưng không còn được coi là mới."
      : snapshot.briefingFreshness === "fresh"
      ? "Bản tin vừa được đọc trực tiếp từ dữ liệu trên máy."
      : snapshot.briefingFreshness === "stale"
        ? "Bản tin đã cũ; hãy làm mới trước khi dựa vào nội dung."
        : "Bản tin đang offline; dữ liệu cũ không được coi là mới.";
    freshness.dataset.kind =
      !secretaryFailed && snapshot.briefingFreshness === "fresh" ? "success" : "warning";

    if (!snapshot.automation.length) {
      workflowStatus.append(textNode(
        documentRef, "p", "Chưa đọc được trạng thái tự động hóa.", "meta",
      ));
    } else {
      const list = documentRef.createElement("ul");
      list.className = "today-secretary-list today-workflow-list";
      for (const item of snapshot.automation) {
        const row = documentRef.createElement("li");
        const freshness = automationFailed ? "offline" : item.freshness;
        row.dataset.freshness = freshness;
        row.append(
          textNode(documentRef, "strong", WORKFLOW_LABELS[item.workflow] || item.workflow),
          textNode(documentRef, "span", FRESHNESS_LABELS[freshness], "meta"),
        );
        if (Number.isFinite(item.lastFinishedAt) || item.outcomeCode) {
          const details = [
            Number.isFinite(item.lastFinishedAt) && `Hoàn tất: ${new Date(item.lastFinishedAt).toLocaleString("vi-VN")}`,
            item.outcomeCode && `Mã kết quả: ${item.outcomeCode}`,
          ].filter(Boolean);
          row.append(textNode(documentRef, "span", details.join(" · "), "meta"));
        }
        list.append(row);
      }
      workflowStatus.append(list);
    }
  }

  function render(snapshot, now = Date.now(), options = {}) {
    renderTodoOptions(snapshot.todos, snapshot.selectedTodo?.id ?? null);
    renderPlan(snapshot, options);
    renderProjects(snapshot);
    renderCalendar(snapshot.calendar);
    renderFocus(snapshot);
    renderDailyTarget(snapshot.dailyTarget);
    renderSecretary(snapshot);
    const priority = documentRef?.getElementById?.("chatBriefPriority");
    if (priority) {
      priority.textContent = snapshot.selectedTodo?.title ??
        (options.dataReady ? "Bạn chưa chọn việc ưu tiên." : "");
    }
    const calendar = documentRef?.getElementById?.("chatBriefCalendar");
    const event = snapshot.calendar;
    if (calendar) {
      calendar.textContent = event ? `${event.title} · ${event.ongoing ? "Đang diễn ra" : timeLabel(event.startAt)}` : "";
    }
    const summary = elementById("todayBriefSummary");
    summary.textContent = event
      ? `${event.ongoing ? "Đang diễn ra" : "Sắp tới"} · ${event.title}${event.ongoing ? "" : ` · ${timeLabel(event.startAt)}`}`
      : options.dataReady ? `Bạn có ${snapshot.todos.length} việc có thể chọn để tập trung.` : "Đang tải tổng quan hôm nay…";
    const focusButton = elementById("todayStartFocus");
    const canStart = snapshot.selectedTodo !== null && snapshot.focus.mode === "focus" &&
      !snapshot.focus.running && !snapshot.focus.sessionActive;
    focusButton.hidden = snapshot.selectedTodo === null;
    focusButton.dataset.startTodayFocus = String(canStart);
    focusButton.textContent = canStart ? "Bắt đầu tập trung" : "Mở Tập trung";
    elementById("todayDate").textContent = new Intl.DateTimeFormat("vi-VN", {
      dateStyle: "full",
      timeZone: snapshot.timezone,
    }).format(new Date(now));
    elementById("dashboardUpdatedAt").textContent = updatedAtLabel(now);
  }

  function setLoading() {
    elementById("todayCockpitStatus").textContent =
      "Đang đọc Mục tiêu và lịch sử…";
    elementById("todayCockpitStatus").dataset.kind = "";
  }

  function setReady({
    activityAvailable = true,
    activityFailed = false,
    projectsAvailable = true,
    projectsFailed = false,
    secretaryFailed: briefingReadFailed = false,
    automationFailed: automationReadFailed = false,
    secretaryAvailable = true,
    automationAvailable = true,
  } = {}) {
    secretaryFailed = briefingReadFailed;
    automationFailed = automationReadFailed;
    const failures = [
      activityFailed ? "Lịch sử hoạt động" : "",
      projectsFailed ? "Mục tiêu" : "",
      secretaryFailed ? "Bản tin thư ký" : "",
      automationFailed ? "Trạng thái tự động hóa" : "",
    ].filter(Boolean);
    const status = elementById("todayCockpitStatus");
    const unavailable = [
      activityAvailable ? "" : "Lịch sử hoạt động",
      projectsAvailable ? "" : "Mục tiêu",
      secretaryAvailable ? "" : "Bản tin thư ký",
      automationAvailable ? "" : "Trạng thái tự động hóa",
    ].filter(Boolean);
    status.textContent = failures.length
      ? `${failures.join(" và ")} chưa cập nhật; dữ liệu Tổng quan hôm nay cũ được giữ.`
      : unavailable.length
        ? `${unavailable.join(" và ")} chưa sẵn sàng; các phần còn lại vẫn chỉ đọc.`
        : "Dữ liệu đã sẵn sàng. Tổng quan không tự thực hiện hành động.";
    status.dataset.kind = failures.length || unavailable.length
      ? "warning"
      : "success";
    if (secretaryFailed) {
      const freshness = elementById("todaySecretaryFreshness");
      freshness.textContent = "Bản tin đang offline; dữ liệu cũ được giữ nhưng không còn được coi là mới.";
      freshness.dataset.kind = "warning";
    }
  }

  function setRefreshIssue() {
    elementById("dashboardUpdatedAt").textContent =
      "Một phần dữ liệu chưa cập nhật — dữ liệu cũ vẫn được giữ.";
  }

  return Object.freeze({ render, setLoading, setReady, setRefreshIssue });
}

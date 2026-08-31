import { element } from "./ui.js";

function formatDate(localDate) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(localDate || "");
  if (!match) return localDate || "";
  return new Date(
    Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])),
  ).toLocaleDateString("vi-VN", {
    timeZone: "UTC",
    weekday: "long",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

function formatMinutes(seconds) {
  return Math.round(Number(seconds || 0) / 60);
}

function todoOption(todo) {
  const option = document.createElement("option");
  option.value = String(todo.id);
  option.textContent = `${todo.title} (#${todo.id})`;
  return option;
}

function renderTodoCandidates(candidates, plan, viewKey) {
  const select = element("dailyFocusTodoSelect");
  const previousValue = select.value;
  const preserveSelection =
    select.dataset.viewKey === viewKey &&
    (previousValue === "" ||
      candidates.some((todo) => String(todo.id) === previousValue) ||
      String(plan?.todoId ?? "") === previousValue);
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = candidates.length
    ? "Chọn một việc đang làm"
    : "Chưa có việc đang làm";
  select.replaceChildren(placeholder);
  for (const todo of candidates) select.appendChild(todoOption(todo));
  if (
    plan !== null &&
    !candidates.some((todo) => todo.id === plan.todoId)
  ) {
    const unavailable = document.createElement("option");
    unavailable.value = String(plan.todoId);
    unavailable.textContent =
      `${plan.todoTitle} (#${plan.todoId}) — không còn trong danh sách đang làm`;
    select.appendChild(unavailable);
  }
  select.value = preserveSelection
    ? previousValue
    : plan === null
      ? ""
      : String(plan.todoId);
  select.dataset.viewKey = viewKey;
}

function metric(label, value) {
  const item = document.createElement("div");
  item.className = "progress-report-metric";
  const strong = document.createElement("strong");
  strong.textContent = String(value);
  const description = document.createElement("span");
  description.className = "meta";
  description.textContent = label;
  item.append(strong, description);
  return item;
}

function renderReport(report) {
  element("progressReportRange").textContent = report
    ? `${formatDate(report.startDate)} → ` +
      `${formatDate(previousDate(report.endDateExclusive))}`
    : "Khoảng báo cáo không hợp lệ.";
  const summary = element("progressReportSummary");
  const breakdown = element("progressReportBreakdown");
  summary.replaceChildren();
  breakdown.replaceChildren();
  if (report === null) return;
  summary.append(
    metric("lượt tập trung", report.sessions),
    metric("phút tập trung", formatMinutes(report.durationSeconds)),
    metric("ngày có tập trung", report.activeDays),
    metric("ngày có kế hoạch", report.plannedDays),
    metric("ngày đạt mục tiêu", report.goalMetDays),
    metric("ngày đã đóng", report.closedDays),
    metric("check-in còn thiếu", report.pendingCheckIns),
  );

  if (!report.breakdown.length) {
    const empty = document.createElement("div");
    empty.className = "empty progress-report-empty";
    empty.textContent = "Chưa có dữ liệu trong khoảng này.";
    breakdown.appendChild(empty);
    return;
  }
  for (const day of report.breakdown) {
    const row = document.createElement("div");
    row.className = "progress-report-day";
    const heading = document.createElement("div");
    heading.className = "progress-report-day-heading";
    const date = document.createElement("strong");
    date.textContent = formatDate(day.localDate);
    const totals = document.createElement("span");
    totals.className = "meta";
    totals.textContent =
      `${day.sessions} phiên · ${formatMinutes(day.durationSeconds)} phút` +
      (day.targetSessions
        ? ` · trọng tâm ${day.plannedSessions}/${day.targetSessions}`
        : "") +
      (day.closed ? " · đã đóng ngày" : "");
    heading.append(date, totals);
    row.appendChild(heading);
    if (day.todoTitle) {
      const target = document.createElement("p");
      target.textContent = `${day.todoTitle}: ${day.nextAction}`;
      row.appendChild(target);
    }
    const signals = document.createElement("p");
    signals.className = "meta";
    signals.textContent =
      `Tiến triển ${day.outcomes.progress} · ` +
      `Bị chặn ${day.outcomes.blocked} · ` +
      `Cần thêm phiên ${day.outcomes.continue} · ` +
      `Yêu cầu hoàn thành ${day.outcomes.completion_requested}`;
    row.appendChild(signals);
    breakdown.appendChild(row);
  }
}

function previousDate(localDate) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(localDate || "");
  if (!match) return localDate;
  const timestamp =
    Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3])) -
    24 * 60 * 60 * 1000;
  const date = new Date(timestamp);
  return [
    date.getUTCFullYear(),
    String(date.getUTCMonth() + 1).padStart(2, "0"),
    String(date.getUTCDate()).padStart(2, "0"),
  ].join("-");
}

export function readDailyFocusPlanInput() {
  return {
    todoId: element("dailyFocusTodoSelect").value,
    nextAction: element("dailyFocusNextAction").value,
    targetSessions: element("dailyFocusTargetSessions").value,
  };
}

export function readDailyFocusCheckInNote() {
  return element("focusCheckInNote").value;
}

export function readDailyCloseInput() {
  return {
    reflection: element("dailyCloseReflection").value,
    nextStep: element("dailyCloseNextStep").value,
  };
}

export function readProgressReportInput() {
  return {
    period: element("progressReportPeriod").value,
    anchorDate: element("progressReportAnchor").value,
  };
}

export function bindDailyFocusView(handlers) {
  const listeners = [];
  function listen(target, type, handler) {
    target.addEventListener(type, handler);
    listeners.push({ handler, target, type });
  }
  listen(element("saveDailyFocusButton"), "click", handlers.onSavePlan);
  listen(element("startDailyFocusButton"), "click", handlers.onStartFocus);
  listen(
    element("endDailyFocusRunButton"),
    "click",
    handlers.onEndCurrentRun,
  );
  for (const id of ["dailyFocusTodoSelect", "dailyFocusTargetSessions"]) {
    listen(element(id), "change", () => {
      handlers.onPlanDraftChange?.();
    });
  }
  listen(element("focusCheckInCard"), "click", (event) => {
    const button = event.target.closest("button[data-focus-check-in]");
    if (button) handlers.onCheckIn(button.dataset.focusCheckIn);
  });
  listen(
    element("closeDailyFocusButton"),
    "click",
    handlers.onCloseDay,
  );
  listen(
    element("progressReportPeriod"),
    "change",
    handlers.onReportChange,
  );
  listen(
    element("progressReportAnchor"),
    "change",
    handlers.onReportChange,
  );
  return () => {
    for (const { handler, target, type } of listeners) {
      target.removeEventListener?.(type, handler);
    }
    listeners.length = 0;
  };
}

export function renderDailyFocusView(model) {
  const plan = model.today.plan;
  const close = model.today.close;
  const currentRun = model.today.currentRun ?? null;
  const planMutationId =
    `${model.timezone}\u0000${model.localDate}\u0000` +
    (plan?.mutationId ?? "");
  element("dailyFocusDate").textContent =
    `${formatDate(model.localDate)} · ${model.timezone}`;
  renderTodoCandidates(
    model.candidates,
    currentRun ?? plan,
    planMutationId,
  );

  const planInput = element("dailyFocusNextAction");
  if (planInput.dataset.planMutationId !== planMutationId) {
    planInput.value = plan?.nextAction ?? "";
    element("dailyFocusTargetSessions").value = String(
      plan?.targetSessions ?? 1,
    );
    planInput.dataset.planMutationId = planMutationId;
  }
  const planClosed = close !== null;
  const autoRunActive = model.autoRunActive === true;
  const autoRunAwaitingBreak =
    autoRunActive && model.autoRunAwaitingBreak === true;
  const activityActive = model.focusActive || autoRunActive;
  const runPending = currentRun !== null;
  const planSelectionLocked = planClosed || autoRunActive || runPending;
  const selectedBatchSessions = Number(
    element("dailyFocusTargetSessions").value,
  );
  const nextBatchSessions =
    Number.isSafeInteger(selectedBatchSessions) &&
    selectedBatchSessions >= 1 &&
    selectedBatchSessions <= 4
      ? selectedBatchSessions
      : plan?.targetSessions ?? 1;
  const selectedTodoId = Number(element("dailyFocusTodoSelect").value);
  const planTodoAvailable = model.candidates.some(
    (todo) => todo.id === selectedTodoId,
  );
  const completedFullSessions = model.today.plannedSessions;
  const currentRunCompleted =
    currentRun === null ? 0 : currentRun.completedSessions;
  const remainingSessions =
    currentRun === null
      ? 0
      : Math.max(0, currentRun.targetSessions - currentRunCompleted);
  const metFullTarget =
    model.today.targetSessions > 0 &&
    completedFullSessions >= model.today.targetSessions;
  element("dailyFocusTodoSelect").disabled = planSelectionLocked;
  planInput.disabled = planClosed;
  element("dailyFocusTargetSessions").disabled = planSelectionLocked;
  element("saveDailyFocusButton").disabled = planClosed;
  element("saveDailyFocusButton").textContent =
    autoRunActive || runPending
      ? "Lưu thay đổi mục tiêu"
      : "Lưu trọng tâm cho lần kế tiếp";
  element("startDailyFocusButton").disabled =
    planClosed ||
    autoRunActive ||
    plan === null ||
    !planTodoAvailable ||
    model.focusActive;
  element("startDailyFocusButton").textContent = autoRunActive
    ? "Chuỗi Pomodoro đang tự chạy"
    : model.focusActive
      ? "Phần tập trung đang hoạt động"
      : currentRun !== null
        ? `Tiếp tục ${remainingSessions} phiên còn lại`
        : metFullTarget
          ? `Chạy thêm ${nextBatchSessions} phiên`
          : plan === null
            ? "Bắt đầu chuỗi Pomodoro"
            : `Bắt đầu ${nextBatchSessions} phiên tự động`;
  const endRunButton = element("endDailyFocusRunButton");
  endRunButton.hidden = currentRun === null || planClosed;
  endRunButton.disabled = activityActive;
  endRunButton.textContent = activityActive
    ? "Dừng Pomodoro trước khi kết thúc đợt"
    : "Kết thúc đợt dở";
  element("dailyFocusSummary").textContent =
    plan === null
      ? "Chưa chọn trọng tâm cho hôm nay."
      : `${plan.todoTitle}: ${plan.nextAction} · ` +
        (model.today.targetSessions > 0
          ? `${completedFullSessions}/${model.today.targetSessions} phiên theo kế hoạch hoàn chỉnh`
          : `chưa bắt đầu · lần kế tiếp ${nextBatchSessions} phiên`) +
        (currentRun !== null
          ? ` · đợt hiện tại còn ${remainingSessions}/${currentRun.targetSessions} phiên`
          : "") +
        (currentRun !== null && !planTodoAvailable
          ? " · Việc không còn trong danh sách đang làm; có thể kết thúc đợt dở để chọn việc khác"
          : "") +
        (model.today.endedRuns > 0
          ? ` · đã kết thúc sớm ${model.today.endedRuns} đợt, ` +
            `bỏ ${model.today.abandonedSessions} phiên chưa làm`
          : "") +
        (model.today.sessions !== model.today.plannedSessions
          ? ` · ${model.today.sessions} lượt tập trung tổng`
          : "") +
        (autoRunAwaitingBreak
          ? " · đang nghỉ để hoàn tất phiên hiện tại"
          : metFullTarget
            ? " · đã hoàn tất các đợt đã lên kế hoạch"
            : "") +
        (autoRunActive ? " · chuỗi tự động đang chạy" : "") +
        (planClosed ? " · ngày đã đóng" : "");
  element("dailyFocusStatus").textContent = model.status.daily;

  const checkIn = model.pendingCredit;
  const checkInCard = element("focusCheckInCard");
  checkInCard.hidden = checkIn === null;
  if (checkIn !== null) {
    element("focusCheckInSummary").textContent =
      `${formatDate(checkIn.localDate)}: bạn đã hoàn thành ` +
      `${formatMinutes(checkIn.durationSeconds)} phút` +
      (checkIn.todoTitle ? ` cho “${checkIn.todoTitle}”` : "") +
      ". Kết quả phiên này thế nào?";
    const note = element("focusCheckInNote");
    if (note.dataset.phaseId !== checkIn.id) {
      note.value = "";
      note.dataset.phaseId = checkIn.id;
      if (
        !autoRunActive &&
        checkInCard.closest(".panel")?.classList.contains("active")
      ) {
        element("focusCheckInHeading").focus();
      }
    }
    const canRequestCompletion =
      checkIn.todoId !== null &&
      model.candidates.some((todo) => todo.id === checkIn.todoId);
    element("requestTodoCompletionButton").hidden =
      checkIn.todoId === null;
    element("requestTodoCompletionButton").disabled =
      !canRequestCompletion;
  }
  element("focusCheckInStatus").textContent = model.status.checkIn;

  element("dailyCloseSummary").textContent =
    close === null
      ? plan === null
        ? "Hãy lưu trọng tâm hôm nay trước khi đóng ngày."
        : `${model.today.sessions} phiên · ` +
          `${formatMinutes(model.today.durationSeconds)} phút · ` +
          `${model.today.checkedIn} check-in`
      : `Đã đóng ngày: ${close.reflection}` +
        (close.nextStep ? ` · Bước tiếp theo: ${close.nextStep}` : "");
  const reflection = element("dailyCloseReflection");
  const nextStep = element("dailyCloseNextStep");
  if (reflection.dataset.localDate !== model.localDate || close !== null) {
    reflection.value = close?.reflection ?? "";
    nextStep.value = close?.nextStep ?? "";
    reflection.dataset.localDate = model.localDate;
  }
  reflection.disabled = close !== null;
  nextStep.disabled = close !== null;
  element("closeDailyFocusButton").disabled =
    plan === null || close !== null || activityActive;
  element("closeDailyFocusButton").textContent =
    close !== null
      ? "Ngày đã đóng"
      : autoRunActive
        ? "Hãy dừng chuỗi Pomodoro trước"
        : model.focusActive
          ? "Hãy kết thúc phần tập trung trước"
          : "Đóng ngày";
  element("dailyCloseStatus").textContent = model.status.close;

  element("progressReportPeriod").value = model.reportPeriod;
  element("progressReportAnchor").value = model.reportAnchor;
  renderReport(model.report);
  element("progressReportStatus").textContent = model.status.report;
}

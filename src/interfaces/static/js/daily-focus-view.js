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
    ? "Chọn một Todo active"
    : "Chưa có Todo active";
  select.replaceChildren(placeholder);
  for (const todo of candidates) select.appendChild(todoOption(todo));
  if (
    plan !== null &&
    !candidates.some((todo) => todo.id === plan.todoId)
  ) {
    const unavailable = document.createElement("option");
    unavailable.value = String(plan.todoId);
    unavailable.textContent =
      `${plan.todoTitle} (#${plan.todoId}) — không còn active`;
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
    metric("phiên focus", report.sessions),
    metric("phút tập trung", formatMinutes(report.durationSeconds)),
    metric("ngày có focus", report.activeDays),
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
  element("saveDailyFocusButton").addEventListener(
    "click",
    handlers.onSavePlan,
  );
  element("startDailyFocusButton").addEventListener(
    "click",
    handlers.onStartFocus,
  );
  element("focusCheckInCard").addEventListener("click", (event) => {
    const button = event.target.closest("button[data-focus-check-in]");
    if (button) handlers.onCheckIn(button.dataset.focusCheckIn);
  });
  element("closeDailyFocusButton").addEventListener(
    "click",
    handlers.onCloseDay,
  );
  element("progressReportPeriod").addEventListener(
    "change",
    handlers.onReportChange,
  );
  element("progressReportAnchor").addEventListener(
    "change",
    handlers.onReportChange,
  );
}

export function renderDailyFocusView(model) {
  const plan = model.today.plan;
  const close = model.today.close;
  const planMutationId =
    `${model.timezone}\u0000${model.localDate}\u0000` +
    (plan?.mutationId ?? "");
  element("dailyFocusDate").textContent =
    `${formatDate(model.localDate)} · ${model.timezone}`;
  renderTodoCandidates(model.candidates, plan, planMutationId);

  const planInput = element("dailyFocusNextAction");
  if (planInput.dataset.planMutationId !== planMutationId) {
    planInput.value = plan?.nextAction ?? "";
    element("dailyFocusTargetSessions").value = String(
      plan?.targetSessions ?? 1,
    );
    planInput.dataset.planMutationId = planMutationId;
  }
  const planClosed = close !== null;
  const planTodoAvailable =
    plan !== null &&
    model.candidates.some((todo) => todo.id === plan.todoId);
  element("dailyFocusTodoSelect").disabled = planClosed;
  planInput.disabled = planClosed;
  element("dailyFocusTargetSessions").disabled = planClosed;
  element("saveDailyFocusButton").disabled = planClosed;
  element("startDailyFocusButton").disabled =
    planClosed ||
    plan === null ||
    !planTodoAvailable ||
    model.focusActive;
  element("startDailyFocusButton").textContent = model.focusActive
    ? "Phiên focus đang hoạt động"
    : "Bắt đầu focus";
  element("dailyFocusSummary").textContent =
    plan === null
      ? "Chưa chọn trọng tâm cho hôm nay."
      : `${plan.todoTitle}: ${plan.nextAction} · ` +
        `${model.today.plannedSessions}/${plan.targetSessions} phiên trọng tâm` +
        (model.today.sessions !== model.today.plannedSessions
          ? ` · ${model.today.sessions} phiên tổng`
          : "") +
        (model.today.metTarget ? " · đã đạt mục tiêu nhẹ" : "") +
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
      if (checkInCard.closest(".panel")?.classList.contains("active")) {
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
    plan === null || close !== null || model.focusActive;
  element("closeDailyFocusButton").textContent =
    close !== null
      ? "Ngày đã đóng"
      : model.focusActive
        ? "Hãy kết thúc phiên focus trước"
        : "Đóng ngày";
  element("dailyCloseStatus").textContent = model.status.close;

  element("progressReportPeriod").value = model.reportPeriod;
  element("progressReportAnchor").value = model.reportAnchor;
  renderReport(model.report);
  element("progressReportStatus").textContent = model.status.report;
}

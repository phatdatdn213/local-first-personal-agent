import {
  DAILY_FOCUS_OUTCOME_VALUES,
  MAX_CHECK_IN_NOTE_LENGTH,
  MAX_NEXT_ACTION_LENGTH,
  dayKey,
  localDateForTimestamp,
  normalizeClose,
  normalizeDailyFocusState,
  normalizePhaseCredit,
  normalizePlan,
  normalizePlanRun,
  normalizedId,
  normalizedText,
  normalizedTimestamp,
  normalizedTimezone,
  parsedTodoId,
} from "./daily-focus-state-normalization.js";
import {
  findDailyFocusDay,
  runProgressForDay,
} from "./daily-focus-state-reporting.js";

export function allocateDailyFocusRun(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const timezone = normalizedTimezone(details?.timezone);
  const localDate =
    timezone === null ? null : localDateForTimestamp(now, timezone);
  const day =
    localDate === null
      ? null
      : findDailyFocusDay(normalized, localDate, timezone, now);
  if (day === null) {
    return {
      state: normalized,
      changed: false,
      reason: "missing_plan",
      run: null,
    };
  }
  if (day.close !== null) {
    return {
      state: normalized,
      changed: false,
      reason: "day_closed",
      run: null,
    };
  }
  const incomplete = runProgressForDay(normalized, day).find(
    (run) => run.remainingSessions > 0,
  );
  if (incomplete) {
    return {
      state: normalized,
      changed: false,
      reason: "run_incomplete",
      run: incomplete,
    };
  }
  const run = normalizePlanRun(
    {
      id: details?.id,
      todoId: day.plan.todoId,
      todoTitle: day.plan.todoTitle,
      targetSessions: day.plan.targetSessions,
      createdAt: now,
    },
    timezone,
    localDate,
    now,
  );
  if (run === null) {
    return {
      state: normalized,
      changed: false,
      reason: "invalid_run",
      run: null,
    };
  }
  if (day.runs.some((candidate) => candidate.id === run.id)) {
    return {
      state: normalized,
      changed: false,
      reason: "duplicate_run",
      run: null,
    };
  }
  const days = normalized.days.map((candidate) =>
    dayKey(candidate) === dayKey(day)
      ? { ...candidate, runs: [...candidate.runs, run] }
      : candidate,
  );
  const nextState = normalizeDailyFocusState(
    { ...normalized, days },
    now,
  );
  return {
    state: nextState,
    changed: true,
    reason: "allocated",
    run: {
      ...run,
      completedSessions: 0,
      remainingSessions: run.targetSessions,
    },
  };
}
export function endIncompleteDailyFocusRun(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const timezone = normalizedTimezone(details?.timezone);
  const localDate =
    timezone === null ? null : localDateForTimestamp(now, timezone);
  const day =
    localDate === null
      ? null
      : findDailyFocusDay(normalized, localDate, timezone, now);
  if (day === null) {
    return { state: normalized, changed: false, reason: "missing_plan" };
  }
  if (day.close !== null) {
    return { state: normalized, changed: false, reason: "day_closed" };
  }
  if (details?.activeFocus === true) {
    return { state: normalized, changed: false, reason: "focus_active" };
  }
  const runId = normalizedId(details?.runId);
  const endId = normalizedId(details?.id);
  if (runId === null || endId === null) {
    return { state: normalized, changed: false, reason: "invalid_run" };
  }
  const progress = runProgressForDay(normalized, day).find(
    (run) => run.id === runId,
  );
  if (progress === undefined) {
    return { state: normalized, changed: false, reason: "run_missing" };
  }
  if (progress.end !== null) {
    return { state: normalized, changed: false, reason: "run_already_ended" };
  }
  if (progress.remainingSessions === 0) {
    return { state: normalized, changed: false, reason: "run_complete" };
  }

  const days = normalized.days.map((candidate) =>
    dayKey(candidate) === dayKey(day)
      ? {
          ...candidate,
          runs: candidate.runs.map((run) =>
            run.id === runId
              ? { ...run, end: { id: endId, endedAt: now } }
              : run,
          ),
        }
      : candidate,
  );
  const nextState = normalizeDailyFocusState(
    { ...normalized, days },
    now,
  );
  return {
    state: nextState,
    changed: true,
    reason: "run_ended",
    run: runProgressForDay(
      nextState,
      findDailyFocusDay(nextState, localDate, timezone, now),
    ).find((run) => run.id === runId) ?? null,
  };
}

export function updateDailyFocusNextAction(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const timezone = normalizedTimezone(details?.timezone);
  const localDate =
    timezone === null ? null : localDateForTimestamp(now, timezone);
  const day =
    localDate === null
      ? null
      : findDailyFocusDay(normalized, localDate, timezone, now);
  if (day === null) {
    return { state: normalized, changed: false, reason: "missing_plan" };
  }
  if (day.close !== null) {
    return { state: normalized, changed: false, reason: "day_closed" };
  }
  const plan = normalizePlan(
    {
      ...day.plan,
      nextAction: details?.nextAction,
      updatedAt: now,
      mutationId: details?.mutationId,
    },
    now,
  );
  if (plan === null) {
    return { state: normalized, changed: false, reason: "invalid_plan" };
  }
  const days = normalized.days.map((candidate) =>
    dayKey(candidate) === dayKey(day) ? { ...candidate, plan } : candidate,
  );
  return {
    state: normalizeDailyFocusState({ ...normalized, days }, now),
    changed: true,
    reason: "saved",
  };
}

export function setDailyFocusPlan(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const timezone = normalizedTimezone(details?.timezone);
  const localDate =
    timezone === null ? null : localDateForTimestamp(now, timezone);
  const existing =
    localDate === null
      ? null
      : findDailyFocusDay(normalized, localDate, timezone, now);
  if (existing !== null && existing.close !== null) {
    return { state: normalized, changed: false, reason: "day_closed" };
  }
  if (
    existing !== null &&
    runProgressForDay(normalized, existing).some(
      (run) => run.remainingSessions > 0,
    )
  ) {
    return { state: normalized, changed: false, reason: "run_incomplete" };
  }
  const plan = normalizePlan(
    {
      todoId: parsedTodoId(details?.todoId),
      todoTitle: details?.todoTitle,
      nextAction: details?.nextAction,
      targetSessions: details?.targetSessions,
      createdAt: existing?.plan.createdAt ?? now,
      updatedAt: now,
      mutationId: details?.mutationId,
    },
    now,
  );
  if (timezone === null || localDate === null || plan === null) {
    return { state: normalized, changed: false, reason: "invalid_plan" };
  }
  const days = normalized.days.filter(
    (day) => dayKey(day) !== `${timezone}\u0000${localDate}`,
  );
  const nextState = normalizeDailyFocusState(
    {
      ...normalized,
      days: [
        {
          localDate,
          timezone,
          plan,
          runs: existing?.runs ?? [],
          close: null,
        },
        ...days,
      ],
    },
    now,
  );
  return { state: nextState, changed: true, reason: "saved" };
}

export function recordDailyFocusCompletion(
  state,
  record,
  timezone,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const zone = normalizedTimezone(timezone);
  const completedAt = normalizedTimestamp(record?.completedAt, now);
  const localDate =
    zone === null || completedAt === null
      ? null
      : localDateForTimestamp(completedAt, zone);
  const credit = normalizePhaseCredit(
    {
      id: record?.id,
      localDate,
      timezone: zone,
      todoId: record?.todoId,
      todoTitle: record?.todoTitle,
      planRunId: record?.automationRunId,
      breakCompletedAt: null,
      breakPhaseId: null,
      startedAt: record?.startedAt,
      completedAt,
      durationSeconds: record?.durationSeconds,
      outcome: null,
      note: "",
      checkedInAt: null,
    },
    now,
  );
  if (credit === null) {
    return { state: normalized, changed: false, reason: "invalid_phase" };
  }
  if (normalized.phaseCredits.some((item) => item.id === credit.id)) {
    return { state: normalized, changed: false, reason: "duplicate_phase" };
  }
  const day = findDailyFocusDay(
    normalized,
    credit.localDate,
    credit.timezone,
    now,
  );
  if (
    day !== null &&
    day.close !== null &&
    credit.completedAt > day.close.closedAt
  ) {
    return { state: normalized, changed: false, reason: "day_closed" };
  }
  return {
    state: normalizeDailyFocusState(
      {
        ...normalized,
        phaseCredits: [credit, ...normalized.phaseCredits],
      },
      now,
    ),
    changed: true,
    reason: "credited",
  };
}

export function completeDailyFocusRunBreak(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const planRunId = normalizedId(details?.planRunId);
  const breakPhaseId = normalizedId(details?.breakPhaseId);
  const completedAt = normalizedTimestamp(details?.completedAt, now);
  if (
    planRunId === null ||
    breakPhaseId === null ||
    completedAt === null
  ) {
    return {
      state: normalized,
      changed: false,
      reason: "invalid_break_completion",
    };
  }
  if (
    normalized.phaseCredits.some(
      (credit) => credit.breakPhaseId === breakPhaseId,
    )
  ) {
    return {
      state: normalized,
      changed: false,
      reason: "duplicate_break",
    };
  }

  const dayByKey = new Map(
    normalized.days.map((day) => [dayKey(day), day]),
  );
  const candidates = normalized.phaseCredits
    .filter((credit) => {
      if (
        credit.planRunId !== planRunId ||
        credit.breakCompletedAt !== null ||
        credit.completedAt > completedAt ||
        localDateForTimestamp(completedAt, credit.timezone) !== credit.localDate
      ) {
        return false;
      }
      const day = dayByKey.get(dayKey(credit));
      const run = day?.runs.find(
        (candidate) =>
          candidate.id === planRunId &&
          candidate.todoId === credit.todoId,
      );
      return (
        run !== undefined &&
        (run.end === null ||
          run.end.reason === "concurrent" ||
          completedAt <= run.end.endedAt) &&
        (day.close === null || completedAt <= day.close.closedAt)
      );
    })
    .sort(
      (first, second) =>
        second.completedAt - first.completedAt ||
        first.id.localeCompare(second.id),
    );
  const credit = candidates[0] ?? null;
  if (credit === null) {
    return {
      state: normalized,
      changed: false,
      reason: "missing_focus_credit",
    };
  }

  const phaseCredits = normalized.phaseCredits.map((candidate) =>
    candidate.id === credit.id
      ? { ...candidate, breakCompletedAt: completedAt, breakPhaseId }
      : candidate,
  );
  return {
    state: normalizeDailyFocusState(
      { ...normalized, phaseCredits },
      now,
    ),
    changed: true,
    reason: "break_completed",
  };
}

export function checkInDailyFocusCompletion(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const phaseId = normalizedId(details?.phaseId);
  const outcome = DAILY_FOCUS_OUTCOME_VALUES.has(details?.outcome)
    ? details.outcome
    : null;
  const note = normalizedText(
    details?.note,
    MAX_CHECK_IN_NOTE_LENGTH,
  );
  const index = normalized.phaseCredits.findIndex(
    (credit) => credit.id === phaseId,
  );
  if (phaseId === null || outcome === null || note === null || index < 0) {
    return { state: normalized, changed: false, reason: "invalid_check_in" };
  }
  if (normalized.phaseCredits[index].outcome !== null) {
    return { state: normalized, changed: false, reason: "already_checked_in" };
  }
  const phaseCredits = [...normalized.phaseCredits];
  phaseCredits[index] = {
    ...phaseCredits[index],
    outcome,
    note,
    checkedInAt: now,
  };
  return {
    state: normalizeDailyFocusState(
      { ...normalized, phaseCredits },
      now,
    ),
    changed: true,
    reason: "checked_in",
  };
}

export function closeDailyFocusDay(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const timezone = normalizedTimezone(details?.timezone);
  const localDate =
    timezone === null ? null : localDateForTimestamp(now, timezone);
  const index = normalized.days.findIndex(
    (day) =>
      day.timezone === timezone && day.localDate === localDate,
  );
  if (index < 0) {
    return { state: normalized, changed: false, reason: "missing_plan" };
  }
  if (normalized.days[index].close !== null) {
    return { state: normalized, changed: false, reason: "already_closed" };
  }
  if (details?.activeFocus === true) {
    return { state: normalized, changed: false, reason: "focus_active" };
  }
  const hasPendingCheckIns = normalized.phaseCredits.some(
    (credit) =>
      credit.timezone === timezone &&
      credit.localDate === localDate &&
      credit.outcome === null,
  );
  if (hasPendingCheckIns) {
    return {
      state: normalized,
      changed: false,
      reason: "pending_check_ins",
    };
  }
  const close = normalizeClose(
    {
      id: details?.id,
      closedAt: now,
      reflection: details?.reflection,
      nextStep: details?.nextStep,
    },
    now,
  );
  if (close === null) {
    return { state: normalized, changed: false, reason: "invalid_close" };
  }
  const days = [...normalized.days];
  days[index] = { ...days[index], close };
  return {
    state: normalizeDailyFocusState({ ...normalized, days }, now),
    changed: true,
    reason: "closed",
  };
}

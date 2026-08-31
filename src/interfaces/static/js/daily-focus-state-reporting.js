import { normalizeDailyFocusState } from "./daily-focus-state-normalization.js";

export function findDailyFocusDay(state, localDate, timezone, now = Date.now()) {
  const normalized = normalizeDailyFocusState(state, now);
  return (
    normalized.days.find(
      (day) =>
        day.localDate === localDate && day.timezone === timezone,
    ) ?? null
  );
}
export function runProgressForDay(state, day) {
  if (day === null) return [];
  return day.runs.map((run) => {
    const creditedSessions = state.phaseCredits.filter(
      (credit) =>
        credit.localDate === day.localDate &&
        credit.timezone === day.timezone &&
        credit.planRunId === run.id &&
        credit.todoId === run.todoId &&
        credit.breakCompletedAt !== null &&
        (run.end === null || credit.breakCompletedAt <= run.end.endedAt),
    ).length;
    const completedSessions = Math.min(
      run.targetSessions,
      creditedSessions,
    );
    const endedEarly =
      run.end !== null && completedSessions < run.targetSessions;
    return {
      ...run,
      completedSessions,
      effectiveTargetSessions:
        run.end === null ? run.targetSessions : completedSessions,
      remainingSessions:
        run.end === null ? run.targetSessions - completedSessions : 0,
      endedEarly,
      abandonedSessions: endedEarly
        ? run.targetSessions - completedSessions
        : 0,
    };
  });
}

export function findIncompleteDailyFocusRun(
  state,
  localDate,
  timezone,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const day = findDailyFocusDay(normalized, localDate, timezone, now);
  return (
    runProgressForDay(normalized, day).find(
      (run) => run.remainingSessions > 0,
    ) ?? null
  );
}

export function pendingDailyFocusCredit(
  state,
  localDate,
  timezone,
  now = Date.now(),
) {
  return (
    normalizeDailyFocusState(state, now).phaseCredits.find(
      (credit) =>
        credit.localDate === localDate &&
        credit.timezone === timezone &&
        credit.outcome === null,
    ) ?? null
  );
}

export function oldestPendingDailyFocusCredit(state, now = Date.now()) {
  const pending = normalizeDailyFocusState(state, now).phaseCredits.filter(
    (credit) => credit.outcome === null,
  );
  return pending.length ? pending[pending.length - 1] : null;
}

export function summarizeDailyFocusDay(
  state,
  localDate,
  timezone,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const day = findDailyFocusDay(normalized, localDate, timezone, now);
  const credits = normalized.phaseCredits.filter(
    (credit) =>
      credit.localDate === localDate && credit.timezone === timezone,
  );
  const sessions = credits.length;
  const runProgress = runProgressForDay(normalized, day);
  const targetSessions = runProgress.reduce(
    (total, run) => total + run.effectiveTargetSessions,
    0,
  );
  const plannedSessions = runProgress.reduce(
    (total, run) => total + run.completedSessions,
    0,
  );
  const currentRun =
    runProgress.find((run) => run.remainingSessions > 0) ?? null;
  return {
    localDate,
    timezone,
    plan: day?.plan ?? null,
    close: day?.close ?? null,
    sessions,
    plannedSessions,
    targetSessions,
    currentRun,
    runs: runProgress,
    endedRuns: runProgress.filter((run) => run.endedEarly).length,
    abandonedSessions: runProgress.reduce(
      (total, run) => total + run.abandonedSessions,
      0,
    ),
    durationSeconds: credits.reduce(
      (total, credit) => total + credit.durationSeconds,
      0,
    ),
    checkedIn: credits.filter((credit) => credit.outcome !== null).length,
    pendingCheckIns: credits.filter((credit) => credit.outcome === null)
      .length,
    metTarget:
      targetSessions > 0 && plannedSessions >= targetSessions,
  };
}

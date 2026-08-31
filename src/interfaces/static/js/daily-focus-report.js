import {
  DAILY_FOCUS_OUTCOMES,
  normalizeDailyFocusState,
} from "./daily-focus-state.js";

const MILLISECONDS_PER_DAY = 24 * 60 * 60 * 1000;
const PERIODS = new Set(["week", "month"]);

function parseLocalDate(value) {
  if (typeof value !== "string") return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const timestamp = Date.UTC(year, month - 1, day);
  const parsed = new Date(timestamp);
  if (
    parsed.getUTCFullYear() !== year ||
    parsed.getUTCMonth() !== month - 1 ||
    parsed.getUTCDate() !== day
  ) {
    return null;
  }
  return { year, month, day, timestamp };
}

function formatLocalDate(timestamp) {
  const date = new Date(timestamp);
  return [
    String(date.getUTCFullYear()).padStart(4, "0"),
    String(date.getUTCMonth() + 1).padStart(2, "0"),
    String(date.getUTCDate()).padStart(2, "0"),
  ].join("-");
}

function addCalendarDays(localDate, days) {
  const parsed = parseLocalDate(localDate);
  return parsed
    ? formatLocalDate(parsed.timestamp + days * MILLISECONDS_PER_DAY)
    : null;
}

export function dailyFocusPeriodBounds(period, anchorDate) {
  if (!PERIODS.has(period)) return null;
  const anchor = parseLocalDate(anchorDate);
  if (anchor === null) return null;
  if (period === "month") {
    const startDate = formatLocalDate(
      Date.UTC(anchor.year, anchor.month - 1, 1),
    );
    const endDateExclusive = formatLocalDate(
      Date.UTC(anchor.year, anchor.month, 1),
    );
    return { period, startDate, endDateExclusive };
  }
  const weekday = new Date(anchor.timestamp).getUTCDay();
  const daysSinceMonday = (weekday + 6) % 7;
  const startDate = addCalendarDays(anchorDate, -daysSinceMonday);
  return {
    period,
    startDate,
    endDateExclusive: addCalendarDays(startDate, 7),
  };
}

function emptyOutcomes() {
  return {
    [DAILY_FOCUS_OUTCOMES.progress]: 0,
    [DAILY_FOCUS_OUTCOMES.blocked]: 0,
    [DAILY_FOCUS_OUTCOMES.continue]: 0,
    [DAILY_FOCUS_OUTCOMES.completionRequested]: 0,
  };
}

function dateInBounds(localDate, bounds) {
  return (
    localDate >= bounds.startDate &&
    localDate < bounds.endDateExclusive
  );
}

function plannedProgress(day, credits) {
  if (day === null) {
    return {
      plannedSessions: 0,
      targetSessions: 0,
      endedRuns: 0,
      abandonedSessions: 0,
    };
  }
  let plannedSessions = 0;
  let targetSessions = 0;
  let endedRuns = 0;
  let abandonedSessions = 0;
  for (const run of day.runs) {
    const credited = credits.filter(
      (credit) =>
        credit.planRunId === run.id &&
        credit.todoId === run.todoId &&
        credit.breakCompletedAt !== null &&
        (run.end === null || credit.breakCompletedAt <= run.end.endedAt),
    ).length;
    const completed = Math.min(run.targetSessions, credited);
    plannedSessions += completed;
    targetSessions += run.end === null ? run.targetSessions : completed;
    if (run.end !== null && completed < run.targetSessions) {
      endedRuns += 1;
      abandonedSessions += run.targetSessions - completed;
    }
  }
  return {
    plannedSessions,
    targetSessions,
    endedRuns,
    abandonedSessions,
  };
}

export function aggregateDailyFocusReport(
  state,
  { period, anchorDate, timezone, now = Date.now() },
) {
  const bounds = dailyFocusPeriodBounds(period, anchorDate);
  if (bounds === null || typeof timezone !== "string" || !timezone) {
    return null;
  }
  const normalized = normalizeDailyFocusState(state, now);
  const days = normalized.days.filter(
    (day) =>
      day.timezone === timezone && dateInBounds(day.localDate, bounds),
  );
  const credits = normalized.phaseCredits.filter(
    (credit) =>
      credit.timezone === timezone &&
      dateInBounds(credit.localDate, bounds),
  );
  const dayKeys = new Set([
    ...days.map((day) => day.localDate),
    ...credits.map((credit) => credit.localDate),
  ]);
  const focusDayKeys = new Set(
    credits.map((credit) => credit.localDate),
  );
  const outcomes = emptyOutcomes();
  for (const credit of credits) {
    if (credit.outcome !== null) outcomes[credit.outcome] += 1;
  }

  const breakdown = [...dayKeys]
    .sort((left, right) => right.localeCompare(left))
    .map((localDate) => {
      const day = days.find((item) => item.localDate === localDate) ?? null;
      const dayCredits = credits.filter(
        (credit) => credit.localDate === localDate,
      );
      const progress = plannedProgress(day, dayCredits);
      const dayOutcomes = emptyOutcomes();
      for (const credit of dayCredits) {
        if (credit.outcome !== null) {
          dayOutcomes[credit.outcome] += 1;
        }
      }
      const sessions = dayCredits.length;
      return {
        localDate,
        todoTitle: day?.plan.todoTitle ?? null,
        nextAction: day?.plan.nextAction ?? null,
        sessions,
        plannedSessions: progress.plannedSessions,
        durationSeconds: dayCredits.reduce(
          (total, credit) => total + credit.durationSeconds,
          0,
        ),
        targetSessions: progress.targetSessions,
        endedRuns: progress.endedRuns,
        abandonedSessions: progress.abandonedSessions,
        metTarget:
          progress.targetSessions > 0 &&
          progress.plannedSessions >= progress.targetSessions,
        checkedIn: dayCredits.filter(
          (credit) => credit.outcome !== null,
        ).length,
        pendingCheckIns: dayCredits.filter(
          (credit) => credit.outcome === null,
        ).length,
        outcomes: dayOutcomes,
        closed: day?.close !== null && day !== null,
        reflection: day?.close?.reflection ?? null,
      };
    });

  return {
    ...bounds,
    timezone,
    plannedDays: days.length,
    activeDays: focusDayKeys.size,
    closedDays: days.filter((day) => day.close !== null).length,
    goalMetDays: breakdown.filter((day) => day.metTarget).length,
    targetSessions: breakdown.reduce(
      (total, day) => total + day.targetSessions,
      0,
    ),
    endedRuns: breakdown.reduce(
      (total, day) => total + day.endedRuns,
      0,
    ),
    abandonedSessions: breakdown.reduce(
      (total, day) => total + day.abandonedSessions,
      0,
    ),
    sessions: credits.length,
    durationSeconds: credits.reduce(
      (total, credit) => total + credit.durationSeconds,
      0,
    ),
    checkedIn: credits.filter((credit) => credit.outcome !== null).length,
    pendingCheckIns: credits.filter(
      (credit) => credit.outcome === null,
    ).length,
    outcomes,
    breakdown,
  };
}

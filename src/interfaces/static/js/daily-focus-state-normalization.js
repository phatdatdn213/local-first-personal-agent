export const LEGACY_DAILY_FOCUS_STORAGE_KEY = "tro-li-daily-focus-loop-v1";
export const COMPAT_DAILY_FOCUS_STORAGE_KEY = "tro-li-daily-focus-loop-v2";
export const PREVIOUS_DAILY_FOCUS_STORAGE_KEY = "tro-li-daily-focus-loop-v3";
export const DAILY_FOCUS_STORAGE_KEY = "tro-li-daily-focus-loop-v4";
export const DAILY_FOCUS_STATE_VERSION = 4;
export const DAILY_FOCUS_RETENTION_DAYS = 400;
export const DAILY_FOCUS_PHASE_LIMIT = 2_000;
export const DAILY_FOCUS_DAY_LIMIT = 800;
export const DAILY_FOCUS_RUN_LIMIT_PER_DAY = 2_000;

export const DAILY_FOCUS_OUTCOMES = Object.freeze({
  progress: "progress",
  blocked: "blocked",
  continue: "continue",
  completionRequested: "completion_requested",
});

export const DAILY_FOCUS_OUTCOME_VALUES = new Set(Object.values(DAILY_FOCUS_OUTCOMES));
const MILLISECONDS_PER_DAY = 24 * 60 * 60 * 1000;
const FUTURE_TOLERANCE_MS = 5 * 60 * 1000;
const MAX_TIMESTAMP_AGE_MS =
  (DAILY_FOCUS_RETENTION_DAYS + 2) * MILLISECONDS_PER_DAY;
const MAX_ID_LENGTH = 128;
const MAX_TIMEZONE_LENGTH = 64;
const MAX_TITLE_LENGTH = 256;
export const MAX_NEXT_ACTION_LENGTH = 500;
const MAX_REFLECTION_LENGTH = 1_000;
export const MAX_CHECK_IN_NOTE_LENGTH = 500;
const MIN_TARGET_SESSIONS = 1;
const MAX_TARGET_SESSIONS = 4;
const MIN_FOCUS_SECONDS = 60;
const MAX_FOCUS_SECONDS = 180 * 60;

export function normalizedId(value) {
  if (typeof value !== "string") return null;
  const id = value.trim();
  return id && id.length <= MAX_ID_LENGTH ? id : null;
}
function stableTextHash(value) {
  let hash = 2166136261;
  for (const character of value) {
    hash ^= character.codePointAt(0);
    hash = Math.imul(hash, 16777619);
  }
  return (hash >>> 0).toString(36);
}

export function normalizedTodoId(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
    ? value
    : null;
}

export function parsedTodoId(value) {
  if (
    typeof value === "string" &&
    value.trim() !== "" &&
    /^\d+$/.test(value.trim())
  ) {
    return normalizedTodoId(Number(value));
  }
  return normalizedTodoId(value);
}

export function normalizedText(value, maximumLength, { required = false } = {}) {
  if (typeof value !== "string") return required ? null : "";
  const text = value.trim();
  if (!text) return required ? null : "";
  return text.length <= maximumLength ? text : null;
}

export function normalizedTimestamp(value, now) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0 &&
    value <= now + FUTURE_TOLERANCE_MS &&
    value >= now - MAX_TIMESTAMP_AGE_MS
    ? value
    : null;
}

export function normalizedTimezone(value) {
  if (
    typeof value !== "string" ||
    !value.trim() ||
    value.trim().length > MAX_TIMEZONE_LENGTH
  ) {
    return null;
  }
  const timezone = value.trim();
  try {
    new Intl.DateTimeFormat("en-US", { timeZone: timezone }).format(0);
    return timezone;
  } catch (_) {
    return null;
  }
}

function localDateParts(value) {
  if (typeof value !== "string") return null;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const date = new Date(Date.UTC(year, month - 1, day));
  if (
    date.getUTCFullYear() !== year ||
    date.getUTCMonth() !== month - 1 ||
    date.getUTCDate() !== day
  ) {
    return null;
  }
  return { year, month, day };
}

function localDateOrdinal(value) {
  const parts = localDateParts(value);
  return parts
    ? Math.floor(
        Date.UTC(parts.year, parts.month - 1, parts.day) /
          MILLISECONDS_PER_DAY,
      )
    : null;
}

export function localDateForTimestamp(timestamp, timezone) {
  const time = Number(timestamp);
  const zone = normalizedTimezone(timezone);
  if (!Number.isSafeInteger(time) || time <= 0 || zone === null) {
    return null;
  }
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: zone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).formatToParts(new Date(time));
    const values = Object.fromEntries(
      parts
        .filter((part) => part.type !== "literal")
        .map((part) => [part.type, part.value]),
    );
    const localDate = `${values.year}-${values.month}-${values.day}`;
    return localDateParts(localDate) ? localDate : null;
  } catch (_) {
    return null;
  }
}

export function currentBrowserTimezone() {
  const timezone =
    Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  return normalizedTimezone(timezone) ?? "UTC";
}

function localDateIsRetained(localDate, timezone, now) {
  const ordinal = localDateOrdinal(localDate);
  const today = localDateOrdinal(localDateForTimestamp(now, timezone));
  return (
    ordinal !== null &&
    today !== null &&
    ordinal >= today - (DAILY_FOCUS_RETENTION_DAYS - 1) &&
    ordinal <= today
  );
}

function normalizedTargetSessions(value) {
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) &&
    parsed >= MIN_TARGET_SESSIONS &&
    parsed <= MAX_TARGET_SESSIONS
    ? parsed
    : null;
}

function normalizedDuration(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value >= MIN_FOCUS_SECONDS &&
    value <= MAX_FOCUS_SECONDS
    ? value
    : null;
}

export function normalizePlan(value, now) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const todoId = normalizedTodoId(value.todoId);
  const todoTitle = normalizedText(value.todoTitle, MAX_TITLE_LENGTH, {
    required: true,
  });
  const nextAction = normalizedText(
    value.nextAction,
    MAX_NEXT_ACTION_LENGTH,
    { required: true },
  );
  const targetSessions = normalizedTargetSessions(value.targetSessions);
  const createdAt = normalizedTimestamp(value.createdAt, now);
  const updatedAt = normalizedTimestamp(value.updatedAt, now);
  const mutationId = normalizedId(value.mutationId);
  if (
    todoId === null ||
    todoTitle === null ||
    nextAction === null ||
    targetSessions === null ||
    createdAt === null ||
    updatedAt === null ||
    updatedAt < createdAt ||
    mutationId === null
  ) {
    return null;
  }
  return {
    todoId,
    todoTitle,
    nextAction,
    targetSessions,
    createdAt,
    updatedAt,
    mutationId,
  };
}

export function normalizePlanRun(value, timezone, localDate, now) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const id = normalizedId(value.id);
  const todoId = normalizedTodoId(value.todoId);
  const todoTitle = normalizedText(value.todoTitle, MAX_TITLE_LENGTH, {
    required: true,
  });
  const targetSessions = normalizedTargetSessions(value.targetSessions);
  const createdAt = normalizedTimestamp(value.createdAt, now);
  if (
    id === null ||
    todoId === null ||
    todoTitle === null ||
    targetSessions === null ||
    createdAt === null ||
    localDateForTimestamp(createdAt, timezone) !== localDate
  ) {
    return null;
  }
  const endId = normalizedId(value.end?.id);
  const endedAt = normalizedTimestamp(value.end?.endedAt, now);
  const concurrentEnd =
    value.end?.reason === "concurrent" ||
    endId?.startsWith("concurrent-end-") === true;
  const end =
    endId !== null &&
    endedAt !== null &&
    endedAt >= createdAt &&
    localDateForTimestamp(endedAt, timezone) === localDate
      ? {
          id: endId,
          endedAt,
          ...(concurrentEnd ? { reason: "concurrent" } : {}),
        }
      : null;
  return { id, todoId, todoTitle, targetSessions, createdAt, end };
}

function immutablePlanRunRank(run) {
  return JSON.stringify([
    run.createdAt,
    run.todoId,
    run.todoTitle,
    run.targetSessions,
  ]);
}

function compareRunEnd(left, right) {
  if (left.endedAt !== right.endedAt) {
    return left.endedAt - right.endedAt;
  }
  return left.id.localeCompare(right.id);
}

function mergePlanRun(left, right) {
  const base =
    immutablePlanRunRank(left) <= immutablePlanRunRank(right) ? left : right;
  const end = [left.end, right.end]
    .filter((candidate) => candidate !== null)
    .filter((candidate) => candidate.endedAt >= base.createdAt)
    .sort(compareRunEnd)[0] ?? null;
  return { ...base, end };
}

function normalizePlanRuns(value, timezone, localDate, now) {
  const runsById = new Map();
  for (const candidate of Array.isArray(value) ? value : []) {
    const run = normalizePlanRun(candidate, timezone, localDate, now);
    if (run === null) continue;
    const existing = runsById.get(run.id);
    runsById.set(run.id, existing ? mergePlanRun(existing, run) : run);
  }
  return [...runsById.values()]
    .sort(
      (left, right) =>
        left.createdAt - right.createdAt || left.id.localeCompare(right.id),
    )
    .slice(0, DAILY_FOCUS_RUN_LIMIT_PER_DAY);
}

export function normalizeClose(value, now) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const id = normalizedId(value.id);
  const closedAt = normalizedTimestamp(value.closedAt, now);
  const reflection = normalizedText(
    value.reflection,
    MAX_REFLECTION_LENGTH,
    { required: true },
  );
  const nextStep = normalizedText(
    value.nextStep,
    MAX_NEXT_ACTION_LENGTH,
  );
  if (
    id === null ||
    closedAt === null ||
    reflection === null ||
    nextStep === null
  ) {
    return null;
  }
  return { id, closedAt, reflection, nextStep };
}

function normalizeDay(value, now) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const timezone = normalizedTimezone(value.timezone);
  const localDate =
    timezone === null || !localDateIsRetained(value.localDate, timezone, now)
      ? null
      : value.localDate;
  const plan = normalizePlan(value.plan, now);
  let close = plan === null ? null : normalizeClose(value.close, now);
  if (
    timezone === null ||
    localDate === null ||
    plan === null ||
    localDateForTimestamp(plan.createdAt, timezone) !== localDate ||
    localDateForTimestamp(plan.updatedAt, timezone) !== localDate
  ) {
    return null;
  }
  if (
    close !== null &&
    (close.closedAt < plan.updatedAt ||
      localDateForTimestamp(close.closedAt, timezone) !== localDate)
  ) {
    close = null;
  }
  const runs = normalizePlanRuns(value.runs, timezone, localDate, now)
    .filter((run) => close === null || run.createdAt <= close.closedAt)
    .map((run) =>
      close !== null && run.end?.endedAt > close.closedAt
        ? run.end.reason === "concurrent"
          ? {
              ...run,
              end: { ...run.end, endedAt: close.closedAt },
            }
          : { ...run, end: null }
        : run,
    );
  return { localDate, timezone, plan, runs, close };
}

export function normalizePhaseCredit(value, now) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const id = normalizedId(value.id);
  const timezone = normalizedTimezone(value.timezone);
  const completedAt = normalizedTimestamp(value.completedAt, now);
  const startedAt = normalizedTimestamp(value.startedAt, now);
  const durationSeconds = normalizedDuration(value.durationSeconds);
  const localDate =
    completedAt === null || timezone === null
      ? null
      : localDateForTimestamp(completedAt, timezone);
  const todoId = normalizedTodoId(value.todoId);
  const todoTitle =
    todoId === null
      ? null
      : normalizedText(value.todoTitle, MAX_TITLE_LENGTH) || null;
  const planRunId = normalizedId(value.planRunId);
  if (
    id === null ||
    timezone === null ||
    localDate === null ||
    !localDateIsRetained(localDate, timezone, now) ||
    value.localDate !== localDate ||
    startedAt === null ||
    completedAt === null ||
    durationSeconds === null ||
    completedAt < startedAt + durationSeconds * 1000
  ) {
    return null;
  }

  let breakCompletedAt =
    planRunId === null
      ? null
      : normalizedTimestamp(value.breakCompletedAt, now);
  let breakPhaseId =
    breakCompletedAt === null ? null : normalizedId(value.breakPhaseId);
  if (
    breakCompletedAt !== null &&
    (breakCompletedAt < completedAt || breakPhaseId === null)
  ) {
    breakCompletedAt = null;
    breakPhaseId = null;
  }

  let outcome = DAILY_FOCUS_OUTCOME_VALUES.has(value.outcome) ? value.outcome : null;
  let checkedInAt =
    outcome === null ? null : normalizedTimestamp(value.checkedInAt, now);
  let note =
    outcome === null
      ? ""
      : normalizedText(value.note, MAX_CHECK_IN_NOTE_LENGTH);
  if (
    outcome !== null &&
    (checkedInAt === null || checkedInAt < completedAt || note === null)
  ) {
    outcome = null;
    checkedInAt = null;
    note = "";
  }
  return {
    id,
    localDate,
    timezone,
    todoId,
    todoTitle,
    planRunId,
    breakCompletedAt,
    breakPhaseId,
    startedAt,
    completedAt,
    durationSeconds,
    outcome,
    note,
    checkedInAt,
  };
}

export function dayKey(day) {
  return `${day.timezone}\u0000${day.localDate}`;
}

function comparePlan(left, right) {
  if (left.updatedAt !== right.updatedAt) {
    return left.updatedAt - right.updatedAt;
  }
  return left.mutationId.localeCompare(right.mutationId);
}

function compareClose(left, right) {
  if (left.closedAt !== right.closedAt) {
    return left.closedAt - right.closedAt;
  }
  return left.id.localeCompare(right.id);
}

function mergeDay(left, right) {
  const close =
    left.close === null
      ? right.close
      : right.close === null
        ? left.close
        : compareClose(left.close, right.close) <= 0
          ? left.close
          : right.close;
  const eligiblePlans = [left.plan, right.plan].filter(
    (plan) => close === null || plan.updatedAt <= close.closedAt,
  );
  const plan = eligiblePlans.reduce((selected, candidate) =>
    comparePlan(selected, candidate) >= 0 ? selected : candidate,
  );
  const runsById = new Map();
  for (const run of [...left.runs, ...right.runs]) {
    const existing = runsById.get(run.id);
    runsById.set(run.id, existing ? mergePlanRun(existing, run) : run);
  }
  const runs = [...runsById.values()]
    .filter((run) => close === null || run.createdAt <= close.closedAt)
    .map((run) =>
      close !== null && run.end?.endedAt > close.closedAt
        ? run.end.reason === "concurrent"
          ? {
              ...run,
              end: { ...run.end, endedAt: close.closedAt },
            }
          : { ...run, end: null }
        : run,
    )
    .sort(
      (first, second) =>
        first.createdAt - second.createdAt ||
        first.id.localeCompare(second.id),
    )
    .slice(0, DAILY_FOCUS_RUN_LIMIT_PER_DAY);
  return { ...left, plan, runs, close };
}

function immutablePhaseRank(phase) {
  return JSON.stringify([
    phase.completedAt,
    phase.startedAt,
    phase.durationSeconds,
    phase.todoId,
    phase.todoTitle,
    phase.planRunId,
    phase.timezone,
    phase.localDate,
  ]);
}

function chooseCheckIn(left, right) {
  if (left.outcome === null) return right.outcome === null ? left : right;
  if (right.outcome === null) return left;
  if (left.checkedInAt !== right.checkedInAt) {
    return left.checkedInAt < right.checkedInAt ? left : right;
  }
  const leftRank = JSON.stringify([left.outcome, left.note]);
  const rightRank = JSON.stringify([right.outcome, right.note]);
  return leftRank <= rightRank ? left : right;
}

function mergePhaseCredit(left, right) {
  const base =
    immutablePhaseRank(left) <= immutablePhaseRank(right) ? left : right;
  const checkIn = chooseCheckIn(left, right);
  const breakReceipt = [left, right]
    .filter(
      (credit) =>
        credit.planRunId === base.planRunId &&
        credit.breakCompletedAt !== null &&
        credit.breakPhaseId !== null,
    )
    .sort(
      (first, second) =>
        first.breakCompletedAt - second.breakCompletedAt ||
        first.breakPhaseId.localeCompare(second.breakPhaseId),
    )[0] ?? null;
  return {
    ...base,
    breakCompletedAt: breakReceipt?.breakCompletedAt ?? null,
    breakPhaseId: breakReceipt?.breakPhaseId ?? null,
    outcome: checkIn.outcome,
    note: checkIn.note,
    checkedInAt: checkIn.checkedInAt,
  };
}

function legacyPlanRunForDay(day) {
  return {
    id:
      "legacy-" +
      stableTextHash(
        `${day.timezone}\u0000${day.localDate}\u0000${day.plan.mutationId}`,
      ),
    todoId: day.plan.todoId,
    todoTitle: day.plan.todoTitle,
    targetSessions: day.plan.targetSessions,
    createdAt: day.plan.createdAt,
    end: null,
  };
}

function migrateLegacyRunAttribution(days, phaseCredits) {
  const runByDay = new Map();
  const migratedDays = days.map((day) => {
    const run = legacyPlanRunForDay(day);
    runByDay.set(dayKey(day), run);
    return { ...day, runs: [run] };
  });
  const migratedCredits = phaseCredits.map((credit) => {
    const run = runByDay.get(dayKey(credit));
    const isLegacyAutomation = credit.id.startsWith("auto-");
    return run && isLegacyAutomation && credit.todoId === run.todoId
      ? {
          ...credit,
          planRunId: run.id,
          breakCompletedAt: credit.completedAt,
          breakPhaseId:
            "legacy-break-" + stableTextHash(`${run.id}\u0000${credit.id}`),
        }
      : credit;
  });
  return { days: migratedDays, phaseCredits: migratedCredits };
}

function migrateV3BreakReceipts(days, phaseCredits) {
  const runsByDay = new Map(
    days.map((day) => [
      dayKey(day),
      new Map(day.runs.map((run) => [run.id, run])),
    ]),
  );
  return phaseCredits.map((credit) => {
    const run = runsByDay.get(dayKey(credit))?.get(credit.planRunId);
    if (
      run === undefined ||
      run.todoId !== credit.todoId ||
      credit.breakCompletedAt !== null
    ) {
      return credit;
    }
    return {
      ...credit,
      breakCompletedAt: credit.completedAt,
      breakPhaseId:
        "v3-break-" + stableTextHash(`${credit.planRunId}\u0000${credit.id}`),
    };
  });
}

function reconcileConcurrentIncompleteRuns(days, phaseCredits) {
  return days.map((day) => {
    const runs = day.runs.map((run) => {
      if (run.end?.reason !== "concurrent") return run;
      const latestReceiptAt = phaseCredits
        .filter(
          (credit) =>
            credit.localDate === day.localDate &&
            credit.timezone === day.timezone &&
            credit.planRunId === run.id &&
            credit.todoId === run.todoId &&
            credit.breakCompletedAt !== null,
        )
        .reduce(
          (latest, credit) => Math.max(latest, credit.breakCompletedAt),
          run.end.endedAt,
        );
      return latestReceiptAt === run.end.endedAt
        ? run
        : { ...run, end: { ...run.end, endedAt: latestReceiptAt } };
    });
    const candidates = runs
      .filter((run) => run.end === null)
      .map((run) => {
        const receiptTimes = phaseCredits
          .filter(
            (credit) =>
              credit.localDate === day.localDate &&
              credit.timezone === day.timezone &&
              credit.planRunId === run.id &&
              credit.todoId === run.todoId &&
              credit.breakCompletedAt !== null,
          )
          .map((credit) => credit.breakCompletedAt);
        return {
          run,
          completedSessions: Math.min(
            run.targetSessions,
            receiptTimes.length,
          ),
          receiptTimes,
        };
      })
      .filter(
        (candidate) =>
          candidate.completedSessions < candidate.run.targetSessions,
      )
      .sort(
        (first, second) =>
          second.completedSessions - first.completedSessions ||
          first.run.createdAt - second.run.createdAt ||
          first.run.id.localeCompare(second.run.id),
      );
    if (candidates.length <= 1) return { ...day, runs };

    const supersededIds = new Set(
      candidates.slice(1).map((candidate) => candidate.run.id),
    );
    const receiptTimesByRun = new Map(
      candidates.map((candidate) => [
        candidate.run.id,
        candidate.receiptTimes,
      ]),
    );
    return {
      ...day,
      runs: runs.map((run) => {
        if (!supersededIds.has(run.id)) return run;
        const receiptTimes = receiptTimesByRun.get(run.id) ?? [];
        const latestReceiptAt = receiptTimes.length
          ? Math.max(...receiptTimes)
          : run.createdAt;
        const endedAt =
          day.close === null
            ? latestReceiptAt
            : Math.min(latestReceiptAt, day.close.closedAt);
        return {
          ...run,
          end: {
            id:
              "concurrent-end-" +
              stableTextHash(`${dayKey(day)}\u0000${run.id}`),
            endedAt,
            reason: "concurrent",
          },
        };
      }),
    };
  });
}

export function createDailyFocusState() {
  return {
    version: DAILY_FOCUS_STATE_VERSION,
    days: [],
    phaseCredits: [],
  };
}

export function normalizeDailyFocusState(value, now = Date.now()) {
  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value) ||
    value.version !== 1 &&
    value.version !== 2 &&
    value.version !== 3 &&
    value.version !== DAILY_FOCUS_STATE_VERSION
  ) {
    return createDailyFocusState();
  }

  const daysByKey = new Map();
  for (const candidate of Array.isArray(value.days) ? value.days : []) {
    const day = normalizeDay(candidate, now);
    if (day === null) continue;
    const key = dayKey(day);
    const existing = daysByKey.get(key);
    if (!existing) {
      daysByKey.set(key, day);
      continue;
    }
    daysByKey.set(key, mergeDay(existing, day));
  }

  const creditsById = new Map();
  for (const candidate of Array.isArray(value.phaseCredits)
    ? value.phaseCredits
    : []) {
    const credit = normalizePhaseCredit(candidate, now);
    if (credit === null) continue;
    const existing = creditsById.get(credit.id);
    creditsById.set(
      credit.id,
      existing ? mergePhaseCredit(existing, credit) : credit,
    );
  }

  let days = [...daysByKey.values()].sort(
    (left, right) =>
      right.localDate.localeCompare(left.localDate) ||
      left.timezone.localeCompare(right.timezone),
  ).slice(0, DAILY_FOCUS_DAY_LIMIT);
  let phaseCredits = [...creditsById.values()];
  if (value.version < 3) {
    const migrated = migrateLegacyRunAttribution(days, phaseCredits);
    days = migrated.days;
    phaseCredits = migrated.phaseCredits;
  } else if (value.version === 3) {
    phaseCredits = migrateV3BreakReceipts(days, phaseCredits);
  }
  const closeByDay = new Map(
    days
      .filter((day) => day.close !== null)
      .map((day) => [dayKey(day), day.close]),
  );
  phaseCredits = phaseCredits
    .filter((credit) => {
      const close = closeByDay.get(dayKey(credit));
      return close === undefined || credit.completedAt <= close.closedAt;
    })
    .map((credit) => {
      const close = closeByDay.get(dayKey(credit));
      return close !== undefined &&
        credit.breakCompletedAt !== null &&
        credit.breakCompletedAt > close.closedAt
        ? { ...credit, breakCompletedAt: null, breakPhaseId: null }
        : credit;
    })
    .sort((left, right) => right.completedAt - left.completedAt)
    .slice(0, DAILY_FOCUS_PHASE_LIMIT);
  days = reconcileConcurrentIncompleteRuns(days, phaseCredits);

  return {
    version: DAILY_FOCUS_STATE_VERSION,
    days,
    phaseCredits,
  };
}

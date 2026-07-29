export const DAILY_FOCUS_STORAGE_KEY = "tro-li-daily-focus-loop-v1";
export const DAILY_FOCUS_STATE_VERSION = 1;
export const DAILY_FOCUS_RETENTION_DAYS = 400;
export const DAILY_FOCUS_PHASE_LIMIT = 2_000;
export const DAILY_FOCUS_DAY_LIMIT = 800;

export const DAILY_FOCUS_OUTCOMES = Object.freeze({
  progress: "progress",
  blocked: "blocked",
  continue: "continue",
  completionRequested: "completion_requested",
});

const OUTCOMES = new Set(Object.values(DAILY_FOCUS_OUTCOMES));
const MILLISECONDS_PER_DAY = 24 * 60 * 60 * 1000;
const FUTURE_TOLERANCE_MS = 5 * 60 * 1000;
const MAX_TIMESTAMP_AGE_MS =
  (DAILY_FOCUS_RETENTION_DAYS + 2) * MILLISECONDS_PER_DAY;
const MAX_ID_LENGTH = 128;
const MAX_TIMEZONE_LENGTH = 64;
const MAX_TITLE_LENGTH = 256;
const MAX_NEXT_ACTION_LENGTH = 500;
const MAX_REFLECTION_LENGTH = 1_000;
const MAX_CHECK_IN_NOTE_LENGTH = 500;
const MIN_TARGET_SESSIONS = 1;
const MAX_TARGET_SESSIONS = 3;
const MIN_FOCUS_SECONDS = 60;
const MAX_FOCUS_SECONDS = 180 * 60;

function normalizedId(value) {
  if (typeof value !== "string") return null;
  const id = value.trim();
  return id && id.length <= MAX_ID_LENGTH ? id : null;
}

function normalizedTodoId(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
    ? value
    : null;
}

function parsedTodoId(value) {
  if (
    typeof value === "string" &&
    value.trim() !== "" &&
    /^\d+$/.test(value.trim())
  ) {
    return normalizedTodoId(Number(value));
  }
  return normalizedTodoId(value);
}

function normalizedText(value, maximumLength, { required = false } = {}) {
  if (typeof value !== "string") return required ? null : "";
  const text = value.trim();
  if (!text) return required ? null : "";
  return text.length <= maximumLength ? text : null;
}

function normalizedTimestamp(value, now) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0 &&
    value <= now + FUTURE_TOLERANCE_MS &&
    value >= now - MAX_TIMESTAMP_AGE_MS
    ? value
    : null;
}

function normalizedTimezone(value) {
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

function normalizePlan(value, now) {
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

function normalizeClose(value, now) {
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
  return { localDate, timezone, plan, close };
}

function normalizePhaseCredit(value, now) {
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

  let outcome = OUTCOMES.has(value.outcome) ? value.outcome : null;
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
    startedAt,
    completedAt,
    durationSeconds,
    outcome,
    note,
    checkedInAt,
  };
}

function dayKey(day) {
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
  return { ...left, plan, close };
}

function immutablePhaseRank(phase) {
  return JSON.stringify([
    phase.completedAt,
    phase.startedAt,
    phase.durationSeconds,
    phase.todoId,
    phase.todoTitle,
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
  return {
    ...base,
    outcome: checkIn.outcome,
    note: checkIn.note,
    checkedInAt: checkIn.checkedInAt,
  };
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

  const days = [...daysByKey.values()].sort(
    (left, right) =>
      right.localDate.localeCompare(left.localDate) ||
      left.timezone.localeCompare(right.timezone),
  ).slice(0, DAILY_FOCUS_DAY_LIMIT);
  const closeByDay = new Map(
    days
      .filter((day) => day.close !== null)
      .map((day) => [dayKey(day), day.close]),
  );
  const phaseCredits = [...creditsById.values()]
    .filter((credit) => {
      const close = closeByDay.get(dayKey(credit));
      return close === undefined || credit.completedAt <= close.closedAt;
    })
    .sort((left, right) => right.completedAt - left.completedAt)
    .slice(0, DAILY_FOCUS_PHASE_LIMIT);

  return {
    version: DAILY_FOCUS_STATE_VERSION,
    days,
    phaseCredits,
  };
}

export function mergeDailyFocusStates(left, right, now = Date.now()) {
  const normalizedLeft = normalizeDailyFocusState(left, now);
  const normalizedRight = normalizeDailyFocusState(right, now);
  return normalizeDailyFocusState(
    {
      version: DAILY_FOCUS_STATE_VERSION,
      days: [...normalizedLeft.days, ...normalizedRight.days],
      phaseCredits: [
        ...normalizedLeft.phaseCredits,
        ...normalizedRight.phaseCredits,
      ],
    },
    now,
  );
}

export function findDailyFocusDay(state, localDate, timezone, now = Date.now()) {
  const normalized = normalizeDailyFocusState(state, now);
  return (
    normalized.days.find(
      (day) =>
        day.localDate === localDate && day.timezone === timezone,
    ) ?? null
  );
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
        { localDate, timezone, plan, close: null },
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

export function checkInDailyFocusCompletion(
  state,
  details,
  now = Date.now(),
) {
  const normalized = normalizeDailyFocusState(state, now);
  const phaseId = normalizedId(details?.phaseId);
  const outcome = OUTCOMES.has(details?.outcome)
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
  const targetSessions = day?.plan.targetSessions ?? 0;
  const plannedSessions =
    day === null
      ? 0
      : credits.filter(
          (credit) => credit.todoId === day.plan.todoId,
        ).length;
  return {
    localDate,
    timezone,
    plan: day?.plan ?? null,
    close: day?.close ?? null,
    sessions,
    plannedSessions,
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

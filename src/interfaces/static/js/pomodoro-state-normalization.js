export const LEGACY_POMODORO_STORAGE_KEY = "tro-li-pomodoro-state-v1";
export const COMPAT_POMODORO_STORAGE_KEY = "tro-li-pomodoro-state-v2";
export const PREVIOUS_POMODORO_STORAGE_KEY = "tro-li-pomodoro-state-v3";
export const POMODORO_STORAGE_KEY = "tro-li-pomodoro-state-v4";
export const POMODORO_STATE_VERSION = 4;

export const POMODORO_MODES = Object.freeze({
  focus: "focus",
  shortBreak: "short_break",
  longBreak: "long_break",
});

export const DEFAULT_POMODORO_CONFIG = Object.freeze({
  focusMinutes: 25,
  shortBreakMinutes: 5,
  longBreakMinutes: 15,
  longBreakEvery: 4,
});

const CONFIG_LIMITS = Object.freeze({
  focusMinutes: [1, 180],
  shortBreakMinutes: [1, 60],
  longBreakMinutes: [1, 120],
  longBreakEvery: [1, 12],
});
const MAX_PHASE_ID_LENGTH = 128;
const MAX_AUTO_RUN_ID_LENGTH = 128;
export const MAX_AUTO_RUN_FOCUS_SESSIONS = 4;
export const MAX_COMPLETED_FOCUS_SESSIONS = 1_000_000;
const FUTURE_TOLERANCE_MS = 5 * 60 * 1000;
const LOCAL_DATE_PATTERN = /^\d{4}-\d{2}-\d{2}$/u;

function integerInRange(value, [minimum, maximum]) {
  if (
    (typeof value !== "number" && typeof value !== "string") ||
    (typeof value === "string" && value.trim() === "")
  ) {
    return null;
  }
  const number = Number(value);
  return Number.isInteger(number) && number >= minimum && number <= maximum
    ? number
    : null;
}
export function parsePomodoroConfig(value) {
  if (!value || typeof value !== "object") return null;
  const config = {};
  for (const [key, limits] of Object.entries(CONFIG_LIMITS)) {
    const parsed = integerInRange(value[key], limits);
    if (parsed === null) return null;
    config[key] = parsed;
  }
  return config;
}

export function normalizePomodoroConfig(value) {
  const config = {};
  for (const [key, limits] of Object.entries(CONFIG_LIMITS)) {
    config[key] =
      integerInRange(value?.[key], limits) ?? DEFAULT_POMODORO_CONFIG[key];
  }
  return config;
}

export function pomodoroModeDurationSeconds(mode, config) {
  const normalized = normalizePomodoroConfig(config);
  if (mode === POMODORO_MODES.shortBreak) {
    return normalized.shortBreakMinutes * 60;
  }
  if (mode === POMODORO_MODES.longBreak) {
    return normalized.longBreakMinutes * 60;
  }
  return normalized.focusMinutes * 60;
}

export function pomodoroLocalDateKey(now = Date.now()) {
  const date = new Date(now);
  if (Number.isNaN(date.getTime())) {
    return pomodoroLocalDateKey(Date.now());
  }
  return [
    String(date.getFullYear()).padStart(4, "0"),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}

export function createPomodoroState(
  config = DEFAULT_POMODORO_CONFIG,
  now = Date.now(),
) {
  const normalizedConfig = normalizePomodoroConfig(config);
  return {
    version: POMODORO_STATE_VERSION,
    cycleDate: pomodoroLocalDateKey(now),
    mode: POMODORO_MODES.focus,
    running: false,
    remainingSeconds: pomodoroModeDurationSeconds(
      POMODORO_MODES.focus,
      normalizedConfig,
    ),
    endsAt: null,
    phaseId: null,
    phaseStartedAt: null,
    completedFocusSessions: 0,
    autoRun: null,
    config: normalizedConfig,
  };
}

function normalizedMode(value) {
  return Object.values(POMODORO_MODES).includes(value)
    ? value
    : POMODORO_MODES.focus;
}

function normalizedCompletedSessions(value) {
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) &&
    parsed >= 0 &&
    parsed <= MAX_COMPLETED_FOCUS_SESSIONS
    ? parsed
    : 0;
}

export function normalizedAutoRunId(value) {
  if (typeof value !== "string") return null;
  const runId = value.trim();
  return runId && runId.length <= MAX_AUTO_RUN_ID_LENGTH ? runId : null;
}

export function normalizedTodoId(value) {
  return typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
    ? value
    : null;
}

function normalizedAutoRun(
  value,
  {
    cycleDate,
    mode,
    completedFocusSessions,
    running,
    sourceVersion,
    now,
  },
) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const runId = normalizedAutoRunId(value.runId);
  const todoId = normalizedTodoId(value.todoId);
  const stopAfterFocusCount = value.stopAfterFocusCount;
  const remaining = stopAfterFocusCount - completedFocusSessions;
  const breakMode =
    mode === POMODORO_MODES.shortBreak ||
    mode === POMODORO_MODES.longBreak;
  const awaitingBreak =
    sourceVersion === POMODORO_STATE_VERSION
      ? value.awaitingBreak
      : breakMode;
  if (
    runId === null ||
    todoId === null ||
    value.cycleDate !== cycleDate ||
    cycleDate !== pomodoroLocalDateKey(now) ||
    !Number.isSafeInteger(stopAfterFocusCount) ||
    stopAfterFocusCount > MAX_COMPLETED_FOCUS_SESSIONS ||
    remaining < 0 ||
    remaining > MAX_AUTO_RUN_FOCUS_SESSIONS ||
    typeof awaitingBreak !== "boolean" ||
    (awaitingBreak && !breakMode) ||
    (remaining === 0 && !awaitingBreak) ||
    typeof value.suspended !== "boolean"
  ) {
    return null;
  }
  return {
    runId,
    todoId,
    cycleDate,
    stopAfterFocusCount,
    awaitingBreak,
    suspended: running ? false : value.suspended,
  };
}

export function normalizedPhaseIdentity(phaseId, phaseStartedAt, now) {
  if (typeof phaseId !== "string") return null;
  const id = phaseId.trim();
  if (!id || id.length > MAX_PHASE_ID_LENGTH) return null;
  if (
    typeof phaseStartedAt !== "number" ||
    !Number.isSafeInteger(phaseStartedAt) ||
    phaseStartedAt <= 0 ||
    phaseStartedAt > now + FUTURE_TOLERANCE_MS
  ) {
    return null;
  }
  return { phaseId: id, phaseStartedAt };
}

export function boundedRemainingSeconds(value, duration) {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed > 0
    ? Math.min(duration, Math.ceil(parsed))
    : duration;
}

export function normalizePomodoroState(value, now = Date.now()) {
  if (
    !value ||
    typeof value !== "object" ||
    Array.isArray(value)
  ) {
    return createPomodoroState(DEFAULT_POMODORO_CONFIG, now);
  }
  if (value.version === 1) {
    return createPomodoroState(
      normalizePomodoroConfig(value.config),
      now,
    );
  }
  if (
    value.version !== 2 &&
    value.version !== 3 &&
    value.version !== POMODORO_STATE_VERSION
  ) {
    return createPomodoroState(DEFAULT_POMODORO_CONFIG, now);
  }
  if (
    typeof value.cycleDate !== "string" ||
    !LOCAL_DATE_PATTERN.test(value.cycleDate)
  ) {
    return createPomodoroState(
      normalizePomodoroConfig(value.config),
      now,
    );
  }
  const config = normalizePomodoroConfig(value.config);
  const mode = normalizedMode(value.mode);
  const duration = pomodoroModeDurationSeconds(mode, config);
  const completedFocusSessions = normalizedCompletedSessions(
    value.completedFocusSessions,
  );
  const storedRemaining = boundedRemainingSeconds(
    value.remainingSeconds,
    duration,
  );
  const endsAt = Number(value.endsAt);
  const canResume =
    value.running === true &&
    Number.isFinite(endsAt) &&
    endsAt > 0 &&
    endsAt <= now + duration * 1000;
  const phaseIdentity = normalizedPhaseIdentity(
    value.phaseId,
    value.phaseStartedAt,
    now,
  );
  const keepPhaseIdentity =
    phaseIdentity !== null && (value.running !== true || canResume);

  if (!canResume) {
    const autoRun =
      value.version >= 3
        ? normalizedAutoRun(value.autoRun, {
            cycleDate: value.cycleDate,
            mode,
            completedFocusSessions,
            running: false,
            sourceVersion: value.version,
            now,
          })
        : null;
    return {
      version: POMODORO_STATE_VERSION,
      cycleDate: value.cycleDate,
      mode,
      running: false,
      remainingSeconds: storedRemaining,
      endsAt: null,
      phaseId: keepPhaseIdentity ? phaseIdentity.phaseId : null,
      phaseStartedAt: keepPhaseIdentity
        ? phaseIdentity.phaseStartedAt
        : null,
      completedFocusSessions,
      autoRun,
      config,
    };
  }

  const autoRun =
    value.version >= 3
      ? normalizedAutoRun(value.autoRun, {
          cycleDate: value.cycleDate,
          mode,
          completedFocusSessions,
          running: true,
          sourceVersion: value.version,
          now,
        })
      : null;
  return {
    version: POMODORO_STATE_VERSION,
    cycleDate: value.cycleDate,
    mode,
    running: true,
    remainingSeconds: Math.min(
      duration,
      Math.max(0, Math.ceil((endsAt - now) / 1000)),
    ),
    endsAt,
    phaseId: phaseIdentity?.phaseId ?? null,
    phaseStartedAt: phaseIdentity?.phaseStartedAt ?? null,
    completedFocusSessions,
    autoRun,
    config,
  };
}

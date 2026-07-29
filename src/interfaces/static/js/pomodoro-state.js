export const LEGACY_POMODORO_STORAGE_KEY = "tro-li-pomodoro-state-v1";
export const POMODORO_STORAGE_KEY = "tro-li-pomodoro-state-v2";
export const POMODORO_STATE_VERSION = 2;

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
  return Number.isSafeInteger(parsed) && parsed >= 0 && parsed <= 1_000_000
    ? parsed
    : 0;
}

function normalizedPhaseIdentity(phaseId, phaseStartedAt, now) {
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

function boundedRemainingSeconds(value, duration) {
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
  if (value.version !== POMODORO_STATE_VERSION) {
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
      config,
    };
  }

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
    config,
  };
}

export function isPomodoroStateForCurrentDay(
  state,
  now = Date.now(),
) {
  return (
    state?.version === POMODORO_STATE_VERSION &&
    state?.cycleDate === pomodoroLocalDateKey(now)
  );
}

export function getPomodoroRemainingSeconds(state, now = Date.now()) {
  const duration = pomodoroModeDurationSeconds(state.mode, state.config);
  if (state.running && Number.isFinite(state.endsAt)) {
    return Math.min(
      duration,
      Math.max(0, Math.ceil((state.endsAt - now) / 1000)),
    );
  }
  return boundedRemainingSeconds(state.remainingSeconds, duration);
}

export function startPomodoro(state, now = Date.now(), phaseId = null) {
  const normalized = normalizePomodoroState(state, now);
  if (normalized.running) return normalized;
  const remainingSeconds = getPomodoroRemainingSeconds(normalized, now);
  const duration = pomodoroModeDurationSeconds(
    normalized.mode,
    normalized.config,
  );
  const inferredStartedAt =
    now - Math.max(0, duration - remainingSeconds) * 1000;
  const requestedIdentity = normalizedPhaseIdentity(phaseId, now, now);
  return {
    ...normalized,
    running: true,
    remainingSeconds,
    endsAt: now + remainingSeconds * 1000,
    phaseId:
      normalized.phaseId ??
      requestedIdentity?.phaseId ??
      `phase-${String(now)}`,
    phaseStartedAt: normalized.phaseStartedAt ?? inferredStartedAt,
  };
}

export function pausePomodoro(state, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  return {
    ...normalized,
    running: false,
    remainingSeconds: getPomodoroRemainingSeconds(normalized, now),
    endsAt: null,
  };
}

export function resetPomodoroPhase(state, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  return {
    ...normalized,
    running: false,
    remainingSeconds: pomodoroModeDurationSeconds(
      normalized.mode,
      normalized.config,
    ),
    endsAt: null,
    phaseId: null,
    phaseStartedAt: null,
  };
}

function nextPomodoroMode(state, completedFocus) {
  if (state.mode !== POMODORO_MODES.focus) {
    return POMODORO_MODES.focus;
  }
  if (!completedFocus) return POMODORO_MODES.shortBreak;
  const completed = state.completedFocusSessions + 1;
  return completed % state.config.longBreakEvery === 0
    ? POMODORO_MODES.longBreak
    : POMODORO_MODES.shortBreak;
}

function transitionPomodoroPhase(
  state,
  completedFocus,
  now = Date.now(),
) {
  const normalized = normalizePomodoroState(state, now);
  const completedMode = normalized.mode;
  const nextMode = nextPomodoroMode(normalized, completedFocus);
  const completedFocusSessions =
    completedMode === POMODORO_MODES.focus && completedFocus
      ? normalized.completedFocusSessions + 1
      : normalized.completedFocusSessions;
  return {
    completedMode,
    nextMode,
    state: {
      ...normalized,
      mode: nextMode,
      running: false,
      remainingSeconds: pomodoroModeDurationSeconds(
        nextMode,
        normalized.config,
      ),
      endsAt: null,
      phaseId: null,
      phaseStartedAt: null,
      completedFocusSessions,
    },
  };
}

export function completePomodoroPhase(state, now = Date.now()) {
  const normalized = normalizePomodoroState(state, now);
  return transitionPomodoroPhase(
    normalized,
    normalized.mode === POMODORO_MODES.focus,
    now,
  );
}

export function skipPomodoroPhase(state, now = Date.now()) {
  return transitionPomodoroPhase(state, false, now);
}

export function applyPomodoroConfig(
  state,
  config,
  now = Date.now(),
) {
  const parsedConfig = parsePomodoroConfig(config);
  if (parsedConfig === null) return null;
  const normalized = normalizePomodoroState(state, now);
  return {
    ...normalized,
    running: false,
    remainingSeconds: pomodoroModeDurationSeconds(
      normalized.mode,
      parsedConfig,
    ),
    endsAt: null,
    phaseId: null,
    phaseStartedAt: null,
    config: parsedConfig,
  };
}

export function ensurePomodoroPhaseIdentity(
  state,
  phaseId,
  now = Date.now(),
) {
  const normalized = normalizePomodoroState(state, now);
  if (normalized.phaseId !== null || !normalized.running) return normalized;
  const identity = normalizedPhaseIdentity(phaseId, now, now);
  if (identity === null) return normalized;
  const duration = pomodoroModeDurationSeconds(
    normalized.mode,
    normalized.config,
  );
  const inferredStart = Number(normalized.endsAt) - duration * 1000;
  return {
    ...normalized,
    phaseId: identity.phaseId,
    phaseStartedAt:
      Number.isSafeInteger(inferredStart) && inferredStart > 0
        ? inferredStart
        : now,
  };
}

export function resetPomodoroCycle(state, now = Date.now()) {
  return createPomodoroState(
    normalizePomodoroConfig(state?.config),
    now,
  );
}

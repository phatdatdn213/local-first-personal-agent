export const POMODORO_ALERT_SETTINGS_STORAGE_KEY =
  "tro-li-pomodoro-alert-settings-v1";
export const POMODORO_ALERT_SETTINGS_VERSION = 1;
export const POMODORO_ALERT_DEDUPE_STORAGE_KEY =
  "tro-li-pomodoro-alert-dedupe-v1";
export const POMODORO_ALERT_DEDUPE_VERSION = 1;

export const DEFAULT_POMODORO_ALERT_SETTINGS = Object.freeze({
  version: POMODORO_ALERT_SETTINGS_VERSION,
  soundEnabled: true,
  volume: 0.6,
});

const MAX_PHASE_ID_LENGTH = 128;
const MAX_DEDUPE_PHASES = 32;
const FUTURE_TOLERANCE_MS = 5 * 60 * 1000;

function isRecord(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function disabledAlertSettings() {
  return {
    ...DEFAULT_POMODORO_ALERT_SETTINGS,
    soundEnabled: false,
  };
}

function normalizedVolume(value) {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return Math.min(1, Math.max(0, value));
}

function normalizedPhaseId(value) {
  if (typeof value !== "string") return null;
  const phaseId = value.trim();
  return phaseId && phaseId.length <= MAX_PHASE_ID_LENGTH
    ? phaseId
    : null;
}

function normalizedNow(value) {
  return Number.isSafeInteger(value) && value > 0 ? value : Date.now();
}

function normalizedAlertedAt(value, now) {
  return Number.isSafeInteger(value) &&
    value > 0 &&
    value <= now + FUTURE_TOLERANCE_MS
    ? value
    : null;
}

function storageHasFutureVersion(storageKey, currentVersion) {
  const stored = localStorage.getItem(storageKey);
  if (!stored) return false;
  const parsed = JSON.parse(stored);
  return (
    isRecord(parsed) &&
    Number.isSafeInteger(parsed.version) &&
    parsed.version > currentVersion
  );
}

export function createPomodoroAlertSettings() {
  return { ...DEFAULT_POMODORO_ALERT_SETTINGS };
}

export function normalizePomodoroAlertSettings(value) {
  if (
    !isRecord(value) ||
    value.version !== POMODORO_ALERT_SETTINGS_VERSION
  ) {
    return disabledAlertSettings();
  }
  const volume = normalizedVolume(value.volume);
  if (typeof value.soundEnabled !== "boolean" || volume === null) {
    return disabledAlertSettings();
  }
  return {
    version: POMODORO_ALERT_SETTINGS_VERSION,
    soundEnabled: value.soundEnabled,
    volume,
  };
}

export function loadPomodoroAlertSettings() {
  try {
    const stored = localStorage.getItem(
      POMODORO_ALERT_SETTINGS_STORAGE_KEY,
    );
    return stored
      ? normalizePomodoroAlertSettings(JSON.parse(stored))
      : createPomodoroAlertSettings();
  } catch (_) {
    return disabledAlertSettings();
  }
}

export function savePomodoroAlertSettings(settings) {
  const normalized = normalizePomodoroAlertSettings(settings);
  try {
    if (
      storageHasFutureVersion(
        POMODORO_ALERT_SETTINGS_STORAGE_KEY,
        POMODORO_ALERT_SETTINGS_VERSION,
      )
    ) {
      return { settings: normalized, persisted: false };
    }
    localStorage.setItem(
      POMODORO_ALERT_SETTINGS_STORAGE_KEY,
      JSON.stringify(normalized),
    );
    return { settings: normalized, persisted: true };
  } catch (_) {
    return { settings: normalized, persisted: false };
  }
}

export function createPomodoroAlertDedupeState() {
  return {
    version: POMODORO_ALERT_DEDUPE_VERSION,
    phases: [],
  };
}

export function normalizePomodoroAlertDedupeState(
  value,
  now = Date.now(),
) {
  const safeNow = normalizedNow(now);
  if (
    !isRecord(value) ||
    value.version !== POMODORO_ALERT_DEDUPE_VERSION ||
    !Array.isArray(value.phases)
  ) {
    return createPomodoroAlertDedupeState();
  }

  const phasesById = new Map();
  for (const candidate of value.phases) {
    if (!isRecord(candidate)) continue;
    const phaseId = normalizedPhaseId(candidate.phaseId);
    const alertedAt = normalizedAlertedAt(candidate.alertedAt, safeNow);
    if (phaseId === null || alertedAt === null) continue;
    const previous = phasesById.get(phaseId);
    if (!previous || alertedAt >= previous.alertedAt) {
      phasesById.set(phaseId, { phaseId, alertedAt });
    }
  }

  const phases = [...phasesById.values()]
    .sort((left, right) => left.alertedAt - right.alertedAt)
    .slice(-MAX_DEDUPE_PHASES);
  return {
    version: POMODORO_ALERT_DEDUPE_VERSION,
    phases,
  };
}

export function loadPomodoroAlertDedupeState(now = Date.now()) {
  try {
    const stored = localStorage.getItem(
      POMODORO_ALERT_DEDUPE_STORAGE_KEY,
    );
    return stored
      ? normalizePomodoroAlertDedupeState(JSON.parse(stored), now)
      : createPomodoroAlertDedupeState();
  } catch (_) {
    return createPomodoroAlertDedupeState();
  }
}

export function savePomodoroAlertDedupeState(
  state,
  now = Date.now(),
) {
  const normalized = normalizePomodoroAlertDedupeState(state, now);
  try {
    if (
      storageHasFutureVersion(
        POMODORO_ALERT_DEDUPE_STORAGE_KEY,
        POMODORO_ALERT_DEDUPE_VERSION,
      )
    ) {
      return { state: normalized, persisted: false };
    }
    localStorage.setItem(
      POMODORO_ALERT_DEDUPE_STORAGE_KEY,
      JSON.stringify(normalized),
    );
    return { state: normalized, persisted: true };
  } catch (_) {
    return { state: normalized, persisted: false };
  }
}

export function hasPomodoroPhaseAlerted(
  phaseId,
  now = Date.now(),
) {
  const normalizedId = normalizedPhaseId(phaseId);
  if (normalizedId === null) return false;
  return loadPomodoroAlertDedupeState(now).phases.some(
    (phase) => phase.phaseId === normalizedId,
  );
}

export function claimPomodoroPhaseAlert(
  phaseId,
  now = Date.now(),
) {
  const normalizedId = normalizedPhaseId(phaseId);
  if (normalizedId === null) {
    return {
      claimed: false,
      persisted: false,
      reason: "invalid_phase_id",
    };
  }
  const safeNow = normalizedNow(now);
  const stored = loadPomodoroAlertDedupeState(safeNow);
  if (stored.phases.some((phase) => phase.phaseId === normalizedId)) {
    return {
      claimed: false,
      persisted: true,
      reason: "duplicate",
    };
  }

  const result = savePomodoroAlertDedupeState(
    {
      version: POMODORO_ALERT_DEDUPE_VERSION,
      phases: [
        ...stored.phases,
        { phaseId: normalizedId, alertedAt: safeNow },
      ],
    },
    safeNow,
  );
  return {
    claimed: true,
    persisted: result.persisted,
    reason: result.persisted ? "claimed" : "storage_unavailable",
  };
}

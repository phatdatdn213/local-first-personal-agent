export const POMODORO_EVENT_CONTRACT_VERSION = 1;

export const POMODORO_EVENTS = Object.freeze({
  initialized: "initialized",
  phaseStarted: "phase_started",
  phasePaused: "phase_paused",
  phaseReset: "phase_reset",
  phaseSkipped: "phase_skipped",
  phaseCompleted: "phase_completed",
  cycleReset: "cycle_reset",
  configApplied: "config_applied",
  automationArmed: "automation_armed",
  automationCancelled: "automation_cancelled",
  storageSynced: "storage_synced",
});

const EVENT_TYPES = new Set(Object.values(POMODORO_EVENTS));
const EVENT_CAUSES = new Set([
  "user",
  "automation",
  "timer",
  "reload",
  "storage",
  "day_boundary",
]);
const listeners = new Set();

export function subscribePomodoroEvents(listener) {
  if (typeof listener !== "function") {
    throw new TypeError("Pomodoro listener phải là function.");
  }
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function publishPomodoroEvent(event) {
  if (
    !event ||
    typeof event !== "object" ||
    !EVENT_TYPES.has(event.type)
  ) {
    return false;
  }
  const occurredAt = Number(event.occurredAt);
  if (!Number.isSafeInteger(occurredAt) || occurredAt <= 0) return false;

  const envelope = Object.freeze({
    contractVersion: POMODORO_EVENT_CONTRACT_VERSION,
    type: event.type,
    cause: EVENT_CAUSES.has(event.cause) ? event.cause : "user",
    occurredAt,
    persisted: event.persisted === true,
    previous: event.previous ?? null,
    current: event.current ?? null,
    transition: event.transition ?? null,
  });
  for (const listener of [...listeners]) {
    try {
      listener(envelope);
    } catch (_) {
      // One optional dashboard capability must not stop the timer.
    }
  }
  return true;
}

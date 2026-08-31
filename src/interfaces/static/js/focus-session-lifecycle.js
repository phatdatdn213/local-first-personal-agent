import {
  abandonFocusSession,
  beginFocusSession,
  completeFocusSession,
  normalizeFocusSessionState,
} from "./focus-session-state.js";
import { POMODORO_EVENTS } from "./pomodoro-events.js";
import { POMODORO_MODES } from "./pomodoro-state.js";

function focusPhaseDetails(event, snapshot) {
  const phaseId =
    snapshot?.phaseId ?? event.transition?.phaseId ?? null;
  const phaseStartedAt =
    snapshot?.phaseStartedAt ??
    event.transition?.phaseStartedAt ??
    null;
  const transitionSeconds = Number(event.transition?.plannedSeconds);
  const focusMinutes = Number(snapshot?.config?.focusMinutes);
  const plannedSeconds = Number.isSafeInteger(transitionSeconds)
    ? transitionSeconds
    : Number.isSafeInteger(focusMinutes)
      ? focusMinutes * 60
      : null;
  const automationRunId = snapshot?.autoRun?.runId ?? null;
  return {
    phaseId,
    phaseStartedAt,
    plannedSeconds,
    automationRunId,
  };
}

function ensureFocusSession(state, event, snapshot, todo, now) {
  const details = focusPhaseDetails(event, snapshot);
  if (
    typeof details.phaseId !== "string" ||
    !Number.isSafeInteger(details.phaseStartedAt) ||
    !Number.isSafeInteger(details.plannedSeconds)
  ) {
    return { state, changed: false };
  }
  if (state.activeSession?.id === details.phaseId) {
    if (
      state.activeSession.automationRunId === null &&
      typeof details.automationRunId === "string"
    ) {
      const enriched = normalizeFocusSessionState(
        {
          ...state,
          activeSession: {
            ...state.activeSession,
            automationRunId: details.automationRunId,
          },
        },
        now,
      );
      if (
        typeof enriched.activeSession?.automationRunId === "string"
      ) {
        return { state: enriched, changed: true };
      }
    }
    return { state, changed: false };
  }
  const withoutStale =
    state.activeSession === null
      ? state
      : abandonFocusSession(state, now);
  const started = beginFocusSession(
    withoutStale,
    {
      id: details.phaseId,
      automationRunId: details.automationRunId,
      todo,
      startedAt: details.phaseStartedAt,
      plannedSeconds: details.plannedSeconds,
    },
    now,
  );
  return {
    state: started ?? withoutStale,
    changed: started !== null,
  };
}

function abandonIfActive(state, now) {
  return state.activeSession === null
    ? { state, outcome: "unchanged", record: null }
    : {
        state: abandonFocusSession(state, now),
        outcome: "abandoned",
        record: null,
      };
}

export function reduceFocusSessionLifecycle(
  state,
  event,
  { todo = null, now = Date.now() } = {},
) {
  const normalizedState = normalizeFocusSessionState(state, now);
  const previousMode = event?.previous?.mode;
  const currentMode = event?.current?.mode;

  if (
    event?.type === POMODORO_EVENTS.phaseCompleted &&
    previousMode === POMODORO_MODES.focus
  ) {
    const ensured = ensureFocusSession(
      normalizedState,
      event,
      event.previous,
      todo,
      now,
    );
    const completed = completeFocusSession(
      ensured.state,
      event.occurredAt,
      now,
    );
    if (
      completed.record === null &&
      completed.state.activeSession !== null
    ) {
      return {
        state: abandonFocusSession(completed.state, now),
        outcome: "abandoned",
        record: null,
      };
    }
    return {
      state: completed.state,
      outcome: completed.record ? "completed" : "unchanged",
      record: completed.record,
    };
  }

  if (
    event?.type === POMODORO_EVENTS.initialized ||
    event?.type === POMODORO_EVENTS.storageSynced ||
    event?.type === POMODORO_EVENTS.phaseStarted ||
    event?.type === POMODORO_EVENTS.phasePaused
  ) {
    if (
      currentMode === POMODORO_MODES.focus &&
      event.current?.phaseId
    ) {
      const ensured = ensureFocusSession(
        normalizedState,
        event,
        event.current,
        todo,
        now,
      );
      return {
        state: ensured.state,
        outcome: ensured.changed ? "active" : "unchanged",
        record: null,
      };
    }
    return abandonIfActive(normalizedState, now);
  }

  if (
    event?.type === POMODORO_EVENTS.phaseReset ||
    event?.type === POMODORO_EVENTS.phaseSkipped ||
    event?.type === POMODORO_EVENTS.configApplied ||
    event?.type === POMODORO_EVENTS.cycleReset ||
    event?.type === POMODORO_EVENTS.phaseCompleted
  ) {
    return abandonIfActive(normalizedState, now);
  }

  return {
    state: normalizedState,
    outcome: "unchanged",
    record: null,
  };
}

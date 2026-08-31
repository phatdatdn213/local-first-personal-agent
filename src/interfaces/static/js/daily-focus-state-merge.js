import {
  DAILY_FOCUS_STATE_VERSION,
  normalizeDailyFocusState,
} from "./daily-focus-state-normalization.js";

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

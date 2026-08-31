export function createVoiceCommandRestartPolicy({
  listeningDurationMilliseconds,
  maxRestartDelayMilliseconds,
  maxSessionStartsPerActivation,
  nowFn = Date.now,
  restartDelayMilliseconds,
}) {
  let active = false;
  let consecutiveEmptySessions = 0;
  let expiresAt = 0;
  let sessionStarts = 0;

  function activate() {
    active = true;
    consecutiveEmptySessions = 0;
    expiresAt = nowFn() + listeningDurationMilliseconds;
    sessionStarts = 0;
    return expiresAt;
  }

  function deactivate() {
    active = false;
    consecutiveEmptySessions = 0;
    expiresAt = 0;
    sessionStarts = 0;
  }

  function availability() {
    if (!active) return Object.freeze({ allowed: false, reason: "inactive" });
    if (expiresAt > 0 && nowFn() >= expiresAt) {
      return Object.freeze({ allowed: false, reason: "deadline" });
    }
    if (sessionStarts >= maxSessionStartsPerActivation) {
      return Object.freeze({ allowed: false, reason: "session_quota" });
    }
    return Object.freeze({ allowed: true, reason: "available" });
  }

  function nextDelay() {
    const exponent = Math.min(consecutiveEmptySessions, 4);
    return Math.min(
      restartDelayMilliseconds * (2 ** exponent),
      maxRestartDelayMilliseconds,
    );
  }

  return Object.freeze({
    activate,
    availability,
    deactivate,
    expiresAt: () => expiresAt,
    nextDelay,
    noteEmptySession() {
      consecutiveEmptySessions += 1;
    },
    noteSessionStart() {
      sessionStarts += 1;
    },
    noteTranscript() {
      consecutiveEmptySessions = 0;
    },
  });
}

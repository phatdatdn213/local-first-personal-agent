function failure(reason) {
  return Object.freeze({ resolved: false, reason });
}

const UNSAFE_ACTION_ID_CHARACTERS =
  /[\u0000-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u;

function validActionId(value) {
  return (
    typeof value === "string" &&
    value.length >= 1 &&
    value.length <= 128 &&
    value.trim() === value &&
    !UNSAFE_ACTION_ID_CHARACTERS.test(value)
  );
}

function sameContext(current, expectedSessionId, expectedAuthRevision) {
  return (
    current?.sessionId === expectedSessionId &&
    current?.authRevision === expectedAuthRevision
  );
}

export function createBoundVoiceApproval({
  actionId,
  currentContext,
  expectedAuthRevision,
  expectedSessionId,
  resolve,
}) {
  if (
    !validActionId(actionId) ||
    typeof currentContext !== "function" ||
    typeof resolve !== "function"
  ) {
    return null;
  }

  let spent = false;
  return Object.freeze({
    async decide(decision) {
      if (spent) return failure("already_decided");
      if (!["once", "reject"].includes(decision)) {
        return failure("invalid_voice_decision");
      }
      if (
        !sameContext(
          currentContext(),
          expectedSessionId,
          expectedAuthRevision,
        )
      ) {
        return failure("context_changed");
      }

      // A valid spoken decision is single-use even when the network outcome is
      // ambiguous. Automatic retry would widen one utterance into two writes.
      spent = true;
      try {
        const outcome = await resolve(actionId, decision);
        return outcome?.resolved === true
          ? outcome
          : failure(outcome?.reason || "request_failed");
      } catch (_) {
        return failure("request_failed");
      }
    },
  });
}

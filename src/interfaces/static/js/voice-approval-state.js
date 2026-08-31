const UNSAFE_ACTION_ID_CHARACTERS =
  /[\u0000-\u001f\u007f-\u009f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u;
const MAX_ACTION_ID_CHARACTERS = 128;

function emptyApprovalIds(value) {
  return (
    (Array.isArray(value) && value.length === 0) ||
    (value instanceof Set && value.size === 0)
  );
}

function validActionId(value) {
  return (
    typeof value === "string" &&
    value.length >= 1 &&
    value.length <= MAX_ACTION_ID_CHARACTERS &&
    value.trim() === value &&
    !UNSAFE_ACTION_ID_CHARACTERS.test(value)
  );
}

function approvableAction(value) {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return null;
  }
  const presentation = value.presentation;
  if (
    !presentation ||
    typeof presentation !== "object" ||
    Array.isArray(presentation) ||
    presentation.can_approve !== true ||
    !validActionId(value.id)
  ) {
    return null;
  }
  return value;
}

function onlyApprovableAction(pending) {
  if (!Array.isArray(pending) || pending.length !== 1) return null;
  return approvableAction(pending[0]);
}

export function selectVoiceApprovalCandidate(beforeIds, pending) {
  if (!emptyApprovalIds(beforeIds)) return null;
  const action = onlyApprovableAction(pending);
  return action === null
    ? null
    : Object.freeze({ actionId: action.id });
}

export function matchesBoundVoiceApproval(actionId, pending) {
  if (!validActionId(actionId)) return false;
  const action = onlyApprovableAction(pending);
  return action !== null && action.id === actionId;
}

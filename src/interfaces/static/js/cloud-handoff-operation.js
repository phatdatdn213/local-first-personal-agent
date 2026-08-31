export function createExclusiveOperationGate() {
  let active = false;
  return Object.freeze({
    active() {
      return active;
    },
    begin() {
      if (active) return false;
      active = true;
      return true;
    },
    finish() {
      if (!active) return false;
      active = false;
      return true;
    },
  });
}

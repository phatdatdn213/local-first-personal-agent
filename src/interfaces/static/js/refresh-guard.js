export function hasDirtyOrFocusedInput(
  container,
  {
    activeElement = globalThis.document?.activeElement ?? null,
    selector = "input, textarea, select",
  } = {},
) {
  if (!container || typeof container.querySelectorAll !== "function") {
    return false;
  }
  const inputs = Array.from(container.querySelectorAll(selector));
  return (
    inputs.some(
      (input) =>
        "defaultValue" in input && String(input.value) !== String(input.defaultValue),
    ) ||
    (activeElement !== null &&
      container.contains?.(activeElement) === true &&
      inputs.includes(activeElement))
  );
}

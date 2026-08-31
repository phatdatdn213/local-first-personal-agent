export function bindPublicConfirmationGuard({
  form,
  confirmation,
  onInvalidated = () => {},
}) {
  if (
    !form ||
    typeof form.addEventListener !== "function" ||
    !confirmation
  ) {
    throw new TypeError("Public confirmation guard requires a form and checkbox.");
  }
  const invalidate = () => {
    if (!confirmation.checked) return false;
    confirmation.checked = false;
    onInvalidated();
    return true;
  };

  const invalidateFromForm = (event) => {
    if (event?.target === confirmation) return false;
    return invalidate();
  };
  form.addEventListener("input", invalidateFromForm);
  form.addEventListener("change", invalidateFromForm);
  return invalidate;
}

export async function copyCompleteCloudPrompt(
  promptElement,
  {
    navigatorRef = globalThis.navigator,
    documentRef = globalThis.document,
  } = {},
) {
  const fullPrompt = String(promptElement?.value || "");
  if (!fullPrompt) return false;

  if (typeof navigatorRef?.clipboard?.writeText === "function") {
    await navigatorRef.clipboard.writeText(fullPrompt);
    return true;
  }

  promptElement.focus();
  promptElement.select();
  if (!documentRef?.execCommand?.("copy")) throw new Error("copy denied");
  promptElement.setSelectionRange(0, 0);
  return true;
}

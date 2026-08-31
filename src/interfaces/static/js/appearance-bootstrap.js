(() => {
  "use strict";

  const storageKey = "tro-li-appearance-theme-v1";
  const cleanTheme = "clean";
  const activeThemes = new Set([cleanTheme, "cloudy", "focus"]);
  let storedTheme = null;
  try {
    storedTheme = globalThis.localStorage?.getItem(storageKey) ?? null;
  } catch {
    storedTheme = null;
  }
  const candidate = storedTheme?.trim();
  const normalizedTheme = activeThemes.has(candidate) ? candidate : cleanTheme;
  globalThis.document?.documentElement?.setAttribute(
    "data-appearance-theme",
    normalizedTheme,
  );
})();

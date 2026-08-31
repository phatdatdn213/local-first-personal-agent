function deepFreeze(value) {
  if (!value || typeof value !== "object" || Object.isFrozen(value)) {
    return value;
  }
  for (const item of Object.values(value)) deepFreeze(item);
  return Object.freeze(value);
}

export const LANGUAGE_COACH_REGISTRY_VERSION = "language_coach_languages.v1";

export const LANGUAGE_COACH_LANGUAGES = deepFreeze([
  {
    id: "en",
    label: "English",
    targetName: "tiếng Anh",
    levelFramework: {
      id: "cefr",
      label: "CEFR",
    },
    levels: [
      {
        id: "pre_a1",
        label: "Trước A1",
        description: "mới làm quen",
      },
      { id: "a1", label: "A1", description: "sơ cấp ban đầu" },
      { id: "a2", label: "A2", description: "sơ cấp" },
      { id: "b1", label: "B1", description: "trung cấp" },
      { id: "b2", label: "B2", description: "trung cấp cao" },
      { id: "c1", label: "C1", description: "nâng cao" },
      { id: "c2", label: "C2", description: "thành thạo" },
    ],
  },
]);

const languageById = new Map(
  LANGUAGE_COACH_LANGUAGES.map((language) => [language.id, language]),
);

export function listLanguageCoachLanguages() {
  return LANGUAGE_COACH_LANGUAGES;
}

export function getLanguageCoachLanguage(id) {
  return typeof id === "string" ? languageById.get(id) || null : null;
}

export function getLanguageCoachLevel(languageId, levelId) {
  const language = getLanguageCoachLanguage(languageId);
  if (!language || typeof levelId !== "string") return null;
  return language.levels.find((level) => level.id === levelId) || null;
}

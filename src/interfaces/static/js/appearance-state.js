export const APPEARANCE_STORAGE_KEY = "tro-li-appearance-theme-v1";
export const DEFAULT_APPEARANCE_THEME_ID = "clean";

export const APPEARANCE_THEME_REGISTRY = Object.freeze([
  Object.freeze({
    available: true,
    description: "Giao diện tối hiện tại, gọn và rõ ràng.",
    id: "clean",
    label: "Gọn gàng",
  }),
  Object.freeze({
    available: true,
    description: "Pastel sáng, mây tĩnh và surface rõ chữ.",
    id: "cloudy",
    label: "Mây Bông",
  }),
  Object.freeze({
    available: true,
    description: "Tối gần đen, tương phản cao và giảm chi tiết trang trí.",
    id: "focus",
    label: "Tập trung",
  }),
]);

const THEMES_BY_ID = new Map(
  APPEARANCE_THEME_REGISTRY.map((theme) => [theme.id, theme]),
);

export function normalizeAppearanceThemeId(value) {
  if (typeof value !== "string") return DEFAULT_APPEARANCE_THEME_ID;
  const candidate = value.trim();
  return THEMES_BY_ID.get(candidate)?.available
    ? candidate
    : DEFAULT_APPEARANCE_THEME_ID;
}

export function listAvailableAppearanceThemes() {
  return Object.freeze(
    APPEARANCE_THEME_REGISTRY.filter((theme) => theme.available),
  );
}

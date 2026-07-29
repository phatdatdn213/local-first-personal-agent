export function element(id) {
  const value = document.getElementById(id);
  if (!value) throw new Error(`Thiếu dashboard element: ${id}`);
  return value;
}

export function escapeHtml(value) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (character) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;",
      })[character],
  );
}

export function renderList(container, items, renderItem) {
  container.innerHTML = items.length
    ? items.map(renderItem).join("")
    : '<div class="empty">Không có dữ liệu</div>';
}

export function validTodoId(value) {
  return Number.isSafeInteger(Number(value)) && Number(value) > 0;
}

export function formatLocalTime(value) {
  if (!value) return "";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? String(value)
    : parsed.toLocaleString("vi-VN");
}

export function reminderInputValue(value) {
  if (!value) return "";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "";
  const local = new Date(
    parsed.getTime() - parsed.getTimezoneOffset() * 60_000,
  );
  return local.toISOString().slice(0, 16);
}

function escapeHtml(value) {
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

function timestamp(value) {
  const parsed = Date.parse(String(value || ""));
  return Number.isFinite(parsed) ? parsed : null;
}

function localDateKey(now) {
  const date = new Date(now);
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function formatLocalTime(value) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function todayDateLabel(now = Date.now()) {
  return new Intl.DateTimeFormat("vi-VN", {
    dateStyle: "full",
  }).format(new Date(now));
}

export function renderTodayTodos(items, limit = 3) {
  const todos = (Array.isArray(items) ? items : [])
    .filter(
      (item) =>
        Number.isSafeInteger(Number(item?.id)) &&
        Number(item.id) > 0 &&
        typeof item?.title === "string" &&
        item.title.trim(),
    )
    .slice(0, Math.max(0, Number(limit) || 0));
  if (!todos.length) {
    return '<p class="meta">Không có Todo active. Bạn có thể tạo việc mới qua Chat.</p>';
  }
  return `<ol class="today-list">${todos
    .map(
      (todo) =>
        `<li><span>${escapeHtml(todo.title.trim())}</span></li>`,
    )
    .join("")}</ol>`;
}

export function renderTodayNextEvent(items, now = Date.now()) {
  const currentTime = Number(now);
  const events = (Array.isArray(items) ? items : [])
    .map((event) => {
      const startAt = timestamp(event?.start_at);
      const endAt = timestamp(event?.end_at);
      return {
        title:
          typeof event?.title === "string" && event.title.trim()
            ? event.title.trim()
            : "Sự kiện chưa có tiêu đề",
        startAt,
        endAt,
      };
    })
    .filter(
      (event) =>
        event.startAt !== null &&
        (event.startAt >= currentTime ||
          (event.endAt !== null && event.endAt > currentTime)),
    )
    .sort((left, right) => left.startAt - right.startAt);

  if (!events.length) {
    return '<p class="meta">Không có lịch sắp tới trong 14 ngày.</p>';
  }
  const event = events[0];
  const ongoing =
    event.startAt <= currentTime &&
    event.endAt !== null &&
    event.endAt > currentTime;
  return `
    <h3>${escapeHtml(event.title)}</h3>
    <p class="meta">${ongoing ? "Đang diễn ra" : escapeHtml(formatLocalTime(event.startAt))}</p>
  `;
}

export function renderTodayBriefing(items, now = Date.now()) {
  const dateKey = localDateKey(now);
  const briefing = (Array.isArray(items) ? items : []).find(
    (item) => item?.local_date === dateKey,
  );
  if (!briefing) {
    return '<p class="meta">Chưa có bản tin cho hôm nay.</p>';
  }
  const eventCount = Number.isSafeInteger(briefing.event_count)
    ? Math.max(0, briefing.event_count)
    : Array.isArray(briefing.events)
      ? briefing.events.length
      : 0;
  const delivery =
    briefing.notification_status === "delivered"
      ? "Đã gửi thông báo local"
      : briefing.notification_status === "failed"
        ? "Thông báo local chưa gửi được"
        : "Đang chờ thông báo local";
  return `
    <h3>${eventCount} lịch trong ngày</h3>
    <p class="meta">${delivery}</p>
  `;
}

import { escapeHtml, formatLocalTime } from "./ui.js";

const DELIVERY_LABELS = {
  pending: "Đang chờ thông báo",
  delivered: "Đã thông báo",
  failed: "Thông báo thất bại",
};

function numericTimestamp(value) {
  const parsed = Date.parse(String(value || ""));
  return Number.isFinite(parsed) ? parsed : null;
}

function normalizedEvent(event) {
  if (!event || typeof event !== "object") return null;
  const startAt = numericTimestamp(event.start_at);
  if (startAt === null) return null;
  const endAt = numericTimestamp(event.end_at);
  return {
    title:
      typeof event.title === "string" && event.title
        ? event.title
        : "Lịch không tiêu đề",
    startAt,
    startAtText: event.start_at,
    endAt: endAt !== null && endAt > startAt ? endAt : null,
    endAtText: endAt !== null && endAt > startAt ? event.end_at : null,
    location: typeof event.location === "string" ? event.location : "",
  };
}

function eventState(event, nowTimestamp) {
  if (event.startAt > nowTimestamp) return ["Sắp tới", "upcoming"];
  if (event.endAt !== null && event.endAt > nowTimestamp) {
    return ["Đang diễn ra", "ongoing"];
  }
  return ["Đã qua", "past"];
}

function renderEvent(event, nowTimestamp) {
  const [stateLabel, stateClass] = eventState(event, nowTimestamp);
  const timeRange = event.endAtText
    ? `${formatLocalTime(event.startAtText)} – ${formatLocalTime(event.endAtText)}`
    : formatLocalTime(event.startAtText);
  const location = event.location
    ? `<p class="meta">${escapeHtml(event.location)}</p>`
    : "";
  return `
    <div class="morning-briefing-event">
      <div>
        <strong>${escapeHtml(event.title)}</strong>
        <p class="meta">${escapeHtml(timeRange)}</p>
        ${location}
      </div>
      <span class="briefing-event-state ${stateClass}">
        ${stateLabel}
      </span>
    </div>
  `;
}

function normalizedBriefings(payload) {
  if (!Array.isArray(payload)) return [];
  return payload
    .filter(
      (item) =>
        item &&
        typeof item === "object" &&
        typeof item.local_date === "string" &&
        /^\d{4}-\d{2}-\d{2}$/u.test(item.local_date),
    )
    .map((item) => {
      const events = Array.isArray(item.events)
        ? item.events.map(normalizedEvent).filter(Boolean)
        : [];
      events.sort((left, right) => left.startAt - right.startAt);
      return {
        localDate: item.local_date,
        generatedAt:
          typeof item.created_at === "string" ? item.created_at : "",
        eventCount:
          Number.isSafeInteger(item.event_count) && item.event_count >= 0
            ? item.event_count
            : events.length,
        notificationStatus:
          typeof item.notification_status === "string"
            ? item.notification_status
            : "pending",
        events,
      };
    })
    .sort((left, right) => right.localDate.localeCompare(left.localDate));
}

export function renderMorningBriefings(payload, now = Date.now(), openSections = new Set()) {
  const briefings = normalizedBriefings(payload);
  if (!briefings.length) {
    return '<div class="empty">Chưa có bản tin sáng.</div>';
  }
  const nowTimestamp = Number.isFinite(Number(now)) ? Number(now) : Date.now();
  return briefings
    .map((briefing, index) => {
      if (index && !briefing.eventCount && !briefing.events.length) return "";
      const date = briefing.localDate;
      const dateMarkup = `<time datetime="${date}">${date.split("-").reverse().join("/")}</time>`;
      const deliveryLabel =
        DELIVERY_LABELS[briefing.notificationStatus] || "Trạng thái không xác định";
      const generated = briefing.generatedAt
        ? ` · Tạo lúc ${escapeHtml(formatLocalTime(briefing.generatedAt))}`
        : "";
      const eventMarkup = (events) => events.map((event) => renderEvent(event, nowTimestamp)).join("");
      const noEvents = '<p class="meta morning-briefing-empty">Bản tin này không có lịch.</p>';
      const meta = `<p class="meta">${deliveryLabel}${generated}</p>`;
      if (index > 0) {
        return `
          <details class="card morning-briefing-card" data-briefing-disclosure="${date}"${openSections.has(date) ? " open" : ""}>
            <summary class="morning-briefing-heading">${dateMarkup}<strong>${briefing.eventCount} sự kiện</strong></summary>
            ${meta}
            <div class="morning-briefing-events">${eventMarkup(briefing.events) || noEvents}</div>
          </details>
        `;
      }
      const upcoming = briefing.events.filter((event) => eventState(event, nowTimestamp)[1] !== "past");
      const past = briefing.events.filter((event) => eventState(event, nowTimestamp)[1] === "past");
      const key = `past-${date}`;
      const currentEvents = eventMarkup(upcoming) || (past.length
        ? '<p class="meta morning-briefing-empty">Không còn lịch sắp tới trong bản tin.</p>'
        : noEvents);
      return `
        <article class="card morning-briefing-card">
          <div class="morning-briefing-heading">
            <h3>Bản tin gần nhất ${dateMarkup}</h3>
            <strong>${briefing.eventCount} sự kiện</strong>
          </div>
          ${meta}
          <div class="morning-briefing-events">${currentEvents}</div>
          ${past.length ? `
            <details class="morning-briefing-past" data-briefing-disclosure="${key}"${openSections.has(key) ? " open" : ""}>
              <summary>Lịch đã qua (${past.length})</summary>
              ${eventMarkup(past)}
            </details>
          ` : ""}
        </article>
      `;
    })
    .join("");
}

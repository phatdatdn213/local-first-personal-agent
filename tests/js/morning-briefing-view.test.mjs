import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function dataModule(path) {
  const source = await readFile(new URL(path, import.meta.url), "utf8");
  return `data:text/javascript;base64,${Buffer.from(source).toString("base64")}`;
}

const uiUrl = await dataModule("../../src/interfaces/static/js/ui.js");
const viewSource = await readFile(
  new URL(
    "../../src/interfaces/static/js/morning-briefing-view.js",
    import.meta.url,
  ),
  "utf8",
);
const linkedViewSource = viewSource.replace(
  '"./ui.js"',
  JSON.stringify(uiUrl),
);
const view = await import(
  `data:text/javascript;base64,${Buffer.from(linkedViewSource).toString("base64")}`
);

const { renderMorningBriefings } = view;
const NOW = Date.parse("2026-07-27T08:00:00+07:00");

test("renders a stable empty state for missing or malformed payloads", () => {
  assert.match(renderMorningBriefings([], NOW), /Chưa có bản tin sáng/);
  assert.match(renderMorningBriefings(null, NOW), /Chưa có bản tin sáng/);
  assert.match(
    renderMorningBriefings([{ local_date: 27 }], NOW),
    /Chưa có bản tin sáng/,
  );
});

test("escapes local calendar content and labels event timing", () => {
  const html = renderMorningBriefings(
    [
      {
        local_date: "2026-07-27",
        created_at: "2026-07-27T00:00:00Z",
        event_count: 3,
        notification_status: "delivered",
        events: [
          {
            title: "<script>CUSTOMER</script>",
            start_at: "2026-07-27T07:00:00+07:00",
            end_at: "2026-07-27T07:30:00+07:00",
            location: 'Phòng "A" <private>',
          },
          {
            title: "Đang diễn ra",
            start_at: "2026-07-27T07:45:00+07:00",
            end_at: "2026-07-27T08:30:00+07:00",
          },
          {
            title: "Sắp tới",
            start_at: "2026-07-27T09:00:00+07:00",
          },
        ],
      },
    ],
    NOW,
  );

  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;CUSTOMER&lt;\/script&gt;/);
  assert.match(html, /Phòng &quot;A&quot; &lt;private&gt;/);
  assert.match(html, /Đã qua/);
  assert.match(html, /Đang diễn ra/);
  assert.match(html, /Sắp tới/);
  assert.match(html, /Đã thông báo/);
  assert.match(html, /data-briefing-disclosure="past-2026-07-27">/);
  assert.ok(html.indexOf("Sắp tới") < html.indexOf("Lịch đã qua"));
});

test("sorts newest briefings and event times without mutating payload", () => {
  const payload = [
    {
      local_date: "2026-07-26",
      event_count: 1,
      events: [{ title: "Hẹn hôm trước", start_at: "2026-07-26T09:00:00+07:00" }],
    },
    {
      local_date: "2026-07-27",
      event_count: 2,
      events: [
        { title: "Muộn", start_at: "2026-07-27T10:00:00+07:00" },
        { title: "Sớm", start_at: "2026-07-27T09:00:00+07:00" },
        { title: "Bị loại", start_at: "invalid" },
      ],
    },
  ];

  const html = renderMorningBriefings(payload, NOW);

  assert.ok(html.indexOf("2026-07-27") < html.indexOf("2026-07-26"));
  assert.ok(html.indexOf("Sớm") < html.indexOf("Muộn"));
  assert.doesNotMatch(html, /Bị loại/);
  assert.match(html, /data-briefing-disclosure="2026-07-26">/);
  assert.match(
    renderMorningBriefings(payload, NOW, new Set(["2026-07-26"])),
    /data-briefing-disclosure="2026-07-26" open>/,
  );
  assert.equal(payload[1].events[0].title, "Muộn");
});

test("hides empty history but keeps the latest briefing and older days with events", () => {
  const html = renderMorningBriefings(
    [
      { local_date: "2026-07-26", event_count: 0, events: [] },
      { local_date: "2026-07-27", event_count: 0, events: [] },
      { local_date: "2026-07-25", event_count: 1, events: [] },
      {
        local_date: "2026-07-24",
        event_count: 0,
        events: [{ title: "Lịch cũ", start_at: "2026-07-24T09:00:00+07:00" }],
      },
    ],
    NOW,
    new Set(["2026-07-26"]),
  );

  assert.match(html, /Bản tin gần nhất <time datetime="2026-07-27"/u);
  assert.match(html, /Bản tin này không có lịch\./u);
  assert.doesNotMatch(html, /2026-07-26/u);
  assert.match(html, /data-briefing-disclosure="2026-07-25">/u);
  assert.match(html, /data-briefing-disclosure="2026-07-24">/u);
  assert.match(html, /Lịch cũ/u);
});

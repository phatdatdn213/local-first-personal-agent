import { createTodayFeature } from "/static/js/features/today/index.js";

const now = Date.now();
const todos = Object.freeze([
  Object.freeze({ id: 7, title: "Hoàn thiện Daily Cockpit" }),
  Object.freeze({ id: 8, title: "Rà soát kế hoạch tuần" }),
  Object.freeze({ id: 9, title: "Chuẩn bị ghi chú cho cuộc họp" }),
]);

function openPanel(panelName) {
  const target = document.getElementById(panelName);
  if (!target) return false;
  for (const panel of document.querySelectorAll(".panel")) {
    panel.hidden = panel !== target;
    panel.classList.toggle("active", panel === target);
  }
  return true;
}

const feature = createTodayFeature({
  async loadContext({ localDate }) {
    return Object.freeze({
      activity: Object.freeze({
        available: true,
        review: Object.freeze({
          daily_goals: Object.freeze([
            Object.freeze({
              completed_sessions: 1,
              local_date: localDate,
              status: "in_progress",
              target_sessions: 3,
            }),
          ]),
        }),
      }),
      projects: Object.freeze({
        available: true,
        projects: Object.freeze([
          Object.freeze({
            id: 12,
            milestones: Object.freeze([
              Object.freeze({
                id: 31,
                sequence: 2,
                status: "pending",
                title: "Cockpit sẵn sàng dùng",
              }),
            ]),
            status: "active",
            title: "Frontend local-first",
            todos: Object.freeze([
              Object.freeze({ id: 7, milestone_id: 31 }),
            ]),
          }),
        ]),
      }),
    });
  },
  onOpenPanel: openPanel,
});

feature.initialize({ mountElement: document.getElementById("today") });
await feature.refresh({
  loadCockpit: true,
  now,
  values: {
    calendar: [
      {
        end_at: new Date(now + 5_400_000).toISOString(),
        start_at: new Date(now + 3_600_000).toISOString(),
        title: "Review kế hoạch ngày",
      },
    ],
    focus: {
      dailyFocus: { summary: { targetSessions: 2 } },
      focusSession: {
        activeSession: null,
        today: { sessions: 1 },
      },
      pomodoro: {
        mode: "focus",
        remainingSeconds: 1_500,
        running: false,
      },
    },
    todos,
  },
});

document.documentElement.dataset.visualReady = "true";

const MAX_TODOS = 50;
const MAX_PROJECTS = 6;
const MAX_TEXT = 256;

function boundedText(value, fallback = "") {
  return typeof value === "string" && value.trim()
    ? value.trim().slice(0, MAX_TEXT)
    : fallback;
}

function positiveId(value) {
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
}

function finiteNonNegative(value) {
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
}

function timestamp(value) {
  const parsed = Date.parse(String(value || ""));
  return Number.isFinite(parsed) ? parsed : null;
}

export function localDateKey(now = Date.now(), timezone = "UTC") {
  try {
    const parts = new Intl.DateTimeFormat("en-CA", {
      day: "2-digit",
      month: "2-digit",
      timeZone: timezone,
      year: "numeric",
    }).formatToParts(new Date(now));
    const values = Object.fromEntries(
      parts.map((part) => [part.type, part.value]),
    );
    return `${values.year}-${values.month}-${values.day}`;
  } catch (_) {
    return new Date(now).toISOString().slice(0, 10);
  }
}

export function browserTimezone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
  } catch (_) {
    return "UTC";
  }
}

function normalizeTodos(items) {
  const todos = [];
  const seen = new Set();
  for (const item of Array.isArray(items) ? items : []) {
    const id = positiveId(item?.id);
    const title = boundedText(item?.title);
    if (id === null || !title || seen.has(id)) continue;
    seen.add(id);
    todos.push(
      Object.freeze({
        dueAt: boundedText(item?.due_at),
        id,
        title,
      }),
    );
    if (todos.length >= MAX_TODOS) break;
  }
  return Object.freeze(todos);
}

function normalizeCalendar(items, now) {
  const events = [];
  for (const item of Array.isArray(items) ? items : []) {
    const startAt = timestamp(item?.start_at);
    const endAt = timestamp(item?.end_at);
    if (
      startAt === null ||
      (startAt < now && (endAt === null || endAt <= now))
    ) {
      continue;
    }
    events.push(
      Object.freeze({
        endAt,
        ongoing: startAt <= now && endAt !== null && endAt > now,
        startAt,
        title: boundedText(item?.title, "Sự kiện chưa có tiêu đề"),
      }),
    );
  }
  events.sort((left, right) => left.startAt - right.startAt);
  return events[0] ?? null;
}

function normalizeMilestones(items) {
  return (Array.isArray(items) ? items : [])
    .map((item) => {
      const id = positiveId(item?.id);
      if (id === null) return null;
      return Object.freeze({
        id,
        sequence: finiteNonNegative(item?.sequence),
        status: boundedText(item?.status, "unknown"),
        title: boundedText(item?.title, "Milestone chưa có tiêu đề"),
      });
    })
    .filter(Boolean);
}

function normalizeProjects(items) {
  const result = [];
  for (const project of Array.isArray(items) ? items : []) {
    const id = positiveId(project?.id);
    if (id === null || !["active", "paused"].includes(project?.status)) {
      continue;
    }
    const milestones = normalizeMilestones(project?.milestones);
    const milestoneById = new Map(milestones.map((item) => [item.id, item]));
    const todoRelations = [];
    for (const relation of Array.isArray(project?.todos) ? project.todos : []) {
      const todoId = positiveId(relation?.id ?? relation?.todo_id);
      if (todoId === null) continue;
      const milestoneId = positiveId(relation?.milestone_id);
      todoRelations.push(
        Object.freeze({
          milestone:
            milestoneId === null
              ? null
              : milestoneById.get(milestoneId) ?? null,
          todoId,
        }),
      );
    }
    result.push(
      Object.freeze({
        id,
        relations: Object.freeze(todoRelations),
        status: project.status,
        title: boundedText(project?.title, "Project chưa có tiêu đề"),
      }),
    );
    if (result.length >= MAX_PROJECTS) break;
  }
  return Object.freeze(result);
}

function relatedProjects(projects, selectedTodoId) {
  if (selectedTodoId === null) return Object.freeze([]);
  return Object.freeze(
    projects.flatMap((project) =>
      project.relations
        .filter((relation) => relation.todoId === selectedTodoId)
        .map((relation) =>
          Object.freeze({
            id: project.id,
            milestone: relation.milestone,
            status: project.status,
            title: project.title,
          }),
        ),
    ),
  );
}

function dailyTarget(review, localDate) {
  const item = (
    Array.isArray(review?.daily_goals) ? review.daily_goals : []
  ).find((candidate) => candidate?.local_date === localDate);
  if (!item) return null;
  const target = Number(item.target_sessions);
  return Object.freeze({
    completedSessions: finiteNonNegative(item.completed_sessions),
    status: boundedText(item.status, "unknown"),
    targetSessions: Number.isSafeInteger(target) && target >= 0 ? target : null,
  });
}

function focusSnapshot(value) {
  const pomodoro = value?.pomodoro ?? {};
  const session = value?.focusSession ?? {};
  const daily = value?.dailyFocus?.summary ?? {};
  return Object.freeze({
    activeTodoTitle: boundedText(session?.activeSession?.todoTitle),
    completedSessions: finiteNonNegative(session?.today?.sessions),
    dailyPlanTarget: finiteNonNegative(daily?.targetSessions),
    mode: boundedText(pomodoro?.mode, "focus"),
    remainingSeconds: finiteNonNegative(pomodoro?.remainingSeconds),
    running: pomodoro?.running === true,
    sessionActive:
      session?.activeSession !== null &&
      session?.activeSession !== undefined,
  });
}

export function buildTodayCockpitSnapshot(
  {
    activity = null,
    calendar = [],
    focus = null,
    projects = [],
    selectedTodoId = null,
    todos = [],
  } = {},
  { now = Date.now(), timezone = browserTimezone() } = {},
) {
  const normalizedTodos = normalizeTodos(todos);
  const selectedId = positiveId(selectedTodoId);
  const selectedTodo =
    normalizedTodos.find((todo) => todo.id === selectedId) ?? null;
  const normalizedProjects = normalizeProjects(projects);
  const localDate = localDateKey(now, timezone);
  return Object.freeze({
    calendar: normalizeCalendar(calendar, now),
    dailyTarget: dailyTarget(activity, localDate),
    focus: focusSnapshot(focus),
    localDate,
    relatedProjects: relatedProjects(normalizedProjects, selectedTodo?.id ?? null),
    selectedTodo,
    timezone,
    todos: normalizedTodos,
  });
}

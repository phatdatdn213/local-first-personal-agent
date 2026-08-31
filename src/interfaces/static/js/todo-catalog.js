let todoCatalog = new Map();

function validTodoId(value) {
  return (
    typeof value === "number" &&
    Number.isSafeInteger(value) &&
    value > 0
  );
}

function todoSnapshot(todo) {
  const id = todo?.id;
  if (!validTodoId(id) || typeof todo?.title !== "string") return null;
  const title = todo.title.trim();
  if (!title) return null;
  if (!["active", "completed", "archived"].includes(todo.status)) {
    return null;
  }
  return Object.freeze({ id, title, status: todo.status });
}

export function replaceTodoCatalog(items) {
  todoCatalog = new Map(
    (Array.isArray(items) ? items : [])
      .map(todoSnapshot)
      .filter((todo) => todo !== null)
      .map((todo) => [todo.id, todo]),
  );
}

export function getTodoById(value) {
  return validTodoId(value) ? todoCatalog.get(value) : undefined;
}

export function listActiveTodoOptions() {
  return Object.freeze(
    [...todoCatalog.values()]
      .filter((todo) => todo.status === "active")
      .map((todo) => Object.freeze({ id: todo.id, title: todo.title })),
  );
}

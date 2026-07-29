import { api } from "./api.js";
import {
  checkTodoReminders,
  initializeTodoReminders,
  setTodoReminder,
} from "./todo-reminders.js";
import {
  listActiveTodoOptions,
  replaceTodoCatalog,
} from "./todo-catalog.js";
import { resourceCommand } from "./resource-actions.js";
import { hasDirtyOrFocusedInput } from "./refresh-guard.js";
import { renderTodos } from "./todo-view.js";
import { element } from "./ui.js";

let queueCommand = async () => {};

export function hasTodoDraft(
  container = element("todos-list"),
  activeElement = document.activeElement,
) {
  return hasDirtyOrFocusedInput(container, {
    activeElement,
    selector: 'input[type="datetime-local"]',
  });
}

async function handleTodoClick(event) {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.todoAction) {
    const command = resourceCommand(
      button.dataset.todoAction,
      button.dataset.todoId,
    );
    if (command) await queueCommand(command);
    return;
  }
  if (button.dataset.setTodoReminder) {
    await setTodoReminder(Number(button.dataset.setTodoReminder));
  }
}

export async function fetchTodos() {
  return api("/todos?status=all");
}

export function applyTodos(todos, { background = false } = {}) {
  replaceTodoCatalog(todos);
  const preservedDraft = background && hasTodoDraft();
  if (!preservedDraft) renderTodos(todos);
  checkTodoReminders(todos);
  return {
    options: listActiveTodoOptions(),
    preservedDraft,
    todos,
  };
}

export async function loadTodos(options = {}) {
  const result = applyTodos(await fetchTodos(), options);
  return result.options;
}

export function initializeTodos({ onCommand }) {
  queueCommand = onCommand;
  initializeTodoReminders({ onCommand });
  element("todos-list").addEventListener("click", (event) => {
    void handleTodoClick(event);
  });
}

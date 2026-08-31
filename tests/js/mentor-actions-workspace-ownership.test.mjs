import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

async function source(name) {
  return readFile(
    new URL(`../../src/interfaces/static/js/${name}`, import.meta.url),
    "utf8",
  );
}

test("Specialist Workspace owns exact Mentor actions and read-only Review Center", async () => {
  const [
    app,
    facade,
    projectController,
    reviewController,
    reviewView,
    todoController,
    workspace,
  ] = await Promise.all([
    source("app.js"),
    source("cloud-handoff.js"),
    source("mentor-project-execution-controller.js"),
    source("handoff-review-center.js"),
    source("handoff-review-view.js"),
    source("mentor-todo-controller.js"),
    source("specialist-workspace.js"),
  ]);

  assert.match(facade, /createMentorTodoController/);
  assert.match(facade, /createMentorProjectExecutionController/);
  assert.doesNotMatch(facade, /mentor-todo-proposals/);
  assert.doesNotMatch(facade, /mentor-project-execution\/actions/);
  assert.match(workspace, /initializeHandoffReviewCenter/);
  assert.doesNotMatch(app, /initializeHandoffReviewCenter/);

  assert.equal(
    [...todoController.matchAll(/method:\s*"POST"/gu)].length,
    1,
  );
  assert.equal(
    [...projectController.matchAll(/method:\s*"POST"/gu)].length,
    1,
  );
  assert.doesNotMatch(reviewController, /method:\s*["'](?:POST|PATCH|DELETE)["']/u);
  assert.doesNotMatch(reviewController, /cancel|resolve|delete/iu);
  assert.doesNotMatch(reviewView, /raw_(?:prompt|result)|secret/iu);
});

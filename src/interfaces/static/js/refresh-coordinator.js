export const REFRESH_MODES = Object.freeze({
  foreground: "foreground",
  background: "background",
});

function normalizeMode(value) {
  const mode = value ?? REFRESH_MODES.foreground;
  if (!Object.values(REFRESH_MODES).includes(mode)) {
    throw new TypeError(`Chế độ refresh không hợp lệ: ${String(mode)}`);
  }
  return mode;
}

function normalizeTasks(tasks) {
  if (tasks === null || typeof tasks !== "object" || Array.isArray(tasks)) {
    throw new TypeError("Refresh tasks phải là một object chứa các function.");
  }
  const entries = Object.entries(tasks);
  for (const [name, task] of entries) {
    if (typeof task !== "function") {
      throw new TypeError(`Refresh task “${name}” phải là một function.`);
    }
  }
  return entries;
}

function skippedOutcome({ mode, reason, revision = null, activeRevision = null }) {
  return Object.freeze({
    started: false,
    mode,
    revision,
    activeRevision,
    reason,
  });
}

function createDeferred() {
  let resolve;
  const promise = new Promise((next) => {
    resolve = next;
  });
  return { promise, resolve };
}

/**
 * Coordinate independent refresh tasks without coupling them to the DOM.
 *
 * - Tasks in one batch run concurrently and settle independently.
 * - A background request is skipped while another batch is active.
 * - A foreground request waits for the active batch; only the newest queued
 *   foreground request is retained.
 * - A newer foreground request or invalidate() makes older results stale.
 *
 * Consumers should check both outcome.stale and isCurrent(outcome.revision)
 * immediately before applying returned values to mutable UI state.
 */
export function createRefreshCoordinator() {
  let latestRevision = 0;
  let active = null;
  let queuedForeground = null;

  function getState() {
    return Object.freeze({
      revision: latestRevision,
      refreshing: active !== null,
      activeMode: active?.mode ?? null,
      activeRevision: active?.revision ?? null,
      queuedForegroundRevision: queuedForeground?.revision ?? null,
    });
  }

  function isCurrent(revision) {
    return Number.isSafeInteger(revision) && revision === latestRevision;
  }

  function settleQueuedAs(reason) {
    if (queuedForeground === null) return;
    const queued = queuedForeground;
    queuedForeground = null;
    queued.resolve(
      skippedOutcome({
        mode: queued.mode,
        reason,
        revision: queued.revision,
        activeRevision: active?.revision ?? null,
      }),
    );
  }

  function start(request) {
    const execution = execute(request);
    active = {
      mode: request.mode,
      revision: request.revision,
      promise: execution,
    };
    return execution;
  }

  async function execute(request) {
    const settledValues = await Promise.allSettled(
      request.entries.map(([, task]) => Promise.resolve().then(() => task())),
    );
    const results = Object.freeze(
      Object.fromEntries(
        request.entries.map(([name], index) => [
          name,
          Object.freeze(settledValues[index]),
        ]),
      ),
    );
    const outcome = Object.freeze({
      started: true,
      mode: request.mode,
      revision: request.revision,
      stale: request.revision !== latestRevision,
      results,
    });

    if (active?.revision === request.revision) {
      active = null;
    }
    if (queuedForeground !== null) {
      const queued = queuedForeground;
      queuedForeground = null;
      start(queued).then(queued.resolve);
    }
    return outcome;
  }

  function refresh(tasks, options = {}) {
    const mode = normalizeMode(options.mode);
    const entries = normalizeTasks(tasks);

    if (active === null) {
      latestRevision += 1;
      return start({ entries, mode, revision: latestRevision });
    }

    if (mode === REFRESH_MODES.background) {
      return Promise.resolve(
        skippedOutcome({
          mode,
          reason: "in_flight",
          activeRevision: active.revision,
        }),
      );
    }

    latestRevision += 1;
    settleQueuedAs("superseded");
    const deferred = createDeferred();
    queuedForeground = {
      entries,
      mode,
      revision: latestRevision,
      resolve: deferred.resolve,
    };
    return deferred.promise;
  }

  function invalidate() {
    latestRevision += 1;
    settleQueuedAs("invalidated");
    return latestRevision;
  }

  return Object.freeze({
    refresh,
    invalidate,
    isCurrent,
    getState,
  });
}

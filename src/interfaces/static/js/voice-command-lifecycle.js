export function createVoiceCommandLifecycle() {
  const cleanups = [];
  let initialized = false;

  function listen(target, eventName, handler) {
    if (!target?.addEventListener || !target?.removeEventListener) return false;
    target.addEventListener(eventName, handler);
    cleanups.push(() => target.removeEventListener(eventName, handler));
    return true;
  }

  function initialize(bind) {
    if (initialized) return false;
    initialized = true;
    try {
      bind(listen);
    } catch (error) {
      destroy();
      throw error;
    }
    return true;
  }

  function destroy(beforeCleanup = () => {}) {
    if (!initialized) return false;
    try {
      beforeCleanup();
    } finally {
      for (const cleanup of cleanups.splice(0).reverse()) cleanup();
      initialized = false;
    }
    return true;
  }

  return Object.freeze({
    destroy,
    initialize,
    isInitialized: () => initialized,
  });
}

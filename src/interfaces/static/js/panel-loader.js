function normalizedResources(resources) {
  if (!Array.isArray(resources) || !resources.length) {
    throw new TypeError("Panel loader requires at least one resource.");
  }
  const names = new Set();
  return Object.freeze(
    resources.map((resource) => {
      const name = String(resource?.name || "").trim();
      if (!/^[a-z][a-z0-9_-]{0,63}$/.test(name)) {
        throw new TypeError("Panel resource name is invalid.");
      }
      if (names.has(name)) {
        throw new Error(`Duplicate panel resource: ${name}`);
      }
      if (
        typeof resource.request !== "function" ||
        typeof resource.present !== "function"
      ) {
        throw new TypeError(`Panel resource ${name} requires request/present.`);
      }
      names.add(name);
      return Object.freeze({
        label: String(resource.label || name),
        name,
        present: resource.present,
        request: resource.request,
      });
    }),
  );
}

function failureFor(resource, reason) {
  const error = reason instanceof Error
    ? reason
    : new Error(`${resource.label} chưa tải được.`);
  return Object.freeze({
    error,
    label: resource.label,
    name: resource.name,
  });
}

export function createPanelLoader({ resources } = {}) {
  const definitions = normalizedResources(resources);
  let inFlight = null;

  async function issue() {
    const settled = await Promise.allSettled(
      definitions.map((resource) => resource.request()),
    );
    const failures = [];
    const values = {};
    for (const [index, result] of settled.entries()) {
      const resource = definitions[index];
      if (result.status === "rejected") {
        failures.push(failureFor(resource, result.reason));
        continue;
      }
      try {
        resource.present(result.value);
        values[resource.name] = result.value;
      } catch (error) {
        failures.push(failureFor(resource, error));
      }
    }
    return Object.freeze({
      failures: Object.freeze(failures),
      values: Object.freeze(values),
    });
  }

  function load() {
    if (inFlight) return inFlight;
    inFlight = issue().finally(() => {
      inFlight = null;
    });
    return inFlight;
  }

  return Object.freeze({ load });
}

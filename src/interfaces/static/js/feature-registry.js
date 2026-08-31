const FEATURE_ID_PATTERN = /^[a-z][a-z0-9-]{0,63}$/;
const MOUNT_POINT_PATTERN = /^#[A-Za-z][A-Za-z0-9_:.-]*$/;
const LIFECYCLE_METHODS = Object.freeze([
  "initialize",
  "refresh",
  "destroy",
]);

function validateFeature(feature) {
  if (!feature || typeof feature !== "object") {
    throw new TypeError("Feature definition must be an object.");
  }
  if (!FEATURE_ID_PATTERN.test(feature.id || "")) {
    throw new TypeError("Feature id is invalid.");
  }
  if (!MOUNT_POINT_PATTERN.test(feature.mountPoint || "")) {
    throw new TypeError("Feature mountPoint must be one explicit DOM id.");
  }
  for (const method of LIFECYCLE_METHODS) {
    if (typeof feature[method] !== "function") {
      throw new TypeError(`Feature ${feature.id} must define ${method}().`);
    }
  }
  return feature;
}

export function createFeatureRegistry({
  documentRef = globalThis.document,
  features = [],
} = {}) {
  if (typeof documentRef?.querySelector !== "function") {
    throw new TypeError("Feature registry requires a document.");
  }
  if (!Array.isArray(features)) {
    throw new TypeError("Feature registry requires an explicit feature list.");
  }

  const definitions = new Map();
  for (const candidate of features) {
    const feature = validateFeature(candidate);
    if (definitions.has(feature.id)) {
      throw new Error(`Duplicate feature id: ${feature.id}`);
    }
    definitions.set(feature.id, feature);
  }

  const mounted = new Set();
  const mountOrder = [];

  function definitionFor(featureId) {
    const feature = definitions.get(featureId);
    if (!feature) throw new Error(`Unknown feature: ${featureId}`);
    return feature;
  }

  function mount(featureId, context = {}) {
    const feature = definitionFor(featureId);
    if (mounted.has(featureId)) return feature;

    const mountElement = documentRef.querySelector(feature.mountPoint);
    if (!mountElement) {
      throw new Error(
        `Mount point ${feature.mountPoint} was not found for ${featureId}.`,
      );
    }
    feature.initialize({ ...context, mountElement });
    mounted.add(featureId);
    mountOrder.push(featureId);
    return feature;
  }

  function refresh(featureId, payload = {}) {
    const feature = definitionFor(featureId);
    if (!mounted.has(featureId)) {
      throw new Error(`Feature is not mounted: ${featureId}`);
    }
    return feature.refresh(payload);
  }

  function destroy(featureId) {
    const feature = definitionFor(featureId);
    if (!mounted.has(featureId)) return false;
    feature.destroy();
    mounted.delete(featureId);
    const index = mountOrder.lastIndexOf(featureId);
    if (index >= 0) mountOrder.splice(index, 1);
    return true;
  }

  function destroyAll() {
    for (const featureId of [...mountOrder].reverse()) destroy(featureId);
  }

  function isMounted(featureId) {
    definitionFor(featureId);
    return mounted.has(featureId);
  }

  function list() {
    return Object.freeze(
      [...definitions.values()].map((feature) =>
        Object.freeze({
          id: feature.id,
          mountPoint: feature.mountPoint,
          mounted: mounted.has(feature.id),
        }),
      ),
    );
  }

  return Object.freeze({
    destroy,
    destroyAll,
    isMounted,
    list,
    mount,
    refresh,
  });
}

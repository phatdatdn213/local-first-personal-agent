const NAVIGATION_KEYS = new Set([
  "ArrowLeft",
  "ArrowRight",
  "ArrowUp",
  "ArrowDown",
  "Home",
  "End",
]);
export const DASHBOARD_PANEL_CHANGE_EVENT = "dashboard:panelchange";
export const PANEL_COMPATIBILITY_ALIASES = Object.freeze({
  assistant: "chat",
  focus: "pomodoro",
  goals: "projects",
  home: "today",
  knowledge: "knowledge-search",
  "research-library": "knowledge-search",
  review: "cloud-handoff",
  settings: "profile",
  tasks: "todos",
  work: "todos",
});

function valuesFrom(collection) {
  return Array.from(collection || []);
}

function normalizedPanelName(value) {
  return typeof value === "string" ? value.trim() : "";
}

function compatiblePanelName(value) {
  const normalized = normalizedPanelName(value);
  return PANEL_COMPATIBILITY_ALIASES[normalized] || normalized;
}

function hashPanelName(locationRef) {
  const hash = String(locationRef?.hash || "").replace(/^#/, "");
  if (!hash) return "";
  try {
    return compatiblePanelName(decodeURIComponent(hash));
  } catch (_) {
    return "";
  }
}

function generatedTabId(panelName, index) {
  const safeName =
    panelName.replace(/[^a-zA-Z0-9_-]+/g, "-").replace(/^-+|-+$/g, "") ||
    "panel";
  return `dashboard-tab-${safeName}-${index + 1}`;
}

function setActiveClass(node, activeClass, active) {
  if (active) {
    node.classList.add(activeClass);
  } else {
    node.classList.remove(activeClass);
  }
}

function hasAccessibleLabel(node) {
  return Boolean(
    node.hasAttribute?.("aria-label") ||
      node.hasAttribute?.("aria-labelledby"),
  );
}

function uniqueNodes(nodes) {
  return nodes.filter((node, index) => nodes.indexOf(node) === index);
}

function navigationTabs({
  documentRef,
  navigationRoot,
  tabSelector,
  moreMenuSelector,
}) {
  const tabs = valuesFrom(navigationRoot.querySelectorAll(tabSelector));
  if (moreMenuSelector) {
    for (const menu of valuesFrom(
      documentRef.querySelectorAll(moreMenuSelector),
    )) {
      tabs.push(...valuesFrom(menu.querySelectorAll(tabSelector)));
    }
  }
  return uniqueNodes(tabs);
}

function updateHash({
  historyRef,
  locationRef,
  panelName,
  replace,
}) {
  if (!locationRef) return;
  const nextHash = `#${encodeURIComponent(panelName)}`;
  if (locationRef.hash === nextHash) return;

  const method = replace ? "replaceState" : "pushState";
  if (typeof historyRef?.[method] === "function") {
    historyRef[method](null, "", nextHash);
  } else {
    locationRef.hash = nextHash;
  }
}

function dispatchPanelChange(eventTargetRef) {
  const EventClass = eventTargetRef?.Event ?? globalThis.Event;
  if (
    typeof eventTargetRef?.dispatchEvent !== "function" ||
    typeof EventClass !== "function"
  ) {
    return;
  }
  try {
    eventTargetRef.dispatchEvent(
      new EventClass(DASHBOARD_PANEL_CHANGE_EVENT),
    );
  } catch (_) {
    // Navigation must remain usable if an optional event target is incomplete.
  }
}

function revealPrimaryTab(tab, root) {
  if (!root.contains?.(tab) || root.scrollWidth <= root.clientWidth) return;
  tab.scrollIntoView?.({ behavior: "auto", block: "nearest", inline: "nearest" });
}

/**
 * Build an accessible dashboard tab controller without depending on globals.
 *
 * Buttons inside any `[data-navigation-more-menu]` container are included even
 * when that menu lives outside the primary tablist. External buttons are linked
 * back to the tablist with `aria-owns`.
 */
export function createNavigationController({
  documentRef = globalThis.document,
  locationRef = globalThis.location,
  historyRef = globalThis.history,
  eventTargetRef = globalThis.window,
  navigationRoot = null,
  navigationRootSelector = "[data-dashboard-navigation]",
  fallbackNavigationRootSelector = "nav",
  tabSelector = "button[data-panel]",
  moreMenuSelector = "[data-navigation-more-menu]",
  panelSelector = ".panel",
  activeClass = "active",
  defaultPanel = "",
  tablistLabel = "Điều hướng dashboard",
  revealActiveTab = revealPrimaryTab,
  verticalLayout = null,
} = {}) {
  if (!documentRef) {
    throw new Error("Navigation requires a document.");
  }

  let initialized = false;
  let currentPanel = null;
  let root = navigationRoot;
  let tabs = [];
  let panels = [];
  let tabByPanel = new Map();
  const cleanupCallbacks = [];

  function panelFor(name) {
    return panels.find((panel) => panel.id === name) || null;
  }

  function show(
    requestedPanel,
    { focus = false, updateUrl = true, replaceHash = false } = {},
  ) {
    const panelName = compatiblePanelName(requestedPanel);
    const selectedTab = tabByPanel.get(panelName);
    const selectedPanel = panelFor(panelName);
    if (!selectedTab || !selectedPanel) return false;

    for (const tab of tabs) {
      const selected = tab === selectedTab;
      setActiveClass(tab, activeClass, selected);
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
    }
    for (const panel of panels) {
      const selected = panel === selectedPanel;
      setActiveClass(panel, activeClass, selected);
      panel.hidden = !selected;
    }

    const panelChanged = currentPanel !== panelName;
    currentPanel = panelName;
    revealActiveTab(selectedTab, root);
    if (panelChanged) dispatchPanelChange(eventTargetRef);
    const selectedDisclosure = selectedTab.closest?.("details");
    if (moreMenuSelector) {
      for (const menu of valuesFrom(
        documentRef.querySelectorAll(moreMenuSelector),
      )) {
        const disclosure = menu.closest?.("details");
        if (disclosure) {
          disclosure.open = Boolean(focus && disclosure === selectedDisclosure);
        }
      }
    }
    if (focus && typeof selectedTab.focus === "function") {
      selectedTab.focus();
    }
    if (updateUrl) {
      updateHash({
        historyRef,
        locationRef,
        panelName,
        replace: replaceHash,
      });
    }
    return true;
  }

  function getCurrent() {
    return currentPanel;
  }

  function keyboardTargetIndex(event, currentIndex) {
    if (event.key === "Home") return 0;
    if (event.key === "End") return tabs.length - 1;
    const direction = ["ArrowRight", "ArrowDown"].includes(event.key) ? 1 : -1;
    return (currentIndex + direction + tabs.length) % tabs.length;
  }

  function handleTabKeydown(event) {
    if (!NAVIGATION_KEYS.has(event.key)) return;
    if (["ArrowUp", "ArrowDown"].includes(event.key) && !verticalLayout?.matches) return;
    const currentIndex = tabs.indexOf(event.currentTarget);
    if (currentIndex < 0) return;

    event.preventDefault();
    const target = tabs[keyboardTargetIndex(event, currentIndex)];
    show(target.dataset.panel, { focus: true });
  }

  function setupSemantics() {
    root.setAttribute("role", "tablist");
    const updateOrientation = () => {
      root.setAttribute("aria-orientation", verticalLayout?.matches ? "vertical" : "horizontal");
    };
    updateOrientation();
    if (verticalLayout) listen(verticalLayout, "change", updateOrientation);
    if (!hasAccessibleLabel(root) && tablistLabel) {
      root.setAttribute("aria-label", tablistLabel);
    }

    const externallyOwnedIds = [];
    tabs.forEach((tab, index) => {
      const panelName = normalizedPanelName(tab.dataset?.panel);
      const panel = panelFor(panelName);
      if (!panel) return;

      if (!tab.id) tab.id = generatedTabId(panelName, index);
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", tab.id);

      if (!root.contains?.(tab)) externallyOwnedIds.push(tab.id);
    });
    if (externallyOwnedIds.length) {
      root.setAttribute("aria-owns", externallyOwnedIds.join(" "));
    } else {
      root.removeAttribute?.("aria-owns");
    }
  }

  function listen(target, eventName, callback) {
    target?.addEventListener?.(eventName, callback);
    cleanupCallbacks.push(() => {
      target?.removeEventListener?.(eventName, callback);
    });
  }

  function initialize() {
    if (initialized) return api;

    root =
      root ||
      documentRef.querySelector(navigationRootSelector) ||
      documentRef.querySelector(fallbackNavigationRootSelector);
    if (!root) throw new Error("Navigation root was not found.");

    panels = valuesFrom(documentRef.querySelectorAll(panelSelector));
    tabs = navigationTabs({
      documentRef,
      navigationRoot: root,
      tabSelector,
      moreMenuSelector,
    }).filter((tab) => panelFor(normalizedPanelName(tab.dataset?.panel)));
    if (!tabs.length || !panels.length) {
      throw new Error("Navigation requires at least one tab and panel.");
    }

    tabByPanel = new Map();
    for (const tab of tabs) {
      const panelName = normalizedPanelName(tab.dataset.panel);
      if (!tabByPanel.has(panelName)) tabByPanel.set(panelName, tab);
    }

    setupSemantics();
    for (const tab of tabs) {
      listen(tab, "click", () => {
        show(tab.dataset.panel);
        const disclosure = tab.closest?.("details[open]");
        if (disclosure) disclosure.open = false;
      });
      listen(tab, "keydown", handleTabKeydown);
    }
    const restoreFromLocation = () => {
      const requested = hashPanelName(locationRef);
      if (tabByPanel.has(requested)) {
        show(requested, { updateUrl: false });
      }
    };
    listen(eventTargetRef, "hashchange", restoreFromLocation);
    listen(eventTargetRef, "popstate", restoreFromLocation);

    initialized = true;
    const requestedByHash = hashPanelName(locationRef);
    const activeTab = tabs.find((tab) =>
      tab.classList.contains(activeClass),
    );
    const initialPanel =
      (tabByPanel.has(requestedByHash) && requestedByHash) ||
      (tabByPanel.has(defaultPanel) && defaultPanel) ||
      normalizedPanelName(activeTab?.dataset?.panel) ||
      normalizedPanelName(tabs[0].dataset.panel);

    show(initialPanel, {
      updateUrl: requestedByHash !== initialPanel,
      replaceHash: true,
    });
    return api;
  }

  function destroy() {
    while (cleanupCallbacks.length) cleanupCallbacks.pop()();
    initialized = false;
  }

  const api = Object.freeze({
    destroy,
    getCurrent,
    initialize,
    show,
  });
  return api;
}

let defaultController = null;

export function initializeNavigation(options = {}) {
  defaultController?.destroy();
  defaultController = createNavigationController(options);
  return defaultController.initialize();
}

export function showPanel(panelName, options = {}) {
  return defaultController?.show(panelName, options) ?? false;
}

export function getCurrentPanel() {
  return defaultController?.getCurrent() ?? null;
}

export function destroyNavigation() {
  defaultController?.destroy();
  defaultController = null;
}

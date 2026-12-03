(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) module.exports = api;
  else root.TrinityDock = api;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";

  const PROTOCOL_VERSION = "1.0";

  function normalizeOrigin(origin) {
    if (typeof origin !== "string") return "";
    const trimmed = origin.trim().replace(/\/+$/, "");
    if (!/^https?:\/\/[^\s/;?#]+(?::\d+)?$/i.test(trimmed)) return "";
    return trimmed;
  }

  function isValidRelativePath(path) {
    return typeof path === "string"
      && path.startsWith("/")
      && !path.startsWith("//")
      && !/[\x00-\x1f\r\n]/.test(path);
  }

  function normalizeContext(raw) {
    if (!raw || typeof raw !== "object") return null;
    const org = raw.organization && typeof raw.organization === "object"
      ? {
          id: String(raw.organization.id || ""),
          name: String(raw.organization.name || ""),
          slug: String(raw.organization.slug || ""),
        }
      : null;
    const user = raw.user && typeof raw.user === "object"
      ? {
          id: String(raw.user.id || ""),
          displayName: String(raw.user.displayName || ""),
          role: String(raw.user.role || ""),
        }
      : null;
    const activeContext = raw.activeContext && typeof raw.activeContext === "object"
      ? {
          id: String(raw.activeContext.id || ""),
          label: String(raw.activeContext.label || ""),
          scope: String(raw.activeContext.scope || ""),
        }
      : null;
    return {
      protocolVersion: String(raw.protocolVersion || PROTOCOL_VERSION),
      connectionId: String(raw.connectionId || ""),
      organization: org,
      user: user,
      activeContext: activeContext,
    };
  }

  function create({ expectedOrigin, win, onContext } = {}) {
    const targetOrigin = normalizeOrigin(expectedOrigin);
    const targetWindow = win || (typeof window !== "undefined" ? window : null);
    const parentWindow = targetWindow && targetWindow.parent ? targetWindow.parent : null;
    const embedded = Boolean(targetOrigin && targetWindow && parentWindow && parentWindow !== targetWindow);
    let context = null;

    function post(payload) {
      if (!embedded) return false;
      try {
        parentWindow.postMessage(payload, targetOrigin);
        return true;
      } catch (_err) {
        return false;
      }
    }

    function onMessage(event) {
      if (!embedded || !event) return;
      if (event.origin !== targetOrigin) return;
      if (event.source && event.source !== parentWindow) return;
      const data = event.data;
      if (!data || typeof data !== "object") return;
      if (data.type === "trinity-dock:context") {
        const next = normalizeContext(data);
        if (!next) return;
        context = next;
        if (typeof onContext === "function") onContext(context);
      }
    }

    if (embedded && typeof targetWindow.addEventListener === "function") {
      targetWindow.addEventListener("message", onMessage);
      post({ type: "trinity-dock:ready" });
    }

    return {
      isEmbedded: () => embedded,
      expectedOrigin: () => targetOrigin,
      getContext: () => context,
      notify(message) {
        const text = typeof message === "string" ? message.trim() : "";
        if (!text) return false;
        return post({ type: "trinity-dock:notify", message: text });
      },
      navigate(path) {
        if (!isValidRelativePath(path)) return false;
        return post({ type: "trinity-dock:navigate", path });
      },
      openTask(taskId) {
        const id = typeof taskId === "string" ? taskId.trim() : "";
        if (!id) return false;
        return post({ type: "trinity-dock:open-task", taskId: id });
      },
      destroy() {
        if (embedded && typeof targetWindow.removeEventListener === "function") {
          targetWindow.removeEventListener("message", onMessage);
        }
      },
    };
  }

  return { create, normalizeOrigin, isValidRelativePath, normalizeContext, PROTOCOL_VERSION };
});

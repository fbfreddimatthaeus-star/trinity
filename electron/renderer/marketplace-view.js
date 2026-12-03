(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityMarketplaceView = factory();
  }
})(typeof window !== "undefined" ? window : globalThis, function () {
  "use strict";

  const FILTERS = [
    { id: "all", label: "Alle" },
    { id: "installed", label: "Installiert" },
    { id: "catalog", label: "Katalog" },
    { id: "updates", label: "Updates" },
  ];

  function asList(val) {
    if (Array.isArray(val)) return val.map((v) => String(v)).filter(Boolean);
    if (typeof val === "string" && val.trim()) return [val.trim()];
    return [];
  }

  function isInstalledItem(item) {
    if (!item || typeof item !== "object") return false;
    if (item.source === "installed") return true;
    return Boolean(item.status || item.installed_status);
  }

  function hasUpdateItem(item) {
    if (!item || typeof item !== "object") return false;
    return Boolean(item.update || item.update_available);
  }

  function filterItems(items, query, filter) {
    const list = Array.isArray(items) ? items : [];
    const q = String(query || "").trim().toLowerCase();
    const mode = String(filter || "all");
    return list.filter((item) => {
      if (!item || typeof item !== "object") return false;
      if (mode === "installed" && !isInstalledItem(item)) return false;
      if (mode === "catalog" && item.source !== "catalog" && isInstalledItem(item)) return false;
      if (mode === "updates" && !hasUpdateItem(item)) return false;
      if (!q) return true;
      const haystack = [
        item.name,
        item.id,
        item.title,
        item.description,
        item.publisher,
        item.kind,
        item.version,
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return haystack.includes(q);
    });
  }

  function catalogState({ loading, info } = {}) {
    if (loading && !info) {
      return {
        state: "loading",
        tone: "info",
        message: "Marketplace-Katalog wird geladen …",
        canInstall: false,
      };
    }
    if (!info || typeof info !== "object") {
      return {
        state: "empty",
        tone: "info",
        message: "Kein Katalog geladen.",
        canInstall: false,
      };
    }
    const status = String(info.status || "");
    if (status === "off") {
      return {
        state: "off",
        tone: "info",
        message: info.message || "Marketplace-Katalog ist deaktiviert.",
        canInstall: false,
      };
    }
    if (status === "none" || status === "empty") {
      return {
        state: "empty",
        tone: "info",
        message: info.message || "Keine Einträge im Marketplace-Katalog.",
        canInstall: false,
      };
    }
    if (status === "offline") {
      return {
        state: "offline",
        tone: "warn",
        message: info.message || "Katalog offline – Installation derzeit nicht möglich.",
        canInstall: false,
      };
    }
    if (status === "blocked" || status === "error") {
      return {
        state: "error",
        tone: "err",
        message: info.message || "Katalogprüfung fehlgeschlagen.",
        canInstall: false,
      };
    }
    if (status === "ok") {
      const entries = Array.isArray(info.entries) ? info.entries : [];
      if (!entries.length) {
        return {
          state: "empty",
          tone: "info",
          message: info.message || "Keine passenden Einträge im Katalog.",
          canInstall: true,
        };
      }
      return {
        state: "ready",
        tone: "ok",
        message: info.message || "",
        canInstall: true,
      };
    }
    return {
      state: "error",
      tone: "err",
      message: info.message || "Unbekannter Katalogstatus.",
      canInstall: false,
    };
  }

  function cardModel(item) {
    const it = item || {};
    const title = String(it.name || it.id || "Unbekanntes Modul");
    const version = String(it.version || "–");
    const kind = String(it.kind || "Modul");
    const publisher = String(it.publisher || "Unbekannt");
    const verified = !it.unsigned && it.verified !== false;
    const verifiedLabel = it.unsigned
      ? "unsigniert (Entwicklung)"
      : verified
        ? "signiert"
        : "ungeprüft";
    const summary = String(it.description || it.summary || "");
    const updateVersion =
      (it.update && it.update.version) ||
      (typeof it.update_available === "string" ? it.update_available : "");
    return {
      id: String(it.id || it.name || ""),
      title,
      version,
      kind,
      publisher,
      verified,
      verifiedLabel,
      summary,
      updateVersion: String(updateVersion || ""),
      installed: isInstalledItem(it),
      runnable: Boolean(it.runnable),
    };
  }

  function normalizePermissions(item) {
    const raw = item.permissions_detail || item.permissions || item.rights || [];
    if (!Array.isArray(raw)) return asList(raw).map((name) => ({ name, purpose: "" }));
    return raw
      .map((entry) => {
        if (typeof entry === "string") return { name: entry, purpose: "" };
        if (entry && typeof entry === "object") {
          return {
            name: String(entry.name || entry.capability || entry.id || ""),
            purpose: String(entry.purpose || entry.reason || entry.description || ""),
          };
        }
        return null;
      })
      .filter((e) => e && e.name);
  }

  function detailModel(item) {
    const it = item || {};
    const update = it.update && typeof it.update === "object" ? it.update : null;
    const currentPerms = normalizePermissions(it).map((p) => p.name);
    const nextPerms = update ? normalizePermissions(update).map((p) => p.name) : [];
    const addedPerms = nextPerms.filter((p) => !currentPerms.includes(p));
    const removedPerms = currentPerms.filter((p) => !nextPerms.includes(p));

    return {
      purpose: String(it.description || it.summary || "Keine Beschreibung hinterlegt."),
      publisher: {
        name: String(it.publisher || "Unbekannt"),
        verified: !it.unsigned && it.verified !== false,
        label: it.unsigned ? "unsigniert (Entwicklung)" : "signiert",
      },
      version: {
        version: String(it.version || "–"),
        channel: String(it.channel || "stable"),
      },
      license: {
        license: String(it.license || "Nicht angegeben"),
        costNote: String(it.cost_note || it.price || "Kostenlos / lokal"),
      },
      permissions: normalizePermissions(it),
      dataAccess: asList(it.data_access),
      network: asList(it.network),
      dependencies: asList(it.dependencies || it.requires),
      conflicts: asList(it.displaces || it.conflicts || (update && update.displaces)),
      updateDiff: update
        ? {
            version: String(update.version || ""),
            added: addedPerms,
            removed: removedPerms,
            hasChanges: addedPerms.length > 0 || removedPerms.length > 0,
          }
        : null,
      technical: {
        id: String(it.id || it.name || "–"),
        sha256: String(it.sha256 || it.fingerprint || "–"),
        sizeBytes: typeof it.length === "number" ? it.length : typeof it.size === "number" ? it.size : null,
      },
    };
  }

  function formatModuleResult(msg) {
    const data = msg && typeof msg === "object" ? msg : {};
    const ok = Boolean(data.ok);
    const id = String(data.id || "");
    const rawResult =
      data.result === undefined || data.result === null
        ? ""
        : typeof data.result === "string"
          ? data.result
          : JSON.stringify(data.result, null, 2);
    const text = rawResult || String(data.message || (ok ? "Ausgeführt." : "Ausführung fehlgeschlagen."));
    const notices = asList(data.notices);
    return {
      id,
      ok,
      title: ok ? "Modulergebnis (untrusted)" : "Modulfehler (untrusted)",
      text,
      notices,
      trustLabel: "Unvertrautes Modulergebnis (nur Klartext-Anzeige)",
      untrusted: true,
    };
  }

  return {
    FILTERS,
    filterItems,
    catalogState,
    cardModel,
    detailModel,
    formatModuleResult,
  };
});

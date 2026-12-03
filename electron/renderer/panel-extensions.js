"use strict";

// Marketplace & Erweiterungen: Katalog, installierte Module, Rechte, Updates und Ausführung.
// Inhalte ausschließlich über P.h (createElement / textContent).
(() => {
  const P = window.TrinityPanels;
  const MV = window.TrinityMarketplaceView;
  if (!P) return;
  const { h, clear, section, badge, status } = P;

  const STATUS_META = {
    active: ["aktiv", "on"],
    available: ["verfügbar", ""],
    blocked: ["ruht", "warn"],
    needs_decision: ["bitte wählen", "warn"],
    broken: ["defekt", "err"],
  };
  const UNUSABLE = ["broken", "blocked"];

  let refs = null;
  let state = {
    loadingCatalog: false,
    extensions: null,
    catalog: null,
    query: "",
    filter: "all",
    expandedDetails: new Set(),
    moduleResults: new Map(),
  };

  function detailRow(label, value) {
    if (!value) return null;
    return h("div", { class: "sp-small" }, [
      h("strong", { text: `${label}: ` }),
      h("span", { class: "sp-muted", text: Array.isArray(value) ? value.join(", ") : String(value) }),
    ]);
  }

  function renderDetailsSection(item, sendFn) {
    const id = String(item.id || item.name || "");
    const open = state.expandedDetails.has(id);
    const wrap = h("div", { class: "sp-col sp-small" });
    const toggleBtn = h("button", {
      class: "sp-btn",
      type: "button",
      text: open ? "Details ausblenden" : "Details",
      on: {
        click: () => {
          if (state.expandedDetails.has(id)) state.expandedDetails.delete(id);
          else state.expandedDetails.add(id);
          if (refs) renderAll(refs.ctx);
        },
      },
    });
    wrap.appendChild(toggleBtn);
    if (!open || !MV) return wrap;

    const dm = MV.detailModel(item);
    const box = h("div", { class: "sp-card sp-col sp-small" });
    box.appendChild(detailRow("Zweck", dm.purpose));
    box.appendChild(detailRow("Herausgeber", `${dm.publisher.name} (${dm.publisher.label})`));
    box.appendChild(detailRow("Version / Kanal", `${dm.version.version} (${dm.version.channel})`));
    box.appendChild(detailRow("Lizenz / Kosten", `${dm.license.license} · ${dm.license.costNote}`));

    if (dm.permissions.length) {
      box.appendChild(
        detailRow(
          "Rechte",
          dm.permissions.map((p) => (p.purpose ? `${p.name} (${p.purpose})` : p.name)).join(", ")
        )
      );
    }
    if (dm.dataAccess.length) box.appendChild(detailRow("Datenzugriffe", dm.dataAccess));
    if (dm.network.length) box.appendChild(detailRow("Netzwerk", dm.network));
    if (dm.dependencies.length) box.appendChild(detailRow("Abhängigkeiten", dm.dependencies));
    if (dm.conflicts.length) box.appendChild(detailRow("Konflikte", dm.conflicts));
    if (dm.updateDiff && dm.updateDiff.hasChanges) {
      const diffParts = [];
      if (dm.updateDiff.added.length) diffParts.push(`+ ${dm.updateDiff.added.join(", ")}`);
      if (dm.updateDiff.removed.length) diffParts.push(`- ${dm.updateDiff.removed.join(", ")}`);
      box.appendChild(detailRow(`Rechte-Änderung (${dm.updateDiff.version})`, diffParts.join(" · ")));
    }
    box.appendChild(
      detailRow(
        "Technisch",
        `ID ${dm.technical.id} · SHA-256 ${dm.technical.sha256}` +
          (dm.technical.sizeBytes !== null ? ` · ${dm.technical.sizeBytes} Bytes` : "")
      )
    );
    void sendFn;
    wrap.appendChild(box);
    return wrap;
  }

  function renderInstalledCard(item, send) {
    const [label, kind] = STATUS_META[item.status] || [item.status || "unbekannt", ""];
    const line = (name, list) =>
      list && list.length
        ? h("div", { class: "sp-small" }, [
            h("strong", { text: `${name}: ` }),
            h("span", { class: "sp-muted", text: list.join(", ") }),
          ])
        : null;
    const displaces = item.displaces || [];
    const live = item.status === "active";
    const update = item.update || null;
    const updateDisplaces = (update && update.displaces) || [];

    const title = [h("strong", { text: item.name || item.id })];
    if (item.version) title.push(h("span", { class: "sp-muted sp-small", text: ` v${item.version}` }));
    if (item.kind) title.push(h("span", { class: "sp-muted sp-small", text: ` · ${item.kind}` }));
    if (item.publisher) title.push(h("span", { class: "sp-muted sp-small", text: ` · ${item.publisher}` }));

    const body = [
      h("div", { class: "sp-row between" }, [
        h("div", { class: "sp-row" }, title),
        badge(label, kind),
      ]),
      item.description ? h("div", { class: "sp-muted sp-small", text: item.description }) : null,
      item.content && item.content.length ? h("div", { class: "sp-small", text: item.content.join("\n") }) : null,
      line("Rechte", item.permissions),
      line("Datenzugriffe", item.data_access),
      line("Netzwerk", item.network),
    ];
    if (item.reason) body.push(h("div", { class: "sp-status warn", text: item.reason }));
    if (item.unsigned) body.push(h("div", { class: "sp-status warn", text: "unsigniert (Entwicklung)" }));
    if (displaces.length) {
      body.push(
        h("div", {
          class: "sp-small sp-muted",
          text: `Statt bisher aktiv: ${displaces.map((d) => `${d.name} (${d.id})`).join(", ")}`,
        })
      );
    }

    const buttons = [];
    if (!UNUSABLE.includes(item.status) && (!live || displaces.length)) {
      buttons.push(h("button", {
        class: "sp-btn primary",
        type: "button",
        text: displaces.length ? "Stattdessen verwenden …" : "Aktivieren …",
        on: { click: send({ type: "extension_activate", id: item.id, fingerprint: item.fingerprint, choose: displaces.length > 0 }) },
      }));
    }
    if (live) {
      buttons.push(h("button", { class: "sp-btn", type: "button", text: "Deaktivieren", on: { click: send({ type: "extension_deactivate", id: item.id }) } }));
    }
    if (live && item.runnable) {
      buttons.push(h("button", { class: "sp-btn primary", type: "button", text: "Ausführen", on: { click: send({ type: "module_run", id: item.id }) } }));
    }
    if (update) {
      buttons.push(h("button", {
        class: "sp-btn primary",
        type: "button",
        text: `Update auf ${update.version} übernehmen …`,
        on: { click: send({ type: "extension_activate", id: item.id, fingerprint: update.fingerprint, choose: updateDisplaces.length > 0 }) },
      }));
    }
    if (item.previous_version) {
      buttons.push(h("button", { class: "sp-btn", type: "button", text: `Zurück zu ${item.previous_version}`, on: { click: send({ type: "extension_rollback", id: item.id }) } }));
    }
    if (!item.bundled) {
      buttons.push(h("button", { class: "sp-btn danger", type: "button", text: "Löschen …", on: { click: send({ type: "extension_delete", id: item.id }) } }));
    }
    if (!item.bundled && item.data && item.data.files) {
      buttons.push(
        h("button", {
          class: "sp-btn danger",
          type: "button",
          text: `Mit Daten löschen (${item.data.files}) …`,
          on: { click: send({ type: "extension_delete", id: item.id, with_data: true }) },
        })
      );
    }
    if (buttons.length) body.push(h("div", { class: "sp-row" }, buttons));

    const modOut = state.moduleResults.get(item.id);
    if (modOut && MV) {
      const formatted = MV.formatModuleResult(modOut);
      body.push(
        h("div", { class: `sp-card sp-col sp-small` }, [
          h("div", { class: "sp-row between" }, [
            h("strong", { text: formatted.title }),
            badge(formatted.ok ? "ok" : "fehler", formatted.ok ? "on" : "err"),
          ]),
          h("div", { class: "sp-muted sp-small", text: formatted.trustLabel }),
          h("div", { class: "sp-mono sp-small", text: formatted.text }),
          ...formatted.notices.map((n) => h("div", { class: "sp-status warn", text: n })),
        ])
      );
    }

    body.push(renderDetailsSection(item, send));
    return h("div", { class: "sp-card sp-col" }, body);
  }

  function renderCatalogCard(entry, canInstall, send) {
    const title = [h("strong", { text: entry.name || entry.id })];
    if (entry.version) title.push(h("span", { class: "sp-muted sp-small", text: ` v${entry.version}` }));
    if (entry.kind) title.push(h("span", { class: "sp-muted sp-small", text: ` · ${entry.kind}` }));
    if (entry.publisher) title.push(h("span", { class: "sp-muted sp-small", text: ` · ${entry.publisher}` }));

    const statusBadge = entry.update_available
      ? badge(`Update ${entry.version}`, "warn")
      : entry.installed_version
        ? badge(`installiert v${entry.installed_version}`, "on")
        : badge("Katalog", "");

    const body = [
      h("div", { class: "sp-row between" }, [
        h("div", { class: "sp-row" }, title),
        statusBadge,
      ]),
      entry.description ? h("div", { class: "sp-muted sp-small", text: entry.description }) : null,
    ];

    const allowInstallBtn = Boolean(canInstall && entry.can_install !== false);
    if (allowInstallBtn) {
      const installLabel = entry.update_available
        ? `Update ${entry.version} prüfen und installieren …`
        : "Prüfen und installieren …";
      body.push(
        h("div", { class: "sp-row" }, [
          h("button", {
            class: "sp-btn primary",
            type: "button",
            text: installLabel,
            on: { click: send({ type: "marketplace_install", name: entry.name || entry.id }) },
          }),
        ])
      );
    }
    body.push(renderDetailsSection({ ...entry, source: "catalog" }, send));
    return h("div", { class: "sp-card sp-col" }, body);
  }

  function renderAll(ctx) {
    if (!refs) return;
    const send = (payload) => () => ctx.send(payload);

    // Such- & Filterleiste
    clear(refs.controls);
    const searchInput = h("input", {
      class: "sp-input",
      type: "search",
      value: state.query,
      attrs: { placeholder: "Module durchsuchen …", "aria-label": "Module durchsuchen" },
      on: {
        input: (e) => {
          state.query = e.target.value || "";
          renderAll(ctx);
        },
      },
    });
    const refreshBtn = h("button", {
      class: "sp-btn",
      type: "button",
      text: "Aktualisieren",
      on: {
        click: () => {
          state.loadingCatalog = true;
          renderAll(ctx);
          ctx.send({ type: "marketplace_refresh" });
        },
      },
    });
    refs.controls.appendChild(h("div", { class: "sp-row" }, [searchInput, refreshBtn]));

    const filterDefs = MV ? MV.FILTERS : [{ id: "all", label: "Alle" }];
    refs.controls.appendChild(
      h(
        "div",
        { class: "sp-row" },
        filterDefs.map((f) =>
          h("button", {
            class: `sp-btn${state.filter === f.id ? " primary" : ""}`,
            type: "button",
            text: f.label,
            on: {
              click: () => {
                state.filter = f.id;
                renderAll(ctx);
              },
            },
          })
        )
      )
    );

    // Katalog-Status & Liste
    clear(refs.catalogStatus);
    clear(refs.catalogList);
    const catInfo = state.catalog;
    const cs = MV
      ? MV.catalogState({ loading: state.loadingCatalog, info: catInfo })
      : { state: "ready", tone: "info", message: "", canInstall: true };

    if (cs.message) {
      refs.catalogStatus.appendChild(h("div", { class: `sp-status ${cs.tone}`, text: cs.message }));
    }
    if (catInfo && Array.isArray(catInfo.notices)) {
      for (const n of catInfo.notices) {
        refs.catalogStatus.appendChild(h("div", { class: "sp-status warn", text: n }));
      }
    }

    const rawCatalogEntries = (catInfo && Array.isArray(catInfo.entries) ? catInfo.entries : []).map((e) => ({
      ...e,
      source: "catalog",
    }));
    const filteredCatalog =
      state.filter === "installed"
        ? []
        : MV
          ? MV.filterItems(rawCatalogEntries, state.query, state.filter)
          : rawCatalogEntries;

    if (cs.state === "ready" || cs.state === "offline") {
      if (!filteredCatalog.length && state.filter !== "installed") {
        refs.catalogList.appendChild(
          h("div", { class: "sp-muted sp-small", text: "Keine passenden Katalog-Einträge." })
        );
      } else {
        for (const entry of filteredCatalog) {
          refs.catalogList.appendChild(renderCatalogCard(entry, cs.canInstall, send));
        }
      }
    }

    // Installierte Module
    clear(refs.installedList);
    const extData = state.extensions;
    if (!extData) {
      refs.installedList.appendChild(h("div", { class: "sp-muted sp-small", text: "Lade installierte Module …" }));
      return;
    }

    if (extData.notice) {
      refs.installedList.appendChild(h("div", { class: "sp-status warn", text: extData.notice }));
    }
    for (const n of extData.notices || []) {
      refs.installedList.appendChild(h("div", { class: "sp-status warn", text: n }));
    }

    const rawInstalled = (extData.items || []).map((it) => ({ ...it, source: "installed" }));
    const filteredInstalled =
      state.filter === "catalog"
        ? []
        : MV
          ? MV.filterItems(rawInstalled, state.query, state.filter)
          : rawInstalled;

    if (!filteredInstalled.length) {
      refs.installedList.appendChild(
        h("div", {
          class: "sp-muted sp-small",
          text: state.filter === "catalog" ? "Filter „Katalog“ aktiv." : "Keine passenden installierten Erweiterungen.",
        })
      );
      return;
    }

    for (const item of filteredInstalled) {
      refs.installedList.appendChild(renderInstalledCard(item, send));
    }
  }

  P.register("extensions", {
    title: "Marketplace",
    subtitle: "Katalog, installierte Module und Rechte",
    messages: ["extensions_info", "extension_result", "marketplace_info", "module_result", "confirm_cancelled"],
    onConnected(ctx) {
      ctx.send({ type: "extensions_get" });
      ctx.send({ type: "marketplace_get" });
    },
    open(ctx) {
      const controls = h("div", { class: "sp-col" });
      const catalogStatus = h("div", { class: "sp-col" });
      const catalogList = h("div", { class: "sp-col" });
      const installedList = h("div", { class: "sp-col" });
      const note = h("div", { class: "sp-status" });
      const fileInput = h("input", { class: "sp-input", type: "text", attrs: { placeholder: "dateiname.zip" } });

      refs = { ctx, controls, catalogStatus, catalogList, installedList, note, fileInput };
      state.loadingCatalog = true;

      ctx.body.append(
        section("Suche & Filter", [controls]),
        section("Marketplace-Katalog", [catalogStatus, catalogList]),
        section("Installierte Erweiterungen", [installedList]),
        section("Aus Datei installieren (extensions/)", [
          h("div", { class: "sp-row" }, [
            fileInput,
            h("button", {
              class: "sp-btn primary",
              type: "button",
              text: "Installieren …",
              on: {
                click: () => {
                  const name = (fileInput.value || "").trim();
                  if (!name) return status(note, "Dateinamen aus extensions/ eingeben.", "err");
                  ctx.send({ type: "extension_install", file: name });
                },
              },
            }),
          ]),
          h("div", {
            class: "sp-muted sp-small",
            text: "Für manuelle .zip-Pakete im lokalen extensions/-Ordner.",
          }),
          note,
        ])
      );

      renderAll(ctx);
      ctx.send({ type: "extensions_get" });
      ctx.send({ type: "marketplace_get" });
    },
    close() {
      refs = null;
    },
    onMessage(data, ctx) {
      if (data.type === "extensions_info") {
        window.TrinityLayout?.apply(document, data.layout || {});
        state.extensions = data;
        if (refs) renderAll(ctx);
        return;
      }
      if (data.type === "marketplace_info") {
        state.loadingCatalog = false;
        state.catalog = data;
        if (refs) renderAll(ctx);
        return;
      }
      if (data.type === "module_result") {
        if (data.id) state.moduleResults.set(data.id, data);
        if (refs && data.message) status(refs.note, data.message, data.ok ? "ok" : "err");
        if (refs) renderAll(ctx);
        return;
      }
      if (data.type === "extension_result") {
        if (!refs) return;
        status(refs.note, data.message || (data.ok ? "Erledigt." : "Fehlgeschlagen."), data.ok ? "ok" : "err");
        if ((String(data.action || "").startsWith("extension_") || data.action === "marketplace_install") && data.ok) {
          refs.fileInput.value = "";
        }
        return;
      }
      if (data.type === "confirm_cancelled" && refs) {
        for (const action of ["extensions_get", "extension_deactivate", "extension_delete"]) {
          if (data.action === action) {
            status(refs.note, "Abgebrochen — nichts geändert.", "");
            return;
          }
        }
        if (data.action === "extension_activate" || data.action === "extension_install" || data.action === "marketplace_install") {
          status(refs.note, "Abgebrochen — nichts geändert.", "");
        }
      }
    },
  });
})();

"""System Health (Zieldatei 46.7, Produktreife Schritt 5e, PROTOTYP).

Eine Zustandsübersicht aus vorhandenen, lesenden Prüfungen. Jeder Eintrag hat einen Zeitpunkt (oder „nie geprüft“),
eine Stufe, eine Ursache, die betroffene Funktion und einen sicheren nächsten Schritt. Unbekanntes oder Veraltetes
steht nie als „In Ordnung“ da. Das Modul repariert nichts, startet nichts und liest keine Keys: es bekommt nur
Zustände, die Trinity ohnehin kennt (Ollama-Liste, letzter Verbindungstest, Backup-Liste, letzte Update-Prüfung).
"""
from __future__ import annotations

import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

CRITICAL, WARNING, UNKNOWN, INFO, OK = "critical", "warning", "unknown", "info", "ok"
ORDER = (CRITICAL, WARNING, UNKNOWN, INFO, OK)
LABELS = {CRITICAL: "Kritisch", WARNING: "Warnung", UNKNOWN: "Unbekannt", INFO: "Information", OK: "In Ordnung"}

PROVIDER_MAX_AGE = timedelta(days=7)
UPDATE_MAX_AGE = timedelta(days=2)
BACKUP_MAX_AGE = timedelta(days=30)
DISK_CRITICAL_GB, DISK_WARNING_GB = 2.0, 10.0


def item(key: str, label: str, level: str, checked_at: str | None, value: str, cause: str = "",
         affects: str = "", next_step: str = "") -> dict[str, Any]:
    return {"key": key, "label": label, "level": level, "level_label": LABELS[level], "checked_at": checked_at or None,
            "value": value, "cause": cause, "affects": affects, "next_step": next_step}


def _iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def _age(at: Any, now: datetime) -> timedelta | None:
    try:
        return now - datetime.fromisoformat(str(at))
    except (TypeError, ValueError):
        return None


def _date(at: Any) -> str:
    try:
        return datetime.fromisoformat(str(at)).strftime("%d.%m.%Y %H:%M")
    except (TypeError, ValueError):
        return "?"


def stale(entry: dict, now: datetime, max_age: timedelta, what: str) -> dict:
    """Ein „In Ordnung“ ohne Zeitpunkt oder älter als max_age wird „Unbekannt“ (46.7: nie als gesund)."""
    if entry["level"] != OK:
        return entry
    age = _age(entry["checked_at"], now)
    if age is not None and age <= max_age:
        return entry
    days = max_age.days
    return {**entry, "level": UNKNOWN, "level_label": LABELS[UNKNOWN],
            "cause": f"Die letzte {what} ist älter als {days} Tage oder ohne Zeitpunkt.",
            "next_step": entry["next_step"] or "Neu prüfen."}


def ollama(health: dict, primary: str, now: datetime) -> dict:
    at, label = _iso(now), "Lokaler Modellserver (Ollama)"
    if not health.get("enabled", True):
        return item("ollama", label, INFO, at, "ausgeschaltet (local_llm.enabled)",
                    "Lokale Modelle sind abgeschaltet.", "Alles, was lokal läuft.", "Nur nötig, wenn du lokal arbeiten willst.")
    if not health.get("reachable"):
        return item("ollama", label, CRITICAL, at, "nicht erreichbar", "Ollama antwortet nicht.",
                    "Antworten, Zusammenfassungen und alles Lokale.",
                    "Ollama starten (Startmenü oder `ollama serve`), dann „Neu prüfen“.")
    models = list(health.get("models") or [])
    from backend.services.local_llm_service import model_installed

    if primary and not model_installed(primary, models):
        return item("ollama", label, CRITICAL, at, f"erreichbar · Hauptmodell {primary} fehlt",
                    f"Das Hauptmodell {primary} ist nicht geladen.", "Antworten im Chat.",
                    f"Panel Modelle: {primary} laden.")
    return item("ollama", label, OK, at, f"erreichbar · Hauptmodell {primary} · {len(models)} Modelle")


def providers(status: list, tests: dict, now: datetime) -> list[dict]:
    """Nur eingerichtete Anbieter (Key gesetzt), nur Name und Zustand, nie ein Key."""
    out = []
    for p in status:
        if not isinstance(p, dict) or not p.get("name") or not p.get("key_set"):
            continue
        name = str(p["name"])
        key, label = f"provider:{name}", f"Anbieter {p.get('label') or name}"
        affects = "Cloud-Aufgaben dieses Anbieters; Trinity antwortet dann lokal."
        test = tests.get(name) if isinstance(tests, dict) else None
        if p.get("local_mode"):
            out.append(item(key, label, INFO, _iso(now), "ruht (Betriebsmodell Lokal)"))
        elif not p.get("enabled"):
            out.append(item(key, label, INFO, _iso(now), "Key gesetzt, ausgeschaltet"))
        elif not p.get("sdk_available"):
            out.append(item(key, label, WARNING, _iso(now), "Python-Paket fehlt", "Das Paket für diesen Anbieter ist nicht installiert.",
                            affects, "Setup erneut ausführen oder den Anbieter ausschalten."))
        elif p.get("quota_paused_until"):
            out.append(item(key, label, WARNING, _iso(now), f"Pause bis {p['quota_paused_until']}", "Das Tageslimit ist erreicht.",
                            affects, "Abwarten, nichts zu tun."))
        elif not test:
            out.append(item(key, label, UNKNOWN, None, "eingerichtet, nie getestet", "Es gibt noch keinen Verbindungstest.",
                            affects, "Panel Modelle: „Testen“."))
        elif test.get("ok"):
            out.append(stale(item(key, label, OK, test.get("at"), f"Test ok · {_date(test.get('at'))}",
                                  next_step="Panel Modelle: „Testen“."), now, PROVIDER_MAX_AGE, "Verbindungsprüfung"))
        else:
            kind = f" ({test['kind']})" if isinstance(test.get("kind"), str) else ""
            out.append(item(key, label, WARNING, test.get("at"), f"letzter Test fehlgeschlagen{kind}",
                            f"Der Verbindungstest am {_date(test.get('at'))} ist fehlgeschlagen{kind}.", affects,
                            "Panel Modelle: Key und Modell prüfen, dann „Testen“."))
    return out


def vault(path: Path | None, now: datetime) -> dict:
    label = "Gedächtnis (Vault)"
    if path and Path(path).is_dir():
        return item("vault", label, OK, _iso(now), "erreichbar")
    return item("vault", label, CRITICAL, _iso(now), "nicht erreichbar", "Der Vault-Ordner fehlt oder ist nicht lesbar.",
                "Gedächtnis, Fakten und Sitzungen.", "Settings: Vault-Pfad prüfen. Nichts löschen.")


def disk(path: Path, now: datetime) -> dict:
    label = "Freier Speicherplatz"
    try:
        free = shutil.disk_usage(path).free / 1024 ** 3
    except OSError:
        return item("disk", label, UNKNOWN, None, "nicht ermittelbar", "Der Speicherplatz ließ sich nicht lesen.",
                    "Modelle, Sicherungen, Protokolle.", "Neu prüfen.")
    value = f"{free:.1f} GB frei".replace(".", ",")
    if free < DISK_CRITICAL_GB:
        return item("disk", label, CRITICAL, _iso(now), value, "Fast kein Speicherplatz mehr frei.",
                    "Modelle laden, Sicherungen, Protokolle.", "Platz schaffen (alte Downloads, nicht Trinity-Daten).")
    if free < DISK_WARNING_GB:
        return item("disk", label, WARNING, _iso(now), value, f"Weniger als {DISK_WARNING_GB:.0f} GB frei.",
                    "Neue Modelle und Sicherungen.", "Bei Gelegenheit Platz schaffen.")
    return item("disk", label, OK, _iso(now), value)


def ram(level: str, available_gb: float | None, now: datetime) -> dict:
    """level aus memory_guard.status(): „ok“, „low“, „critical“; „off“, wenn der RAM-Schutz aus ist."""
    label = "Arbeitsspeicher"
    if available_gb is None:
        return item("ram", label, UNKNOWN, None, "nicht ermittelbar", "Der freie Arbeitsspeicher ließ sich nicht lesen.",
                    "Lokale Modelle.", "Neu prüfen.")
    value = f"{available_gb:.1f} GB frei".replace(".", ",")
    if level == "critical":
        return item("ram", label, CRITICAL, _iso(now), value, "Zu wenig freier Arbeitsspeicher.",
                    "Lokale Modelle laden nicht.", "Andere Programme schließen, dann „Neu prüfen“.")
    if level == "low":
        return item("ram", label, WARNING, _iso(now), value, "Der Arbeitsspeicher wird knapp.",
                    "Lokale Modelle werden langsam oder laden nicht.", "Andere Programme schließen.")
    if level == "off":
        return item("ram", label, INFO, _iso(now), f"{value} · RAM-Schutz aus")
    return item("ram", label, OK, _iso(now), value)


def tasks(history: list, now: datetime) -> dict:
    """Hintergrundaufgaben seit dem Start (TaskManager, nur im Speicher)."""
    label = "Hintergrundaufgaben"
    states = [t.get("status") for t in history if isinstance(t, dict)]
    running, failed = states.count("running"), states.count("failed")
    value = f"{running} laufen · {failed} fehlgeschlagen seit dem Start"
    if failed:
        return item("tasks", label, WARNING, _iso(now), value, f"{failed} Aufgaben sind fehlgeschlagen.",
                    "Die betroffenen Aufgaben.", "Operations Center: Grund ansehen, bei Bedarf „Wiederholen“.")
    return item("tasks", label, OK, _iso(now), value)


def backup(enabled: bool, items: list, last_check: dict | None, now: datetime) -> dict:
    label = "Letzte Sicherung"
    if not enabled:
        return item("backup", label, INFO, _iso(now), "Sicherung ausgeschaltet (backup.enabled)")
    if not items:
        return item("backup", label, WARNING, _iso(now), "keine Sicherung vorhanden", "Es gibt keine Sicherung.",
                    "Wiederherstellung nach Datenverlust.", "Settings → Sicherung: Sicherung anlegen.")
    newest = items[0]
    created = newest.get("created")
    age = _age(created, now)
    if age is None or age > BACKUP_MAX_AGE:
        return item("backup", label, WARNING, _iso(now), f"{newest.get('name')} vom {_date(created)}",
                    f"Die letzte Sicherung ist älter als {BACKUP_MAX_AGE.days} Tage.",
                    "Wiederherstellung nach Datenverlust.", "Settings → Sicherung: neue Sicherung anlegen.")
    check = last_check if isinstance(last_check, dict) and last_check.get("name") == newest.get("name") else None
    if not check:
        return item("backup", label, UNKNOWN, None, f"{newest.get('name')} vom {_date(created)} · Integrität ungeprüft",
                    "Die letzte Sicherung wurde noch nicht geprüft.", "Wiederherstellung nach Datenverlust.",
                    "Settings → Sicherung: „Prüfen“.")
    if not check.get("ok"):
        return item("backup", label, CRITICAL, check.get("at"), f"{newest.get('name')} · Prüfung fehlgeschlagen",
                    "Die letzte Sicherung ist beschädigt oder unvollständig.", "Wiederherstellung nach Datenverlust.",
                    "Settings → Sicherung: neue Sicherung anlegen und prüfen.")
    return item("backup", label, OK, check.get("at"), f"{newest.get('name')} vom {_date(created)} · geprüft")


def version(installed: dict, last: dict | None, now: datetime) -> dict:
    label = "Version und Updates"
    if not installed:
        return item("version", label, INFO, _iso(now), "Entwickler-Ordner: Updates kommen über Git")
    current = str(installed.get("version") or installed.get("build") or "?")
    if not isinstance(last, dict):
        return item("version", label, UNKNOWN, None, f"Version {current} · Update-Prüfung noch nicht gelaufen",
                    "Seit dem Start gab es keine Update-Prüfung.", "Updates und bekannte Probleme.",
                    "Settings → Updates: „Prüfen“.")
    if last.get("error"):
        return item("version", label, WARNING, last.get("at"), f"Version {current} · Prüfung ging nicht",
                    str(last["error"]), "Updates.", "Settings → Updates: Adresse prüfen, dann „Prüfen“.")
    if last.get("incompatible"):
        return item("version", label, WARNING, last.get("at"), f"Version {current}",
                    "Eigene Erweiterungen oder Agenten passen nicht zur neuen Version.", "Das nächste Update.",
                    "Settings → Updates: Liste ansehen, erst dann installieren.")
    if last.get("available"):
        return item("version", label, INFO, last.get("at"), f"Version {current} · {last.get('latest') or 'neue Version'} verfügbar",
                    next_step="Settings → Updates: ansehen. Installiert wird erst nach deiner Bestätigung.")
    return stale(item("version", label, OK, last.get("at"), f"Version {current} · aktuell",
                      next_step="Settings → Updates: „Prüfen“."), now, UPDATE_MAX_AGE, "Update-Prüfung")


def connections(ws_token_active: bool, dashboard_local_reason: str, now: datetime) -> dict:
    """Marketplace Schritt 3a (ADR 0006 Punkt 1): Schlüssel für Verbindungen und Reichweite des Dashboards."""
    label = "Verbindungen"
    if not ws_token_active:
        return item("connections", label, WARNING, _iso(now), "Verbindungen ohne Schlüssel",
                    "websocket.require_token ist aus oder der Schlüssel konnte nicht geschrieben werden. "
                    "Jedes Programm auf diesem PC kann sich verbinden.", "Jede lokale Verbindung zu Trinity; kritische Aktionen "
                    "(Löschen, Wiederherstellen, Update, Zusammenlegen) sind gesperrt.",
                    "In settings.json websocket.require_token auf true setzen und Trinity neu starten.")
    if dashboard_local_reason:
        return item("connections", label, INFO, _iso(now), "Dashboard nur auf diesem PC", dashboard_local_reason,
                    "Zugriff vom Handy oder über Tailscale.", "Im Dashboard am PC die Anmeldung einrichten.")
    return item("connections", label, OK, _iso(now), "Alle Verbindungen brauchen einen Schlüssel")


def modules(bundled: dict, now: datetime) -> dict:
    """Schritt 4c (ADR 0005 §9): Prüfstand der mitgelieferten Module (`ExtensionManager.bundled_report`)."""
    label = "Module"
    state, count = bundled.get("state"), int(bundled.get("count") or 0)
    if state == "broken":
        names = ", ".join(bundled.get("broken") or []) or "alle mitgelieferten Module"
        cause = f"{names}: {bundled.get('reason')}" if bundled.get("reason") else names
        return item("modules", label, WARNING, _iso(now), f"{len(bundled.get('broken') or []) or 'Alle'} "
                    "mitgelieferte Module defekt", cause, "Diese Module sind aus; Trinity läuft ohne sie weiter.",
                    "Trinity mit dem Setup neu installieren oder das nächste Update einspielen.")
    if state == "unsigned":
        return item("modules", label, INFO, _iso(now), f"{count} mitgelieferte Module · unsigniert (Entwicklung)",
                    "Im Entwicklungsstand fehlt die Signatur (modules/index.json.sig); ein Setup ist immer signiert.")
    if state == "signed":
        return item("modules", label, OK, _iso(now), f"{count} mitgelieferte Module · signiert")
    return item("modules", label, OK, _iso(now), "Keine mitgelieferten Module")


def dock(status: dict, now: datetime) -> dict:
    """Trinity Dock Protocol v1.0: Verbindungszustand zu Trinity Workspace (nur aktiv wenn konfiguriert)."""
    label = "Trinity Workspace (Dock)"
    if not status.get("enabled"):
        return item("dock", label, INFO, _iso(now), "nicht aktiviert")
    if status.get("halted"):
        return item("dock", label, INFO, _iso(now), "pausiert (Not-Aus)")
    state = status.get("state")
    if not status.get("paired"):
        cause = status.get("last_error") or "Es liegt noch kein Dock-Token vor."
        return item("dock", label, WARNING, _iso(now), "nicht gekoppelt", cause,
                    "Events und Workspace-Kontext.", "TRINITY_DOCK_PAIRING_CODE oder TRINITY_DOCK_TOKEN prüfen.")
    if state == "degraded" or status.get("last_error"):
        return item("dock", label, WARNING, status.get("last_heartbeat_at") or _iso(now),
                    "eingeschränkt (degraded)", status.get("last_error") or "Heartbeat fehlgeschlagen.",
                    "Workspace-Sync und Inbox-Events.", "Erreichbarkeit von TRINITY_WORKSPACE_URL prüfen.")
    org = status.get("organization_name")
    val = f"verbunden · {org}" if org else "verbunden"
    return item("dock", label, OK, status.get("last_heartbeat_at") or _iso(now), val)


def report(items: list[dict], now: datetime) -> dict:
    ordered = sorted(items, key=lambda i: ORDER.index(i["level"]))
    counts = {level: sum(1 for i in ordered if i["level"] == level) for level in ORDER}
    return {"type": "health_info", "checked_at": _iso(now), "items": ordered, "counts": counts}

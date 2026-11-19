"""Fehlercodes mit Lösungshinweis (Zieldatei 27.7, Produktreife Schritt 7).

Jede Störungsmeldung an die Oberfläche (`TrinityCore.notice`) bekommt einen festen Code (T-…) und einen Hinweis,
was der Nutzer tun kann. Der Code bleibt gleich, auch wenn sich der Meldungstext ändert. Er steht im Chat, im
Diagnose-Paket und in docs/product/fehlercodes.md, so finden Meldung, Doku und Support-Anfrage zueinander.
Bestätigungen und Hinweise ohne Störung (Ollama wieder da, Mikrofon kalibriert, Zahlungs-Rückfragen) haben keinen Code.

Bereiche: T-1xx Einstellungen und Schlüssel, T-2xx lokale Modelle, T-3xx Arbeitsspeicher und Leistung,
T-4xx Mikrofon und Stimme, T-5xx Kosten, T-6xx Installation und Updates. Ein Code wird nie neu vergeben.
"""
from __future__ import annotations

# interner Meldungs-Code -> (Fehlercode, Lösungshinweis)
CODES: dict[str, tuple[str, str]] = {
    "settings_invalid": ("T-101", "Öffne config/settings.json in einem Editor und korrigiere die Stelle, oft fehlt ein "
                                  "Komma oder ein Anführungszeichen. Danach Trinity neu starten."),
    "api_key_missing": ("T-102", "Infobereich-Symbol → „Einrichtung öffnen…“ → Schritt Cloud-Schlüssel. Ohne Schlüssel "
                                 "arbeitet Trinity nur lokal."),
    "api_key_invalid": ("T-103", "Prüfe den Schlüssel im Konto des Anbieters (abgelaufen, gesperrt, Tippfehler) und trage "
                                 "ihn in der Einrichtung im Schritt Cloud-Schlüssel neu ein."),
    "ollama_down": ("T-201", "Starte Ollama über das Startmenü. Fehlt es, installiere es in der Einrichtung im Schritt "
                             "Hardware & Betriebsmodell. Trinity merkt von selbst, wenn Ollama wieder läuft."),
    "ollama_restart": ("T-202", "Nichts tun, Trinity startet Ollama selbst neu. Kommt die Meldung oft, schließe Programme, "
                                "die viel Arbeitsspeicher oder die Grafikkarte belegen."),
    "model_missing": ("T-203", "Lade das Modell im Panel Models herunter oder wähle dort ein installiertes Modell als "
                               "Hauptmodell."),
    "local_timeout": ("T-204", "Schließe Programme, die die Grafikkarte belegen (Spiele, Videoschnitt), oder wähle im "
                               "Panel Models ein kleineres Hauptmodell."),
    "local_unavailable": ("T-205", "Prüfe, ob Ollama läuft (T-201) und das Hauptmodell installiert ist (T-203)."),
    "cloud_fallback": ("T-206", "Soll nichts das Gerät verlassen: Einrichtung → Schritt Hardware & Betriebsmodell → Lokal."),
    "ram_low": ("T-301", "Schließe Programme mit viel Arbeitsspeicher (Browser mit vielen Tabs, Spiele). Trinity arbeitet "
                         "weiter, nur die Stimme ist langsamer."),
    "ram_critical": ("T-302", "Schließe andere Programme oder wähle im Panel Models ein kleineres Hauptmodell."),
    "tts_slow": ("T-303", "Wähle in der Einrichtung im Schritt Sprachausgabe eine schnellere Stimme (Piper oder "
                          "Windows-Stimme). Der Text erscheint immer sofort."),
    "no_microphone": ("T-401", "Schließe ein Mikrofon an, wähle es in Windows unter Einstellungen → System → Sound → "
                               "Eingabe und starte Trinity neu. Schreiben geht immer."),
    "calibration_failed": ("T-402", "Schließe zuerst ein Mikrofon an (T-401) und starte das Kalibrieren dann erneut."),
    "voice_missing": ("T-403", "Lade die Stimme im Panel Sprachen und Stimmen herunter."),
    "budget_exhausted": ("T-501", "Morgen geht es von selbst weiter. Das Tageslimit steht in config/settings.json unter "
                                  "budget.daily_limit_usd."),
    "update_failed": ("T-601", "Öffne Settings → Updates und versuche das Update noch einmal oder geh zur Vorversion "
                               "zurück. Das Backup von vor dem Update stellst du unter Settings → Backup und Wiederherstellung wieder her."),
}


def lookup(code: str) -> tuple[str, str] | None:
    """(Fehlercode, Lösungshinweis) zu einem Meldungs-Code, None ohne Störung. `voice_missing_<sprache>` ist ein Code."""
    if code.startswith("voice_missing_"):
        code = "voice_missing"
    return CODES.get(code)

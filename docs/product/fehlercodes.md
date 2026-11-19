# Fehlercodes

Stand 2026-11-19 (Zieldatei 27.7, Produktreife Schritt 7, T-601 seit Schritt 21).

Meldet Trinity eine Störung, steht im Chat unter der Meldung ein Code (T-…) und was du tun kannst. Der Code bleibt gleich, auch wenn sich der Text der Meldung ändert. Er steht auch im Diagnose-Paket (`fehlercodes.json`, nur Code, Stufe und Zeitpunkt, kein Meldungstext). Nenne ihn bei einer Support-Anfrage.

Bestätigungen und Hinweise ohne Störung (Ollama wieder erreichbar, Mikrofon erkannt, Mikrofon kalibriert, Rückfragen zu Zahlungen) haben keinen Code.

Quelle der Tabelle ist `backend/services/error_codes.py`. Ein Test prüft, dass jede Störungsmeldung einen Code hat und diese Tabelle jeden Code nennt. Ein Code wird nie neu vergeben.

## T-1xx Einstellungen und Schlüssel

| Code | Meldung | Was tun |
|---|---|---|
| T-101 | `config/settings.json` ist kein gültiges JSON, Trinity läuft mit Standardwerten | Datei in einem Editor korrigieren (oft fehlt ein Komma oder ein Anführungszeichen), Trinity neu starten |
| T-102 | Kein Cloud-Schlüssel hinterlegt | Infobereich-Symbol → „Einrichtung öffnen…“ → Schritt Cloud-Schlüssel; ohne Schlüssel arbeitet Trinity nur lokal |
| T-103 | Ein Anbieter lehnt den Schlüssel ab | Schlüssel im Konto des Anbieters prüfen, in der Einrichtung neu eintragen |

## T-2xx Lokale Modelle

| Code | Meldung | Was tun |
|---|---|---|
| T-201 | Ollama ist nicht erreichbar oder nicht installiert | Ollama über das Startmenü starten oder in der Einrichtung (Schritt Hardware & Betriebsmodell) installieren |
| T-202 | Ollama antwortet nicht, Trinity startet es neu | Nichts tun; kommt es oft, Programme mit viel Speicher- oder Grafikkarten-Last schließen |
| T-203 | Das Hauptmodell ist nicht installiert | Im Panel Models herunterladen oder ein installiertes Modell als Hauptmodell wählen |
| T-204 | Das lokale Modell braucht zu lange | Programme schließen, die die Grafikkarte belegen, oder im Panel Models ein kleineres Hauptmodell wählen |
| T-205 | Kein lokales Modell hat geantwortet | T-201 und T-203 prüfen |
| T-206 | Eine Antwort kam nach einem lokalen Ausfall aus der Cloud | Soll nichts das Gerät verlassen: Einrichtung → Hardware & Betriebsmodell → Lokal |

## T-3xx Arbeitsspeicher und Leistung

| Code | Meldung | Was tun |
|---|---|---|
| T-301 | Wenig freier Arbeitsspeicher, die Stimme läuft auf dem Prozessor | Programme mit viel Arbeitsspeicher schließen |
| T-302 | Zu wenig Arbeitsspeicher für das lokale Modell | Andere Programme schließen oder im Panel Models ein kleineres Hauptmodell wählen |
| T-303 | Die Sprachausgabe ist langsam | In der Einrichtung (Schritt Sprachausgabe) Piper oder die Windows-Stimme wählen |

## T-4xx Mikrofon und Stimme

| Code | Meldung | Was tun |
|---|---|---|
| T-401 | Kein Mikrofon erkannt | Mikrofon anschließen, in Windows unter Einstellungen → System → Sound → Eingabe wählen, Trinity neu starten; Schreiben geht immer |
| T-402 | Kalibrieren ohne Mikrofon | Zuerst T-401 beheben, dann erneut kalibrieren |
| T-403 | Für eine Sprache ist keine Stimme geladen | Im Panel Sprachen und Stimmen herunterladen |

## T-5xx Kosten

| Code | Meldung | Was tun |
|---|---|---|
| T-501 | Das Tageslimit für Cloud-Kosten ist erreicht, Trinity arbeitet nur lokal | Morgen geht es von selbst weiter; das Limit steht in `config/settings.json` unter `budget.daily_limit_usd` |

## T-6xx Installation und Updates

| Code | Meldung | Was tun |
|---|---|---|
| T-601 | Das letzte Update wurde nicht abgeschlossen, die alte Version läuft weiter | Unter Settings → Updates noch einmal versuchen oder zur Vorversion zurück; das Backup von vor dem Update unter Settings → Backup und Wiederherstellung zurückholen |

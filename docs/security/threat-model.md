# Bedrohungsmodell für Core und Module

Status: GEPLANT (Marketplace, Schritt 2, 2026-11-28). Grundlage: Zieldatei v7.2
§6, §9, §10 und Marketplace-Plan v1.1 §5, §8, §9.

## Schutzgüter

| Schutzgut | Wo | Warum wichtig |
|---|---|---|
| API-Schlüssel und Tokens | `config/settings.json`, Windows-Anmeldeinformationen (`secret-store.js`) | Kosten, fremder Zugriff auf Konten |
| WS-Token, Bestätigungsschlüssel | `config/ws_token`, künftig daneben (ADR 0006) | wer sie hat, spricht als HUD mit dem Backend |
| Gedächtnis | Obsidian Vault, Bereiche nach `personal_areas` | persönliche Daten |
| Dateien des Nutzers | freigegebene Ordner über `file_access` | persönliche Daten, Datenverlust |
| Identitätskern | `identity.md` | Verhalten von Trinity |
| Integrität von Trinity | Programmdateien, `modules/`, Update-Schlüssel | dauerhafte Übernahme |
| Audit | `logs/audit.jsonl` | Nachvollziehbarkeit (Regel 7: nie rotiert) |
| Verfügbarkeit des Core | Backend, Voice Loop | Trinity muss starten und antworten |

## Vertrauenszonen (v7.2 §9)

| Zone | Wer | Darf |
|---|---|---|
| Core | Backend-Prozess, Electron Main, gebündelte Funktionsmodule (ADR 0009) | alles im Rahmen der Policy Engine |
| Renderer | HUD, Display, Shell, Setup | nur über WebSocket mit Token und über geprüfte IPC-Handler (ADR 0006). HUD allein darf kritische Aktionen anfragen. |
| Deklarative Module | Daten in `modules/` und `extensions/` | nur Beiträge an Extension Points nach Schema (ADR 0005) |
| Code-Module aus dem Katalog | Extension Host (ADR 0007) | nur Werkzeuge über den Tool Broker, nur mit Freigabe |
| Inhalte | Webseiten, Dateien, E-Mails, Werkzeug-Ausgaben, Antworten externer Modelle | nichts. Sie sind Daten mit Herkunft (prompt-injection.md). |
| Externe Dienste | OpenRouter, Gemini, Groq, Telegram, Wetter | bekommen nur, was die Datenschleuse durchlässt |

## Angreifer und Wege

| Angreifer | Weg | Gegenmaßnahme | Wo festgelegt |
|---|---|---|---|
| Bösartiges oder fehlerhaftes Modul | liest Schlüssel, fremde Module, Gedächtnis | Default Deny, Scopes, Tool Broker, Extension Host | ADR 0005 Punkt 7, ADR 0006 Punkt 5, ADR 0007 |
| Bösartiges Modul | schaltet anderes Modul still ab, überschreibt Theme oder Hotkey | Resolver blockiert und erklärt | ADR 0005 Punkt 5 |
| Manipuliertes Paket | Zip Slip, Symlink, Übergröße, falsche Signatur, Downgrade | Prüfung vor dem Entpacken, TUF-lite | ADR 0008 Punkt 2 und 6 |
| Publisher-Imitation | Modul-ID mit `trinity.`-Präfix von fremder Quelle | Identität über Delegation und Schlüssel | ADR 0005 Punkt 2, ADR 0008 Punkt 3 |
| Kompromittierter Renderer | sendet `confirm: true`, ruft IPC aus iframe, öffnet Fenster | Server-Nonces, Gegenzeichnung durch Main, Absenderprüfung, Navigationsschutz | ADR 0006 Punkt 3 und 4 |
| Webseite in der Stage oder im Browser | verbindet sich mit `ws://localhost:8765` | Token Pflicht, Origin-Prüfung, sandboxed iframe | ADR 0006 Punkt 1 und 4 |
| Gerät im LAN | Dashboard 8090 ohne Anmeldung | ohne Anmeldung nur `127.0.0.1` | ADR 0006 Punkt 2 |
| Prompt Injection | Anweisungen in Datei, Webseite oder Werkzeug-Ausgabe | Inhalte sind Daten, Schema außerhalb des Modells, Policy je Aufruf | prompt-injection.md |
| Selbstentwicklung von Trinity | ändert geschützten Kern oder `modules/` | Sperrliste der Selbstentwicklung, signierter Index | ADR 0005 Punkt 9, v7.2 §6 |
| Abgefangene Leitung oder übernommener Server | liefert alte oder fremde Metadaten | Signaturen, Ablauf, steigende Versionen | ADR 0008 Punkt 2 |

## Annahmen und bewusste Grenzen

- **Gleicher Windows-Nutzer:** Ein Prozess mit den vollen Rechten des Nutzers
  kann Schlüssel, WS-Token und Bestätigungsschlüssel lesen und Code ändern.
  Das liegt außerhalb dieses Modells. Die Maßnahmen schützen gegen Module,
  Inhalte, Renderer und Fehler.
- **Gebündelte Funktionsmodule** laufen im Backend-Prozess (ADR 0009). Sie sind
  so vertrauenswürdig wie der Core, weil sie aus derselben signierten Quelle
  kommen.
- **Root-Schlüssel** liegt auf demselben PC wie die anderen Schlüssel
  (ADR 0008 Punkt 1). Er ist nicht offline.
- **Isolation** von Code-Modulen gilt erst, wenn der PoC sie belegt
  (ADR 0007). Bis dahin laufen sie nur im Lab und im Kanal Internal.

## Release-Blocker (v7.2 §10)

Vor einer Beta muss jeder Fall aus ADR 0006 Punkt 6 und aus
[../marketplace/teststrategie.md](../marketplace/teststrategie.md) §11.3 als
Test grün sein. Der Stand steht in `docs/release/gates.md` (Schritt 12).

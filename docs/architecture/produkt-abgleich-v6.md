# Abgleich Zieldatei Abschnitte 46 bis 59 (Produktreife Personal 1.0) mit dem Repository

> Stand 2026-11-24, neunter Auftrag, Schritt 1 nach Zieldatei 59.2. Grundlage:
> `TRINITY_Zieldatei.md` v6.1, Abschnitte 46–59 (seit Commit dc9c1f6 zur
> Umsetzung freigegeben), und ein Code-Abgleich des Arbeitsbranches
> `feature/hud-nocturne-v6`. Kennzeichnungen nach Zieldatei Abschnitt 12.
> Die Abnahme (59.2 Schritt 6) ist nicht beauftragt. Deshalb wird nichts aus
> diesem Auftrag als IMPLEMENTIERT geführt. Neues ist PROTOTYP.

## 1. Kurzfassung

- Fast alle Bausteine von Personal 1.0 (51.1 A–H) sind als PROTOTYP
  vorhanden: Chat und Stimme, Gedächtnis mit Herkunft, Lebensbereiche,
  Wissenszentrale, Ziele und Entscheidungs-Akten, Lernen, Zeitleiste,
  Graph, Agenten, Workflows, eine Inbox, Setup, Keystore, Sicherung,
  Diagnose und Update.
- Von den sechs Kernfunktionen aus 46 gibt es noch keine als gemeinsame
  Ansicht. Für fünf liegen die Datenquellen schon vor: Operations Center,
  Unified Search, Answer Provenance, Action Preview und System Health. Global
  Capture fehlt ganz.
- Die Oberfläche hat 21 Panels in acht Rail-Gruppen. Diese Gruppen sind
  technisch geordnet (Übersicht, Agenten, Aufgaben, Workflows, Modelle &
  Verbrauch, Verlauf, Marktplatz, Einstellungen) und nicht nach den
  Hauptbereichen aus 53.
- Die Design-Tokens stehen inline in `index.html`. Shell, Display und Setup
  wiederholen Farben. Einige Stellen nutzen noch echte Emoji (👍👎🎓📎).
- Junior speichert die Altersgruppe im Klartext in `settings.json`. Ein
  Geburtsdatum, eine Verschlüsselung, Export und Löschen fehlen.
- Wallet ist schon aus (`wallet.enabled: false`), aber in Rail, Setup,
  Hilfe und Display noch sichtbar.

## 2. Kernfunktionen aus Abschnitt 46

Die kanonische Quelle stammt aus 52.1. „Wiederverwenden“ zeigt, worauf die
Funktion aufbaut. Es entsteht keine zweite Engine und kein zweiter Index.

| Funktion | Vorher | Wiederverwenden (kanonische Quelle) | Lücke | Nach Schritt 5 |
|---|---|---|---|---|
| 46.4 Operations Center | fehlt (Bausteine) | `task_manager.py` (Status `running`, `paused`, `completed`, `failed`, `cancelled`, `blocked`; `retry_task` vergibt eine neue `task_id` mit `retry_of`), `task_update` (alle 2 s), `workflows_get`, `agents_get`/`agent_op`, `traces_get`, `audit_get`, `inbox.js` | Keine gemeinsame Ansicht. Die 7 Zustände aus 46.4 sind nicht abgebildet. Ziel, Agent, Modell, Dauer und Kosten werden nicht gemeinsam angezeigt. Traces sind nicht mit der Aufgabe verknüpft. | PROTOTYP |
| 46.3 Unified Search | PROTOTYP (nur Befehle) | `command-palette.js` (Rail-Knöpfe und Aktionen), `knowledge_search` (Wissenszentrale mit Rechten), `memory_explore` (Fakten), Ziele, Entscheidungen, Lernen, Zeitleiste | Es gibt keinen gemeinsamen Suchzugang über die Inhalte. Treffer haben keine Gruppen mit Herkunft und Datum und keine Filter. „Keine Treffer“ und „Quelle nicht verfügbar“ sind nicht getrennt. | PROTOTYP |
| 46.5 Answer Provenance | PROTOTYP | `provenance.py` (Verweise der letzten 50 Antworten im Speicher), `answer-basis.js` (Ansicht „Grundlage“, `ui.answer_provenance`), `_record_trace` | Recherche-URLs zurückgestellt; Wissenstreffer nicht im Chat-Kontext; nichts über einen Neustart hinaus; Chat-Kontext ohne `context_id` (Anzeige filtert erst beim Ansehen). | PROTOTYP |
| 46.6 Action Preview | PROTOTYP | `action_preview.py` (Vorschau mit Plan-Hash), `workflows.preview_research`, `workflow_preview`, `action-preview.js` (`ui.action_preview`); daneben `code_confirm`/`code_undo`, `policy_engine.decide`, Bestätigung destruktiver Aktionen im WindowsAgent | Nur der Recherche-Workflow hat Vorschau und Hash-Freigabe. Schritte nicht einzeln änderbar; kein Vergleich Ist gegen Plan; Selbstentwicklung nicht an den Hash gebunden; Vorschau nicht gespeichert. | PROTOTYP |
| 46.7 System Health & Recovery | PROTOTYP | `health.py` (Prüfpunkte mit Stufe, Zeitpunkt, Ursache, Betroffenem, nächstem Schritt), `health_get`, `panel-health.js`; Quellen: `local.health`, `cloud.status` + `provider_tests`, `memory_guard`, `task_manager`, `backup_check`, `update_check` | Keine geführte Wiederherstellung; letzte Sicherungs- und Update-Prüfung nur im Speicher; Hintergrunddienste nur über Aufgaben (kein Scheduler, Telegram, Wake-Word); keine Kompatibilitätsliste; kein automatisches Neuprüfen. | PROTOTYP |
| 46.2 Global Capture | PROTOTYP | `electron/capture.js` (eigenes Kürzel, Sperrliste, Konfliktmeldung), `capture-view.js` (Dialog mit Art, Kontext und Ziel), `capture.py` + WS `capture_save` → `capture_saved`; Schalter `capture.enabled` (Standard aus) | Dialog im HUD statt eigenem kompakten Fenster; Vorschlag nach festen Regeln statt Modell; kein Zwischenspeicher ohne Backend; keine Dateien oder Links; „Aufgabe“ nur notiert; Kürzel-Änderung erst nach Neustart. | PROTOTYP |

Zuordnung der Zustände für das Operations Center. Grundlage ist 46.4. Es
gibt keinen erfundenen Zustand. Umgesetzt in `backend/services/ops_center.py`
(Produktreife Schritt 5a); ein Test prüft, dass jeder Zustand aus
`task_manager.py` und `workflows.py` zugeordnet ist.

| Zustand 46.4 | Quelle |
|---|---|
| Wartend | Workflow `queued`. Der TaskManager kennt keinen Warte-Zustand. |
| Aktiv | Aufgabe `running`, Workflow `in_progress` |
| Freigabe erforderlich | Workflow `review`. Die Freigabe selbst bleibt in der Inbox, das Operations Center verweist nur dorthin. |
| Blockiert | Aufgabe `blocked` (Rückfrage oder Grund) und `paused` (Fortsetzen nur durch den Nutzer), Workflow `blocked`. Ein unbekannter Zustand erscheint ebenfalls als Blockiert, mit dem Grund „unbekannter Zustand“. |
| Fehlgeschlagen | Aufgabe `failed` |
| Abgebrochen | Aufgabe `cancelled`; Workflow `cancelled`, `expired` und `rejected` (nicht angenommen, mit Grund) |
| Abgeschlossen | Aufgabe und Workflow `completed` |

## 3. Personal 1.0, Bereiche A–H (51.1)

| Bereich | Stand | Belege | Lücke für 1.0 |
|---|---|---|---|
| A Assistent und Interaktion | PROTOTYP | Chat im HUD, Voice Loop (STT/TTS), Sitzungen im Vault, `model_router`, `context-bar.js`, `answer-meta.js` | Quellenzugang je Antwort (→ 46.5) |
| B Gedächtnis und Wissen | PROTOTYP | Fakten mit Herkunft (`trinity-herkunft.json`), `memory_explorer`, Lebensbereiche (`area_set`), Wissenszentrale (`knowledge_*`), Graph (`graph_get`), Sicherung (`backup_*`) | Provenance (46.5), Suche über alles (46.3) |
| C Persönliche Arbeit | PROTOTYP | Ziele mit Routinen (`goal_*`, `goal_routine_done`), Entscheidungs-Akten (Panel Ziele), Lernen (`learning_*`), Zeitleiste und Szenarien (`timeline_*`), Hinweise (`notice_store`) | Abnahme (59.2 Schritt 6, nicht beauftragt) |
| D Agenten und Automatisierung | PROTOTYP | Agent Registry (`agents_get`, `agent_save`, `agent_op`), Workflows (`workflow_*`), Inbox (`inbox.js`), Selbstentwicklung (`code_*`) | Operations Center (46.4), Action Preview (46.6) |
| E Erfassung, Suche, Integration | PROTOTYP | Befehlspalette, Dateifreigaben (`file_access_*`), WindowsAgent, Recherche durch die Datenschleuse | Global Capture (46.2), Unified Search (46.3) |
| F Modell, System, Daten | PROTOTYP | Setup mit Hardwareerkennung, Profile lokal/gemischt/Cloud, Keystore (`keystore.py`), Diagnosepaket, Update mit Signatur, Sicherung mit Prüfung | System Health (46.7) |
| G Oberfläche | PROTOTYP | Nocturne und vier weitere Themes (`appearance.js`), Befehlspalette, `keyboard-nav.js`, Chat-Zustände und Kompakt-Rail (`hud-layout.js`), Dichte (`layout.js`) | Hauptbereiche (53), zentrale Tokens und Bibliothek (55), Emoji (Ansichten seit 25.11. über `setView`, siehe 8.2) |
| H Profil und Junior | PROTOTYP | `junior.py` (Module, PIN, Selbsthilfe-Signal), `panel-junior.js` mit Karte „Persönliches Profil“, `profile.py` (Geburtsdatum verschlüsselt in `profile.enc`, Schlüssel `profile.key` im Schlüsselspeicher, Export, Löschen), Setup fragt die Altersgruppe ab | Setup fragt kein Geburtsdatum; die Altersgruppe aus dem Profil schaltet nur den Junior-Modus ein; keine weiteren Profilfelder; rechtliche Prüfung (siehe 5) |

## 4. Zuordnung der Panels zu den Hauptbereichen (53)

Bereichsnamen auf Deutsch (Nutzer-Entscheidung 2026-11-24). Panel-IDs und
Beschriftungen bleiben gleich (Entscheidung vom 13.11.). Eine Funktion hat
genau einen Ort. Die Befehlspalette führt zu demselben Ort.

| Hauptbereich | Inhalte (Panel-ID bzw. Ansicht) |
|---|---|
| Start | `notices` (Meldungen), Inbox, offene und blockierte Aufgaben, Systemwarnungen nur bei Handlungsbedarf |
| Assistent | Chat (`chat-view`), Anhänge, Stimme, Antwort-Grundlage (46.5) |
| Arbeitsbereich | `goals` (Ziele, Routinen, Entscheidungs-Akten), `learning` |
| Wissen | `memory`, `timeline`, `graph`, `sleep` (Schlaf prüft das Gedächtnis), Wissenszentrale (im Memory-Panel) |
| Agenten | `agents`, `skills`, `traces` (aufklappbar), Operations Center (46.4) |
| Automationen | `workflows` |
| Builder | Werkbank (`builder-view`, `workspace-btn`, Alt+B) |
| System | `models`, `connect`, `privacy`, `settings`, `identity`, `languages`, `junior`, `extensions`, `discover`, System Health (46.7) |
| zurückgestellt | `wallet` (nicht in 1.0, 58) |

Ansichten nach 53.4: Normal (Standard), Kompakt (Kompakt-Rail und Dichte
„kompakt“ gibt es schon), Build (Werkbank), Fokus (Chat-Zustand
„Chatbereich“ ohne Seitenleisten) und Monitoring (Operations Center und
Health). Fokus und Monitoring entstehen aus vorhandenen Zuständen.
Umgesetzt am 2026-11-25 als „Ansicht: …“ in der Befehlspalette
(`navigation-v2.js` `setView`): Fokus = Kompakt-Rail und rechte Leiste aus,
Monitoring = Operations Center.

## 5. Eigene Abnahmepunkte: Junior-Profil und Wallet

### Junior-Profil (58, 51.1 H)

| Punkt | Vorher | Soll |
|---|---|---|
| Speicherort | `setup.age_group` im Klartext in `config/settings.json` | Verschlüsselte Profildatei. Den Schlüssel hält die Windows-Anmeldeinformationsverwaltung (über `keystore.py`). Kein neues Paket. |
| Geburtsdatum | fehlt | Freiwillig. Die Altersgruppe wird daraus abgeleitet. Ohne Geburtsdatum gilt die gewählte Altersgruppe. |
| Darstellung | „Altersgruppe“ | Ausdrücklich „Selbstauskunft“, nie „verifiziert“ |
| Rechte | ansehen und ändern (PIN) | Ansehen, ändern, exportieren, löschen |
| Zweckbindung | `prompt_block` nutzt nur die Altersgruppe | Unverändert: Kein Agent und kein Modell sieht das Geburtsdatum. |
| Übernahme | — | Keine Migration des echten Werts (Nutzer-Entscheidung 4b). Der alte Wert in `settings.json` bleibt Rückfall. |
| Rechtliche Prüfung | — | Vor einem Release nötig (58). Nicht Teil dieses Auftrags. |

Stand 5g (PROTOTYP): Alle Punkte außer der rechtlichen Prüfung sind umgesetzt (`profile.py`, `test_profile.py`).
Der Export ist eine Klartext-JSON-Datei, die der Nutzer selbst speichert.

Bekannte Grenze, wie in `junior.py`: Wer Dateien von Hand ändert, umgeht
den Modus. Die Verschlüsselung schützt Profilwerte vor dem Lesen, nicht vor
dem Löschen.

### Wallet (58, 51.5)

| Punkt | Vorher | Soll |
|---|---|---|
| Funktion | `wallet.enabled: false` | Unverändert aus. Code und Tests bleiben. |
| HUD | Rail-Knopf „Wallet“ sichtbar | Ausgeblendet. Auch Befehlspalette und Pfeiltasten führen nicht mehr hin. |
| Setup, Hilfe, Display | Verweise sichtbar | Ausgeblendet bzw. als „zurückgestellt (nicht in 1.0)“ gekennzeichnet |
| Autonome Zahlungen | aus | Aus. Gehören nicht zu P1 (59.2 Schritt 5). |

Stand 5h (PROTOTYP): Der Rail-Knopf trägt `hidden` in jeder Navigation, Befehlspalette
und Pfeiltasten überspringen ihn. Der Assistent bietet den Schritt „wallet“ nicht mehr
an, auch nicht unter „Einrichtung öffnen“ (`DEFERRED_STEPS`). Hilfe und Ziele-Panel
sagen „zurückgestellt (nicht in 1.0)“. Die Display-Ecke zeigt das Wallet weiter nur,
wenn es an ist. Kein Code und kein Test gelöscht.

## 6. Design (55)

| Punkt | Vorher | Soll (Schritt 3) |
|---|---|---|
| Tokens | 39 Variablen inline in `index.html`, Doppelungen in `shell.html`, `display.html` und `setup.html` | Eine Datei `tokens.css` mit semantischen Namen (App-Hintergrund, Arbeitsfläche, erhöhte Fläche, Overlay, Text primär/sekundär/deaktiviert, Rahmen, Akzent/Fokus, Erfolg/Warnung/Fehler/Info). Die Namen sind Aliase der bestehenden Variablen, damit der Theme-Wechsel (`appearance.js`) weiter wirkt. |
| Raster | gemischt | 4-px-Raster, Abstände 4/8/12/16/24/32/40, begrenzte Radius-Skala |
| Komponenten | je Panel eigene Klassen | Gemeinsame Klassen für Buttons (Primary, Secondary, Ghost, Destructive), Felder, Badges, leere Zustände |
| Icons | Phosphor als Inline-SVG in der Rail, daneben Emoji 👍👎 (`app.js`), 🎓 (`task-bar.js`, `panel-skills.js`, `display.js`), 📎 (`attachments.js`) | Phosphor als Inline-SVG statt Emoji. Typografische Zeichen ✓ ✗ ✕ bleiben, sie sind Text und keine Emoji. |
| Bewegung | teilweise `prefers-reduced-motion` | Überall beachtet |

Umgesetzt in Schritt 3 (2026-11-24): `electron/renderer/tokens.css`, `icons.js`, Komponentenliste `docs/product/komponenten.md`. Die Grundwerte (`--bg`, `--accent` …) bleiben je Seite als Wert vor dem ersten Skript; `appearance.js` bleibt die Quelle der Presets.

## 7. Plan und Reihenfolge (59.2, Schritte 1–5)

1. Dieses Dokument.
2. Klickbarer IA-Prototyp hinter `ui.navigation_v2` (Standard aus, seit
   2026-11-25 Standard an): die acht
   Hauptbereiche, Topbar mit Kontext, Suche, Capture, Inbox-Zähler und
   Status, linke Navigation nach Bereichen, rechte Kontextleiste
   einklappbar. Ist der Schalter an, verschwinden die alten Rail-Gruppen
   (keine zweite Navigation, 53.5). Keine neuen Backend-Schnittstellen.
3. `tokens.css` und Komponentenklassen. Emoji werden durch Phosphor ersetzt.
4. Alle Panels sind den Bereichen zugeordnet, Tastatur und Fokus bleiben
   erhalten.
5. Fehlende P1-Funktionen, je eine mit eigenem Commit, in dieser
   Reihenfolge: Operations Center, Unified Search, Answer Provenance, Action
   Preview, System Health, Global Capture. Danach Junior-Profil und Wallet
   ausblenden.

Sicherheitsrelevante Änderungen (Planversion in der Policy Engine, Junior)
sind durch die Nutzer-Freigabe vom 2026-11-24 gedeckt: „du darfst noch am
sicherheitskern arbeiten und das kannst du auch ändern, das ist eig später
für das produkt“.

## 8. Funktions-Freeze Personal 1.0 (57.2), Stand 2026-11-25

Zehnter Auftrag, 59.2 Schritte 6 und 7. Der Freeze legt den Umfang fest. Er
erklärt **nicht**, dass Personal 1.0 fertig ist. Der Release-Candidate-Lauf
(57.3) hat noch nicht begonnen. Was dafür fehlt, steht in 8.6.

### 8.1 Umfang, vom Nutzer bestätigt (2026-11-25)

Antwort auf die Klärungsfrage: „Ja, Umfang 58.3 bestätigt“.

- Abschnitte 35–45 (Trinity Personal) und aus 46 die sechs Ergänzungen:
  Global Capture, Unified Search, Operations Center, Answer Provenance,
  Action Preview, System Health.
- Junior gehört dazu: Profil, Geburtsdatum als Selbstauskunft, Schutzlogik.
- Nicht in 1.0: Wallet (zurückgestellt, 5h), Gmail, Hand-Tracking.
- Navigation nach Bereichen (`ui.navigation_v2`) ist seit dem 25.11. Standard.
  Die bisherige Leiste bleibt über den Schalter erreichbar (Regel 9).
- Nachtrag 2026-11-25 (Nutzer-Auftrag, vor dem RC-Lauf): Abschnitt 60 gehört nur
  mit seiner Stufe Personal 1.0 dazu. Das ist die Runtime-Schnittstelle mit
  der Anzeige von Modellen und Ressourcen. Deep Local mit Layer-Streaming ist
  Personal 2.x. Distributed Local gehört zum Ecosystem.
- Nachtrag 2026-11-25, abends (Nutzer-Auftrag „mach deep local fertig“): Deep
  Local liegt jetzt als PROTOTYP der Stufe 2.x im Stand. Ollama verteilt die
  Schichten auf Grafik- und Arbeitsspeicher, und bei Bedarf liest es die
  Gewichte über mmap von der SSD. Der Prototyp ist standardmäßig aus
  (`deep_local.enabled: false`, kein Modell gesetzt) und kein Teil des
  1.0-Umfangs. Damit bleibt 8.5 gewahrt: keine neue P1-Funktion im
  Auslieferungsstand.

### 8.2 Funktionen und Module

Jede Funktion hat genau ein Modul als kanonische Quelle. Die Bereiche A–H
stehen in Abschnitt 3, die Panels in Abschnitt 4. Ergänzend die Zuordnung
der Kernfunktionen:

| Funktion | Backend (kanonisch) | Oberfläche | Schalter |
|---|---|---|---|
| Chat und Stimme | `main.py` (`handle_user_text`), `model_router.py`, `stt_service.py`, `tts_service.py` | `app.js`, `hud-layout.js` | `voice_loop.enabled`, `wake_word.enabled` |
| Kontexte Personal/Work | `workflows.py` (`normalize_context`, `data_dir`), `memory_service.py` (`set_session_context`) | `context-bar.js` | — |
| Gedächtnis und Fakten | `memory_service.py` (mit Herkunft), `memory_explorer.py`, `memory_recall.py` | `panels.js` (Memory) | `memory_explorer.enabled` |
| Lebensbereiche | `memory_service.py` (`Sessions/Bereiche/`) | `context-bar.js` | — |
| Wissenszentrale | `knowledge_center.py` | Memory-Panel | `knowledge_center.enabled` |
| Ziele, Entscheidungs-Akten | `agents/goal_agent.py`, `decision_record.py` | `panel-goals.js` | `goal_engine.enabled`, `decision_records.enabled` |
| Lernen | `personal_learning.py` | `panel-learning.js` | `personal_learning.enabled` |
| Zeitleiste | `personal_timeline.py` | `panel-timeline.js` | `personal_timeline.enabled` |
| Graph | `knowledge_graph.py` | `panel-graph.js` | `knowledge_graph.enabled` |
| Agenten, Workflows | `agent_registry.py`, `workflows.py`, `task_manager.py` | `panel-agents.js`, `panel-workflows.js` | `agents.enabled`, `workflows.enabled` |
| Operations Center (46.4) | `ops_center.py` (ohne eigenen Zustand) | `panel-ops.js` | nur mit `ui.navigation_v2` |
| Unified Search (46.3) | `unified_search.py` | `command-palette.js` | `unified_search.enabled` |
| Answer Provenance (46.5) | `provenance.py` | `answer-basis.js` | `ui.answer_provenance` |
| Action Preview (46.6) | `action_preview.py` | `action-preview.js` | `ui.action_preview` |
| System Health (46.7) | `health.py` | `panel-health.js` | nur mit `ui.navigation_v2` |
| Global Capture (46.2) | `capture.py` | `electron/capture.js`, `capture-view.js` | `capture.enabled` (Standard aus) |
| Junior und Profil | `junior.py`, `profile.py`, `keystore.py` | `panel-junior.js` | `junior.enabled` |
| Setup, Sicherung, Update, Diagnose | `backup.py`, `updater.py`, `diagnostics_service.py` | `setup.html`, System-Panels | `backup.enabled`, `diagnostics.enabled` |
| Ansichten (53.4) | — | `navigation-v2.js` (`setView`), Befehlspalette | — |
| Lokale Laufzeit (60.4, Stufe 1.0) | `local_runtime.py` (nur lesend, Adapter Ollama) | `panel-models.js` („Lokale Laufzeit“) | `local_runtime.enabled` |
| Deep Local (60, PROTOTYP 2.x) | `local_runtime.py` (`deep_plan`), `agents/fugu_coordinator.py` (`run_deep_local`) | `panel-models.js` („Lokale Laufzeit“), Chat-Befehl | `deep_local.enabled` (Standard aus) |

### 8.3 Doppelungen und parallele Datenquellen (begründete Ausnahmen)

Keine Funktion hat zwei Engines. Diese Stellen halten Daten zusätzlich und
bleiben so, mit Begründung:

- **Operations Center:** liest nur `task_manager` und `workflows`. Die
  Verlaufsliste des TaskManagers liegt im Arbeitsspeicher und ist nach einem
  Neustart leer. Ein Speicher auf Platte wäre eine zweite Quelle neben den
  Workflow-Dateien.
- **Answer Provenance:** Die Verweise der letzten 50 Antworten liegen im
  Arbeitsspeicher. Die Quelle bleibt das Gedächtnis selbst. Der Speicher ist
  nur ein Index darauf.
- **Unified Search:** liest den Vault bei jeder Anfrage neu, statt einen
  eigenen Index zu führen. Das ist langsamer, aber es gibt keine zweite
  Wahrheit.
- **Arbeitsgespräch (seit 25.11.):** Im Kontext Work liegt das Gespräch nur
  im Arbeitsspeicher, nicht im Vault (ADR 0001.3/0001.4). Nach einem
  Neustart oder Kontextwechsel ist es weg. Das ist gewollt: Arbeitsdaten
  gehören nicht in den privaten Vault.
- **Junior-Altersgruppe:** `setup.age_group` in settings.json bleibt Rückfall
  neben `profile.enc` (Nutzer-Entscheidung 4b vom 24.11., keine Migration).

### 8.4 Prototypen und Schalter

Alles aus 46 und 53 ist PROTOTYP (Zieldatei 12). Nicht freigegebene Teile
sind aus oder ausgeblendet:

| Teil | Zustand im Auslieferungsstand (`settings.example.json`) |
|---|---|
| Global Capture | `capture.enabled: false`, Knopf in der Topbar ausgeblendet |
| Wallet | `wallet.enabled: false`, in jeder Navigation verborgen |
| Selbstentwicklung | `self_dev.enabled: false` |
| Cloud-Spezialisten | `specialists.enabled: false`, alle Rollen aus |
| Websuche | `web_research.enabled: false` |
| Bilderzeugung | `image_gen.enabled: false` |
| Shell, Display | `shell_enabled: false`, `display.enabled: false` |
| Dashboard im Netz | `dashboard.mdns_enabled`, `https_enabled`, `auth.enabled`: aus |
| Navigation nach Bereichen | `ui.navigation_v2: true` (Standard seit 25.11.), aus = bisherige Leiste |
| Deep Local (60, Stufe 2.x) | `deep_local.enabled: false`, `deep_local.model: ""` |

### 8.5 Regeln während des RC-Laufs

- Keine neue P1-Funktion, außer zur Behebung eines Blockers (57.4).
- Jede Änderung am Umfang bekommt einen eigenen Abschnitt hier mit Datum und
  wird erneut abgenommen.
- Zieldatei, CLAUDE.md und Benchmark-Maßstab ändert nur der Nutzer.

### 8.6 Was vor dem Release Candidate fehlt

- **Deine Sichtabnahme:** Die technische Prüfung im Sandkasten (8.7) ersetzt
  sie nicht.
- **Frischtest** auf einem zweiten PC.
- **Zwei Wochen echte Nutzung.**
- **Linie S:** ≥ 70 % S1 und ≥ 8/10 Wirkung, im 2-Wochen-Rhythmus.
- **Getrennte Testinstallation** für Setup, Update, Deinstallation und
  Wiederherstellung.
- **Rechtliche Prüfung Junior** (58.1).
- **Bekannte Grenze:** `user_mentioned()` nutzt im Kontext Work alle Fakten.
  Das ist eine lokale Faustregel und kommt nicht in den Prompt.

### 8.7 Technische Abnahme im Sandkasten (56), 2026-11-25

Geprüft mit CDP im Sandkasten (leerer Vault, eigenes Backend, echte
`config/settings.json` unberührt). Größen 1920×1080 mit 100, 125 und 150 %
(emuliert), 1366×768, 1024×768 und 1280×600, Themen Nocturne und Titanium,
jeder der 25 Einträge der Leiste.

- 0 Skriptfehler im verbundenen Lauf. Nach dem gewollten Backend-Abbruch kam
  nur der erwartete Verbindungsfehler. Kein Querlauf, kein Knopf außerhalb des Fensters, keiner
  ohne Namen, keine „null“ oder „undefined“ im Text.
- 60 Befunde, alle gewollt: PROTOTYP- oder „geplant“-Hinweise (siehe 8.4).
  Bei den 12 in der Werkbank ist zusätzlich das Chatfeld ausgeblendet, auch
  das ist gewollt.
- Tastatur: Strg+K, Pfeiltasten und Esc funktionieren, der Fokus kehrt in die
  Eingabe zurück. Der Eingabetext bleibt bei Panel-, Größen- und
  Ansichtswechsel stehen.
- Ansichten: Normal, Fokus, Kompakt, Build und Monitoring setzen die
  erwarteten Schalter.
- Ohne Backend zeigt das HUD einen Hinweis mit Neustart-Knopf statt leerer
  Felder. Live gewartet wurden 6 s. Der Wechsel auf „Trinity antwortet nicht“
  nach 60 s ist durch `connection-state.test.js` abgedeckt.
- Zwei Fehler gefunden und behoben (Commit `b25ec49`). „Ansicht: Build“
  öffnete Normal. Bei 1536 px lagen Strg+K und die Uhr außerhalb.

Grenzen: Die Skalierung ist emuliert, nicht am echten Bildschirm. Die
Sichtabnahme durch den Nutzer steht aus (8.6).

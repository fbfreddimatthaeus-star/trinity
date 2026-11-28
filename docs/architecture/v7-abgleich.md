# Abgleich Zieldatei v7.2 und Marketplace v1.1 mit dem Repository

Stand 2026-11-28, dreizehnter Auftrag, Schritt 1 (Marketplace §15.1).
Grundlage: Zieldatei v7.2 §2.1, §3.2, §3.3, §7, Marketplace v1.1 §3, §14 und
das Inventar aus `produkt-abgleich-v6.md` §8.2.

Dieser Abgleich ordnet **jede vorhandene Funktion** genau einer Stelle zu:

- **Core:** bleibt dauerhaft installiert und lässt sich nicht als Modul
  entfernen (v7.2 §2.1). Sicherheit, Datenschutz, Update, Wiederherstellung,
  Modulverwaltung und Konfliktprüfung sind immer Core (§2.1 letzter Absatz).
- **Vorinstalliertes Modul:** First-Party-Modul, das mit dem Setup kommt und
  über Extension Points beiträgt (Themes, Standard-Ausdrucksprofil, Stimmen).
- **Optionale Gruppe:** eine Modulgruppe aus v7.2 §3.2. Heute liegt der Code im
  Backend-Prozess. Nach ADR 0009 wird die Gruppe ein gebündeltes
  First-Party-Funktionsmodul mit Manifest. Sie kommt nur mit dem signierten
  Setup oder Update, nie über den Katalog.
- **Separater Produktbereich / zurückgestellt:** v7.2 §3.3. Der Code bleibt,
  ist aus und wird nicht über ein Personal-Modul freigeschaltet.

Nichts wird still gestrichen. Die Kennzeichnung „Ist“ folgt STATUS.md
(„Was läuft“, Produkt-Abgleich 8.4). Wo der Ist-Stand PROTOTYP ist, bleibt er
das auch nach der Zuordnung.

## 1. Core (v7.2 §2.1)

| Core-Bestandteil (v7.2) | Heute im Repository | Ist | Änderung in diesem Auftrag |
|---|---|---|---|
| Desktop-App, Setup, Einstellungen | `electron/main.js`, `setup.html`/`setup.js`, `function_test.py`, `tour.py`, `optional_packages.py`, `setup_prune.py`, `hardware.py`, `portable.py`, `config.py` | IMPLEMENTIERT | Theme-Vorauswahl im Setup: Titanium Copper (Schritt 5) |
| Hauptchat, Interaction für Text und Tastatur | `main.py` (`handle_user_text`), `presence_service.py`, `task_manager.py`, `agents/orchestrator.py`, `front_door.py`, `followup_math.py`, `language.py`, `attachments.py`, `user_messages.py`, `app.js`, `command-palette.js` (Navigation) | IMPLEMENTIERT | keine |
| Voice-Basisruntime | `stt_service.py`, `tts_service.py` (Engine), `_pyttsx3_worker.py` (Rückfall), `wake_word.py`, `audio_cues.py`, `audio_mute.py`, Voice Loop in `main.py` | IMPLEMENTIERT | TTS- und STT-Provider-Registry über `interaction.voice.provider` und `interaction.input.provider` (Schritt 11). pyttsx3 bleibt Core-Rückfall |
| Personality-Engine mit Identitätskern | `identity.md` im Vault, `memory_service.get_context`, `prompt_guard.py`, `STYLE_REMINDER` in `main.py` | IMPLEMENTIERT | `identity.md` und `get_context` bleiben unangetastet. Der Stil wird Ausdrucksprofil (siehe 2) |
| Theme-Engine mit Fallback | `electron/renderer/appearance.js` (`PRESETS`, `sanitize`, `varsFor`), `appearance-main.js`, `hud-layout.js` | IMPLEMENTIERT, ohne Fallback-Theme | Token-Schema v2, neutrales Fallback-Theme, Brücke vom Module Manager (Schritt 5) |
| Modellverwaltung und Routing | `model_router.py`, `local_llm_service.py`, `llm_service.py`, `cloud_llm_service.py`, `specialists.py`, `fugu_router.py` (Schatten), `local_runtime.py` (Stufe 1.0, lesend), `memory_guard.py`, `ollama_repair.py`, `provider_tests.py`, `budget_guard.py`, `token_log.py`, `decisions.py` | IMPLEMENTIERT | keine |
| Grund-Memory | `memory_service.py`, `memory_explorer.py`, `memory_recall.py`, `vector_store.py` (Embeddings für `memory_recall`) | IMPLEMENTIERT | keine |
| Kontexte und Datenräume | `workflows.normalize_context`, `memory_service.set_session_context`, `personal_areas.py`, `context-bar.js` (ADR 0001) | PROTOTYP | keine. Datenräume sind sicherheitsrelevant und darum Core |
| Eigenwissen | `user_messages.capabilities()`, `health.py`, `local_runtime.py` | IMPLEMENTIERT, feste Liste | `capabilities()` wird aus `capability.register` der aktiven Module abgeleitet (Schritt 5) |
| Lokale Wissensquelle mit Fundstellen | `knowledge_center.py`, `provenance.py`, `answer-basis.js` | PROTOTYP | keine |
| Capability Registry, Module Registry, Extension API, Konfliktprüfung | `extensions.py` (Manifest, Fingerprint-Freigabe), `agent_registry.py` (Verträge) | IMPLEMENTIERT für deklarative Erweiterungen, still exklusiv | Ausbau zum Module Manager mit Extension Points und Resolver, blockieren statt still abschalten (Schritt 4) |
| Policy Engine, Datenschleuse | `policy_engine.py`, `data_gate.py`, `file_access.py`, `action_preview.py` | IMPLEMENTIERT (Schleuse), PROTOTYP (Policy, Vorschau) | Server-Nonces für Bestätigungen (Schritt 3), Tool Broker (Schritt 7) |
| Grundaktionen | `windows_agent.py` (App öffnen), `control_service.py`, `file_access.py` | IMPLEMENTIERT | keine. Erweiterte Windows-Steuerung gehört zu „Integrationen“, die Grundaktion „App öffnen“ bleibt Core |
| System Health, Schlüssel, Backup/Restore, Updates, Deinstallation, Hilfe | `health.py`, `keystore.py`, `backup.py`, `updater.py`, `diagnostics_service.py`, `error_codes.py`, `notice_store.py`, `dev_mode.py`, `logger.py`, Not-Aus `stop_all`/`resume_all` | IMPLEMENTIERT / PROTOTYP (Backup, Health) | keine |
| Marketplace Client, Modulverwaltung | `panel-extensions.js` („Add-ons“), `discover.py` („Entdecken“) | fehlt als Marketplace | Lab, Pipeline, Client (Schritte 6, 8, 10) |
| Profil und Junior-Schutz | `profile.py`, `junior.py`, `panel-junior.js` | PROTOTYP, rechtliche Prüfung offen | keine. v7.2 §5: Schutzfunktionen sind fest im Core, Module dürfen sie nicht abschalten |

## 2. Vorinstallierte First-Party-Module

| Modul-ID | Heute | Extension Point | Schritt |
|---|---|---|---|
| `trinity.theme.titanium-copper` | Preset `titanium` in `appearance.js` | `ui.theme.global` (exklusiv) | 5, neu Standard für Neuinstallationen |
| `trinity.theme.nocturne` | Preset `nocturne` (heute Standard) | `ui.theme.global` | 5 |
| `trinity.theme.graphit-salbei`, `trinity.theme.mitternacht-indigo`, `trinity.theme.glut` | Presets `graphit`, `nacht`, `glut` | `ui.theme.global` | 5 |
| `trinity.personality.standard` | `STYLE_REMINDER`, Einstiegsprofil aus `setup_profile.py` | `personality.expression.profile` (exklusiv) | 5. `setup_profile` wird Parameter des Profils |
| `trinity.voice.piper-kerstin` | Piper Kerstin über sherpa-onnx, `piper_voices.py` | `interaction.voice.provider` (additiv) | 11 |
| `trinity.voice.kokoro` | kokoro-onnx Englisch `af_heart`, deutsche Stil-Datei Thorsten | `interaction.voice.provider` | 11 |
| `trinity.voice.xtts` | XTTS (optional, nur Prozessor) | `interaction.voice.provider` | 11, nicht vorinstalliert aktiv |
| `trinity.input.wake-word` | `wake_word.py` mit Engines `trinity` und `openwakeword` | `interaction.input.provider` | 11. Die Wake-Word-Runtime bleibt Core, die Profile werden Pakete |
| `trinity.layout.*` | `layout_profile.py` (exklusive Layout-Erweiterung) | `ui.layout.template` (exklusiv) | 4/5. Wird Konfiguration bzw. Layout-Modul |

## 3. Optionale Modulgruppen (v7.2 §3.2)

Jede Gruppe wird in Schritt 11 ein gebündeltes First-Party-Funktionsmodul.
Ihr Schalter in `settings.json` bleibt (Regel 9). Neu ist, dass der Module
Manager den Zustand zeigt und Navigation, Ansichten und Fähigkeiten nur
registriert, wenn das Modul aktiv ist.

| Gruppe (v7.2) | Vorhandene Funktionen | Ist | Zielstufe |
|---|---|---|---|
| Knowledge Plus | `knowledge_graph.py` (Graph), `personal_timeline.py` (Zeitleiste), `sleep_review.py` (Schlaf-Konsolidierung), `agents/learn_agent.py` (Lern-Modus über Gemini) | PROTOTYP / IMPLEMENTIERT (Lern-Modus) | 1.x / 2.x |
| Personal Workspace | `agents/goal_agent.py` (Ziele), `decision_record.py` (Entscheidungs-Akten), `personal_learning.py` (Lernvorhaben), `contacts_service.py` (Kontakte) | IMPLEMENTIERT (Ziele) / PROTOTYP | Grundversion jetzt, Erweiterungen modular |
| Agents & Automation | `agent_registry.py`, `agent_runner.py`, `workflows.py`, `ops_center.py`, Inbox, Selbstentwicklung (`self_dev_orchestrator.py`, `code_gen_service.py`, `change_check.py`, `intent_probe.py`, `self_test_service.py`, `self_optimize.py`, `challenge_service.py`, `codebase_rag.py`, `codebase_learner.py`, `git_workspace_service.py`, `git_tools.py`, `_selfdev_canary.py`), `agents/code_agent.py` (Terminal), `agents/fugu_coordinator.py` („Denk gründlich nach“), `agents/web_research_agent.py` | IMPLEMENTIERT (Selbstentwicklung, aus) / PROTOTYP (Agenten, Workflows, Ops) | Basis 1.x, fortgeschritten 2.x |
| Capture & Search | `capture.py`, `capture.js`, `capture-view.js`, `unified_search.py`, Suche in `command-palette.js` | PROTOTYP, Capture aus | 1.x |
| Builder & Studio | `builder_service.py`, `projection_service.py`, `sketch_service.py`, `image_gen_service.py`, `vision_service.py`, `graph_state_service.py`, `project_map_service.py`, `builder-view.js`, Werkbank und Workspace im HUD (Ambient Display am 2026-11-28 entfernt, Nutzer-Anweisung) | IMPLEMENTIERT | 1.x / 2.x |
| Integrationen | `windows_agent.py` (Fenster, Browser über Playwright), `web_browser_service.py`, `web_search_service.py`, `weather_service.py`, `telegram_service.py`, E-Mail-Platzhalter im Orchestrator | IMPLEMENTIERT / PROTOTYP (E-Mail) | einzeln nach Prüfung 1.x / 2.x |
| Performance & Game Mode | `game_mode_service.py`, `day_cycle.py` (Arbeiten, Standby, Herzschlag) | IMPLEMENTIERT | 1.x |
| Proactivity & Planning | `proactive_agent.py`, Briefing im Orchestrator, Wochenfrage | IMPLEMENTIERT, aus | 2.x |
| Deep Local | `local_runtime.deep_plan`, `fugu_coordinator.run_deep_local`, `colibri_service.py` | PROTOTYP, aus | 2.x |
| Scenario & Digital Twin | Szenarien in `personal_timeline.py` | PROTOTYP | 2.x |
| Voice Packs & Interaction Extensions | siehe 2, dazu ElevenLabs (HTTP 402, nicht genutzt) | IMPLEMENTIERT | Ergänzung zu Core-Voice |
| Theme & Layout Modules | siehe 2, dazu TrinityOS Shell (`trinity-shell.js`, `shell.html`) als alternative Oberfläche | IMPLEMENTIERT, Shell aus | 1.0 / 1.x |
| Personality & Behaviour Modules | vorhandene Erweiterungen vom Typ `behavior` in `extensions/` | IMPLEMENTIERT | 1.0 / 1.x |
| Mobile & Devices | `trinity_connect.py`, Web-Dashboard `backend/dashboard/` (Port 8090, PIN) | IMPLEMENTIERT, Netzzugang aus | 2.x |

## 4. Separate Produktbereiche und Zurückgestelltes (v7.2 §3.3)

| Bereich | Code im Repository | Zustand |
|---|---|---|
| Wallet, Karten, Zahlungen | `wallet.py`, `wallet_panel.py`, `wallet_policy.py`, `card_pay.py`, `crypto_pay.py`, `payments.py`, Panel `wallet` | ZURÜCKGESTELLT. `wallet.enabled: false`, in jeder Navigation verborgen, nicht im Katalog |
| Gmail | Platzhalter im Orchestrator | ZURÜCKGESTELLT |
| Hand-/Eye-Tracking | kein Code | ZURÜCKGESTELLT (Mobile & Devices 2.x) |
| Distributed Local | kein Code | VISION (Ecosystem) |
| Work / Enterprise, Federation, Government | Kontext „Work“ in Personal (ADR 0001) ist kein Enterprise-Produkt | VISION |
| Automatische Emotions- oder Persönlichkeitsdiagnostik | kein Code | nicht vorgesehen |

## 5. Entwicklungswerkzeuge (kein Produktteil)

`tools/beta_scenarios/` (Linie S, Trainingslager, Tagestest, virtuelles
Mikrofon), `tools/make_setup.py` und die Testsuiten. Sie werden nicht
ausgeliefert und nicht als Module verpackt. Neu kommt
`tools/beta_scenarios/marketplace_lab/` dazu (Schritt 6) und
`tools/make_modules.py` (Schritt 8).

## 6. Navigation: v7.2 §7 gegen `navigation-v2.js`

Heute hat `AREAS` acht Bereiche. v7.2 verlangt sieben: Home, Assistant,
Workspace, Knowledge, Agents/Automations, Marketplace und System.

| v7.2 | heute (`AREAS`) | Einträge danach |
|---|---|---|
| Home | Start | `notices`, Inbox |
| Assistant | Assistent | Chat |
| Workspace | Arbeitsbereich + Builder | `goals`, `learning`, Werkbank (Beitrag von Builder & Studio) |
| Knowledge | Wissen | `memory`, `timeline`, `graph`, `sleep` |
| Agents/Automations | Agenten + Automationen | `agents`, `skills`, `traces`, `ops`, `workflows` |
| Marketplace | — (lag unter System) | `extensions` (wird Marketplace-Panel), `discover` |
| System | System | `models`, `connect`, `privacy`, `settings`, `identity`, `languages`, `junior`, `health` |

Folgen für Schritt 10:

- „Agenten“ und „Automationen“ werden ein Bereich. „Builder“ geht in den
  Workspace. „Marketplace“ ist neu und eigenständig.
- „Nicht installierte optionale Module überladen die Navigation nicht“
  (v7.2 §7): Einträge kommen über `ui.navigation.contribute`. Ein
  ausgeschaltetes Modul trägt nichts bei, sein Eintrag fehlt.
- `DEFERRED = ["wallet"]` bleibt.
- Die Befehlspalette liest weiterhin die Bereichsnamen (keine zweite
  Navigation, Produkt-Abgleich 53.5).

## 7. Befunde aus dem Abgleich

1. **Stilles Abschalten:** `EXCLUSIVE_TYPES` in `extensions.py` schaltet ein
   aktives Theme, Verhalten oder Layout still ab, wenn ein zweites aktiviert
   wird. Marketplace §6.4 verbietet das. Fix in Schritt 4.
2. **Kein Fallback-Theme:** Fehlt ein Preset, greift heute Nocturne als
   Standard. v7.2 §7 verlangt ein neutrales Fallback im Core. Fix in Schritt 5.
3. **Theme-Schema zu klein:** `THEME_VARS` hat 8 Variablen, die Presets haben
   12 Flächen- und 8 Textwerte. Fix: Token-Schema v2 (Schritt 5).
4. **Eigenwissen fest verdrahtet:** `capabilities()` ist eine feste Liste und
   weiß nicht, welche Module aktiv sind (v7.2 §4.2). Fix in Schritt 5.
5. **Sicherheitsgrenzen (Release-Blocker nach v7.2 §10):** WS-Token nur bei
   `Origin == "file://"`, Bestätigungen als Client-Flag, Preload reicht das
   rohe IPC-Event weiter, Shell ohne Navigationsschutz, Display mit
   `frame-src *`. Fix in Schritt 3.
6. **Navigation:** acht statt sieben Bereiche, Marketplace fehlt. Fix in
   Schritt 10.
7. **Doppelte Wege:** Die Wake-Word-Profile `hey_jarvis` und `trinity` und die
   Stimmen hängen an einer if-Kette in `tts_service.py`. Fix über
   Provider-Registries in Schritt 11.

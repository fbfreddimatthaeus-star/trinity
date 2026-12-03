# ADR 0009: Überführung bestehender Funktionen in Module

- **Status:** IMPLEMENTIERT (2026-12-03, Schritt 11 — gebündelte Funktionsmodule unter `modules/`, `activation.setting`, `command.register@1` / `event.subscribe@1`, Voice-Provider-Registry in `tts_service.py`).
- **Zieldatei:** v7.2 §2.1, §3.2, §3.4. Marketplace-Plan v1.1 §3.3, §15.10.
- **Entscheidungen:** Nutzer-Entscheidungen vom 2026-11-28. Zuordnung jeder Funktion in `docs/architecture/v7-abgleich.md`.

## Kontext

v7.2 teilt Trinity in Core, vorinstallierte Module und optionale Gruppen. Die Funktionen der optionalen Gruppen laufen heute im Backend-Prozess und hängen an Schaltern in `settings.json`. Sie in den Extension Host (ADR 0007) umzuschreiben, wäre ein großer Umbau ohne Nutzen für den Nutzer und mit hohem Risiko für den Voice Loop. Gleichzeitig darf aus dem Katalog nie Code in den Backend-Prozess kommen (v7.2 §9, Marketplace §3.3).

## Ist-Stand im Code

| Stelle | Heute |
|---|---|
| Gruppen aus `v7-abgleich.md` §3 | Python-Module unter `backend/services/` und `backend/agents/`, eingeschaltet über `*.enabled` in `settings.json` |
| Navigation | `navigation-v2.js` `AREAS` fest verdrahtet |
| Eigenwissen | `user_messages.capabilities()` als feste Liste |
| Stimmen | if-Kette in `tts_service.py` (~701–766) |

## Entscheidung

### 1. Gebündelte Funktionsmodule

- Jede Gruppe aus `v7-abgleich.md` §3 bekommt ein Manifest v2 unter `modules/trinity.<gruppe>/` mit `kind: "functional"` und `source: "bundled"`.
- Es gibt keine dritte Art (`kind`). Der Unterschied zum Katalog-Code-Modul steckt in `source`: `bundled` darf im Backend-Prozess laufen, `catalog` nur im Extension Host.
- Der Code bleibt, wo er ist. Das Manifest enthält kein `entry`. Es beschreibt nur die Beiträge: Navigation, Ansichten, Fähigkeiten, Intents, Voice- und Input-Provider.
- Gebündelte Funktionsmodule kommen nur mit dem signierten Setup oder einem signierten Update. Sie werden nie über den Katalog oder einen Kanal geliefert oder aktualisiert. Ein Katalogpaket mit `source: "bundled"` wird abgelehnt (ADR 0008 Punkt 3).
- Ihr Vertrauen kommt aus `modules/index.json.sig` (ADR 0005 Punkt 9).

### 2. An und Aus

- Der bestehende Schalter in `settings.json` bleibt die Quelle der Wahrheit (Regel 9). Beispiele: `capture.enabled`, `proactive.enabled`, `display.enabled`, `self_dev.enabled`.
- Das Manifest nennt den Schalter in `activation.setting`. Der Module Manager liest ihn und schreibt ihn, wenn der Nutzer im Panel umschaltet. Es gibt keinen zweiten Zustand.
- Ein ausgeschaltetes Modul trägt nichts bei: kein Navigationseintrag, keine Ansicht, keine Fähigkeit im Eigenwissen, kein Intent.
- Der Core startet und antwortet, wenn alle optionalen Module aus sind. Das wird in Schritt 11 als Test belegt.

### 3. Stimmen und Eingaben

- `tts_service.py` bekommt eine Registry für `interaction.voice.provider`. Die Engines bleiben Code im Core: Piper, kokoro, XTTS und pyttsx3.
- Die Stimmen werden Pakete: `trinity.voice.piper-kerstin`, `trinity.voice.kokoro`, `trinity.voice.xtts` (nicht aktiv vorinstalliert). Ein Paket nennt Engine, Sprache, Stimme und Modelldateien.
- pyttsx3 bleibt der Rückfall im Core. Er ist kein Modul und lässt sich nicht abschalten. Damit gilt weiter: gewählte Engine, dann Windows-Stimme, dann still.
- Die Modelldateien der Stimmen bleiben in `.tts_models/` und kommen mit dem Setup (ADR 0008 Punkt 6).
- Wake-Word und Hotkeys werden `interaction.input.provider` mit exklusiven Ressourcen (`wakeword:<phrase>`, `hotkey:<accelerator>`). Die Runtime (`wake_word.py`, `stt_service.py`) bleibt Core.
- Prüfung: Voice Loop mit 5 Zyklen über `tools/beta_scenarios/virtual_mic/` vor und nach dem Umbau.

### 4. Was Core bleibt

Nichts aus dieser Liste wird ein abschaltbares Modul (v7.2 §2.1, §6):
- Sicherheitskern, Policy Engine, Datenschleuse, Kill-Switch, Update und Integrität.
- Identitätskern (`identity.md`) und der Kontext-Aufbau in `memory_service.get_context`.
- Voice Loop, STT- und TTS-Runtime mit pyttsx3-Rückfall.
- Gedächtnis, Backup, Health.
- Profil und Junior-Schutz (v7.2 §5).
- Module Manager, Resolver, Theme- und Personality-Engine mit neutralem Fallback.

### 5. Isolation

- Isolation nach ADR 0007 gilt nur für Katalog-Code-Module. Gebündelte Funktionsmodule laufen weiter im Backend-Prozess.
- Das wird in `docs/security/threat-model.md` als bewusster Übergang genannt: Ein Fehler in einer gebündelten Funktion kann das Backend treffen. Sie ist so vertrauenswürdig wie der Core, weil sie aus derselben Quelle kommt.

## Folgen

- `navigation-v2.js` liest Einträge aus dem Resolver-Plan statt aus festen `AREAS` (Schritt 10).
- `user_messages.capabilities()` liest `capability.register` der aktiven Module (Schritt 5).
- Abgelehnt wurde, bestehende Funktionen in den Extension Host zu verschieben: großer Umbau, Risiko für den Voice Loop, kein Sicherheitsgewinn gegenüber Code aus derselben signierten Quelle.

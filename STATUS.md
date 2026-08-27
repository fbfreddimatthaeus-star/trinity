# TRINITY — Build Status

> Claude Code: Lies diese Datei am Anfang jeder Session. Fasse in 3 Sätzen zusammen was fertig ist, was offen ist, und womit du weitermachst. Dann arbeite ohne weitere Bestätigung.

## Aktueller Stand
**Phase:** Phase 1 — Fundament (fast abgeschlossen)
**Letzter abgeschlossener Schritt:** End-to-End-Test erfolgreich: Win+J → Aufnahme → Whisper-Transkription → Claude-Antwort (mit Obsidian-Kontext) → TTS-Ausgabe (pyttsx3-Fallback) → Session in Obsidian Vault gespeichert → Interaktion in logs/interactions.json geloggt.
**Nächster Schritt:** ElevenLabs-Plan upgraden (aktuell 402 Payment Required) und Whisper-Rauschfilter (VAD-Schwelle) ergänzen, um Halluzinationen bei Stille zu vermeiden. Danach Phase 2 (Orchestrator + Panel) starten.

---

## Phase 1 — Fundament
| Service | Status | Notizen |
|---|---|---|
| venv + .gitignore + git init | ✅ Fertig | Python 3.11.9 venv, git-Repo lokal initialisiert, erster Commit erstellt. |
| Electron Shell + Tray + Win+J | ✅ Fertig | Frameless HUD-Fenster, Tray-Icon (electron/assets), Win+J global-shortcut per Screenshot-Test verifiziert. |
| Python WebSocket Server | ✅ Fertig | `backend/main.py`, läuft auf ws://localhost:8765, Electron verbindet sich automatisch. |
| LLMService | ✅ Fertig | Claude antwortet (claude-sonnet-4-6), Token-Log in logs/tokens.json, Try/Except-Fallback getestet. |
| TTSService + Fallback | ✅ Fertig (mit Hinweis) | pyttsx3-Fallback getestet und funktioniert. ElevenLabs liefert HTTP 402 (Free-Plan erlaubt keine Library-Voice via API) — Upgrade nötig, siehe "Bekannte Probleme". |
| STTService (Whisper) | ✅ Fertig | faster-whisper "small" lokal, Testsatz 1:1 korrekt transkribiert. |
| Wake-Word (openWakeWord) | ✅ Fertig (mit Abweichung) | Kein "Hey Trinity"-Modell vortrainiert verfügbar → Interims-Wakeword "hey_jarvis" (in settings.json hinterlegt). Siehe "Entscheidungen & Abweichungen". |
| Waveform-Animation | ✅ Fertig | Canvas-Waveform, idle (gedämpftes Cyan) / listening (Cyan) / speaking (weiß) — per Screenshot verifiziert. |
| MemoryService + Obsidian Vault | ✅ Fertig | Vault unter C:\jarvis-vault angelegt (identity.md, Fakten/, Sessions/HEUTE.md), get_context() liefert ~150 Tokens (Ziel <1500). |
| SelfOptimizeService | ✅ Fertig | Interaktionen werden in logs/interactions.json geloggt, Nightly-Job 03:30 Uhr via APScheduler registriert (auto_apply bleibt aus). |
| End-to-End Voice Loop Test | ✅ Fertig | Win+J → Aufnahme → Transkription → Claude-Antwort → Sprachausgabe → Obsidian-Session gespeichert. Live per Screenshot + Logs verifiziert. |

## Phase 2 — Orchestrator + Panel
| Service | Status | Notizen |
|---|---|---|
| Orchestrator + Routing | ⬜ Offen | agents/orchestrator.py ist noch Platzhalter. |
| Info-Panel Slide-In | ⬜ Offen | |
| Telegram Bot | ⬜ Offen | Bot-Token vorhanden in settings.json, Chat-ID fehlt noch. |
| Session-Komprimierung | ⬜ Teilweise | Einfache Kürzungs-Kompression in memory_service.py vorhanden; echte LLM-Zusammenfassung fehlt noch. |
| Fakt-Extraktion | ⬜ Offen | add_fakt() Methode existiert, automatische Extraktion fehlt. |

## Phase 3 — Gmail + Briefing
| Service | Status | Notizen |
|---|---|---|
| Gmail OAuth + MCP | ⬜ Offen | |
| E-Mail-Agent | ⬜ Offen | agents/email_agent.py ist noch Platzhalter. |
| Daily Briefing Agent | ⬜ Offen | agents/briefing_agent.py ist noch Platzhalter. |
| Self-Optimize Telegram-Test | ⬜ Offen | |

---

## Entscheidungen & Abweichungen
> Claude Code: Trage hier ein wenn du eine Architektur-Entscheidung triffst die vom Plan abweicht, und warum.

- **Wake-Word:** openWakeWord bietet kein vortrainiertes "Hey Trinity"-Modell. Nutze interimsweise "hey_jarvis" (bereits in config/settings.json als `wake_word.model` hinterlegt). Ein eigenes Modell kann später via `custom_model_path` nachtrainiert und eingehängt werden, ohne Code zu ändern (siehe backend/services/wake_word.py Docstring). Win+J bleibt der zuverlässige Alternativweg.
- **TTS-Audiowiedergabe:** ElevenLabs-Antwort wird als raw PCM (24kHz) angefragt und mit dem stdlib `wave`-Modul in eine temporäre WAV verpackt, dann per `winsound` abgespielt — keine zusätzliche Audio-Library nötig.
- **Obsidian-Anbindung:** MemoryService schreibt direkt als Markdown in den Vault-Ordner (identity.md, Fakten/trinity-fakten.md, Sessions/HEUTE.md) statt über einen separaten obsidian-mcp-Serverprozess — einfacher für den Python-Backend-Kontext, Vault bleibt aber ein normaler Obsidian-Vault-Ordner.
- **Session-Archivierung:** Wenn HEUTE.md von einem Vortag stammt, wird sie automatisch nach `Sessions/<Datum>.md` archiviert und eine neue HEUTE.md begonnen.

## Bekannte Probleme
> Claude Code: Trage hier offene Bugs oder Probleme ein die noch gelöst werden müssen.

- **ElevenLabs HTTP 402:** Der hinterlegte API-Key ist ein Free-Plan-Key; Library-Voices sind über die API nur mit bezahltem Plan nutzbar. TTS läuft aktuell komplett über den pyttsx3-Fallback. Fix: ElevenLabs-Plan upgraden oder eigene (nicht-Library-)Voice klonen.
- **Whisper-Halluzination bei Stille:** Ohne echte Spracheingabe erkennt faster-whisper gelegentlich wiederholte Phrasen wie "Vielen Dank" (bekanntes Whisper-Verhalten bei Rauschen/Stille). Fix in Phase 2 vorschlagen: einfache Energie-/VAD-Schwelle vor der Transkription, damit Stille erst gar nicht an Whisper geht.
- **Electron WebSocket kurz getrennt nach Start:** Beim ersten Connect trennt sich der WebSocket einmal kurz und verbindet sich automatisch neu (vermutlich Chromium Background-Throttling bei verstecktem Fenster). Kein Datenverlust, da Reconnect-Logik in app.js greift — beobachten, ob es in Phase 2 stört.

## API-Keys Status
| Key | Vorhanden | Getestet |
|---|---|---|
| Anthropic API | ✅ | ✅ Funktioniert |
| ElevenLabs API + Voice ID | ✅ | ⚠️ HTTP 402 (Free-Plan-Limit, siehe oben) |
| Porcupine Access Key | ⬜ | — (nicht genutzt, stattdessen openWakeWord) |
| Telegram Bot Token + Chat ID | ⚠️ Nur Token | ⬜ Chat-ID fehlt noch |
| Gmail OAuth credentials.json | ⬜ | ⬜ |
| Obsidian MCP konfiguriert | ✅ (direkter Dateizugriff) | ✅ Vault unter C:\jarvis-vault angelegt und beschrieben |

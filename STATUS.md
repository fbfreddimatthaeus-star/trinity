# TRINITY — Build Status

> Claude Code: Lies diese Datei am Anfang jeder Session. Fasse in 3 Sätzen zusammen was fertig ist, was offen ist, und womit du weitermachst. Dann arbeite ohne weitere Bestätigung.

## Aktueller Stand
**Phase:** Phase 3 abgeschlossen + Lokales LLM (Ollama/DeepSeek-R1) live geschaltet
**Letzter abgeschlossener Schritt:** Ollama installiert, DeepSeek-R1-Distill-Qwen-14B laeuft **100% auf der AMD RX 6800 XT** (verifiziert per `ollama ps`), ModelRouter macht es zum Standard-Modell fuer alle Agenten — Claude wird nur noch bei Fehlern oder Eskalation zugeschaltet. Voller Test-Zyklus bestanden (siehe "Lokales LLM"-Abschnitt unten).
**Nächster Schritt:** Zwei Dinge brauchen dich: (1) `config/credentials.json` aus der Google Cloud Console für Gmail-OAuth, (2) einmal deinem Telegram-Bot schreiben für die Chat-ID. Danach kann ich beide Roundtrips live verifizieren. Optional: Qwen 2.5 14B (Fallback-Modell) laedt noch im Hintergrund (`ollama pull qwen2.5:14b`, ~9GB, wegen sehr variabler Sandbox-Bandbreite langsam).

### Aus früheren Phasen noch offen
- ElevenLabs-Plan upgraden (aktuell 402 Payment Required, TTS läuft über pyttsx3-Fallback)
- Whisper-Rauschfilter (VAD-Schwelle) gegen Halluzinationen bei Stille
- Telegram-Chat-ID (siehe oben)
- Gmail credentials.json (siehe oben)
- Qwen 2.5 14B Fallback-Modell fertig laden lassen (laeuft, siehe oben)

## Lokales LLM (Ollama + DeepSeek-R1-Distill-Qwen-14B)
| Punkt | Status | Notizen |
|---|---|---|
| Ollama installiert | ✅ | Version 0.33.1, offizieller Windows-Installer (silent `/S`). Erster Versuch haengte sich unerklaerlich auf (0 CPU-Zeit ueber 40+ Min) — zweiter Versuch mit `/LOG=` lief in unter einer Minute durch. |
| DeepSeek-R1-Distill-Qwen-14B geladen | ✅ | 9.0 GB, per `ollama pull deepseek-r1:14b`. |
| Qwen 2.5 14B (Fallback) geladen | ⬜ Laeuft noch | Download im Hintergrund, ca. 9GB bei sehr variabler Sandbox-Bandbreite (teils <20 KB/s, teils >1.8 MB/s) — kann noch dauern. deepseek-r1 ist das Hauptmodell und funktioniert bereits vollstaendig, Qwen greift nur als zweite Sicherheitsstufe falls deepseek-r1 mal fehlschlaegt. |
| GPU-Nutzung (ROCm) verifiziert | ✅ **100% GPU** | `ollama ps` zeigt `PROCESSOR: 100% GPU` — kein separates ROCm/HIP-SDK noetig, Ollama bringt die AMD-Unterstuetzung selbst mit. Warme Antwort in ~5.5s (14B-Modell). |
| LocalLLMService (`backend/services/local_llm_service.py`) | ✅ | Ollama-HTTP-Client. Bug gefunden+gefixt: DeepSeek-R1s interner `<think>`-Block verbrauchte bei kleinem `num_predict` das ganze Budget → leere Antwort. Fix: zusaetzliches Token-Budget (`THINKING_HEADROOM=300`) fuer die Denkphase reservieren. `"think": false` wird vom Modell-Template nicht zuverlaessig respektiert, daher nicht als alleinige Loesung genutzt. |
| ModelRouter (`backend/services/model_router.py`) | ✅ | Lokal-zuerst mit `ESCALATE`-Sentinel + automatischem Fallback auf Claude bei Fehlern. Getestet: einfacher Prompt → lokal beantwortet; komplexe Rust-Quicksort-Aufgabe → sauber an Claude eskaliert; Ollama absichtlich gestoppt → sauberer Fallback auf Claude ohne Absturz/Haenger (Regel 4). |
| Verdrahtung (main.py) | ✅ | Alle Agenten/Services (Orchestrator, EmailAgent, BriefingAgent, MemoryService-Kompression/Fakt-Extraktion, SelfOptimizeService) nutzen jetzt den Router statt direkt Claude. Regressionsgetestet: Chat, Fakt-Extraktion, Panel-Routing funktionieren unveraendert, jetzt aber lokal beantwortet — `logs/tokens.json` zeigt nur noch echte Claude-Eskalationen (Kosteneinsparung sichtbar). |
| config/settings.json | ✅ | `local_llm.enabled: true` gesetzt nach erfolgreicher Verifikation. |

### Entscheidung: llm_routing-Block nicht mehr genutzt
Der `llm_routing`-Block in `settings.json` (quick/default → gemini-flash, research/code/decision → claude-sonnet, classify → local) wurde nie implementiert — Gemini ist nicht Teil des CLAUDE.md-Stacks. Er ist jetzt durch die dynamische Eskalation im ModelRouter ersetzt (lokal-zuerst, Claude nur bei Bedarf), was besser zu "Claude nur fuer sehr Schweres" passt als eine starre Task-Typ-Tabelle. Der Block bleibt unveraendert im JSON stehen (keine Breaking-Change-Loeschung), wird aber nirgends mehr gelesen.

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
| Orchestrator + Routing | ✅ Fertig | Keyword-basierte Intent-Klassifikation (chat/email/briefing/remember) — bewusst ohne LLM-Call fürs Routing selbst (Kostenkontrolle). Per WebSocket-Test für alle 4 Intents bestätigt. |
| Info-Panel Slide-In | ✅ Fertig | HUD-Fenster auf 400px Höhe erweitert, Panel fährt per CSS max-height/opacity rein/raus, zeigt Titel + Key/Value-Felder, schließt automatisch nach 12s oder bei neuem "listening"-State. Per Live-Vorschau verifiziert. |
| Telegram Bot | ⚠️ Teilweise | send_message/get_updates/listen() implementiert und getestet (Bot-Token gültig: @Tsbrujdndkejrhbot). Chat-ID noch unbekannt — du musst dem Bot einmal schreiben, dann wird sie automatisch erkannt und gespeichert. |
| Session-Komprimierung | ✅ Fertig | Nach 10 Nachrichten im Verlauf fasst LLMService die ältesten automatisch in eine "## Zusammenfassung" zusammen, die letzten 8 bleiben roh — getestet, funktioniert. |
| Fakt-Extraktion | ✅ Fertig | Nach jedem Chat-Turn prüft ein LLM-Call, ob neue dauerhafte Fakten erwähnt wurden, und speichert sie dedupliziert. Explizite "Merk dir..."-Formulierungen laufen zusätzlich über einen schnellen Regex-Pfad ohne LLM-Call. |

## Phase 3 — Gmail + Briefing
| Service | Status | Notizen |
|---|---|---|
| Gmail OAuth + MCP | ⚠️ Code fertig, wartet auf dich | `backend/services/gmail_service.py`: InstalledAppFlow-OAuth (readonly + compose-Scope, KEIN send-Scope — technisch unmöglich zu senden). Braucht `config/credentials.json` aus Google Cloud Console (OAuth-Client, Typ "Desktop-App"). Danach `python -m backend.services.gmail_service` einmal manuell ausführen und im sich öffnenden Browser den Google-Login bestätigen (das kann/darf ich nicht automatisieren). |
| E-Mail-Agent | ✅ Fertig | Liest bis zu 8 Inbox-Mails, lässt Claude kategorisieren (Wichtig/Antwort nötig/Newsletter/Sonstiges), legt für "Antwort nötig" automatisch Entwürfe an (`gmail.create_draft`, sendet nie). Übersicht erscheint im Panel. Ohne credentials.json meldet der Agent das sauber statt abzustürzen (getestet). |
| Daily Briefing Agent | ✅ Fertig | Kombiniert Obsidian-Kontext + E-Mail-Übersicht (falls Gmail verbunden) zu einem kurzen gesprochenen Briefing. Täglicher APScheduler-Job (Standard 07:00, aus settings.briefing.time) ruft `TrinityCore.run_daily_briefing()` auf, die gleichzeitig über TTS spricht, an Telegram sendet und das Panel befüllt. Job-Registrierung + manueller Trigger getestet. |
| Self-Optimize Telegram-Test | ⚠️ Teilweise | Nightly-Job lässt Claude die letzten Interaktionen analysieren und einen konkreten Verbesserungsvorschlag formulieren (getestet, funktioniert gut — siehe Beispiel unten), Genehmigen/Ablehnen aktualisiert `memory/optimize_queue.json` korrekt (End-to-End im Code getestet). `auto_apply_level1` bleibt immer False — Genehmigung markiert nur für manuelle Umsetzung in einer künftigen Session. Live-Test des echten Telegram-Button-Klicks fehlt noch (braucht Chat-ID). |

---

## Entscheidungen & Abweichungen
> Claude Code: Trage hier ein wenn du eine Architektur-Entscheidung triffst die vom Plan abweicht, und warum.

- **Wake-Word:** openWakeWord bietet kein vortrainiertes "Hey Trinity"-Modell. Nutze interimsweise "hey_jarvis" (bereits in config/settings.json als `wake_word.model` hinterlegt). Ein eigenes Modell kann später via `custom_model_path` nachtrainiert und eingehängt werden, ohne Code zu ändern (siehe backend/services/wake_word.py Docstring). Win+J bleibt der zuverlässige Alternativweg.
- **TTS-Audiowiedergabe:** ElevenLabs-Antwort wird als raw PCM (24kHz) angefragt und mit dem stdlib `wave`-Modul in eine temporäre WAV verpackt, dann per `winsound` abgespielt — keine zusätzliche Audio-Library nötig.
- **Obsidian-Anbindung:** MemoryService schreibt direkt als Markdown in den Vault-Ordner (identity.md, Fakten/trinity-fakten.md, Sessions/HEUTE.md) statt über einen separaten obsidian-mcp-Serverprozess — einfacher für den Python-Backend-Kontext, Vault bleibt aber ein normaler Obsidian-Vault-Ordner.
- **Session-Archivierung:** Wenn HEUTE.md von einem Vortag stammt, wird sie automatisch nach `Sessions/<Datum>.md` archiviert und eine neue HEUTE.md begonnen.
- **Intent-Routing ohne LLM-Call:** Der Orchestrator klassifiziert Intents (chat/email/briefing/remember) per Keyword-Regex statt per Claude-Aufruf — spart Kosten und Latenz fürs reine Routing. Nur die eigentliche Antwort (und die Fakt-Extraktion) geht durch LLMService.
- **EmailAgent/BriefingAgent als Stubs:** Beide sind bereits vom Orchestrator korrekt erreichbar (Phase-2-Anforderung), liefern aber noch keine echten Gmail-/Kalenderdaten — das ist explizit Phase 3. BriefingAgent nutzt aber schon den Obsidian-Kontext für eine sinnvolle Kurzantwort.
- **Telegram als zweiter Eingabekanal:** Nachrichten, die der Bot empfängt, laufen durch denselben Orchestrator wie Sprache/Text — aber ohne lokale TTS-Ausgabe (der Nutzer ist ggf. nicht am Rechner).
- **Gmail-Sicherheit doppelt abgesichert:** GmailService fordert nur `gmail.readonly` + `gmail.compose` an (kein `gmail.send`-Scope) — Senden ist damit technisch unmöglich, nicht nur eine Verhaltensregel. EmailAgent legt ausschließlich Entwürfe an; Versand bleibt manuell in Gmail.
- **optimize_queue.json Schema respektiert:** Die Datei lag schon mit `{"queue": [...], "version": "1.0"}` vor (aus dem ursprünglichen Scaffold) statt einer bloßen Liste — SelfOptimizeService liest/schreibt jetzt über `_load_queue()`/`_save_queue()` in diesem Schema statt es zu überschreiben.
- **Self-Optimize ohne Auto-Apply:** Auch eine "genehmigte" Vorschlag-Aktion ändert nie automatisch Code — sie markiert den Vorschlag nur als `approved` für eine manuelle Umsetzung in einer künftigen Claude-Code-Session (config.self_optimize.auto_apply_level1 bleibt immer False).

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
| Telegram Bot Token + Chat ID | ⚠️ Nur Token | ✅ Token getestet (getMe OK) — ⬜ Chat-ID: schreib deinem Bot einmal in Telegram, dann wird sie automatisch erkannt |
| Gmail OAuth credentials.json | ⬜ Fehlt noch | ⬜ Code fertig, wartet auf credentials.json + deine OAuth-Bestätigung im Browser |
| Obsidian MCP konfiguriert | ✅ (direkter Dateizugriff) | ✅ Vault unter C:\jarvis-vault angelegt und beschrieben |

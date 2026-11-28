# Trinity — Paket für die Rechtsprüfung

> **Stand 2026-11-17. Faktensammlung für eine Anwältin oder einen Anwalt, keine Rechtsberatung und nicht rechtlich geprüft.**
> Betrifft die 1.0-Abnahmekriterien 9 (Junior-Modus), 11 (Schutz und Recht) und 13 (Wallet) aus `TRINITY_Zieldatei.md` Abschnitt 7.1.
> Die Fragen selbst stehen in `DATENSCHUTZ.md` (Abschnitt „Offene Fragen für die rechtliche Prüfung“, Nr. 1–23), die Lizenzen in `THIRD_PARTY_NOTICES.md`. Dieses Paket ordnet sie den Kriterien zu, nennt die betroffenen Dateien und beschreibt, welche Daten den PC verlassen.

## Was gehört zum Paket

| Datei | Inhalt |
|---|---|
| `docs/legal/README.md` | dieses Dokument: Überblick, Fragen je Kriterium, Datenflüsse, Lizenzlage |
| `DATENSCHUTZ.md` | Datenschutz-Hinweise für Nutzer (Entwurf) und die 23 offenen Fragen |
| `THIRD_PARTY_NOTICES.md` | alle Modelle, Stimmen, Bibliotheken und Python-Pakete mit Lizenz |
| `LICENSE` | Apache License 2.0 (siehe „Lizenz von Trinity“ unten: nicht bestätigt) |
| `TRINITY_Zieldatei.md` | Produktziel; 4.6 Wallet, 7.1 Abnahmekriterien, 8.4 Alter und Junior-Modus |

## Was Trinity ist (für Prüfende)

- Ein persönlicher Sprach- und Text-Assistent für Windows. Die Oberfläche ist eine Electron-App, die Logik ein Python-Programm auf demselben PC. Beide sprechen nur über `localhost` miteinander.
- Die Antworten kommen im Standard von Sprachmodellen auf dem PC selbst (Ollama). Der Hersteller betreibt keinen Server, es gibt kein Konto und keine Telemetrie. (Das optionale Paket chromadb, nur Rückfall für das Code-Wissen, hätte im Standard anonyme Nutzungsstatistiken gesendet; seit 17.11. startet Trinity es mit `anonymized_telemetry=False`.)
- Cloud-Anbieter sind nur nutzbar, wenn der Nutzer einen eigenen Schlüssel einträgt. Jeder Aufruf an ein externes Modell läuft dann durch die Datenschleuse (`backend/services/data_gate.py`, siehe „Datenflüsse“).
- Trinity hört über das Mikrofon dauerhaft auf ein Weck-Wort, merkt sich Fakten aus Gesprächen in einem Ordner mit Textdateien (Obsidian-Vault) und kann nach Freigabe Programme öffnen, Maus und Tastatur bedienen, im Web recherchieren und seinen eigenen Code ändern.
- Vertrieb: ein Windows-Setup (Inno Setup, gebaut mit `tools/make_setup.py`). Updates sind mit einem eigenen Schlüssel signiert. Ein Code-Signing-Zertifikat gibt es nicht. Eine Veröffentlichung über GitHub Releases ist vorbereitet.
- Ob Trinity verkauft wird, ist nicht entschieden.

## Fragen je Kriterium

Die Nummern beziehen sich auf `DATENSCHUTZ.md`. Mit „A“ markierte Fragen sind neu in diesem Paket.

### Kriterium 9 — Junior-Modus (Nutzer unter 18)

Stand: Prototyp, gebaut am 12.11. Weder rechtlich noch fachlich (Jugendschutz, Psychologie) geprüft.

- Fragen 7, 8, 23 (Selbstauskunft zum Alter, elterliche Einwilligung unter 16, Inhaltsgrenzen, Hilfsangebote, Nutzungsübersicht für Eltern).
- **A1.** Trinity informiert die Eltern bei Anzeichen von Selbstverletzung bewusst nicht und nennt stattdessen Hilfsangebote. Ist das zulässig, und gibt es Fälle, in denen ein Hinweis an die Eltern geboten wäre?
- **A2.** Die Eltern-PIN wird nur als Prüfwert gespeichert (PBKDF2). Wer `config\settings.json` von Hand ändert, kann den Junior-Modus abschalten. Genügt das als technische Schutzmaßnahme für ein verkauftes Produkt?

Betroffene Dateien: `backend/services/junior.py` (Regeln, Altersgruppen, PIN-Prüfung, Nutzungsübersicht), `electron/renderer/setup.html` und `electron/setup-logic.js` (Altersabfrage im Setup), `electron/renderer/panel-junior.js` (Eltern-Ansicht).

### Kriterium 11 — Schutz und Recht

Stand: Prototyp. `DATENSCHUTZ.md` und `THIRD_PARTY_NOTICES.md` sind Entwürfe. Das Setup weist darauf hin, dass das Alter eine Selbstauskunft ist.

- Datenschutz: Fragen 1–6 (Rollen nach DSGVO, Drittlandübermittlung, Aufbewahrung, automatisch gemerkte Fakten, Mikrofon).
- Lizenzen: Fragen 10–13.
- Weiteres: Fragen 9, 14, 15 (Bilder ohne Sicherheitsfilter, KI-Verordnung, Haftung für Handlungen am PC).
- **A3. Lizenz von Trinity.** Drei Angaben widersprechen sich (Details unten). Welche gilt, und was folgt daraus, falls das Repository mit der Apache-Lizenz öffentlich war?
- **A4. Kostenlose Stufen der Cloud-Anbieter.** Trinity nutzt bei OpenRouter nur kostenlose Modelle (`:free`) und bei Gemini die kostenlose Stufe. Nach den Bedingungen solcher Stufen können Anbieter Eingaben zur Verbesserung ihrer Modelle verwenden; das ist für jeden Anbieter zu prüfen. Muss Trinity darauf vor dem Eintragen des Schlüssels hinweisen?
- **A5. Web-Recherche und Lern-Modus.** Trinity liest öffentliche Webseiten (Suche über DuckDuckGo, Wikipedia, arXiv, Stack Exchange, beliebige Seiten über einen gesteuerten Browser) und fasst sie zusammen; der Lern-Modus ist im Standard an. Sind Text-und-Data-Mining-Schranken (§ 44b UrhG) und die Nutzungsbedingungen der Seiten (Automatisierung) eingehalten?
- **A6. Telegram.** Benachrichtigungen und Rückfragen gehen, wenn der Nutzer einen Bot einrichtet, über die Server von Telegram. Telegram ist kein Sprachmodell; diese Texte laufen deshalb nicht durch die Datenschleuse. Welche Hinweise braucht es dafür?
- **A7. Mitgelieferte Programme unter LGPL.** Das Setup enthält den Browser von Playwright mit einem ffmpeg-Build unter LGPL-2.1. Was muss beiliegen (Lizenztext, Quellcode-Angebot)? Siehe `THIRD_PARTY_NOTICES.md`, Auffälligkeiten Punkt 4.

Betroffene Dateien: `DATENSCHUTZ.md`, `THIRD_PARTY_NOTICES.md`, `LICENSE`, `backend/services/data_gate.py`, `backend/services/memory_service.py` (Gedächtnis), `backend/services/logger.py` (Protokolle), `backend/services/wake_word.py` und `backend/services/stt_service.py` (Mikrofon), `backend/services/windows_agent.py` (Handlungen am PC), `electron/renderer/setup.html` (Hinweise im Setup).

### Kriterium 13 — Wallet und Zahlungen

Stand: gebaut am 10.11., im Standard aus (`wallet.enabled: false`), nur ab 18. Zahlungen nur mit Budget eines Ziels oder Einzel-Freigabe (Zieldatei 4.6).

- Fragen 16–22 (MiCA und ZAG, Haftung bei Fehlzahlung, Steuer, Verbraucherschutz, Kartendaten und PSD2/SCA, Vertragsschluss durch einen Software-Agenten, Öffentlichkeit der Blockchain).
- **A8.** Für die Umrechnung von USDC in Euro liest Trinity den Referenzkurs der EZB. Genügt das für Belege, falls Frage 18 eine Belegpflicht ergibt?

Betroffene Dateien: `backend/services/wallet.py` (Wallet, Netz Base, Kurse), `backend/services/wallet_policy.py` (Entscheidung „zahlen, fragen oder ablehnen“), `backend/services/crypto_pay.py`, `backend/services/card_pay.py` (Stufe Karte), `backend/services/payments.py`, `backend/services/wallet_panel.py`, `backend/services/keystore.py` (Schlüsselspeicher), `electron/renderer/panel-wallet.js`.

## Datenflüsse: was den PC verlässt

Im Standard nach der Installation sind alle Cloud-Anbieter aus (kein Schlüssel eingetragen), ebenso Telegram, Web-Recherche, Wallet, Bilder erzeugen und Junior-Modus. An sind der Lern-Modus und die Bild-Analyse; die Bild-Analyse läuft lokal und nutzt die Cloud nur mit eingetragenem Gemini-Schlüssel.

### Externe Sprachmodelle (immer durch die Datenschleuse)

Die Schleuse (`backend/services/data_gate.py`) arbeitet je Anfrage in dieser Reihenfolge:

1. **Erlaubnisliste nach Aufgabe.** Code und Recherche dürfen hinaus. Gespräche nur zu `data_gate.conversation_providers` (Standard: Groq). Ganze Repositories, angehängte Dateien und Bilder nur zu Gemini. Alles andere wird blockiert und lokal beantwortet.
2. **Feste Ersetzungen.** Schlüssel und Tokens (Muster und die echten Werte aus `settings.json`) werden zu `[SCHLÜSSEL]`. Zeilen aus dem Gedächtnis-Ordner werden zu `[aus dem Gedächtnis entfernt]`.
3. **Recherche gekürzt.** Nur die letzte Frage geht hinaus; ein lokales Modell kürzt sie, danach laufen die festen Ersetzungen erneut.
4. **Pseudonymisierung.** Namen, Benutzerpfade und E-Mail-Adressen werden zu Platzhaltern; die Antwort wird lokal zurückübersetzt.
5. **Größengrenze und Protokoll.** Jede Anfrage wird mit Anbieter, Aufgabe, Ersetzungen und einer kurzen Vorschau des bereinigten Textes protokolliert, nie mit dem Original.

Gespräche bekommen einen festen, unpersönlichen System-Prompt ohne Gedächtnis-Inhalte, außer der Nutzer schaltet `data_gate.conversation_memory` ein. `data_gate.enabled: false` schaltet die Schleuse ab (Architektur-Regel 9); dann geht alles unverändert hinaus.

| Anbieter (Sitz) | Wofür | Was hinausgeht | Standard |
|---|---|---|---|
| Groq (USA) | kurze Alltags- und Wissensfragen, Formulieren kurzer Statusmeldungen | Gesprächstext ohne Gedächtnis, bereinigt und pseudonymisiert | aus (kein Schlüssel) |
| OpenRouter (USA), nur kostenlose Modelle | Selbstentwicklung (Code), Recherche, Extraktion | nur die letzte Nachricht, bereinigt und pseudonymisiert | aus (kein Schlüssel) |
| Google Gemini (USA) | ganze Repositories, große angehängte Dateien, Bilder, Lern-Modus | Repository-Inhalt bzw. Datei bzw. Bild, bereinigt | aus (kein Schlüssel) |
| Anthropic, OpenAI, Mistral, Cohere, Together AI, Perplexity | optionale weitere Anbieter | wie oben je Aufgabe | aus; Anthropic ist bewusst nur ein Platzhalter |

### Andere Dienste (keine Sprachmodelle, nicht durch die Datenschleuse)

| Dienst | Wofür | Was hinausgeht | Standard | Datei |
|---|---|---|---|---|
| Telegram (`api.telegram.org`) | Benachrichtigungen, Rückfragen, Befehle des Nutzers | Text der Meldungen | aus (kein Token) | `backend/services/telegram_service.py` |
| DuckDuckGo, Wikipedia, arXiv, Stack Exchange, Webseiten | Web-Recherche, Lern-Modus | Suchbegriffe, Seitenabrufe (IP-Adresse) | Recherche aus, Lernen an | `backend/services/web_search_service.py`, `backend/agents/web_research_agent.py`, `backend/agents/learn_agent.py` |
| Open-Meteo | Wetter | Ortsname bzw. Koordinaten | bei Wetterfrage | `backend/services/weather_service.py` |
| Wikimedia (`upload.wikimedia.org`, `thumb.wikimedia.org`) | Bilder aus Wikipedia im Workspace (Karten und Sketchfab seit 28.11. entfernt) | Suchbegriff, IP-Adresse | nur bei Projektion | `backend/services/web_search_service.py` |
| Base-Netz (`mainnet.base.org`), Basescan, EZB | Wallet: Kontostand, Zahlungen, Kurs | Wallet-Adresse, signierte Zahlungen (öffentlich und dauerhaft) | aus | `backend/services/wallet.py` |
| Ollama, Hugging Face, GitHub | Downloads von Modellen, Stimmen, Git | Download-Anfragen | auf Knopfdruck bzw. beim ersten Start | `THIRD_PARTY_NOTICES.md` |
| Update-Adresse (`update.url`) | Prüfen und Laden von Updates | Abruf von `latest.json` | leer, also aus | `backend/services/updater.py` |

Lokal und nur auf Wunsch über das Netz erreichbar: das Web-Dashboard (Port 8090) und Trinity Connect (Port 8766) hören im Standard nur auf `127.0.0.1`. Über Tailscale kann der Nutzer sie von eigenen Geräten erreichen.

## Lizenzlage

### Lizenz von Trinity selbst (Frage 10, A3)

| Stelle | Angabe |
|---|---|
| `LICENSE` | Apache License 2.0. Die Datei stammt aus dem ersten Commit des GitHub-Repositorys vom 22.09.2026 und liegt seitdem in `main`. |
| `THIRD_PARTY_NOTICES.md` | „noch nicht festgelegt … alle Rechte vorbehalten“ |
| `electron/package.json` | `"license": "UNLICENSED"` |
| Entscheidung des Nutzers am 17.11. | noch offen |

### Teile, die eine kommerzielle Nutzung nicht oder nur eingeschränkt erlauben

| Teil | Lizenz | Wo es vorkommt | Stand |
|---|---|---|---|
| openWakeWord-Modelle (`hey_jarvis` u. a.) | CC BY-NC-SA 4.0 | nur `wake_word.engine: openwakeword`, Paket wird nicht mehr installiert | Standard ist der eigene Erkenner „Trinity“ (faster-whisper `small`, MIT) |
| XTTS v2 (Coqui) | Coqui Public Model License 1.0, nur nicht kommerziell (auch die erzeugten Aufnahmen) | optional, `tts.engine: "xtts"`; die Setup-Datei installiert es nicht, wählbar erst nach `install.bat /full`; Einrichtungsassistent, Panel und `install.bat` nennen die Lizenz (seit 17.11.) | Standard ist Piper (Stimmen CC0) |
| `qwen2.5:3b` | Qwen Research License, nur nicht kommerziell | Empfehlung des Setups für PCs ohne passende Grafikkarte (`backend/services/hardware.py`) | Standard bei passender Grafikkarte: `qwen2.5:7b` (Apache-2.0). Zuschaltbare Alternative seit 17.11.: `hardware.small_model: "qwen3:4b-instruct-2507-q4_K_M"` (Apache-2.0, die Instruct-Variante; `qwen3:4b` ist bei Ollama die Thinking-Variante); umgestellt wird erst nach der Lizenz-Entscheidung |
| sd-turbo (Stability AI) | Stability AI Community License: kommerziell nur unter 1 Mio. US-$ Jahresumsatz und mit Registrierung | optional, Bilder erzeugen | aus |
| Llama 3.1 8B, LLaVA 13B | Llama Community License: Namensnennung, Nutzungsrichtlinie, Grenze 700 Mio. Nutzer | Rückfall-Modell, ältere Bild-Analyse | Llama 3.1 ist Standard-Rückfall |
| espeak-ng, phonemizer, PyMsgBox, MouseInfo | GPL-3.0 | im Setup (espeak-ng fest in sherpa-onnx 1.x für die Piper-Stimmen; die anderen über `kokoro-onnx` und `pyautogui`) | siehe Frage 12 |

Python-Pakete: `THIRD_PARTY_NOTICES.md` führt alle 222 Pakete der Entwickler-Umgebung auf (Abgleich der Paketnamen am 17.11.). npm: Electron 44 ist die einzige Abhängigkeit (`electron/package.json`); die Bibliotheken des Displays liegen unverändert mit Lizenztext in `electron/renderer/vendor/`.

### Stimmaufnahme in der Git-Historie (Frage 13)

`electron/assets/voices/reference.wav` und eine längere Fassung lagen vom 19.09. bis 09.11. im Repository und bleiben in der Git-Historie. Wessen Stimme das ist, ob eine Einwilligung vorliegt und ob das Repository öffentlich war, kann nur der Nutzer klären. Ein Entfernen aus der Historie hieße, die Historie umzuschreiben, und geschieht nur auf ausdrückliche Anweisung.

## Was nach der Prüfung zu tun ist

- Die Antworten fließen in `DATENSCHUTZ.md`, `THIRD_PARTY_NOTICES.md` und die Hinweise im Setup ein.
- Erst danach können die Kriterien 9, 11 und 13 in `STATUS.md` von PROTOTYP auf IMPLEMENTIERT wechseln.
- Je nach Ergebnis werden nicht kommerzielle Teile entfernt oder ersetzt. Bis zur Lizenz-Entscheidung gibt es nur zuschaltbaren Ersatz; die Standards bleiben.

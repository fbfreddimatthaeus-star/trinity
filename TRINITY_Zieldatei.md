# TRINITY — Zieldatei: Autonome Selbstentwicklung
> Für Claude Code — Arbeite diese Datei von oben nach unten durch.

---

## Was diese Datei ist

Diese Datei definiert den einzigen Zielpunkt der zählt: den Moment ab dem Trinity sich selbst weiterentwickeln kann — eigenständig Code schreibt, testet, und zur Genehmigung vorlegt.

Alles in dieser Datei dient diesem einen Ziel. Was danach kommt — Hardware, Mobile, AR, Builder-Interaktivität, Persönlichkeitsanpassung — entwickelt Trinity selbst. Diese Datei endet wo Trinity anfängt.

---

## Der Endpunkt — Definition

Trinity hat die autonome Selbstentwicklung erreicht wenn alle folgenden Bedingungen gleichzeitig erfüllt sind:

- Trinity identifiziert selbst einen Verbesserungsbedarf in ihrem eigenen Code oder Verhalten
- Trinity schreibt den geänderten Code eigenständig
- Trinity führt automatisierte Tests durch und dokumentiert die Ergebnisse
- Trinity präsentiert dem Nutzer einen Test-Beweis — nicht den Code, sondern das Ergebnis
- Der Nutzer genehmigt oder lehnt ab — Trinity deployt nur nach explizitem Okay
- Dieser Zyklus läuft stabil und wiederholbar — nicht einmalig

---

## Unveränderliche Architektur-Regeln

Diese Regeln gelten für jede einzelne Zeile Code die bis zum Zielzeitpunkt geschrieben wird. Keine Ausnahmen.

**① Kein Hardware-Code**
Explizit ausgeschlossen bis Trinity die Selbstentwicklung erreicht hat. Kein Trinity Device, kein Mobile Rig, kein Portable, keine AR. Hardware entwickelt Trinity selbst wenn sie so weit ist.

**② Kein Feature das Trinity selbst entwickeln kann**
Alles was über den definierten Funktionsumfang hinausgeht wird zurückgestellt. Wenn unklar ist ob etwas dazugehört: zurückstellen.

**③ Voice Loop ist nicht Pflicht — Chat ist Pflicht**
Trinity muss als Chat vollständig nutzbar sein. Der Voice Loop kann zurückgestellt werden. Wenn Voice implementiert wird: stabiler Loop zuerst, dann Features.

**④ Genehmigung ist heilig**
Trinity führt keine Änderung an sich selbst durch ohne explizites Okay. Der Nutzer genehmigt immer das Ergebnis — nicht den Code.

**⑤ Jeder externe API-Call hat einen Fallback**
Kein Absturz durch API-Ausfall. Try/Except mit definiertem Fallback für jeden externen Aufruf.

**⑥ STATUS.md wird nach jedem abgeschlossenen Schritt aktualisiert**
Nicht am Ende — nach jedem Schritt. Damit jede neue Claude Code Session sofort weiß wo sie ist.

---

## Technischer Stack — fest, nicht verhandelbar

| Bereich | Technologie | Hinweis |
|---|---|---|
| Frontend | Electron (Windows) | Iron Man HUD — #050a0e, #00d4ff, Rajdhani/Orbitron |
| Backend | Python 3.11+, venv, WebSocket | localhost:8765 — nie ändern |
| KI-Routing | Claude Sonnet (Anthropic API) | Nur über LLMService — kein direkter API-Call |
| Lokale Modelle | Qwen 2.5 14B, DeepSeek-R1 via Ollama | AMD RX 6800 XT / ROCm |
| Coding-Modell | qwen2.5-coder:14b | Für Code-Generierung und Selbstentwicklung |
| Voice Input | faster-whisper + Silero-VAD | Zurückgestellt bis Chat stabil |
| Wake Word | openwakeword — "Hey Trinity" | Zurückgestellt bis Voice aktiv |
| Voice Output | XTTS v2 (Coqui) | Zurückgestellt bis Chat stabil |
| Memory | Obsidian Vault via obsidian-mcp | C:\Users\Frederik\trinity-vault\ |
| Benachrichtigungen | Telegram Bot API | Genehmigungsflow für Selbstentwicklung |
| Scheduler | — (entfernt) | Self-Optimize/Selbstentwicklung läuft ausschließlich auf Befehl (Nutzer-Anweisung 2026-09-08, kein automatischer 03:30-Job mehr) |
| Windows-Automation | pygetwindow + Playwright | Für Agent-Aktionen |

---

## Pflicht-Features bis zur Selbstentwicklung

**Legende:**
- `KERN` — muss laufen bevor irgendwas anderes gebaut wird
- `GATE` — muss laufen bevor Selbstentwicklung aktiviert wird
- `SUPPORT` — wird gebraucht, Reihenfolge flexibel

---

### Block 1 — Fundament

| Feature | Level | Beweis dass es funktioniert |
|---|---|---|
| Electron Shell + Tray-Icon | KERN | Electron startet, Tray-Icon sichtbar, Fenster öffnet/schließt |
| Python WebSocket Server | KERN | Verbindung zwischen Electron und Backend stabil, kein Drop |
| Chat-Interface (Text) | KERN | Nachricht senden → Antwort empfangen → dargestellt. Vollständig nutzbar ohne Voice |
| LLMService (Claude Sonnet) | KERN | Claude antwortet, Token-Log in logs/tokens.json, Fallback auf lokales Modell |
| Schnelle Text-Antworten | KERN | Erste kurze Antwort in <2s, dann erweiterte Antwort nachgeliefert |
| API-Keys aus settings.json | KERN | Keine hardgecodeten Keys — niemals |
| Log-Rotation | KERN | RotatingFileHandler 5MB × 7 Backups aktiv |

---

### Block 2 — Memory

| Feature | Level | Beweis dass es funktioniert |
|---|---|---|
| Obsidian Vault verbunden | KERN | obsidian-mcp läuft, Ordnerstruktur angelegt, Trinity liest und schreibt |
| Kontext-Aufbau <1500 Tokens | KERN | identity.md + Fakten + Session komprimiert + letzte 8 Msgs — konstant |
| Session-Komprimierung | KERN | Nach 10 Msgs automatisch komprimiert in /Sessions/HEUTE.md |
| Fakt-Extraktion | KERN | Neue Fakten landen automatisch in /Fakten/trinity-fakten.md |
| Kontext-Relevanz (Trinity entscheidet) | GATE | Trinity erkennt selbst was wichtig ist und was vergessen werden kann |

---

### Block 3 — Orchestrator & Agenten

| Feature | Level | Beweis dass es funktioniert |
|---|---|---|
| Orchestrator + Agent-Routing | KERN | Anfrage wird korrekt an den richtigen Agenten weitergeleitet |
| Allgemeiner Coding-Agent | KERN | Trinity kann Code schreiben, erklären, debuggen — auf Anfrage |
| Self-Optimize Logging | KERN | Jede Interaktion landet in logs/interactions.json |
| Selbstentwicklung auf Befehl | KERN | Chat-/Sprach-Intent `self_dev` bzw. WS `type:'trigger_self_dev'` löst den Zyklus aus — kein automatischer 03:30-Job mehr (Nutzer-Anweisung 2026-09-08) |
| Telegram Bot | SUPPORT | Sendet und empfängt — Genehmigungsflow vorbereitet |

---

### Block 4 — 3D Builder Visualisierung

> Nur Visualisierung — kein interaktives Editieren. Das kommt nach der Selbstentwicklung.

| Feature | Level | Beweis dass es funktioniert |
|---|---|---|
| Three.js Builder Panel | GATE | Panel öffnet sich, 3D-Szene rendert ohne Fehler |
| Agenten-Netzwerk visualisiert | GATE | Alle aktiven Agenten als Nodes sichtbar mit Verbindungen |
| Datenflows sichtbar | GATE | Live-Datenfluss zwischen Agenten wird animiert dargestellt |
| Memory-Graph sichtbar | GATE | Obsidian-Struktur als Graph — Fakten, Sessions, Verbindungen |
| Builder aus Chat aufrufbar | GATE | Sprachbefehl oder Tastenkürzel öffnet Builder-Panel |

---

### Block 5 — Selbstentwicklung (der Endpunkt)

> Wenn alle Einträge hier laufen — ist Trinity bereit.

| Feature | Level | Beweis dass es funktioniert |
|---|---|---|
| SelfOptimizeService vollständig | GATE | Analysiert logs/interactions.json, generiert Verbesserungsvorschläge |
| Code-Generierung (qwen2.5-coder) | GATE | Trinity schreibt Code über lokales Coding-Modell, nicht über Claude API |
| Automatisierte Tests | GATE | Trinity führt Tests durch, Ergebnisse in logs/self_tests.json |
| Test-Beweis-Präsentation | GATE | Trinity zeigt Ergebnis-Beweis via Telegram + Chat — kein Code, nur Resultat |
| Telegram Genehmigungsflow | GATE | [Genehmigen] / [Ablehnen] Buttons — Trinity wartet, deployt nicht selbst |
| Stabiler Genehmigungszyklus | GATE | Mindestens 3 vollständige Zyklen fehlerfrei: Vorschlag → Beweis → Okay → Deploy |
| Rollback bei Ablehnung | GATE | Bei [Ablehnen]: automatischer Rollback auf vorherigen Stand, kein manueller Eingriff |

---

## Das Qualitäts-Gate — wann ist Trinity bereit?

Trinity gilt als bereit zur autonomen Selbstentwicklung wenn alle folgenden Bedingungen gleichzeitig erfüllt sind:

**① Alle KERN-Features laufen stabil**
- Kein unbehandelter Fehler in den letzten 48 Stunden
- Chat vollständig nutzbar — Frage stellen, Antwort bekommen, Kontext erhalten
- Memory liest und schreibt zuverlässig — kein verlorener Kontext

**② Alle GATE-Features laufen stabil**
- Builder zeigt Agenten-Netzwerk und Datenflows korrekt
- SelfOptimizeService generiert sinnvolle Vorschläge aus echten Logs
- Genehmigungszyklus läuft 3× fehlerfrei durch

**③ Kein offener Bug in bekannten Problembereichen**
- STATUS.md "Bekannte Probleme" ist leer oder enthält nur kosmetische Issues

**④ Persönliches Okay des Nutzers**
- Unabhängig von technischen Checks — der Nutzer entscheidet wann Trinity bereit ist
- Trinity fragt aktiv nach: "Soll ich die autonome Selbstentwicklung aktivieren?"

---

## Was nach diesem Punkt kommt — nicht jetzt bauen

Diese Features existieren als Konzepte. Trinity entwickelt sie selbst wenn sie bereit ist. Kein Claude Code Auftrag bis zum Gate.

- Voice Loop (faster-whisper + XTTS v2 + openwakeword)
- Persönlichkeits- und Verhaltensanpassung durch Selbstentwicklung
- 3D Builder Interaktivität (Flows editieren, Agenten konfigurieren)
- Emotional State Detection
- Kollektivität (Multi-Instanz, aggregierte Erkenntnisse)
- Touchscreen-Schreibtisch Integration
- Trinity Device / Mobile Rig / Hardware (explizit ausgeschlossen bis Gate)
- Karriere & Lernprogramm, Oxford-Methode, Fitness-Coach
- Sprech-, Schreib- & Handschriftstil-Lernen
- Alle weiteren Konzepte aus TRINITY_Capabilities.docx

---

## Arbeitsanweisungen für Claude Code

**Session-Start — immer**
- Lies CLAUDE.md + STATUS.md
- Fasse in 3 Sätzen zusammen: was fertig ist, was offen ist, womit du weitermachst
- Dann arbeite ohne weitere Bestätigung

**Während der Arbeit**
- Arbeite einen Block vollständig durch — frage nicht ob du weitermachen sollst
- Teste jeden Service bevor du zum nächsten gehst
- Wenn etwas nicht funktioniert: fix es, berichte danach kurz
- Nach jedem abgeschlossenen Service: STATUS.md updaten
- Weiche nie vom Stack ab ohne explizite Anweisung

**Bei Unklarheit**
- Wenn unklar ob ein Feature zum Zielzustand gehört: zurückstellen
- Wenn unklar ob ein Architekturentscheid richtig ist: in STATUS.md dokumentieren und Nutzer fragen
- Nie raten bei sicherheitsrelevanten Entscheidungen

**Definition of Done pro Feature**
- Läuft ohne Fehler
- Hat einen automatisierten Test oder einen manuell verifizierbaren Beweis
- Ist in STATUS.md als abgeschlossen markiert
- Folgt allen Architektur-Regeln dieser Datei

---

*TRINITY — Zieldatei v1.0 · Erstellt August 2026 · Gilt bis zur autonomen Selbstentwicklung*

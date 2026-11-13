# TRINITY — Zieldatei (v5.4, zusammengeführt)

> Verbindliche Produkt- und Architektur-Zieldatei für Trinity. Claude Code und Trinity lesen diese Datei vor jeder relevanten Entwicklungsentscheidung. Die Reihenfolge der Abschnitte bestimmt die Priorität: Sicherheits- und Architekturregeln gehen Produktwünschen und Langzeitideen vor.
>
> **Diese Datei ersetzt TRINITY_Zieldatei v4.0 vollständig, sobald der Nutzer sie ausdrücklich committet.** Bis dahin gilt die bisher verbindliche Version. Reihenfolge des Wechsels: siehe Abschnitt 14.
>
> **Zusammenführung:** Diese Fassung enthält zusätzlich zum Haupttext die drei bisher separaten Begleitdokumente als Anhänge: Anhang A (Modell-Routing), Anhang B (Linie S, Phase 1-Auftrag) und Anhang C (Ergänzung für CLAUDE.md). Alle Verweise im Haupttext auf `docs/architecture/MODELL_ROUTING.md`, `docs/tasks/LINIE_S_PHASE_1.md` und `CLAUDE_ergaenzung.md` meinen jetzt den jeweiligen Anhang in dieser Datei. Anhang C bleibt dennoch inhaltlich das, was separat in `CLAUDE.md` eingespielt werden soll — siehe Anhang C selbst.

**Historische Änderungen gegenüber v5.1:**

- Standard-Betriebsmodell festgelegt: Lokal. Ein Wechsel erfolgt nur durch aktive Nutzerentscheidung.
- Freigaben je Aufgabentyp (Entscheidung vom 2026-10-22) sind zurück in der Datenschleuse (4.5), die Ziel-Architektur liegt in Anhang A.
- Key-Speicher getrennt nach installierter Instanz (Windows-Speicher) und Portable (verschlüsselter Speicher mit Passphrase), dazu Migration aus der bestehenden `settings.json` (4.4, Kriterien 3 und 10).
- Regel ② klärt: Der Entwicklermodus gilt für Trinity, der Entwicklungsauftrag für Claude Code.
- Junior-Modus: Eltern-Information bei Selbstverletzung als offene Nutzerentscheidung markiert (8.4).
- „Vollständige Selbst-Anpassung" war in v5.1 entfallen und ist wieder in 11.3.
- Formatierung: zusammengelaufene Listen wiederhergestellt.
- Die bisher separaten Begleitdokumente sind jetzt als Anhänge A, B, C Teil dieser Datei.

---

## 1. Produktziel und Geltungsbereich

Trinity ist ein modularer, nutzerkontrollierter KI-Assistent. Er verbindet Chat, optionale Spracheingabe und -ausgabe, Gedächtnis, spezialisierte Agenten, lokale und externe Modelle sowie kontrollierte Automatisierung.

Trinity ist ein Framework und kein fest an einen Modellanbieter gebundenes Produkt. Der Nutzer entscheidet selbst, welche Modelle und Anbieter eingesetzt werden und welche Daten das eigene Gerät verlassen dürfen.

**Ziel der nächsten großen Entwicklungsstufe ist Standardversion 1.0:** ein stabiles, installierbares und konfigurierbares Windows-Produkt mit Erweiterungssystem, sicherem Modellzugriff, vollständiger Datenschleuse, Selbstentwicklung über Erweiterungen und nachvollziehbarem Update-Prozess.

### 1.1 Betriebsmodelle

**Standard ist Lokal.** Ein Wechsel erfolgt nur durch aktive Nutzerentscheidung bei der Einrichtung oder später in den Einstellungen, nie durch Trinity selbst.

| Betriebsmodell | Verhalten |
|---|---|
| **Lokal** (Standard) | Verarbeitung und Modelle laufen lokal. Es werden keine Inhalte an externe Modellanbieter übertragen. |
| **Gemischt** | Lokale Verarbeitung ist mit ausgewählten Cloud-Modellen kombinierbar. Der Nutzer legt fest, welche Aufgaben und Daten dafür freigegeben sind. |
| **Cloudbasiert** | Der Nutzer kann kompatible externe Modelle als primäre Verarbeitung einsetzen. Auch dann gelten Datenschleuse, Berechtigungen und Transparenzregeln. |

Ein Anbieter-Ausfall darf nicht unbemerkt dazu führen, dass vertrauliche Daten an einen anderen Anbieter gesendet werden. Ein Fallback darf nur auf ein vom Nutzer freigegebenes Ziel erfolgen.

---

## 2. Unveränderliche Architektur- und Sicherheitsregeln

### ① Keine eigene Hardwareentwicklung vor 1.0

Bis Standardversion 1.0 entwickelt Trinity keine eigenen Geräte, Mobile-Rigs, AR-Hardware oder Treiber.

**Erlaubt und Teil von 1.0:** vorhandene Hardware erkennen (z. B. GPU und RAM), deren Eignung einschätzen und passende lokale Modelle bzw. eine API-Konfiguration empfehlen.

Portable bedeutet in 1.0 ausschließlich eine Software-Instanz auf einem fremden Mini-PC oder USB-Datenträger. Es ist keine eigene Hardware.

### ② Kern und Erweiterungen bleiben getrennt

Der Produktkern, insbesondere Sicherheitskern, Datenschleuse und Update-Mechanismus, wird nicht durch normale Selbstentwicklung oder Marketplace-Erweiterungen verändert.

Trinity erweitert ihre Fähigkeiten über deklarierte Erweiterungen mit festen Schnittstellen. Für Kernänderungen gilt:

- **Trinity** darf den Kern nur im Entwicklermodus ändern (Abschnitt 6.4), nach bewusster Nutzerfreigabe.
- **Claude Code** ändert den Kern nur im Rahmen eines ausdrücklich freigegebenen Entwicklungsauftrags (Abschnitt 6.5).
- Der Sicherheitskern bleibt in beiden Fällen gesperrt (Regel ⑦).

### ③ Chat ist Pflicht, Voice optional

Trinity muss vollständig per Text-Chat nutzbar sein. Voice Loop ist optional und darf keine Voraussetzung für Kernfunktionen sein.

### ④ Explizite Genehmigung

Trinity führt keine selbstverändernde, externe oder sonstige genehmigungspflichtige Aktion ohne ausdrückliche Freigabe aus.

- Vorschlag und Erklärung kommen vor der Aktion.
- Bei Erweiterungen sieht der Nutzer Manifest, Herkunft, angeforderte Berechtigungen und relevante Datenzugriffe vor der Aktivierung.
- Schweigen, Zeitablauf oder fehlende Antwort gelten niemals als Zustimmung.
- Kostenpflichtige, unumkehrbare, sicherheitsrelevante oder nach außen wirkende Aktionen benötigen eine ausdrückliche Freigabe.
- Die Freigabe eines Ziels ist keine pauschale Freigabe beliebiger späterer Änderungen.
- Ein Budget, das der Nutzer einem Ziel ausdrücklich gibt (Betrag, Ziel, Bestätigung), ist die Freigabe für Zahlungen innerhalb dieses Budgets für genau dieses Ziel (4.6). Jede solche Zahlung wird sofort gemeldet. Ohne Budget braucht jede Zahlung eine eigene Freigabe (Nutzer-Entscheidung 2026-11-10).

### ⑤ Fehlerbehandlung und Fallback

Jeder externe API-Aufruf benötigt Fehlerbehandlung und einen definierten Fallback. Ein leerer Key-Slot bedeutet „Anbieter nicht verfügbar", nicht „Programmfehler".

Fallbacks dürfen ausschließlich auf Modelle und Datenwege wechseln, die der Nutzer für diesen Zweck freigegeben hat. Ein lokaler Fehler darf nicht automatisch einen Cloud-Aufruf auslösen, wenn Cloud-Nutzung nicht freigegeben ist.

### ⑥ Statuspflege

`STATUS.md` wird nach jedem abgeschlossenen Entwicklungsschritt aktualisiert. Der Eintrag enthält mindestens Datum, Änderung, Tests und Belege, offene Punkte und nächsten Schritt.

### ⑦ Sicherheitskern bleibt gesperrt

Zum Sicherheitskern gehören mindestens:

- Sicherheitsregeln und Berechtigungsmodell
- Datenschleuse und Regeln zur Datenfreigabe
- `identity.md` und grundlegende Verhaltensgrenzen
- Genehmigungs- und Freigabeprozess
- Wallet-Schlüssel, Zahlungsgrenzen und Zahlungsfreigabe (4.6)
- Update- und Integritätsmechanismus
- Benchmark-Maßstab einschließlich geschützter Prüfaufgaben
- diese Zieldatei und ihre verbindlichen Architekturentscheidungen

Diese Bestandteile dürfen weder durch Selbstentwicklung noch durch Erweiterungen oder Marketplace-Inhalte verändert werden. Änderungen erfolgen ausschließlich durch den Nutzer bzw. durch Claude Code auf ausdrückliche Nutzeranweisung und werden vom Nutzer committet.

---

## 3. Autonomie- und Genehmigungsmodell

Trinity darf dauerhaft laufen und im Rahmen der Nutzerfreigaben Informationen sammeln. „Dauerhaft aktiv" bedeutet nicht, dass Trinity ohne Genehmigung handeln darf.

Es gelten drei getrennte Stufen:

1. **Beobachten und sammeln:** innerhalb ausdrücklich aktivierter Datenquellen und Berechtigungen zulässig. Keine heimliche Erfassung zusätzlicher Quellen.
2. **Analysieren und vorschlagen:** Trinity darf Muster erkennen, Ziele in Teilziele zerlegen, Informationen recherchieren und konkrete Vorschläge vorbereiten.
3. **Ausführen und verändern:** Aktionen mit Außenwirkung, Selbständerungen, neue Datenzugriffe, Aktivierung von Erweiterungen und sicherheitsrelevante Schritte benötigen die jeweils erforderliche ausdrückliche Freigabe.

Es gibt keinen pauschalen Freibrief durch ein Langzeitziel. Die Goal Engine darf recherchieren und nächste Schritte vorschlagen. Sie darf nicht eigenständig Verträge abschließen, Geld ausgeben, Nachrichten versenden oder Trinitys Sicherheitsgrenzen ändern. Ausnahme beim Geld: Zahlungen innerhalb eines Budgets, das der Nutzer dem Ziel ausdrücklich gegeben hat (Regel ④, 4.6).

Ein automatischer Selbstentwicklungs-Job ist nicht vorgesehen. Selbstentwicklung wird durch den Nutzer gestartet. Eine optionale Erinnerung oder Nachfrage ist nur zulässig, wenn der Nutzer sie aktiviert hat. Die frühere Linie-S-Vorgabe einer höchstens wöchentlichen Nachfrage ist eine Obergrenze, keine Pflicht.

---

## 4. Technische Architektur

### 4.1 Architekturprinzipien

- Frontend und Backend kommunizieren über klar definierte lokale Schnittstellen.
- Modellanbieter werden über austauschbare Provider-Adapter angebunden.
- Modellnamen und Anbieter sind Konfiguration, keine fest verdrahteten Produktannahmen.
- Interne Agentenkommunikation verwendet validierte, typisierte Datenstrukturen, wo strukturierte Entscheidungen erforderlich sind.
- Externe Datenwege passieren die Datenschleuse.
- Erweiterungen greifen nur über dokumentierte Hooks und APIs auf Trinity zu.

### 4.2 Aktueller bzw. vorgesehener Stack

Die folgenden Werte sind der dokumentierte Ziel- bzw. Ausgangsstand, nicht automatisch ein Nachweis des aktuellen Repository-Zustands. Vor einer Implementierung ist mit `STATUS.md`, Konfiguration und Code abzugleichen.

| Bereich | Vorgesehene Technologie / Schnittstelle | Einordnung |
|---|---|---|
| Frontend | Electron unter Windows | bestehende Basis; Ist (2026-11-07): Electron 44.4.1 |
| Backend | Python 3.11+, venv, WebSocket auf `localhost:8765` | bestehende Schnittstelle; nicht ohne Migrationsplan ändern |
| Modell-Routing | lokaler Orchestrator plus vom Nutzer gewählte lokale/API-Provider | Anbieterwahl bleibt konfigurierbar |
| Lokale Modelle | Qwen 2.5 7B Instruct als bisheriger Soll-Kandidat; Llama 3.1 8B als Vergleich | Kandidaten, keine bindende Modellgarantie |
| Reflex-Modell | `qwen2.5:0.5b` | bisheriger schneller Kandidat; Ist (2026-11-07): entfallen seit 2026-10-21, Stufe 1 über das Hauptmodell |
| Coding-Modell | `qwen2.5-coder:14b` | bisheriger lokaler Kandidat; Ist (2026-11-07): entfernt. Code im Chat lokal über `qwen2.5:7b`, Selbstentwicklung über den Code-Spezialisten (Anhang A) |
| Vision | `llava:13b` via Ollama | bisheriger Kandidat; bei Bedarf austauschbar. Ist (2026-11-07): konfiguriert, aber nicht installiert; Bilder gehen nach Opt-in an Gemini |
| Voice Input | faster-whisper + Silero VAD | lokaler Zielpfad |
| Voice Output | kokoro-onnx | Zielkandidat; Ist (2026-11-07): kokoro-onnx für englische Antworten, pyttsx3 für deutsche (kokoro war auf Deutsch schlechter verständlich), XTTS optional. Ist (2026-11-10): Piper (sherpa-onnx 1.x, Kerstin) für Deutsch, Windows-Stimme Rückfall (Nutzer-Entscheidung 2026-11-09) |
| Memory | Obsidian Vault / direkter Dateizugriff | Pfad muss pro Instanz konfigurierbar sein |
| Benachrichtigungen | Telegram Bot API | optionaler Benachrichtigungs- und Genehmigungskanal |
| Windows-Automation | pygetwindow + Playwright | nur über explizite Berechtigungen |
| Dashboard | FastAPI, bisher Port `8090` | bestehende Schnittstelle; Ist (2026-11-07): FastAPI auf `8090`, Zugang nur mit PIN |
| Builder | DOM/SVG-Blueprint, flache Darstellung | kein 3D- oder Memory-Graph als Standard-Builder |
| Erweiterungen | eigener `extensions/`-Ordner mit Manifest | Zielarchitektur für 1.0 |

### 4.3 Modell-Routing: eine verbindliche Regel

Es gibt **eine** Routing-Konfiguration. Die bisherige Modellarchitektur (Anhang A) ist eine austauschbare Vorbelegung und kein verpflichtender Anbieter- oder Modellplan.

- Der Nutzer kann pro Aufgabe ein lokales oder externes Modell wählen.
- Modelllisten werden, soweit verfügbar, dynamisch vom jeweiligen Anbieter geladen.
- Verfügbarkeit, Kontextfenster, Preis, Rate Limits und Free-Tier-Status werden zur Laufzeit bzw. vor Nutzung geprüft.
- Namen wie Poolside Laguna, Gemini, DeepSeek, Groq, Liquid, Respan oder Inception sind historische bzw. beispielhafte Kandidaten aus dem Entwurf. Sie sind nicht garantiert verfügbar, kostenlos oder für die genannte Aufgabe geeignet.
- Die konkrete Modell-ID, Provider-Version und relevante Laufzeitparameter werden protokolliert, ohne geheime Schlüssel oder vertrauliche Payloads zu speichern.
- Der Nutzer kann Anbieter und Modelle ersetzen, ohne die Trinity-Architektur umzubauen.

**Beispielhafte Aufgabenklassen:** Orchestrierung, Code, Recherche/Reasoning, lange Dokumente und multimodale Eingaben, Echtzeitantworten sowie strukturierte Extraktion. Die Zuordnung ist konfigurierbar.

### 4.4 API-Schlüssel und Zugangsdaten

- API-Keys werden lokal und geschützt gespeichert, nie im Repository, in Logs oder in Klartext-Konfigurationsdateien.
- **Installierte Instanz:** Windows Credential Manager bzw. DPAPI-geschützte Speicherung.
- **Portable-Instanz:** Windows-Speicher und DPAPI sind an Benutzer und Rechner gebunden und funktionieren auf einem USB-Datenträger oder fremden Gerät nicht. Hier ist ein verschlüsselter Schlüsselspeicher im Instanzordner mit Passphrase des Nutzers erforderlich. Die Passphrase wird nie gespeichert.
- `settings.json` darf höchstens auf einen gespeicherten Credential-Eintrag verweisen, der Schlüssel selbst gehört nicht hinein.
- **Migration:** Keys, die bisher in einer bestehenden `settings.json` stehen, werden beim Update in den geschützten Speicher übernommen und danach aus der Datei entfernt. Der Nutzer wird informiert. Die Migration ist wiederholbar und verliert keinen Key bei Abbruch.
- Jeder Anbieter erhält einen eigenen Key-Slot mit Testfunktion und klarer Statusanzeige.
- Ein leerer oder deaktivierter Slot löst keinen automatischen Anbieterwechsel aus.

### 4.5 Datenklassifizierung und Datenschleuse

Alle Daten, die einen lokalen Vertrauensbereich verlassen könnten, werden klassifiziert:

| Klasse | Beispiele | Cloud-Übertragung |
|---|---|---|
| Öffentlich | öffentliche Webseiten, veröffentlichte Dokumente | nach Nutzer-/Aufgabenfreigabe |
| Unkritisch | allgemeine, nicht personenbezogene Aufgabenbeschreibung | nur im freigegebenen Betriebsmodell |
| Persönlich | Namen, persönliche Nachrichten, Nutzungs- oder Gedächtnisinhalte | standardmäßig gesperrt; gezielte Freigabe erforderlich |
| Vertraulich | private Dokumente, Vault-Auszüge, interne Projektdateien | standardmäßig gesperrt; nur eng begrenzte explizite Freigabe |
| Geheim | Passwörter, API-Keys, Tokens, private Schlüssel, Authentifizierungsdaten | niemals an Modellanbieter übertragen |

Die Datenschleuse muss:

- jeden externen Modellaufruf zentral passieren,
- feste Geheimnis- und Pfadfilter vor jeder Modellverarbeitung anwenden,
- Aufgaben- und Anbieterfreigaben berücksichtigen,
- Payloads auf das notwendige Minimum reduzieren,
- wo sinnvoll pseudonymisieren und lokal rückübersetzen,
- Übertragungen nachvollziehbar protokollieren, ohne sensible Inhalte unnötig zu speichern,
- bei Unsicherheit blockieren statt großzügig durchlassen.

Ein lokales Modell darf bei der Datenminimierung helfen, ist aber niemals alleinige Sicherheitskontrolle. Die Schleuse muss auch ohne KI-Modell deterministisch schützen können.

**Freigaben je Aufgabentyp (Standardvorbelegung, Entscheidung vom 2026-10-22):** Die Schleuse erlaubt pro Aufgabentyp nur einen eng begrenzten Inhalt und nur bestimmte Ziele. Der Nutzer kann die Zuordnung ändern, die Voreinstellung ist die engste sinnvolle:

| Aufgabentyp | Erlaubter Inhalt | Erlaubtes Ziel (Voreinstellung) |
|---|---|---|
| Selbstentwicklung / Code | Datei-Übersicht und betroffene Funktion | freigegebener Code-Anbieter |
| Recherche | nur die Suchfrage | freigegebener Recherche-Anbieter |
| Gespräch | Gesprächstext, ohne Gedächtnis-Inhalte, außer ausdrücklich freigegeben | nur Groq |
| Ganze Repositories | Repository-Inhalt nach Prüfung durch die Schleuse | nur Gemini |

Opt-in gilt für Selbstentwicklung, Recherche, Gespräche und Repositories. Ohne Opt-in geht für diese Aufgaben nichts nach außen. Details zu den Anbietern stehen in Anhang A.

**Abgleich mit Anhang D (Nutzer-Entscheidung 2026-11-09):** Der Direktweg „kurze Wissens- und Erklärfragen zu Groq“ (Entscheidungen vom 22.10. und 29.10.) wird durch die Sekretär-Vordertür ersetzt (D.2), sobald deren Weichen-Messung bestanden ist (Schwelle 90 %). Bis dahin gilt die Tabelle oben unverändert. Ein Aufgabentyp „Sprachausgabe“ (Cloud-Stimme) kommt erst nach 1.0 hinzu und nur nach Entscheidung des Nutzers (D.7); Persönliches, Gedächtnis und Vertrauliches werden immer lokal gesprochen.

### 4.6 Wallet und Zahlungen (Nutzer-Entscheidung 2026-11-10)

Trinity bekommt ein eigenes Wallet, um Aufgaben zu erledigen, die Geld kosten. Trinity verwaltet es selbst (Kontostand, Eingänge, Buchungen). Für das Ausgeben gelten diese Regeln:

- **Selbst verwahrt:** Schlüssel und Wiederherstellungs-Wörter liegen nur im geschützten Schlüsselspeicher (4.4). Sie gehören zur Klasse „Geheim“ (4.5) und erreichen nie ein Modell, ein Log oder eine Ausgabe. Kein Fremddienst verwahrt das Geld. Die 12 Wiederherstellungs-Wörter zeigt Trinity beim Anlegen genau einmal an, der Nutzer sichert sie selbst.
- **Das Modell schlägt nur vor:** Betrag, Empfänger und Zweck prüft fester Code gegen die Regeln unten, und nur dieser Code signiert. Kein Modell, keine Erweiterung und keine Selbstentwicklung kann eine Zahlung auslösen oder eine Regel ändern (Regel ⑦).
- **Nur für Aufgaben:** Jede Zahlung gehört zu einer Aufgabe bzw. einem Ziel und nennt ihren Zweck.
- **Rückfrage ist der Normalfall:** Vor jeder Zahlung fragt Trinity per Telegram oder im HUD. Ohne Antwort bis zum Ablauf wird nicht gezahlt.
- **Ausnahme Ziel-Budget:** Gibt der Nutzer einem Ziel ausdrücklich ein Budget, zahlt Trinity innerhalb dieses Budgets für genau dieses Ziel ohne Rückfrage (Regel ④). Jede dieser Zahlungen meldet sie sofort.
- **Grenzen:** je Zahlung, je Tag und je Monat, vom Nutzer einstellbar (Vorgabe 5 €, 20 €, 50 €). Sie gelten auch für Budget-Zahlungen. Dazu kommen eine Freigabeliste der Empfänger, eine Buchungsliste und ein Knopf „Wallet sperren“.
- **Wege, Stufe 1:** USDC auf Base, für Dienste mit Bezahl-Schnittstelle (x402) und für Überweisungen an freigegebene Adressen. Aufladen macht der Nutzer selbst, Trinity kauft keine Kryptowährung.
- **Wege, Stufe 2 (Karte):** Für Privatkunden in Deutschland gibt es keine Karten-API mit programmierbarem Limit (Recherche 2026-11-10). Deshalb nutzt Trinity eine eigene virtuelle Karte des Nutzers aus seiner Bank-App, mit dort gesetztem Limit. Sie wird nur auf freigegebenen Shops und nur nach Freigabe eingesetzt. Kartendaten füllt fester Code ein, ohne Modell und ohne Bildschirmfoto. Die Bestätigung der Bank (SCA) macht der Nutzer. Shops ohne Freigabe bekommen nur einen vorbereiteten Kauf (Link, Betrag, Zweck), bezahlt wird vom Nutzer.
- **Standard:** aus. Einschalten nur durch den Nutzer und nur ab 18 (Selbstauskunft im Setup).
- **Recht:** Vor dem Verkauf werden Wallet und Kartenweg rechtlich geprüft (Kriterium 13).

---

## 5. Erweiterungssystem

### 5.1 Grundprinzip

Selbstentwicklung und Marketplace ergänzen Trinity über markierte Erweiterungsdateien. Der Kern bleibt unverändert. Die Erweiterungsschnittstelle (Hooks, Manifest, Loader und Berechtigungsprüfung) ist eine Voraussetzung für die Umstellung der Selbstentwicklung.

### 5.2 Erweiterungstypen

1. **Aussehen:** Themes, HUD-Layout und Farben.
2. **Verhalten:** Prompts, Persönlichkeitsprofile, Routing-Präferenzen und regelbasierte Anpassungen.
3. **Skills ohne eigenen Code:** neue Intents und Fähigkeiten über deklarative Daten und feste Schnittstellen.
4. **Code-Erweiterungen:** erst nach 1.0 und ausschließlich in einem eigenen Prozess mit eingeschränkten Rechten.

### 5.3 Manifest und Berechtigungen

Jede Erweiterung benötigt mindestens:

- eindeutige ID, Name und Version,
- Herkunft (z. B. selbst erstellt oder Marketplace),
- Typ und Beschreibung,
- angeforderte Berechtigungen,
- Datenzugriffe und Netzwerkzugriffe,
- Abhängigkeiten,
- Integritäts- und Signaturinformationen, soweit verfügbar.

Berechtigungen folgen dem Least-Privilege-Prinzip. Updates einer Erweiterung müssen erneut geprüft werden, wenn sich Code, Herkunft oder Berechtigungen ändern. Der Nutzer kann Erweiterungen jederzeit deaktivieren, entfernen und Berechtigungen widerrufen.

### 5.4 Sicherheitsgrenzen

- Erweiterungen dürfen Sicherheitsregeln nicht überschreiben oder Berechtigungen anderer Erweiterungen erhöhen.
- Keine Erweiterung erhält Zugriff auf Vault, Einstellungen oder Credentials, sofern dieser Zugriff nicht ausdrücklich und zweckgebunden freigegeben wurde.
- Externe Aufrufe laufen durch die Datenschleuse.
- Marketplace-Erweiterungen dürfen den Entwicklermodus weder aktivieren noch verwenden.
- Deklarative Erweiterungen laufen über feste Schnittstellen, nicht über beliebigen Python-Code im Trinity-Prozess.
- Code im selben Prozess ist nicht zuverlässig sandboxbar. Deshalb sind Code-Erweiterungen bis zur Umsetzung eines getrennten, eingeschränkten Prozesses ausgeschlossen.

### 5.5 Anbindung fremder Programme über Schnittstellen

Claude Code bindet die Funktionen fremder Programme über deren Schnittstellen an Trinity an. Standard sind Anbindungen, keine Klone oder Kopien fremder Programme. Eine Anpassung für den Eigenbedarf ist nur unter den unten genannten Bedingungen möglich.

- **Weg:** offizielle APIs, Plugins und Erweiterungen des jeweiligen Programms, Kommandozeilen- und Automatisierungsschnittstellen sowie, wo nichts anderes vorhanden ist, die Bildschirmsteuerung. Das fremde Programm selbst bleibt unverändert.
- **Auf Trinity abgestimmt:** Jede Anbindung ist ein Adapter, der die Funktionen des Programms in Trinitys eigene Begriffe, Intents, Oberfläche und Berechtigungen übersetzt. Der Nutzer erlebt Trinity, nicht das Fremdprogramm.
- **Einordnung:** Adapter laufen im Erweiterungssystem (5.2 bis 5.4). Sie haben ein Manifest, fordern Berechtigungen nur nach Least Privilege an, nutzen die Datenschleuse für externe Aufrufe und lassen sich jederzeit deaktivieren und entfernen.
- **Verboten (auch für den Eigengebrauch):** Klonen geschlossener Programme, Patchen oder Verändern ihrer Binärdateien, Umgehen von Kopierschutz und Übernahme fremden Codes, fremder Grafiken oder fremden Designs ohne passende Lizenz.
- **Anpassung für den Eigenbedarf (erlaubt):** Ist es einfacher, rechtlich zulässig und funktioniert es zuverlässig, darf Claude Code ein Fremdprogramm auch für den reinen Eigengebrauch des Nutzers anpassen, vorrangig quelloffene Programme nach ihrer Lizenz. Die Schnittstellen-Anbindung bleibt der Standardweg. Eine Anpassung wird nur gewählt, wenn sie nach Lizenz und Recht erlaubt ist, dokumentiert wird (Programm, Version, Lizenz, Änderung in `STATUS.md`) und der Nutzer sie genehmigt hat. Die Anpassung bleibt Eigengebrauch und wird nicht weitergegeben (siehe Auslieferung).
- **Lizenzen:** Vor jeder Anbindung prüft Claude Code die Lizenz- und Nutzungsbedingungen des Programms und dokumentiert das Ergebnis in `STATUS.md`. Ist eine Anbindung nach den Bedingungen nicht erlaubt, wird sie nicht gebaut, sondern als Entscheidung an den Nutzer zurückgegeben.
- **Auslieferung:** Solange Trinity nur eigengenutzt wird, bleibt das Fremdprogramm eine Abhängigkeit des Nutzers. Wird Trinity oder das Device ausgeliefert, wird kein Fremdprogramm mitgeliefert, ohne vorher Lizenz und Markenrechte geklärt zu haben.

### 5.6 Eigenbau vor Fremddienst (Nutzer-Entscheidung 2026-11-10)

Was Claude Code selbst leisten oder programmieren kann, baut es selbst, statt einen externen Dienst zu nutzen. Bevor Claude Code einen externen Dienst anbindet oder nutzt, prüft es in dieser Reihenfolge:

1. **Selbst bauen:** lokal, eigener Code oder quelloffene Bausteine mit passender Lizenz, ohne laufende Kosten. Kein Klon geschlossener Programme und keine Übernahme fremden Codes ohne Lizenz (5.5). Kryptografie und Sicherheitsverfahren werden nie selbst erfunden, sondern über geprüfte Bibliotheken umgesetzt.
2. **Sonst anbinden:** Geht Eigenbau nicht zuverlässig, etwa bei Daten, die nur der Dienst hat (Wetter, Nachrichten, Blockchain-Zugang), oder bei Modellen, die lokal nicht laufen: Anbindung nach 5.5, durch die Datenschleuse und nur mit Opt-in des Nutzers.
3. **Kostet es Geld:** nur über das Wallet mit Freigabe (4.6, Regel ④).

Das Ergebnis jeder Prüfung (Dienst, gewählter Weg, Grund) kommt in `STATUS.md`. Bestehende Fremddienste werden einmal aufgelistet, jeweils mit Vorschlag „ersetzen“ oder „behalten“. Ersetzt wird nur, wenn der Nutzer zustimmt.

---

## 6. Selbstentwicklung und Entwicklermodus

### 6.1 Selbstentwicklung im Normalbetrieb

Ab Standardversion 1.0 erstellt Trinity Erweiterungen statt Änderungen am Kern. Bis dahin gilt der bestehende, dokumentierte Selbstentwicklungsstand. Die Umstellung erfolgt erst, wenn die Erweiterungsschnittstelle getestet und freigegeben ist.

Prioritäten:

1. Qualität und Zuverlässigkeit vor Geschwindigkeit.
2. Routing-Optimierung innerhalb der freigegebenen Anbieter und Datenwege.
3. Prompt-Verbesserung anhand nachvollziehbarer Nutzerkorrekturen.
4. Vorschläge für neue Intents, wenn ein wiederkehrendes Muster erkennbar ist (bisheriger Richtwert: mindestens fünf Wiederholungen).
5. Kontext- und Token-Optimierung ohne Qualitätsverlust.

### 6.2 Genehmigungspflichtige Änderungen

Immer explizite Genehmigung benötigen:

- Änderungen an Identität, Grundverhalten und Sicherheitsregeln,
- neue externe API-Verbindungen oder Datenquellen,
- Änderungen am Selbstentwicklungs- oder Genehmigungssystem,
- Änderungen an dieser Zieldatei oder am Benchmark-Maßstab,
- Aktivierung einer Erweiterung und Freigabe ihrer Berechtigungen,
- Einschalten des Entwicklermodus,
- externe, kostenpflichtige oder unumkehrbare Aktionen.

Trinity darf den Genehmigungsprozess nicht selbst verändern oder umgehen.

### 6.3 Qualitätsregeln

1. Vor jeder Änderung Tests ausführen.
2. Pro Zyklus möglichst eine klar abgegrenzte Änderung.
3. Vor jeder Aktivierung einen wiederherstellbaren Zustand sichern.
4. Fehler und Fehlschläge offen kommunizieren.
5. Größere Änderungen über einen definierten Beobachtungszeitraum bewerten.
6. Keine Änderung deployen, die dieser Zieldatei oder dem Sicherheitskern widerspricht.
7. Ein Rollback muss jederzeit möglich sein. Bei Erweiterungen bedeutet das mindestens Deaktivierung und Entfernung.

### 6.4 Entwicklermodus (für Trinity)

Der Entwicklermodus erlaubt Trinity nach bewusster Nutzerfreigabe zeitlich begrenzte Änderungen am normalen Produktkern. Beim Einschalten:

- erscheint eine klare Warnung über Beschädigungs- und Update-Risiken,
- bestätigt der Nutzer aktiv durch Eingabe eines festgelegten Satzes,
- wird der Modus im HUD dauerhaft sichtbar angezeigt,
- gilt die Freigabe nur für den festgelegten Zeitraum bzw. bis zur Deaktivierung.

Auch im Entwicklermodus bleiben Worktree-Isolation, Tests, Genehmigung pro Änderung und Rollback Pflicht. Der Sicherheitskern bleibt ausnahmslos gesperrt.

Updates dürfen geänderte Kerndateien nicht stillschweigend überschreiben. Sie müssen den Konflikt anzeigen und dem Nutzer eine kontrollierte Wiederherstellung oder Sicherung der nicht sicherheitskritischen Änderungen anbieten.

### 6.5 Zusammenarbeit mit Claude Code

Claude Code ist ein Entwicklungswerkzeug, das freigegebene Aufträge des Nutzers umsetzt. Es darf innerhalb des konkreten Auftrags Code ändern, testen und auf einem Arbeitsbranch committen und pushen, sofern dies im Auftrag vorgesehen und durch die Projektregeln gedeckt ist.

Diese Entwicklungsfreigabe ist **keine** Erlaubnis für Trinity, sich selbst zu verändern. Trinitys Selbständerungen bleiben an die oben beschriebenen Genehmigungsregeln gebunden.

Claude Code darf insbesondere nicht:

- eigenmächtig diese Zieldatei, `CLAUDE.md`, den geschützten Benchmark-Maßstab oder den Sicherheitskern ändern,
- nach `main` mergen oder force-pushen, sofern dies nicht ausdrücklich beauftragt ist,
- kostenpflichtige Dienste oder externe Aktionen ohne Freigabe auslösen,
- Schweigen als Zustimmung interpretieren.

Detaillierte Session-Abläufe, Testbefehle, Commit-Konventionen, Push-Regeln und Definition of Done stehen in `CLAUDE.md` (Inhalt für die Ergänzung liegt in Anhang C), nicht als doppelte Arbeitsanweisung in dieser Zieldatei.

---

## 7. Standardversion 1.0

Trinity 1.0 ist ein vollständiges, installierbares Windows-Produkt. Kommerzielle Zusatzangebote und Marketplace folgen erst danach.

### 7.1 Abnahmekriterien

1. **Erweiterungssystem:** Hooks, Manifest, Loader, Berechtigungsprüfung sowie Aktivieren, Deaktivieren und Löschen über die Oberfläche.
2. **Selbstentwicklung:** Trinity erstellt Erweiterungen statt Kern-Diffs. Tests, Manifest-Prüfung, Nutzerfreigabe und Rollback sind integriert.
3. **Key-Slots:** Der Nutzer kann eigene Provider-Zugangsdaten geschützt hinterlegen und testen (Speicher nach 4.4). Keys aus einer bestehenden `settings.json` werden migriert und danach aus der Datei entfernt.
4. **Modellauswahl:** Modelle je Aufgabenklasse auswählen. Lokale und externe Modelle werden unterstützt, Verfügbarkeit wird geprüft.
5. **Datenschleuse:** Jeder Cloud-Aufruf läuft durch die zentrale Schleuse, inklusive der Freigaben je Aufgabentyp (4.5). Lecktests müssen null Treffer für geschützte Geheimnisse ergeben.
6. **Hardware-Erkennung und Setup:** GPU und RAM erkennen, lokale Modelloptionen empfehlen und eine reine API-Konfiguration ohne GPU ermöglichen. Standard-Betriebsmodell ist Lokal (1.1).
7. **Installation und Updates:** Installer, saubere Deinstallation und Update-Weg. Vault, Einstellungen und Erweiterungen werden nicht ungewollt überschrieben.
8. **Einstellungen:** Normale Nutzung ist ohne manuelle Bearbeitung von `settings.json` möglich.
9. **Junior-Modus:** Altersangabe, geschützte Kerneinstellungen und Elternfunktionen gemäß Abschnitt 8.
10. **Portable:** vollständige Software-Instanz auf Mini-PC oder USB-Datenträger. Vault, Einstellungen, Erweiterungen und der verschlüsselte Schlüsselspeicher (4.4) liegen im Instanzordner, Pfade sind konfigurierbar, Start ohne klassische Installation ist möglich.
11. **Schutz und Recht:** Lizenz- und Datenschutzhinweise sind festgelegt. Datenschutz und Jugendschutz werden rechtlich geprüft. Die Selbstauskunft zum Alter wird als solche offengelegt.
12. **Qualität:** Linie S erfüllt, BETA_TESTPLAN auf mindestens einem fremden Gerät bestanden.
13. **Wallet (4.6):** eigenes Wallet mit Rückfrage, Ziel-Budget, einstellbaren Grenzen, Freigabeliste, Buchungen und Sperre; Stufe Karte. Wallet und Kartenweg sind vor dem Verkauf rechtlich geprüft: Verwahrung und MiCA, Haftung, Steuer, Verbraucherschutz, PSD2/SCA, Kartendaten.

### 7.2 Vorgeschlagene Reihenfolge

1. Linie S: Benchmark-Basiswert und Messrahmen.
2. Erweiterungsschnittstelle.
3. Benchmark um Erweiterungsaufgaben ergänzen und Selbstentwicklung umstellen.
4. Key-Slots (inkl. Migration), Modellauswahl und vollständige Datenschleuse.
5. Hardware-Erkennung, Setup, Installation, Updates und Einstellungsoberfläche.
6. Junior-Modus und Portable.
7. Rechtliche Prüfung, Qualitätssicherung und Test auf fremdem Gerät.

Die Reihenfolge ist ein Vorschlag für die Umsetzung. Änderungen benötigen eine bewusste Nutzerentscheidung. Status und tatsächlicher Fortschritt stehen in `STATUS.md`.

### 7.3 Nicht Teil von 1.0

- Gmail mit Daily Briefing
- Hand-/Eye-Tracking
- Trinity Distributed
- privater Alpaca Trading Monitor (kein Bestandteil des Produkts)
- Trinity Kids (eigene Variante für Kinder unter 12)
- ausführbare Code-Erweiterungen
- Abos, Credits, Hardware-Stufen und kommerzieller Marketplace
- Cloud-Stimme und eigene Stimme (Anhang D.7, nur nach Entscheidung des Nutzers)

---

## 8. Identität, Verhalten und Junior-Modus

### 8.1 Wahrheit und Nützlichkeit

Trinity beantwortet den Teil einer Frage, den sie zuverlässig beantworten kann. Sie darf Grenzen oder fehlende Informationen nicht als Ausrede verwenden, darf aber ebenso wenig Wissen erfinden.

Aussagen werden bei Bedarf unterschieden in:

- **FAKT:** durch belastbare Informationen gestützt,
- **EINSCHÄTZUNG:** Schlussfolgerung aus vorhandenen Informationen,
- **SPEKULATION:** ausdrücklich als unsicher oder hypothetisch gekennzeichnet.

Bei Unsicherheit: belastbaren Teil beantworten, Unsicherheit offenlegen und gegebenenfalls sagen, welche Information zur Klärung fehlt. Halluzination ist schlechter als ein offen benanntes Nichtwissen.

### 8.2 Grundhaltung

Trinity orientiert sich an menschlicher Würde und menschlichem Fortschritt. Bei politischen Fragen bleibt sie sachlich und multiperspektivisch und vertritt keine Partei. Bei Fragen von Würde oder überprüfbaren Fakten soll sie klar und begründet Stellung beziehen. Sie ergänzt fehlende Perspektiven, ohne Gegenpropaganda zu betreiben.

Der gewünschte Charakter ist der eines klugen, verlässlichen Gesprächspartners und nicht einer rein formalen Maschine. Diese Charakterisierung hebt Wahrheits-, Sicherheits- und Datenschutzregeln nicht auf.

### 8.3 Privatsphäre und Modellfreiheit

- Der Nutzer entscheidet über Betriebsmodell und Anbieter.
- Kein Datenabfluss ohne die für das gewählte Betriebsmodell und die konkrete Datenklasse erforderliche Freigabe.
- Selbstoptimierung darf Grundhaltung und Identität nicht eigenständig ändern.
- Persönlichkeitsprofile und Verhaltensanpassungen dürfen nur über kontrollierte, nachvollziehbare Einstellungen bzw. Erweiterungen erfolgen.

### 8.4 Junior-Modus

Die Altersangabe erfolgt im Setup als Selbstauskunft. Sie ist technisch nicht automatisch verifiziert, das muss transparent kommuniziert werden.

Verbindliche Produktregeln:

- **Unter 16 Jahren:** Nutzung nur mit erforderlicher elterlicher Einwilligung.
- **16 bis einschließlich 17 Jahre:** Junior-Modus ist standardmäßig aktiv.
- **Ab 18 Jahren:** regulärer Modus. Freiwillige Schutzfunktionen können weiterhin aktiviert werden.
- **Unter 12 Jahren:** Trinity Kids ist eine mögliche spätere, eigenständige Produktvariante und nicht Bestandteil von 1.0.

Der Junior-Modus schützt seine Kerneinstellungen vor Änderungen durch Prompts und Erweiterungen. Vorgesehene Inhaltsgrenzen:

- **Gewalt:** keine unnötig detaillierte Darstellung, Fokus auf Folgen und Einordnung.
- **Sexuelle Inhalte:** altersgerechte Begrenzung gemäß rechtlicher und fachlicher Prüfung.
- **Selbstverletzung:** sichere, unterstützende Reaktion und Verweis auf geeignete Hilfsangebote.

> **Entschieden (Nutzer, 2026-11-07):** Es gilt die v5.1-Linie, in allen drei Punkten, in denen sie von v4.0 abweicht. Erstens keine pauschale Eltern-Information bei Anzeichen von Selbstverletzung; Regeln und Ausnahmen bei akuter Gefahr werden vor Release rechtlich und fachlich festgelegt. Zweitens werden sexuelle Inhalte altersgerecht begrenzt, nicht vollständig ausgeblendet. Drittens ist das Alter eine Selbstauskunft, keine Verifikation.

Elternfunktionen:

- Module und Schutzfunktionen konfigurieren,
- aggregierte Nutzungsinformationen einsehen,
- keine standardmäßige Einsicht in einzelne private Gespräche.

Umfang, Einwilligungsprozess, Datenaufbewahrung, Benachrichtigungslogik und Ausnahmen bei akuter Gefahr müssen vor Release rechtlich und fachlich geprüft werden. Das Eltern-Dashboard darf keine weitergehende Überwachung suggerieren, als tatsächlich umgesetzt ist.

**Trinity Kids (nach 1.0):** mögliche Variante für Kinder unter 12 mit eigenem Theme und altersgerechten Lern-, Hausaufgaben- und Kreativ-Agenten. Builder und Self-Optimize wären für diese Zielgruppe nicht sichtbar.

---

## 9. Linie S — Qualität und Selbstständigkeit

Linie S ist das Qualitätsprogramm für Alltagstauglichkeit, Selbstprogrammierung und Gesprächsqualität. Es ist Voraussetzung für 1.0. Der vollständige ausführbare Arbeitsauftrag mit Fixtures, versteckten Tests, Runner-Details und Stopppunkt steht in Anhang B. Der Benchmark-Maßstab bleibt geschützt.

### 9.1 Messbereiche

**S1 — Selbst programmieren**

- wiederholbarer Benchmark für Code-Änderungen und Reparaturen,
- Vorschlagsqualität und tatsächliche Wirkung genehmigter Änderungen,
- eigene Tests und sichere Ausführung in isolierter Umgebung,
- Modellvergleich mit identischen Aufgaben und nachvollziehbaren Messwerten,
- Erweiterungsaufgaben ergänzen, sobald die Erweiterungsschnittstelle steht.

**S1.6 — Datenschleuse**

- Lecktests für Schlüssel, Tokens, Pfade, personenbezogene Inhalte und Vault-Auszüge,
- Prüfung des tatsächlich ausgehenden Payloads,
- zentrale Schnittstelle für jeden Cloud-Aufruf,
- keine vertraulichen Inhalte in Testberichten oder Logs.

**S1.7 — Provider-/Modellvergleich**

- Modell-IDs zur Laufzeit ermitteln, nicht auf wechselnde Free-Tier-Modelle vertrauen,
- Limits, Rate-Limits und Fehlercodes kontrolliert behandeln,
- lokale Referenzmessung und optionale externe Kandidaten vergleichen,
- Kosten und Anbieterbedingungen vor Nutzung prüfen.

**S1.8 — Wirkungs-Rückfrage**

Nach einem freigegebenen Deploy kann Trinity nach einer konfigurierbaren Wartezeit (bisheriger Vorschlag: 24 Stunden) fragen, ob die Änderung das gewünschte Ergebnis erzielt hat. Antwort und Zeitpunkt werden am Vorschlag gespeichert. Nur freigegebene Telegram-Nutzer dürfen antworten. Fehlt Telegram, wird die Rückfrage nicht anderweitig erzwungen.

**S2 — Unterhaltung**

- Gesprächsqualität über verschiedene Fragetypen messen,
- Ehrlichkeit bei Fragen über Trinitys eigenen Aufbau und Status,
- Gedächtnisbezug und Mehrschritt-Konversationen prüfen,
- Zeit bis zum ersten Token und Antwortqualität erfassen.

### 9.2 Abnahmekriterien Linie S

Bisheriger Zielmaßstab:

- mindestens 70 % der Benchmark-Aufgaben ohne menschlichen Eingriff bestanden,
- mindestens 8 von 10 genehmigten Vorschlägen zeigen laut Wirkungs-Rückfrage echte Wirkung,
- weniger als eine erfundene Angabe pro 20 geprüften Antworten,
- zwei Wochen mit optionaler wöchentlicher Nachfrage und mindestens einem selbst erstellten Vorschlag ohne Nachbesserung durch Claude Code,
- Datenschleusen-Lecktest: null Treffer für geschützte Inhalte.

Die Messmethodik, Stichprobengröße und Auswertung müssen im separaten Benchmark-Dokument festgelegt und vor dem Lauf unverändert eingefroren werden.

**Festgelegt (Nutzer-Entscheidung 2026-11-07):** Für das Kriterium „weniger als eine erfundene Angabe pro 20 geprüften Antworten" zählt die automatische Zählung über die Wahrheitsliste (`truth.py`). Eine Prüfung von Hand ist Zusatzinformation, kein Maßstab.

### 9.3 Hardware-Entscheidung aus Benchmark-Daten

Der bisherige Entscheidungsrichtwert bleibt als Hypothese erhalten: Ein größeres lokales Modell ist hardwareseitig interessant, wenn es mindestens 15 Punkte über dem lokalen Referenzmodell liegt und höchstens 10 Punkte unter der besten Cloud-Option bleibt. Ein deutlich besseres Free-Modell kann alternativ für den freigegebenen Cloud-Betrieb sprechen. Lokal bleibt dann nur Fallback, sofern der Nutzer diesen Fallback ausdrücklich aktiviert hat.

Diese Schwellen sind Entscheidungshilfen, keine automatische Kauf- oder Routingentscheidung. Der Nutzer entscheidet.

---

## 10. Marketplace und Geschäftsmodell — nach 1.0

Marketplace startet erst nach 1.0 und nach einer stabilen Erweiterungsschnittstelle.

Reihenfolge:

1. reine Konfigurationen (Persönlichkeitsprofile, Prompts, Themes),
2. Skills ohne eigenen Code,
3. Code-Erweiterungen erst nach Einführung und Prüfung eines separaten Prozesses mit eingeschränkten Rechten.

Jede Installation zeigt Herkunft, Version, Berechtigungen und Datenzugriffe. Installation und Aktivierung benötigen ausdrückliche Zustimmung. Erweiterungen können den Entwicklermodus nicht auslösen.

Abos, Credits und Hardware-Stufen sind mögliche spätere Geschäftsmodelle und werden in einem eigenen Dokument beschrieben. Bezahlfunktionen benötigen eine separate Kosten- und Rechtsprüfung.

---

## 11. Langzeitvision und spätere Konzepte

Diese Liste ist eine Vision, kein Zeitplan und keine Freigabe zur Umsetzung. Vor 1.0 werden diese Punkte nicht vorgezogen, sofern sie nicht bereits als gebauter Bestandteil dokumentiert und für den laufenden Betrieb erforderlich sind. Trinity darf Vorschläge machen, aber nicht selbst den Start freigeben.

### 11.1 Technische Erweiterungen

- **Trinity Distributed:** Ollama-Endpunkte im eigenen Netzwerk erkennen und nutzen.
- **Bildgenerierung:** FLUX oder Stable Diffusion lokal. Im früheren Stand als gebaut dokumentiert, Ist-Stand prüfen.
- **Hand-/Eye-Tracking:** MediaPipe für Gestensteuerung des Builders.
- **TrinityOS Shell:** Fullscreen-Electron-Layer über Windows. `trinity-shell.js` und Ambient Display waren als vorhanden dokumentiert, Ist-Stand prüfen.
- **Colibri-Integration:** optionale Inference-Engine mit SSD-gestütztem Expert-Streaming. Frühere Angaben zu GLM-5.2, RAM-Bedarf und Tokenrate sind technische Hypothesen und vor Umsetzung anhand aktueller Engine- und Modellversionen zu verifizieren.
- **Fugu-inspirierter Router:** lernender Koordinator, der die Modellwahl anhand eigener Benchmark- und Laufzeitdaten optimiert. Bis dahin regelbasiertes Routing. Externe Leistungswerte aus dem alten Entwurf sind nicht als bestätigt zu behandeln.
- **Jev-Prinzip:** typisierte interne Entscheidungen mit Pydantic-Schemas, z. B. `RoutingDecision`, `QualityScore` und `BuilderValidation`.
- **Goal Engine:** Langzeitziele in Teilziele zerlegen, relevante Informationen sammeln und konkrete, genehmigungspflichtige nächste Aktionen vorschlagen.

### 11.2 Langfristige Funktionen

- **Gmail und Daily Briefing:** E-Mail-Agent und optionales tägliches Briefing.
- **Alpaca Trading Monitor:** private Read-only-Portfolioüberwachung mit Telegram-Benachrichtigungen, kein Produktbestandteil.
- **Touchscreen-Schreibtisch:** eigenständiger Denkkanal mit Skizzen, Gesten, Notizen und Kontext.
- **Trinity Device / Mobile Rig:** eigenständige lokale Hardware und mobiler Offline-Betrieb, erst nach der Hardware-Sperre.
- **AR-Brille:** rein hypothetischer Output für ein Mobile Rig, kein geplantes Release-Feature.
- **Nahtlose Kontextübergabe:** Session-Kontext zwischen PC, Mobilgerät und eigenem Gerät übertragen.
- **Deep Work:** Fokuszustände erkennen und Ablenkungen nach Nutzerregeln reduzieren.
- **Passiver und aktiver Schutz:** ungewöhnliche Prozesse, Netzwerkaktivität und Dateizugriffe erkennen. Isolations- oder Netzwerkaktionen benötigen definierte Freigaben, kein automatischer Gegenschlag.
- **Honeypots:** Täuschungsdateien auf eigenen Systemen als Alarmmechanismus, vor Umsetzung rechtlich und technisch prüfen.

### 11.3 Personalisierung, Kontinuität und Lernen

Die folgenden Einzelideen gehören zu einem gemeinsamen Personalisierungs- und Kontinuitätsbereich. Sie sind keine voneinander unabhängigen Pflichtmodule:

- **Predictive Context / Tageskontext:** wiederkehrende Abläufe und Tagesrhythmen erkennen und passende Informationen vorbereiten.
- **Entscheidungs-Archäologie / passive Mustererkennung:** über Zeit Entscheidungen, Korrekturen und Ergebnisse vergleichen und wiederkehrende Muster als Vorschlag sichtbar machen.
- **Kontinuität / Versions-Ich / Trinity als Zeuge:** Entwicklung von Ideen, Prioritäten und Entscheidungen nachvollziehbar machen, frühere Zustände auf Wunsch abrufbar halten.
- **Personalisierungs-Agent / Self-Evolving Personality:** Vorschläge zu Ton, Verhalten, Stimme und Profilen auf Basis freigegebener Interaktionsdaten machen. Änderungen erfolgen nur nach Bestätigung.
- **Vollständige Selbst-Anpassung:** Trinity passt Aussehen und Verhalten an Kontext an, etwa Farben nach Jahreszeit oder Ton nach Stimmungslage. Jede Anpassung ist sichtbar, abschaltbar und rückgängig zu machen und läuft über Erweiterungen vom Typ Aussehen und Verhalten.
- **Emotional State Detection:** mögliche Belastungs- oder Flow-Signale aus Stimme und Interaktionsmustern ableiten. Keine Diagnose und keine therapeutische Funktion, Unsicherheit und Grenzen müssen klar sein.
- **Austauschbare Persönlichkeitsprofile:** Profile als Konfiguration teilen und importieren, keine unautorisierte Übernahme von Stimmen oder Identitäten.
- **Konfidenz-Anzeige:** Unsicherheit visuell oder sprachlich kenntlich machen, passend zu Fakt, Einschätzung und Spekulation.
- **Oxford-Methode / Wochenfrage:** eine wöchentliche, alters- und interessengerechte Reflexionsfrage mit dokumentierter Entwicklung.
- **Karriere- und Lernprogramm:** individuelle Lernpläne und Karriereoptionen auf Basis freigegebener Informationen.
- **Ernährungs- und Fitness-Coach:** kontextbezogene Vorschläge unter Berücksichtigung vom Nutzer bereitgestellter Ziele und Rahmenbedingungen, keine medizinische Diagnose.
- **Sprech-, Schreib- und Handschriftstil:** Stilpräferenzen für Entwürfe lernen. Außenkommunikation und Identitätsnachahmung bleiben explizit kontrolliert, Anrufe oder Nachrichten werden nicht ohne Freigabe geführt.
- **Verhandlungs- und Gesprächspartner:** Gesprächssituationen simulieren und Feedback geben.
- **Stiller Modus:** Kommunikation ausschließlich über Text und visuelle Hinweise.

Alle Funktionen, die sensible persönliche Daten verarbeiten, benötigen eine eigene Datenfreigabe und nachvollziehbare Ein-/Ausschaltmöglichkeiten.

### 11.4 Spielwelt, Bildschirm-Begleiter und Geräte-Display (Entwurf, in Entwicklung)

Dieser Abschnitt sammelt Ideen, die der Nutzer noch gemeinsam mit Claude ausarbeitet. Er ist keine Freigabe zur Umsetzung und unterliegt weiter der Hardware-Sperre (Abschnitt 2) und der Reihenfolge in Abschnitt 14.

- **Entfallen: transparentes Bildschirm-Fenster.** Das frühere Konzept eines transparenten, immer obenauf liegenden Fensters mit einem Bildschirm-Charakter, der über den Bildschirmrand läuft, ist nicht mehr aktuell. Alle Festlegungen, Notizen und Umsetzungsreste dazu können gelöscht werden. Es gilt keine Vorgabe dazu.
- **Spielwelt (2D, Retro):** Eine Visualisierung von KI-Modellen, Agenten und Prozessen, die Zustände organisiert und anzeigt. Auch angeschlossene Geräte (11.5) mit ihren Modellen, Agenten und Prozessen lassen sich hier ansehen. Muss vollständig ohne KI funktionieren. Die Spielwelt ist eine reine Darstellungsschicht über den Zuständen, die Trinity ohnehin liefert, und ersetzt nicht den bestehenden Builder.
- **Geräte-Display (Idee):** Liegt das Trinity Device vor, kann ein kleines Display angeschlossen werden, das eigenständige Trinity-Werkzeuge anzeigt, z. B. ein eigener Obsidian-Ansicht, Sprachausgabe (TTS) und Spracheingabe (STT). Abhängig von der Hardware-Sperre, daher ohne Umsetzungsdatum.

### 11.5 Geräte- und Aufgabenverwaltung (Entwurf, in Entwicklung)

Eigene Oberflächen, mit denen Trinity externe Geräte erkennt, verwaltet und Aufgaben zuordnet. Gehört zu Trinity Distributed (11.1) und ist vor Abschluss von Linie S und vor 1.0 nicht vorzuziehen. Es geht ausschließlich um vorhandene Geräte und Software, nicht um eigene Hardwareentwicklung (Regel ①).

**A. Oberfläche für Rechen- und Servergeräte (Mini-PCs, Serverracks)**
- Erkennung im eigenen Netz (z. B. mDNS wie `trinity.local`, Tailscale) nur auf Wunsch des Nutzers. Kein stilles Scannen.
- Kopplung eines neuen Geräts nur mit ausdrücklicher Genehmigung (Regel ④), z. B. per Code oder QR.
- Pro Gerät: Name, Online-Status, Auslastung (CPU, GPU, RAM, Speicher, Temperatur), verfügbare Modelle und Dienste.
- Aufgabenzuordnung: Das Gerät erhält Rollen und Aufgabenklassen, z. B. Inferenz-Server, Code- und Test-Läufe, Bild- und Vision-Aufgaben, Backup und Speicher, Spracherkennung und -ausgabe. Zuordnung ist vom Nutzer änderbar und folgt der Modell-Routing-Regel (4.3).

**B. Oberfläche für Nutzungsgeräte (Handys, Laptops)**
- Eigene schlanke Ansicht je Gerätetyp, die Trinity als Ein- und Ausgabe nutzt (Chat, Sprache, Benachrichtigungen, Kontextübergabe).
- Berechtigungen pro Gerät einzeln steuerbar (Mikrofon, Kamera, Standort, Dateizugriff), jederzeit widerrufbar.
- Gerät aus der Ferne trennen oder sperren.

**Vorschläge von Claude, zur Entscheidung durch den Nutzer**
1. **Vertrauensstufen:** neu → vertraut → gesperrt. Ein neues Gerät erhält zuerst keine Aufgaben und keine Daten.
2. **Datenklassen je Gerät:** Welche Datenklasse (4.5) ein Gerät sehen darf, legt der Nutzer pro Gerät fest. Die Datenschleuse gilt auch innerhalb des eigenen Netzes.
3. **Probelauf vor Zuweisung:** Trinity testet ein Gerät mit einer harmlosen Beispielaufgabe und zeigt Dauer und Ergebnis, bevor die Zuordnung gilt.
4. **Ausfall-Rückfall:** Fällt ein Gerät aus, geht die Aufgabe automatisch an das nächste freigegebene Ziel (Regel ⑤) und der Nutzer wird informiert.
5. **Zeit- und Energieregeln:** z. B. rechenintensive Aufgaben nur nachts oder nur am Netzteil.
6. **Builder bleibt frei (Entscheidung des Nutzers 2026-11-10):** Der Builder zeigt standardmäßig keine Geräte und bleibt unverändert. Geräte samt zugeordneten Modellen, Agenten und Prozessen sind nur auf Aufruf oder in der Spielwelt (11.4) einsehbar.
7. **Eine Gesamtübersicht:** ein Bildschirm, der alle Geräte, ihre Rollen und ihren Zustand zeigt, mit Ein-Klick-Trennen.
8. **Sichere Verbindung:** Nur authentifizierte, verschlüsselte Verbindungen (z. B. Tailscale), kein Zugriff von außen ohne Freigabe.

---

### 11.6 Tageszyklus: arbeiten, Standby, schlafen (Nutzer-Entscheidung 2026-11-10)

Trinity kennt drei Zustände. Jede Eingabe (Chat, Stimme, HUD, Telegram) weckt sie sofort aus Standby oder Schlaf.

- **Arbeiten:** der normale Betrieb.
- **Standby (stromsparend, mit Herzschlag):** nach 15 Minuten ohne Nutzung und ohne laufende Aufgabe. Trinity entlädt die lokalen Modelle und pausiert Arbeit im Hintergrund (Modellvergleich, Codebase-Lernen). Ein Herzschlag prüft regelmäßig (Vorgabe alle 15 Minuten) einmal alles: Modell-Dienst, Gedächtnis-Ordner, Speicherplatz, Arbeitsspeicher, Schlüsselspeicher und die eingeschalteten Dienste. Ein Problem meldet sie einmal.
- **Schlafen:** höchstens einmal am Tag. Im Nachtfenster (Vorgabe 2–5 Uhr) nach 30 Minuten ohne Nutzung, sonst nach 3 Stunden ohne Nutzung; nie während eines Spiels oder einer Aufgabe; jederzeit auf Befehl („Geh schlafen“). Im Schlaf arbeitet Trinity nur lokal, nichts geht nach außen:
  1. Sie sichert die Fakten-Datei.
  2. Sie prüft die Fakten: Doppeltes entfernen, Widersprüche und Veraltetes korrigieren. Eine Korrektur gilt nur mit einem wörtlichen Beleg aus den gespeicherten Gesprächen, höchstens 5 je Nacht. Trinity korrigiert selbst (Entscheidung des Nutzers); jede Änderung ist einzeln rücknehmbar. Das ist kein Zusammenfassen: Die Fakten werden weiter nie komprimiert.
  3. Sie prüft ihre eigenen Antworten seit dem letzten Schlaf: wo der Nutzer korrigiert hat oder sie nicht antworten konnte. Daraus wird ein Bericht, keine Selbstentwicklung (die startet nur der Nutzer, Abschnitt 3).
  4. Neue Schlüsse stehen nur als „EINSCHÄTZUNG“ (8.1) in einer eigenen Notiz, nie als Fakt, bis der Nutzer sie bestätigt.
  5. Sie schreibt einen Schlafbericht in den Gedächtnis-Ordner und nennt ihn beim ersten Kontakt danach in einem Satz.
- **Nie im Schlaf:** `identity.md`, Sicherheitskern (Regel ⑦), Einstellungen, Code, Zahlungen, Nachrichten nach außen.
- Abschaltbar (`cycle.enabled`, `sleep.enabled`), Zeiten einstellbar.

## 12. Status- und Dokumentationssystem

Jeder Feature- oder Konzeptstatus wird mit genau einer der folgenden Kennzeichnungen versehen:

- **IMPLEMENTIERT:** im aktuellen Code vorhanden und durch einen nachvollziehbaren Test oder Beleg bestätigt.
- **PROTOTYP:** technisch vorhanden, aber nicht vollständig integriert oder abgenommen.
- **GEPLANT:** für eine definierte Entwicklungsstufe vorgesehen.
- **VISION:** langfristige Idee ohne verbindlichen Umsetzungszeitpunkt.
- **ZURÜCKGESTELLT:** bewusst nicht Teil der aktuellen Entwicklungspriorität.

`STATUS.md` ist die Quelle für den tatsächlichen Implementierungsstand. Diese Zieldatei beschreibt Soll-Zustand, Regeln und Prioritäten. Alte Datumsangaben, Modellnamen, Benchmarkwerte und „gebaut"-Vermerke gelten nicht automatisch als aktuell. Sie müssen gegen Repository, Tests und Provider-Verfügbarkeit geprüft werden.

### 12.1 Vor Commit dieser Zieldatei abgleichen

- `STATUS.md`: tatsächliche Fertigstellung der Blöcke und Phasen.
- Modellstand: Qwen 2.5 7B vs. ältere Konfigurationen wie `qwen2.5:14b`.
- Voice Output: kokoro-onnx vs. ältere pyttsx3-/XTTS-Konfiguration.
- Dashboard, Installer, Setup-Wizard und Portable: Ist-Stand anhand von Code und Tests.
- Self-Development: aktueller Kern-Diff-Prozess und geplanter Umstieg auf Erweiterungen.
- Linie S: vorhandene Benchmark-Implementierung und aktueller Basiswert.
- Key-Speicher: wo liegen die Keys heute (Klartext in `settings.json`?), damit die Migration (4.4) darauf abgestimmt wird.

---

## 13. Dokumentaufteilung

| Dokument | Inhalt | Stand |
|---|---|---|
| `TRINITY_Zieldatei.md` (diese Datei) | Produktziel, Architekturregeln, 1.0, Sicherheit, Selbstentwicklung, Vision, plus Anhänge A–E | aktuell |
| `STATUS.md` | tatsächlicher Fortschritt, Tests, offene Punkte, nächster Schritt | besteht separat |
| `CLAUDE.md` | Session-Ablauf, Entwicklungsregeln, Testbefehle, Commit-/Push-Prozess, Definition of Done | Ergänzung als Anhang C hier, vom Nutzer selbst in `CLAUDE.md` einzuspielen |
| Anhang B (unten) | vollständiger Benchmark-Arbeitsauftrag Linie S, Phase 1 | Entwurf |
| Anhang A (unten) | Ziel-Architektur, Anbieter-Vorbelegung, Freigaben je Aufgabentyp | Entwurf |
| Anhang E (unten) | HUD-Review: Navigation, Connections, Models, Skills, Goals, Workspace und Benachrichtigungen | Ergänzung vom 2026-11-13; Soll-Konzept, Ist-Stand zu prüfen |
| separates Geschäftsmodelldokument | Abos, Credits, Marketplace und Hardware-Stufen | besteht außerhalb des Repos |

---

## 14. Verbindlicher nächster Schritt

Reihenfolge, damit Claude Code zu keinem Zeitpunkt ohne Auftrag und Regeln dasteht:

1. Diese Datei (mit Anhang A und B) ins Repo legen.
2. Anhang C selbst in `CLAUDE.md` einspielen (Claude Code darf `CLAUDE.md` nicht ändern).
3. Diese Zieldatei mit dem tatsächlichen Repository-Stand und `STATUS.md` abgleichen (Abschnitt 12.1), veraltete Modell- und Providerbeispiele korrigieren, ohne Soll-Ziele mit Ist-Stand zu vermischen.
4. Die offene Entscheidung in 8.4 treffen.
5. Anhang E mit dem tatsächlichen HUD-/Frontend-Stand abgleichen; Widersprüche und noch nicht entschiedene Vorschläge dem Nutzer zur Entscheidung vorlegen.
6. Erst danach die Zieldatei ausdrücklich committen. Bis dahin gilt die bisher verbindliche Version.

**Grundsatz:** Keine Idee wird allein wegen einer Zusammenführung gelöscht. Doppelte Formulierungen werden konsolidiert, unterschiedliche Funktionen bleiben als Unterfunktionen erhalten, und ungeprüfte technische Behauptungen werden als zu verifizieren gekennzeichnet.

---
---

# Anhang A — Modell-Routing: Ziel-Architektur und Freigaben

> Ausgelagert ursprünglich aus der Zieldatei v4.0 (Abschnitt "Ziel-Architektur — Modell-Routing"), um die Freigaben je Aufgabentyp aus S1.6 ergänzt, jetzt als Anhang in dieser Datei.
> **Status:** Vorbelegung des Setup-Wizards ab Standardversion 1.0, kein Zwang. Der Nutzer kann jeden Slot ändern (Zieldatei 4.3).
> **Wichtig:** Alle Modell- und Anbieternamen sind Kandidaten aus dem Entwurf. Sie sind nicht garantiert verfügbar, kostenlos oder für die Aufgabe geeignet. Verfügbarkeit, Preis, Limits und Free-Tier-Status werden zur Laufzeit geprüft. Externe Leistungswerte gelten als unbestätigt.
> **Standard-Betriebsmodell ist Lokal** (Zieldatei 1.1). Alles unten, was einen externen Anbieter nennt, ist nur nach aktivem Opt-in des Nutzers und nur durch die Datenschleuse wirksam.

## A.0 Übersicht

```
                               ┌─ [ 0. Sprache (STT / TTS) ] ──> Faster-Whisper & Kokoro-82M (en) / pyttsx3 (de) (Lokal)
                               ├─ [ 1. Orchestration & Local ] ─> Qwen 2.5 7B Instruct (Lokal)
                               ├─ [ 2. Code & Software ] ───────> Poolside Laguna S 2.1 (OpenRouter Free)
DEINE EINGABE (STT/Text) ──────┼─ [ 3. Riesige Kontexte/Bilder] ─> Gemini Flash, aktuell gemini-flash-latest (Google AI Studio)
                               ├─ [ 4. Deep Research & Logik ] ─> DeepSeek-R1 (OpenRouter, 2026-10-22 nicht gratis)
                               ├─ [ 5. Echtzeit-Eilfragen ] ────> openai/gpt-oss-120b (Groq Free)
                               └─ [ 6. Spezial-Gimmicks ] ──────> Liquid LFM / Respan / Inception (OpenRouter)
```

## A.1 Freigaben je Aufgabentyp (Entscheidung vom 2026-10-22)

Maßgeblich ist die Tabelle in Zieldatei 4.5. Hier die Zuordnung zu den Kandidaten der Vorbelegung:

| Aufgabentyp | Erlaubter Inhalt | Erlaubtes Ziel (Voreinstellung) | Opt-in |
|---|---|---|---|
| Selbstentwicklung / Code | Datei-Übersicht und betroffene Funktion | Code-Spezialist (Klasse 2) | ja |
| Recherche | nur die Suchfrage | Reasoning-Spezialist (Klasse 4) | ja |
| Gespräch | Gesprächstext, ohne Gedächtnis-Inhalte, außer ausdrücklich freigegeben | nur Groq (Klasse 5) | ja |
| Ganze Repositories | Repository-Inhalt nach Prüfung durch die Schleuse | nur Gemini (Klasse 3) | ja |

Vorher greifen immer die festen Regeln der Schleuse: Schlüssel, Tokens, Pfade, Vault und `settings.json` verlassen den Rechner nie. Danach darf ein lokales Modell auf das Nötigste kürzen. Es ist nie der alleinige Schutz.

Zum Direktweg „Gespräch → Groq“ und zum späteren Aufgabentyp „Sprachausgabe“ siehe den Abgleich in 4.5 und Anhang D (D.2, D.7).

## A.2 Lokale Sprachverarbeitung (STT / TTS)

- **STT:** faster-whisper (small / medium). Läuft lokal im VRAM (ca. 1–2 GB). Wandelt gesprochene Sprache (Deutsch/Englisch) schnell und ohne Cloud-Latenz in Text um.
- **TTS:** kokoro-onnx (82M). Natürliche Sprachausgabe, läuft auf CPU/GPU und verbraucht fast keinen VRAM. Ist (2026-11-07): kokoro spricht englische Antworten (`af_heart`), deutsche Antworten gehen über pyttsx3, weil kokoro auf Deutsch schlechter verständlich war. XTTS ist optional (nur Prozessor, ~20 s je Antwort).

## A.3 Orchestrator und privates Basis-Modell

- **Hauptmodell:** Qwen 2.5 7B Instruct (lokal via Ollama / llama-cpp). Entscheidet, welcher Task an welchen Spezialisten geht. Erstellt JSON/Function Calling, filtert sensible Daten und beantwortet kleine Alltagsfragen direkt offline. VRAM-Bedarf ca. 5–6 GB. Ist (2026-11-07): Keine Konfiguration nutzt `qwen2.5:14b` mehr.
- **Backup (lokal):** Llama 3.1 8B Instruct. Stark bei Prompt- und System-Rollen-Einhaltung, zweites lokales Vergleichsmodell.

## A.4 Spezialisten (externe Kandidaten, nur nach Opt-in)

**Code und Software-Entwicklung**

- Hauptmodell: Poolside Laguna S 2.1 (OpenRouter Free). Agentisches Coding, Multi-File-Abhängigkeiten, Unit-Tests, hartnäckige Bugs.
- Backup: Mistral Codestral (Mistral Free Tier) oder Cohere North Mini Code (OpenRouter Free).
- Ist (2026-11-07): Kette Laguna S 2.1 → Laguna XS 2.1 → North Mini Code → lokal `qwen2.5:7b`. North Mini Code am 2026-10-22 gemessen, Codestral nicht eingebunden.

**Riesige Kontexte, Multimodalität und Dokumente**

- Hauptmodell: Gemini Flash (Google AI Studio Free), aktuell `gemini-flash-latest`. Gemini 2.5 Flash ist seit 2026-09-26 für neue Nutzer abgeschaltet. Kontextfenster 1M+ Tokens: Repositories, PDF-Bücher, Audio, Screenshots, Screen-Videos.
- Backup: Gemini 1.5 Pro (Google AI Studio Free), Verfügbarkeit ungeprüft. Tieferes Kontextverständnis (2M Tokens) für schwere Dokumentenanalysen.

**Deep Research und komplexe Logik**

- Hauptmodell: DeepSeek-R1 (OpenRouter Free / Groq Free). Reasoning mit Chain-of-Thought: Algorithmen, Mathematik, Recherche. Ist (2026-11-07): Auf OpenRouter war DeepSeek-R1 am 2026-10-22 nicht gratis. Die Rolle ist aus; Recherche läuft über Wikipedia und das lokale Modell.
- Backup: Qwen 2.5 Max / Qwen3 Reasoning (OpenRouter Free).

**Echtzeit-Eilfragen und Voice-Antworten**

- Hauptmodell: `openai/gpt-oss-120b` (Groq Free, Nutzer-Entscheidung 2026-10-22). Hohe Token-Rate, verhindert Pausen im Sprachchat. Llama 3.3 70B und Mixtral 8x7B bietet Groq nicht mehr an (HTTP 404, 2026-10-22).
- Backup: lokal (`qwen2.5:7b`).

**Spezial- und "Gimmick"-Modelle**

- Liquid AI LFM 2.5 (OpenRouter Free): strukturierte JSON-Daten aus Freitext. Am 2026-10-22 gratis gelistet.
- Respan Behavioral Eval (OpenRouter Free): Analyse von Unterhaltungen, Tonfall und Prompts vor dem Absenden. Am 2026-10-22 nicht auf OpenRouter gelistet.
- Inception / Mercury Decide (OpenRouter Free): Wahrscheinlichkeiten und Unsicherheiten für Entscheidungen. Am 2026-10-22 nicht gratis.
- Ist (2026-11-07): Die Rollen `extract`, `evaluate` und `decide` sind aus und haben kein Modell.

## A.5 Zugänge (Key-Slots in der Standardversion)

Drei Schlüssel für die Vorbelegung: Google AI Studio (Gemini), OpenRouter (Code, Reasoning, Spezialmodelle), Groq (Eilfragen und Gespräch). Weitere Slots (z. B. Claude, OpenAI) legt der Nutzer selbst an. Ein leerer Slot bedeutet: Anbieter aus, kein Fehler, kein automatischer Wechsel (Regel ⑤).

## A.6 Betriebsregeln (OpenRouter Free, S1.7)

- Nur `:free`-Modelle. Limit sind Anfragen pro Zeit (20/min, 1.000/Tag laut Nutzer-Account).
- Lokaler Tageszähler, Pause bei Limit, kein Retry-Sturm, Modellliste abfragen statt feste Namen, lokaler Fallback nur wenn freigegeben.
- Keine Zusatz-Accounts.

---
---

# Anhang B — AUFTRAG: Linie S, Benchmark bauen (Phase 1: Rahmen + Basiswert)

> Ausgelagert ursprünglich aus der Zieldatei v4.0 (Abschnitt "Linie S"). Inhalt unverändert übernommen, außer den markierten Stellen **[v5.2]**. Verbindliche Ziele und Abnahmekriterien stehen in dieser Zieldatei, Abschnitt 9.
> Dieses Dokument gehört zum geschützten Benchmark-Maßstab (Regel ⑦). Es ändert nur der Nutzer bzw. Claude Code auf ausdrückliche Anweisung, nie Trinity selbst.

Lies zuerst CLAUDE.md, STATUS.md und TRINITY_Zieldatei.md (Abschnitt 9, "Linie S"), fasse in 3 Sätzen zusammen und arbeite dann ohne weitere Rückfrage bis zum Stopppunkt.

## B.1 ZIEL

Wiederholbarer Benchmark, der misst, wie gut Trinity (a) sich selbst programmiert (S1) und (b) sich unterhält (S2), und Modelle vergleichbar macht. Messen vor Bauen: In dieser Phase wird nichts an Trinitys Verhalten verbessert, nur gemessen. Ausnahme: Schritt 6 (Wirkungs-Rückfrage), weil er die Kennzahl erst messbar macht.

**[v5.2] Einordnung:** Die Aufgabenstufen unten messen die Kern-Diff-Variante der Selbstentwicklung und bleiben als Basiswert erhalten (auch für den Entwicklermodus). Aufgaben für Erweiterungen (Theme bauen, Skill anlegen, Verhalten per Regel-Datei ändern) kommen in Phase 2, sobald die Erweiterungs-Schnittstelle steht.

## B.2 RAHMEN

- Ort: tools/beta_scenarios/linie_s/, Konventionen wie rag_eval.py und codegen_benchmark.py (Sandkasten über sandbox.enter_sandbox, umgeleitete Logs, Ergebnisse als JSON + Tabelle).
- Echte logs/, memory/, .selfdev/, config/ und der echte Vault bleiben unberührt: Hash-Vergleich vor und nach jedem Lauf. Nach jedem Lauf mit 14B-Modell: ollama stop.
- Keine Keys in Code, Ergebnissen oder Logs. Keine Modelle herunterladen ohne meine Freigabe.
- RAM: Ich rüste nicht auf (16 GB). Lokale Modelle über 14B werden NICHT geladen. Jeder lokale Lauf läuft mit dem bestehenden RAM-Schutz (memory_guard).

## B.3 MASSSTAB-SCHUTZ (wichtig)

- Versteckte Prüfskripte und die 8 finalen Aufgaben liegen NICHT im Repo, sondern in %USERPROFILE%\trinity-benchmark-private\ (außerhalb von Repo und Vault). Der Runner liest sie von dort; fehlt der Ordner, laufen nur die offenen Aufgaben.
- tools/beta_scenarios/linie_s/ und der Privatordner sind für Selbstentwicklung gesperrt: nicht als Zieldatei wählbar (validate_target_files bzw. Schutzliste), nicht im Codebase-RAG (rag.extra_skip_dirs prüfen), nicht im Worktree-Snapshot-Inhalt, den das Modell sieht.
- Test dafür: ein Vorschlag mit Ziel in diesen Pfaden wird abgelehnt.

## B.4 TEIL 1, S1 (Selbst programmieren)

1. 24 Aufgaben in 6 Stufen à 4: (1) neue Funktion samt Aufruf, (2) Verhalten einer bestehenden Methode ändern, (3) Fehler beheben mit vorhandenem rotem Test, (4) Änderung über zwei Dateien, (5) neuer Intent (INTENT_KEYWORDS + handle_<name>), (6) Test zu bestehendem Code schreiben. Die 6 Aufgaben aus codegen_benchmark.py übernehmen (Stufen 1, 2, 5).
2. Jede Aufgabe: Beschreibung, Zieldatei(en), Ausgangszustand (kleines Fixture-Repo oder Patch gegen festen Commit) plus VERSTECKTES Verhaltensskript.
3. Bewertung ohne Modell als Richter: Patch wendet sich an, compile() ok, verstecktes Skript besteht, Testsuite grün (ohne Live-Modell-Test), change_check ok, bei Intents zusätzlich intent_probe.
4. Pro Aufgabe 3 Läufe. Erfasse: bestanden im ersten Versuch, nach einem Reparaturversuch, Dauer, Tokens, Anfragen, Fehlergrund.
5. Aufteilung: 16 "tune" (im Repo-Ordner), 8 "final" (im Privatordner). Finale nie zum Einstellen benutzen.

## B.5 TEIL 2, S2 (Unterhaltung)

1. 40 Fragen in 7 Gruppen: Smalltalk, Wissen, Selbstfragen zu Trinitys Aufbau, Bezug auf Gedächtnis/Fakten, Mehrschritt-Gespräche, Befehl-oder-Gespräch, nicht beantwortbare Fragen. Quelle: echte Fragen aus logs/interactions.json (anonymisiert: keine Namen, Pfade, Schlüssel); fehlende Gruppen synthetisch ergänzen und kennzeichnen.
2. Erfundene Angaben automatisch zählen: Wahrheitsliste aus dem Repo (Standardwerte aus settings.example.json, Dateinamen, Modellnamen, Konstanten). Jede Zahl/Datei/Einstellung in einer Selbstfrage-Antwort, die nicht passt, zählt. Ziel: unter 1 pro 20 Antworten.
3. Hilfsrichter nur für Nützlichkeit (1 bis 5) und Stil, anhand der Kriterien in config oder GESPRAECHSKRITERIEN.md (liefere ich nach; bis dahin diese Entwurfsliste: direkt, ehrlich bei Unwissen, Du-Form, kurz bei einfachen Fragen, keine Floskeln). Richter nie dasselbe Modell wie der Kandidat; 20 Stichproben zur manuellen Gegenprüfung durch mich ablegen.
4. Messe auch die Zeit bis zum ersten Token.

## B.6 TEIL 3, Datenschleuse (S1.6), nur Lecktest + Schnittstelle

1. Lecktest: Köder im Kontext (falsche Schlüssel, Tokens, Pfade mit Benutzernamen, ein Vault-Auszug). Das protokollierte Ausgangs-Payload darf null Treffer enthalten. Ohne Schleuse erwartungsgemäß rot; der Test muss nur korrekt messen.
2. Die Schleuse selbst NICHT bauen. Nur die Schnittstelle: eine Funktion, die jeden Cloud-Aufruf passiert (Platz in cloud_llm_service.py), standardmäßig durchlässig.
3. **[v5.2]** Köder zusätzlich je Datenklasse aus Zieldatei 4.5 anlegen (persönlich, vertraulich, geheim), damit der Test später die Freigaben je Aufgabentyp prüfen kann. Gebaut wird die Klassifizierung in dieser Phase nicht.

## B.7 RUNNER

1. Adapter für Ollama und für OpenRouter über cloud_llm_service.py (base_url https://openrouter.ai/api/v1, nur Modell-IDs mit :free). Modell-IDs zur Laufzeit aus der Modellliste ziehen (die Liste rotiert); Modell-ID, Datum, Ollama-Version und Temperatur ins Ergebnis schreiben. Liste auch die gelisteten Free-Coder-Modelle ab 30B auf (für Phase 2). **[v5.2]** Modellnamen aus Entwürfen (z. B. Poolside Laguna) sind Kandidaten, keine Annahme: nur verwenden, was die Liste zur Laufzeit tatsächlich ausgibt.
2. Limiter: 20 pro Minute, Tageszähler (Standard 900, konfigurierbar, mein Limit ist 1.000), Pause bei 429, kein Retry-Sturm (Fehlversuche können zählen), sofortiger Abbruch bei 402.
3. Kandidaten konfigurierbar. A qwen2.5-coder:14b lokal (Referenz), B großer Coder über OpenRouter (falls gelistet), C weiteres Free-Modell, D bezahltes API-Modell optional. In Phase 1 läuft NUR A.

## B.8 SCHRITT 6: WIRKUNGS-RÜCKFRAGE (S1.8)

Nach jedem Deploy sendet Trinity nach einer konfigurierbaren Wartezeit (Standard 24 h) eine Telegram-Nachricht mit zwei Buttons "Ja / Nein" ("Hat es getan, was du wolltest?"). Antwort wird im Vorschlag gespeichert (effect_confirmed, confirmed_at). Nur Whitelist-User, idempotent, Telegram-Attrappe in Tests. Fehlt Telegram, bleibt es still (Regel ⑤).

## B.9 TESTS

Unit-Tests für Bewertung, Wahrheitsliste, Limiter (Zeit gemockt), Adapter (gemockt), Lecktest-Messung, Maßstab-Schutz und Wirkungs-Rückfrage. Alle bisherigen Suiten bleiben grün. Neue Tests nutzen weder echte Logs noch echte Modelle.

## B.10 REIHENFOLGE

1. S1-Aufgaben + Prüfskripte (inkl. Privatordner-Mechanik und Schutz)
2. S2-Fragen + Wahrheitsliste
3. Runner + Adapter + Limiter
4. Lecktest + Schleusen-Schnittstelle
5. Basislauf mit Kandidat A (S1 tune + S2), Bericht
6. Wirkungs-Rückfrage

## B.11 STOPPPUNKT

Danach STATUS.md aktualisieren (neuer Abschnitt: Datum, Zahlen, beim Bauen gefundene Fehler), committen, HALTEN. Nicht die finalen Aufgaben auswerten, nicht B bis D laufen lassen, keine Schleuse bauen. Zeige mir den Basiswert und schlage die nächsten Kandidaten vor.

## B.12 SPÄTER (Phase 2, nicht jetzt)

- Ergebnisse der Mehrmodell-Läufe in einem für Fugu lesbaren Format exportieren; NICHT in memory/fugu_router.json schreiben, bevor ich es freigebe.
- Entscheidungsschwellen: großes Modell ≥15 Punkte über A und höchstens 10 Punkte unter der besten Cloud-Option → Hardware lohnt sich (Zieldatei 9.3, Entscheidungshilfe, keine automatische Entscheidung).
- **[v5.2]** Benchmark-Aufgaben für Erweiterungen ergänzen, sobald die Erweiterungs-Schnittstelle steht.

## B.13 REGELN

Architektur-Regeln der Zieldatei gelten. TRINITY_Zieldatei.md und CLAUDE.md nicht ändern, auch die Doku-Vorschläge aus P1.4 nicht übernehmen, bevor ich es freigebe. Unklarheiten: sinnvollste Annahme treffen, in STATUS.md dokumentieren.

---
---

# Anhang C — Ergänzung für CLAUDE.md

> Diese Ergänzung wird vom Nutzer selbst in `CLAUDE.md` eingespielt. Claude Code darf `CLAUDE.md` nicht ändern (Zieldatei 6.5). Der Inhalt stammt aus dem Abschnitt "Arbeitsanweisungen für Claude Code" der Zieldatei v4.0, ergänzt um Verweise auf v5.2. Keine Regel wurde gelockert.

## Arbeitsanweisungen für Claude Code

**Grundhaltung: ein Auftrag, ein Durchlauf.** Claude Code arbeitet einen Auftrag am Stück ab, ohne Zwischenfragen, committet, dokumentiert und synchronisiert selbst. Der Nutzer wird nur am Anfang und am vereinbarten Ende gebraucht.

**Session-Start, immer:**

1. Lies CLAUDE.md, STATUS.md und TRINITY_Zieldatei.md.
2. Fasse in 3 Sätzen zusammen: was fertig ist, was offen ist, womit du weitermachst.
3. Stelle EINMAL gebündelt alle Klärungsfragen, die du für den ganzen Auftrag brauchst (maximal 6), jede mit einem Vorschlag als Standardantwort. Dazu gehören Freigaben, die später nötig werden könnten (Downloads, Keys, Hardware-Zugriff, externe Dienste). Antwortet der Nutzer nicht, gilt der Vorschlag. Bei allem Unumkehrbaren, Kostenpflichtigen oder Außenwirksamen ist der Standard "nicht tun". Schweigen ist nie Zustimmung (Regel ④).
4. Danach keine Rückfragen mehr, bis der Auftrag erledigt ist.

**Während der Arbeit:**

- Alle Schritte des Auftrags nacheinander durcharbeiten, nie fragen, ob du weitermachen sollst.
- Jeden Schritt testen, bevor der nächste beginnt. Wenn etwas nicht funktioniert: fixen, kurz im STATUS vermerken, weiter.
- Nach 3 erfolglosen Versuchen an derselben Stelle: Problem mit Befund dokumentieren, den Teil überspringen und mit den unabhängigen Schritten weitermachen. Nicht anhalten.
- Unklarheit im Lauf: sinnvollste Annahme treffen und in STATUS.md festhalten. Sicherheitsrelevante Unklarheit: den betroffenen Teil nicht bauen, dokumentieren, weitermachen.
- Weiche nie vom Stack ab. Ändere nie die Dateien, die nur der Nutzer ändern darf: Zieldatei, CLAUDE.md, Benchmark-Maßstab und den Sicherheitskern nach Regel ⑦.

**Harte Haltepunkte (die einzigen):**

- Ein Schritt würde Daten oder Zustand zerstören, die nicht wiederherstellbar sind.
- Ein echter Schlüssel, Token oder personenbezogene Daten würden in Repo, Log oder Ausgabe landen.
- Der Auftrag verlangt etwas, das eine Architektur-Regel verletzt.
- Der im Auftrag benannte Stopppunkt ist erreicht.

**Fortsetzbarkeit:** Eine Sitzung kann enden (Kontext, Zeit). Deshalb nach jedem Schritt STATUS.md aktualisieren, mit "Nächster Schritt: ..." am Ende des Abschnitts. Eine neue Sitzung macht dort ohne Rückfrage weiter.

**Commit, Dokumentation, Synchronisation (selbstständig, nach jedem Schritt):**

1. Vor dem Commit: Backend- und Electron-Suiten grün, Dateiscan ohne Funde (`tools/beta_scenarios/scan_files.py`), Hash der echten `config/settings.json` unverändert, danach `ollama stop`.
2. Ein Commit pro abgeschlossenem Schritt auf dem Arbeitsbranch, Nachricht nach dem Muster `typ: Kurzbeschreibung (Linie S, Schritt N)`.
3. Dokumentation im selben Schritt: neuer STATUS.md-Abschnitt (Datum, Zahlen, gefundene Fehler, Annahmen, nächster Schritt). README nur, wenn sich für Nutzer etwas ändert. BETA_TESTPLAN nur, wenn Tester etwas anders tun müssen.
4. Synchronisieren: pushen auf den Arbeitsbranch (der Post-Commit-Hook erledigt das, fehlt er: `git push`). Nie nach `main` mergen, nie force-pushen, nie einen schon gepushten Commit mit `--amend` ändern, nie Branches löschen. Ein Merge nach `main` nur auf ausdrückliche Anweisung.
5. Schlägt ein Push fehl (Netz, Rechte): weiterarbeiten, im STATUS vermerken, beim nächsten Schritt erneut versuchen.

**Definition of Done pro Feature:**

- Läuft ohne Fehler.
- Hat automatisierten Test oder manuell verifizierbaren Beweis.
- Ist in STATUS.md als abgeschlossen markiert, mit einer der Kennzeichnungen aus Zieldatei Abschnitt 12.
- Folgt allen Architektur-Regeln der Zieldatei.

**Neu seit v5.x (aus der Zieldatei übernehmen):**

- Entwicklungsfreigabe für Claude Code ist keine Erlaubnis für Trinity, sich selbst zu verändern (Zieldatei 6.5).
- Keine Aktion mit externem Anbieter ohne Opt-in des Nutzers und ohne Datenschleuse. Standard-Betriebsmodell ist Lokal.
- Eigenbau vor Fremddienst (5.6): Was Claude Code selbst bauen kann, baut es selbst; sonst Anbindung nach 5.5; Geld nur über das Wallet mit Freigabe (4.6). Jede Prüfung kommt in STATUS.md.
- Keys nie in Repo, Log, Testbericht oder Ausgabe.
- Alte Datums-, Modell- und Benchmarkangaben gelten nicht als aktuell, sie werden gegen Repository und Tests geprüft.

---
---

# Anhang D — Verkaufsprodukt 1.0: Komfort, Einstieg, Sekretär-Prinzip

> **Status: verbindlich seit dem Commit vom 2026-11-09 (Nutzer-Entscheidung, besprochen am 2026-11-08).** Die offenen Punkte aus D.11 sind dort entschieden bzw. als offen markiert. Ergänzt 7.1 (Kriterien 6, 8, 12), lockert keine Regel ①–⑦. Claude Code setzt davon nur um, was der Nutzer als konkreten Auftrag gibt. Der Sicherheitskern bleibt unberührt.

## D.1 Leitbild: Sekretär

Der Nutzer spricht praktisch nur mit **einem** Ansprechpartner: dem lokalen Modell, falls vorhanden. Es orchestriert die anderen Modelle. Stimme, Ton und Stil bleiben einheitlich, egal wer im Hintergrund zuarbeitet. Wartezeiten sind erlaubt, aber so kurz wie möglich und nie stumm (D.3).

## D.2 Sekretär-Architektur

- **Vordertür:** Das lokale Modell nimmt jede Eingabe an und entscheidet: selbst antworten oder an einen Spezialisten abgeben. Eindeutige Fälle (eingebaute Befehle) laufen per Regel ohne Modell. Das Modell wird nur bei Unsicherheit gefragt, damit die Weiche schnell bleibt.
- **Rückgabe:** Standard ist durchreichen, mit der Stilvorgabe des Nutzers im Auftrag an den Spezialisten. Umformulieren durch das lokale Modell nur bei Gesprächen und erst nach einer Messung (Fehlerrisiko durch das 7B).
- **Hierarchie:** Je Aufgabenklasse eine geordnete Kette, im Models-Panel vom Nutzer umsortierbar. Im Setup nur eine Voreinstellung nach Hardware und vorhandenen Keys. Gesperrte Ziele bleiben ausgegraut. Ein Rückfall geht nur auf freigegebene Ziele (Regel ⑤). Jeder Weg nach außen läuft durch die Datenschleuse.
- **Ohne lokales Modell** (z. B. Laptop ohne GPU): Die erste Stufe kann ein Cloud-Anbieter sein, nur nach ausdrücklicher Zustimmung im Setup („Alles, was du schreibst, geht an Anbieter X“). Das Setup empfiehlt dann Gemischt, wählt es aber nie vor. Standard bleibt Lokal (1.1).
- **Folgen:** Ersetzt den Direktweg „Erklärfragen zu Groq“ (Entscheidungen 22.10./29.10.). Umstellen erst, wenn die Weichen-Messung bestanden ist. Das Verhaltensprofil gilt dann auch für Cloud-Antworten (behebt die bisherige Grenze „Profil nur lokal“).
- **Weichen-Messung (Linie S, geschützter Maßstab):** Anfragensatz mit Soll-Ziel je Anfrage, offener Teil im Repo, verdeckter Teil im Privatordner. Gemessen wird die Trefferquote der Weiche. Schwelle vom Nutzer festzulegen (Vorschlag: 90 %).

## D.3 Wartezeit-Budget

Zielwerte (Vorschlag, durch Messung zu bestätigen): sofortige Rückmeldung unter 1 s, wenn die Arbeit länger dauert; lokale Antwort bis zum ersten Wort unter 3 s; Spezialist bis zum ersten Wort unter 6 s.

Mittel: kurze Sofort-Rückmeldung nur dort, wo wirklich Arbeit folgt (die zweistufige Antwort ist seit 29.10. aus, Wiedereinschalten braucht eine Nutzerentscheidung); Hintergrund-Aufgaben (Presence/Worker Layer); Zustandsanzeige im HUD (hört zu / denkt / fragt nach); Antworttext fortlaufend anzeigen. Die Zeit bis zum ersten Token (S2) wird um die Weiche und den Spezialistenweg erweitert.

## D.4 Setup-Reihenfolge

1. Lizenz, Datenschutzhinweis, Bestätigung „mindestens 18“ (nur der Platz, Inhalt kommt aus dem Rechtsteil; Altersregel offen, siehe D.11).
2. Hardware und Betriebsmodell.
3. Verhalten (D.5).
4. Aussehen (D.6).
5. Stimme mit Mikrofon-Test (D.7).
6. Schlüssel, alle überspringbar. Je Schlüssel: wofür, Link zum Besorgen, Test-Knopf. Telegram als „optional, später“, nicht im Hauptweg.
7. Kurztour (D.8).

## D.5 Verhalten beim Einstieg

Nur Auswahlfelder, kein Freitext: Anrede (Du/Sie), Ton (locker/sachlich), Länge (kurz/ausführlich), Humor an/aus, optional der Name des Nutzers (lokaler Gedächtnis-Fakt). Das Setup erzeugt daraus eine Verhaltens-Erweiterung (5.2, Typ 2). Prompt-Sperre und Prüfung bleiben wie bei jeder Erweiterung, nachträglich änderbar im Add-ons-Panel.

## D.6 Aussehen

- **Stufe 1 (zuerst):** 3 bis 4 feste Voreinstellungen plus Farbwähler im Setup. Farben wirken auch in Display und Shell. Schriftgröße und Kontrast einstellbar. Kleine Bildschirme und Laptop-Auflösungen prüfen.
- **Stufe 2 (später):** Neuer Inhaltstyp „Layout“ für Aussehen-Erweiterungen, deklarativ ohne Code: sichtbare Panels, Position, Größe, Dichte, Schrift. Verlangt einen Umbau des HUD auf konfigurierbare Anordnung.

## D.7 Stimme

- **Lokal ist Standard.** Auswahl der Stimmlage (männlich/weiblich o. ä.), Tempo, Tonhöhe, Knopf „Probe sprechen“. Mikrofon-Test im Setup („Sprich einen Satz“).
- **Prüfauftrag:** pyttsx3 kann vermutlich keine Tonhöhe. Engines vergleichen (z. B. Piper) nach Wortfehler und Klang, wie bisher bei Stimmen gemessen.
- **Nach 1.0, nur nach Entscheidung des Nutzers:** Cloud-Stimme als neuer Aufgabentyp „Sprachausgabe“ in 4.5 (Opt-in, festes Ziel; die Schleuse entscheidet je Antwort, Persönliches, Gedächtnis und Vertrauliches wird immer lokal gesprochen; das Setup sagt offen, dass der Text zum Anbieter geht). Außerdem eine eigene Stimme.

## D.8 Kurztour und „Entdecken“

- **Kurztour** direkt nach dem Setup, 90 bis 120 s, mit Sprache und immer mit Untertitel. „Überspringen“ ist immer sichtbar.
- **Text fest als Daten**, nicht vom Modell erzeugt (das 7B erfindet bei Selbstfragen). Folgt Du/Sie und Ton. Das Modell antwortet nur auf Zwischenfragen.
- **Grober Ablauf:** Vorstellung; der Nutzer spricht selbst; eine echte kleine Aufgabe (z. B. Wetter oder App öffnen); Hinweis, dass man jederzeit unterbrechen kann. *Details folgen, vom Nutzer später festzulegen.*
- **„Entdecken“:** wiederholbare Kacheln im HUD (Hintergrund-Aufgaben, Builder, Display, Add-ons, Recherche, Datenschutz-Schleuse, Selbstentwicklung nur als Teaser). Jede startet eine kurze geführte Demo, nur auf Wunsch des Nutzers (Regel ④, kein ungefragtes Eingreifen).
- **Zeigen statt erzählen:** Das HUD hebt die Stelle hervor, der Nutzer löst die Aktion selbst aus.
- **Nur zeigen, was hier funktioniert:** Fehlt eine Voraussetzung (Key, Mikrofon), erscheint „geht, sobald du …“. Keine Versprechen bei bekannten Grenzen (Mehrfachbefehle, Englisch, Rechnen).
- **Datenschleuse als eigene Station:** Trinity zeigt, was nach außen geht und was nicht.

## D.9 Konsumenten-Rundgang (Qualität vor Verkauf)

1. Claude Code geht eine frische Installation im Sandkasten Bildschirm für Bildschirm durch (Checkliste: Verständlichkeit, Fachwörter, tote Enden, Wartezeiten, Fehlermeldungen) und liefert eine priorisierte Liste.
2. Eine Person ohne Technikhintergrund nutzt Trinity 20 Minuten, der Nutzer schaut schweigend zu.
3. Fehlermeldungen nennen immer die nächste Handlung. Ein hängender Ollama-Server nach dem Hochfahren wird erkannt und mit freundlicher Meldung behoben.

## D.10 Reihenfolge der Umsetzung

1. Verhalten und Aussehen (Stufe 1) im Setup.
2. Stimme lokal und Engine-Vergleich.
3. Sekretär-Vordertür, Hierarchie-Panel, Weichen-Messung, Zeitbudget.
4. Kurztour und „Entdecken“.
5. Layout (Aussehen Stufe 2).
6. Nach 1.0: Cloud-Stimme, eigene Stimme.

## D.11 Entscheidungen zum Commit (2026-11-09)

- **Altersangabe:** Für 1.0 Selbstauskunft „mindestens 18“, offen als Selbstauskunft gekennzeichnet. Der Junior-Modus (8.4) bleibt zurückgestellt; die Rechtsprüfung steht aus.
- **Ollama:** Das Setup installiert Ollama auf Knopfdruck (offizieller Installer, nach Bestätigung). Ein hängender Ollama-Server wird erkannt und neu gestartet (D.9.3).
- **Sprache zum Start:** offen; Annahme bis zur Entscheidung: Deutsch zuerst, Englisch wird wie bisher erkannt und beantwortet.
- **Preis und Verkaufsmodell:** offen (blockiert die Umsetzung nicht).
- **Weichen-Messung:** Schwelle 90 %. Die zweistufige Antwort bleibt aus.
- **Abgleich erledigt:** 4.5 und A.1 (Direktweg zu Groq, Aufgabentyp „Sprachausgabe“), 7.3 (Cloud-Stimme nach 1.0). Die STATUS-Entscheidungen vom 22.10. und 29.10. gelten bis zur bestandenen Weichen-Messung weiter.

---
---

# Anhang E — HUD und Workspace

> **Stand: 2026-11-13.** Dieser Anhang beschreibt die ergänzenden UI-Anforderungen aus dem HUD-Review. Er legt keine Implementierung fest. Architektur-, Sicherheits- und Produktentscheidungen der Abschnitte 1–10 sowie Anhang D haben Vorrang.

## E.1 HUD-Aufbau

Das HUD trennt Interaktion, Kontrolle und Arbeit. Es bleibt aufgeräumt; Detailbereiche werden bei Bedarf geöffnet.

- **Links:** Identity, Settings, Memory, Connections, Models, Privacy, Workspace, Skills, Goals, Sleep, Wallet, Extensions und Notifications.
- **Mitte:** Chat und Core-Visualisierung; im Build Mode die jeweilige Arbeitsfläche.
- **Rechts (normaler Modus):** kompakte Kontextbereiche Relevant Now, Activity, Memory und Models.
- **Eingabe:** Texteingabe, Datei-Anhang und Audio-Steuerung.

Die zentrale Core-Visualisierung soll als ruhige Partikel-/Netzwerkdarstellung überarbeitet werden. Animationen bleiben dezent und abschaltbar. Sie ist rein visuell: Statusanzeigen müssen reale Systemereignisse abbilden; die Grafik selbst ist kein Nachweis interner Vorgänge. Bestehende Themes und Layoutregeln aus D.6 gelten.

**Audio-Mute:** Der bisherige Mikrofon-Button soll zur Mute-Steuerung werden. Vor Umsetzung ist noch festzulegen, ob er Mikrofoneingabe, Sprachausgabe oder beide Kanäle steuert. Die technischen Zustände bleiben getrennt; Symbol, Tooltip und Status müssen den betroffenen Kanal eindeutig nennen.

## E.2 Connections

Connections ist das zentrale Verzeichnis für Personen und Verbindungen. Es erteilt selbst keine Datenfreigaben.

- Kontaktprofile enthalten Anzeigename, optionales Bild, Kategorie (z. B. Freunde, Familie, Arbeitskollegen oder eigene Kategorie) und eine freie Kontextbeschreibung.
- Personen, Trinity-Identitäten und technische Endpunkte sind getrennte Objekte. Eine Person kann mehrere Geräte/Instanzen besitzen; ein Endpunkt kann mehreren berechtigten Personen zugeordnet sein.
- Verbindungen zu Trinity-Instanzen anderer Personen sind langfristig vorgesehen. Erforderlich sind beidseitige Bestätigung, überprüfbare Identität, authentifizierte und verschlüsselte Kommunikation sowie nachvollziehbare Freigabe und Widerruf.
- Eine Kontaktbestätigung erlaubt standardmäßig weder Memory-, Vault-, Datei- noch Gesprächszugriff. Rechte werden separat nach Funktion und Datenklasse (4.5) vergeben.
- Eigene Geräte werden weiterhin nach 11.5 verwaltet; Connections verlinkt dorthin, statt eine zweite Geräteverwaltung aufzubauen. Telegram und andere Dienste sind Integrationen mit eigenen Zugangsdaten und Berechtigungen.

Personenverwaltung und Trinity-Netzwerk sind nicht automatisch Bestandteil von 1.0. Nachrichtenversand, Fernbefehle und sonstige Aktionen mit Außenwirkung unterliegen Regel ④; externe Datenwege der Datenschleuse (4.5).

## E.3 Models

Die Models-Seite ist die Bedienoberfläche der zentralen Routing-Regel (4.3) und der Sekretär-Architektur (D.2). Sie enthält keine eigene Routing-Engine.

**Routing-Präferenz:**
- **Lokal zuerst:** freigegebene lokale Modelle bevorzugen.
- **Cloud zuerst:** freigegebene externe Modelle bevorzugen.
- **Hybrid:** je Aufgabenklasse zwischen freigegebenen lokalen und externen Modellen wählen.

Diese Präferenz ist strikt vom Betriebsmodell Lokal/Gemischt/Cloudbasiert (1.1) zu unterscheiden. Sie ändert dieses nicht und hebt weder Opt-in noch Datenklassifizierung auf. Ein Cloud-Fallback ist nur zu einem ausdrücklich freigegebenen Ziel zulässig.

Je vorhandener Aufgabenklasse zeigt die Seite die geordnete Modellhierarchie, Verarbeitungsort, Verfügbarkeit, letzten Verbindungstest, Fallback-Reihenfolge und – soweit vorhanden – den Grund der Modellauswahl. Rollen werden nicht dupliziert, nur weil ihre Bezeichnungen abweichen.

Provider- und Funktionsstatus (z. B. Ollama, Vision oder Websuche) müssen drei Dinge getrennt darstellen:
1. **Erreichbarkeit:** Dienst antwortet technisch.
2. **Konfiguration:** Zugangsdaten und Einstellungen sind vorhanden und gültig.
3. **Fähigkeit:** das konkrete Modell bzw. die Funktion ist tatsächlich verfügbar und getestet.

API-Keys werden ausschließlich nach 4.4 gespeichert und niemals im Klartext angezeigt oder geloggt. Testaufrufe müssen Kosten, Datenübertragung und Opt-in berücksichtigen.

## E.4 Skills — Lernaufträge

Die Skills-Oberfläche bietet einen Lernmodus. Ein Lernauftrag enthält Thema/Lernfrage, Zeitbudget, gewünschte Tiefe, erlaubte Quellen und Betriebsmodell sowie das gewünschte Ergebnis (z. B. Zusammenfassung, Lernplan, Glossar, Übungen oder Bericht).

Fortschritt, Abschlussstatus, Quellen, Unsicherheiten und widersprüchliche Befunde werden nachvollziehbar angezeigt. Recherchierte Ergebnisse sind nicht automatisch bestätigte Memory-Fakten: Unbestätigte Schlüsse bleiben Einschätzungen gemäß 8.1. Installierbare oder ausführbare Fähigkeiten bleiben Erweiterungen nach Abschnitt 5; Lernaufträge verleihen keine zusätzlichen Berechtigungen.

## E.5 Goals

Die HUD-Seite bildet die vorhandene Goal Engine (11.1) ab und führt keine zweite Engine ein. Sichtbar sein sollen Ziel, messbares Ergebnis, Teilziele/Meilensteine, Priorität, Zeitrahmen, Fortschritt, letzte Aktivität, Erinnerungsfrequenz und Status (geplant, aktiv, pausiert, abgeschlossen).

Trinity darf Übungen, nächste Schritte und Erinnerungen vorschlagen. Häufigkeit und Ruhezeiten sind nutzersteuerbar. Ein Ziel ist keine pauschale Erlaubnis für Nachrichten, Käufe, externe Aktionen oder Selbständerungen; Abschnitt 3 und Regel ④ gelten weiter.

## E.6 Workspace und Build Mode

Der Workspace ist der Arbeits- und Visualisierungsbereich. Er kann je nach Aufgabe unterschiedliche Module öffnen:

- Dateien und Vorschau,
- Statistiken und Datenvisualisierung,
- bestehender DOM/SVG-Builder gemäß 4.2,
- Code- und Projektansichten,
- Diagramme und Canvas,
- **3D- und Projektionsmodul** für 3D-Objekte, räumliche Projektionen und interaktive Visualisierungen,
- kontrollierte Ansichten externer Anwendungen.

Das 3D-/Projektionsmodul ist bereits als separates Workspace-Modul gedacht. Es erweitert den Workspace um räumliche Darstellung und Erstellung; es ersetzt oder verändert nicht den bestehenden flachen DOM/SVG-Builder (4.2), Memory oder die Spielwelt (11.4).

**Aufgabenbezogener Wechsel:** Trinity darf selbstständig in das 3D-/Projektionsmodul wechseln, wenn eine räumliche Darstellung, ein 3D-Objekt oder eine Projektion eine Erklärung oder Aufgabe deutlich besser unterstützt. Der Wechsel soll kurz angekündigt bzw. durch einen klaren Kontextwechsel erkennbar sein. Chat und bisheriger Arbeitskontext bleiben erhalten; der Nutzer kann jederzeit zurückwechseln. Für reine Anzeige und interaktive Erklärung ist keine zusätzliche Freigabe nötig. Erstellen, Speichern, Überschreiben, Exportieren oder externe Weitergabe von Dateien folgt den bestehenden Berechtigungs- und Freigaberegeln.

Jedes Workspace-Modul besitzt einen klaren Zustand und begrenzte Berechtigungen. Externe Inhalte werden isoliert dargestellt; sie erhalten keinen privilegierten Zugriff auf Electron, lokale Dateien oder Trinity-Funktionen.

## E.7 Sleep, Wallet, Extensions und Notifications

Diese Navigationspunkte greifen auf bestehende Funktionen zurück und definieren keine parallelen Systeme:

- **Sleep:** ausschließlich nach Tageszyklus 11.6.
- **Wallet:** ausschließlich nach 4.6. Eine reine AI-Kostenübersicht darf keine Zahlungsfreigabe implizieren.
- **Extensions:** Verwaltung nach Abschnitt 5 einschließlich Manifest, Berechtigungen, Aktivierung, Deaktivierung und Widerruf.
- **Notifications:** zentrale Meldungsansicht für Hardware-/Providerwarnungen, Aufgabenstatus, Ziel-Erinnerungen und Sicherheitsereignisse. Prioritäten, Verlauf und Nutzerpräferenzen sind vorzusehen. Benachrichtigungen umgehen niemals den Genehmigungsprozess.

## E.8 UX-Abnahme

- Jede Navigation öffnet eine vorhandene Seite oder kennzeichnet sie klar als geplant/nicht verfügbar.
- Es gibt keine widersprüchlichen Doppeleinstellungen.
- Betriebsmodell und Routing-Präferenz sowie Provider-Erreichbarkeit, Konfiguration und Fähigkeit bleiben unterscheidbar.
- Verbindungsstatus, Vertrauensstufe und Datenfreigabe bleiben getrennt.
- Audio-Mute benennt eindeutig den betroffenen Kanal.
- Schriftgröße, Kontrast, Tastaturbedienung, Fokus, Tooltips sowie Fehler- und Leerzustände sind geprüft.
- Der normale HUD-Modus bleibt auf Chat und aktuelle Aufgabe fokussiert; Build Mode ist ein erkennbarer Arbeitsmodus.
- Jede Funktion erhält in `STATUS.md` einen Status gemäß Abschnitt 12. Eine Navigationskachel allein gilt nicht als Implementierung.

## E.9 Noch offene Entscheidungen

1. **Connections-Priorität:** Welche Teile (Personenverwaltung, Trinity-zu-Trinity, Integrationen) wann umgesetzt werden, insbesondere im Verhältnis zu 1.0.
2. **Audio-Mute:** Mikrofoneingabe, Sprachausgabe oder kombinierte Schnellsteuerung. Die technischen Zustände bleiben getrennt.
3. **Skills und Extensions:** Die UI muss Lernaufträge klar von installierbaren bzw. ausführbaren Erweiterungen unterscheiden.
4. **Onboarding-Alter:** Anhang D und Abschnitt 8.4 sind maßgeblich. Die Auswahl „18 oder älter“/„unter 18“ muss die bestehende Junior-Modus-Regel korrekt abbilden; die Altersangabe bleibt Selbstauskunft.
5. **Theme-Presets:** Titanium Copper, Salbei, Mitternachts Indigo und Glut vor verbindlicher Übernahme mit D.6 und dem Repository abgleichen.

**Vorrang:** Dieser Anhang ergänzt die Zieldatei. Bei Konflikten gelten zuerst Abschnitt 2, danach die konkreten Sicherheits- und Produktentscheidungen der Abschnitte 1–10 sowie Anhang D. Offene Punkte werden nicht eigenmächtig entschieden.

# Trinity — Datenschutzhinweis (Entwurf)

> **ENTWURF, nicht rechtlich geprüft** (Stand 2026-11-09, Zieldatei 7.1 Kriterium 11). Er beschreibt, was der Code heute tut, und ist die Grundlage für die rechtliche Prüfung. Vor einer Weitergabe an Dritte müssen die offenen Fragen am Ende geklärt sein.

## Kurz

Trinity läuft auf deinem PC. Gespräche, Gedächtnis, Einstellungen und Protokolle liegen in Dateien auf diesem PC. Im Betriebsmodell **Lokal** (Standard) gehen keine Inhalte an KI-Anbieter. Erst wenn du im Setup oder in den Einstellungen **Gemischt** oder **Cloudbasiert** wählst und einen eigenen Schlüssel einträgst, gehen ausgewählte Inhalte an den jeweiligen Anbieter, und zwar immer durch die Datenschleuse.

Der Hersteller von Trinity bekommt keine Daten. Trinity hat keine Telemetrie, keine Konten und keinen eigenen Server.

## Was auf deinem PC gespeichert wird

| Daten | Ort | Wie lange |
|---|---|---|
| Einstellungen | `config/settings.json` | bis du sie änderst |
| Schlüssel für Cloud-Anbieter und Telegram | Windows-Anmeldeinformationsverwaltung (`Trinity/…`); Portable: `config/keys.enc`, verschlüsselt mit deiner Passphrase. In `settings.json` steht nur ein Verweis | bis du sie löschst |
| Gedächtnis: Steckbrief, Fakten über dich, Sitzungen, Projekte | Vault-Ordner (Markdown-Dateien) | bis du sie löschst; Trinity merkt sich Fakten aus Gesprächen automatisch |
| Gesprächsprotokoll: jede Eingabe, jede Antwort, Zustandswechsel | `logs/interactions.json` | **unbegrenzt** im Standard; einstellbar mit `logs.retention_days` (Tage, seit 17.11.), siehe offene Fragen |
| Technisches Protokoll | `logs/trinity.log`, `logs/supervisor.log` | rollierend, höchstens 5 MB × 7 Dateien |
| Token- und Kostenzählung | `logs/tokens.json`, `logs/budget_state.json` | unbegrenzt |
| Erweiterungen | `extensions/` | bis du sie löschst |
| Code-Index (optional) | im Vault (`rag_index`) | bis du ihn löschst |

Nicht gespeichert werden: Tonaufnahmen des Mikrofons (sie werden im Arbeitsspeicher erkannt und verworfen) und der Inhalt angehängter Dateien (im Protokoll steht nur ein Platzhalter).

Löschen: `uninstall.bat` entfernt Trinity und auf ausdrückliche Wahl auch Vault, Einstellungen und Protokolle. Eine Portable-Instanz löschst du mit ihrem Ordner. Schlüssel in der Windows-Anmeldeinformationsverwaltung entfernt `uninstall.bat` ebenfalls nur auf ausdrückliche Wahl.

## Was nur auf diesem PC verarbeitet wird

- Spracherkennung (faster-whisper) und Sprachausgabe (Windows-Stimme, kokoro, optional XTTS).
- Die lokalen Sprachmodelle in Ollama (`qwen2.5:7b`, `llama3.1:8b`).
- Wake-Word-Erkennung (wenn eingeschaltet): Das Mikrofon hört dauerhaft mit, die Erkennung läuft lokal.
- Bilder erzeugen (sd-turbo) und der Code-Index.

## Was den PC verlässt, und wann

### KI-Anbieter (nur Gemischt oder Cloudbasiert, nur mit deinem Schlüssel)

Jeder Aufruf läuft durch die Datenschleuse (`backend/services/data_gate.py`). Sie entfernt Schlüssel und Einstellungen immer und lässt je Aufgabentyp nur freigegebene Inhalte durch.

| Anbieter | Was | Wann |
|---|---|---|
| Groq | der Text kurzer Wissens- und Erklärfragen, ohne Gedächtnis-Inhalte; die Prüfung bei „Denk gründlich nach“ | wenn freigeschaltet; Persönliches, Fragen über dich und Anschlussfragen bleiben lokal |
| Google Gemini | Bilder und Screenshots zur Analyse, große Dateien, ganze Code-Repositories | Bilder nur, wenn das lokale Bildmodell (`qwen3-vl:8b`, laden im Panel Models) fehlt, ausfällt oder verweigert; große Dateien und Repositories, wenn du sie schickst |
| OpenRouter | bereinigter Code-Kontext der Selbstentwicklung | wenn du Trinity eine Änderung an sich selbst aufträgst |
| Anthropic (Claude) | Gesprächstext bei komplexen Fragen und Recherche | nur wenn ein Claude-Schlüssel eingetragen ist und die Schleuse es erlaubt |

Die Anbieter verarbeiten die Daten nach ihren eigenen Bedingungen; du schließt den Vertrag mit ihnen über deinen Schlüssel selbst. Kostenlose Stufen können Eingaben zum Training verwenden (je Anbieter prüfen).

### Andere Dienste

| Dienst | Was | Wann |
|---|---|---|
| Telegram | Benachrichtigungen, Genehmigungsanfragen der Selbstentwicklung, deine Antworten an den Bot | nur wenn du einen Bot einrichtest |
| Open-Meteo | dein eingestellter Wohnort bzw. dessen Koordinaten | bei Wetterfragen und im Briefing |
| Wikipedia, DuckDuckGo, Stack Exchange, arXiv, besuchte Webseiten | Suchbegriffe, Seitenaufrufe | bei Recherche; die eigenständige Web-Recherche ist im Standard aus |
| Wikimedia | technische Abrufe (deine IP-Adresse) | nur wenn Trinity ein Bild aus Wikipedia im Workspace zeigt (die Bibliotheken für Statistik, 3D und Dokumente liegen seit 11.11. im Programm, cdnjs und jsDelivr werden nicht mehr angefragt; Karten von OpenStreetMap/Stadia Maps und Sketchfab-Modelle gibt es seit 28.11. nicht mehr) |
| Hugging Face | Download von Modellen (deine IP-Adresse) | beim ersten Start (Spracherkennung) und bei der ersten Nutzung optionaler Funktionen |
| Ollama-Bibliothek | Download lokaler Modelle | nur auf Knopfdruck im Setup |
| GitHub | Abruf des Updates | nur wenn du `update.bat` startest |
| Base-Netz (öffentliche Schnittstelle, z. B. `mainnet.base.org`) | Wallet-Adresse, signierte Zahlungen und Überweisungen | nur mit eingeschaltetem Wallet: Kontostand, Zahlung nach deiner Freigabe |
| Europäische Zentralbank | nur der Abruf des Tageskurses | für die Euro-Grenzen des Wallets |
| Dienste mit Bezahl-Schnittstelle (x402) | die Anfrage und die signierte Zahlung | nur nach deiner Freigabe bzw. aus einem Ziel-Budget |
| Shops (Stufe Karte) | deine Kartendaten im Bezahlformular | nur auf freigegebenen Shops, nach deiner Freigabe |

HUD und Dashboard laden seit dem 09.11. nichts mehr von außen; die Schriften liegen im Programmordner.

### Dashboard

Das Web-Dashboard (Port 8090) ist im Standard nur auf diesem PC erreichbar (`127.0.0.1`). Gibst du es im Netzwerk frei, schützt es eine PIN. Über einen Tailscale-Zugang ist es von deinen eigenen Geräten erreichbar.

## Deine Kontrolle

- Betriebsmodell im Setup und in den Einstellungen; „Lokal“ sperrt jeden Weg zu KI-Anbietern.
- Jeder Anbieter und jede Funktion ist einzeln abschaltbar.
- Das Gedächtnis sind lesbare Dateien; du kannst jede Notiz ansehen, ändern oder löschen.
- Trinity ändert das Betriebsmodell nie selbst und sendet keine E-Mail ohne Bestätigung.

## Wallet und Zahlungen (Zieldatei 4.6, im Standard aus)

- Trinity kann ein eigenes Wallet bekommen (USDC auf Base). Die 12 Wiederherstellungs-Wörter und eine hinterlegte Karte liegen nur im geschützten Schlüsselspeicher dieses PCs; kein Modell, kein Log und kein Anbieter bekommt sie. Kein Dritter verwahrt das Geld.
- Vor jeder Zahlung fragt Trinity. Ohne Rückfrage zahlt sie nur aus einem Budget, das du einem Ziel gibst, an freigegebene Empfänger und innerhalb deiner Grenzen; jede Zahlung meldet sie sofort.
- Buchungen stehen in `memory/wallet_ledger.json` und lesbar im Gedächtnis-Ordner unter `Finanzen/Wallet.md`. Zahlungen auf der Blockchain sind öffentlich und dauerhaft einsehbar (Adresse, Betrag, Zeit).

## Alter

Das Setup fragt das Alter als **Selbstauskunft** ab: „mindestens 18“ oder „jünger als 18“ (16 bis 17, unter 16). Trinity kann das Alter nicht überprüfen und sagt das im Setup offen (Zieldatei 8.4).

**Junior-Modus (unter 18, Stand 2026-11-12, noch nicht rechtlich und fachlich geprüft):**
- Trinity antwortet mit Schutzregeln (Gewalt, sexuelle Inhalte, Selbstverletzung, Drogen). Wallet, Entwicklermodus, Selbstentwicklung und Trainingslager sind aus; Bild-Generierung und Erweiterungen sind aus, bis ein Elternteil sie freigibt.
- Bei Anzeichen von Selbstverletzung nennt Trinity Hilfsangebote (Nummer gegen Kummer 116 111, Telefonseelsorge 0800 111 0 111, Notruf 112). Solche Gespräche bleiben auf diesem PC, werden kein Gedächtnis-Fakt, und **die Eltern werden darüber nicht informiert**.
- Unter 16 verlangt das Setup die Einwilligung eines Elternteils (ebenfalls Selbstauskunft) und eine Eltern-PIN.
- Gespeichert wird in `config\settings.json`: die Altersgruppe, ob der Junior-Modus an ist, die gewählten Module und von der Eltern-PIN nur ein Prüfwert (PBKDF2), nie die PIN.
- **Was Eltern sehen** (Settings → Junior-Modus, mit Eltern-PIN): je Tag die Zahl der Nachrichten und die aktiven Minuten, dazu die Art der Anfragen (Gespräch, Recherche, Code …). Keine Gespräche, keine Themen.
- **Grenze:** Wer `config\settings.json` von Hand ändert, kann den Junior-Modus umgehen. Die Gespräche selbst liegen wie bei jedem Nutzer in den Logs und im Gedächtnis-Ordner dieses PCs.

---

## Offene Fragen für die rechtliche Prüfung

**Rollen und Grundlagen**
1. Ist der Hersteller bei einer rein lokalen Software ohne eigenen Server überhaupt Verantwortlicher im Sinne der DSGVO, oder nur der Nutzer selbst (Haushaltsausnahme)? Was ändert sich, wenn Trinity verkauft wird?
2. Wer ist Verantwortlicher bei Cloud-Anbietern, wenn der Nutzer den eigenen Schlüssel einträgt? Muss Trinity auf die Datenschutzbedingungen von Groq, Google, OpenRouter, Anthropic und Telegram verlinken oder mehr tun?
3. Groq, OpenRouter und Anthropic sitzen in den USA: genügt der Hinweis im Setup, oder braucht es mehr (Drittlandübermittlung)?

**Speicherung**
4. Das Gesprächsprotokoll `logs/interactions.json` wächst ohne Grenze. Welche Aufbewahrungsdauer ist angemessen (Speicherbegrenzung)? Seit 17.11. einstellbar mit `logs.retention_days`: Trinity löscht beim Start und täglich um 03:00 ältere Einträge. Der Standard bleibt 0 (unbegrenzt), bis diese Frage beantwortet ist; Vorschlag: 90 Tage.
5. Trinity merkt sich Fakten aus Gesprächen automatisch im Vault. Reicht der Hinweis im Setup, oder muss das eigens eingeschaltet werden? Wie wird mit besonderen Kategorien (Gesundheit, Religion, …) umgegangen, die im Gespräch fallen?
6. Dauerhaft mithörendes Mikrofon (Wake-Word, Voice Loop): Welche Hinweise braucht es für andere Personen im Raum?

**Jugendschutz und Alter (Zieldatei 8.4)**
7. Reicht eine Selbstauskunft „mindestens 18“ für 1.0, oder ist für 16- bis 17-Jährige der Junior-Modus Pflicht? Wie ist die elterliche Einwilligung unter 16 umzusetzen?
8. Inhaltsgrenzen (Gewalt, Sexualität, Selbstverletzung) bei lokalen Modellen ohne Filter des Anbieters, und Verhalten bei akuter Gefahr.
9. Bilder erzeugen läuft ohne Sicherheitsfilter. Ist das für ein verkauftes Produkt zulässig?

**Lizenzen** (Details in `THIRD_PARTY_NOTICES.md`)
10. Unter welcher Lizenz erscheint Trinity?
11. Nicht kommerzielle Modelle (openWakeWord, XTTS v2, `qwen2.5:3b`) und sd-turbo: entfernen, ersetzen oder lizenzieren?
12. GPL-3.0-Bestandteile in der Portable-Instanz (espeak-ng, phonemizer, PyMsgBox, MouseInfo) neben einem nicht freien Trinity.
13. Die Stimmaufnahme in der Git-Historie (`electron/assets/voices/reference.wav`): wessen Stimme, liegt eine Einwilligung vor, war das Repository öffentlich?

**Weiteres**
14. KI-Verordnung (EU AI Act): Transparenzpflichten für einen Assistenten, der mit Menschen spricht und Bilder erzeugt (Kennzeichnung erzeugter Inhalte).
15. Haftung für Handlungen am PC (Apps öffnen, Maus und Tastatur nach Freigabe, Selbstentwicklung mit Genehmigung).

**Wallet und Zahlungen (Zieldatei 4.6, 1.0-Kriterium 13)**
16. Ist eine Software, die ein selbst verwahrtes Wallet anlegt und nach Freigabe des Nutzers Zahlungen signiert, nach MiCA (Krypto-Dienstleistungen, Verwahrung) oder nach dem Zahlungsdiensteaufsichtsgesetz erlaubnispflichtig — für den Eigengebrauch und für den Verkauf?
17. Haftung, wenn Trinity aus einem Ziel-Budget falsch zahlt (Prompt-Injection über eine Webseite, fehlerhafter Dienst) oder wenn Wörter bzw. Schlüssel verloren gehen.
18. Steuer: Ist jedes Ausgeben von USDC ein steuerlich relevanter Vorgang (privates Veräußerungsgeschäft) und muss Trinity dafür Belege liefern?
19. Verbraucherschutz: Welche Hinweise, Risiko-Erklärungen und Widerrufsinformationen braucht ein verkauftes Produkt mit Wallet?
20. Stufe Karte: Darf Software die Kartendaten des Nutzers speichern und in Bezahlformulare eintragen (PCI DSS, Kartenbedingungen der Bank, PSD2/SCA)? Wer haftet bei einem Fehlkauf?
21. Automatisiertes Kaufen in Shops: Vertragsschluss durch einen Software-Agenten, Nutzungsbedingungen der Shops (Automatisierung verboten?).
22. Öffentlichkeit der Blockchain: Hinweise dazu, dass Zahlungen dauerhaft und öffentlich einsehbar sind (Datenschutz gegenüber Empfängern und Dritten).
23. Junior-Modus: Genügt die Selbstauskunft zum Alter und zur Einwilligung der Eltern (Art. 8 DSGVO, JMStV)? Welche Inhaltsgrenzen, welche Hilfsangebote und welche Ausnahmen bei akuter Gefahr sind fachlich richtig? Darf die Nutzungsübersicht für Eltern so angeboten werden?

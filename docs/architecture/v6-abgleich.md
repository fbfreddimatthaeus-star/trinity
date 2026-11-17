# Abgleich Zieldatei v6.0 mit Repository und STATUS

> **Status: abgeschlossen** (Claude Code, 2026-11-16 und 2026-11-17, Zieldatei v6.0 Abschnitt 14, Schritte 1 bis 3).
> Grundlage: der Entwurf `TRINITY_Zieldatei.md` v6.0 im Arbeitsbaum (nicht committet), die committete Fassung v5.4 (`git show 3c1e6d9:TRINITY_Zieldatei.md`) und `STATUS.md` auf Stand `3c1e6d9`.
> v6.0 ist seit 2026-11-17 freigegeben und verbindlich. Die Textblöcke unten sind eingefügt; das Dokument bleibt als Beleg des Abgleichs.
>
> **Nachtrag 2026-11-16:** Der Nutzer hat OE-1 bis OE-4, OE-6 und OE-7 entschieden und das Einfügen erlaubt. Die Blöcke A bis K und der 22.1-Text stehen jetzt im Arbeitsbaum von `TRINITY_Zieldatei.md`; committet wird die Datei vom Nutzer (Regel ⑦). Die Anhänge liegen unter `docs/`. OE-5 (Stack-Tabelle 4.2) und OE-8, OE-10, OE-11, OE-13 bis OE-15 blieben zunächst offen.
>
> **Nachtrag 2026-11-17:** Der Nutzer hat `TRINITY_Zieldatei.md` committet (92f8bc0) und v6.0 freigegeben. OE-13 hat der Nutzer selbst entschieden, OE-5, OE-8, OE-10, OE-11, OE-14 und OE-15 hat der Nutzer an Claude Code abgegeben („entscheide du“). Die Entscheidungen stehen in Teil 6; keine OE ist mehr offen. 4.2 ist auf den Stand aus Teil 5 gebracht, 18.5 nennt die Audit-Regel aus OE-13.

## 1. Kurzfassung

- v6.0 baut auf **v5.1** auf (Kopf Zeile 8, Abschnitt 25), committet und verbindlich ist aber **v5.4**. Dadurch fehlen in v6.0 alle Festlegungen aus v5.2 bis v5.4, darunter Wallet (4.6), Fremdprogramme (5.5), Eigenbau vor Fremddienst (5.6), Kriterium 13, Tageszyklus (11.6) und die Anhänge A bis E. Für mehrere davon gibt es schon Code (Teil 4). Nach dem Grundsatz in v6.0 Abschnitt 14 darf keine Idee allein durch die Zusammenführung verloren gehen. Vorschlag: v6.0 vor dem Commit auf v5.4 umstellen (OE-1).
- Die neuen Abschnitte 15 bis 24 (Work, Enterprise, Tasks, Policy, Registry, Federation, Observability) sind im Code **GEPLANT** oder **VISION**. Einzelne Bausteine existieren als Keim (Datenschleuse, Wallet-Regeln, Freigaben, Task-Verwaltung), aber keiner davon kennt Organisationen, Mandanten oder Rechteebenen.
- Die offenen 1.0-Punkte (Junior rechtlich, Schutz und Recht, Qualität mit Linie S und fremdem Gerät) haben weiter Vorrang. Enterprise-Arbeit bleibt bis dahin bei Dokumenten, ADRs und Mock-Prototypen (Teil 3).
- 17 offene Entscheidungen stehen in Teil 6, jede mit Vorschlag als Standardantwort.

## 2. Stand je Abschnitt (v6.0)

Kennzeichnungen nach v6.0 Abschnitt 12. Quelle für den Ist-Stand ist `STATUS.md`; Belege sind Dateien im Repository.

| v6.0 | Thema | Kennzeichnung | Beleg / Anmerkung |
|---|---|---|---|
| 1 | Produktziel, Produktbereiche | Personal: IMPLEMENTIERT (1.0-Kern). Work, Enterprise, Federation, Hub: GEPLANT bzw. VISION | STATUS „Was läuft“; kein Organisations- oder Mandantenbegriff im Code |
| 1.1 | Betriebsmodelle | IMPLEMENTIERT | Setup mit Betriebsmodell, Standard Lokal (STATUS Kriterium 6); `backend/services/data_gate.py:56` `TASK_POLICIES`. In v6.0 fehlt der Satz „Standard ist Lokal“ (Block A) |
| 2 | Regeln ① bis ⑦ | IMPLEMENTIERT | Sicherheitskern-Pfade gesperrt (`backend/services/self_optimize.py:68` `SELF_DEV_PROTECTED_PATHS`). In ⑦ fehlt der Wallet-Punkt aus v5.4 (Block B) |
| 3 | Autonomie und Genehmigung | IMPLEMENTIERT | `backend/dashboard/approvals.py`, Telegram-Rückfragen, Freigabe im HUD |
| 4.1 | Architekturprinzipien | IMPLEMENTIERT | — |
| 4.2 | Stack | aktuell | am 2026-11-17 auf den Stand aus Teil 5 gebracht (OE-5) |
| 4.3 | Modell-Routing | IMPLEMENTIERT | eine Konfiguration, Models-Panel „Modell je Aufgabe“ (Kriterium 4); `backend/services/specialists.py` |
| 4.4 | Schlüssel | IMPLEMENTIERT | `backend/services/keystore.py`: Windows-Anmeldeinformationen `Trinity/…`, in `settings.json` nur `@keystore`, Portable mit `config\keys.enc` (scrypt + Fernet). In v6.0 fehlen Portable-Speicher und Migration (Block C) |
| 4.5 | Datenklassen, Datenschleuse | IMPLEMENTIERT | `data_gate.py:214` `DataGate`, `:163` `GateBlocked`; Lecktest 0 Treffer. In v6.0 fehlen die Freigaben je Aufgabentyp (Block D) |
| 5.1 bis 5.4 | Erweiterungssystem | IMPLEMENTIERT | `backend/services/extensions.py` (Kriterium 1) |
| 6.1 bis 6.3 | Selbstentwicklung | IMPLEMENTIERT | Erweiterungen statt Kern-Diffs (Kriterium 2) |
| 6.4 | Entwicklermodus | IMPLEMENTIERT | `backend/services/dev_mode.py`, `electron/renderer/dev-mode.js`. Text in v6.0 erhalten, nur „(für Trinity)“ fehlt in der Überschrift |
| 6.5 | Zusammenarbeit mit Claude Code | IMPLEMENTIERT | `CLAUDE.md` mit Anhang C (eingespielt 2026-11-07) |
| 7 | Standardversion 1.0 | teilweise | Tabelle in Teil 3 |
| 8.1 bis 8.3 | Identität, Verhalten | IMPLEMENTIERT | `identity.md` im Vault; gemessen über die Wahrheitsliste `tools/beta_scenarios/linie_s/truth.py` |
| 8.4 | Junior-Modus | PROTOTYP | `backend/services/junior.py`; rechtliche und fachliche Prüfung fehlt |
| 9 | Linie S | teilweise | S1 und Erfunden erfüllt, Wirkung ohne Daten, Rhythmus nicht begonnen (Teil 3) |
| 10 | Marketplace | GEPLANT (nach 1.0) | Erweiterungen nur lokal; kein Marktplatz-Dienst |
| 11.1 bis 11.3 | Langzeitvision | VISION | einzelne Ideen sind Prototyp (z. B. Wochenfrage in Linie S) |
| 12 | Status-System | IMPLEMENTIERT | `STATUS.md` nutzt die Kennzeichnungen |
| 13 | Dokumentaufteilung | teilweise | `docs/architecture/` beginnt mit diesem Dokument; `docs/tasks/LINIE_S_PHASE_1.md` fehlt, Inhalt steht in v5.4 Anhang B (OE-4) |
| 14 | Nächster Schritt | in Arbeit | dieses Dokument (14.1 bis 14.3), ADRs `docs/architecture/adr/` (14.5), Prototyp `prototypes/observability/` (14.4) |
| 15 | Zielarchitektur Personal/Work/Enterprise | GEPLANT | Keime: `data_gate.py`, `backend/services/file_access.py:30` `FolderRule`. ADR 0001 |
| 16 | Organisationsverbindung | GEPLANT | kein Connection Record. Nächster Verwandter: Geräte-Kopplung `backend/services/trinity_connect.py:134` (gehashte Tokens, Ratenbegrenzung), Dashboard-Anmeldung `backend/dashboard/auth.py` (PIN, WebAuthn). ADR 0002 |
| 17 | Tasks und Workflows | GEPLANT | interne Aufgaben `backend/services/task_manager.py:34` (5 Zustände) und `:92` `TaskStatus`; Ziele `backend/agents/goal_agent.py:70` (5 Zustände). Kein Task-Vertrag nach 17.3. ADR 0004 |
| 18 | Policy, Rechte, Audit | GEPLANT | Keime: `data_gate.py`, `backend/services/wallet_policy.py:60` `decide()`, `approvals.py`. Keine Rechteebenen nach 18.2, kein Audit nach 18.5. ADR 0003 |
| 19 | Registry, MCP, A2A | GEPLANT | `extensions.py` (Manifest, Hash) als lokaler Keim; im Backend kein MCP- oder A2A-Anschluss |
| 20 | Federation, Partner, Government | VISION | — |
| 21 | Observability, Dashboards | GEPLANT | Web-Dashboard 8090 zeigt Kosten und Aufgaben, aber nicht die Bereiche aus 21.2/21.3. Mock-Prototyp nach 14.4 in `prototypes/observability/` |
| 22 | Design | widersprüchlich | 22.1 verlangt Copper, der Nutzer hat am 2026-11-16 Nocturne für das HUD gewählt (OE-7) |
| 23 | Produktgrenzen | stimmig | Personal bleibt Vollprodukt, Work lebt in der persönlichen Instanz |
| 24 | Roadmap, Abnahme | GEPLANT | 24.1 Schritt 1 bis 4 vorbereitet durch ADR 0001 bis 0004 |
| 25 | Vorrangregeln | stimmig, Bezug falsch | nennt v5.1 statt v5.4 (OE-1) |

## 3. Abschnitt 14.2: Enterprise verdrängt keine 1.0-Ziele

### 1.0-Stand (aus STATUS.md, Zieldatei 7.1)

| Nr. | Kriterium | Stand | Was fehlt |
|---|---|---|---|
| 1 | Erweiterungssystem | IMPLEMENTIERT | — |
| 2 | Selbstentwicklung über Erweiterungen | IMPLEMENTIERT | — |
| 3 | Key-Slots | IMPLEMENTIERT | — |
| 4 | Modellauswahl | IMPLEMENTIERT | — |
| 5 | Datenschleuse | IMPLEMENTIERT | — |
| 6 | Hardware-Erkennung, Setup | IMPLEMENTIERT | — |
| 7 | Installation, Updates | IMPLEMENTIERT | `Trinity-Setup.exe` (Inno Setup) |
| 8 | Einstellungen ohne `settings.json` | IMPLEMENTIERT | — |
| 9 | Junior-Modus | PROTOTYP | rechtliche und fachliche Prüfung |
| 10 | Portable | IMPLEMENTIERT | — |
| 11 | Schutz und Recht | PROTOTYP | Lizenzentscheidung, rechtliche Prüfung von `DATENSCHUTZ.md` (15 offene Rechtsfragen) |
| 12 | Qualität | offen | Durchlauf auf fremdem Gerät, Linie S |
| 13 (v5.4) | Wallet | gebaut, Kriterium in v6.0 entfallen | rechtliche Prüfung von Wallet und Kartenweg (Block G) |

### Linie S (Zieldatei 9.2)

| Kriterium | Stand |
|---|---|
| mindestens 70 % ohne Eingriff (S1) | erfüllt (offen 81 %, final2 92 %; lokal `qwen2.5:7b` 67 %) |
| mindestens 8 von 10 Vorschlägen mit Wirkung | keine Daten |
| weniger als 1 erfundene Angabe pro 20 | erfüllt (automatische Zählung) |
| zwei Wochen Rhythmus | nicht begonnen |
| Lecktest 0 Treffer | erfüllt |

### Prüfung

- v6.0 24.1 sagt ausdrücklich, dass die Architektur-Roadmap die 1.0-Reihenfolge in 7.2 nicht ändert. v6.0 23 hält Personal als Vollprodukt fest. Das ist stimmig.
- Gefahr besteht trotzdem an einer Stelle: v6.0 streicht Kriterium 13 und den Wallet-Abschnitt, obwohl Wallet gebaut ist. Damit läuft Code mit Zahlungsfunktion ohne Zielgrundlage und ohne die vorgeschriebene Rechtsprüfung vor dem Verkauf. Vorschlag: Block E und G wieder einfügen (OE-2).
- Vorrang vor allen Abschnitten 15 bis 24 haben: Kriterium 9 (Prüfung Junior), 11 (Lizenz, Datenschutz), 12 (fremdes Gerät, Wirkung und Rhythmus in Linie S) und, falls wieder aufgenommen, 13 (Rechtsprüfung Wallet).
- Bis dahin entsteht für 15 bis 24 nur, was v6.0 14.4 und 14.5 verlangen: ADRs und ein Mock-Prototyp ohne Backend-Änderung.

## 4. Inhalte aus v5.4, die v6.0 verliert

Jeder Block ist wörtlich aus `git show 3c1e6d9:TRINITY_Zieldatei.md` übernommen und kann so eingefügt werden. Zeilenangaben beziehen sich auf diese Fassung.

### Block A: 1.1 Standard-Betriebsmodell (v5.4 Zeile 32)

Einfügen in v6.0 1.1 vor der Tabelle. Beleg: Setup schlägt Lokal vor (STATUS Kriterium 6).

~~~markdown
**Standard ist Lokal.** Ein Wechsel erfolgt nur durch aktive Nutzerentscheidung bei der Einrichtung oder später in den Einstellungen, nie durch Trinity selbst.
~~~

### Block B: Regel ④ Ziel-Budget und Regel ⑦ Wallet (v5.4 Zeilen 77 und 97)

Einfügen in v6.0 Regel ④ als letzter Punkt und in ⑦ in die Liste des Sicherheitskerns. Beleg: `backend/services/wallet_policy.py:60`.

~~~markdown
- Ein Budget, das der Nutzer einem Ziel ausdrücklich gibt (Betrag, Ziel, Bestätigung), ist die Freigabe für Zahlungen innerhalb dieses Budgets für genau dieses Ziel (4.6). Jede solche Zahlung wird sofort gemeldet. Ohne Budget braucht jede Zahlung eine eigene Freigabe (Nutzer-Entscheidung 2026-11-10).
~~~

~~~markdown
- Wallet-Schlüssel, Zahlungsgrenzen und Zahlungsfreigabe (4.6)
~~~

### Block C: 4.4 Installierte Instanz, Portable, Migration (v5.4 Zeilen 171 bis 174)

Ersetzt in v6.0 4.4 den Punkt „Unter Windows ist ein geeigneter Credential Store …“. Beleg: `backend/services/keystore.py`, `config\keys.enc` (STATUS Kriterium 10).

~~~markdown
- **Installierte Instanz:** Windows Credential Manager bzw. DPAPI-geschützte Speicherung.
- **Portable-Instanz:** Windows-Speicher und DPAPI sind an Benutzer und Rechner gebunden und funktionieren auf einem USB-Datenträger oder fremden Gerät nicht. Hier ist ein verschlüsselter Schlüsselspeicher im Instanzordner mit Passphrase des Nutzers erforderlich. Die Passphrase wird nie gespeichert.
- `settings.json` darf höchstens auf einen gespeicherten Credential-Eintrag verweisen, der Schlüssel selbst gehört nicht hinein.
- **Migration:** Keys, die bisher in einer bestehenden `settings.json` stehen, werden beim Update in den geschützten Speicher übernommen und danach aus der Datei entfernt. Der Nutzer wird informiert. Die Migration ist wiederholbar und verliert keinen Key bei Abbruch.
~~~

### Block D: 4.5 Freigaben je Aufgabentyp (v5.4 Zeilen 202 bis 213)

Einfügen in v6.0 4.5 nach dem Absatz zum lokalen Modell. Beleg: `data_gate.py:56` `TASK_POLICIES`.

~~~markdown
**Freigaben je Aufgabentyp (Standardvorbelegung, Entscheidung vom 2026-10-22):** Die Schleuse erlaubt pro Aufgabentyp nur einen eng begrenzten Inhalt und nur bestimmte Ziele. Der Nutzer kann die Zuordnung ändern, die Voreinstellung ist die engste sinnvolle:

| Aufgabentyp | Erlaubter Inhalt | Erlaubtes Ziel (Voreinstellung) |
|---|---|---|
| Selbstentwicklung / Code | Datei-Übersicht und betroffene Funktion | freigegebener Code-Anbieter |
| Recherche | nur die Suchfrage | freigegebener Recherche-Anbieter |
| Gespräch | Gesprächstext, ohne Gedächtnis-Inhalte, außer ausdrücklich freigegeben | nur Groq |
| Ganze Repositories | Repository-Inhalt nach Prüfung durch die Schleuse | nur Gemini |

Opt-in gilt für Selbstentwicklung, Recherche, Gespräche und Repositories. Ohne Opt-in geht für diese Aufgaben nichts nach außen. Details zu den Anbietern stehen in Anhang A.

**Abgleich mit Anhang D (Nutzer-Entscheidung 2026-11-09):** Der Direktweg „kurze Wissens- und Erklärfragen zu Groq“ (Entscheidungen vom 22.10. und 29.10.) wird durch die Sekretär-Vordertür ersetzt (D.2), sobald deren Weichen-Messung bestanden ist (Schwelle 90 %). Bis dahin gilt die Tabelle oben unverändert. Ein Aufgabentyp „Sprachausgabe“ (Cloud-Stimme) kommt erst nach 1.0 hinzu und nur nach Entscheidung des Nutzers (D.7); Persönliches, Gedächtnis und Vertrauliches werden immer lokal gesprochen.
~~~

### Block E: 4.6 Wallet und Zahlungen (v5.4 Zeilen 215 bis 231)

Neuer Abschnitt 4.6 in v6.0. Beleg: `backend/services/wallet.py`, `wallet_policy.py`, `payments.py`, `wallet_panel.py`, `electron/renderer/panel-wallet.js`, Buchungen in `memory/wallet_ledger.json` (`wallet.py:45`, entsteht bei der ersten Buchung; STATUS 2026-11-10).

~~~markdown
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
~~~

### Block F: 5.5 Fremdprogramme und 5.6 Eigenbau vor Fremddienst (v5.4 Zeilen 268 bis 291)

Neue Abschnitte 5.5 und 5.6 in v6.0. Beleg: Bestandsaufnahme der Fremddienste in STATUS (2026-11-10).

~~~markdown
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
~~~

### Block G: 7.1 Kriterien 3, 5 und 13, 7.3 Cloud-Stimme (v5.4 Zeilen 368, 370, 378, 401)

Kriterium 3 und 5 ersetzen die kürzeren Fassungen in v6.0 7.1, Kriterium 13 kommt neu dazu, die Zeile zur Cloud-Stimme gehört in 7.3.

~~~markdown
3. **Key-Slots:** Der Nutzer kann eigene Provider-Zugangsdaten geschützt hinterlegen und testen (Speicher nach 4.4). Keys aus einer bestehenden `settings.json` werden migriert und danach aus der Datei entfernt.
~~~

~~~markdown
5. **Datenschleuse:** Jeder Cloud-Aufruf läuft durch die zentrale Schleuse, inklusive der Freigaben je Aufgabentyp (4.5). Lecktests müssen null Treffer für geschützte Geheimnisse ergeben.
~~~

~~~markdown
13. **Wallet (4.6):** eigenes Wallet mit Rückfrage, Ziel-Budget, einstellbaren Grenzen, Freigabeliste, Buchungen und Sperre; Stufe Karte. Wallet und Kartenweg sind vor dem Verkauf rechtlich geprüft: Verwahrung und MiCA, Haftung, Steuer, Verbraucherschutz, PSD2/SCA, Kartendaten.
~~~

~~~markdown
- Cloud-Stimme und eigene Stimme (Anhang D.7, nur nach Entscheidung des Nutzers)
~~~

### Block H: 9.2 Zählung erfundener Angaben (v5.4 Zeile 514)

Einfügen in v6.0 9.2 nach dem Absatz zur Messmethodik. Beleg: `tools/beta_scenarios/linie_s/truth.py`, STATUS Linie S.

~~~markdown
**Festgelegt (Nutzer-Entscheidung 2026-11-07):** Für das Kriterium „weniger als eine erfundene Angabe pro 20 geprüften Antworten" zählt die automatische Zählung über die Wahrheitsliste (`truth.py`). Eine Prüfung von Hand ist Zusatzinformation, kein Maßstab.
~~~

### Block I: 11.3 Vollständige Selbst-Anpassung (v5.4 Zeile 575)

Einfügen in v6.0 11.3 nach dem Personalisierungs-Agenten. Dieser Punkt war schon einmal (in v5.1) entfallen und wurde in v5.4 wieder aufgenommen.

~~~markdown
- **Vollständige Selbst-Anpassung:** Trinity passt Aussehen und Verhalten an Kontext an, etwa Farben nach Jahreszeit oder Ton nach Stimmungslage. Jede Anpassung ist sichtbar, abschaltbar und rückgängig zu machen und läuft über Erweiterungen vom Typ Aussehen und Verhalten.
~~~

### Block J: 11.4 bis 11.6 (v5.4 Zeilen 588 bis 637)

Neue Abschnitte 11.4 bis 11.6 in v6.0. 11.4 und 11.5 sind Entwurf ohne Code. 11.6 ist gebaut: `backend/services/day_cycle.py`, `sleep_review.py`, `electron/renderer/panel-sleep.js`, Schalter `cycle.enabled` und `sleep.enabled`.

~~~markdown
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
~~~

### Block K: Anhänge A bis E (v5.4 Zeilen 692 bis 1117)

Die Anhänge sind zu lang für einen Einfügeblock. Vorschlag nach v6.0 Abschnitt 13: als eigene Dateien auslagern und in 13 verweisen, statt sie zu streichen (OE-4).

| Anhang | v5.4 Zeilen | Inhalt | Vorschlag Ziel |
|---|---|---|---|
| A | 692 bis 778 | Modell-Routing, Freigaben je Aufgabentyp (2026-10-22), STT/TTS, Spezialisten, Key-Slots, OpenRouter-Regeln | `docs/architecture/modell-routing.md` |
| B | 779 bis 865 | Auftrag Linie S, Phase 1 | `docs/tasks/LINIE_S_PHASE_1.md` (Name aus v6.0 13) |
| C | 866 bis 923 | Arbeitsanweisungen für Claude Code | bleibt in `CLAUDE.md` (dort seit 2026-11-07 eingespielt) |
| D | 924 bis 1008 | Sekretär-Prinzip, Setup, Kurztour, Konsumenten-Rundgang, Entscheidungen 2026-11-09 | `docs/product/sekretaer-und-einstieg.md` |
| E | 1009 bis 1117 | HUD, Connections, Models, Skills, Goals, Workspace, UX-Abnahme E.8, offene Punkte E.9 | `docs/product/hud.md` |

Abruf eines Anhangs: `git show 3c1e6d9:TRINITY_Zieldatei.md | sed -n '692,778p'` (Zeilen je Anhang aus der Tabelle).

Erhalten in v6.0 und kein Verlust: 6.4 Entwicklermodus (Wortlaut fast gleich), 8.4 Eltern-Information nicht pauschal (inhaltlich gleich), 10 Marketplace-Stufen.

## 5. Abschnitt 12.1: Abgleich mit dem Ist-Stand

| Punkt aus v6.0 12.1 | Ist-Stand (Beleg) |
|---|---|
| Modellstand | `qwen2.5:7b` Orchestrator, `llama3.1:8b` Rückfall. `qwen2.5:14b`, `qwen2.5-coder:14b` und `qwen2.5:0.5b` sind entfernt (Umstellung 2026-10-21). Vision: `settings.example.json` empfiehlt `qwen3-vl:8b`, bestehende Instanzen haben teils noch `llava:13b` |
| Voice Output | Deutsch Piper (sherpa-onnx, Stimme Kerstin), Rückfall Windows-Stimme; Englisch kokoro-onnx `af_heart`; XTTS optional (`settings.example.json` `tts.engine: piper`, `english_engine: kokoro`) |
| Dashboard, Installer, Setup, Portable | FastAPI auf 8090 mit PIN und WebAuthn; `Trinity-Setup.exe` (Inno Setup, signierte Updates); `make_portable.bat`, `start-portable.bat` |
| Self-Development | Erweiterungen sind der Normalweg (Kriterium 2); Kern-Diffs nur im Entwicklermodus (`dev_mode.py`) |
| Linie S | Tabelle in Teil 3 |
| Frontend | Electron 44.4.1 |

Hinweis außerhalb der Zieldatei: `CLAUDE.md` nennt im Stack Piper für Deutsch, im Abschnitt „TTS — Stimmen“ aber noch pyttsx3 als Standard. Das darf nur der Nutzer angleichen.

### Textvorschlag für v6.0 4.2

| Bereich | Technologie | Einordnung |
|---|---|---|
| Frontend | Electron unter Windows | Ist: Electron 44.4.1 |
| Backend | Python 3.11+, venv, WebSocket auf `localhost:8765` | bestehende Schnittstelle; nicht ohne Migrationsplan ändern |
| Modell-Routing | lokaler Orchestrator plus vom Nutzer gewählte lokale oder API-Anbieter | eine Konfiguration (4.3), Vorbelegung in Anhang A |
| Lokale Modelle | `qwen2.5:7b` Orchestrator, `llama3.1:8b` Rückfall | Kandidaten, keine bindende Modellgarantie; Modelle über 14B werden auf 16 GB RAM nicht geladen |
| Vision | `qwen3-vl:8b` via Ollama (Empfehlung) | `llava:13b` auf älteren Instanzen; Bilder gehen nur nach Opt-in an einen Cloud-Anbieter |
| Voice Input | faster-whisper + Silero-VAD | lokal, Deutsch/Englisch automatisch |
| Voice Output | Deutsch Piper (sherpa-onnx, Kerstin), Englisch kokoro-onnx | Rückfall Windows-Stimme; XTTS optional |
| Memory | Obsidian Vault, direkter Dateizugriff | Pfad pro Instanz konfigurierbar |
| Windows-Automation | pygetwindow + Playwright | nur über explizite Berechtigungen |
| Dashboard | FastAPI auf `8090` | Zugang nur mit PIN oder WebAuthn |
| Builder | DOM/SVG-Blueprint, flache Darstellung | kein 3D- oder Memory-Graph als Standard |
| Erweiterungen | `extensions/`-Ordner mit Manifest | Zielarchitektur für 1.0 |

## 6. Offene Entscheidungen

Jede Entscheidung hat einen Vorschlag als Standardantwort. Bei allem Unumkehrbaren, Kostenpflichtigen oder Außenwirksamen gilt bis zur Antwort „nicht tun“.

| Nr. | Abschnitt | Frage | Vorschlag (Standard) | Davon hängt ab |
|---|---|---|---|---|
| OE-1 | Kopf, 14.6, 25 | v6.0 baut auf v5.1 auf. Soll v6.0 vor dem Commit auf v5.4 umgestellt werden? | Ja: Blöcke A bis K übernehmen, in Kopf und 25 „v5.1“ durch „v5.4“ ersetzen. **Entschieden 2026-11-16:** ja, Blöcke A bis K in die Zieldatei eingefügt (Commit durch den Nutzer, Regel ⑦) | alle Blöcke in Teil 4, Commit von v6.0 |
| OE-2 | 2 ④ ⑦, 4.6, 7.1 Nr. 13 | Wallet wieder aufnehmen? | Ja, wörtlich (Blöcke B, E, G), weil Code existiert. **Entschieden 2026-11-16:** ja, eingefügt | Rechtsprüfung vor dem Verkauf, Sicherheitskern |
| OE-3 | 5.5, 5.6, 11.4 bis 11.6 | Diese Abschnitte wieder aufnehmen? | Ja, wörtlich (Blöcke F, J). **Entschieden 2026-11-16:** ja, eingefügt | Bestandsaufnahme Fremddienste, Tageszyklus |
| OE-4 | 13, Anhänge | Anhänge A bis E streichen, einfügen oder auslagern? | Auslagern nach `docs/` wie in Block K, in 13 verweisen. **Entschieden 2026-11-16:** ausgelagert nach `docs/architecture/modell-routing.md`, `docs/tasks/LINIE_S_PHASE_1.md`, `docs/product/sekretaer-und-einstieg.md`, `docs/product/hud.md`; Verweis in 13 | `docs/tasks/LINIE_S_PHASE_1.md` aus v6.0 13 |
| OE-5 | 4.2, 12.1 | Stack-Tabelle auf Ist-Stand bringen? | Ja, Textvorschlag in Teil 5. **Entschieden 2026-11-17 (an Claude Code abgegeben):** ja, 4.2 ersetzt, die Telegram-Zeile bleibt | Setup-Empfehlungen, Doku |
| OE-6 | 1.1, 4.4, 4.5, 7.1 Nr. 3 und 5, 9.2, 11.3 | Kleinere v5.4-Festlegungen wieder aufnehmen? | Ja, wörtlich (Blöcke A, C, D, G, H, I). **Entschieden 2026-11-16:** ja, eingefügt | Datenschleuse, Key-Speicher, Linie S |
| OE-7 | 22.1 | Copper oder Nocturne als Standardakzent? | Nocturne als Standard, Copper bleibt wählbares Preset. Textvorschlag unten. **Entschieden 2026-11-16:** Nocturne ist Standard, die Farbauswahl bleibt; 22.1 umgeschrieben | HUD (umgestellt am 2026-11-16), Dashboard 8090 |
| OE-8 | 21.2, 21.3 | Navigation deutsch oder englisch beschriften? | Deutsch im Produkt, englische Begriffe in der Zieldatei in Klammern. **Entschieden 2026-11-17 (abgegeben):** deutsch im Produkt, so sind HUD-Leiste und Prototyp gebaut. In 21.2 und 21.3 bleiben die englischen Begriffe als Fachbegriffe stehen, ohne Klammerzusatz | HUD-Leiste, Prototyp |
| OE-9 | 15.1, 16.4 (ADR 0001) | Wo lebt der Work-Kontext? | Eigener Backend-Kontext mit eigenem Datenraum. Bis zur Entscheidung nur eine Renderer-Vorschau ohne Speicherung. **Angenommen 2026-11-16 (Auftrag „Vorschläge bauen“):** eigener lokaler Datenraum je Kontext im Backend, ohne Organisations-Server und ohne OIDC (OE-10 bleibt offen) | ADR 0001, Inbox, Gedächtnis |
| OE-10 | 16.1, 16.2 (ADR 0002) | Identität und Verbindungsnachweis einer Organisation? | Anmeldung über den Identitätsanbieter der Organisation (OIDC), signierter Connection Record, Tokens im `keystore`. **Entschieden 2026-11-17 (abgegeben):** wie vorgeschlagen, als Richtung. Gebaut wird erst, wenn es eine Gegenstelle der Organisation gibt (24.1 Schritt 6) | ADR 0002, Offboarding |
| OE-11 | 18.1 (ADR 0003) | Form der Policy Engine? | Eine deterministische Funktion `decide(request) -> Decision` nach dem Muster von `wallet_policy.decide`, ohne Sprachmodell; Datenschleuse und Wallet werden zu Prüfschritten. **Entschieden 2026-11-17 (abgegeben):** wie vorgeschlagen. Umsetzung nur mit eigenem Auftrag; der Personal Context muss im Vergleichstest dieselben Ergebnisse liefern wie heute | ADR 0003, alle Work-Aktionen |
| OE-12 | 17.4 (ADR 0004) | Wohin bildet der heutige Zustand `failed` ab? | Technischer Fehler wird `blocked` mit Grund, fachliche Ablehnung wird `rejected`. **Angenommen 2026-11-16:** wie vorgeschlagen, umgesetzt im Workflow-Piloten | ADR 0004, Inbox |
| OE-13 | 18.5 | Speicher und Aufbewahrung des Audits? | Eigenes Protokoll nur zum Anhängen, ohne Payloads, nicht unter der Größen-Rotation aus Architektur-Regel 7; Aufbewahrung je Organisation einstellbar. **Entschieden 2026-11-17 (Nutzer):** wie vorgeschlagen. In 18.5 eingetragen; die Ausnahme in Architektur-Regel 7 trägt der Nutzer in `CLAUDE.md` ein | ADR 0003, Datenschutz |
| OE-14 | 16.3 | Welche Interaktionspräferenzen sind beim Verbinden vorausgewählt? | Keine. Der Nutzer wählt jedes Feld einzeln. **Entschieden 2026-11-17 (abgegeben):** keine Vorauswahl | Onboarding 16.2 |
| OE-15 | 19.1, 19.3 | Vertrauensstufen der Registry? | Drei Stufen: lokal geprüft (Manifest und Hash wie `extensions.py`), von der Organisation freigegeben, extern ungeprüft (nur Einzel-Freigabe). MCP-Server werden wie Erweiterungen mit Manifest behandelt. **Entschieden 2026-11-17 (abgegeben):** wie vorgeschlagen; ein extern ungeprüfter Eintrag läuft nie ohne Einzel-Freigabe | Registry, Marketplace |
| OE-16 | 24.4 | Welcher Workflow wird Pilot? | Recherche-Auftrag mit Ergebnisbericht, weil `web_research_agent.py` und `task_manager.py` schon existieren. **Angenommen 2026-11-16:** Recherche-Auftrag als Pilot gebaut | 24.1 Schritt 10 |
| OE-17 | 21.2 | Soll die Übersicht CPU, RAM und GPU zeigen? | Ja, lokal aus `backend/services/hardware.py`, ohne Übertragung. **Angenommen 2026-11-16:** gebaut, Werte bleiben lokal | HUD-Übersicht |

### Textvorschlag für v6.0 22.1 (OE-7)

> Dunkle, kühle Oberflächen (Grund #161826, Fläche #232532) mit zurückhaltendem Blau-Lila-Akzent (#9184d9) und hellem Text (#e9e9ed). Schrift Inter, Überschriften im Gewicht 500, Zahlen und Code in Geist Mono. Knöpfe als Umriss, Akzent nur für Fokus, Auswahl und Hauptaktion, keine Akzentflächen. Das bisherige Copper-Schema bleibt als wählbares Preset erhalten. Bestehende Trinity-Navigation, Sidebar und Topbar werden soweit sinnvoll weiterverwendet.

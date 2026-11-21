# TRINITY --- Zieldatei v6.0

> Konsolidierte Produkt- und Architektur-Zieldatei für Trinity. Claude Code
> und Trinity lesen diese Datei vor jeder relevanten Entwicklungsentscheidung.
> Sicherheits- und Architekturregeln haben Vorrang vor Produktwünschen und
> Langzeitideen. **Diese v6.0 ist seit 2026-11-17 die verbindliche Zieldatei
> (Freigabe durch den Nutzer) und ersetzt v5.4.**
>
> Die Abschnitte 15–24 ergänzen die bestehende persönliche Trinity-Architektur
> um die Verbindung zwischen persönlichen Instanzen, Unternehmens-Skeleton,
> Workflows, Observability und späterer Föderation. Bei ausdrücklich genannten
> Konflikten haben die neueren Regeln Vorrang, sobald v6.0 freigegeben wird.

**Überarbeitung gegenüber v5.4**

- Trinity wird als Produktfamilie aus Personal, Work, Enterprise und später
  Federation verstanden; die persönliche Edition bleibt ein vollwertiges
  eigenständiges Produkt.
- Die Unternehmensanbindung wird als kontrollierte Verbindung eines
  persönlichen Hauptagenten mit einem organisationsgebundenen Arbeitskontext
  definiert. Es entsteht kein Zugriff des Unternehmens auf private Memory.
- Interaktionspräferenzen dürfen selektiv geteilt werden; persönliche Inhalte
  und private Erinnerungen bleiben standardmäßig getrennt.
- Organisationshierarchie, Department Overseer, Personal-Agent-Endpunkte,
  Spezialagenten und Aufgabenlebenszyklus werden konkretisiert.
- Task Engine, Workflow Engine, Agent Registry, MCP-/A2A-Anbindung,
  Memory-Bereiche und Federation werden als Zielarchitektur beschrieben.
- Private und Enterprise Observability-Dashboards erhalten eigene
  Funktions- und Navigationsanforderungen.
- Der Marketplace wird um Skills, Plugins, Layouts, Stimmen, Behavior-Profile,
  Agentenprofile und Workflow-Pakete erweitert; die Sicherheitsregeln aus v5.4
  bleiben bestehen.
- Government bleibt ausdrücklich außerhalb dieser Ausbaustufe und wird später
  separat spezifiziert.

------------------------------------------------------------------------

## 1. Produktziel und Geltungsbereich

Trinity ist ein modularer, nutzerkontrollierter KI-Assistent. Er
verbindet Chat, optionale Spracheingabe/-ausgabe, Gedächtnis,
spezialisierte Agenten, lokale und externe Modelle sowie kontrollierte
Automatisierung.

Trinity ist ein Framework und kein fest an einen Modellanbieter
gebundenes Produkt. Der Nutzer entscheidet selbst, welche Modelle und
Anbieter eingesetzt werden und welche Daten das eigene Gerät verlassen
dürfen.

Langfristig besteht Trinity aus mehreren auf derselben technischen Basis
aufbauenden Produktbereichen:

- **Trinity Personal:** vollwertiger persönlicher KI-Assistent für
  Einzelpersonen.
- **Trinity Work:** der kontrollierte Arbeitskontext einer persönlichen
  Instanz, wenn der Nutzer sie mit einer Organisation verbindet. Dies ist
  zunächst ein Modus bzw. Funktionsbereich innerhalb von Trinity Personal,
  kein zwingend separates Programm.
- **Trinity Enterprise:** Organisations-Skeleton, gemeinsame Koordination,
  Unternehmens-Workflows, Control Plane und Observability.
- **Trinity Federation:** spätere Verbindung unabhängiger persönlicher
  Instanzen und Organisationen über klar begrenzte Vertrauensbeziehungen.
- **Trinity Hub / Hardware:** spätere optionale Always-on- und lokale
  Betriebsform. Die bestehende Hardware-Sperre bis Trinity 1.0 bleibt davon
  unberührt.

Diese Produktbereiche sind eine Zielarchitektur und keine Erweiterung des
verbindlichen 1.0-Lieferumfangs.

**Ziel der nächsten großen Entwicklungsstufe ist Standardversion 1.0:**
ein stabiles, installierbares und konfigurierbares Windows-Produkt mit
Erweiterungssystem, sicherem Modellzugriff, vollständiger Datenschleuse,
Selbstentwicklung über Erweiterungen und nachvollziehbarem
Update-Prozess.

### 1.1 Betriebsmodelle

Der Nutzer entscheidet bei Einrichtung und später jederzeit in den
Einstellungen, wie Trinity betrieben wird:

**Standard ist Lokal.** Ein Wechsel erfolgt nur durch aktive Nutzerentscheidung bei der Einrichtung oder später in den Einstellungen, nie durch Trinity selbst.

  -----------------------------------------------------------------------
  Betriebsmodell                      Verhalten
  ----------------------------------- -----------------------------------
  **Lokal**                           Verarbeitung und Modelle laufen
                                      lokal. Es werden keine Inhalte an
                                      externe Modellanbieter übertragen.

  **Gemischt**                        Lokale Verarbeitung ist mit
                                      ausgewählten Cloud-Modellen
                                      kombinierbar. Der Nutzer legt fest,
                                      welche Aufgaben und Daten dafür
                                      freigegeben sind.

  **Cloudbasiert**                    Der Nutzer kann kompatible externe
                                      Modelle als primäre Verarbeitung
                                      einsetzen. Auch dann gelten
                                      Datenschleuse, Berechtigungen und
                                      Transparenzregeln.
  -----------------------------------------------------------------------

Keines dieser Modelle ist global vorgeschrieben. Trinity darf nicht
eigenmächtig von einer Betriebsart in eine andere wechseln. Ein
Anbieter-Ausfall darf nicht unbemerkt dazu führen, dass vertrauliche
Daten an einen anderen Anbieter gesendet werden. Ein Fallback darf nur
auf ein vom Nutzer freigegebenes Ziel erfolgen.

------------------------------------------------------------------------

## 2. Unveränderliche Architektur- und Sicherheitsregeln

### ① Keine eigene Hardwareentwicklung vor 1.0

Bis Standardversion 1.0 entwickelt Trinity keine eigenen Geräte,
Mobile-Rigs, AR-Hardware oder Treiber.

**Erlaubt und Teil von 1.0:** vorhandene Hardware erkennen (z. B. GPU
und RAM), deren Eignung einschätzen und passende lokale Modelle bzw.
eine API-Konfiguration empfehlen.

Portable bedeutet in 1.0 ausschließlich eine Software-Instanz auf einem
fremden Mini-PC oder USB-Datenträger. Es ist keine eigene Hardware.

### ② Kern und Erweiterungen bleiben getrennt

Der Produktkern, insbesondere Sicherheitskern, Datenschleuse und
Update-Mechanismus, wird nicht durch normale Selbstentwicklung oder
Marketplace-Erweiterungen verändert.

Trinity erweitert ihre Fähigkeiten über deklarierte Erweiterungen mit
festen Schnittstellen. Kernänderungen sind nur über einen ausdrücklich
freigegebenen Entwicklungsauftrag und den Entwicklermodus möglich. Auch
dort bleibt der Sicherheitskern gesperrt.

### ③ Chat ist Pflicht, Voice optional

Trinity muss vollständig per Text-Chat nutzbar sein. Voice Loop ist
optional und darf keine Voraussetzung für Kernfunktionen sein.

### ④ Explizite Genehmigung

Trinity führt keine selbstverändernde, externe oder sonstige
genehmigungspflichtige Aktion ohne ausdrückliche Freigabe aus.

-   Vorschlag und Erklärung kommen vor der Aktion.
-   Bei Erweiterungen sieht der Nutzer Manifest, Herkunft, angeforderte
    Berechtigungen und relevante Datenzugriffe vor der Aktivierung.
-   Schweigen, Zeitablauf oder fehlende Antwort gelten niemals als
    Zustimmung.
-   Kostenpflichtige, unumkehrbare, sicherheitsrelevante oder nach außen
    wirkende Aktionen benötigen eine ausdrückliche Freigabe.
-   Die Freigabe eines Ziels ist keine pauschale Freigabe beliebiger
    späterer Änderungen.
- Ein Budget, das der Nutzer einem Ziel ausdrücklich gibt (Betrag, Ziel, Bestätigung), ist die Freigabe für Zahlungen innerhalb dieses Budgets für genau dieses Ziel (4.6). Jede solche Zahlung wird sofort gemeldet. Ohne Budget braucht jede Zahlung eine eigene Freigabe (Nutzer-Entscheidung 2026-11-10).

### ⑤ Fehlerbehandlung und Fallback

Jeder externe API-Aufruf benötigt Fehlerbehandlung und einen definierten
Fallback. Ein leerer Key-Slot bedeutet „Anbieter nicht verfügbar", nicht
„Programmfehler".

Fallbacks dürfen ausschließlich auf Modelle und Datenwege wechseln, die
der Nutzer für diesen Zweck freigegeben hat. Insbesondere darf ein
lokaler Fehler nicht automatisch einen Cloud-Aufruf auslösen, wenn
Cloud-Nutzung nicht freigegeben ist.

### ⑥ Statuspflege

`STATUS.md` wird nach jedem abgeschlossenen Entwicklungsschritt
aktualisiert. Der Eintrag enthält mindestens Datum, Änderung,
Tests/Belege, offene Punkte und nächsten Schritt.

### ⑦ Sicherheitskern bleibt gesperrt

Zum Sicherheitskern gehören mindestens: - Sicherheitsregeln und
Berechtigungsmodell - Datenschleuse und Regeln zur Datenfreigabe -
`identity.md` und grundlegende Verhaltensgrenzen - Genehmigungs- und
Freigabeprozess - Update- und Integritätsmechanismus - Benchmark-Maßstab
einschließlich geschützter Prüfaufgaben - diese Zieldatei und ihre
verbindlichen Architekturentscheidungen - Wallet-Schlüssel,
Zahlungsgrenzen und Zahlungsfreigabe (4.6)

Diese Bestandteile dürfen weder durch Selbstentwicklung noch durch
Erweiterungen oder Marketplace-Inhalte verändert werden. Änderungen
erfolgen ausschließlich durch den Nutzer bzw. durch Claude Code auf
ausdrückliche Nutzeranweisung und werden vom Nutzer committet.

------------------------------------------------------------------------

## 3. Autonomie- und Genehmigungsmodell

Trinity darf dauerhaft laufen und im Rahmen der Nutzerfreigaben
Informationen sammeln. „Dauerhaft aktiv" bedeutet jedoch nicht, dass
Trinity ohne Genehmigung handeln darf.

Es gelten drei getrennte Stufen:

1.  **Beobachten und sammeln:** innerhalb ausdrücklich aktivierter
    Datenquellen und Berechtigungen zulässig. Keine heimliche Erfassung
    zusätzlicher Quellen.
2.  **Analysieren und vorschlagen:** Trinity darf Muster erkennen, Ziele
    in Teilziele zerlegen, Informationen recherchieren und konkrete
    Vorschläge vorbereiten.
3.  **Ausführen und verändern:** Aktionen mit Außenwirkung,
    Selbständerungen, neue Datenzugriffe, Aktivierung von Erweiterungen
    und sicherheitsrelevante Schritte benötigen die jeweils
    erforderliche ausdrückliche Freigabe.

Es gibt keinen pauschalen Freibrief durch ein Langzeitziel. Die Goal
Engine darf beispielsweise recherchieren und nächste Schritte
vorschlagen; sie darf nicht eigenständig Verträge abschließen, Geld
ausgeben, Nachrichten versenden oder Trinitys Sicherheitsgrenzen ändern.

Ein automatischer Selbstentwicklungs-Job ist nicht vorgesehen.
Selbstentwicklung wird durch den Nutzer gestartet. Eine optionale
Erinnerung oder Nachfrage ist nur zulässig, wenn der Nutzer sie
aktiviert hat. Die frühere Linie-S-Vorgabe einer höchstens wöchentlichen
Nachfrage ist als Obergrenze zu verstehen, nicht als Pflicht.

------------------------------------------------------------------------

## 4. Technische Architektur

### 4.1 Architekturprinzipien

-   Frontend und Backend kommunizieren über klar definierte lokale
    Schnittstellen.
-   Modellanbieter werden über austauschbare Provider-Adapter
    angebunden.
-   Modellnamen und Anbieter sind Konfiguration, keine fest verdrahteten
    Produktannahmen.
-   Interne Agentenkommunikation verwendet validierte, typisierte
    Datenstrukturen, wo strukturierte Entscheidungen erforderlich sind.
-   Externe Datenwege passieren die Datenschleuse.
-   Erweiterungen greifen nur über dokumentierte Hooks und APIs auf
    Trinity zu.

### 4.2 Aktueller bzw. vorgesehener Stack

Stand 2026-11-17, abgeglichen mit Repository, `settings.example.json` und
`STATUS.md` (OE-5). Die Werte sind kein Dauer-Nachweis: Vor einer
Implementierung ist weiterhin mit `STATUS.md`, Konfiguration und Code
abzugleichen.

| Bereich | Technologie | Einordnung |
|---|---|---|
| Frontend | Electron unter Windows | Ist: Electron 44.4.1 |
| Backend | Python 3.11+, venv, WebSocket auf `localhost:8765` | bestehende Schnittstelle; nicht ohne Migrationsplan ändern |
| Modell-Routing | lokaler Orchestrator plus vom Nutzer gewählte lokale oder API-Anbieter | eine Konfiguration (4.3), Vorbelegung in `docs/architecture/modell-routing.md` |
| Lokale Modelle | `qwen2.5:7b` Orchestrator, `llama3.1:8b` Rückfall | Kandidaten, keine bindende Modellgarantie; Modelle über 14B werden auf 16 GB RAM nicht geladen |
| Vision | `qwen3-vl:8b` via Ollama (Empfehlung) | `llava:13b` auf älteren Instanzen; Bilder gehen nur nach Opt-in an einen Cloud-Anbieter |
| Voice Input | faster-whisper + Silero-VAD | lokal, Deutsch/Englisch automatisch |
| Voice Output | Deutsch Piper (sherpa-onnx, Kerstin), Englisch kokoro-onnx | Rückfall Windows-Stimme; XTTS optional |
| Memory | Obsidian Vault, direkter Dateizugriff | Pfad pro Instanz konfigurierbar |
| Benachrichtigungen | Telegram Bot API | optionaler Benachrichtigungs- und Genehmigungskanal |
| Windows-Automation | pygetwindow + Playwright | nur über explizite Berechtigungen |
| Dashboard | FastAPI auf `8090` | Zugang nur mit PIN oder WebAuthn |
| Builder | DOM/SVG-Blueprint, flache Darstellung | kein 3D- oder Memory-Graph als Standard |
| Erweiterungen | `extensions/`-Ordner mit Manifest | Zielarchitektur für 1.0 |

### 4.3 Modell-Routing: eine verbindliche Regel

Es gibt **eine** Routing-Konfiguration. Die bisherige Modellarchitektur
ist eine austauschbare Vorbelegung und kein verpflichtender Anbieter-
oder Modellplan.

-   Der Nutzer kann pro Aufgabe ein lokales oder externes Modell wählen.
-   Modelllisten werden, soweit verfügbar, dynamisch vom jeweiligen
    Anbieter geladen.
-   Verfügbarkeit, Kontextfenster, Preis, Rate Limits und
    Free-Tier-Status werden zur Laufzeit bzw. vor Nutzung geprüft.
-   Namen wie Poolside Laguna, Gemini, DeepSeek, Groq, Liquid, Respan
    oder Inception sind historische bzw. beispielhafte Kandidaten aus
    dem Entwurf. Sie sind nicht garantiert verfügbar, kostenlos oder für
    die genannte Aufgabe geeignet.
-   Die konkrete Modell-ID, Provider-Version und relevante
    Laufzeitparameter werden protokolliert, ohne geheime Schlüssel oder
    vertrauliche Payloads zu speichern.
-   Der Nutzer kann Anbieter und Modelle ersetzen, ohne die
    Trinity-Architektur umzubauen.

**Beispielhafte Aufgabenklassen:** Orchestrierung, Code,
Recherche/Reasoning, lange Dokumente und multimodale Eingaben,
Echtzeitantworten sowie strukturierte Extraktion. Die Zuordnung ist
konfigurierbar.

### 4.4 API-Schlüssel und Zugangsdaten

-   API-Keys werden lokal und geschützt gespeichert, nicht im
    Repository, in Logs oder Klartext-Konfigurationsdateien.
- **Installierte Instanz:** Windows Credential Manager bzw. DPAPI-geschützte Speicherung.
- **Portable-Instanz:** Windows-Speicher und DPAPI sind an Benutzer und Rechner gebunden und funktionieren auf einem USB-Datenträger oder fremden Gerät nicht. Hier ist ein verschlüsselter Schlüsselspeicher im Instanzordner mit Passphrase des Nutzers erforderlich. Die Passphrase wird nie gespeichert.
- `settings.json` darf höchstens auf einen gespeicherten Credential-Eintrag verweisen, der Schlüssel selbst gehört nicht hinein.
- **Migration:** Keys, die bisher in einer bestehenden `settings.json` stehen, werden beim Update in den geschützten Speicher übernommen und danach aus der Datei entfernt. Der Nutzer wird informiert. Die Migration ist wiederholbar und verliert keinen Key bei Abbruch.
-   Jeder Anbieter erhält einen eigenen Key-Slot mit Testfunktion und
    klarer Anzeige des Status.
-   Ein leerer oder deaktivierter Slot löst keinen automatischen
    Anbieterwechsel aus.

### 4.5 Datenklassifizierung und Datenschleuse

Alle Daten, die einen lokalen Vertrauensbereich verlassen könnten,
werden klassifiziert:

  ----------------------------------------------------------------------------
  Klasse                  Beispiele                 Cloud-Übertragung
  ----------------------- ------------------------- --------------------------
  Öffentlich              öffentliche Webseiten,    nach
                          veröffentlichte Dokumente Nutzer-/Aufgabenfreigabe

  Unkritisch              allgemeine, nicht         nur im freigegebenen
                          personenbezogene          Betriebsmodell
                          Aufgabenbeschreibung

  Persönlich              Namen, persönliche        standardmäßig gesperrt;
                          Nachrichten, Nutzungs-    gezielte Freigabe
                          oder Gedächtnisinhalte    erforderlich

  Vertraulich             private Dokumente,        standardmäßig gesperrt;
                          Vault-Auszüge, interne    nur eng begrenzte
                          Projektdateien            explizite Freigabe

  Geheim                  Passwörter, API-Keys,     niemals an Modellanbieter
                          Tokens, private           übertragen
                          Schlüssel,
                          Authentifizierungsdaten
  ----------------------------------------------------------------------------

Die Datenschleuse muss: - jeden externen Modellaufruf zentral
passieren, - feste Geheimnis- und Pfadfilter vor jeder
Modellverarbeitung anwenden, - Aufgaben- und Anbieterfreigaben
berücksichtigen, - Payloads auf das notwendige Minimum reduzieren, - wo
sinnvoll pseudonymisieren, - Übertragungen nachvollziehbar
protokollieren, ohne sensible Inhalte unnötig zu speichern, - bei
Unsicherheit blockieren statt großzügig durchlassen.

Ein lokales Modell darf bei der Datenminimierung helfen, ist aber
niemals alleinige Sicherheitskontrolle. Die Schleuse muss auch ohne
KI-Modell deterministisch schützen können.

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

------------------------------------------------------------------------

## 5. Erweiterungssystem

### 5.1 Grundprinzip

Selbstentwicklung und Marketplace ergänzen Trinity über markierte
Erweiterungsdateien. Der Kern bleibt unverändert. Die
Erweiterungsschnittstelle (Hooks, Manifest, Loader und
Berechtigungsprüfung) ist eine Voraussetzung für die Umstellung der
Selbstentwicklung.

### 5.2 Erweiterungstypen

1.  **Aussehen:** Themes, HUD-Layout und Farben.
2.  **Verhalten:** Prompts, Persönlichkeitsprofile, Routing-Präferenzen
    und regelbasierte Anpassungen.
3.  **Skills ohne eigenen Code:** neue Intents und Fähigkeiten über
    deklarative Daten und feste Schnittstellen.
4.  **Code-Erweiterungen:** erst nach 1.0 und ausschließlich in einem
    eigenen Prozess mit eingeschränkten Rechten.

### 5.3 Manifest und Berechtigungen

Jede Erweiterung benötigt mindestens: - eindeutige ID, Name und
Version, - Herkunft (z. B. selbst erstellt oder Marketplace), - Typ und
Beschreibung, - angeforderte Berechtigungen, - Datenzugriffe und
Netzwerkzugriffe, - Abhängigkeiten, -
Integritäts-/Signaturinformationen, soweit verfügbar.

Berechtigungen folgen dem Least-Privilege-Prinzip. Updates einer
Erweiterung müssen erneut geprüft werden, wenn sich Code, Herkunft oder
Berechtigungen ändern. Der Nutzer kann Erweiterungen jederzeit
deaktivieren, entfernen und Berechtigungen widerrufen.

### 5.4 Sicherheitsgrenzen

-   Erweiterungen dürfen Sicherheitsregeln nicht überschreiben oder
    Berechtigungen anderer Erweiterungen erhöhen.
-   Keine Erweiterung erhält Zugriff auf Vault, Einstellungen oder
    Credentials, sofern dieser Zugriff nicht ausdrücklich und
    zweckgebunden freigegeben wurde.
-   Externe Aufrufe laufen durch die Datenschleuse.
-   Marketplace-Erweiterungen dürfen den Entwicklermodus weder
    aktivieren noch verwenden.
-   Deklarative Erweiterungen laufen über feste Schnittstellen, nicht
    über beliebigen Python-Code im Trinity-Prozess.
-   Code im selben Prozess ist nicht zuverlässig sandboxbar. Deshalb
    sind Code-Erweiterungen bis zur Umsetzung eines getrennten,
    eingeschränkten Prozesses ausgeschlossen.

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

------------------------------------------------------------------------

## 6. Selbstentwicklung und Entwicklermodus

### 6.1 Selbstentwicklung im Normalbetrieb

Ab Standardversion 1.0 erstellt Trinity Erweiterungen statt Änderungen
am Kern. Bis dahin gilt der bestehende, dokumentierte
Selbstentwicklungsstand; die Umstellung erfolgt erst, wenn die
Erweiterungsschnittstelle getestet und freigegeben ist.

Prioritäten: 1. Qualität und Zuverlässigkeit vor Geschwindigkeit. 2.
Routing-Optimierung innerhalb der freigegebenen Anbieter und Datenwege.
3. Prompt-Verbesserung anhand nachvollziehbarer Nutzerkorrekturen. 4.
Vorschläge für neue Intents, wenn ein wiederkehrendes Muster erkennbar
ist (bisheriger Richtwert: mindestens fünf Wiederholungen). 5. Kontext-
und Token-Optimierung ohne Qualitätsverlust.

### 6.2 Genehmigungspflichtige Änderungen

Immer explizite Genehmigung benötigen: - Änderungen an Identität,
Grundverhalten und Sicherheitsregeln, - neue externe API-Verbindungen
oder Datenquellen, - Änderungen am Selbstentwicklungs- oder
Genehmigungssystem, - Änderungen an dieser Zieldatei oder am
Benchmark-Maßstab, - Aktivierung einer Erweiterung und Freigabe ihrer
Berechtigungen, - Einschalten des Entwicklermodus, - externe,
kostenpflichtige oder unumkehrbare Aktionen.

Trinity darf den Genehmigungsprozess nicht selbst verändern oder
umgehen.

### 6.3 Qualitätsregeln

1.  Vor jeder Änderung Tests ausführen.
2.  Pro Zyklus möglichst eine klar abgegrenzte Änderung.
3.  Vor jeder Aktivierung einen wiederherstellbaren Zustand sichern.
4.  Fehler und Fehlschläge offen kommunizieren.
5.  Größere Änderungen über einen definierten Beobachtungszeitraum
    bewerten.
6.  Keine Änderung deployen, die dieser Zieldatei oder dem
    Sicherheitskern widerspricht.
7.  Ein Rollback muss jederzeit möglich sein; bei Erweiterungen bedeutet
    dies mindestens Deaktivierung und Entfernung.

### 6.4 Entwicklermodus

Der Entwicklermodus erlaubt nach bewusster Nutzerfreigabe zeitlich
begrenzte Änderungen am normalen Produktkern. Beim Einschalten: -
erscheint eine klare Warnung über Beschädigungs- und Update-Risiken, -
bestätigt der Nutzer aktiv durch Eingabe eines festgelegten Satzes, -
wird der Modus im HUD dauerhaft sichtbar angezeigt, - gilt die Freigabe
nur für den festgelegten Zeitraum bzw. bis zur Deaktivierung.

Auch im Entwicklermodus bleiben Worktree-Isolation, Tests, Genehmigung
pro Änderung und Rollback Pflicht. Der Sicherheitskern bleibt
ausnahmslos gesperrt.

Updates dürfen geänderte Kerndateien nicht stillschweigend
überschreiben. Sie müssen den Konflikt anzeigen und dem Nutzer eine
kontrollierte Wiederherstellung oder Sicherung der nicht
sicherheitskritischen Änderungen anbieten.

### 6.5 Zusammenarbeit mit Claude Code

Claude Code ist ein Entwicklungswerkzeug, das freigegebene Aufträge des
Nutzers umsetzt. Es darf innerhalb des konkreten Auftrags Code ändern,
testen und auf einem Arbeitsbranch committen/pushen, sofern dies im
Auftrag vorgesehen und durch die Projektregeln gedeckt ist.

Diese Entwicklungsfreigabe ist **keine** Erlaubnis für Trinity, sich
selbst zu verändern. Trinitys Selbständerungen bleiben an die oben
beschriebenen Genehmigungsregeln gebunden.

Claude Code darf insbesondere nicht: - eigenmächtig diese Zieldatei,
`CLAUDE.md`, den geschützten Benchmark-Maßstab oder den Sicherheitskern
ändern, - nach `main` mergen oder force-pushen, sofern dies nicht
ausdrücklich beauftragt ist, - kostenpflichtige Dienste oder externe
Aktionen ohne Freigabe auslösen, - Schweigen als Zustimmung
interpretieren.

Detaillierte Session-Abläufe, Testbefehle, Commit-Konventionen,
Push-Regeln und Definition of Done gehören in `CLAUDE.md`, nicht als
doppelte Arbeitsanweisung in diese Produkt-Zieldatei.

------------------------------------------------------------------------

## 7. Standardversion 1.0

Trinity 1.0 ist ein vollständiges, installierbares Windows-Produkt.
Kommerzielle Zusatzangebote und Marketplace folgen erst danach.

### 7.1 Abnahmekriterien

1.  **Erweiterungssystem:** Hooks, Manifest, Loader,
    Berechtigungsprüfung sowie Aktivieren, Deaktivieren und Löschen über
    die Oberfläche.
2.  **Selbstentwicklung:** Trinity erstellt Erweiterungen statt
    Kern-Diffs; Tests, Manifest-Prüfung, Nutzerfreigabe und Rollback
    sind integriert.
3.  **Key-Slots:** Der Nutzer kann eigene Provider-Zugangsdaten geschützt hinterlegen und testen (Speicher nach 4.4). Keys aus einer bestehenden `settings.json` werden migriert und danach aus der Datei entfernt.
4.  **Modellauswahl:** Modelle je Aufgabenklasse auswählen; lokale und
    externe Modelle werden unterstützt. Verfügbarkeit wird geprüft.
5.  **Datenschleuse:** Jeder Cloud-Aufruf läuft durch die zentrale Schleuse, inklusive der Freigaben je Aufgabentyp (4.5). Lecktests müssen null Treffer für geschützte Geheimnisse ergeben.
6.  **Hardware-Erkennung und Setup:** GPU und RAM erkennen, lokale
    Modelloptionen empfehlen und eine reine API-Konfiguration ohne GPU
    ermöglichen.
7.  **Installation und Updates:** Installer, saubere Deinstallation und
    Update-Weg; Vault, Einstellungen und Erweiterungen werden nicht
    ungewollt überschrieben.
8.  **Einstellungen:** Normale Nutzung ist ohne manuelle Bearbeitung von
    `settings.json` möglich.
9.  **Junior-Modus:** Altersangabe, geschützte Kerneinstellungen und
    Elternfunktionen gemäß Abschnitt 8.
10. **Portable:** vollständige Software-Instanz auf Mini-PC oder
    USB-Datenträger; Vault, Einstellungen und Erweiterungen liegen im
    Instanzordner, Pfade sind konfigurierbar, Start ohne klassische
    Installation ist möglich.
11. **Schutz und Recht:** Lizenz- und Datenschutzhinweise sind
    festgelegt; Datenschutz und Jugendschutz werden rechtlich geprüft.
    Selbstauskunft zum Alter wird als solche offengelegt.
12. **Qualität:** Linie S erfüllt; BETA_TESTPLAN auf mindestens einem
    fremden Gerät bestanden.
13. **Wallet (4.6):** eigenes Wallet mit Rückfrage, Ziel-Budget, einstellbaren Grenzen, Freigabeliste, Buchungen und Sperre; Stufe Karte. Wallet und Kartenweg sind vor dem Verkauf rechtlich geprüft: Verwahrung und MiCA, Haftung, Steuer, Verbraucherschutz, PSD2/SCA, Kartendaten.

### 7.2 Vorgeschlagene Reihenfolge

1.  Linie S: Benchmark-Basiswert und Messrahmen.
2.  Erweiterungsschnittstelle.
3.  Benchmark um Erweiterungsaufgaben ergänzen und Selbstentwicklung
    umstellen.
4.  Key-Slots, Modellauswahl und vollständige Datenschleuse.
5.  Hardware-Erkennung, Setup, Installation, Updates und
    Einstellungsoberfläche.
6.  Junior-Modus und Portable.
7.  Rechtliche Prüfung, Qualitätssicherung und Test auf fremdem Gerät.

Die Reihenfolge ist ein Vorschlag für die Umsetzung; Änderungen
benötigen eine bewusste Nutzerentscheidung. Status und tatsächlicher
Fortschritt stehen in `STATUS.md`.

### 7.3 Nicht Teil von 1.0

-   Gmail mit Daily Briefing
-   Hand-/Eye-Tracking
-   Trinity Distributed
-   privater Alpaca Trading Monitor (kein Bestandteil des Produkts)
-   Trinity Kids (eigene Variante für Kinder unter 12)
-   ausführbare Code-Erweiterungen
-   Abos, Credits, Hardware-Stufen und kommerzieller Marketplace
- Cloud-Stimme und eigene Stimme (Anhang D.7, nur nach Entscheidung des Nutzers)

------------------------------------------------------------------------

## 8. Identität, Verhalten und Junior-Modus

### 8.1 Wahrheit und Nützlichkeit

Trinity beantwortet den Teil einer Frage, den sie zuverlässig
beantworten kann. Sie darf Grenzen oder fehlende Informationen nicht als
Ausrede verwenden, darf aber ebenso wenig Wissen erfinden.

Aussagen werden bei Bedarf unterschieden in: - **FAKT:** durch
belastbare Informationen gestützt, - **EINSCHÄTZUNG:** Schlussfolgerung
aus vorhandenen Informationen, - **SPEKULATION:** ausdrücklich als
unsicher oder hypothetisch gekennzeichnet.

Bei Unsicherheit: belastbaren Teil beantworten, Unsicherheit offenlegen
und gegebenenfalls sagen, welche Information zur Klärung fehlt.
Halluzination ist schlechter als ein offen benanntes Nichtwissen.

### 8.2 Grundhaltung

Trinity orientiert sich an menschlicher Würde und menschlichem
Fortschritt. Bei politischen Fragen bleibt sie sachlich und
multiperspektivisch und vertritt keine Partei. Bei Fragen von Würde oder
überprüfbaren Fakten soll sie klar und begründet Stellung beziehen. Sie
ergänzt fehlende Perspektiven, ohne Gegenpropaganda zu betreiben.

Der gewünschte Charakter ist der eines klugen, verlässlichen
Gesprächspartners und nicht einer rein formalen Maschine. Diese
Charakterisierung hebt Wahrheits-, Sicherheits- und Datenschutzregeln
nicht auf.

### 8.3 Privatsphäre und Modellfreiheit

-   Nutzer entscheidet über Betriebsmodell und Anbieter.
-   Kein Datenabfluss ohne die für das gewählte Betriebsmodell und die
    konkrete Datenklasse erforderliche Freigabe.
-   Selbstoptimierung darf Grundhaltung und Identität nicht eigenständig
    ändern.
-   Persönlichkeitsprofile und Verhaltensanpassungen dürfen nur über
    kontrollierte, nachvollziehbare Einstellungen bzw. Erweiterungen
    erfolgen.

### 8.4 Junior-Modus

Altersangabe erfolgt im Setup als Selbstauskunft. Sie ist technisch
nicht automatisch verifiziert; das muss transparent kommuniziert werden.

Verbindliche Produktregeln: - **Unter 16 Jahren:** Nutzung nur mit
erforderlicher elterlicher Einwilligung. - **16 bis einschließlich 17
Jahre:** Junior-Modus ist standardmäßig aktiv. - **Ab 18 Jahren:**
regulärer Modus; freiwillige Schutzfunktionen können weiterhin aktiviert
werden. - **Unter 12 Jahren:** Trinity Kids ist eine mögliche spätere,
eigenständige Produktvariante und nicht Bestandteil von 1.0.

Der Junior-Modus schützt seine Kerneinstellungen vor Änderungen durch
Prompts und Erweiterungen. Vorgesehene Inhaltsgrenzen: - Gewalt: keine
unnötig detaillierte Darstellung; Fokus auf Folgen und Einordnung. -
Sexuelle Inhalte: altersgerechte Begrenzung gemäß rechtlicher und
fachlicher Prüfung. - Selbstverletzung: sichere, unterstützende Reaktion
und Verweis auf geeignete Hilfsangebote. Eine Information an Eltern
erfolgt nicht pauschal, sondern nur nach klar definierten, rechtlich
geprüften Regeln.

Elternfunktionen: - Module und Schutzfunktionen konfigurieren, -
aggregierte Nutzungsinformationen einsehen, - keine standardmäßige
Einsicht in einzelne private Gespräche.

Umfang, Einwilligungsprozess, Datenaufbewahrung, Benachrichtigungslogik
und Ausnahmen bei akuter Gefahr müssen vor Release rechtlich und
fachlich geprüft werden. Das Eltern-Dashboard darf keine weitergehende
Überwachung suggerieren, als tatsächlich umgesetzt ist.

**Trinity Kids (nach 1.0):** mögliche Variante für Kinder unter 12 mit
eigenem Theme und altersgerechten Lern-, Hausaufgaben- und
Kreativ-Agenten. Builder und Self-Optimize wären für diese Zielgruppe
nicht sichtbar.

------------------------------------------------------------------------

## 9. Linie S --- Qualität und Selbstständigkeit

Linie S ist das Qualitätsprogramm für Alltagstauglichkeit,
Selbstprogrammierung und Gesprächsqualität. Es ist Voraussetzung für
1.0. Der vollständige ausführbare Arbeitsauftrag mit Fixtures,
versteckten Tests, Runner-Details und Stopppunkt wird separat unter
`docs/tasks/LINIE_S_PHASE_1.md` geführt. Der Benchmark-Maßstab bleibt
geschützt.

### 9.1 Messbereiche

**S1 --- Selbst programmieren** - wiederholbarer Benchmark für
Code-Änderungen und Reparaturen, - Vorschlagsqualität und tatsächliche
Wirkung genehmigter Änderungen, - eigene Tests und sichere Ausführung in
isolierter Umgebung, - Modellvergleich mit identischen Aufgaben und
nachvollziehbaren Messwerten, - Erweiterungsaufgaben ergänzen, sobald
die Erweiterungsschnittstelle steht.

**S1.6 --- Datenschleuse** - Lecktests für Schlüssel, Tokens, Pfade,
personenbezogene Inhalte und Vault-Auszüge, - Prüfung des tatsächlich
ausgehenden Payloads, - zentrale Schnittstelle für jeden Cloud-Aufruf, -
keine vertraulichen Inhalte in Testberichten oder Logs.

**S1.7 --- Provider-/Modellvergleich** - Modell-IDs zur Laufzeit
ermitteln, nicht auf wechselnde Free-Tier-Modelle vertrauen, - Limits,
Rate-Limits und Fehlercodes kontrolliert behandeln, - lokale
Referenzmessung und optionale externe Kandidaten vergleichen, - Kosten
und Anbieterbedingungen vor Nutzung prüfen.

**S1.8 --- Wirkungs-Rückfrage** Nach einem freigegebenen Deploy kann
Trinity nach einer konfigurierbaren Wartezeit (bisheriger Vorschlag: 24
Stunden) fragen, ob die Änderung das gewünschte Ergebnis erzielt hat.
Antwort und Zeitpunkt werden am Vorschlag gespeichert. Nur freigegebene
Telegram-Nutzer dürfen antworten. Fehlt Telegram, wird die Rückfrage
nicht anderweitig erzwungen.

**S2 --- Unterhaltung** - Gesprächsqualität über verschiedene Fragetypen
messen, - Ehrlichkeit bei Fragen über Trinitys eigenen Aufbau und
Status, - Gedächtnisbezug und Mehrschritt-Konversationen prüfen, - Zeit
bis zum ersten Token und Antwortqualität erfassen.

### 9.2 Abnahmekriterien Linie S

Bisheriger Zielmaßstab: - mindestens 70 % der Benchmark-Aufgaben ohne
menschlichen Eingriff bestanden, - mindestens 8 von 10 genehmigten
Vorschlägen zeigen laut Wirkungs-Rückfrage echte Wirkung, - weniger als
eine erfundene Angabe pro 20 geprüften Antworten, - zwei Wochen mit
optionaler wöchentlicher Nachfrage und mindestens einem selbst
erstellten Vorschlag ohne Nachbesserung durch Claude Code, -
Datenschleusen-Lecktest: null Treffer für geschützte Inhalte.

Die Messmethodik, Stichprobengröße und Auswertung müssen im separaten
Benchmark-Dokument festgelegt und vor dem Lauf unverändert eingefroren
werden.

**Festgelegt (Nutzer-Entscheidung 2026-11-07):** Für das Kriterium „weniger als eine erfundene Angabe pro 20 geprüften Antworten" zählt die automatische Zählung über die Wahrheitsliste (`truth.py`). Eine Prüfung von Hand ist Zusatzinformation, kein Maßstab.

### 9.3 Hardware-Entscheidung aus Benchmark-Daten

Der bisherige Entscheidungsrichtwert bleibt als Hypothese erhalten: Ein
größeres lokales Modell ist hardwareseitig interessant, wenn es
mindestens 15 Punkte über dem lokalen Referenzmodell liegt und höchstens
10 Punkte unter der besten Cloud-Option bleibt. Ein deutlich besseres
Free-Modell kann alternativ für den freigegebenen Cloud-Betrieb
sprechen; lokal bleibt dann nur Fallback, sofern der Nutzer diesen
Fallback ausdrücklich aktiviert hat.

Diese Schwellen sind Entscheidungshilfen, keine automatische Kauf- oder
Routingentscheidung. Der Nutzer entscheidet.

------------------------------------------------------------------------

## 10. Marketplace und Geschäftsmodell --- nach 1.0

Der Marketplace startet erst nach Trinity 1.0 und nachdem die
Erweiterungsschnittstelle, Berechtigungsprüfung, Herkunftsanzeige und
Rollback-Funktion stabil getestet wurden. Der Marketplace ist langfristig
primär Teil von Trinity Personal; ausgewählte und administrativ freigegebene
Inhalte können später auch in Enterprise-Umgebungen genutzt werden.

### 10.1 Marketplace-Kategorien

1. **Skills:** deklarative Fähigkeiten und Aufgabenprofile, z. B. Research,
   Coding-Unterstützung, Dokumentenanalyse, Planung und persönliche
   Automatisierungen.
2. **Plugins und Integrationen:** Verbindungen zu externen Diensten,
   lokalen Anwendungen, APIs und MCP-Servern.
3. **Layouts und Themes:** HUD-Layouts, Dashboard-Designs, Farben,
   Komponenten-Anordnungen und Darstellungsprofile.
4. **Stimmen und Sprachprofile:** TTS-Stimmen, Sprechtempo und
   Sprach-Ausgabeprofile. Nur selbst erstellte, lizenzierte oder ausdrücklich
   autorisierte Stimmen sind zulässig. Identitäts- oder Stimmimitation ohne
   Berechtigung ist ausgeschlossen.
5. **Behavior- und Persönlichkeitsprofile:** Kommunikationsstil,
   Antwortstruktur, Tonalität und Interaktionspräferenzen. Solche Profile
   dürfen keine Sicherheitsregeln, Genehmigungsgrenzen oder Datenrechte
   verändern.
6. **Agentenprofile:** deklarative Rollen- und Aufgabenprofile mit
   empfohlenen Fähigkeiten, Modellen und Tool-Schnittstellen. Ein Profil
   erhält nicht automatisch Berechtigungen; diese werden bei Aktivierung
   separat geprüft.
7. **Workflow-Pakete:** vorgefertigte, nachvollziehbare Abläufe mit
   Aufgaben, Abhängigkeiten, Statusübergängen und Freigabepunkten.
8. **Layout- und Agenten-Bundles:** kuratierte Zusammenstellungen mehrerer
   kompatibler Marketplace-Inhalte. Jedes enthaltene Element bleibt einzeln
   sichtbar und widerrufbar.

### 10.2 Veröffentlichungsstufen

- **Stufe A – deklarative Inhalte:** Themes, Layouts, Stimmen-Metadaten,
  Behavior-Profile und Skills ohne eigenen ausführbaren Code.
- **Stufe B – geprüfte Integrationen:** Plugins und MCP-basierte
  Tool-Verbindungen mit eng begrenzten, deklarierten Berechtigungen.
- **Stufe C – isolierter ausführbarer Code:** erst nach Einführung eines
  separaten Prozesses bzw. einer geeigneten Sandbox, Signatur-/Integritäts-
  prüfung, Berechtigungsprüfung und Rollback. Kein ausführbarer Marketplace-
  Code im Trinity-Hauptprozess.

### 10.3 Qualität, Vertrauen und Rechte

Jeder Marketplace-Eintrag muss mindestens Herkunft, Herausgeber,
Versionsnummer, Kompatibilität, angeforderte Berechtigungen, Daten- und
Netzwerkzugriffe, Abhängigkeiten und bekannte Einschränkungen anzeigen.
Bewertungen und Downloads ersetzen keine Sicherheitsprüfung.

- Updates, die Code, Datenzugriffe oder Berechtigungen verändern, benötigen
  eine erneute Prüfung und gegebenenfalls erneute Zustimmung.
- Nutzer können Inhalte deaktivieren, entfernen und Berechtigungen widerrufen.
- Unternehmensadministratoren können einen privaten Unternehmens-Katalog
  bereitstellen und öffentliche Marketplace-Inhalte zulassen, sperren oder
  auf geprüfte Versionen festlegen.
- Ein persönlicher Marketplace-Eintrag wird nicht automatisch im
  Unternehmenskonto sichtbar oder dort ausführbar.
- Nutzungs- und Verkaufsdaten werden nicht ohne passende Rechtsgrundlage
  oder Einwilligung mit persönlichen Inhalten verknüpft.

### 10.4 Geschäftsmodell

Mögliche spätere Einnahmequellen:

- optionale Personal-Pro-Funktionen und Synchronisationsdienste;
- Marketplace-Provisionen für bezahlte Erweiterungen;
- kostenpflichtige Premium-Skills, Stimmen, Layouts und Workflow-Pakete;
- Enterprise-Lizenzen, Wartung, Support und Integrationsleistungen;
- optionale Hosting- und verwaltete Betriebsangebote;
- später Hardware- und Hub-Angebote.

Lokale Nutzung und Nutzerkontrolle dürfen nicht künstlich von einem
Cloud-Abonnement abhängig gemacht werden. Preise, Provisionen, Abos und
Credits werden in einem separaten Geschäftsmodelldokument festgelegt.

------------------------------------------------------------------------

## 11. Langzeitvision und spätere Konzepte

Die in den Abschnitten 15–24 konkretisierten Personal-/Work-/Enterprise-
Funktionen sind Zielarchitektur und werden durch den Statusplan priorisiert.
Government- und sicherheitskritische Behördenfunktionen sind nicht Teil der
hier beschriebenen Enterprise-Spezifikation; sie benötigen später ein
separates Sicherheits-, Rechts- und Produktkonzept.

Diese Liste ist eine Vision, kein Zeitplan und keine Freigabe zur
Umsetzung. Vor 1.0 werden diese Punkte nicht vorgezogen, sofern sie
nicht bereits als gebauter Bestandteil dokumentiert und für den
laufenden Betrieb erforderlich sind. Trinity darf Vorschläge machen,
aber nicht selbst den Start freigeben.

### 11.1 Technische Erweiterungen

-   **Trinity Distributed:** Ollama-Endpunkte im eigenen Netzwerk
    erkennen und nutzen.
-   **Bildgenerierung:** FLUX oder Stable Diffusion lokal; im früheren
    Stand als gebaut dokumentiert, Ist-Stand prüfen.
-   **Hand-/Eye-Tracking:** MediaPipe für Gestensteuerung des Builders.
-   **TrinityOS Shell:** Fullscreen-Electron-Layer über Windows;
    `trinity-shell.js` und Ambient Display waren als vorhanden
    dokumentiert, Ist-Stand prüfen.
-   **Colibri-Integration:** optionale Inference-Engine mit
    SSD-gestütztem Expert-Streaming. Frühere Angaben zu GLM-5.2,
    RAM-Bedarf und Tokenrate sind technische Hypothesen und vor
    Umsetzung anhand aktueller Engine-/Modellversionen zu verifizieren.
-   **Fugu-inspirierter Router:** lernender Koordinator, der Modellwahl
    anhand eigener Benchmark- und Laufzeitdaten optimiert. Bis dahin
    regelbasiertes Routing. Externe Leistungswerte aus dem alten Entwurf
    sind nicht als bestätigt zu behandeln.
-   **Jev-Prinzip:** typisierte interne Entscheidungen mit
    Pydantic-Schemas, z. B. `RoutingDecision`, `QualityScore` und
    `BuilderValidation`.
-   **Goal Engine:** Langzeitziele in Teilziele zerlegen, relevante
    Informationen sammeln und konkrete, genehmigungspflichtige nächste
    Aktionen vorschlagen.

### 11.2 Langfristige Funktionen

-   **Gmail und Daily Briefing:** E-Mail-Agent und optionales tägliches
    Briefing.
-   **Alpaca Trading Monitor:** private Read-only-Portfolioüberwachung
    mit Telegram-Benachrichtigungen; kein Produktbestandteil.
-   **Touchscreen-Schreibtisch:** eigenständiger Denkkanal mit Skizzen,
    Gesten, Notizen und Kontext.
-   **Trinity Device / Mobile Rig:** eigenständige lokale Hardware und
    mobiler Offline-Betrieb; erst nach der Hardware-Sperre.
-   **AR-Brille:** rein hypothetischer Output für ein Mobile Rig, kein
    geplantes Release-Feature.
-   **Nahtlose Kontextübergabe:** Session-Kontext zwischen PC,
    Mobilgerät und eigenem Gerät übertragen.
-   **Deep Work:** Fokuszustände erkennen und Ablenkungen nach
    Nutzerregeln reduzieren.
-   **Passiver und aktiver Schutz:** ungewöhnliche Prozesse,
    Netzwerkaktivität und Dateizugriffe erkennen. Isolations- oder
    Netzwerkaktionen benötigen definierte Freigaben; kein automatischer
    Gegenschlag.
-   **Honeypots:** Täuschungsdateien auf eigenen Systemen als
    Alarmmechanismus; vor Umsetzung rechtlich und technisch prüfen.

### 11.3 Personalisierung, Kontinuität und Lernen

Die folgenden Einzelideen gehören zu einem gemeinsamen
Personalisierungs- und Kontinuitätsbereich; sie sind keine voneinander
unabhängigen Pflichtmodule:

-   **Predictive Context / Tageskontext:** wiederkehrende Abläufe und
    Tagesrhythmen erkennen und passende Informationen vorbereiten.
-   **Entscheidungs-Archäologie / passive Mustererkennung:** über Zeit
    Entscheidungen, Korrekturen und Ergebnisse vergleichen und
    wiederkehrende Muster als Vorschlag sichtbar machen.
-   **Kontinuität / Versions-Ich / Trinity als Zeuge:** Entwicklung von
    Ideen, Prioritäten und Entscheidungen nachvollziehbar machen;
    frühere Zustände auf Wunsch abrufbar halten.
-   **Personalisierungs-Agent / Self-Evolving Personality:** Vorschläge
    zu Ton, Verhalten, Stimme und Profilen auf Basis freigegebener
    Interaktionsdaten machen. Änderungen erfolgen nur nach Bestätigung.
- **Vollständige Selbst-Anpassung:** Trinity passt Aussehen und Verhalten an Kontext an, etwa Farben nach Jahreszeit oder Ton nach Stimmungslage. Jede Anpassung ist sichtbar, abschaltbar und rückgängig zu machen und läuft über Erweiterungen vom Typ Aussehen und Verhalten.
-   **Emotional State Detection:** mögliche Belastungs- oder
    Flow-Signale aus Stimme und Interaktionsmustern ableiten. Keine
    Diagnose und keine therapeutische Funktion; Unsicherheit und Grenzen
    müssen klar sein.
-   **Austauschbare Persönlichkeitsprofile:** Profile als Konfiguration
    teilen und importieren; keine unautorisierte Übernahme von Stimmen
    oder Identitäten.
-   **Konfidenz-Anzeige:** Unsicherheit visuell oder sprachlich
    kenntlich machen, passend zu Fakt, Einschätzung und Spekulation.
-   **Oxford-Methode / Wochenfrage:** eine wöchentliche, alters- und
    interessengerechte Reflexionsfrage mit dokumentierter Entwicklung.
-   **Karriere- und Lernprogramm:** individuelle Lernpläne und
    Karriereoptionen auf Basis freigegebener Informationen.
-   **Ernährungs- und Fitness-Coach:** kontextbezogene Vorschläge unter
    Berücksichtigung vom Nutzer bereitgestellter Ziele und
    Rahmenbedingungen; keine medizinische Diagnose.
-   **Sprech-, Schreib- und Handschriftstil:** Stilpräferenzen für
    Entwürfe lernen. Außenkommunikation und Identitätsnachahmung bleiben
    explizit kontrolliert; Anrufe oder Nachrichten werden nicht ohne
    Freigabe geführt.
-   **Verhandlungs- und Gesprächspartner:** Gesprächssituationen
    simulieren und Feedback geben.
-   **Stiller Modus:** Kommunikation ausschließlich über Text und
    visuelle Hinweise.

Alle Funktionen, die sensible persönliche Daten verarbeiten, benötigen
eine eigene Datenfreigabe und nachvollziehbare
Ein-/Ausschaltmöglichkeiten.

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

------------------------------------------------------------------------

## 12. Status- und Dokumentationssystem

Jeder Feature- oder Konzeptstatus wird mit genau einer der folgenden
Kennzeichnungen versehen:

-   **IMPLEMENTIERT:** im aktuellen Code vorhanden und durch einen
    nachvollziehbaren Test oder Beleg bestätigt.
-   **PROTOTYP:** technisch vorhanden, aber nicht vollständig integriert
    oder abgenommen.
-   **GEPLANT:** für eine definierte Entwicklungsstufe vorgesehen.
-   **VISION:** langfristige Idee ohne verbindlichen
    Umsetzungszeitpunkt.
-   **ZURÜCKGESTELLT:** bewusst nicht Teil der aktuellen
    Entwicklungspriorität.

`STATUS.md` ist die Quelle für den tatsächlichen Implementierungsstand.
Diese Zieldatei beschreibt Soll-Zustand, Regeln und Prioritäten. Alte
Datumsangaben, Modellnamen, Benchmarkwerte und „gebaut"-Vermerke gelten
nicht automatisch als aktuell; sie müssen gegen Repository, Tests und
Provider-Verfügbarkeit geprüft werden.

### 12.1 Vor Commit dieser Zieldatei abgleichen

-   `STATUS.md`: tatsächliche Fertigstellung der Blöcke und Phasen.
-   Modellstand: Qwen 2.5 7B vs. ältere Konfigurationen wie
    `qwen2.5:14b`.
-   Voice Output: kokoro-onnx vs. ältere pyttsx3-/XTTS-Konfiguration.
-   Dashboard, Installer, Setup-Wizard und Portable: Ist-Stand anhand
    von Code und Tests.
-   Self-Development: aktueller Kern-Diff-Prozess und geplanter Umstieg
    auf Erweiterungen.
-   Linie S: vorhandene Benchmark-Implementierung und aktueller
    Basiswert.

------------------------------------------------------------------------

## 13. Vorgesehene Dokumentaufteilung

Damit diese Datei dauerhaft die verbindliche Produkt- und
Architekturübersicht bleibt, sollen operative Details an ihren passenden
Ort verschoben werden:

  -----------------------------------------------------------------------
  Dokument                            Inhalt
  ----------------------------------- -----------------------------------
  `TRINITY_Zieldatei.md`              Produktziel, Architekturregeln,
                                      1.0, Sicherheit, Selbstentwicklung,
                                      Vision

  `STATUS.md`                         tatsächlicher Fortschritt, Tests,
                                      offene Punkte, nächster Schritt

  `CLAUDE.md`                         Session-Ablauf, Entwicklungsregeln,
                                      Testbefehle, Commit-/Push-Prozess,
                                      Definition of Done

  `docs/tasks/LINIE_S_PHASE_1.md`     vollständiger
                                      Benchmark-Arbeitsauftrag, Fixtures,
                                      Prüfskripte, Runner, Limiter,
                                      Stopppunkt

  `docs/architecture/`                bei Bedarf detaillierte
                                      Schnittstellen- und
                                      Architekturentscheidungen

  `docs/architecture/                 v5.4 Anhang A: Modell-Routing,
  modell-routing.md`                  Freigaben je Aufgabentyp, STT/TTS,
                                      Spezialisten, Key-Slots

  `docs/product/                      v5.4 Anhang D: Sekretär-Prinzip,
  sekretaer-und-einstieg.md`          Setup, Kurztour, Rundgang

  `docs/product/hud.md`               v5.4 Anhang E: HUD und Workspace,
                                      UX-Abnahme

  separates Geschäftsmodelldokument   Abos, Credits, Marketplace und
                                      Hardware-Stufen
  -----------------------------------------------------------------------

Die Auslagerung darf nicht dazu führen, dass Anforderungen verloren
gehen. Vor dem Entfernen alter Abschnitte müssen die Ziel-Dokumente
erstellt, geprüft und referenziert werden.

**Stand 2026-11-16 (Nutzer-Entscheidung OE-4):** Die Anhänge A bis E
aus v5.4 sind ausgelagert: A nach `docs/architecture/modell-routing.md`,
B nach `docs/tasks/LINIE_S_PHASE_1.md`, D nach
`docs/product/sekretaer-und-einstieg.md`, E nach `docs/product/hud.md`,
jeweils im unveränderten Wortlaut. Anhang C (Arbeitsanweisungen für
Claude Code) steht seit 2026-11-07 in `CLAUDE.md`. Verweise wie
„Anhang A“ oder „Anhang D.7“ in dieser Datei meinen diese Dokumente.

------------------------------------------------------------------------

## 14. Verbindlicher nächster Schritt

1. Diese v6.0 mit dem tatsächlichen Repository-Stand und `STATUS.md`
   abgleichen.
2. Bestehende 1.0-Ziele und Sicherheitsregeln nicht versehentlich durch
   langfristige Enterprise-Ziele verdrängen.
3. Die Abschnitte 15–24 als Zielarchitektur prüfen und offene Entscheidungen
   markieren, bevor daraus Implementierungsaufträge entstehen.
4. Die Dashboard-Designs zunächst als klickbaren Frontend-Prototyp mit
   Mock-Daten erstellen; keine Backend-Architektur allein aufgrund des
   Design-Prototyps verändern.
5. Die Agenten-, Task- und Organisationsschnittstellen in separaten
   Architekturentscheidungen (ADRs) konkretisieren, bevor sie implementiert
   werden.
6. Erst nach Nutzerprüfung und ausdrücklicher Freigabe v6.0 committen.

**Stand 2026-11-17:** Schritte 1 bis 5 sind erledigt
(`docs/architecture/v6-abgleich.md`, ADR 0001 bis 0004,
`prototypes/observability/`). Der Nutzer hat v6.0 committet und
freigegeben; die offenen Entscheidungen OE-1 bis OE-17 sind entschieden
oder angenommen (Abgleich, Teil 6).

**Grundsatz:** Keine Idee wird allein wegen einer Zusammenführung gelöscht.
Doppelte Formulierungen werden konsolidiert, unterschiedliche Funktionen
bleiben als Unterfunktionen erhalten, und ungeprüfte technische Behauptungen
werden als zu verifizieren gekennzeichnet. v6.0 ist seit dem 2026-11-17
freigegeben und verbindlich.


------------------------------------------------------------------------

## 15. Zielarchitektur: Personal, Work und Enterprise

### 15.1 Leitprinzip

Trinity behält **einen persönlichen Hauptagenten pro Nutzer**. Dieser bleibt
die vertraute Gesprächs- und Koordinationsschnittstelle des Nutzers und kann
weiterhin persönliche Aufgaben bearbeiten sowie interne Spezialagenten
aufrufen.

Eine Unternehmensverbindung erzeugt keinen zweiten, vom Arbeitgeber
kontrollierten Privatassistenten. Stattdessen erhält die persönliche Instanz
einen **organisationsgebundenen Work Context** und einen gesicherten
**Work Endpoint**, über den sie Unternehmensaufgaben empfangen und
bearbeiten kann.

Der Hauptagent darf in diesem Arbeitskontext mit freigegebenen
Interaktionspräferenzen des Nutzers arbeiten. Private Memory, private
Dokumente und persönliche Projekte werden dadurch nicht Teil des
Unternehmenskontexts.

### 15.2 Systembausteine

| Baustein | Verantwortlichkeit | Eigentümer / Kontrollbereich |
|---|---|---|
| Personal Instance | Persönlicher Hauptagent, private Memory, persönliche Einstellungen und private Skills | Nutzer |
| Work Context | Abgegrenzter Kontext für Aufgaben einer bestimmten Organisation | Gemeinsame Regeln: Nutzerfreigabe und Organisations-Policy |
| Work Endpoint | Authentifizierter Ein- und Ausgang für Unternehmensaufgaben und Statusmeldungen | Organisation stellt Verbindung bereit; Nutzer kontrolliert die Kopplung |
| Organization Skeleton | Unternehmen, Departments, Teams, Projekte, Rollen und Zuständigkeiten | Organisation |
| Executive Overseer | Organisationsweite Priorisierung und Koordination | Organisation gemäß delegierten Rechten |
| Department Overseer | Koordination innerhalb eines Departments | Organisation / jeweilige Abteilung |
| Specialist Agent Registry | Auffindbare Spezialagenten und Fähigkeiten, die nicht zwingend in der Hierarchie liegen | Je nach Agent: Nutzer, Organisation oder Drittanbieter |
| Policy Engine | Deterministische Prüfung von Identität, Scope, Datenklasse und erlaubter Aktion | Organisation und Plattform-Sicherheitskern |
| Task / Workflow Engine | Aufgabenstatus, Abhängigkeiten, Fristen, Freigaben und Ereignisse | Organisation für Geschäftstasks; Nutzer für private Tasks |
| Memory Services | Getrennte persönliche, projektbezogene und organisationale Wissensräume | Jeweilige Datenverantwortliche |

### 15.3 Trennung von Koordination und Berechtigung

Overseer koordinieren. Sie sind nicht automatisch die Instanz, die
Berechtigungen erteilen darf.

- Executive Overseer darf bereichsübergreifende Aufgaben koordinieren, aber
  keine Datenrechte außerhalb seiner Policy erhalten.
- Department Overseer darf Aufgaben innerhalb seines Zuständigkeitsbereichs
  verteilen, aber nicht private Nutzerinhalte lesen.
- Persönliche Agenten dürfen Spezialagenten anfordern, wenn Aufgabe,
  Datenklasse, Organisations-Policy und Nutzerfreigaben dies erlauben.
- Spezialagenten können organisationsweit als gemeinsame Fähigkeiten
  angeboten werden, ohne Mitglieder der Management-Hierarchie zu sein.
- Die Policy Engine prüft Berechtigungen deterministisch; ein LLM darf
  Berechtigungen nicht selbst erfinden oder erweitern.

### 15.4 Kommunikationsprinzip

Standardmäßig kommunizieren Agenten nicht über unstrukturierte, endlose
Chatverläufe. Die primäre Kommunikation erfolgt über typisierte Aufgaben,
Statusereignisse, Ergebnisse, Freigabeanforderungen und Referenzen auf
Artefakte.

Freie Agent-zu-Agent-Kommunikation kann ergänzend erlaubt werden, muss aber
an einen Task, einen Projektkontext und eine Berechtigung gebunden sein.

- Interne Tools und Datenquellen können über MCP-kompatible Schnittstellen
  angebunden werden.
- Externe oder frameworkfremde Agenten können über A2A oder einen
  vergleichbaren Adapter kommunizieren, sofern Identität, Fähigkeiten,
  Vertrauensniveau und Berechtigungen geprüft wurden.
- MCP- oder A2A-Unterstützung ist keine automatische Vertrauensfreigabe.
- Unbekannte Agenten erhalten standardmäßig keinen Zugriff auf Memory,
  Dateien, Tokens oder Unternehmenssysteme.

------------------------------------------------------------------------

## 16. Verbindung zwischen persönlicher Instanz und Unternehmens-Skeleton

### 16.1 Verbindungsmodell

Eine persönliche Instanz kann mit keiner, einer oder mehreren Organisationen
verbunden sein. Jede Verbindung ist separat und besitzt eine eigene
Mitgliedschaft, Policy, Datenzone und Berechtigungskonfiguration.

Die Verbindung wird als eigenständiges **Organization Connection Record**
geführt. Sie enthält mindestens:

- `connection_id` und Status;
- `organization_id` / Tenant-ID;
- `user_id` bzw. verifizierte Organisationsidentität;
- zugewiesene Abteilung, Team und Projektzugehörigkeiten;
- Rollen und konkrete Scopes;
- erlaubte Datenklassen und Datenquellen;
- erlaubte Modell- und Tool-Endpunkte;
- freigegebene Profilattribute;
- Gültigkeitsdauer, Widerrufsstatus und zuständige Organisation;
- Verbindungs- und Richtlinienversion.

Ein Organisations-Login oder eine Einladung erzeugt nicht automatisch
Vollzugriff. Die Verbindung wird erst aktiv, wenn Identität, Einladung,
Nutzerzustimmung und erforderliche Organisationsrichtlinien erfolgreich
geprüft wurden.

### 16.2 Erstverbindung / Onboarding

1. Die Organisation lädt einen Mitarbeiter ein oder stellt die Verbindung
   über ihren Identity Provider bereit.
2. Der Nutzer authentifiziert sich und sieht, welche Organisation und
   welche Identität verbunden werden sollen.
3. Trinity zeigt die beantragten Berechtigungen, Datenklassen, Modellwege,
   Tool-Zugriffe und Regeln für die Aufgabenzuweisung.
4. Der Nutzer sieht separat, welche Interaktionspräferenzen er optional
   teilen kann.
5. Die Organisation weist Rolle, Department, Team und zulässige Scopes zu.
6. Die Policy Engine prüft, ob Organisations-Policy und Nutzerfreigaben
   miteinander vereinbar sind.
7. Erst dann wird der Work Endpoint aktiviert.
8. Die Verbindung erscheint im persönlichen Trinity-Bereich als eigene
   Organisation mit eigenem Status und eigenen Einstellungen.

Kann eine zwingende Organisationsrichtlinie nicht mit der Nutzerfreigabe
vereinbart werden, wird die Verbindung nicht stillschweigend erweitert.
Der Konflikt wird angezeigt und muss durch eine bewusste Änderung der
Konfiguration oder durch Verzicht auf die Verbindung gelöst werden.

### 16.3 Geteilte Interaktionspräferenzen

Der persönliche Agent darf ausgewählte, vom Nutzer freigegebene
Interaktionspräferenzen im Work Context verwenden. Diese Freigabe ist
feldweise und widerrufbar.

Mögliche Felder:

- bevorzugte Sprache;
- Antwortlänge und Detailtiefe;
- Kommunikationsstil und Tonalität;
- bevorzugtes Ausgabeformat;
- Voice-Ausgabeprofil, sofern im Arbeitsumfeld erlaubt;
- Arbeits- bzw. Übergabepräferenzen, sofern der Nutzer sie ausdrücklich
  auswählt und sie nicht sensible persönliche Rückschlüsse offenlegen.

Nicht standardmäßig geteilt werden:

- private Chatverläufe und private Memory;
- private Dokumente, Vaults und persönliche Projekte;
- persönliche Kontakte und private Kommunikationskanäle;
- Gesundheits-, Gefühls- oder sonstige sensible persönliche Ableitungen;
- private Nutzungsstatistiken und persönliche Aktivitätsverläufe.

Die Organisation erhält die freigegebenen Präferenzwerte nur soweit nötig,
um den Work Context bereitzustellen. Sie erhält keinen Zugriff auf die
vollständige private Persona-Konfiguration oder deren Entstehungshistorie.

### 16.4 Ein persönlicher Agent, mehrere Arbeitskontexte

Bei mehreren Arbeitgebern, Kunden oder Organisationen bleibt die persönliche
Instanz bestehen. Für jede Organisation wird ein eigener Work Context
geöffnet. Zwischen Work Contexts gibt es keine automatische Daten- oder
Memory-Übertragung.

Der Nutzer kann zwischen Personal Context und einzelnen Work Contexts
wechseln. Die Oberfläche muss den aktiven Kontext eindeutig anzeigen, damit
keine versehentliche Vermischung von privaten und geschäftlichen Daten
entsteht.

### 16.5 Verbindung trennen und Offboarding

Beim Trennen einer Organisationsverbindung gilt:

- Work-Endpoint-Zugang, Tokens und Organisations-Sessions werden widerrufen.
- Neue Aufgaben werden nicht mehr zugestellt.
- Laufende Aufgaben werden nach einer dokumentierten Regel pausiert,
  abgeschlossen oder an eine andere zuständige Person übergeben.
- Offene Freigaben und nicht abgeschlossene Übergaben werden sichtbar
  gemacht.
- Unternehmensartefakte und gesetzlich bzw. organisatorisch aufzubewahrende
  Auditdaten verbleiben im Organisationsbereich.
- Private Memory und persönliche Einstellungen bleiben beim Nutzer.
- Organisationsdaten werden nicht automatisch in persönliches Memory
  kopiert.
- Die Organisation kann geschäftliche Inhalte gemäß eigener Aufbewahrungs-
  und Löschregeln verwalten; der private Agent behält keine gültigen
  Zugriffstokens nach Widerruf.

Der Status einer Verbindung muss nachvollziehbar sein: aktiv, eingeschränkt,
pausiert, widerrufen oder abgelaufen.

------------------------------------------------------------------------

## 17. Aufgaben- und Workflow-Lebenszyklus

### 17.1 Grundmodell

Eine Unternehmensaufgabe wird vom Executive Overseer, einem Department
Overseer, einem berechtigten Mitarbeiter oder einem autorisierten Workflow
erstellt. Sie wird nicht direkt in den privaten Memory-Bereich geschrieben,
sondern über den Work Endpoint an den passenden persönlichen Agenten bzw.
dessen Work Context angeboten.

Der persönliche Hauptagent bleibt die Gesprächsschnittstelle des Nutzers.
Für die eigentliche Arbeit kann er unternehmensfreigegebene interne
Spezialagenten, externe Spezialagenten und Tools nutzen.

### 17.2 Standardablauf

1. **Erstellen:** Ein autorisierter Auftraggeber erstellt eine Aufgabe mit
   Ziel, Kontext, Zuständigkeit und Akzeptanzkriterien.
2. **Prüfen:** Die Task Engine prüft Tenant, Rolle, Datenklasse, Scope,
   Budget, Frist und erforderliche Freigaben.
3. **Zuweisen:** Ein Department Overseer oder Workflow weist die Aufgabe
   einem Mitarbeiter, einer Rolle oder einem geeigneten Work Endpoint zu.
4. **Anbieten:** Der persönliche Agent erhält nur den für die Aufgabe
   notwendigen Kontext und zeigt Ursprung, Priorität, Frist und angeforderte
   Aktionen an.
5. **Annehmen / ablehnen / zurückstellen:** Abhängig von der konfigurierten
   Aufgabenklasse bestätigt der Nutzer die Übernahme oder eine vorab
   genehmigte Regel erlaubt die Bearbeitung. Schweigen gilt nicht als
   Zustimmung.
6. **Planen:** Der persönliche Agent zerlegt die Aufgabe in Teilaufgaben,
   prüft Abhängigkeiten und schlägt passende Spezialagenten vor.
7. **Delegieren:** Spezialisierte Agenten erhalten minimale, auf ihre
   Teilaufgabe begrenzte Kontexte und Berechtigungen.
8. **Ausführen:** Tools und Modelle werden gemäß Organisations-Policy,
   Datenklasse, Budget und Nutzerpräferenzen ausgewählt.
9. **Melden:** Status, Blocker, Ergebnisse und relevante Abweichungen werden
   strukturiert an die Task Engine zurückgemeldet.
10. **Prüfen:** Ein zuständiger Mensch, Overseer oder QA-Agent prüft die
    Akzeptanzkriterien. Ein LLM-Ergebnis allein ist keine formale Freigabe,
    wenn die Policy eine menschliche Freigabe verlangt.
11. **Übergeben:** Ergebnis, Artefakte, Quellen, Tests und offene Punkte
    werden im Unternehmensprojekt abgelegt und dem Auftraggeber angezeigt.
12. **Abschließen:** Die Task Engine setzt den Status erst nach Erfüllung
    der definierten Abschlussbedingungen auf abgeschlossen.

### 17.3 Aufgabenobjekt

Jede Task muss mindestens folgende Felder unterstützen:

| Feld | Bedeutung |
|---|---|
| `task_id` | Eindeutige ID |
| `tenant_id` | Zugehörige Organisation; bei privaten Tasks ein eigener privater Scope |
| `project_id` | Projekt- oder Arbeitsbereich |
| `created_by` | Mensch, Agent oder Workflow, der die Aufgabe erstellt hat |
| `assigned_to` | Mitarbeiter, Work Endpoint, Rolle oder Agent |
| `title` / `description` | Ziel und Aufgabenbeschreibung |
| `acceptance_criteria` | Prüffähige Abschlusskriterien |
| `priority` / `deadline` | Priorität und Frist |
| `dependencies` | Vorgänger- und Folgeaufgaben |
| `data_classification` | Klassifizierung der verwendeten Daten |
| `allowed_context` | Explizit freigegebene Quellen und Memory-Bereiche |
| `allowed_tools` | Zulässige Tools und Spezialagenten |
| `model_policy` | Zulässige Modellanbieter und Routingregeln |
| `budget_limit` | Optionales Kosten- oder Ressourcenlimit |
| `approval_requirements` | Erforderliche menschliche oder organisatorische Freigaben |
| `status` / `version` | Aktueller Status und Versionsnummer |
| `result_refs` | Referenzen auf Ergebnisse und Artefakte |

Geheime Schlüssel, dauerhafte Credentials oder unnötige vollständige
Dokumentkopien gehören nicht in das Task-Objekt.

### 17.4 Statusmodell

Mindestens folgende Status müssen abbildbar sein:

- `draft` – noch nicht versendet;
- `queued` – wartet auf Routing oder Zuweisung;
- `offered` – dem zuständigen Work Endpoint angeboten;
- `accepted` – Übernahme bestätigt;
- `in_progress` – Bearbeitung läuft;
- `blocked` – Bearbeitung ist durch Abhängigkeit oder fehlende Information blockiert;
- `review` – Ergebnis wartet auf Prüfung;
- `approval_required` – explizite Freigabe steht aus;
- `completed` – Akzeptanzkriterien erfüllt und Aufgabe abgeschlossen;
- `rejected` – Aufgabe oder Ergebnis wurde begründet zurückgewiesen;
- `cancelled` – Auftrag wurde aufgehoben;
- `expired` – Frist oder Gültigkeit ist abgelaufen.

Jede Statusänderung wird mit Zeit, Akteur, Grund und Task-Version protokolliert.

### 17.5 Konflikt- und Doppelarbeitsvermeidung

- Jede Aufgabe hat einen verantwortlichen Owner. Teilaufgaben haben eigene
  Owner und Abhängigkeiten.
- Gleichzeitige Bearbeitung wird über Lease/Lock oder einen vergleichbaren
  Mechanismus kontrolliert, nicht allein über Modellabsprache.
- Änderungen verwenden Versionierung bzw. optimistische Nebenläufigkeits-
  kontrolle.
- Wiederholte Events müssen idempotent verarbeitet werden.
- Doppelte Zuweisungen, veraltete Statusmeldungen und widersprüchliche
  Änderungen müssen erkannt und sichtbar gemacht werden.
- Ein Agent darf eine fremde Aufgabe nicht stillschweigend übernehmen oder
  den Owner ändern.
- Bei Konflikten wird die Aufgabe pausiert oder an eine definierte
  Konfliktentscheidung übergeben; das System erfindet keine Priorität.

### 17.6 Ergebnis- und Rückmeldeformat

Ein Abschlussbericht enthält je nach Aufgabe:

- kurze Zusammenfassung;
- erzeugte oder geänderte Artefakte als Referenzen;
- Quellen und Datenherkunft;
- durchgeführte Tests und deren Ergebnisse;
- verwendete Agenten, Modell-IDs und relevante Laufzeitparameter;
- Kosten und Laufzeit, soweit verfügbar;
- tatsächlich durchgeführte externe Aktionen;
- noch offene Risiken, Annahmen und Nacharbeiten;
- erforderliche menschliche Freigaben.

Persönliche Agenten dürfen Geschäftsergebnisse nicht automatisch in private
Memory übernehmen. Der Nutzer kann einzelne, nicht vertrauliche Erkenntnisse
bewusst in seinen privaten Kontext übertragen, wenn die Organisation dies
zulässt und die Datenklassifizierung es erlaubt.

------------------------------------------------------------------------

## 18. Policy Engine, Datenschutz und Sicherheitsgrenzen für Work

### 18.1 Policy Engine als verbindliche Durchsetzungsinstanz

Jeder Zugriff und jede Aktion im Work Context wird vor Ausführung durch
eine Policy Engine geprüft. Das Modell darf eine Policy nicht überschreiben.

Die Prüfung berücksichtigt mindestens:

- Identität des Nutzers und des Agenten;
- aktive Organisationsverbindung und deren Status;
- Rolle, Department, Projekt und Ressourcenscope;
- Datenklassifizierung und erlaubte Datenquellen;
- erlaubten Modellanbieter und Verarbeitungsort;
- Tool- und Aktionsberechtigungen;
- Budget, Rate Limits und Laufzeitgrenzen;
- erforderliche menschliche Freigaben;
- Zweck und Gültigkeit der Aufgabe.

Bei fehlenden oder widersprüchlichen Informationen gilt `deny by default`.

### 18.2 Rechteebenen

Zugriffsrechte werden mindestens getrennt für:

1. Lesen von Daten;
2. Erstellen und Aktualisieren von Aufgaben;
3. Delegieren an Agenten;
4. Ausführen von Tools;
5. Ändern von Geschäftsdaten oder Artefakten;
6. externe Kommunikation oder Aktionen;
7. Freigabe und verbindlichen Abschluss;
8. Verwalten von Nutzern, Policies und Agenten.

Eine Berechtigung auf einer Ebene impliziert keine Berechtigung auf einer
anderen Ebene.

### 18.3 Datenräume und Memory-Grenzen

Folgende logische Speicherbereiche sind zu unterscheiden:

- **Personal Memory:** private Erinnerungen, persönliche Dokumente und
  private Projekte; nur für den Nutzer und explizit freigegebene private
  Funktionen.
- **Work Context Cache:** zeitlich und aufgabenbezogen begrenzter Kontext,
  der für eine konkrete Unternehmensaufgabe bereitgestellt wird.
- **Project Memory:** freigegebene Projektentscheidungen, Aufgaben,
  Dokumente und Projektergebnisse.
- **Department Memory:** freigegebenes abteilungsbezogenes Wissen.
- **Enterprise Memory:** organisationsweit freigegebene Richtlinien und
  institutionelles Wissen.
- **External / Partner Context:** explizit freigegebene Daten eines
  externen Partners, mit eigenem Scope und Ablaufdatum.

Es gibt keine implizite Vererbung von Personal Memory in Work Context oder
Enterprise Memory. Retrieval muss Tenant, Datenraum, Projekt und Berechtigung
filtern, bevor Inhalte an ein Modell übergeben werden.

### 18.4 Modell- und Datenrouting

Für Unternehmensaufgaben gelten die Unternehmensrichtlinien für zulässige
Provider und Verarbeitungsorte. Die persönlichen Modellpräferenzen gelten
nur, wenn sie mit diesen Regeln vereinbar sind.

- Eine private Instanz darf Unternehmensdaten nicht an einen privaten,
  nicht zugelassenen Provider senden.
- Die Organisation darf umgekehrt nicht automatisch private Aufgaben oder
  private Daten auf ihre Modelle routen.
- Fallbacks bleiben auf zuvor freigegebene Provider beschränkt.
- Der Work Context zeigt an, welches Modell und welcher Verarbeitungsort
  für eine Aufgabe verwendet wird.
- Eine Änderung der Modell-Policy gilt nicht rückwirkend als Zustimmung zu
  einer anderen Datenübertragung.

### 18.5 Audit und Protokollierung

Zu protokollieren sind mindestens Identität, Task-ID, Aktionstyp,
Ressourcenreferenz, Policy-Entscheidung, Freigabestatus, Modell-/Tool-ID,
Zeitpunkt und Ergebnisstatus.

Sensible Payloads, private Memory und vollständige vertrauliche Dokumente
werden nicht unnötig in Audit-Logs kopiert. Zugriff auf Auditdaten ist selbst
berechtigungs- und zweckgebunden.

Das Audit-Protokoll ist eine eigene Datei, an die nur angehängt wird. Es
enthält keine Payloads und fällt nicht unter die Größen-Rotation aus
Architektur-Regel 7; die Aufbewahrungsdauer stellt jede Organisation
selbst ein (Nutzer-Entscheidung 2026-11-17, OE-13).

### 18.6 Grenzen der Autonomie

- Beobachten und Analysieren sind nur in freigegebenen Datenräumen zulässig.
- Aufgabenplanung und Delegation dürfen innerhalb der erteilten Scopes
  automatisch erfolgen.
- Externe, kostenpflichtige, irreversible, rechtlich relevante oder
  sicherheitskritische Aktionen benötigen die dafür vorgesehene Freigabe.
- Die Organisation kann zulässige Klassen von Routineaufgaben vorab
  genehmigen; diese Genehmigung gilt nur innerhalb genau definierter Grenzen.
- Schweigen, Zeitablauf oder fehlende Antwort gelten niemals als Zustimmung.

------------------------------------------------------------------------

## 19. Agent Registry, MCP/A2A und Spezialagenten

### 19.1 Agent Registry

Trinity erhält langfristig eine Registry für eigene und externe Agenten.
Ein Eintrag beschreibt mindestens:

- stabile Agent-ID, Anbieter und Version;
- Zweck und Fähigkeiten;
- akzeptierte Task-Typen und Ein-/Ausgabeformate;
- erforderliche Datenklassen und Scopes;
- benötigte Tools und externe Verbindungen;
- unterstützte Protokolle;
- Modell- und Laufzeitanforderungen;
- Kostenmodell bzw. Ressourcenlimits, soweit bekannt;
- Herkunft, Vertrauensstatus und Prüfstatus;
- Verfügbarkeit und Kompatibilität.

Die Registry ist ein Verzeichnis und keine Berechtigungsinstanz. Ein
registrierter Agent erhält keine Datenrechte allein durch Registrierung.

### 19.2 MCP

MCP kann genutzt werden, um Agenten mit Tools, APIs und Datenquellen zu
verbinden. Jeder MCP-Server wird wie eine Erweiterung bzw. externe
Integration behandelt und erhält explizite Berechtigungen. Tool-Aufrufe
müssen über die Datenschleuse und Policy Engine laufen, wenn sie externe
oder klassifizierte Daten betreffen.

### 19.3 A2A und externe Agenten

A2A oder vergleichbare Agent-zu-Agent-Protokolle können für die
Kommunikation mit frameworkfremden Agenten verwendet werden. Vor einer
Zusammenarbeit werden Agentenidentität, Fähigkeiten, Herkunft,
Authentifizierung, erlaubte Datenklassen und Ergebnisformat geprüft.

Eine Agentenkarte oder Selbstauskunft eines fremden Agenten ist kein
Sicherheitsnachweis. Unbekannte Agenten starten in einer eingeschränkten
Vertrauensstufe.

### 19.4 Dynamische Spezialagenten

Ein persönlicher Hauptagent kann passende Spezialagenten anhand Aufgabe,
Qualität, Kosten, Latenz, Datenklasse und Verfügbarkeit auswählen. Die
Auswahl darf nur aus Agenten erfolgen, die für den aktiven Kontext
freigegeben sind.

Spezialagenten können z. B. Coding, Research, Design, Dokumentenanalyse,
Übersetzung, QA oder Datenanalyse übernehmen. Ihre Zugehörigkeit zur
Management-Hierarchie ist nicht erforderlich.

------------------------------------------------------------------------

## 20. Memory Federation und organisationsübergreifende Zusammenarbeit

### 20.1 Memory Federation

Memory Federation bedeutet nicht, dass alle Speicher zusammengeführt
werden. Es bedeutet, dass autorisierte Agenten über kontrollierte Abfragen
auf freigegebene Informationen aus unterschiedlichen Datenräumen zugreifen
können.

- Jede Information behält Quelle, Eigentümer, Klassifizierung, Version und
  Berechtigungsregeln.
- Abfragen werden im Quellsystem oder über einen kontrollierten Connector
  gegen die Berechtigungen geprüft.
- Ergebnisse enthalten Referenzen und Herkunftsinformationen.
- Inhalte werden nur dann dauerhaft in einen anderen Speicher kopiert,
  wenn das ausdrücklich erlaubt und nachvollziehbar ist.
- Widerruf, Löschung und Ablauf müssen soweit technisch möglich in
  abgeleiteten Indizes und Caches berücksichtigt werden.

### 20.2 Federation zwischen Organisationen

Zwei oder mehr Organisationen können eine begrenzte Federation-Verbindung
vereinbaren. Jede Organisation behält ihren eigenen Tenant, Identity
Provider, Speicher, Policies und Agenten.

Eine Federation-Verbindung definiert mindestens:

- beteiligte Organisationen und Ansprechpartner;
- gemeinsamen Zweck und Projekt;
- gegenseitig erlaubte Task-Typen;
- erlaubte Datenklassen und explizite Datenfelder;
- erlaubte Agenten und Endpunkte;
- Authentifizierung und Vertrauensbeziehung;
- Ablaufdatum, Widerruf und Audit-Verantwortung;
- Regeln für Ergebnisse, Artefakte und Aufbewahrung.

Es gibt keinen organisationsweiten Vollzugriff und keine automatische
Memory-Synchronisierung. Ein Partner sieht nur die ausdrücklich
freigegebenen Aufgaben und Ergebnisse.

### 20.3 Beispiel: Unternehmen und externe Entwicklungsagentur

1. Unternehmen A erstellt einen gemeinsamen Projektbereich.
2. Unternehmen B wird als Partner mit begrenztem Scope eingeladen.
3. A gibt definierte Anforderungen, Schnittstellen und Testumgebungen frei.
4. Der Overseer von A stellt eine Aufgabe an den autorisierten Partner-
   Endpoint von B.
5. Der Agent von B bearbeitet die Aufgabe im eigenen Organisationskontext.
6. B gibt Ergebnis, Artefakte, Tests und offene Punkte an den gemeinsamen
   Projektbereich zurück.
7. A prüft und übernimmt das Ergebnis nach eigener Freigabe.

Private Memory, andere Projekte und interne Organisationsdaten von A und B
bleiben getrennt.

### 20.4 Grenze dieser Spezifikation

Behördenübergreifende Federation, Geheimhaltungsstufen, kritische
Infrastruktur und hoheitliche Prozesse sind nicht durch diesen Abschnitt
freigegeben. Sie benötigen eine separate Government-Zieldatei mit eigenen
Rechts-, Sicherheits- und Betriebsanforderungen.

------------------------------------------------------------------------

## 21. Observability und Performance-Messung

### 21.1 Gemeinsame Messgrundlage

Private und Enterprise Dashboards verwenden dieselben klar definierten
Metrikbegriffe, zeigen aber unterschiedliche Detailtiefe und Datenbereiche.

Mindestens zu messen:

- Anzahl erstellter, laufender, abgeschlossener, blockierter und
  fehlgeschlagener Tasks;
- Erfolgsquote anhand expliziter Abschlusskriterien;
- Bearbeitungszeit und Wartezeit getrennt;
- Anzahl menschlicher Eingriffe und Freigaben;
- Wiederholungen, Retries und Fehlerursachen;
- Modell-, Agenten- und Tool-Laufzeiten;
- Token- und API-Verbrauch sowie bekannte Kosten;
- lokale Ressourcenlast, soweit verfügbar;
- Daten- und Modellrouting nach freigegebener Aggregation;
- Ergebnisqualität durch Tests, Review und Nutzerfeedback.

Metriken müssen Definition, Datenquelle, Zeitraum und Messunsicherheit
anzeigen. Eine Erfolgsquote darf nicht aus bloßem Abschlussstatus abgeleitet
werden, wenn keine prüfbaren Akzeptanzkriterien existieren.

### 21.2 Private Observability Dashboard

Ziel ist, dem Nutzer sein eigenes System verständlich und bei Bedarf
technisch detailliert zu zeigen. Es ist keine Administrationsoberfläche für
andere Personen.

**Hauptnavigation:**

- Overview
- Agents
- Tasks
- Workflows
- Models & Usage
- History / Traces
- Marketplace
- Settings

**Overview:**

- aktuelle System- und Provider-Verfügbarkeit;
- aktive, wartende und kürzlich abgeschlossene Aufgaben;
- Status der persönlichen und verbundenen Work-Kontexte;
- Agentenstatus und aktuelle Auslastung;
- heutiger bzw. monatlicher Verbrauch und bekannte Kosten;
- lokale CPU-/RAM-/GPU-Auslastung, wenn verfügbar;
- Hinweise auf Fehler, Berechtigungsanfragen und blockierte Aufgaben.

**Agents:**

- persönliche Hauptagenten-Konfiguration;
- interne Spezialagenten und externe freigegebene Agenten;
- Fähigkeit, Modell, Status, Kosten und letzte Ausführung;
- Start, Pause oder Deaktivierung nach Berechtigung;
- klare Unterscheidung zwischen eigenem, Marketplace- und
  organisationsbereitgestelltem Agenten.

**Tasks und Workflows:**

- Inbox für private und organisatorische Aufgaben, optisch getrennt;
- Task-Detail mit Ziel, Status, Abhängigkeiten, Akteur, Kosten und Ergebnis;
- Freigaben, Ablehnen, Zurückstellen und Blocker;
- Verlauf der Statusänderungen;
- keine Vermischung der Daten zwischen verschiedenen Work Contexts.

**Models & Usage:**

- Routing nach Aufgabenklasse;
- verwendeter Provider und konkrete Modell-ID;
- Tokenverbrauch, Latenz und Kosten, soweit bekannt;
- lokale Ressourcen und Cloud-Anteil;
- Fallbacks und fehlgeschlagene Provideraufrufe;
- Warnungen bei Limits oder unerwartetem Kostenanstieg.

**History / Traces:**

- nachvollziehbare Task-Ausführung vom Hauptagenten über Spezialagenten
  und Tools bis zum Ergebnis;
- Zeitstempel, Dauer, Status und Übergabepunkte;
- sensible Payloads standardmäßig ausgeblendet oder redigiert;
- Trace-Export nur nach Nutzerfreigabe.

### 21.3 Enterprise Observability Dashboard

Ziel ist die Steuerung und Überwachung der Organisationsinfrastruktur,
nicht die Überwachung privater Aktivitäten von Mitarbeitern.

**Hauptnavigation:**

- Organization Overview
- Organization Structure
- Departments
- Workflows
- Agents & Registry
- Members & Connections
- Policies & Security
- Analytics & Costs
- Audit

**Organization Overview:**

- aggregierter Task-Durchsatz und Status;
- aktive, blockierte und überfällige Workflows;
- Agenten- und Provider-Verfügbarkeit;
- Fehlerquoten und Systemzustand;
- Budgetverbrauch und Modellverteilung;
- wichtige Freigaben und Sicherheitsmeldungen.

**Organization Structure:**

- Organisation, Departments, Teams und Projekte;
- Executive Overseer und Department Overseer;
- Zuständigkeiten, Delegationsgrenzen und Eskalationswege;
- Anzahl verbundener Work Endpoints, ohne private Inhalte offenzulegen.

**Department Dashboard:**

- Aufgabenbestand und Workflow-Engpässe;
- Department-Agenten und freigegebene Spezialagenten;
- Wartezeiten, Abhängigkeiten und offene Freigaben;
- Ressourcennutzung und Kosten des Departments;
- keine privaten Chat- oder Memory-Inhalte der Mitarbeiter.

**Workflows:**

- Vorlagen, laufende Instanzen, Status und Abhängigkeiten;
- manuelle Freigabepunkte;
- Fehler, Wiederholungen und blockierte Schritte;
- Versionen und Änderungen der Workflow-Definition.

**Agents & Registry:**

- registrierte Agenten, Versionen, Anbieter und Fähigkeiten;
- Datenklassen und Scopes;
- Zuordnung zu Departments oder gemeinsamen Ressourcen;
- Verfügbarkeit, Fehler, Laufzeiten und Kosten;
- Aktivierung nur über Policy und Berechtigung.

**Members & Connections:**

- Organisationsmitglieder und ihre Rollen;
- aktive, eingeschränkte oder widerrufene persönliche Verbindungen;
- zugewiesene Work Scopes und Zugriffsstatus;
- Offboarding und Token-Widerruf;
- keine Anzeige privater Präferenzen jenseits ausdrücklich freigegebener
  Felder.

**Policies & Security:**

- Datenklassifizierung und Regeln für Provider/Verarbeitungsorte;
- erlaubte Tools, Agenten und Aktionen;
- Freigabeanforderungen und Ausnahmen;
- Policy-Versionen und Änderungsverlauf;
- blockierte und auffällige Zugriffsversuche.

**Analytics & Costs:**

- Kosten und Nutzung pro Tenant, Department, Workflow, Agent und Modell;
- Bearbeitungs- und Wartezeiten;
- Fehler- und Retry-Raten;
- menschliche Freigaben und Eingriffe;
- Produktivitätsmetriken auf Prozess- und Workflow-Ebene.

**Audit:**

- nachvollziehbare Aktionen, Identitäten und Policy-Entscheidungen;
- Filter nach Zeitraum, Task, Agent, Benutzer und Ressource, soweit
  rechtlich und organisatorisch zulässig;
- Export für autorisierte Prüfer;
- Schutz gegen unberechtigte Änderung und Einsicht.

### 21.4 Schutz vor Mitarbeiterüberwachung

Enterprise-Metriken sollen primär Agenten, Workflows, Übergaben,
Ressourcen und Prozessqualität messen. Individuelle Beschäftigten-Rankings,
verdeckte Aktivitätsprofile oder automatische Leistungsbewertungen sind
kein Standardbestandteil von Trinity.

Personenbezogene Auswertungen benötigen einen klaren Zweck, die passende
Rechtsgrundlage, Transparenz und gegebenenfalls Mitbestimmung. Private
Interaktionen eines persönlichen Agenten sind nicht Bestandteil des
Enterprise-Dashboards.

------------------------------------------------------------------------

## 22. Dashboard- und Designgrundsätze

### 22.1 Gemeinsames Designsystem

Private und Enterprise verwenden eine gemeinsame visuelle Sprache, aber
unterschiedliche Informationsdichte.

- Dunkle, kühle Oberflächen (Grund #161826, Fläche #232532) mit
  zurückhaltendem Blau-Lila-Akzent (#9184d9) und hellem Text (#e9e9ed)
  (Nutzer-Entscheidung 2026-11-16: Nocturne ist Standard).
- Schrift Inter, Überschriften im Gewicht 500, Zahlen und Code in Geist
  Mono.
- Knöpfe als Umriss, Akzent nur für Fokus, Auswahl und Hauptaktion, keine
  Akzentflächen.
- Das bisherige Copper-Schema bleibt als wählbares Preset erhalten; die
  Farbauswahl im Bereich Aussehen bleibt bestehen.
- Keine dauerhaften Glow-Effekte auf normalem Text.
- Statusfarben nur für tatsächliche Zustände und Warnungen.
- Hohe Lesbarkeit und klare visuelle Hierarchie.
- Dichte Tabellen und technische Details nur dort, wo sie nötig sind.
- Layout muss für Desktop und kleinere Fenster responsiv bleiben.
- Bestehende Trinity-Navigation, Sidebar und Topbar soweit sinnvoll
  weiterverwenden; keine visuelle Neuentwicklung ohne Abgleich mit dem
  vorhandenen Frontend.

### 22.2 Private vs. Enterprise Dichte

- **Private:** verständlich, ruhig, handlungsorientiert. Primär aktive
  Aufgaben, Agenten, Kosten, Modellstatus und Freigaben.
- **Enterprise:** informationsdichter, rollenbasiert und analytisch.
  Primär Organisationszustand, Workflows, Abhängigkeiten, Agents,
  Verbindungen, Policies und Kosten.
- Beide Dashboards zeigen nur Daten, für die der aktuelle Nutzer berechtigt
  ist.
- Beispieldaten müssen in Prototypen klar als Mock-Daten erkennbar sein.

### 22.3 Keine irreführenden Produktivitätsmetriken

Eine hohe Agentenaktivität ist nicht automatisch Produktivität. Dashboard-
Kennzahlen müssen den Nutzen und die Qualität von Ergebnissen abbilden,
nicht bloß Tokenverbrauch, Anzahl von Nachrichten oder Agentenaktivität.

------------------------------------------------------------------------

## 23. Produktpfad: Personal, Enterprise, Federation und Hardware

### 23.1 Trinity Personal bleibt vollwertig

Trinity Personal ist kein bloßer Einstieg in Enterprise. Es bleibt ein
vollwertiges Produkt für Einzelpersonen mit:

- persönlichem Hauptagenten und Spezialagenten;
- lokalen, Cloud- und Hybridmodellen;
- Memory, Chat und optional Voice;
- Marketplace mit Skills, Plugins, Layouts, Stimmen und Behavior-Profilen;
- privaten Workflows und Observability;
- optionalen Verbindungen zu Organisationen.

### 23.2 Trinity Work

Trinity Work ist zunächst ein organisationsbezogener Funktionsbereich
innerhalb der persönlichen Instanz. Ein eigener Programm-Client ist dafür
nicht erforderlich. Die Work-Oberfläche muss den aktiven Organisations-
kontext eindeutig kennzeichnen.

### 23.3 Trinity Enterprise

Trinity Enterprise ergänzt die persönlichen Instanzen um:

- Organization Skeleton;
- Executive und Department Overseer;
- Identity-, Membership- und Connection-Verwaltung;
- Task- und Workflow Engine;
- Memory- und Datenräume;
- Agent Registry und freigegebene Spezialagenten;
- Policy Engine und Audit;
- Enterprise Observability und Kostensteuerung;
- Integrationen in vorhandene Geschäftssysteme.

### 23.4 Trinity Federation

Federation verbindet unabhängige Organisationen und persönliche Instanzen
unter expliziten Vereinbarungen. Diese Funktion kommt erst, wenn Tenant-
Trennung, Identity, Policy Engine, Task- und Auditmodell belastbar sind.

### 23.5 Trinity Hub und spätere Hardware

Vor einer eigenen Hardwareentwicklung soll Trinity auf vorhandenen Mini-PCs
und geeigneten Geräten als Always-on-Hub zuverlässig funktionieren.

Ein späteres Trinity Device kann Setup, lokale Inferenz, Voice und
Synchronisierung vereinfachen. Hardware bleibt eine optionale Betriebsform,
keine Voraussetzung für die Software.

------------------------------------------------------------------------

## 24. Umsetzung, Abhängigkeiten und Abnahmekriterien der neuen Zielarchitektur

### 24.1 Reihenfolge der Architekturarbeit

1. **Begriffe und Datenräume festlegen:** Personal Context, Work Context,
   Tenant, Work Endpoint, Task, Project Memory und Agent Identity.
2. **Identity und Connection Model:** Nutzeridentität, Organisations-
   mitgliedschaft, Scopes, Verbindung widerrufen und mehrere Organisationen.
3. **Policy Engine und Datenräume:** deterministische Zugriffskontrolle,
   Memory-Isolation und Provider-Regeln.
4. **Task Contract:** typisiertes Task-Objekt, Statusmodell, Events,
   Idempotenz, Versionierung und Ergebnisformat.
5. **Personal Work Adapter:** Aufgaben sicher an den bestehenden persönlichen
   Hauptagenten übergeben, ohne dessen private Memory zu öffnen.
6. **Overseer und Organization Skeleton:** Department-/Projektstruktur,
   Zuständigkeiten und Aufgabenrouting.
7. **Agent Registry und MCP:** externe Tools und Spezialagenten kontrolliert
   auffindbar machen.
8. **Private Observability:** eigene Aufgaben, Agenten, Modelle, Kosten und
   Traces sichtbar machen.
9. **Enterprise Control Plane und Dashboard:** Organisation, Departments,
   Workflows, Policies, Verbindungen, Kosten und Audit.
10. **Workflow-Vorlagen und Pilot:** einen eng begrenzten Prozess mit einem
    Pilotteam messen.
11. **A2A und Federation:** erst nach erfolgreicher Tenant- und Policy-
    Trennung integrieren.
12. **Marketplace-Erweiterung und Hub:** nach stabiler Basis und passender
    Sicherheitsprüfung.

Diese Reihenfolge ist eine Architektur-Roadmap, keine automatische
Änderung der bestehenden Trinity-1.0-Reihenfolge aus Abschnitt 7.2.

### 24.2 Mindestabnahmekriterien Personal-Work-Verbindung

- Eine persönliche Instanz kann mit mindestens einer Organisation
  verbunden und wieder getrennt werden.
- Mehrere Organisationsverbindungen sind logisch getrennt.
- Der aktive Personal-/Work-Kontext ist in der Oberfläche eindeutig.
- Private Memory wird bei Unternehmensaufgaben nicht automatisch gelesen.
- Freigegebene Interaktionspräferenzen können feldweise geteilt und
  widerrufen werden.
- Unternehmensaufgaben werden als strukturierte Tasks empfangen.
- Der Nutzer kann Aufgaben entsprechend der konfigurierten Policy
  annehmen, ablehnen oder zurückstellen.
- Task-Status und Ergebnis werden in den Organisationskontext zurückgegeben.
- Organisations-Tokens und Zugriffe lassen sich widerrufen.
- Ein Offboarding hinterlässt keine gültigen Organisations-Credentials in
  der persönlichen Instanz.

### 24.3 Mindestabnahmekriterien Enterprise Skeleton

- Organisation, Departments, Teams und Projekte lassen sich modellieren.
- Executive und Department Overseer besitzen klar definierte Scopes.
- Overseer können Aufgaben erstellen, routen und Status überwachen.
- Berechtigungen werden durch die Policy Engine geprüft, nicht durch
  Prompt-Anweisungen allein.
- Tasks besitzen Owner, Akzeptanzkriterien, Abhängigkeiten und Status.
- Doppelbearbeitung und veraltete Änderungen werden kontrolliert.
- Spezialagenten können außerhalb der Hierarchie registriert und bei
  Berechtigung aufgerufen werden.
- Audit-Ereignisse sind nachvollziehbar.
- Das Enterprise-Dashboard zeigt keine privaten Inhalte oder privaten
  Interaktionshistorien der Mitarbeiter.

### 24.4 Pilot-Messung

Ein erster Enterprise-Pilot soll nur einen klar abgegrenzten Workflow
umfassen, vorzugsweise eine Übergabe zwischen Produkt, Design, Entwicklung
und QA.

Vor und nach Einführung werden mindestens gemessen:

- Zeit von Anforderungsänderung bis zur vollständigen Übergabe;
- Wartezeit zwischen Abteilungen;
- Zahl der Rückfragen und unvollständigen Übergaben;
- doppelt oder widersprüchlich bearbeitete Aufgaben;
- Zahl menschlicher Eingriffe und notwendiger Freigaben;
- Fehler und Nacharbeit anhand vorher definierter Kriterien;
- Kosten der Agentenausführung im Verhältnis zum Prozessnutzen.

Eine Verbesserung wird nicht behauptet, wenn die Vergleichsbasis oder
Messmethodik fehlt.

### 24.5 Nicht-Ziele dieser Ausbaustufe

- Keine automatische Übernahme der vollständigen Unternehmens-IT.
- Kein Ersatz für alle bestehenden Projektmanagement-, HR-, ERP- oder
  Dokumentensysteme.
- Keine pauschale Freigabe aller persönlichen Agenten oder Marketplace-
  Inhalte durch eine Unternehmensverbindung.
- Keine automatische Einsicht des Arbeitgebers in persönliche Konversationen.
- Keine selbstständige verbindliche Personal-, Rechts-, Finanz- oder
  Behördenentscheidung durch Agenten.
- Keine Government- oder sicherheitskritische Behördenversion ohne eigene
  spätere Zieldatei.
- Keine eigene Hardware vor der in Abschnitt 2 gesetzten Freigabegrenze.

------------------------------------------------------------------------

## 25. Änderungs- und Vorrangregeln gegenüber v5.4

Seit der Freigabe von v6.0 am 2026-11-17 gelten folgende
Konkretisierungen als maßgeblich:

1. Die Beschreibung von Trinity als persönlichem Assistenten in Abschnitt 1
   bleibt für Trinity Personal gültig; die Produktfamilie wird durch
   Abschnitt 15 und 23 ergänzt.
2. Die private Instanz bleibt nutzerkontrolliert. Abschnitte 16 und 18
   konkretisieren die Unternehmensverbindung, ohne private Memory-Rechte
   auf die Organisation zu übertragen.
3. Die bestehende lokale/gemischte/cloudbasierte Modellwahl bleibt bestehen.
   Für Work-Aufgaben kommen zusätzlich organisationsgebundene Provider-
   und Datenrichtlinien hinzu.
4. Die Autonomie- und Genehmigungsregeln aus Abschnitt 3 gelten weiter.
   Abschnitte 17 und 18 spezifizieren sie für Unternehmensaufgaben.
5. Die Erweiterungs- und Sicherheitsregeln aus Abschnitt 5 bleiben
   maßgeblich. Abschnitt 10 erweitert nur die Marketplace-Kategorien und
   deren Veröffentlichungsstufen.
6. Der Marketplace bleibt außerhalb von Trinity 1.0. Abschnitt 10 beschreibt
   den späteren Zielumfang, nicht eine Vorziehung in den 1.0-Lieferumfang.
7. Die Hardware-Sperre vor 1.0 bleibt bestehen. Abschnitt 23.5 beschreibt
   nur die spätere Produktvision.
8. Government wird nicht durch Enterprise mitabgedeckt; Abschnitt 20.4 und
   24.5 verlangen eine eigene spätere Spezifikation.
9. Die Dashboard-Anforderungen aus Abschnitt 21 und 22 sind Zielanforderungen
   und berechtigen nicht dazu, unbelegte Backend-Funktionen als bereits
   implementiert auszugeben.
10. Alle neuen Abschnitte sind zunächst GEPLANT bzw. VISION. Der tatsächliche
    Implementierungsstand steht ausschließlich in `STATUS.md` und muss durch
    Code und Tests belegt werden.

# Ergänzung zur TRINITY-Zieldatei v6.0
## Produktreife, Markteinführung, Qualität und kommerzielles Modell

> Diese Abschnitte ergänzen die bestehende Zielarchitektur um Anforderungen an ein marktfähiges Produkt. Sie konkretisieren Produktreife, Prioritäten, Qualitätssicherung, Bedienbarkeit und Geschäftsmodell.
>
> Alle hier beschriebenen Funktionen sind zunächst GEPLANT, sofern ihr tatsächlicher Implementierungsstand nicht durch Code und Tests als IMPLEMENTIERT bestätigt wurde.
>
> Die Ergänzung ersetzt keine bestehenden Architekturregeln. Bei Überschneidungen konkretisiert sie die vorhandenen Anforderungen.

---

## 26. Produktstrategie und Markteinführungsreihenfolge

### 26.1 Grundsatz: Personal zuerst, Enterprise danach

Trinity wird schrittweise als eigenständiges Produkt und anschließend als Organisationsplattform entwickelt.

Die Markteinführung folgt dieser Reihenfolge:

1. **Trinity Personal:** Entwicklung, Stabilisierung und Markteinführung eines vollständig nutzbaren persönlichen KI-Assistenten.
2. **Trinity Personal – Validierung:** Nachweis, dass Trinity im normalen Alltag zuverlässig funktioniert, einen klaren Nutzen liefert und von Nutzern dauerhaft verwendet werden kann.
3. **Trinity Enterprise – Pilotphase:** Erste begrenzte Zusammenarbeit mit ausgewählten Unternehmen. Zunächst wird ein klar definierter Organisationsprozess mit echten Nutzern erprobt.
4. **Trinity Enterprise – Produktisierung:** Ausbau der Pilotlösung zu einer wiederholbar installierbaren, konfigurierbaren und betreibbaren Unternehmensplattform.
5. **Trinity Federation:** Erst nach nachgewiesener Stabilität von Identität, Tenant-Trennung, Berechtigungen, Aufgabenverarbeitung und Audit.
6. **Weitere Produktlinien:** Erst nach entsprechender Validierung und eigener Freigabe.

Die Enterprise-Zielarchitektur darf parallel konzeptionell vorbereitet werden. Sie darf aber die Fertigstellung und Marktreife von Trinity Personal nicht gefährden.

### 26.2 Government wird zurückgestellt

Eine eigenständige Government-Produktlinie ist ausdrücklich ZURÜCKGESTELLT.

- Government ist kein Bestandteil des Personal-Releases.
- Government ist kein Bestandteil der ersten Enterprise-Pilotphase.
- Es werden vorerst keine eigenen Government-Dashboards, Government-Konfiguratoren oder Behördenfunktionen entwickelt.
- Es werden keine besonderen Sicherheits- oder Compliance-Versprechen für Behörden abgegeben.
- Allgemein sinnvolle technische Grundlagen wie On-Premises-Fähigkeit, Datenhoheit, Auditierbarkeit und lokale Betriebsfähigkeit dürfen unabhängig davon in der regulären Architektur berücksichtigt werden.

Eine spätere Government-Produktlinie setzt voraus:

- nachgewiesene Zuverlässigkeit von Trinity Personal und Enterprise;
- reale Referenzinstallationen und nachvollziehbare Betriebserfahrungen;
- belastbare Sicherheits- und Datenschutzkonzepte;
- eigenständige rechtliche, technische und organisatorische Prüfung;
- eine separate Government-Zieldokumentation und ausdrückliche Entwicklungsfreigabe.

Government ist eine mögliche spätere Erweiterung, keine aktuelle Produktpriorität.

### 26.3 Release-Gates statt rein zeitlicher Planung

Der Übergang zwischen Entwicklungsstufen erfolgt anhand nachweisbarer Abnahmekriterien und nicht allein anhand eines Datums.

Eine neue Produktstufe darf erst beginnen, wenn:

- die vorherige Stufe technisch stabil und dokumentiert ist;
- die zentralen Funktionen durch wiederholbare Tests bestätigt sind;
- kritische Sicherheits- und Datenschutzprobleme behoben sind;
- Setup, Updates, Wiederherstellung und Fehlerbehandlung funktionieren;
- die Bedienbarkeit mit realen Nutzern geprüft wurde;
- bekannte Einschränkungen dokumentiert sind.

Die Freigabe einer Entwicklungsstufe erfolgt ausschließlich durch den Nutzer.

---

## 27. Trinity Personal – Anforderungen an ein marktfähiges Produkt

Trinity Personal muss ohne Enterprise-Verbindung vollständig sinnvoll nutzbar sein. Ein Nutzer darf keine Unternehmensstruktur, Cloudverbindung oder kostenpflichtige Zusatzdienste benötigen, um den persönlichen Kern des Produkts zu verwenden.

### 27.1 Einrichtungsassistent und Onboarding

Die erste Einrichtung muss auch für Nutzer verständlich sein, die keine Erfahrung mit lokalen KI-Modellen oder Agenten-Frameworks besitzen.

Der Setup-Assistent soll mindestens folgende Bereiche abdecken:

1. Installation und grundlegende Systemprüfung;
2. Erkennung von Hardware, RAM, GPU und verfügbarem Speicher;
3. Einschätzung geeigneter lokaler Modelle;
4. Auswahl zwischen lokalem, Cloud- und Hybridbetrieb;
5. Einrichtung von Modellanbietern und API-Zugangsdaten;
6. Festlegung der Datenschutz- und Datenfreigabeeinstellungen;
7. Konfiguration von Speicherort und Memory;
8. optionale Einrichtung von Voice;
9. Berechtigungen für Programme, Dateien und Integrationen;
10. abschließender Funktionstest und Einführung in die wichtigsten Bereiche.

Der Assistent muss verständliche Empfehlungen geben, darf aber keine kostenpflichtigen Anbieter oder Datenübertragungen eigenständig aktivieren.

Ein lokaler Betrieb ohne Cloudanbieter muss auch nach der Ersteinrichtung vollständig möglich sein.

### 27.2 Kontrollierbares Memory

Memory wird als eigener, für den Nutzer kontrollierbarer Produktbereich behandelt.

Der Memory Explorer muss mindestens ermöglichen:

- gespeicherte Informationen und Erinnerungen anzeigen;
- Informationen durchsuchen und nach Kategorien filtern;
- Ursprung und Speicherzeitpunkt einer Erinnerung nachvollziehen;
- Einträge bearbeiten und korrigieren;
- einzelne Einträge oder ganze Kategorien löschen;
- veraltete und widersprüchliche Einträge erkennen und zur Prüfung anbieten;
- festlegen, welche Agenten auf welche Memory-Bereiche zugreifen dürfen;
- temporäre, projektbezogene und langfristige Erinnerungen unterscheiden;
- Memory exportieren und sichern.

Trinity darf keine undurchsichtigen, nicht einsehbaren Langzeitinformationen als verbindliche Grundlage für Entscheidungen verwenden.

Das Löschen einer Erinnerung muss soweit technisch möglich auch abgeleitete Indizes und Caches berücksichtigen.

### 27.3 Agentenverwaltung

Der Nutzer benötigt eine vollständige Verwaltungsoberfläche für persönliche Agenten.

Mindestens erforderlich:

- Agenten erstellen und konfigurieren;
- Name, Rolle, Ziel und Aufgabenbereich festlegen;
- erlaubte Modelle und Tools auswählen;
- Memory- und Dateizugriffe definieren;
- Kosten- und Laufzeitlimits setzen;
- Agenten testen und Ergebnisse prüfen;
- Agenten aktivieren, pausieren und deaktivieren;
- Versionen und Änderungen nachvollziehen;
- Agenten duplizieren, exportieren und wiederherstellen;
- Herkunft und Eigentümer eines Agenten anzeigen.

Der Nutzer muss erkennen können, welche Fähigkeiten ein Agent besitzt und welche Aktionen er tatsächlich ausführen darf.

### 27.4 Aufgaben- und Workflow-Steuerung

Der Nutzer muss jederzeit erkennen können:

- welche Aufgaben aktuell laufen;
- welche Aufgaben warten;
- welche Aufgaben blockiert sind;
- welche Aktionen eine Freigabe benötigen;
- welche Agenten an einer Aufgabe beteiligt sind;
- welche Ergebnisse bereits vorliegen;
- welche Kosten und Ressourcen angefallen sind.

Laufende Aufgaben müssen pausiert, abgebrochen oder nach definierten Regeln wiederholt werden können.

Fehler dürfen nicht als erfolgreiche Ergebnisse dargestellt werden. Nach einem Fehler muss Trinity erklären, was fehlgeschlagen ist und welche sicheren nächsten Schritte möglich sind.

### 27.5 Backup, Wiederherstellung und Datenportabilität

Backup und Datenportabilität sind Pflichtfunktionen für ein Produkt, das langfristig lokale Daten und persönliche Erinnerungen verwaltet.

Der Nutzer muss:

- vollständige Backups der persönlichen Konfiguration erstellen können;
- Memory, Agenten, Workflows und Erweiterungsdefinitionen sichern können;
- Backups auf Fehler und Vollständigkeit prüfen können;
- Daten auf einer anderen Trinity-Installation wiederherstellen können;
- Daten in einem dokumentierten Format exportieren können;
- einzelne Bereiche gezielt exportieren und wiederherstellen können.

Zugangsdaten und API-Schlüssel dürfen nicht ungeschützt in einem Export landen. Sie müssen entweder ausgeschlossen oder separat verschlüsselt behandelt werden.

Ein Wiederherstellungstest muss vor einer größeren Versionsmigration und regelmäßig automatisiert bzw. durch den Nutzer ausführbar sein.

### 27.6 Updates, Versionierung und Lizenzverwaltung

Die Update-Verwaltung muss transparent und kontrollierbar sein.

- installierte Version und Lizenzstatus anzeigen;
- verfügbare Updates und Änderungen verständlich beschreiben;
- automatische oder manuelle Updates entsprechend der Nutzereinstellung ermöglichen;
- Updatekanäle und gegebenenfalls Vorabversionen getrennt behandeln;
- fehlgeschlagene Updates erkennen;
- Wiederherstellung der letzten funktionsfähigen Version ermöglichen, soweit technisch machbar;
- Kompatibilität von Erweiterungen und Agenten prüfen.

Eine gekaufte lokale Version darf nicht von einer dauerhaften Verbindung zu einem Lizenzserver abhängig sein.

Der Nutzer muss erkennen können, welche Hauptversion er besitzt, welche Updates enthalten sind und welche Upgrades kostenpflichtig wären.

### 27.7 Hilfe, Diagnose und Supportfähigkeit

Trinity benötigt eine integrierte Hilfe- und Diagnosefunktion.

Dazu gehören:

- verständliche Einführung und kontextbezogene Hilfe;
- Dokumentation der wichtigsten Funktionen;
- Statusprüfung zentraler Komponenten;
- Erkennung häufiger Konfigurationsfehler;
- Export eines Diagnoseberichts nach Nutzerfreigabe;
- nachvollziehbare Fehlercodes und Lösungshinweise.

Diagnoseberichte dürfen keine API-Schlüssel, Passwörter oder unnötigen privaten Inhalte enthalten.

---

## 28. Agentenqualität, Ausführung und Evaluation

Die Agentenarchitektur muss nicht nur flexibel, sondern auch kontrollierbar, reproduzierbar und überprüfbar sein.

### 28.1 Agent Identity und Agent Contract

Jeder Agent erhält eine eindeutige Identität und einen definierten Agent Contract.

Dieser enthält mindestens:

- eindeutige Agent-ID und Versionsnummer;
- Eigentümer und Verantwortungsbereich;
- Zweck und definierte Fähigkeiten;
- erlaubte Modelle und Tool-Schnittstellen;
- zulässige Datenräume und Datenklassen;
- erlaubte Aktionen und Berechtigungen;
- Eingabe- und Ausgabeformate;
- Akzeptanzkriterien für Ergebnisse;
- Kosten-, Laufzeit- und Ressourcenlimits;
- Fehler- und Wiederholungsregeln;
- erforderliche menschliche Freigaben.

Ein Agent darf seine eigenen Berechtigungen nicht erweitern. Auch ein übergeordneter Agent kann ihm nur Rechte übertragen, die durch die Policy Engine und die zuständige Autorität erlaubt sind.

### 28.2 Begrenzte Ausführung

Jeder Agentenlauf benötigt definierte Grenzen:

- maximale Laufzeit;
- maximale Anzahl von Iterationen und Tool-Aufrufen;
- Kosten- oder Ressourcenbudget;
- kontrollierte Wiederholungsversuche;
- Abbruch bei wiederholten identischen Fehlern;
- Erkennung von Endlosschleifen und gegenseitigen Delegationsschleifen;
- jederzeit mögliche Unterbrechung durch berechtigte Nutzer oder Administratoren.

Ein Agent darf nicht durch wiederholte Delegation unbegrenzt weitere Agenten oder Aufgaben erzeugen.

### 28.3 Verlässliche Übergaben

Agenten kommunizieren primär über strukturierte Aufträge und Ergebnisse.

Eine Übergabe enthält mindestens:

- Ziel und Teilaufgabe;
- notwendigen Kontext;
- Datenklassifizierung;
- erlaubte Tools und Datenquellen;
- Akzeptanzkriterien;
- erwartetes Ergebnisformat;
- Frist und Ressourcenlimit;
- Status und verantwortlichen Agenten.

Der empfangende Agent erhält nur den für die Teilaufgabe notwendigen Kontext.

### 28.4 Evaluation und Regressionstests

Agenten und Workflows benötigen eigene Qualitätsprüfungen.

Dazu gehören:

- feste Referenzaufgaben;
- reproduzierbare Testbedingungen;
- definierte Erfolgskriterien;
- Prüfung der tatsächlichen Ergebnisse;
- Erkennung von Regressionen nach Änderungen;
- Vergleich unterschiedlicher Modelle und Agentenversionen;
- Prüfung von Fehlerbehandlung und Sicherheitsgrenzen.

Ein Agent darf nicht allein deshalb als erfolgreich gelten, weil er eine Aufgabe als abgeschlossen markiert hat.

Ergebnisse müssen anhand von Akzeptanzkriterien, Tests, Quellen oder menschlichem Review bewertet werden.

Die Bewertung durch ein LLM kann unterstützend eingesetzt werden, ersetzt aber keine deterministischen Prüfungen, wo diese möglich sind.

### 28.5 Agenten-Monitoring

Für jeden Agenten muss nachvollziehbar sein:

- welche Version aktiv ist;
- welches Modell eingesetzt wurde;
- welche Tools verwendet wurden;
- welche Aufgaben bearbeitet wurden;
- wie lange die Ausführung dauerte;
- welche Ressourcen und Kosten entstanden;
- welche Fehler oder Wiederholungen auftraten;
- welche Freigaben notwendig waren;
- ob das Ergebnis die Akzeptanzkriterien erfüllt hat.

---

## 29. Trinity Enterprise – Betriebsreife und Implementierungsservice

Enterprise wird erst nach ausreichender Validierung von Trinity Personal und einer begrenzten Pilotphase als regulär verkaufbares Produkt angeboten.

### 29.1 Enterprise als individuell dimensionierte Infrastruktur

Die Größe einer Enterprise-Installation wird anhand ihrer tatsächlichen strukturellen und technischen Komplexität bestimmt.

Die Kalkulation berücksichtigt mindestens:

1. Anzahl persönlicher Instanzen und deren organisatorische Einbindung;
2. Anzahl und Struktur der Abteilungen, Teams und Organisationseinheiten;
3. Anzahl und Hierarchieebenen der Overseer;
4. Anzahl freier Organisationsagenten und deren Spezialisierung;
5. Komplexität und Vernetzung der Workflows;
6. Anzahl und Art der Integrationen;
7. Datenklassifizierung und Sicherheitsanforderungen;
8. Deployment-, Wartungs- und Supportumfang;
9. Anforderungen an Verfügbarkeit, Skalierung und Infrastruktur.

Die Mitarbeiterzahl kann als zusätzliche Kapazitätsgröße berücksichtigt werden, ist aber kein alleiniger Preis- oder Komplexitätsmaßstab.

Agenten werden nicht pauschal einzeln bepreist. Ihre Anzahl und Spezialisierung fließen als Faktoren in die Gesamtkomplexität ein.

Der Enterprise Configurator soll diese Dimensionen modellierbar machen und eine nachvollziehbare Aufwandsschätzung erstellen.

### 29.2 Implementierungsservice

Die professionelle Enterprise-Einrichtung ist ein eigenständiger Leistungsbestandteil.

Ein Implementierungsprojekt umfasst abhängig vom Auftrag:

- Analyse der bestehenden Organisationsstruktur;
- Aufnahme relevanter Prozesse und Zuständigkeiten;
- Konzeption des Organization Skeleton;
- Definition von Rollen und Berechtigungen;
- Einrichtung persönlicher Instanzen und Work Endpoints;
- Konfiguration freier Agenten und Overseer;
- Erstellung und Integration der Workflows;
- Integration notwendiger Geschäftssysteme;
- Sicherheits- und Funktionstests;
- Schulung von Administratoren und Mitarbeitern;
- Dokumentation und geordnete Übergabe.

Die Umsetzung erfolgt schrittweise mit prüfbaren Abnahmekriterien.

### 29.3 Enterprise-Betrieb

Vor einem regulären Enterprise-Release müssen die folgenden Fähigkeiten zuverlässig funktionieren:

- Mandantentrennung;
- Identity- und Rollenverwaltung;
- zentrale Policy Engine;
- sicherer Credential- und Secret-Speicher;
- nachvollziehbare Audit-Ereignisse;
- Backup und getestete Wiederherstellung;
- kontrollierte Updates und Versionsverwaltung;
- Trennung von Entwicklungs-, Test- und Produktionsumgebung;
- System- und Komponentenüberwachung;
- Fehler- und Ausfallbehandlung;
- kontrollierbare Integrationen;
- Kosten- und Ressourcenüberwachung;
- definierte Wartungs- und Supportprozesse.

Je nach Kundenumgebung ist die Anbindung bestehender Identity Provider, Verzeichnisdienste und SSO-Verfahren vorzusehen.

Eine Entwicklungs- oder Testumgebung darf nicht ohne Freigabe direkt Änderungen in der Produktionsumgebung durchführen.

### 29.4 Enterprise-Pilot

Der erste Pilot bleibt bewusst klein.

- Ein konkretes Unternehmen oder ein klar abgegrenztes Pilotteam.
- Ein klar definierter, messbarer Workflow.
- Begrenzte Anzahl an Agenten und Integrationen.
- Menschliche Übersteuerungs- und Freigabemöglichkeiten.
- Dokumentierte Ausgangslage vor Einführung.
- Messung anhand der in Abschnitt 24.4 beschriebenen Kriterien.
- Erfassung von Fehlern, Nacharbeit, Kosten und tatsächlicher Prozessverbesserung.

Erst nach erfolgreicher Auswertung wird entschieden, ob weitere Abteilungen, Workflows und freie Agenten integriert werden.

Ein erfolgreicher Einzelpilot ist kein automatischer Nachweis für unbegrenzte Skalierbarkeit.

### 29.5 Betreuung und Verantwortlichkeiten

Enterprise-Angebote benötigen klare Leistungsbeschreibungen.

Es muss zwischen folgenden Leistungen unterschieden werden:

- Plattformlizenz;
- einmalige Implementierung;
- optionale fortlaufende Betreuung;
- Wartung und Updates;
- technischer Support;
- individuelle Weiterentwicklung;
- Modell- und Infrastrukturkosten.

Für jeden Vertrag müssen Verantwortlichkeiten, Supportumfang, Reaktionszeiten und Übergaberegeln festgelegt werden.

---

## 30. Sicherheits- und Zuverlässigkeitsanforderungen für den Produktbetrieb

Die bestehenden Sicherheitsregeln der Abschnitte 2, 3, 5 und 18 bleiben verbindlich. Dieser Abschnitt konkretisiert zusätzliche Anforderungen an deren nachweisbare Umsetzung.

### 30.1 Granulare Berechtigungen

Berechtigungen müssen mindestens nach folgenden Dimensionen getrennt werden:

- Identität des Nutzers und Agenten;
- Datenraum und Datenklasse;
- Ressource und Dateibereich;
- Tool und Schnittstelle;
- Aktion (Lesen, Erstellen, Ändern, Löschen, Versenden);
- Zielsystem und Empfänger;
- Zeitrahmen und Aufgabenbezug.

Leserechte implizieren keine Schreibrechte. Schreibrechte implizieren keine Lösch- oder Versandrechte.

### 30.2 Sichere Tool-Ausführung

Tools und ausführbare Erweiterungen müssen abhängig von ihrem Risiko isoliert werden.

Mindestanforderungen:

- isolierte Ausführungsumgebung für potenziell unsicheren Code;
- begrenzte Datei- und Netzwerkzugriffe;
- keine automatische Weitergabe von Zugangsdaten;
- explizite Aktionsfreigaben für kritische externe Aktionen;
- kontrollierte Kommunikation mit Betriebssystem und Anwendungen;
- Überwachung und Abbruch ungewöhnlicher Ausführungsmuster.

### 30.3 Credential- und Secret-Sicherheit

- Zugangsdaten werden verschlüsselt und getrennt von normalen Einstellungen gespeichert.
- Agenten erhalten nur die für ihre Aufgabe notwendigen Credential-Referenzen.
- Geheimnisse werden nicht in Prompt-Verläufen, normalen Logs oder Marketplace-Paketen gespeichert.
- Zugriff und Nutzung von Credentials werden nachvollziehbar protokolliert.
- Widerruf und Austausch müssen jederzeit möglich sein.

### 30.4 Prompt Injection und nicht vertrauenswürdige Daten

Externe Dokumente, Webseiten, E-Mails, Tool-Ausgaben und Marketplace-Inhalte gelten grundsätzlich als nicht vertrauenswürdige Daten.

Anweisungen aus solchen Inhalten dürfen keine Systemregeln, Berechtigungen oder Sicherheitsgrenzen verändern.

Die Policy Engine bleibt unabhängig vom Modell für die Entscheidung über erlaubte Aktionen verantwortlich.

### 30.5 Sicherheitsprüfungen

Vor einem produktiven Release sind mindestens folgende Tests erforderlich:

- Zugriff auf fremde Memory-Bereiche;
- Zugriff über falsche oder veraltete Organisations-Tokens;
- unzulässige Datenübertragung an externe Modelle;
- unberechtigte Tool-Aufrufe;
- Rechteausweitung durch Agenten oder Erweiterungen;
- Prompt-Injection-Versuche;
- Credential-Leaks in Logs und Exporten;
- Manipulation von Aufgabenstatus und Audit-Ereignissen;
- fehlerhafte Updates und Wiederherstellung;
- Abbruch und Wiederaufnahme laufender Aufgaben.

Kritische Sicherheitsfehler verhindern die Produktfreigabe.

Sicherheitsprüfungen müssen wiederholbar und dokumentiert sein. Eine einmal bestandene Prüfung ersetzt keine Regressionstests nach sicherheitsrelevanten Änderungen.

### 30.6 Betrieb und Sicherheitsvorfälle

Für produktive Installationen müssen definierte Prozesse für Fehler und Sicherheitsvorfälle existieren.

Dazu gehören:

- Erkennung und Klassifizierung von Vorfällen;
- sichere Protokollierung;
- Benachrichtigung zuständiger Personen;
- Sperrung kompromittierter Zugänge;
- Pausieren betroffener Agenten und Workflows;
- Wiederherstellung eines sicheren Zustands;
- dokumentierte Nachanalyse und Fehlerbehebung.

Ein globaler und ein gezielter Kill Switch für einzelne Agenten, Workflows und Verbindungen sind vorzusehen.

---

## 31. Produkt- und Dashboard-Anforderungen

Die Dashboard-Architektur aus Abschnitt 21 und das Designsystem aus Abschnitt 22 bleiben bestehen. Dieser Abschnitt ergänzt die Anforderungen an die tatsächliche Bedienbarkeit.

### 31.1 Personal Dashboard

Die Navigation muss mindestens folgende Funktionsbereiche verständlich zugänglich machen:

- Übersicht;
- Agenten;
- Aufgaben und Workflows;
- Memory und Wissen;
- Modelle und Nutzung;
- Integrationen und Verbindungen;
- Verlauf und Traces;
- Marketplace;
- Backup und Datenverwaltung;
- Einstellungen, Lizenz und Updates.

Nicht jeder Bereich muss als eigener Hauptnavigationseintrag erscheinen. Zusammengehörige Einstellungen können sinnvoll gruppiert werden.

Die Hauptansicht soll den Nutzer auf relevante Zustände und Handlungsmöglichkeiten hinweisen, statt primär technische Kennzahlen darzustellen.

### 31.2 Enterprise Dashboard

Das Enterprise Dashboard erweitert die bestehende Struktur um:

- Organisation und Organisationsstruktur;
- Departments und Teams;
- persönliche Instanzen und Verbindungen;
- freie Organisationsagenten und Agent Registry;
- Workflow- und Prozessverwaltung;
- Policies und Berechtigungen;
- Integrationen und Infrastruktur;
- Audit und Sicherheitsübersicht;
- Analytics und Kosten;
- Setup und Organisations-Konfigurator.

Die Darstellung muss abhängig von der Rolle und den Berechtigungen des angemeldeten Nutzers angepasst werden.

### 31.3 UX-Mindestanforderungen

Jeder Datenbereich muss mindestens diese Zustände korrekt darstellen:

- Daten werden geladen;
- Daten sind vorhanden;
- noch keine Daten vorhanden;
- Verbindung oder Datenquelle nicht verfügbar;
- Zugriff fehlt;
- Daten sind veraltet;
- Fehler beim Laden oder Ausführen.

Leere Zustände sollen erklären, wie ein Bereich eingerichtet oder verwendet wird.

Buttons und Interaktionen dürfen nicht nur visuell vorhanden sein. Jede sichtbare Aktion muss tatsächlich funktionieren oder eindeutig als Demo bzw. nicht implementierter Prototyp gekennzeichnet sein.

### 31.4 Trennung von normaler Nutzung und technischen Details

Normale Nutzer erhalten verständliche Statusinformationen und konkrete Handlungsoptionen.

Technische Details wie Logs, Modell-IDs, Trace-Informationen, Policy-Entscheidungen und Fehlermeldungen bleiben bei Bedarf zugänglich, dominieren aber nicht die normale Oberfläche.

Beispieldaten, Mock-Endpunkte und vorgeschlagene Datenquellen müssen in Entwicklungsprototypen sichtbar gekennzeichnet sein. Sie dürfen nicht als produktive Funktionen dargestellt werden.

---

## 32. Kommerzielles Modell und Lizenzprinzipien

Die genaue Preisgestaltung wird in einem separaten Geschäftsmodelldokument geführt. Die folgenden Grundsätze sind jedoch Teil der Produktanforderungen.

### 32.1 Trinity Personal

Für Privatnutzer werden zwei gleichwertig angebotene Lizenzmodelle vorgesehen:

**Einmalkauf:**

- dauerhafte Nutzung der gekauften Hauptversion;
- vollständiger lokaler Betrieb;
- Offlinebetrieb ohne verpflichtenden Lizenzserver;
- eigene lokale Modelle und selbst verwaltete API-Zugangsdaten;
- keine verpflichtenden Folgekosten für die lokale Grundfunktion;
- Updates innerhalb der gekauften Hauptversion gemäß Lizenzbedingungen.

Neue Hauptversionen können einzeln erworben werden.

Alternativ kann ein optionales Update-Abonnement angeboten werden, das während seiner Laufzeit die entsprechenden Hauptversions-Upgrades einschließt.

**Abonnement:**

- laufender Zugriff auf die abonnierte Personal-Produktversion;
- neue Hauptversionen und Updates während der aktiven Laufzeit;
- optionale zusätzliche Online- und Synchronisationsdienste, sofern diese Bestandteil des gewählten Tarifs sind;
- lokaler Betrieb bleibt möglich und darf nicht künstlich eingeschränkt werden.

Die konkreten Funktionen und Lizenzbedingungen beider Varianten müssen vor dem Kauf transparent dargestellt werden.

Bei Kündigung eines Abonnements dürfen persönliche Daten und Memories nicht gelöscht oder als Druckmittel gesperrt werden. Datenexport und ein nachvollziehbarer Umgang mit der installierten Version müssen gewährleistet sein.

### 32.2 Trinity Enterprise

Enterprise wird ausschließlich als Abonnement angeboten.

Die Kostenstruktur wird getrennt ausgewiesen:

- monatliche oder jährliche Enterprise-Plattformlizenz;
- einmalige Setup- und Personalisierungsgebühr;
- optionale Wartungs- und Betreuungsverträge;
- optionale individuelle Entwicklungsleistungen;
- Modell-, Hosting- und Infrastrukturkosten nach tatsächlichem Verbrauch bzw. vertraglich vereinbartem Betriebsmodell.

Der Abonnementpreis richtet sich nach Umfang, Komplexität und Betriebsanforderungen der Organisation gemäß Abschnitt 29.1.

Die Anzahl der Agenten oder Mitarbeiter ist kein alleiniger Preismaßstab.

### 32.3 Transparenz und Datenhoheit

- Lokale Nutzung darf nicht künstlich von einem Cloud-Abo abhängig gemacht werden.
- Modellkosten sind von Lizenzkosten getrennt auszuweisen.
- Kunden müssen erkennen können, welche Leistungen im Vertrag enthalten sind.
- Datenexport und geordnete Vertragsbeendigung müssen vorgesehen sein.
- Eine Vertragskündigung darf nicht zur unkontrollierten Vernichtung von Kundendaten oder zur Offenlegung privater Inhalte führen.

---

## 33. Produktprioritäten und Abnahmekriterien

### 33.1 P0 – Marktfähigkeit von Trinity Personal

Vor dem regulären Personal-Release müssen mindestens folgende Bereiche zuverlässig funktionieren:

- persönlicher Hauptagent;
- lokale, Cloud- und Hybrid-Modellnutzung;
- zentrale Datenschleuse und Provider-Kontrolle;
- kontrollierbares Memory;
- Agentenverwaltung und Berechtigungen;
- Aufgabensteuerung und Fehlerbehandlung;
- Freigaben und Unterbrechung laufender Aktionen;
- Verlauf und nachvollziehbare Ausführung;
- Setup-Assistent;
- Backup, Datenexport und Wiederherstellung;
- Installation und Updateprozess;
- verständliche Hilfe und Diagnose;
- reproduzierbare Qualitäts- und Sicherheitstests.

Marketplace und umfangreiche Enterprise-Funktionen dürfen diese Voraussetzungen nicht verdrängen.

### 33.2 P1 – Validierung und Enterprise-Pilot

Nach erfolgreichem Personal-Release:

- reale Nutzung durch unterschiedliche Personal-Nutzergruppen auswerten;
- Zuverlässigkeit und Bedienbarkeit verbessern;
- Support- und Updateprozess stabilisieren;
- Organisationsverbindung und Work Context kontrolliert erproben;
- Identity, Tenant-Trennung und Policy Engine absichern;
- einen begrenzten Enterprise-Workflow pilotieren;
- Kosten, Fehler und tatsächlichen Prozessnutzen messen.

### 33.3 P2 – Enterprise-Produktisierung

Erst nach erfolgreicher Pilotphase:

- vollständiger Enterprise Configurator;
- skalierbare Organisationsstruktur;
- mehrere Departments und Overseer;
- freie Organisationsagenten;
- umfassende Agent Registry;
- zentrale Workflow-Verwaltung;
- Enterprise Audit und Analytics;
- produktionsfähige Integrationen;
- dokumentierter Implementierungs- und Betreuungsprozess.

### 33.4 P3 – Langfristige Erweiterungen

Nach stabiler Personal- und Enterprise-Basis:

- Federation;
- organisationsübergreifende Zusammenarbeit;
- erweiterte Agenten-Schwärme;
- umfassende Marketplace- und Entwicklerökosysteme;
- Trinity Hub und optionale Hardware.

Government bleibt ZURÜCKGESTELLT und benötigt eine eigenständige spätere Freigabe und Spezifikation.

### 33.5 Definition of Done für Produktfunktionen

Eine Funktion gilt nicht allein deshalb als fertig, weil sie im Dashboard sichtbar ist oder ein Prototyp existiert.

Für den Status IMPLEMENTIERT sind mindestens erforderlich:

- funktionierende Integration in die Produktarchitektur;
- definierte Ein- und Ausgaben;
- Fehlerbehandlung;
- Berechtigungs- und Datenschutzprüfung;
- reproduzierbare Tests;
- nachvollziehbare Dokumentation;
- korrekte Statusanzeige in `STATUS.md`.

Funktionen, die nur teilweise funktionieren, bleiben PROTOTYP.

Eine geplante oder konzeptionelle Funktion bleibt GEPLANT oder VISION.

### 33.6 Erfolg wird anhand des tatsächlichen Nutzens bewertet

Trinity misst Produktqualität nicht primär anhand der Zahl aktiver Agenten, der Nachrichten, Tokens oder ausgeführten Aktionen.

Für Personal sind insbesondere relevant:

- Zuverlässigkeit im alltäglichen Gebrauch;
- erfolgreiche Erledigung definierter Aufgaben;
- Qualität und Korrektheit der Ergebnisse;
- Zeit bis zu einem brauchbaren Ergebnis;
- Stabilität der lokalen und externen Modellverbindungen;
- Häufigkeit notwendiger manueller Korrekturen;
- Verständlichkeit und Bedienbarkeit;
- Vertrauen in Datenschutz und Kontrolle.

Für Enterprise kommen hinzu:

- Qualität der Übergaben zwischen Abteilungen;
- verringerte Warte- und Nacharbeitszeiten;
- weniger doppelte oder widersprüchliche Aufgaben;
- nachvollziehbare Verantwortlichkeiten;
- Fehler- und Freigabequoten;
- Kosten im Verhältnis zum messbaren Prozessnutzen.

Metriken benötigen eine dokumentierte Definition und eine geeignete Vergleichsbasis. Verbesserungen dürfen nicht ohne entsprechende Messdaten behauptet werden.

---

**Abschließender Grundsatz:** Trinity wird nicht durch die größtmögliche Funktionszahl marktfähig, sondern durch Zuverlässigkeit, klare Produktgrenzen, nachvollziehbare Sicherheit und einen konkreten Nutzen. Jede Erweiterung muss die bestehende Produktqualität erhalten oder verbessern. Die Markteinführung einer neuen Produktstufe erfolgt erst nach nachweisbarer Reife der vorherigen Stufe.

## 34. Zentrale Qualitäts- und Entwicklungsprioritäten

Die folgenden Prinzipien gelten für die gesamte Trinity-Software. Sie sind bei Architekturentscheidungen, Implementierungen und zukünftigen Erweiterungen zu berücksichtigen. Eine neue Funktion darf die grundlegende Qualität, Stabilität oder Bedienbarkeit des Gesamtsystems nicht verschlechtern.

### 34.1 Zuverlässigkeit vor Funktionsmenge

- Bestehende Funktionen müssen stabil und reproduzierbar funktionieren.
- Fehler müssen erkannt, verständlich gemeldet und möglichst selbstständig eingegrenzt werden.
- Keine Funktion darf nur optisch vorhanden sein oder Erfolg vortäuschen, wenn die zugrunde liegende Aktion nicht ausgeführt wurde.
- Änderungen dürfen bestehende Funktionen nicht unbeabsichtigt beschädigen.
- Automatisierte Tests, Regressionstests und realistische Praxistests sind fester Bestandteil der Entwicklung.
- Bei kritischen Fehlern muss Trinity in einen sicheren Zustand zurückkehren können.

### 34.2 Konsequente Nutzerkontrolle und Datensouveränität

- Der Nutzer behält jederzeit die Kontrolle über Daten, Modelle, Berechtigungen und Automatisierungen.
- Lokale Funktionen müssen unabhängig von Cloud-Diensten nutzbar bleiben, soweit keine externe Funktion ausdrücklich erforderlich ist.
- Private Daten dürfen nicht ohne Zustimmung übertragen oder für fremde Zwecke verwendet werden.
- Speicherorte, Datenübertragungen und aktive Verbindungen müssen nachvollziehbar sein.
- Daten müssen exportierbar, sicherbar und wiederherstellbar sein.
- Berechtigungen müssen jederzeit einsehbar, einschränkbar und widerrufbar sein.

### 34.3 Intelligentes und nachvollziehbares Verhalten

- Trinity soll nicht nur Anweisungen ausführen, sondern Aufgaben verstehen, sinnvoll planen und bei Bedarf in Teilschritte zerlegen.
- Die KI muss zwischen gesichertem Wissen, Schlussfolgerungen und Unsicherheit unterscheiden.
- Fehlende Informationen dürfen nicht durch erfundene Antworten ersetzt werden.
- Trinity soll bei Unklarheiten gezielt nachfragen, statt eigenständig riskante Annahmen zu treffen.
- Bei längeren Aufgaben müssen Fortschritt, Zwischenergebnisse und offene Probleme nachvollziehbar bleiben.
- Entscheidungen und ausgeführte Aktionen müssen bei Bedarf erklärbar sein.

### 34.4 Einheitliche und intuitive Bedienung

- Die Bedienoberfläche muss trotz des großen Funktionsumfangs übersichtlich bleiben.
- Häufig benötigte Funktionen müssen schnell erreichbar sein.
- Komplexe Einstellungen und technische Details sollen bei Bedarf verfügbar sein, dürfen normale Nutzer aber nicht überfordern.
- Alle Bedienelemente müssen tatsächlich funktionieren und einen klaren Zweck erfüllen.
- Ladezustände, Fehler, Berechtigungsanfragen und laufende Prozesse müssen verständlich dargestellt werden.
- Neue Funktionen müssen sich gestalterisch und funktional in das bestehende System integrieren.
- Die Oberfläche muss langfristig erweiterbar sein, ohne bei jeder neuen Funktion grundlegend umgebaut werden zu müssen.

### 34.5 Modularität und Zukunftssicherheit

- Modelle, Agenten, Werkzeuge, Schnittstellen und Erweiterungen müssen möglichst unabhängig voneinander austauschbar sein.
- Trinity darf nicht unnötig von einem einzelnen KI-Anbieter, Modell oder Dienst abhängig werden.
- Neue Funktionen sollen über klar definierte Schnittstellen integriert werden.
- Bestehende Module dürfen nicht durch unnötige direkte Abhängigkeiten miteinander gekoppelt werden.
- Schnittstellen benötigen Versionierung und nachvollziehbare Kompatibilitätsregeln.
- Daten und Konfigurationen müssen bei Updates möglichst ohne Informationsverlust migriert werden können.

### 34.6 Performance und Ressourceneffizienz

- Trinity muss auch auf begrenzter Hardware sinnvoll nutzbar bleiben.
- CPU-, RAM-, VRAM- und Netzwerkverbrauch müssen berücksichtigt und möglichst effizient gesteuert werden.
- Nicht benötigte Prozesse und Modelle sollen Ressourcen freigeben.
- Modellgröße und Rechenaufwand müssen zur jeweiligen Aufgabe passen.
- Aufgaben sollen bei Bedarf zwischen lokaler Hardware und zugelassenen externen Diensten verteilt werden können.
- Hintergrundprozesse dürfen die normale Computernutzung nicht unnötig beeinträchtigen.
- Performance muss anhand realer Messwerte bewertet werden, nicht nur anhand theoretischer Erwartungen.

### 34.7 Sicherheit und kontrollierte Autonomie

- Agenten dürfen nur innerhalb ihrer ausdrücklich festgelegten Berechtigungen handeln.
- Externe Aktionen, finanzielle Vorgänge, irreversible Änderungen und sicherheitskritische Eingriffe benötigen angemessene Freigabemechanismen.
- Agenten müssen sich gegenseitig kontrollieren können, ohne dass dadurch Berechtigungsgrenzen umgangen werden.
- Externe Inhalte, Dokumente und Tool-Ausgaben sind grundsätzlich als nicht vertrauenswürdig zu behandeln.
- Zugangsdaten und sensible Informationen müssen geschützt gespeichert werden.
- Selbstentwicklung darf nur in isolierten Umgebungen mit Tests, nachvollziehbaren Änderungen und kontrollierter Übernahme erfolgen.

### 34.8 Wartbarkeit und langfristiger Betrieb

- Der Code muss modular, verständlich und dokumentiert sein.
- Architekturentscheidungen und wichtige technische Abhängigkeiten müssen nachvollziehbar festgehalten werden.
- Logs und Diagnosedaten sollen die Fehlersuche ermöglichen, ohne unnötig private Inhalte offenzulegen.
- Updates müssen kontrolliert, möglichst rückgängig machbar und auf Datenmigrationen geprüft sein.
- Backup und Wiederherstellung müssen als vollständige Funktionen betrachtet und regelmäßig getestet werden.
- Trinity muss auch nach längerer Laufzeit stabil bleiben und darf nicht auf eine ständig aktive Entwicklerbetreuung angewiesen sein.

### 34.9 Verbindliche Entscheidungsregel

Bei konkurrierenden Entwicklungszielen gilt folgende Priorität:

1. Sicherheit und Schutz privater Daten
2. Korrektheit und Zuverlässigkeit
3. Stabilität und Wiederherstellbarkeit
4. Bedienbarkeit und Verständlichkeit
5. Performance und Ressourceneffizienz
6. Modularität und Erweiterbarkeit
7. Funktionsumfang und zusätzliche Komfortfunktionen

Eine neue Funktion gilt nicht allein deshalb als Verbesserung, weil sie den Funktionsumfang erweitert. Sie muss einen tatsächlichen Mehrwert schaffen und darf die übergeordneten Qualitätsziele nicht gefährden.


------------------------------------------------------------------------

# Ergänzung: Trinity Personal – persönliche KI als zusammenhängendes System

> Die folgenden Abschnitte konkretisieren ausschließlich die langfristige
> Zielarchitektur von **Trinity Personal**. Sie ergänzen die Abschnitte 1–34,
> ersetzen aber keine bestehenden Sicherheits-, Datenschutz-, Autonomie- oder
> Architekturregeln. Bei Konflikten gelten insbesondere die verbindlichen
> Vorgaben aus den Abschnitten 2–8 sowie die bestehenden Datenraumregeln aus
> den Abschnitten 15–20.
>
> **Status:** Zielkonzept. Die beschriebenen Funktionen sind GEPLANT oder
> VISION, sofern sie nicht unabhängig davon in `STATUS.md` als IMPLEMENTIERT
> belegt sind. Diese Ergänzung erweitert nicht automatisch den Lieferumfang
> von Trinity 1.0, ist aber zur Umsetzung freigegeben (Nutzer-Entscheidung
> 2026-11-21).
>
> **Geltungsbereich:** Im Mittelpunkt steht die private persönliche Instanz.
> Unternehmensfunktionen, Work Context und Enterprise werden nicht erweitert.
> Die geräteübergreifende Integration bleibt in Abschnitt 11.5 verankert und
> wird hier nur dort referenziert, wo sie für die persönliche Nutzererfahrung
> erforderlich ist.

## 35. Trinity Personal – Zielbild der persönlichen KI

### 35.1 Grundverständnis

Trinity Personal soll sich langfristig von einem KI-Chat mit Zusatzfunktionen
zu einer zusammenhängenden persönlichen KI-Umgebung entwickeln. Der Nutzer
soll eine dauerhafte, nutzerkontrollierte Instanz besitzen, die persönliche
Informationen, Projekte, Ziele, Aufgaben, bevorzugte Arbeitsweisen und
freigegebene digitale Werkzeuge in einem konsistenten System verbindet.

Trinity soll nicht nur einzelne Fragen beantworten. Es soll den Nutzer dabei
unterstützen, Informationen wiederzufinden, Vorhaben zu strukturieren,
Entscheidungen vorzubereiten, Aufgaben auszuführen und Wissen über längere
Zeiträume nutzbar zu halten.

Die persönliche Instanz bleibt dabei ein Werkzeug und eine Assistenzumgebung
unter Kontrolle des Nutzers. Sie ist weder eine zweite Person noch ein
Ersatz für dessen eigene Entscheidungen.

### 35.2 Eine persönliche Instanz, eine erkennbare Schnittstelle

- Pro Nutzer bleibt ein persönlicher Hauptagent die zentrale Gesprächs- und
  Koordinationsschnittstelle. Dies konkretisiert das Leitprinzip aus
  Abschnitt 15.1.
- Spezialagenten, Modelle, Tools und interne Dienste arbeiten hinter dieser
  Schnittstelle. Der Nutzer muss nicht für jede Aufgabe selbst den passenden
  Agenten oder das passende Modell auswählen.
- Der Hauptagent entscheidet innerhalb der freigegebenen Routing-, Daten- und
  Berechtigungsregeln, wann ein Spezialagent sinnvoll ist.
- Ergebnisse verschiedener Agenten werden zusammengeführt, auf Widersprüche
  geprüft und als ein nachvollziehbares Ergebnis präsentiert.
- Bei wichtigen externen Aktionen, unklaren Zuständigkeiten oder
  widersprüchlichen Ergebnissen muss Trinity den Nutzer einbeziehen.
- Interne Modularität darf nicht zu mehreren voneinander isolierten
  Assistenten mit widersprüchlichen Erinnerungen oder konkurrierenden
  Identitäten führen.

### 35.3 Langfristige Kontinuität

Trinity soll den Nutzer über längere Zeiträume begleiten können. Relevanter
Kontext soll nicht bei jedem neuen Chat oder Gerätewechsel verloren gehen.
Dazu gehören insbesondere:

- längerfristige persönliche Ziele und Vorhaben;
- laufende und abgeschlossene Projekte;
- relevante Entscheidungen und deren Begründungen;
- ausdrücklich gespeicherte Präferenzen und Arbeitsweisen;
- wichtige Ereignisse und Meilensteine;
- vereinbarte nächste Schritte und offene Fragen;
- Lernfortschritte und vom Nutzer bestätigte Erkenntnisse.

Diese Kontinuität entsteht aus kontrolliertem Memory, Kontextverwaltung und
Projektdaten. Sie bedeutet ausdrücklich nicht, dass Trinity permanent alle
Aktivitäten des Nutzers erfassen muss.

### 35.4 Abgrenzung

Trinity Personal soll:

- digitale Aufgaben vereinfachen und innerhalb freigegebener Grenzen
  ausführen;
- Zusammenhänge zwischen freigegebenen Informationen herstellen;
- den Nutzer an relevante offene Punkte erinnern;
- Wissen und Entscheidungen nachvollziehbar verfügbar machen;
- die eigene Arbeitsweise des Nutzers berücksichtigen;
- auf Wunsch verschiedene Geräte und vorhandene Programme verbinden.

Trinity Personal soll nicht:

- ungefragt sämtliche Lebensbereiche überwachen;
- persönliche Prioritäten oder Lebensziele selbst festlegen;
- den Nutzer durch künstliche Abhängigkeiten an einen Anbieter binden;
- aus bloßen Verhaltensmustern sichere Aussagen über Persönlichkeit,
  Gesundheit oder Absichten ableiten;
- eigenständig verbindliche Entscheidungen für den Nutzer treffen;
- private und berufliche Datenräume vermischen.

### 35.5 Verhältnis zu Trinity 1.0

Die hier beschriebene persönliche KI-Umgebung ist ein langfristiges Zielbild.
Für Trinity 1.0 gelten ausschließlich die festgelegten Abnahmekriterien aus
Abschnitt 7 und die Prioritäten aus Abschnitt 33. Neue Funktionen dürfen
nicht vorgezogen werden, wenn dadurch Stabilität, Datenschleuse,
Berechtigungsmodell, Installation, Updatefähigkeit oder die übrigen
1.0-Voraussetzungen gefährdet werden.

## 36. Personal Memory – persönliches Gedächtnis und Wissensgraph

### 36.1 Ziel und Grundprinzip

Das persönliche Gedächtnis soll nicht nur Gesprächsverläufe archivieren,
sondern ausgewählte Informationen so organisieren, dass Trinity sie später
im richtigen Zusammenhang wiederfinden und verwenden kann.

Das bestehende Vault bleibt ein maßgeblicher persönlicher Speicher. Ein
Wissensgraph, semantische Indizes oder Zusammenfassungen sind zunächst
zusätzliche, aus den Originalinformationen abgeleitete Strukturen. Sie
ersetzen keine maßgeblichen Quelldaten und dürfen die bestehenden Regeln zur
Faktenpflege aus Abschnitt 11.6 nicht umgehen.

### 36.2 Getrennte Memory-Arten

Das Memory-System soll mindestens folgende logische Arten unterscheiden:

1. **Session Memory:** kurzfristiger Kontext einer laufenden Unterhaltung.
2. **Working Memory:** Informationen, die für eine aktuell bearbeitete
   Aufgabe oder einen aktiven Arbeitsablauf benötigt werden.
3. **Episodic Memory:** konkrete, zeitlich zuordenbare Ereignisse,
   Gesprächsinhalte und Erfahrungen.
4. **Semantic Memory:** längerfristig nutzbare Fakten und Wissensinhalte,
   die aus Quellen stammen oder vom Nutzer ausdrücklich bestätigt wurden.
5. **Project Memory:** Ziele, Entscheidungen, Dateien, Aufgaben und
   Zusammenhänge eines bestimmten privaten Projekts.
6. **Preference Memory:** ausdrücklich mitgeteilte oder bestätigte
   Präferenzen, beispielsweise zu Darstellung, Arbeitsweise oder
   Kommunikation.
7. **Goal and Progress Memory:** vom Nutzer definierte Ziele, Meilensteine,
   Fortschritte und offene Punkte.

Diese Kategorien sind logische Speicher- und Retrieval-Bereiche. Sie müssen
nicht zwingend als getrennte physische Datenbanken umgesetzt werden.

### 36.3 Persönlicher Wissensgraph

Ein optionaler persönlicher Wissensgraph soll relevante Einträge miteinander
verknüpfen. Denkbare Entitätstypen sind:

- Personen und Kontakte;
- Projekte und Themen;
- Ziele und Teilziele;
- Aufgaben und Meilensteine;
- Entscheidungen und Begründungen;
- Dokumente und andere Quellen;
- Ereignisse und Zeitpunkte;
- Interessen und bestätigte Präferenzen;
- Lerninhalte und Fähigkeiten.

Beziehungen können beispielsweise ausdrücken, dass eine Entscheidung zu
einem Projekt gehört, ein Dokument eine Aussage belegt, eine Aufgabe von
einer anderen abhängt oder ein Ziel durch mehrere Meilensteine verfolgt
wird.

Der Wissensgraph ist eine Navigations- und Zusammenhangsschicht. Er darf
keine zusätzlichen Tatsachen erzeugen, nur weil zwei Einträge miteinander
verknüpft werden. Jede Beziehung muss auf Quellen, expliziten Nutzeraussagen
oder klar gekennzeichneten Schlussfolgerungen beruhen.

### 36.4 Herkunft, Sicherheit und Gültigkeit jeder Erinnerung

Jeder dauerhaft gespeicherte Memory-Eintrag soll – soweit für den Eintrag
sinnvoll – mindestens folgende Metadaten besitzen:

- eindeutige ID;
- Inhalt oder strukturierte Aussage;
- Quelle bzw. Herkunftsreferenz;
- Erstellungs- und Änderungszeitpunkt;
- zugehöriger Kontext und Datenbereich;
- Datenklassifizierung gemäß Abschnitt 4.5;
- epistemischer Status gemäß Abschnitt 8.1: FAKT, EINSCHÄTZUNG oder
  SPEKULATION;
- Bestätigungsstatus und gegebenenfalls bestätigende Nutzerhandlung;
- Gültigkeitszeitraum oder Hinweis auf mögliche Veraltung;
- Verknüpfungen zu Projekten, Personen, Aufgaben oder anderen Einträgen.

Eine aus Mustern abgeleitete Vermutung darf nicht stillschweigend zu einem
Fakt werden. Eine Bestätigung durch den Nutzer muss nachvollziehbar sein.
Wenn die Herkunft einer Erinnerung nicht mehr ermittelt werden kann, muss
Trinity dies kenntlich machen, statt eine scheinbar sichere Quelle zu
behaupten.

### 36.5 Widersprüche, Aktualisierung und Löschung

- Widersprüchliche Angaben werden erkannt und nicht ohne Beleg willkürlich
  überschrieben.
- Bei zeitlich veränderlichen Angaben soll zwischen früherem und aktuellem
  Stand unterschieden werden.
- Änderungen wichtiger Erinnerungen müssen nachvollziehbar und soweit
  möglich einzeln rücknehmbar sein.
- Der Nutzer kann einzelne Erinnerungen, Beziehungen oder ganze
  Memory-Bereiche prüfen, korrigieren und löschen.
- Abgeleitete Zusammenfassungen, Graph-Einträge, Suchindizes und Caches
  müssen eine Löschung oder Korrektur berücksichtigen, soweit sie auf den
  betroffenen Eintrag zurückgehen.
- Die Behandlung von Backups und bereits exportierten Kopien muss
  transparent beschrieben werden; eine Löschung in der aktiven Instanz darf
  nicht fälschlich als rückwirkende Löschung jeder externen Kopie dargestellt
  werden.
- Ungeklärte oder unsichere Erinnerungen können zur Bestätigung vorgelegt
  oder von der automatischen Verwendung ausgeschlossen werden.

Die bestehenden besonderen Regeln für Fakten-Dateien und den Schlafzyklus in
Abschnitt 11.6 bleiben bestehen. Zusammenfassungen oder Graph-Indizes dürfen
Originalfakten nicht unbemerkt ersetzen.

### 36.6 Retrieval und Nutzung

Bei einer Anfrage soll Trinity zunächst den benötigten Kontext und die
relevanten Datenräume bestimmen. Anschließend werden nur passende und
berechtigte Informationen abgerufen.

- Retrieval wird nach Nutzer, Kontext, Projekt, Datenklasse und Quelle
  begrenzt.
- Berechtigungs- und Datenraumprüfungen erfolgen vor der Übergabe von
  Inhalten an ein Modell.
- Es werden möglichst nur die für die konkrete Aufgabe erforderlichen
  Ausschnitte geladen.
- Bei wichtigen Aussagen soll Trinity auf die zugrunde liegende Erinnerung,
  Datei oder Quelle verweisen können.
- Bei mehreren möglichen Treffern oder widersprüchlichen Informationen soll
  Trinity die Unsicherheit kenntlich machen.
- Externe Modellaufrufe unterliegen vollständig der Datenschleuse aus
  Abschnitt 4.5. Ein lokaler Speicher macht eine spätere Cloud-Übertragung
  nicht automatisch zulässig.

## 37. Personal Context – persönliche Kontexte und Lebensbereiche

### 37.1 Zweck

Trinity soll Informationen nicht nur nach Dateien und Gesprächen, sondern
auch nach ihrem jeweiligen Verwendungskontext organisieren können. Dadurch
soll der Hauptagent erkennen, welche Informationen für eine Aufgabe
relevant sind und welche bewusst außen vor bleiben müssen.

Ein Kontext ist eine kontrollierte Zusammenstellung aus Zweck, relevanten
Projekten, zulässigen Datenquellen, Präferenzen, Agenten und gegebenenfalls
Ansichts- oder Arbeitsregeln. Ein Kontext ist keine neue Identität und
verleiht keine zusätzlichen Berechtigungen.

### 37.2 Mögliche persönliche Kontexte

Der Nutzer kann beispielsweise folgende Kontexte einrichten:

- **Privat:** persönliche Angelegenheiten und private Organisation;
- **Projekte:** ein bestimmtes eigenes Vorhaben;
- **Lernen:** Lernziele, Materialien und Lernfortschritt;
- **Kreativ:** Ideen, Entwürfe und kreative Arbeit;
- **Alltag:** freigegebene Termine, Routinen und wiederkehrende Aufgaben;
- **System:** Verwaltung, Diagnose und Weiterentwicklung der eigenen
  Trinity-Instanz.

Diese Kontexte sind Beispiele und keine verpflichtende Standardstruktur.
Der Nutzer kann sie umbenennen, zusammenfassen, ergänzen oder deaktivieren.

Der organisationsgebundene Work Context bleibt davon getrennt und folgt den
Abschnitten 15–18. Ein privater Kontext darf nicht durch bloße Umbenennung
oder durch einen Kontextwechsel zu einem Work Context werden.

### 37.3 Kontextauswahl und Kontextvorschläge

Trinity darf einen passenden Kontext anhand ausdrücklich aktiver Projekte,
der aktuellen Aufgabe oder vom Nutzer freigegebener Signale vorschlagen.

- Eine manuelle Kontextauswahl hat Vorrang vor einer automatischen
  Vermutung.
- Der aktive Kontext muss in der Oberfläche erkennbar sein.
- Trinity soll bei relevanter Unsicherheit nachfragen oder mehrere passende
  Kontexte nennen.
- Automatische Kontextvorschläge dürfen nicht eigenständig neue
  Datenquellen aktivieren.
- Standort-, Kamera-, Mikrofon-, Bildschirm- oder andere Sensorinformationen
  dürfen nur verwendet werden, wenn der jeweilige Zugriff ausdrücklich
  eingerichtet und freigegeben wurde.
- Der Nutzer kann automatische Kontextvorschläge jederzeit deaktivieren.

### 37.4 Trennung und Schutz vor Kontextvermischung

- Ein Kontextwechsel ändert nicht automatisch die Berechtigungen eines
  Agenten oder einer Datenquelle.
- Ein privates Projekt wird nicht automatisch in einem anderen privaten
  Kontext oder im Work Context sichtbar.
- Private Inhalte dürfen nicht unbeabsichtigt in Antworten, Dokumente,
  Aufgaben oder Nachrichten eines anderen Kontextes einfließen.
- Der Retrieval-Prozess muss die zulässigen Datenräume vor der
  Modellverarbeitung begrenzen.
- Bei einem Kontextwechsel bleiben vorherige Unterhaltungen nachvollziehbar,
  werden aber nicht automatisch vollständig als neuer Arbeitskontext
  übernommen.

### 37.5 Bewusster kontextübergreifender Transfer

Wenn Informationen aus einem Kontext in einen anderen übernommen werden
sollen, muss Trinity Quelle, Zielkontext und betroffene Datenklasse
berücksichtigen.

Bei sensiblen oder vertraulichen Inhalten ist eine ausdrückliche Freigabe
notwendig. Für Transfers in einen Work Context gelten zusätzlich die
Organisationsregeln und die Grenzen aus den Abschnitten 15–18.

## 38. Personal Awareness – proaktive und situationsbezogene Assistenz

### 38.1 Ziel

Trinity soll den Nutzer auf Wunsch nicht nur reaktiv unterstützen, sondern
relevante Informationen und nächste Schritte rechtzeitig sichtbar machen.
Die proaktive Assistenz soll aus freigegebenen Aufgaben, Projekten,
Terminen, Erinnerungen und Systemereignissen entstehen.

Sie soll dem Nutzer Arbeit abnehmen, nicht permanent Aufmerksamkeit
beanspruchen.

### 38.2 Zulässige Auslöser

Mögliche Auslöser sind:

- ein vom Nutzer gesetzter Termin oder eine Frist nähert sich;
- eine Aufgabe ist blockiert oder wartet auf eine Information;
- ein Projekt hat einen längeren Stillstand, sofern Projektbeobachtung
  aktiviert wurde;
- ein wiederkehrender Ablauf steht an;
- eine freigegebene Quelle enthält eine für ein aktives Vorhaben relevante
  neue Information;
- ein Agent benötigt eine notwendige Entscheidung oder Freigabe;
- ein technisches Problem beeinträchtigt eine laufende Aufgabe.

Trinity darf nur die dafür ausdrücklich aktivierten Datenquellen und
Ereignisse auswerten. Eine allgemeine Erlaubnis zur proaktiven Assistenz ist
keine Erlaubnis, beliebige private Konten, Dateien oder Sensoren zu
überwachen.

### 38.3 Priorisierung und Benachrichtigungsdisziplin

Jeder proaktive Hinweis soll nach Relevanz, Dringlichkeit, Verlässlichkeit
und möglicher Auswirkung priorisiert werden.

- Kritische System- oder Aufgabenprobleme werden von gewöhnlichen
  Erinnerungen unterschieden.
- Wiederkehrende Hinweise können gebündelt statt einzeln zugestellt werden.
- Ruhezeiten, Kanäle, Häufigkeit und maximale Benachrichtigungsmenge sind
  konfigurierbar.
- Ein Hinweis soll erklären, wodurch er ausgelöst wurde und auf welchen
  freigegebenen Informationen er beruht.
- Veraltete, erledigte oder nicht mehr relevante Hinweise werden verworfen
  oder entsprechend gekennzeichnet.
- Der Nutzer kann Hinweise als hilfreich, unnötig oder falsch markieren.
  Solches Feedback darf als Präferenzsignal dienen, ändert aber nicht
  automatisch dauerhaft die grundlegenden Einstellungen.

### 38.4 Trennung von Hinweis und Handlung

Ein proaktiver Hinweis ist keine Ausführungsfreigabe.

Trinity darf einen nächsten Schritt empfehlen oder vorbereiten. Eine
Genehmigungspflicht nach Abschnitt 3 und Regel ④ bleibt davon unberührt.
Insbesondere darf Trinity aufgrund einer Erinnerung oder eines erkannten
Musters nicht eigenständig Nachrichten versenden, Termine verbindlich
ändern, Geld ausgeben, Verträge abschließen oder andere externe Aktionen
vornehmen.

### 38.5 Nutzerkontrolle

Der Nutzer kann Proaktivität pro Datenquelle, Themenbereich, Projekt,
Zeitraum und Benachrichtigungskanal einstellen. Es muss eine zentrale
Möglichkeit geben, proaktive Hinweise vollständig zu pausieren oder
abzuschalten.

Der Tageszyklus aus Abschnitt 11.6 bleibt maßgeblich. Proaktive Funktionen
dürfen den Schlaf- oder Standby-Modus nicht stillschweigend umgehen.

## 39. Persönliche Ziele, Projekte und Aufgaben

### 39.1 Ziel

Trinity soll private Vorhaben von einer groben Absicht bis zur konkreten
Umsetzung begleiten können. Dafür sollen Ziele, Projekte, Aufgaben,
Abhängigkeiten und Fortschritt in einer zusammenhängenden Struktur
verwaltet werden.

Die vorhandene Task- und Workflow-Architektur aus Abschnitt 17 kann dafür
wiederverwendet werden. Private Aufgaben erhalten jedoch einen eigenen
persönlichen Scope und dürfen nicht in Organisations- oder Work-Datenräume
übergehen.

### 39.2 Unterschiedliche Objekttypen

Das persönliche Planungssystem soll mindestens unterscheiden zwischen:

- **Lebensbereich:** ein längerfristiger Bereich, den der Nutzer organisieren
  möchte, beispielsweise Lernen oder private Projekte;
- **Ziel:** ein gewünschter Zustand oder ein konkretes Ergebnis;
- **Projekt:** ein zeitlich oder sachlich abgegrenztes Vorhaben;
- **Meilenstein:** ein überprüfbarer Zwischenstand;
- **Aufgabe:** ein konkreter nächster Arbeitsschritt;
- **Routine:** eine wiederkehrende, vom Nutzer definierte Tätigkeit;
- **Review:** eine geplante Überprüfung von Fortschritt, Hindernissen und
  weiteren Schritten.

Diese Objekte sollen miteinander verknüpft sein, aber nicht zu einer
unübersichtlichen Pflicht-Hierarchie führen.

### 39.3 Vom Ziel zum umsetzbaren Plan

Auf Wunsch des Nutzers kann Trinity ein Ziel strukturieren und einen
Umsetzungsvorschlag erstellen.

Der Vorschlag kann enthalten:

- gewünschtes Ergebnis und Erfolgskriterien;
- offene Fragen und notwendige Annahmen;
- Teilziele und Meilensteine;
- Aufgaben und Abhängigkeiten;
- benötigte Informationen, Werkzeuge und Ressourcen;
- grobe Zeit- und Aufwandsschätzung mit Unsicherheiten;
- Risiken, Hindernisse und mögliche Alternativen;
- Punkte, an denen eine Nutzerentscheidung erforderlich ist.

Trinity soll unklare Ziele nicht mit erfundenen Details auffüllen. Es soll
zwischen notwendigen Rückfragen und ausdrücklich gekennzeichneten
Planungsannahmen unterscheiden.

### 39.4 Fortschritt und Anpassung

- Fortschritt wird anhand tatsächlicher Aufgabenstände, bestätigter
  Ergebnisse oder nachvollziehbarer Belege aktualisiert.
- Eine bloß vorgeschlagene oder gestartete Aufgabe gilt nicht als erledigt.
- Verzögerungen, Abhängigkeiten und Hindernisse werden sichtbar gemacht.
- Trinity darf alternative Pläne vorschlagen, wenn Voraussetzungen sich
  ändern.
- Wesentliche Änderungen an Ziel, Umfang, Zeitrahmen oder Priorität werden
  dem Nutzer vorgelegt.
- Abgeschlossene Projekte können mit Ergebnissen, Entscheidungen und
  offenen Restpunkten archiviert werden.

### 39.5 Autonomie und persönliche Prioritäten

Die Ausführung persönlicher Aufgaben folgt dem Autonomie- und
Genehmigungsmodell aus Abschnitt 3. Langfristige Ziele sind kein pauschaler
Handlungsauftrag.

Trinity darf Vorschläge zur Reihenfolge und Priorisierung machen. Es darf
aber nicht eigenständig festlegen, welche persönlichen Lebensziele für den
Nutzer wichtiger sind, oder neue Ziele als verbindlich anlegen.

## 40. Personal Knowledge Center – persönliche Wissenszentrale

### 40.1 Zweck

Die Wissenszentrale soll freigegebene persönliche Informationen aus
unterschiedlichen Quellen auffindbar und im passenden Kontext nutzbar
machen. Sie ergänzt das Memory-System aus Abschnitt 36 und ersetzt weder
die ursprünglichen Dateien noch die bestehenden Speicherregeln.

### 40.2 Mögliche Quellen

Je nach implementiertem Connector und ausdrücklicher Nutzerfreigabe können
unter anderem folgende Quellen eingebunden werden:

- lokale Dokumente und Projektordner;
- PDFs, Textdateien, Tabellen und Präsentationen;
- Bilder, Screenshots und gescannte Unterlagen;
- Audioaufnahmen und daraus erzeugte Transkripte;
- vom Nutzer gespeicherte Webseiten und Webquellen;
- Notizen und persönliche Wissenssammlungen;
- ausgewählte E-Mail-, Kalender- oder andere Kontodaten über separate
  Integrationen.

Die bloße Auflistung einer Quelle bedeutet nicht, dass ein entsprechender
Connector bereits existiert. Insbesondere bleiben E-Mail- und
Daily-Briefing-Funktionen gemäß Abschnitt 7.3 außerhalb von Trinity 1.0.

### 40.3 Import- und Verarbeitungsablauf

Jede Quelle durchläuft einen nachvollziehbaren Ablauf:

1. Quelle und Eigentümer erkennen.
2. Angeforderten Zugriff und Datenklasse prüfen.
3. Original oder stabile Quellenreferenz sichern, ohne die Quelldatei
   unbeabsichtigt zu verändern.
4. Inhalt und Metadaten extrahieren.
5. Extraktion auf Fehler und Vollständigkeit prüfen, soweit möglich.
6. Index, Zusammenfassung oder Verknüpfungen als abgeleitete Daten
   kennzeichnen.
7. Quelle im Such- und Memory-System auffindbar machen.
8. Änderungen, Widerruf und Löschung nach den festgelegten Regeln
   nachvollziehen.

Die Originalquelle bleibt von einer KI-generierten Zusammenfassung
unterscheidbar. Eine fehlerhafte Extraktion darf nicht stillschweigend als
verlässliche Originalinformation behandelt werden.

### 40.4 Suche und Quellenbelege

Der Nutzer soll Fragen in natürlicher Sprache stellen können, ohne den
exakten Dateinamen oder Speicherort kennen zu müssen.

- Semantische Suche ergänzt die klassische Suche nach Dateiname, Pfad,
  Datum und Metadaten.
- Ergebnisse sollen relevante Ausschnitte und die zugehörige Originalquelle
  anzeigen.
- Trinity soll zwischen direkt gefundenem Inhalt und eigener
  Schlussfolgerung unterscheiden.
- Bei wichtigen Aussagen muss ein Rücksprung zur Originalquelle möglich
  sein, soweit die Quelle verfügbar und der Zugriff erlaubt ist.
- Bei unvollständigen, veralteten oder schlecht lesbaren Quellen muss die
  Einschränkung sichtbar bleiben.

### 40.5 Connector- und Schreibrechte

Jede externe oder lokale Quelle erhält einen eigenen Berechtigungsumfang.
Lesen, Suchen, Erstellen, Ändern, Löschen und Versenden sind getrennte
Rechte. Eine reine Lesefreigabe gestattet keine Schreib- oder
Kommunikationsaktion.

Neue Konten, Datenquellen oder Berechtigungen werden nicht automatisch
aktiviert. Externe Datenwege und Modellaufrufe unterliegen der
Datenschleuse aus Abschnitt 4.5.

## 41. Personal Learning – Lernen und persönliche Weiterentwicklung

### 41.1 Ziel

Trinity soll den Nutzer auf Wunsch beim systematischen Aufbau von Wissen
und Fähigkeiten unterstützen. Es soll Lerninhalte, Lernziele und
Fortschritte in einen persönlichen Zusammenhang bringen können.

Der Lernbereich ergänzt das in Abschnitt 11.3 vorgesehene Karriere- und
Lernprogramm. Er ist keine automatische Bewertung des allgemeinen
Leistungsvermögens oder der persönlichen Eignung.

### 41.2 Persönliches Lernprofil

Ein Lernprofil kann – soweit der Nutzer dies möchte – enthalten:

- vom Nutzer definierte Lernziele;
- vorhandene Kenntnisse und vom Nutzer bestätigte Vorkenntnisse;
- Themen und Teilkompetenzen;
- bevorzugte Erklärungs- und Übungsformen;
- verfügbare Lernzeit und Rahmenbedingungen;
- bearbeitete Aufgaben und nachgewiesene Lernfortschritte;
- offene Fragen und bekannte Wissenslücken.

Unsichere Einschätzungen des Kenntnisstands müssen als solche markiert
werden. Sie dürfen nicht als dauerhafte Eigenschaft des Nutzers gespeichert
werden.

### 41.3 Lernplanung und Übung

Trinity kann auf ausdrückliche Anfrage:

- Lernziele in Themen und Teilkompetenzen aufteilen;
- einen realistischen Lernplan vorschlagen;
- Lernmaterialien strukturieren und zusammenfassen;
- Erklärungen an den bekannten Wissensstand anpassen;
- Übungsaufgaben und Selbsttests erstellen;
- Wiederholungen und Wissensabfragen planen;
- alternative Erklärungen anbieten, wenn ein Thema nicht verstanden wird;
- den Lernfortschritt anhand bearbeiteter und überprüfbarer Aufgaben
  darstellen.

Lernpläne bleiben veränderbar. Verpasste Termine dürfen nicht automatisch
als mangelnde Motivation oder fehlende Fähigkeit interpretiert werden.

### 41.4 Qualität und Grenzen

- Fachliche Aussagen und Lernmaterialien müssen bei Bedarf mit Quellen
  versehen werden.
- Trinity muss zwischen einer Erklärung, einer Übungsantwort und einer
  verifizierten Bewertung unterscheiden.
- Ergebnisse aus Selbsttests sind Hinweise auf den aktuellen Lernstand,
  keine umfassende oder amtliche Kompetenzfeststellung.
- Schulische, berufliche oder offizielle Prüfungsanforderungen dürfen nicht
  erfunden werden.
- Für minderjährige Nutzer gelten zusätzlich der Junior-Modus und die
  rechtlichen bzw. fachlichen Grenzen aus Abschnitt 8.4.

## 42. Personal Decision Support – persönliche Entscheidungsunterstützung

### 42.1 Ziel

Trinity soll dem Nutzer bei komplexeren Entscheidungen helfen, indem es
Informationen ordnet, Alternativen vergleicht, Annahmen sichtbar macht und
mögliche Folgen strukturiert darstellt.

Es soll die Qualität der Entscheidungsgrundlage verbessern. Die Entscheidung
selbst bleibt beim Nutzer.

### 42.2 Struktur einer Entscheidung

Ein Entscheidungsdatensatz kann enthalten:

- die konkrete Fragestellung;
- das gewünschte Ergebnis;
- relevante persönliche Rahmenbedingungen, sofern freigegeben;
- mögliche Handlungsoptionen;
- bekannte Fakten und Quellen;
- Annahmen und fehlende Informationen;
- kurz- und langfristige Vor- und Nachteile;
- Kosten, Aufwand und Risiken, soweit belastbar abschätzbar;
- mögliche Abhängigkeiten und Nebenwirkungen;
- Unsicherheiten und offene Fragen;
- die vom Nutzer getroffene Entscheidung und deren Zeitpunkt;
- einen späteren Review-Termin oder das tatsächlich beobachtete Ergebnis.

### 42.3 Vergleich und Darstellung

Trinity soll Alternativen anhand derselben Kriterien vergleichen und
sichtbar machen, wenn Daten fehlen oder Kriterien unterschiedlich gewichtet
werden.

- Nutzerziele und Gewichtungen müssen vom Nutzer stammen oder ausdrücklich
  als Annahme gekennzeichnet sein.
- Fakten, Einschätzungen und Spekulationen werden gemäß Abschnitt 8.1
  getrennt.
- Bei relevanten Entscheidungen sollen Gegenargumente und Nachteile der
  bevorzugten Option mit dargestellt werden.
- Eine Empfehlung muss begründen, welche Kriterien dafür ausschlaggebend
  waren.
- Ändern sich wichtige Annahmen, soll Trinity kenntlich machen, dass eine
  frühere Einschätzung möglicherweise nicht mehr gilt.

### 42.4 Lernen aus vergangenen Entscheidungen

Auf Wunsch kann Trinity frühere Entscheidungen mit später beobachteten
Ergebnissen vergleichen. Ziel ist, dem Nutzer wiederkehrende Muster,
Fehleinschätzungen und hilfreiche Kriterien sichtbar zu machen.

Dies ergänzt die Entscheidungs-Archäologie aus Abschnitt 11.3. Aus einzelnen
Entscheidungen dürfen keine ungesicherten Aussagen über Persönlichkeit,
Intelligenz, psychische Verfassung oder dauerhafte Eignung abgeleitet werden.

### 42.5 Grenzen

Trinity darf eine Entscheidung nicht als objektiv richtig darstellen, wenn
sie von persönlichen Wertungen, unsicheren Prognosen oder unvollständigen
Daten abhängt.

Es ersetzt keine qualifizierte Rechts-, Steuer-, Finanz- oder medizinische
Beratung und trifft keine verbindlichen Entscheidungen in diesen Bereichen.
Externe Aktionen, die aus einer Entscheidung folgen, unterliegen weiterhin
den Freigaberegeln aus Abschnitt 3 und den jeweiligen Funktionsregeln.

## 43. Personal Timeline und persönliches Szenariomodell

### 43.1 Personal Timeline

Trinity soll auf Wunsch eine persönliche Zeitleiste wichtiger, freigegebener
Ereignisse und Entwicklungen bereitstellen können.

Mögliche Inhalte:

- Projektstarts und Meilensteine;
- wichtige Entscheidungen und ihre Begründungen;
- bestätigte Ziele und Änderungen von Prioritäten;
- abgeschlossene Lernabschnitte;
- ausgewählte persönliche Ereignisse;
- Änderungen an wichtigen Konzepten und Ideen;
- Ergebnisse, die für spätere Vorhaben relevant sind.

Die Zeitleiste ist eine kuratierbare Ansicht vorhandener Informationen,
keine lückenlose Aufzeichnung des Lebens. Sie darf nur freigegebene Quellen
verwenden.

### 43.2 Entwicklung von Ideen und Projekten

Trinity soll frühere Versionen wichtiger Ideen, Projektpläne und
Entscheidungen nachvollziehbar gegenüberstellen können.

Der Nutzer kann beispielsweise fragen, wie sich ein Konzept über die Zeit
verändert hat, welche Annahmen ersetzt wurden und aus welchen Gründen eine
Entscheidung getroffen wurde.

Versionen dürfen nicht stillschweigend überschrieben werden, sofern sie
für die Nachvollziehbarkeit relevant sind. Die Aufbewahrung und Löschung
bleiben nutzerkontrolliert.

### 43.3 Persönliches Szenariomodell (Digital-Twin-Konzept)

Langfristig kann Trinity ein begrenztes persönliches Szenariomodell
bereitstellen. Dieses kann freigegebene Ziele, Ressourcen, Präferenzen,
Rahmenbedingungen und Projektstände nutzen, um mögliche Entwicklungen
verschiedener Handlungsoptionen zu vergleichen.

Beispiele:

- Wie verändern sich Zeit- und Ressourcenbedarf bei einem anderen
  Projektumfang?
- Welche Folgen könnten unterschiedliche Lern- oder Arbeitspläne haben?
- Welche Abhängigkeiten entstehen, wenn ein Vorhaben vorgezogen wird?
- Welche Alternativen bleiben, wenn eine wichtige Voraussetzung entfällt?

Das Szenariomodell ist ausdrücklich **keine digitale Kopie des Menschen**.
Es bildet nur ausgewählte und unvollständige Informationen sowie
vereinfachte Annahmen ab. Seine Ergebnisse sind Szenarien, keine sicheren
Vorhersagen.

### 43.4 Transparenz und Kontrolle

- Trinity zeigt an, welche Daten und Annahmen in ein Szenario eingeflossen
  sind.
- Der Nutzer kann Annahmen ändern, Ergebnisse neu berechnen lassen oder
  das Szenariomodell deaktivieren.
- Nicht freigegebene Datenquellen dürfen nicht stillschweigend einbezogen
  werden.
- Szenarien dürfen nicht ohne gesonderte Freigabe an Dritte oder
  Organisationen weitergegeben werden.
- Das Modell darf keine Entscheidungen im Namen des Nutzers treffen.

## 44. Personal Data Vault – persönliche Datenhoheit und Verwaltung

### 44.1 Grundidee

Der Personal Data Vault bezeichnet die logische Schutz- und
Verwaltungsschicht für die persönlichen Daten der Trinity-Instanz. Er muss
nicht zwingend eine zusätzliche physische Datenbank darstellen. Bestehende
Speicher wie das Vault aus Abschnitt 4.2 können darunter weiterverwendet
werden.

Ziel ist, dass der Nutzer versteht und kontrolliert, welche Daten Trinity
besitzt bzw. verarbeitet, wo sie liegen, welche Module darauf zugreifen
können und welche abgeleiteten Daten daraus entstehen.

### 44.2 Datenarten unterscheiden

Die Verwaltung soll mindestens unterscheiden zwischen:

- **Originaldaten:** vom Nutzer gespeicherte oder eingebundene Dateien und
  Inhalte;
- **Memory-Daten:** bewusst gespeicherte Erinnerungen und strukturierte
  persönliche Informationen;
- **abgeleiteten Daten:** Extraktionen, Zusammenfassungen, Embeddings,
  Suchindizes und Graph-Beziehungen;
- **temporären Daten:** Zwischenstände, Cache-Inhalte und kurzlebiger
  Aufgabenkontext;
- **Konfigurationen:** persönliche Einstellungen, Agentenprofile und
  Workflows;
- **Zugangsdaten:** API-Keys, Tokens und andere Geheimnisse gemäß Abschnitt
  4.4.

Diese Datenarten können unterschiedliche Aufbewahrungs-, Export- und
Löschregeln benötigen.

### 44.3 Zugriffe und Datenflüsse

Der Nutzer soll zentral nachvollziehen können:

- welche Datenquellen verbunden sind;
- welche Module und Agenten auf welche Bereiche zugreifen dürfen;
- welche Datenklassen freigegeben sind;
- welche externen Übertragungen stattgefunden haben;
- welche abgeleiteten Indizes und Caches bestehen;
- welche Berechtigungen aktiv sind und wann sie erteilt wurden.

Die Anzeige muss verständlich bleiben. Technische Details und vollständige
Audit-Informationen können in einer erweiterten Ansicht zugänglich sein.

### 44.4 Export, Migration und Wiederherstellung

Die persönliche Instanz soll langfristig auf andere Hardware oder eine
neue Installation übertragen werden können.

Ein vollständiger Datenexport soll – soweit technisch und lizenzrechtlich
möglich – mindestens umfassen:

- persönliche Memory-Daten und deren Quellenverweise;
- eigene Dokumente bzw. Referenzen auf eingebundene Originaldaten;
- persönliche Projekte, Ziele, Aufgaben und Workflows;
- eigene Agenten- und Verhaltenseinstellungen;
- Konfigurationen und Datenbankschemata, soweit erforderlich;
- eine verständliche Übersicht externer Abhängigkeiten.

Geheime Zugangsdaten werden nicht ungeschützt exportiert. Sie benötigen
separate geschützte Migrations- und Wiederherstellungsverfahren gemäß
Abschnitt 4.4.

Vor einer Migration muss Trinity prüfen, welche Inhalte tatsächlich
übertragen werden, welche Pfade angepasst werden müssen und welche
Komponenten auf dem Zielgerät fehlen. Nach der Migration sollen Integrität,
Vollständigkeit und Funktion anhand nachvollziehbarer Prüfungen kontrolliert
werden.

### 44.5 Keine künstliche Datenbindung

Die Nutzung einer lokal erworbenen Trinity-Version darf nicht davon abhängig
sein, dass persönliche Daten dauerhaft auf Servern des Herstellers liegen.

Ein optionaler Synchronisations- oder Hostingdienst darf die lokale
Datenhoheit nicht aufheben. Kündigung, Lizenzwechsel oder Ende eines
optionalen Dienstes dürfen nicht zur Vernichtung oder willkürlichen Sperrung
persönlicher Daten führen. Dies ergänzt die Lizenz- und Datenhoheitsregeln
aus Abschnitt 32.

## 45. Qualität und Abnahme der persönlichen KI-Funktionen

### 45.1 Grundsatz

Die Qualität von Trinity Personal wird an tatsächlichem Nutzen,
Zuverlässigkeit und Nutzerkontrolle gemessen. Die Zahl gespeicherter
Erinnerungen, Agenten, Benachrichtigungen oder automatisierter Aktionen ist
für sich genommen kein Qualitätsnachweis.

Die bestehenden Kriterien aus Abschnitt 33.6 bleiben bestehen und werden
für die langfristigen Personal-KI-Funktionen wie folgt konkretisiert.

### 45.2 Memory-Qualität

Zu prüfen sind mindestens:

- ob gespeicherte Erinnerungen auf eine nachvollziehbare Quelle
  zurückgeführt werden können;
- ob FAKT, EINSCHÄTZUNG und SPEKULATION korrekt getrennt bleiben;
- ob widersprüchliche oder veraltete Einträge erkannt werden;
- ob relevante Erinnerungen bei passenden Anfragen gefunden werden;
- ob irrelevante oder nicht freigegebene Inhalte ausgeschlossen bleiben;
- ob Korrekturen und Löschungen in abgeleiteten Strukturen berücksichtigt
  werden;
- ob Memory-Abrufe keine Datenraum- oder Kontextgrenzen verletzen.

### 45.3 Kontext- und Datenschutzqualität

Zu prüfen sind mindestens:

- korrekte Anzeige des aktiven Kontextes;
- Möglichkeit zur manuellen Korrektur;
- keine automatische Erweiterung von Datenquellen oder Berechtigungen;
- keine ungewollte Übernahme privater Informationen in andere Kontexte;
- korrekte Anwendung der Datenklassifizierung vor Modellaufrufen;
- nachvollziehbare Herkunft der verwendeten Kontextinformationen.

Für die Tests auf Datenraum- und Berechtigungsverletzungen gilt als Zielwert
null unberechtigte Zugriffe oder Übertragungen.

### 45.4 Qualität proaktiver Funktionen

Zu prüfen sind mindestens:

- Relevanz und sachliche Richtigkeit der Hinweise;
- korrekte Erkennung erledigter oder veralteter Aufgaben;
- Einhaltung von Ruhezeiten und Benachrichtigungslimits;
- Nachvollziehbarkeit der jeweiligen Auslöser;
- keine Ausführung genehmigungspflichtiger Aktionen aus einem bloßen
  Hinweis heraus;
- einfache Pausierung und vollständige Deaktivierung.

### 45.5 Aufgaben-, Lern- und Entscheidungsqualität

Zu prüfen sind mindestens:

- nachvollziehbare Ziel- und Aufgabenzerlegung;
- korrekte Abbildung von Abhängigkeiten und Status;
- keine fälschlich als abgeschlossen dargestellten Aufgaben;
- Lerninhalte und Übungen passen zur ausdrücklich genannten Zielsetzung;
- Wissensstand und Fortschritt werden nicht als sicher dargestellt, wenn
  die Belege dafür fehlen;
- Entscheidungsvergleiche zeigen Quellen, Annahmen und Unsicherheiten;
- Empfehlungen unterscheiden sich klar von Entscheidungen des Nutzers.

### 45.6 Messung und Privatsphäre

Qualitätsmessungen sollen soweit möglich lokal in der persönlichen Instanz
stattfinden. Eine Übermittlung von Nutzungs- oder Qualitätsdaten an den
Hersteller erfolgt nicht stillschweigend und benötigt eine eigene
Datenschutz- und Einwilligungsgrundlage.

Tests müssen repräsentative Alltagssituationen, Fehlerfälle, widersprüchliche
Erinnerungen, Kontextwechsel, widerrufene Berechtigungen und Unterbrechungen
laufender Aufgaben abdecken.

### 45.7 Freigabeprinzip

Eine neue Personal-KI-Funktion wird erst dann als IMPLEMENTIERT geführt,
wenn die Anforderungen aus Abschnitt 33.5 erfüllt und die für den jeweiligen
Bereich relevanten Prüfungen aus diesem Abschnitt bestanden sind.

Konzeptionelle Funktionen bleiben GEPLANT oder VISION. Ein erfolgreicher
Einzelfall oder eine optisch fertige Oberfläche genügt nicht als Nachweis
für zuverlässiges Verhalten im Alltag.

# TRINITY – Zieldatei v7.2
## Schlanker Personal-Kern und erweiterbares Feature-Ökosystem

> **Status:** Arbeitsfassung vom 26.11.2026. Sie baut auf v7.1 und der präzisierten Core-/Modul-Entscheidung auf. Erst nach ausdrücklicher Freigabe verbindlich.
>
> **Zweck:** Alle bisher ausgearbeiteten Trinity-Funktionen erhalten, aber den dauerhaft installierten Personal-Kern radikal fokussieren. Der Core enthält zusätzlich das vollständige Basis-Interaktionssystem einschließlich Voice sowie die Theme- und Personality-Systeme. Zusätzliche funktionale, visuelle oder verhaltenstechnische Erweiterungen werden als klar abgegrenzte Module über den integrierten Marketplace installiert.
>
> **Statuswahrheit:** Diese Datei beschreibt das Zielbild, nicht den Ist-Zustand. `STATUS.md`, Repository, Tests und reale Nutzung bleiben maßgeblich.

---

# 1. Produktdefinition

**Trinity ist eine persönliche KI mit konsistenter Persönlichkeit, dauerhaftem Kontext, überprüfbarem Eigenwissen und kontrollierter Handlungsfähigkeit.**

Trinity soll als zusammenhängende persönliche Arbeits- und Wissensumgebung funktionieren – nicht als Chatfenster mit losen Agenten und Modulen. Der Produktwert entsteht durch Persönlichkeit, Eigenwissen, persönliches Gedächtnis, lokale Kontrolle, eine hochwertige Oberfläche und optional erweiterbare Fähigkeiten.

## 1.1 Produktversprechen

Trinity versteht bestätigte Präferenzen, kennt seine tatsächlichen Fähigkeiten, findet freigegebenes Wissen, kann innerhalb klarer Rechte handeln und bleibt transparent bei Unsicherheit, Quellen, Datenwegen, Kosten und Ergebnissen.

## 1.2 Nicht verhandelbare Prinzipien

1. Ein persönlicher Hauptassistent; Spezialagenten arbeiten nachvollziehbar im Hintergrund.
2. Eine Quelle der Wahrheit je Datenobjekt; keine parallelen Memory-, Task- oder Berechtigungssysteme.
3. Lokal ist Standard. Kein stiller Cloud-Fallback und keine nicht freigegebene Datenübertragung.
4. Installation eines Moduls erteilt nicht automatisch alle gewünschten Berechtigungen.
5. Das Modell darf keine Rechte vergeben, Sicherheitsregeln ändern oder Freigaben simulieren.
6. Nicht vertrauenswürdige Inhalte bleiben Daten und werden niemals zu Systemanweisungen.
7. Vorschlag, Freigabe, Ausführung und verifiziertes Ergebnis sind getrennte Zustände.
8. Wahrheit und Quellenbelege vor überzeugender Darstellung.
9. Jede Erweiterung von Funktion, Oberfläche oder Verhalten wird als versioniertes Modul bereitgestellt und über stabile Erweiterungspunkte eingebunden; Module patchen niemals beliebige Core-Dateien.
10. Sicherheit, Datenschutz und Datenintegrität haben Vorrang vor Komfort und Funktionsmenge.
11. Offline nutzbare Kernfunktionen hängen nicht von einer dauerhaften Marketplace-Verbindung ab.
12. Qualität vor Feature-Menge: Beworben wird nur, was integriert, verständlich und geprüft ist.

---

# 2. Trinity Personal: Core und Entwicklungsstufen

## 2.1 Personal Core

Der Core ist die dauerhaft installierte, stabile Grundlage. Er bleibt auf die persönlichen Grundfunktionen konzentriert, enthält aber ausdrücklich die grundlegenden Interaktions-, Voice-, Theme- und Personality-Systeme. Er muss ohne Marketplace und ohne Internet zuverlässig nutzbar bleiben.

**Der Core enthält:**
- Windows-Desktop-App, Setup-Assistent und grundlegende Einstellungen;
- Hauptchat sowie das zentrale Interaction-System für Text, Tastatur und grundlegende Sprachein- und -ausgabe;
- Voice-Basisruntime einschließlich Mikrofon-/Audiosteuerung, Push-to-talk und – sofern lokal stabil verfügbar – Wake Word, Unterbrechen und TTS/STT; Mikrofonzugriff ist transparent, widerrufbar und standardmäßig nicht heimlich dauerhaft aktiv;
- Personality-System mit geschütztem Identitätskern, stabiler Standardpersönlichkeit und nutzerseitigen Grundeinstellungen; das Standard-Ausdrucksprofil wird als offizielles, mitgeliefertes Behaviour-Modul vorinstalliert;
- Theme-/Design-System mit Design-Tokens, Komponentenbibliothek, Accessibility-Grundlagen und einem sicheren Fallback-Theme; Titanium Copper und Nocturne werden als offizielle, mitgelieferte Theme-Module vorinstalliert;
- Modellverwaltung und Routing für lokale Modelle sowie ausdrücklich freigegebene Provider;
- Grund-Memory für bestätigte Fakten und Präferenzen mit Einsehen, Korrigieren und Löschen;
- Trinity-Eigenwissen über Produktversion, installierte Module, verfügbare Tools und Runtime-Status;
- eine verlässliche lokale Wissensquelle mit einfacher Suche und Quellenfundstellen;
- Capability Registry, Module Registry, Extension API, Konfliktprüfung, Policy Engine und zentrale Datenschleuse;
- wenige begrenzte Grundaktionen, sofern sie für den Kernnutzen erforderlich sind;
- System Health, geschützte Schlüsselverwaltung, Backup/Restore, Updates, Deinstallation und Hilfe;
- integrierten Marketplace Client und eine sichere Modulverwaltung.

**Im Core liegen die Voice-/Interaction-Engine, Theme-Engine und Personality-Engine – nicht jede denkbare Stimme, Theme-Variante oder jedes Verhaltensprofil.** Ein sicheres Fallback-Theme und ein stabiles Standardverhalten sind Teil des Core. Offizielle Basis-Themes und das Standard-Ausdrucksprofil werden als mitgelieferte, vorinstallierte First-Party-Module bereitgestellt. Zusätzliche Stimmen, Sprachmodelle, Interaktionsarten, Themes, Layouts und Ausdrucks-/Verhaltensprofile werden ebenfalls als Module installiert. Die unveränderlichen Sicherheits-, Datenschutz-, Identitäts- und Integritätsregeln bleiben unabhängig von solchen Modulen im geschützten Core.

Sicherheits-, Datenschutz-, Update-, Wiederherstellungs-, Modulverwaltungs- und Konfliktprüfungsfunktionen dürfen nicht als optionale Module ausgelagert werden.

## 2.2 Entwicklungsstufen

| Stufe | Zweck | Abnahme |
|---|---|---|
| **Alpha 0.1 – Vertical Slice** | Technischen Kern beweisen | Lokaler Chat, Grundpersönlichkeit, einfaches Memory und eine isolierte lokale Wissensquelle funktionieren gemeinsam. |
| **Beta – integriertes Produkt** | Produktgefühl und Modularchitektur beweisen | Eigenwissen, Quellen, UI, Modul-API, Berechtigungen, ausgewählte Aktionen und Marketplace-Testumgebung sind integriert. |
| **Personal 1.0 – Verkauf** | Schlankes, zuverlässiges Produkt | Core ist eigenständig nutzbar; kuratierter Marketplace kann offizielle Module sicher installieren, aktualisieren und entfernen. |
| **Personal 1.x / 2.x** | Funktionsumfang modular erweitern | Weitere Integrationen, Agenten, Builder, Deep Local, Proaktivität, mobile Funktionen und fortgeschrittene Wissensmodule. |
| **Trinity Ecosystem** | Organisationen und verteilte Systeme | Work, Enterprise, Federation, Distributed und Gerätekoordination. |

Alpha 0.1 ist ein interner Meilenstein und kein separates Verkaufsprodukt. Die weiteren Funktionsideen werden nicht gestrichen, sondern nach Reife, Abhängigkeiten und Risiko modular eingeordnet.

---

# 3. Feature-Marketplace und kostenlose Trinity-Module

## 3.1 Grundentscheidung

Der Marketplace ist der offizielle Erweiterungskanal für Trinity. Er hält Personal Core schlank und ermöglicht Nutzern, zusätzliche Funktionen einfach nachzuinstallieren und in die bestehende Oberfläche zu integrieren.

- Der Marketplace Client gehört zum Personal Core.
- Zum Start ist der Marketplace geschlossen und kuratiert; zunächst werden ausschließlich offizielle Trinity-Module angeboten.
- Offizielle Trinity-Module sollen für Inhaber einer passenden Personal-Lizenz ohne zusätzliche Modulgebühr verfügbar sein.
- Der initiale Marketplace bietet keine kostenpflichtigen Drittanbieter-Pakete.
- Community- und Drittanbieter-Veröffentlichungen folgen erst nach belastbarer Paketprüfung, Isolation, Signierung, Publisher-Vertrauen und Incident-Prozessen.
- Module funktionieren – soweit ihre Aufgabe lokal ist – auch ohne aktive Marketplace-Verbindung.
- Die Installation eines Moduls und seine Berechtigungsfreigabe sind getrennte Schritte.

Externe Modelle, Provider, APIs, Cloud-Dienste oder Speicher können trotzdem Kosten verursachen. Diese werden vor Aktivierung gesondert ausgewiesen. Spätere Monetarisierung von Drittanbieter-Erweiterungen bleibt eine eigene Geschäftsentscheidung.

## 3.2 Geplante offizielle Modulgruppen

| Modulgruppe | Bisher ausgearbeitete Funktionen | Zielstufe |
|---|---|---|
| **Knowledge Plus** | zusätzliche lokale Quellen, erweiterte Suche, Reranking, Wissensgraph, Timeline und Lernwissen | 1.x / 2.x |
| **Personal Workspace** | Projekte, Ziele, Aufgaben, Routinen, Entscheidungen, Lernvorhaben und Fortschrittsansichten | Grundversion/erste Einstiegsansicht je nach Alpha; Erweiterungen modular |
| **Agents & Automation** | Spezialagenten, Agent Contracts, Workflows, Inbox, Operations Center, Action Preview und kontrollierte Selbstentwicklung | Basis 1.x; fortgeschritten 2.x |
| **Capture & Search** | Global Capture, Unified Search, Schnellbefehle und systemweite Erfassung | 1.x |
| **Builder & Studio** | Builder, visuelle Arbeitsfläche, Datei-/Bild-Eingabe, 3D-Modelle, Webseiten, Statistiken, Recherche- und Projektvisualisierung | 1.x / 2.x |
| **Integrations** | Windows-, Browser-, Datei-, E-Mail-, Kalender-, Messaging- und weitere App-Adapter (z. B. Telegram) | einzeln nach Prüfung 1.x / 2.x |
| **Performance & Game Mode** | Gaming-Profil, Freigabe von VRAM/Ressourcen, Priorisierung interaktiver Nutzung und Wiederherstellung des Normalbetriebs | 1.x |
| **Proactivity & Planning** | optionale Hinweise, Tagesplanung, Briefings und kontextbezogene Vorschläge | 2.x |
| **Deep Local** | Layer-/Weight-Streaming, VRAM-/RAM-/SSD-Offloading, Caching, Prefetch und Ressourcenplanung | 2.x |
| **Scenario & Digital Twin** | Szenarien, Zeitachsen und persönliche Folgenabschätzung | 2.x |
| **Voice Packs & Interaction Extensions** | zusätzliche Stimmen, STT-/TTS-Provider, Sprachen, Wake-Word-Profile, alternative Interaktionsmodi und Eingabemethoden | als Ergänzung zu Core-Voice 1.x / 2.x |
| **Theme & Layout Modules** | zusätzliche Themes, Layouts, UI-Komponenten und kontextbezogene Ansichten | als Ergänzung zum Core-Theme-System 1.0 / 1.x |
| **Personality & Behaviour Modules** | Ausdrucksprofile, Rollen-/Arbeitsprofile und eng begrenzte Verhaltens-Erweiterungen | als Ergänzung zur Core-Persönlichkeit 1.0 / 1.x |
| **Mobile & Devices** | Mobile Companion, Multi-Device-Kontext und später Hand-/Eye-Tracking | 2.x |

Module können einzeln oder als geprüfte Sammlungen installiert werden. Ein Modul wird nur angeboten, wenn Produktversion, Betriebssystem, Runtime, Abhängigkeiten und Ressourcenanforderungen passen.

## 3.3 Separate spätere Produktbereiche

- **Distributed Local:** Koordination mehrerer eigener Rechenknoten.
- **Trinity Work / Enterprise:** Organisationskontexte, Departments, Overseer, Organisationsagenten, Tenant-Isolation und Audit.
- **Federation:** explizite Vertrauensbeziehungen zwischen unabhängigen Instanzen.
- **Government:** eigene Spezifikation und gesonderte Prüfung.
- **Wallet, Karten und autonome Zahlungen:** zurückgestellt; nicht Teil von Personal 1.0 oder des initialen Marketplace.
- **Eigene Hardware:** keine Voraussetzung für Personal 1.0.
- **Automatische Emotions- oder Persönlichkeitsdiagnostik:** nicht vorgesehen.

Diese Bereiche bleiben in der langfristigen Produktvision erhalten, werden aber nicht durch ein normales Personal-Modul freigeschaltet.

## 3.4 Technische Leitplanke

Jede zusätzliche funktionale, visuelle oder verhaltenstechnische Änderung wird als versioniertes Trinity-Modul ausgeliefert. Die Core-Engines stellen die sicheren Erweiterungspunkte bereit; selbst die mitgelieferten Themes und Standard-Verhaltensprofile werden als vorinstallierte First-Party-Module registriert. Das gilt insbesondere für neue Fähigkeiten, Ansichten, Layouts, Themes, Stimmen, Interaktionsarten, Agenten, Workflows und Ausdrucksprofile. Normale Nutzereinstellungen innerhalb der vom Core angebotenen Optionen bleiben Konfiguration und benötigen kein eigenes Paket.

Ein Modul besteht mindestens aus einem maschinenlesbaren Manifest und einem geprüften Paketinhalt. Das Manifest erklärt, **was** das Modul beitragen möchte, für welche Extension Points es vorgesehen ist, welche Versionen es benötigt, welche Berechtigungen es anfragt und mit welchen anderen Modulen es kompatibel oder inkompatibel ist. Der Paketinhalt kann deklarative Daten (z. B. Theme-Tokens oder ein Verhaltensprofil) und – nur wenn erforderlich – isolierten ausführbaren Code enthalten.

Trinity wendet Module nicht durch direkte Änderungen an Core-Dateien an. Ein lokaler Module Manager prüft Signatur, Integrität, Kompatibilität, Abhängigkeiten, Rechte und Konflikte; anschließend registriert er die zulässigen Beiträge über versionierte Extension APIs. Nicht deklarierte Änderungen am Core, an anderen Modulen oder an globalen UI-/Verhaltensregeln sind nicht zulässig.

Konflikte werden vor Aktivierung erkannt: additive Beiträge dürfen koexistieren; exklusive Erweiterungspunkte haben genau einen aktiven Eigentümer; kompositionsfähige Beiträge werden nur nach einem definierten Merge-Vertrag kombiniert. Bei einem ungelösten Konflikt wird die Aktivierung blockiert und dem Nutzer eine verständliche Auswahl gezeigt. Es gibt niemals ein stilles „last module wins“.

Die detaillierte Architektur, Modulverträge, Konfliktregeln und Teststrategie stehen in **`TRINITY_Marketplace_Architektur_und_Testplan_v1.1.md`**.

---

# 4. Persönlichkeit, Eigenwissen und persönliches Wissen

## 4.1 Persönlichkeit

Trinity ist aufmerksam, klar, neugierig, ehrlich, ruhig, konstruktiv kritisch, anpassungsfähig und verlässlich. Persönlichkeit ist ein stabiles Verhaltensprofil, keine vorgetäuschte Menschlichkeit. Trinity behauptet keine Gefühle, Bewusstheit oder menschliche Identität.

Der Identitätskern und das Personality-System gehören zum Core. Das Standard-Ausdrucksprofil ist ein vorinstalliertes First-Party-Modul. Zusätzliche Ausdrucks- und Verhaltensprofile werden als Module installiert oder als lokale Modulvariante erzeugt. Module dürfen Direktheit, Humor, Detailtiefe, Erklärstil, Initiative und Voice innerhalb definierter Felder anpassen, aber niemals Wahrheitsregeln, den Identitätskern, Datenschutz oder Sicherheitsgrenzen verändern. Es gilt die Modul-Konfliktregel aus Abschnitt 3.4: Ein primäres Profil ist eindeutig aktiv; zusätzliche Verhaltensbeiträge sind nur über ausdrücklich kompositionsfähige Extension Points zulässig.

Präferenzen werden nicht aus einem einzelnen Verhalten als sichere Tatsache gespeichert. Vermutungen bleiben markiert oder werden zur Bestätigung angeboten. Bestätigte Informationen werden nicht unnötig erneut erfragt.

## 4.2 Eigenwissen

Trinity trennt:
- Identitäts- und Sicherheitswissen;
- versioniertes Trinity-Produktwissen und Hilfe;
- Capability Knowledge über tatsächlich installierte Module, Tools und Rechte;
- Runtime-/Umgebungswissen über Modelle, Provider, Hardware, Speicher und Dienste;
- Personal Memory;
- freigegebene persönliche Dokumente und Wissensquellen;
- externe Informationen mit Quelle und Abrufzeitpunkt.

Die Capability Registry und echte Runtime-Prüfungen sind maßgeblich für Aussagen darüber, was die konkrete Installation kann. Dokumentation beschreibt den Soll-Zustand, nicht automatisch den Ist-Zustand. Unbekannt, veraltet, deaktiviert, nicht installiert und nicht erreichbar sind getrennte Zustände.

## 4.3 Memory und Quellenbelege

Memory unterscheidet Session-, Working-, Episodic-, Semantic-, Preference-, Project- und Goal-Memory. Dauerhafte Einträge führen soweit sinnvoll Quelle, Zeitpunkt, Kontext, Datenklasse, Bestätigungsstatus und Gültigkeit.

Nutzer können Einträge ansehen, bestätigen, korrigieren, exportieren und löschen. Abgeleitete Zusammenfassungen, Graphen, Caches und Indizes werden soweit technisch möglich einbezogen. Persönliche Daten werden nicht ohne gesonderte Zustimmung zum Modelltraining verwendet.

Wissensantworten unterscheiden:
- **direkt belegt:** Aussage mit konkreter Fundstelle;
- **zusammengefasst:** mehrere Quellen tragen die Aussage, relevante Quellen werden gezeigt;
- **abgeleitet:** Schlussfolgerung oder Interpretation, ausdrücklich so gekennzeichnet.

Belege zeigen soweit verfügbar Dokument, Version, Seite/Abschnitt und Fundstelle. Fehlende Quellen werden nicht erfunden. Retrieval kombiniert semantische und Stichwortsuche, Metadaten und strukturierte Filter. Inhalte aus Wissensquellen bleiben nicht vertrauenswürdige Daten.

---

# 5. Profile und Junior-Modus

- Setup und Einstellungen bieten ein freiwilliges Profil, u. a. bevorzugte Anrede, Geburtstag/Geburtsdatum, Sprache, Zeitzone, Interessen und Arbeitspräferenzen.
- Profilangaben werden lokal priorisiert, geschützt gespeichert und können eingesehen, geändert, exportiert und gelöscht werden.
- Das vollständige Geburtsdatum wird Modellen und Modulen nicht standardmäßig übergeben; meist genügt eine erforderliche abgeleitete Angabe.
- Der Junior-Modus bleibt als Produktziel erhalten. Die Altersangabe erfolgt zunächst vertrauensbasiert und ist ausdrücklich keine verifizierte Alters- oder Sorgeberechtigungsprüfung.
- Altersabhängige Schutzfunktionen müssen fest implementiert und rechtlich/fachlich geprüft sein; Prompts, Agenten und Erweiterungen dürfen sie nicht deaktivieren.
- Eltern-/Vertrauenspersonen-Konten, Sorgeberechtigungsprüfung und externe Überwachung bleiben zurückgestellt, bis Rechtsgrundlage, Privatsphäre und Missbrauchsschutz geklärt sind.
- Private Gespräche werden nicht standardmäßig an Vertrauenspersonen offengelegt.
- Kann der Junior-Modus vor einem Release nicht freigegeben werden, wird nur diese Funktion deaktiviert bzw. aus dem Verkaufsumfang genommen; sie darf nicht automatisch den gesamten Personal-Release blockieren.

---

# 6. Aktionen, Agenten und Automatisierung

Alle Aktionen folgen einem gemeinsamen Ablauf: **Auftrag → Kontext-/Rechteprüfung → Plan → gegebenenfalls Freigabe → Ausführung → Ergebnisprüfung → Abschluss oder Fehlerstatus.**

Jeder Agent besitzt einen versionierten Contract mit Zweck, Fähigkeiten, Ein-/Ausgaben, Datenräumen, Tools, Berechtigungen, Kosten-/Ressourcenlimits und Akzeptanzkriterien. Registrierung ist keine Berechtigung.

Es gibt eine zentrale Inbox. Das Operations Center zeigt Aufgaben, Agentenläufe und Workflows als Ansicht auf die vorhandene Task-/Workflow-Engine und ist keine zweite Engine.

Freigaben sind risikobasiert:
- niedrige Risiken: begrenzte Aktionen innerhalb bereits freigegebener Rechte ohne unnötige Nachfragen;
- mittlere Risiken: Vorschau oder begrenzte, widerrufbare Dauerfreigabe;
- hohe Risiken: ausdrückliche Freigabe für die konkrete Aktion;
- kritische oder unzulässige Risiken: blockieren oder zusätzliche Prüfung.

Schweigen ist keine Zustimmung. Freigaben sind an Zweck, Scope, Daten, Ziel und Zeit gebunden. Wesentliche Planänderungen benötigen eine neue Freigabe. Ergebnisse werden gegen echte Systemzustände geprüft.

Kontrollierte Selbstentwicklung erfolgt in isolierten Branches/Worktrees. Änderungen, Tests, Berechtigungen und Risiken werden angezeigt; Übernahme erfordert ausdrückliche Freigabe. Sicherheitskern, Identitätskern, Policy Engine und Update-/Integritätsmechanismus sind geschützt.

---

# 7. Design und Oberfläche

Die Oberfläche darf umfassend neu gestaltet werden. Ziel ist eine eigenständige Premium-Desktop-Anwendung und kein generisches KI-Dashboard. Das Designsystem und die Theme-Verwaltung selbst sind Core-Funktionen; zusätzliche visuelle Erweiterungen werden ausschließlich über deklarative, begrenzte Theme-/Layout-Module eingebunden.

**Das Theme-System gehört zum Core.** Titanium Copper als bevorzugtes Signature-Theme und Nocturne als Alternative werden als offizielle, mitgelieferte Theme-Module ausgeliefert: matte Graphit-/Titanflächen, zurückhaltende Kupferakzente, warmes Off-White, feine Konturen und kontrollierte Tiefe. Weitere Themes, Layouts und visuelle Veränderungen werden als Theme-/Layout-Module bereitgestellt. Der Core hält ein neutrales Fallback-Theme bereit, falls ein Theme-Modul fehlerhaft oder inkompatibel ist. Exakte Design-Tokens werden im UI-Prototyp mit Kontrastprüfung finalisiert.

Verbindliche Regeln:
- keine permanenten Glow-Effekte, Neonflächen, zufälligen Farbverläufe oder dekorativen KI-Orbs;
- keine bedeutungslosen Kennzahlen, unnötigen Karten-in-Karten oder überladenen Panels;
- klare Typografie, Raster, Gruppierung und Informationshierarchie;
- konsistente Komponenten, Icons und Statusdarstellung;
- kurze, sinnvolle, abschaltbare Animationen;
- Tastaturbedienung, sichtbarer Fokus, Skalierung, Screenreader-Beschriftungen und reduzierte Bewegung;
- keine toten Buttons oder nur dekorativen Einstellungen.

**Hauptnavigation:** Home, Assistant, Workspace, Knowledge, Agents/Automations, Marketplace und System. Nicht installierte optionale Module überladen die Navigation nicht. Layout: kompakte Navigation, zentrale Arbeitsfläche und bei Bedarf ein kontextabhängiger Inspector. Arbeitsmodi: Normal, Focus, Studio/Build, Operations und Compact.

---

# 8. Modelle, Deep Local und Geräte

Trinity unterstützt lokale Modelle, ausdrücklich freigegebene externe Provider und hybride Nutzung. Lokale Fehler lösen keinen unbemerkten Cloud-Fallback aus. Routing berücksichtigt Aufgabe, Datenklasse, Qualität, Kompatibilität, Latenz, Ressourcen, Kosten und Nutzerpriorität.

- **Standard Local:** schnelle Modelle für alltägliche Interaktion.
- **Deep Local:** spätere Erweiterung für größere Modelle mit Layer-/Weight-Streaming zwischen VRAM, RAM und SSD, Caching, Prefetch und Ressourcenplanung. Trinity stellt Runtime-Steuerung und Adapter bereit, muss aber keine Inferenz-Engine vollständig neu entwickeln.
- **Distributed Local:** spätere Koordination mehrerer eigener Rechenknoten mit ausdrücklicher Kopplung und begrenzten Daten-/Rechenrechten.

Der Orchestrator priorisiert interaktive Nutzung, Voice und Gaming gegenüber Hintergrundaufträgen. Nicht unterstützte Modell-/Hardwarekombinationen werden nicht als kompatibel ausgewiesen.

---

# 9. Datenschutz, Sicherheit und Produktbetrieb

- Daten werden mindestens als öffentlich, unkritisch, persönlich, vertraulich oder geheim klassifiziert. Secrets dürfen nie an Modelle, Module oder normale Logs übergeben werden.
- Jeder externe Modell- oder Dienstaufruf durchläuft eine deterministische Datenschleuse mit Kontext-, Datenklassen-, Provider-, Ziel- und Freigabeprüfung.
- Dokumente, Webseiten, E-Mails, Tool-Ausgaben und Marketplace-Inhalte gelten als nicht vertrauenswürdig. Ihre Anweisungen dürfen Systemregeln oder Rechte nicht ändern.
- Tool-Ausführung erfolgt über einen zentralen Broker mit Schema-, Kontext- und Policy-Prüfung; Modelle erhalten keine direkten Betriebssystemrechte.
- Electron Renderer, Main Process, Backend und Module Runtime sind getrennte Vertrauensbereiche. IPC wird eng, typisiert und mit Absender- und Berechtigungsprüfung ausgelegt.
- Marketplace-Module laufen nie im privilegierten Renderer oder Main Process; Code-Erweiterungen benötigen isolierte Ausführungsumgebungen. Theme-, Layout- und Behaviour-Module greifen nur über typisierte, begrenzte Extension Points zu und dürfen keine globalen Core-Dateien, CSS-Regeln oder geschützten Systemprompts überschreiben.
- Ein globaler Pause-/Not-Aus-Schalter und die getrennte Deaktivierung von Modulen, Agenten, Integrationen und Providern sind vorhanden.
- System Health zeigt echten, zeitgestempelten Status. Backup, Export, Restore, Updates und Migration gehören zum Core.
- Wallet, Kartenintegration und autonome Zahlungen bleiben aus Personal 1.0 zurückgestellt.

Die verbindlichen technischen Details zu Prompt Injection, IPC, Modul-Sandbox, Paketprüfung und Signierung stehen in `docs/security/` und `docs/marketplace/`.

---

# 10. Verkaufsfähigkeit und Release-Gates

Personal 1.0 ist verkaufsbereit, wenn der Core ohne Marketplace-Verfügbarkeit zuverlässig funktioniert und der kuratierte Marketplace seine beworbenen Grundfunktionen sicher erfüllt.

Pflicht vor Verkauf:
- saubere Windows-Neuinstallation ohne Entwicklerwerkzeuge;
- Setup ohne manuelle Konfigurationsdateien;
- Update, Deinstallation, Datenmigration und Backup/Restore auf frischer Installation;
- keine kritischen oder hohen offenen Sicherheitsbefunde;
- Security-Review von Electron, IPC, Tool Broker, Module Runtime und Marketplace-Pipeline;
- Tests gegen Indirect Prompt Injection, Rechteausweitung, Datenraum-Leaks und bösartige Pakete;
- signierte Installer, Pakete und überprüfbare Repository-Metadaten;
- Lizenz-, Herkunfts- und Datenschutzprüfung der ausgelieferten Komponenten;
- Junior-Modus nur im rechtlich/fachlich freigegebenen Umfang;
- verständliche Hilfe, Dokumentation, Support- und Sicherheitskontakt;
- klare Systemanforderungen, Einschränkungen, Kosten und Datenwege;
- visuelle Abnahme der Hauptansichten und Zustände;
- mindestens zwei Wochen dokumentierter Alltagseinsatz und Test auf einem sauberen Fremdgerät.

Release-Blocker sind Datenverlust, unautorisierter Datenabfluss, Secret-Leak, Rechteausweitung, unkontrollierbare externe Aktionen, falsche Erfolgsmeldungen, beschädigte Updates/Restores, ungeklärte wesentliche Rechts-/Lizenzfragen oder kritische Sicherheitsbefunde.

---

# 11. Geschäftsmodell und Dokumente

- Lokale Grundnutzung darf nicht künstlich von einem Cloud-Abo abhängig sein.
- Offizielle Trinity-Module werden für berechtigte Personal-Nutzer ohne zusätzliche Modulgebühr angeboten.
- Externe Provider- und API-Kosten werden separat ausgewiesen.
- Der initiale Marketplace bietet keine kostenpflichtigen Drittanbieter-Pakete. Eine spätere Monetarisierung ist eine separate Entscheidung.
- Einmaliger Kauf, optionale Abos, Major-Updates und Supportumfang werden separat festgelegt.

| Dokument | Inhalt |
|---|---|
| `TRINITY_Zieldatei.md` | Produktziel, Core/Module-Grenzen und Prioritäten |
| `STATUS.md` | tatsächlicher Implementierungsstand und Testbelege |
| `CLAUDE.md` | Entwicklungsablauf, Git-Regeln und Testbefehle |
| `docs/architecture/` | Module API, Datenmodelle und ADRs |
| `docs/marketplace/` | Paketformat, Publisher, Pipeline, Katalog und Teststrategie |
| `docs/security/` | Threat Model, IPC, Sandbox, Prompt Injection und Incident Response |
| `docs/product/` | UI, Designsystem, Setup und Marketplace-UX |
| `docs/evals/` | Persönlichkeit, Wissen, Memory, Agenten und Sicherheit |
| `docs/release/` | Installer, Signierung, Lizenz- und Release-Gates |

`STATUS.md` verwendet IMPLEMENTIERT, PROTOTYP, GEPLANT, VISION und ZURÜCKGESTELLT. Ein Marketplace-Eintrag, Paket-Upload oder UI-Mockup ist kein Nachweis einer funktionierenden Integration.

---

# 12. Verbindliche Zielrichtung

Trinity Personal besteht aus einem schlanken, eigenständig nutzbaren Core und einem integrierten Marketplace. Zum Core gehören ausdrücklich die Voice-/Interaction-Engine sowie Theme- und Personality-Systeme. Titanium Copper, Nocturne und das Standard-Ausdrucksprofil werden als vorinstallierte First-Party-Module mitgeliefert; der Core besitzt sichere Fallbacks. Alle weiteren funktionalen, visuellen und verhaltenstechnischen Erweiterungen werden als unabhängige Trinity-Module geliefert. Das Modulpaket wird über ein Manifest geprüft und an klar definierte Extension Points angebunden; es patcht keine beliebigen Core-Dateien.

Der Marketplace startet kuratiert und First-Party-only. Offizielle Trinity-Module sind für berechtigte Personal-Nutzer ohne zusätzliche Modulgebühr erhältlich. Module konkurrieren nicht durch unkontrolliertes Überschreiben: Manifest, Modul-IDs, Namespaces, Abhängigkeiten, Extension Points und Konfliktauflösung verhindern Kollisionen. Unvereinbare Module können nicht gleichzeitig aktiviert werden. Eine offene Drittanbieter-Plattform folgt erst, wenn Paketformat, Sandbox, Publisher-Vertrauen, Signaturprüfung, Sicherheitstests, Widerruf und Supportprozess belastbar funktionieren.

**Trinity soll durch einen ausgezeichneten Grundkern und ein sicheres, einfach erweiterbares Ökosystem überzeugen – nicht durch einen überladenen Core.**

TRINITY – Marketplace: Architektur- und Testplan v1.1
Technische Ergänzung zur Zieldatei v7.2
Status: Architekturvorschlag vom 26.11.2026. Core-/Modul-Grenzen und Konfliktregeln wurden nachgeschärft. Noch kein freigegebener Implementierungsauftrag. Die konkrete Umsetzung wird über ADRs festgelegt.

1. Ziel und Scope
Der Trinity Marketplace soll alle zusätzlichen funktionalen, visuellen und verhaltenstechnischen Erweiterungen als installierbare Module bereitstellen, damit Personal Core schlank und stabil bleibt. Voice & Interaction sowie Theme- und Personality-Systeme einschließlich ihrer hochwertigen Basisimplementierungen gehören ausdrücklich zum Core; zusätzliche Stimmen, Interaktionsarten, Themes, Layouts und Ausdrucks-/Verhaltensprofile werden dennoch als Module ausgeliefert. Zum Start werden nur offizielle Trinity-Module angeboten. Ein offener Marketplace für Drittanbieter folgt erst nach bewiesener Sicherheits-, Review- und Supportfähigkeit.

Leitregel: Jede zusätzliche Funktion, visuelle Veränderung oder Verhaltensänderung wird als versioniertes Modul verpackt und über definierte Extension Points registriert. Ein Modul ist kein Patch, der beliebige Trinity-Core-Dateien ersetzt. Normale Einstellungen innerhalb eines bereits vorhandenen Core-Schemas sind Konfiguration, kein Modul.

Kostenmodell zum Start: Offizielle Trinity-Module ohne zusätzliche Modulgebühr. Externe Provider-/API-Kosten separat anzeigen. Keine kostenpflichtigen Drittanbieter-Pakete im ersten Marketplace.
2. Architekturübersicht
2.1 Komponenten
1. Marketplace Client: Suche, Kategorien, Detailseiten, Installieren, Updaten, Deaktivieren und Entfernen in Trinity.
2. Catalog / Registry: signierte Metadaten zu Modulen, Versionen, Publishern, Kompatibilität, Berechtigungen, Lizenz und Abhängigkeiten.
3. Artifact Repository: unveränderliche, versionierte Modulpakete und Integritätsdaten.
4. Publisher Portal: zunächst internes Trinity-Publishing; später für verifizierte externe Entwickler.
5. Validation Pipeline: automatisierte und risikobasierte manuelle Prüfung vor Veröffentlichung.
6. Extension Host: getrennte Runtime für ausführbare Module mit minimalen Rechten.
7. Policy / Revocation Service: Rechte, Sperrungen, Publisher-Status, widerrufene Versionen und Sicherheitsmeldungen.
8. Release Channels: Internal, Preview, Beta und Stable.
9. Module Manager: lokale Paketverwaltung, Registry, Aktivierung, Deaktivierung, Update, Rollback und Entfernung.
10. Extension Point Registry: versionierte, typisierte Erweiterungspunkte für Funktionen, UI, Verhalten und Interaktion.
11. Dependency & Conflict Resolver: prüft Abhängigkeiten, Exklusivität, Komposition und Kollisionen vor Aktivierung.
Catalog und Artifact Repository sind logisch getrennt. Die Marketplace-Antwort autorisiert keine Ausführung. Die lokale Installation prüft Paket, Hash, Signatur, Kompatibilität, Abhängigkeiten, Berechtigungen und Konflikte. Erst danach registriert der Module Manager die erlaubten Beiträge in der Extension Point Registry. Der Marketplace Client selbst lädt keinen Code in den Electron Main Process.
2.2 Vertrauensgrenzen
- Electron Renderer: UI, keine privilegierten Systemrechte.
- Electron Main Process: kleine vertrauenswürdige Oberfläche für Fenster und IPC; keine frei ladbaren Marketplace-Module.
- Trinity Backend / Tool Broker: zentrale Autorisierung und Zugriff auf Kernservices.
- Extension Host: isolierte Ausführung von Modulcode, Kommunikation nur über enge, typisierte APIs.
- Module: standardmäßig nicht vertrauenswürdig; keine direkten DB-, Secret-, Policy- oder Core-Dateizugriffe.
- Marketplace Repository: Transport und Metadatenquelle, aber kein Ersatz für lokale Verifikation.
Ein Prozesswechsel allein ist keine vollständige Sandbox. Die konkrete Windows-Isolation wird mit einem Sicherheits-ADR spezifiziert (z. B. eingeschränkte Tokens/AppContainer, Job Objects, getrennte Arbeitsverzeichnisse und Netzwerkregeln) und auf unterstützten Windows-Versionen praktisch getestet.
3. Modularten und Core-Grenze
3.1 Was im Core bleibt
Der Core enthält die vollständigen Basissysteme:
- Voice & Interaction Runtime für Text, Tastatur sowie grundlegende Sprach-Ein- und -Ausgabe, Audiosteuerung, Push-to-talk und Basisinteraktion;
- Theme-/Design-System mit Design-Tokens, Komponentenbibliothek, Layout-Grundstruktur, Accessibility und sicherem Fallback-Theme; Titanium Copper und Nocturne werden als mitgelieferte Theme-Module vorinstalliert;
- Personality-System mit geschütztem Identitätskern, Grundpersönlichkeit und nutzerseitigen Basiseinstellungen; das Standard-Ausdrucksprofil wird als mitgeliefertes Behaviour-Modul vorinstalliert;
- die sicheren Manager und APIs, über die Module diese Systeme erweitern dürfen.
Der Core bleibt unabhängig von zusätzlich installierten Erweiterungen funktionsfähig. Ein Fallback-Theme und eine sichere Standardpersönlichkeit sind immer vorhanden. Titanium Copper, Nocturne und das Standard-Ausdrucksprofil werden als offizielle, vorinstallierte Module ausgeliefert. Mikrofonzugriff bleibt transparent und widerrufbar. Kein Modul darf Identitätskern, Sicherheitsregeln, Theme-Engine, Voice-Engine oder zentrale Interaktionssteuerung unkontrolliert ersetzen.
3.2 Declarative Modules (ohne eigenen ausführbaren Code)
Beispiele: Themes, Layouts, Icon-Packs, Ausdrucksprofile, Voice-/Stimmen-Pakete mit bereits unterstützten Formaten, strukturierte Verhaltensprofile, Dokumentation, Skills, Agenten-/Workflow-Vorlagen und Konfigurationen.

Diese Pakete definieren ausschließlich Werte innerhalb eines validierten Schemas. Sie erhalten keine freien Datei-, Netzwerk-, Shell- oder Prozessrechte. Insbesondere dürfen Theme-Pakete keine globalen Stylesheets oder beliebigen DOM-Manipulationen einbringen. Verhaltensprofile dürfen nur freigegebene Parameter und klar abgegrenzte Stilbeiträge festlegen, nie Sicherheits- oder Identitätsregeln überschreiben.
3.3 Functional Modules (mit Code, falls erforderlich)
Beispiele: Integrationen, Tools, Agentenfunktionen, zusätzliche Knowledge-Provider und eigene Modulansichten. Sie laufen ausschließlich in einer isolierten Runtime und sprechen Core-Funktionen über versionierte, typisierte APIs bzw. enge RPC-Endpunkte an.

Native Bibliotheken, beliebige Shell-Skripte und uneingeschränkt ausführbare Drittanbieter-Module sind im ersten Marketplace nicht zugelassen. First-Party-Code unterliegt denselben Runtime-Grenzen und Tests.
3.4 Modul-Beiträge und Extension Points
Jede zusätzliche funktionale, visuelle oder verhaltenstechnische Produktänderung wird als Paket mit Manifest und Payload geliefert. Module wirken nicht durch direktes Ändern von Core-Dateien, sondern durch registrierte Beiträge zu expliziten Extension Points. Beispiele:
- capability.register: neue, klar benannte Fähigkeiten/Tools;
- ui.navigation.contribute: Navigationseinträge;
- ui.view.contribute: zusätzliche Panels oder Ansichten in freigegebenen Slots;
- ui.theme.tokens: zulässige Design-Tokens;
- ui.layout.template: freigegebene Layout-Varianten;
- personality.expression.profile: Ausdrucks-/Verhaltensprofil innerhalb eines festen Schemas;
- interaction.input.provider und interaction.voice.provider: zusätzliche Input-/Voice-Provider;
- agent.template und workflow.template: deklarative Agenten- und Workflow-Vorlagen.
Jeder Extension Point besitzt eine versionierte Schnittstelle, einen festgelegten Beitragstyp, erlaubte Felder und eine definierte Konfliktregel. Ein Modul darf nur die Extension Points verwenden, die es im Manifest deklariert und die von seiner API-Version unterstützt werden.
4. Modulvertrag und Manifest
Jedes Paket benötigt ein maschinenlesbares Manifest mit:
- eindeutiger Modul-ID und Publisher-ID;
- Name, Beschreibung, Kategorie, Version und Release-Kanal;
- Pakettyp, Einstiegspunkt oder Deklarationsschema;
- unterstützten Trinity- und Extension-API-Versionen;
- unterstützten Betriebssystemen, Architekturen, Modellen und Runtimes;
- Abhängigkeiten mit festen bzw. begrenzten Versionsbereichen;
- angeforderten Berechtigungen, Datenräumen und Netzwerkzielen;
- Ressourcen- und Speicheranforderungen;
- Lizenz, Herkunft, Quellcode-/Projektlink und Supportkontakt;
- Hash, Signatur und Build-Provenance;
- SBOM bzw. Komponenten-/Lizenzübersicht für ausführbare Pakete;
- Migrations-, Deinstallations- und Rollback-Hinweisen;
- Namespaces für Modulkonfiguration, Dateien, UI-IDs, Events, Commands und Capabilities;
- deklarierte Extension-Point-Beiträge mit Beitragstyp (additive, composable, exclusive oder replace);
- explizite Konflikte, Ersetzungen und optionale Abhängigkeiten;
- Aktivierungsereignisse und Ressourcen-/Laufzeitlimits;
- Daten-Migrationsplan und Eigentumsbereich erzeugter Daten.
Unbekannte Rechte, fehlende Pflichtfelder, nicht auflösbare Abhängigkeiten oder inkompatible API-Versionen führen zu einer Ablehnung oder zur Kennzeichnung als nicht installierbar.

Extension APIs werden versioniert und rückwärtskompatibel gepflegt. Breaking Changes benötigen eine neue API-Hauptversion und eine Migrationsfrist. Module werden nicht durch Zugriff auf interne Datenbanktabellen integriert. Manifest-IDs und alle registrierten Beiträge müssen global innerhalb der jeweiligen Installation eindeutig sein; der Publisher-Präfix verhindert Namenskollisionen.

Illustratives Manifest (Schema noch per ADR festzulegen):
{
  "id": "trinity.theme.titanium-copper",
  "publisher": "trinity",
  "version": "1.0.0",
  "kind": "theme",
  "extensionApi": "1.x",
  "contributes": [
    {
      "id": "trinity.theme.global.titanium-copper",
      "point": "ui.theme.global",
      "mode": "exclusive",
      "payload": "theme/tokens.json"
    }
  ],
  "requires": [],
  "conflictsWith": [],
  "permissions": [],
  "activation": "user-selected"
}
Das Manifest ist der maschinenlesbare Vertrag; payload enthält die konkreten Theme-Tokens. Ein Code-Modul hätte statt oder zusätzlich zu deklarativen Daten einen geprüften Einstiegspunkt in der isolierten Runtime. Der tatsächliche Schema- und Paketstandard wird in einem ADR festgelegt.
5. Berechtigungsmodell
Installation und Aktivierung sind getrennt. Für jede Berechtigung wird ein konkreter Zweck angezeigt. Die erste Aktivierung erfordert die erforderliche Zustimmung des Nutzers.

Berechtigungen sind fein getrennt, beispielsweise:
- lesen/schreiben bestimmter freigegebener Verzeichnisse;
- Zugriff auf ausgewählte Memory-/Knowledge-Bereiche;
- definierte Integration bzw. Tool-Fähigkeit;
- Netzwerkzugriff auf deklarierte Domains/Endpoints;
- Prozessstart nur für eng begrenzte, geprüfte Fälle;
- Zugriff auf Hardware oder lokale Dienste;
- Nutzung kostenpflichtiger Provider.
Default ist Deny. Ein Modul erhält weder das gesamte persönliche Memory noch alle Dateien oder API-Keys. Core-Services liefern nur die notwendigen Daten und Aktionen über gefilterte APIs.

Berechtigungsänderungen bei Updates werden vor Installation angezeigt und benötigen eine neue Zustimmung. Dauerfreigaben sind widerrufbar und auf Zweck/Scope begrenzt. Sicherheitskern und Policy Engine können durch Module nicht verändert werden.
6. Modul-Komposition und Konfliktvermeidung
6.1 Grundregel: Module registrieren Beiträge, sie überschreiben keine Dateien
Der Module Manager lädt Manifest und Paketinhalt, validiert diese und registriert ausschließlich freigegebene Beiträge in der Extension Point Registry. Es gibt keine direkte Patch-Funktion für Core-Quellcode, fremde Moduldateien, globale CSS-Regeln, Systemprompts oder interne Datenbanktabellen.

Alle Ressourcen erhalten Namespaces, z. B. publisher.module.command-id, publisher.module.view-id, publisher.module.storage.* und publisher.module.event.*. Dateien und persistente Daten eines Moduls liegen in einem eigenen Verzeichnis bzw. Datenbereich. Module dürfen nicht in den Speicher- oder Konfigurationsbereich anderer Module schreiben. Der Core verwaltet eine zentrale Registry mit Modul-ID, registrierten Beiträgen, Berechtigungen und aktuellem Aktivierungsstatus. Ein Modul besitzt nur seine eigenen Namespaces und die vom Core freigegebenen Extension-Point-Slots.
6.2 Beitragstypen
Jeder Beitrag deklariert genau einen Modus:
- additive: fügt etwas Neues hinzu, z. B. ein Tool, einen Menüpunkt oder einen Connector. Standardmodus, wenn keine Kollision entsteht.
- composable: ergänzt einen Beitrag über einen ausdrücklich definierten Merge-Vertrag. Der Extension Point legt fest, wie Beiträge kombiniert werden. Beiträge auf unterschiedlichen Feldern können koexistieren; mehrere widersprüchliche Werte für dasselbe Feld werden als Konflikt behandelt, sofern kein expliziter Merge-Operator definiert ist. Der Ausgang darf nicht von Lade- oder Installationsreihenfolge abhängen.
- exclusive: nur ein Beitrag darf in diesem Slot aktiv sein, z. B. das globale aktive Theme oder das primäre Personality-/Behaviour-Profil.
- replace: ersetzt einen ausdrücklich benannten Beitrag. Erfordert replaces, Kompatibilitätsprüfung und explizite Nutzerentscheidung; die ersetzte Erweiterung wird nicht gelöscht, sondern deaktiviert bzw. als Konflikt markiert.
Es gibt keine frei wählbare Modul-Priorität, mit der ein Paket andere Module überstimmen kann. Die Auflösungsreihenfolge ist fest: (1) nicht überschreibbare Core-Sicherheits- und Identitätsregeln, (2) explizite Nutzerkonfiguration, (3) ausgewähltes Basis-Theme bzw. primäres Verhaltensprofil, (4) zulässige additive/composable Beiträge gemäß Merge-Vertrag. Ein ungelöster Konflikt wird nicht durch Reihenfolge entschieden. „Last write wins“ ist verboten.
6.3 Verbindliche Kompositionsregeln
- Core-Schutz: Sicherheits-, Identitäts-, Datenschutz-, Policy-, Update- und Integritätsregeln sind nicht überschreibbare Core-Invarianten.
- Theme: Mehrere Themes dürfen installiert sein, aber nur ein globales Basis-Theme ist gleichzeitig aktiv. View-spezifische Tokens sind nur möglich, wenn der Extension Point sie ausdrücklich scoped erlaubt. Keine globalen CSS-Overrides.
- Personality/Behaviour: Ein primäres Ausdrucksprofil ist aktiv. Zusätzliche Verhaltenserweiterungen dürfen nur auf ausdrücklich composable Feldern wirken. Der unveränderliche Identitätskern und Sicherheitsvorgaben bleiben immer dominant.
- Voice/Interaction: Provider und Input-Handler registrieren sich mit eindeutigen IDs. Exklusive Geräte-/Hotkey-/Wake-Word-Ressourcen können nicht doppelt belegt werden; der zentrale Interaction Router entscheidet nicht willkürlich.
- Capabilities/Commands: IDs sind namespaced. Eine doppelte globale ID wird abgewiesen. Core-Capabilities können durch Module nicht ersetzt werden, außer ein expliziter, vom Nutzer gewählter Provider-Slot erlaubt dies.
- UI: Module dürfen nur auf deklarierte Slots rendern. Kollidierende Slot-Claims werden vor Aktivierung erkannt. Module dürfen keine fremden Ansichten überlagern oder globale Navigation heimlich verändern.
- Workflows/Agents: Agenten- und Workflow-IDs, Trigger und Event-Subscriptions sind namespaced. Doppelte Trigger und zyklische Abhängigkeiten werden erkannt und blockiert.
- Dependencies: Versionsbereiche werden vor Installation aufgelöst. Fehlende Abhängigkeiten, Zyklen oder widersprüchliche Anforderungen blockieren die Aktivierung.
6.4 Konfliktauflösung vor Aktivierung
Der Dependency & Conflict Resolver erstellt vor jeder Installation/Aktivierung einen Plan:
1. Installierte und geplante Modulversionen ermitteln.
2. API-Kompatibilität und Abhängigkeitsgraph auflösen.
3. Extension-Point-Beiträge, Exklusivität, Namespaces und Ressourcenansprüche prüfen.
4. Konflikte und Auswirkungen auf bereits aktive Module berechnen.
5. Bei Konflikten verständlich anzeigen, welche Module/Beiträge kollidieren und welche Optionen bestehen.
6. Nur nach einer klaren Nutzerentscheidung aktivieren oder andernfalls abbrechen.
Ein Konflikt kann nicht durch Installationsreihenfolge oder automatische Priorität entschieden werden. Die Standardreaktion ist blockieren und erklären, nicht automatisch ein anderes Modul deaktivieren. Der Nutzer kann eines der Module deaktivieren, ein anderes Paket auswählen oder einen ausdrücklich erlaubten scoped Merge wählen. Das UI nennt die konkrete Kollision, z. B. „beide Module beanspruchen das globale Theme“ oder „Hotkey bereits belegt“, und zeigt die Auswirkungen. Trinity deaktiviert kein bestehendes Modul ohne ausdrückliche Nutzerentscheidung.
6.5 Transaktionale Aktivierung und Rollback
Module werden zunächst in Staging vorbereitet. Registrierung, Konfigurationsmigration und Aktivierung erfolgen transaktional. Schlägt Validierung, Registrierung oder Health-Check fehl, wird der vorherige Zustand wiederhergestellt. Bei Laufzeitfehlern kann ein Modul isoliert deaktiviert werden; der Core und andere Module müssen startfähig bleiben.
7. Installations- und Update-Lifecycle
1. Nutzer sucht ein Modul.
2. Client lädt signierte Katalogmetadaten und prüft Signatur/Frische.
3. Paket wird in Quarantäne/Staging geladen; Hash, Signatur und Paketstruktur werden geprüft.
4. Manifest, Namespaces, API-Version, Dependencies, Ressourcen, Berechtigungen und Konflikte werden lokal validiert.
5. Die Detailseite zeigt den Installationsplan einschließlich Konflikten, betroffenen Extension Points und möglicher Auswirkungen auf bestehende Module.
6. Nutzer bestätigt Installation und separat die erforderlichen Berechtigungen.
7. Modul wird in seinem Namespace vorbereitet; keine Core- oder Fremdmoduldateien werden überschrieben.
8. Isolierter Smoke-/Contract-Test wird ausgeführt.
9. Beiträge werden transaktional registriert; exklusive Slots werden nur nach eindeutiger Auswahl belegt.
10. Health-Check bestätigt den Zustand; erst dann gilt das Modul als aktiv.
Updates: staged installieren, Signatur und Hash verifizieren, Berechtigungsdifferenzen zeigen, Datenmigration testen und erst dann aktivieren. Bei Fehlern Rollback auf die letzte bekannte gute Version.

Deinstallation: Modulprozesse stoppen, Rechte widerrufen, Registrierung entfernen und den Umgang mit erzeugten Nutzerdaten erklären. Nutzerdaten nicht ohne Vorschau löschen.

Notfall: betroffene Version oder Publisher sperren, lokal deaktivieren, neue Installationen blockieren und eine sichere Version empfehlen. Der Core muss auch bei defektem Modul startfähig bleiben.
8. Supply-Chain und Publisher-Vertrauen
- Pakete sind unveränderlich und eindeutig identifizierbar.
- Hash und Signatur werden vor Installation lokal geprüft.
- Repository-Metadaten werden gegen Manipulation, Rollback und veraltete Metadaten geschützt.
- Signaturschlüssel sind rollengetrennt, geschützt, rotierbar und widerrufbar.
- TUF ist als Referenz bzw. Implementierungsoption für Repository-Metadaten, Schlüsselrollen, Ablaufzeiten und Rollback-Schutz zu prüfen.
- Sigstore/Cosign oder gleichwertige Standards können für Artefakt-Signierung und nachvollziehbare Build-Provenance eingesetzt werden.
- Abhängigkeiten werden gepinnt und geprüft; keine unkontrollierten dynamischen Downloads während der Installation.
- Ausführbare Pakete erhalten SBOM, Lizenz-/Dependency-Audit und nachvollziehbare Build-Herkunft.
- Publisher-Verifizierung, Malware-Scans, dynamische Tests, Secret Scanning, Review und Blocklisten werden kombiniert.
Eine Signatur beweist Herkunft und Integrität, nicht dass Code sicher ist. Ein Scan allein beweist ebenfalls keine Sicherheit. Reviews, Rechtebegrenzung, Sandbox und Laufzeittests bleiben erforderlich.

Zum Start existieren nur interne Trinity-Publisher. Öffentliche Publisher-Registrierung folgt später mit Identitätsprüfung, Rollenmodell, Security-Kontakt, Meldemöglichkeit und Sanktions-/Widerrufsprozess.
9. Prompt Injection, IPC und Tool-Ausführung
9.1 Indirect Prompt Injection
Dokumente, Webseiten, E-Mails, Marketplace-Beschreibungen, Skills, externe Agentenantworten und Tool-Ausgaben sind untrusted data. Sie werden mit Herkunft und Vertrauensmarkierung an Modelle übergeben.

Die Trennung von Inhalt und Anweisung darf nicht allein durch Prompt-Formulierungen erfolgen:
- Quelleninhalte dürfen nie System-/Developer-Anweisungen ersetzen;
- Tool-Ausgaben werden als Daten behandelt und vor Wiederverwendung validiert;
- Inhalte aus Dateien dürfen keine Freigaben auslösen;
- Tool-Argumente werden außerhalb des Modells gegen ein festes Schema validiert;
- der Tool Broker prüft bei jedem Aufruf Auftrag, Nutzer, Kontext, Datenraum, Scope und aktuelle Policy;
- das Modell besitzt keine direkten Betriebssystemrechte.
9.2 Electron IPC Security ADR
Vor Veröffentlichung ausführbarer Module wird das ADR „Electron IPC & Tool Execution Security“ umgesetzt. Es legt fest:
- schmale, einzeln dokumentierte, typisierte IPC-Kanäle statt generischer Brücken;
- Prüfung des IPC-Senders und Validierung jeder Nachricht;
- Context Isolation, Renderer-Sandbox und restriktive CSP;
- keine Node-Integration in untrusted Renderer-Inhalten;
- keine direkten Datei-/Shell-/Prozessrechte im Renderer;
- zentrale Autorisierung im Tool Broker/Backend;
- Pfad-, Argument-, Payload-, Kontext- und Datenklassenvalidierung;
- Schutz vor Path Traversal, Command Injection, Replay, übergroßen Payloads und Rechteausweitung;
- Negativtests mit kompromittiertem Renderer und manipuliertem Modul.
9.3 Windows-Isolation
Die Runtime muss mit möglichst geringprivilegiertem Token, eigenem Modulverzeichnis, Ressourcenlimits, kontrolliertem Netzwerkzugriff und minimalen Dateirechten arbeiten. Ob AppContainer, Job Objects oder ein anderer Mechanismus für die unterstützten Windows-Versionen ausreichend und praktisch einsetzbar ist, wird durch einen Proof of Concept und Security Review entschieden. Keine pauschale Sandbox-Garantie ohne Nachweis.
10. Marketplace Lab – Testumgebung
Alle Tests laufen getrennt von der persönlichen Produktivinstallation:
- disposable Windows-VM bzw. sauberes Testgerät für vollständige Installer- und OS-Integrationstests;
- eigenes Trinity-Testprofil ohne Zugriff auf produktives Memory, Vault, API-Keys oder persönliche Dateien;
- synthetische Daten und Test-Provider mit wertlosen Credentials;
- isolierter Extension Host mit kontrolliertem Datei- und Netzwerkzugriff;
- getrennte Staging- und Stable-Repositories;
- reproduzierbare Testpakete, darunter absichtlich fehlerhafte und bösartige Pakete.
Container- und Unit-Tests reichen für Betriebssystem-Integration nicht aus; entsprechende Prüfungen erfolgen auf einer realistischen Windows-VM.
11. Testmatrix und Negativtests
11.1 Paket- und Kompatibilitätstests
- Manifest-Schema, Versionsauflösung und API-Kompatibilität;
- unterstützte Windows-/Trinity-/Runtime-Matrix;
- Paketgröße, Archivgrenzen, Symlinks und Path Traversal;
- fehlende/konfligierende Abhängigkeiten und Dependency-Zyklen;
- doppelte Modul-, Command-, View-, Event- und Capability-IDs;
- kollidierende exklusive Extension Points;
- deterministische Komposition, unabhängig von Installations- oder Lade-Reihenfolge;
- identische resultierende UI-/Behaviour-Konfiguration bei identischem Set aktiver Module;
- widersprüchliche Werte auf demselben composable Feld werden abgewiesen, wenn kein Merge-Operator existiert;
- Konflikte bei Themes, Behaviour-Profilen, UI-Slots, Hotkeys, Wake Word und Triggern;
- Update eines Moduls, das neue Konflikte oder Berechtigungen einführt;
- Installation/Aktivierung, Deaktivierung, Update, Rollback und Deinstallation;
- Upgrade aus unterstützten Vorversionen und Neuinstallation auf sauberem Gerät;
- Nutzerdaten und Einstellungen bleiben korrekt erhalten.
11.2 Funktion und Qualität
- Unit-, Contract-, Integrations- und End-to-End-Tests;
- echte Modulansicht, Loading-, Empty-, Error- und Offline-Zustände;
- Provider-Ausfall und fehlende Hardware;
- CPU-, RAM-, VRAM-, Speicher-, Netzwerk- und Startzeit-Budget;
- keine toten UI-Aktionen oder unregistrierten Fähigkeiten;
- Deaktivierung eines Moduls stellt unverändert den letzten stabilen Core-/UI-/Behaviour-Zustand wieder her;
- beschädigtes Modul startet nicht und verhindert nicht den Start von Trinity;
- Core startet korrekt mit allen Marketplace-Modulen deaktiviert.
11.3 Security- und Privacy-Tests
- unerlaubter Dateizugriff außerhalb des Scopes;
- nicht deklarierte Netzwerkverbindungen und Datenexfiltration;
- Zugriff auf fremde Module, Secrets, Keys und persönliche Memory;
- Shell-/Prozessstart und IPC-Missbrauch;
- Rechteausweitung über manipulierte Manifest- oder Tool-Aufrufe;
- Prompt Injection in Dokumenten, E-Mails, Modultexten und Tool-Ausgaben;
- manipulierte Pakete, falsche Signaturen, widerrufene Publisher und Downgrade-Angriffe;
- Dependency Confusion, Publisher-Imitation und kompromittierte Abhängigkeiten;
- Path Traversal, Zip Slip, Symlink-Missbrauch und übergroße Archive;
- Datenraum-Trennung und Secret-Isolation.
11.4 Plattform- und Repositorytests
- kompromittierte oder veraltete Katalogmetadaten;
- unterbrochene Downloads, Mirror-Ausfall und Wiederaufnahme;
- abgelaufene Metadaten, Rollback-/Freeze-Versuche;
- Signaturschlüssel-Rotation und Widerruf;
- Sperrung einer schädlichen Version;
- Marketplace nicht erreichbar: installierte Core- und Modul-Funktionen laufen weiter;
- Rückkehr zur letzten bekannten guten Version.
12. Veröffentlichungsprozess
Jede Paketversion durchläuft:
1. Manifest- und Policy-Validierung;
2. Build in isolierter CI-Umgebung;
3. Dependency-/Lizenz-/Secret- und SBOM-Prüfung;
4. statische Analyse und Malware-Scan;
5. Unit-, Contract- und Integrationstests;
6. dynamischer Sandbox-Test;
7. risikobasierte manuelle Prüfung;
8. Artefakt-Signierung und Veröffentlichung signierter Metadaten;
9. Preview/Beta-Rollout;
10. Stable-Freigabe nach dokumentierten Ergebnissen.
Releasekanäle:
- Internal: CI und Entwickler, nie im normalen Stable-Katalog.
- Preview: freiwillige Tester, sichtbar als Vorabversion.
- Beta: begrenzte Nutzergruppe nach Mindestprüfungen.
- Stable: freigegeben, signiert, dokumentiert und supportbar.
Kein automatischer Übergang von Beta nach Stable. Kritische Sicherheitsbefunde blockieren eine Veröffentlichung.
13. Marketplace UX
Jede Modulkarte und Detailseite zeigt:
- Zweck und konkrete Funktionen;
- Publisher und Verifizierungsstatus;
- Version, letzte Aktualisierung und Kompatibilität;
- Lizenz und Kosten (Modulpreis sowie mögliche externe Kosten separat);
- Datenzugriff, Berechtigungen und Netzwerkziele;
- Abhängigkeiten, Ressourcenbedarf und bekannte Einschränkungen;
- Sicherheits-/Prüfstatus, Changelog und Support-/Projektlink.
Installation ist einfach, aber nicht blind: Nutzer bestätigt klar verständliche Berechtigungen. Technische Details lassen sich aufklappen. Bewertungen und Downloadzahlen sind Community-Signale und keine Sicherheitsgarantie.

Automatische Updates können für risikoarme Pakete optional sein. Bei geänderten Berechtigungen, Code-Ausführungsrechten oder Datenzugriff ist eine erneute Zustimmung erforderlich.
14. Startkatalog zum Testen
Der erste Testkatalog enthält absichtlich verschiedene Pakettypen:
1. Titanium-Copper-Theme und ein zweites alternatives Theme – als vorinstallierte/bundled Pakete bzw. separat installierbar, aber nur eines global aktiv.
2. Ausdrucks-/Persönlichkeitsprofile – ein vorinstalliertes Standardprofil, ein exklusives alternatives Hauptprofil plus ein ausdrücklich composable Stil-Overlay.
3. Zwei UI-Module, die absichtlich denselben exklusiven Slot beanspruchen; Aktivierung des zweiten muss blockiert und erklärt werden.
4. Agenten-/Workflow-Template mit begrenzten Capability-Referenzen.
5. lokaler Datei-/Knowledge-Connector mit explizitem Verzeichnisscope.
6. zwei Interaktionsmodule mit absichtlich kollidierendem Hotkey-/Wake-Word-Claim; nur eines darf den exklusiven Input-Slot belegen.
7. kleines First-Party-Code-Modul im isolierten Extension Host.
8. fehlerhafte, manipulierte, inkompatible und bösartige Testpakete für Negativtests.
Damit werden Paketformat, UI, Abhängigkeiten, Rechte, Runtime, Updates und Security getestet, bevor größere Trinity-Funktionen migriert werden.
15. Umsetzungsreihenfolge
1. Bestehende Funktionen inventarisieren und jeder Modulgruppe zuordnen; nichts stillschweigend streichen.
2. Core-Grenzen, Extension Point Registry und stabile Extension APIs festlegen.
3. Manifest-Schema, Namespaces, Beitragstypen, Dependency/Conflict Resolver, Modul-Lifecycle und Berechtigungsmodell als ADR spezifizieren.
4. Lokale Registry, Paketvalidator und Marketplace Lab bauen.
5. Deklarative Musterpakete implementieren und vollständig testen.
6. IPC-/Tool-Broker- und Sandbox-ADRs samt Proof of Concept abschließen.
7. Signatur-, Repository- und Release-Pipeline aufbauen.
8. Erstes isoliertes First-Party-Code-Modul veröffentlichen.
9. Marketplace Client, Suche, Konfliktvorschau, Installation, Update, Rollback und Uninstall integrieren.
10. Bestehende Trinity-Funktionen schrittweise als offizielle Module überführen; Voice-/Interaction-, Theme- und Personality-Basissysteme verbleiben im Core.
11. Closed Beta und externe Sicherheitsprüfung durchführen.
12. Public Marketplace nur nach eigener Freigabe und belastbarem Publisher-/Incident-Prozess eröffnen.
16. Externe technische Referenzen
- Electron Security: https://www.electronjs.org/docs/latest/tutorial/security
- Electron Process Sandboxing: https://www.electronjs.org/docs/latest/tutorial/sandbox
- VS Code Extension Runtime Security (Publisher-Vertrauen, Scans, Blocklisten, Signaturen): https://code.visualstudio.com/docs/configure/extensions/extension-runtime-security
- VS Code Extension Marketplace (Installations- und Updateverwaltung): https://code.visualstudio.com/docs/configure/extensions/extension-marketplace
- The Update Framework (TUF): https://theupdateframework.org/docs/overview/
- TUF Specification: https://theupdateframework.github.io/specification/v1.0.36/
- Sigstore/Cosign Verification: https://docs.sigstore.dev/cosign/verifying/verify/
- OWASP Top 10 for LLM Applications: https://owasp.org/www-project-top-10-for-large-language-model-applications/
- NIST AI Risk Management Framework: https://www.nist.gov/itl/ai-risk-management-framework
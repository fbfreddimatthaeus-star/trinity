> Ausgelagert aus `TRINITY_Zieldatei.md` v5.4, Anhang E (Stand Commit 3c1e6d9), am 2026-11-16 nach Nutzer-Entscheidung OE-4 (`docs/architecture/v6-abgleich.md`). Wortlaut unverändert. Verweise auf Abschnitte meinen die Zieldatei; bei Konflikten gilt die Zieldatei.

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

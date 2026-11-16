(function (root, factory) {
  // Läuft im Browser (window.PROTO_DATA) und in Node (electron/test/prototype-observability.test.js).
  const data = factory();
  if (typeof module === "object" && module.exports) module.exports = data;
  else root.PROTO_DATA = data;
})(typeof self !== "undefined" ? self : this, function () {
  "use strict";
  // Observability-Prototyp (Zieldatei v6.0 Abschnitt 14 Punkt 4, Schritt Z3, 2026-11-16).
  // ALLES HIER IST ERFUNDEN. Namen sind fiktiv, Adressen nur example.org, Zahlen sind Beispielwerte.
  // Nichts davon kommt aus dem Backend, nichts wird gespeichert oder gesendet.
  //
  // Jede Kennzahl trägt Definition, Quelle, Zeitraum und Unsicherheit (Zieldatei 21.1).
  // Blöcke: metrics, table, list, detail, trace, audit, switch, columns, note. Optional `actions`:
  // Knöpfe, die im Prototyp gesperrt sind und sagen, wann sie gingen.

  const m = (label, value, def, source, period, uncertainty, state) => ({ label, value, def, source, period, uncertainty, state });

  const privateApp = {
    title: "Private Observability",
    sub: "Dein eigenes System, verständlich und bei Bedarf technisch genau (Zieldatei 21.2).",
    sections: {
      overview: {
        title: "Übersicht",
        intro: "Was läuft, was wartet, was kostet, was hakt.",
        blocks: [
          { type: "metrics", title: "Aufgaben", items: [
            m("aktiv", "2", "Aufgaben im Zustand „läuft“.", "Task-Manager (Mock)", "jetzt", "exakt"),
            m("wartend", "3", "Aufgaben, die auf dich oder eine Freigabe warten.", "Task-Manager (Mock)", "jetzt", "exakt"),
            m("abgeschlossen", "11", "Aufgaben mit erfülltem Abschlusskriterium.", "Task-Manager (Mock)", "letzte 7 Tage", "nur Aufgaben mit prüfbarem Kriterium; 4 ohne Kriterium nicht gezählt"),
            m("blockiert", "1", "Aufgaben, die ohne Eingriff nicht weiterkommen.", "Task-Manager (Mock)", "jetzt", "exakt", "warn"),
          ] },
          { type: "columns", blocks: [
            { type: "list", title: "Dienste und Anbieter", items: [
              { text: "Ollama lokal (qwen2.5:7b, llama3.1:8b)", tag: "verfügbar", state: "ok" },
              { text: "Groq (gpt-oss-120b)", tag: "verfügbar", state: "ok" },
              { text: "OpenRouter (nur :free)", tag: "langsam", state: "warn" },
              { text: "Gemini", tag: "Tageslimit 18/20", state: "warn" },
            ] },
            { type: "list", title: "Kontexte", items: [
              { text: "Personal", tag: "aktiv", state: "ok" },
              { text: "Work · Beispiel GmbH", tag: "verbunden (Mock)" },
            ] },
          ] },
          { type: "metrics", title: "Verbrauch und Rechner", items: [
            m("Tokens heute", "41.200", "Ein- plus Ausgabetokens aller Modellaufrufe.", "Token-Log (Mock)", "heute 00:00 bis jetzt", "lokale Modelle gezählt, Cloud laut Anbieterantwort"),
            m("Kosten Monat", "0,00 €", "Bekannte Kosten aus Anbieterpreisen.", "Budget-Guard (Mock)", "November 2026", "nur bekannte Preise; Gratis-Modelle mit 0 €"),
            m("CPU", "23 %", "Mittlere Prozessorlast.", "Betriebssystem (Mock)", "letzte 5 min", "±5 Prozentpunkte"),
            m("RAM", "11,2 / 16 GB", "Belegter Arbeitsspeicher.", "Betriebssystem (Mock)", "jetzt", "exakt"),
            m("GPU", "9,8 / 16 GB", "Belegter Grafikspeicher (beide lokale Modelle geladen).", "Grafiktreiber (Mock)", "jetzt", "Treiberangabe, ±0,2 GB"),
          ] },
          { type: "list", title: "Hinweise", items: [
            { text: "Freigabe: Zahlung 2,00 € an eine Quelle", tag: "wartet", state: "warn" },
            { text: "Recherche „Stromtarife“ fehlgeschlagen: Anbieter antwortet leer", tag: "Fehler", state: "err" },
            { text: "Ziel-Vorschlag „Vokabeln üben“", tag: "Frage" },
          ] },
        ],
      },
      agents: {
        title: "Agenten",
        intro: "Dein Hauptagent, interne Spezialisten und freigegebene fremde Agenten, klar nach Herkunft getrennt.",
        blocks: [
          { type: "table", title: "Agenten", cols: ["Agent", "Herkunft", "Fähigkeit", "Modell", "Status", "Kosten (Monat)", "Zuletzt"], rows: [
            ["Trinity", "eigen", "Gespräch, Orchestrierung", "qwen2.5:7b lokal", "aktiv", "0,00 €", "vor 2 min"],
            ["Code-Spezialist", "eigen", "Selbstentwicklung", "Laguna S 2.1 (OpenRouter free)", "bereit", "0,00 €", "gestern"],
            ["Recherche", "eigen", "Web-Recherche", "DeepSeek-R1 (OpenRouter free)", "Fehler", "0,00 €", "vor 1 h"],
            ["Reiseplaner", "Marktplatz", "Reisen planen", "lokal", "pausiert", "0,00 €", "vor 6 Tagen"],
            ["Angebots-Agent", "Organisation · Beispiel GmbH", "Angebote entwerfen", "von der Organisation vorgegeben", "nur Work", "—", "Mock"],
          ], actions: ["Starten", "Pausieren", "Deaktivieren"] },
          { type: "note", text: "Starten, Pausieren und Deaktivieren gehen nur mit Berechtigung. Organisations-Agenten laufen nur im Work-Kontext." },
        ],
      },
      tasks: {
        title: "Aufgaben",
        intro: "Eine Inbox, Privat und Work getrennt. Ein Klick zeigt das Detail.",
        blocks: [
          { type: "columns", blocks: [
            { type: "list", title: "Inbox · Privat", items: [
              { text: "Zahlung 2,00 € freigeben", tag: "Freigabe", state: "warn" },
              { text: "Ziel-Vorschlag „Vokabeln üben“", tag: "Frage" },
              { text: "Recherche „Stromtarife“", tag: "blockiert", state: "err" },
            ] },
            { type: "list", title: "Inbox · Work (Beispiel GmbH)", tone: "work", items: [
              { text: "Angebot an Beispiel Kunde freigeben", tag: "Freigabe", state: "warn" },
              { text: "Welches Projekt kommt in den Wochenbericht?", tag: "Frage" },
            ] },
          ] },
          { type: "detail", title: "Aufgabe: Recherche „Stromtarife“", fields: [
            ["Ziel", "Drei günstige Ökostromtarife für 2.500 kWh finden"],
            ["Status", "blockiert"],
            ["Abhängigkeiten", "Web-Recherche → Zusammenfassung"],
            ["Akteur", "Recherche-Agent"],
            ["Kosten", "0,00 € (Gratis-Modell), 3.400 Tokens"],
            ["Ergebnis", "noch keins"],
            ["Abschlusskriterium", "3 Tarife mit Quelle und Preis je kWh"],
          ], history: [
            ["10:02", "angelegt (Sprache)"], ["10:02", "läuft"], ["10:04", "Anbieter antwortet leer, 1. Wiederholung"], ["10:05", "blockiert nach 2 Wiederholungen"],
          ], actions: ["Freigeben", "Ablehnen", "Zurückstellen", "Erneut versuchen"] },
        ],
      },
      workflows: {
        title: "Workflows",
        intro: "Wiederkehrende Abläufe aus mehreren Schritten. Heute noch GEPLANT (Zieldatei 17).",
        blocks: [
          { type: "table", title: "Workflows", cols: ["Workflow", "Schritte", "Letzter Lauf", "Status", "Freigabepunkt"], rows: [
            ["Morgen-Briefing", "Wetter → Termine → Ziele → Zusammenfassung", "heute 07:30", "erledigt", "keiner"],
            ["Wochenrückblick", "Verlauf lesen → Fakten → Notiz im Vault", "So 18:00", "geplant", "Notiz bestätigen"],
            ["Rechnungsprüfung (Work)", "Eingang → Prüfung → Freigabe", "—", "wartet auf Zugang", "Freigabe durch Buchhaltung"],
          ], actions: ["Neuer Workflow"] },
        ],
      },
      models: {
        title: "Modelle & Verbrauch",
        intro: "Welche Aufgabe an welches Modell geht, was es dauert und was es kostet.",
        blocks: [
          { type: "table", title: "Routing nach Aufgabenklasse", cols: ["Aufgabenklasse", "Anbieter", "Modell-ID", "Rückfall"], rows: [
            ["Gespräch, Persönliches", "Ollama lokal", "qwen2.5:7b", "llama3.1:8b"],
            ["kurze Wissensfrage", "Groq", "openai/gpt-oss-120b", "qwen2.5:7b"],
            ["Entscheidung", "Ollama lokal", "llama3.1:8b", "qwen2.5:7b"],
            ["Selbstentwicklung", "OpenRouter", "poolside/laguna-s-2.1:free", "qwen2.5:7b"],
            ["großer Kontext", "Gemini", "gemini (Tageslimit 20)", "lokal, gekürzt"],
          ] },
          { type: "metrics", title: "Leistung", items: [
            m("Antwortzeit lokal", "2,4 s", "Median von Anfrage bis erstem Satz.", "Interaktions-Log (Mock)", "letzte 7 Tage", "Median aus 212 Antworten"),
            m("Antwortzeit Cloud", "1,1 s", "Median von Anfrage bis erstem Satz.", "Interaktions-Log (Mock)", "letzte 7 Tage", "Median aus 64 Antworten; Netz schwankt"),
            m("Cloud-Anteil", "23 %", "Anteil der Antworten, die ein Cloud-Modell gab.", "Model-Router (Mock)", "letzte 7 Tage", "exakt"),
            m("Rückfälle", "7", "Aufrufe, die auf das nächste Modell ausweichen mussten.", "Model-Router (Mock)", "letzte 7 Tage", "exakt", "warn"),
          ] },
          { type: "list", title: "Warnungen", items: [
            { text: "Gemini: 18 von 20 Anfragen heute verbraucht", tag: "Limit", state: "warn" },
            { text: "OpenRouter: 3 leere Antworten in 1 h", tag: "Anbieter", state: "warn" },
          ] },
        ],
      },
      traces: {
        title: "Verlauf & Traces",
        intro: "Eine Antwort von der Frage bis zum Ergebnis. Inhalte sind standardmäßig redigiert.",
        blocks: [
          { type: "trace", title: "Trace: „Was kostet ein Flug nach Lissabon im März?“", steps: [
            { depth: 0, actor: "Trinity", what: "Absicht erkannt: Recherche", at: "10:12:03", dur: "0,3 s", status: "ok" },
            { depth: 1, actor: "Datenschleuse", what: "bereinigt, 1 Name entfernt, erlaubt", at: "10:12:03", dur: "0,01 s", status: "ok" },
            { depth: 1, actor: "Recherche-Agent", what: "DeepSeek-R1 (OpenRouter free)", at: "10:12:04", dur: "6,8 s", status: "ok" },
            { depth: 2, actor: "Werkzeug: Websuche", what: "3 Quellen", at: "10:12:05", dur: "2,1 s", status: "ok" },
            { depth: 1, actor: "Trinity", what: "Antwort zusammengefasst (qwen2.5:7b lokal)", at: "10:12:11", dur: "1,9 s", status: "ok" },
          ], actions: ["Inhalte zeigen", "Trace exportieren"] },
          { type: "note", text: "Inhalte zeigen und Exportieren gehen nur nach deiner Freigabe (Zieldatei 21.2)." },
        ],
      },
      marketplace: {
        title: "Marktplatz",
        intro: "Agenten und Erweiterungen anderer, mit Herkunft, Rechten und Datenweg.",
        blocks: [
          { type: "table", title: "Angebote", cols: ["Name", "Anbieter", "braucht", "Daten verlassen den PC", "Status"], rows: [
            ["Reiseplaner", "Beispiel-Entwicklerin", "Kalender lesen", "nein", "installiert"],
            ["Steuer-Helfer", "Beispiel Software", "Dateien in Dokumente/Steuer", "ja, bereinigt", "nicht installiert"],
            ["Aussehen „Glut“", "Trinity", "nichts", "nein", "installiert"],
          ], actions: ["Installieren"] },
        ],
      },
      settings: {
        title: "Einstellungen",
        intro: "Was Trinity darf und wohin Daten gehen.",
        blocks: [
          { type: "detail", title: "Datenschleuse", fields: [
            ["Gespräche", "nur zu Groq, ohne Gedächtnis-Inhalte"],
            ["Selbstentwicklung, Recherche", "nur bereinigt"],
            ["Ganze Repositories", "nur zu Gemini"],
            ["Schlüssel, settings.json", "nie"],
          ], actions: ["Ändern"] },
          { type: "detail", title: "Kontexte", fields: [
            ["Personal", "dein Gedächtnis, deine Aufgaben"],
            ["Work · Beispiel GmbH", "getrennter Datenraum, Regeln der Organisation (ADR 0001)"],
          ], actions: ["Verbindung trennen"] },
        ],
      },
    },
  };

  const DEPT = (name, backlog, wait, approvals, cost, agents, bottleneck) => ({ name, blocks: [
    { type: "metrics", title: `Abteilung ${name}`, items: [
      m("Aufgabenbestand", backlog, "Offene Aufgaben der Abteilung.", "Workflow-Engine (Mock)", "jetzt", "exakt"),
      m("Wartezeit", wait, "Median der Zeit, in der Aufgaben auf eine Freigabe warten.", "Workflow-Engine (Mock)", "letzte 30 Tage", "Median; Ausreißer über 5 Tage einzeln gelistet"),
      m("offene Freigaben", approvals, "Freigabepunkte, die gerade warten.", "Workflow-Engine (Mock)", "jetzt", "exakt", Number(approvals) > 3 ? "warn" : undefined),
      m("Kosten", cost, "Bekannte Modell- und Werkzeugkosten der Abteilung.", "Kostenstelle (Mock)", "November 2026", "nur bekannte Preise"),
    ] },
    { type: "list", title: "Agenten der Abteilung", items: agents.map((a) => ({ text: a })) },
    { type: "list", title: "Engpass", items: [{ text: bottleneck, state: "warn", tag: "Engpass" }] },
    { type: "note", text: "Keine privaten Chat- oder Gedächtnis-Inhalte der Mitarbeitenden (Zieldatei 21.3)." },
  ] });

  const enterpriseApp = {
    title: "Enterprise Observability",
    sub: "Organisation Beispiel GmbH (fiktiv). Steuert Infrastruktur, überwacht keine Menschen (Zieldatei 21.3, 21.4).",
    sections: {
      org: {
        title: "Organisation",
        intro: "Zustand der ganzen Organisation auf einen Blick.",
        blocks: [
          { type: "metrics", title: "Durchsatz", items: [
            m("Aufgaben erledigt", "312", "Aufgaben mit erfülltem Abschlusskriterium.", "Workflow-Engine (Mock)", "letzte 7 Tage", "ohne 41 Aufgaben ohne prüfbares Kriterium"),
            m("Workflows aktiv", "18", "Laufende Workflow-Instanzen.", "Workflow-Engine (Mock)", "jetzt", "exakt"),
            m("blockiert", "3", "Instanzen, die ohne Eingriff nicht weiterkommen.", "Workflow-Engine (Mock)", "jetzt", "exakt", "warn"),
            m("überfällig", "2", "Instanzen über ihrer Soll-Durchlaufzeit.", "Workflow-Engine (Mock)", "jetzt", "Soll-Zeit je Vorlage", "warn"),
            m("Fehlerquote", "1,8 %", "Fehlgeschlagene Schritte durch alle Schritte.", "Workflow-Engine (Mock)", "letzte 7 Tage", "±0,3 Prozentpunkte"),
            m("Budget", "412 / 1.000 €", "Verbrauchte Modell- und Werkzeugkosten gegen das Monatsbudget.", "Kostenstelle (Mock)", "November 2026", "nur bekannte Preise"),
          ] },
          { type: "columns", blocks: [
            { type: "list", title: "Agenten und Anbieter", items: [
              { text: "Lokale Modelle (Rechenzentrum)", tag: "verfügbar", state: "ok" },
              { text: "Cloud-Anbieter A", tag: "verfügbar", state: "ok" },
              { text: "Cloud-Anbieter B", tag: "gestört", state: "err" },
            ] },
            { type: "list", title: "Wichtige Meldungen", items: [
              { text: "Freigabe: neue Vorlage „Lieferantenprüfung“ v2", tag: "Freigabe", state: "warn" },
              { text: "3 abgelehnte Zugriffe auf Datenklasse „vertraulich“", tag: "Sicherheit", state: "err" },
            ] },
          ] },
          { type: "table", title: "Modellverteilung", cols: ["Modellklasse", "Anteil Aufrufe", "Kosten"], rows: [
            ["lokal", "71 %", "0 € (Strom nicht erfasst)"], ["Cloud A", "24 %", "318 €"], ["Cloud B", "5 %", "94 €"],
          ] },
        ],
      },
      structure: {
        title: "Struktur",
        intro: "Organisation, Abteilungen, Teams, Zuständigkeiten und Eskalationswege.",
        blocks: [
          { type: "list", title: "Aufbau", items: [
            { depth: 0, text: "Beispiel GmbH", tag: "Executive Overseer (Agent)" },
            { depth: 1, text: "Vertrieb", tag: "Department Overseer · 2 Teams" },
            { depth: 2, text: "Team Angebote", tag: "4 Work Endpoints" },
            { depth: 2, text: "Team Bestandskunden", tag: "3 Work Endpoints" },
            { depth: 1, text: "Buchhaltung", tag: "Department Overseer · 1 Team" },
            { depth: 2, text: "Team Rechnungen", tag: "3 Work Endpoints" },
            { depth: 1, text: "IT", tag: "Department Overseer · 1 Team" },
            { depth: 2, text: "Team Betrieb", tag: "2 Work Endpoints" },
          ] },
          { type: "detail", title: "Delegation und Eskalation", fields: [
            ["Department Overseer darf", "Aufgaben innerhalb der Abteilung verteilen, bis 50 € je Aufgabe"],
            ["Eskalation", "Abteilung → Executive Overseer → Abteilungsleitung (Mensch)"],
            ["Work Endpoints", "12 verbunden; private Inhalte bleiben auf den Geräten"],
          ] },
        ],
      },
      departments: {
        title: "Abteilungen",
        intro: "Engpässe, Wartezeiten und Kosten je Abteilung.",
        blocks: [
          { type: "switch", label: "Abteilung", options: [
            DEPT("Vertrieb", "27", "6 h", "4", "188 €", ["Angebots-Agent v3", "Recherche (geteilt)"], "Freigabe von Angeboten über 10.000 €"),
            DEPT("Buchhaltung", "14", "1,5 Tage", "2", "121 €", ["Rechnungsprüfer v1", "Extraktion (geteilt)"], "Zugang zum Rechnungseingang fehlt"),
            DEPT("IT", "6", "2 h", "1", "103 €", ["Ticket-Sortierer v2"], "keiner"),
          ] },
        ],
      },
      workflows: {
        title: "Workflows",
        intro: "Vorlagen, laufende Instanzen, Freigabepunkte und Versionen.",
        blocks: [
          { type: "table", title: "Vorlagen", cols: ["Vorlage", "Version", "Instanzen", "Freigabepunkte", "Wiederholungen", "geändert"], rows: [
            ["Angebot erstellen", "v3", "9", "Preis über 10.000 €", "4", "03.11."],
            ["Rechnungsprüfung", "v1", "5", "jede Rechnung", "0", "12.10."],
            ["Lieferantenprüfung", "v2 (Entwurf)", "0", "Vorlage selbst wartet auf Freigabe", "—", "15.11."],
          ] },
          { type: "table", title: "Blockierte Schritte", cols: ["Instanz", "Schritt", "Grund", "seit"], rows: [
            ["Rechnungsprüfung #41", "Eingang lesen", "Zugang fehlt", "2 Tage"],
            ["Angebot #207", "Preisfreigabe", "wartet auf Abteilungsleitung", "6 h"],
            ["Angebot #211", "Entwurf", "Cloud-Anbieter B gestört", "40 min"],
          ], actions: ["Version vergleichen", "Instanz neu starten"] },
        ],
      },
      registry: {
        title: "Agenten & Registry",
        intro: "Registrierte Agenten mit Version, Anbieter, Fähigkeiten, Datenklassen und Scopes.",
        blocks: [
          { type: "table", title: "Registry", cols: ["Agent", "Version", "Anbieter", "Fähigkeiten", "Datenklassen", "Scope", "Verfügbar", "Fehler (7 T.)", "Kosten"], rows: [
            ["Angebots-Agent", "3.1", "intern", "Angebote entwerfen", "intern", "Vertrieb", "ja", "2", "188 €"],
            ["Rechnungsprüfer", "1.0", "intern", "Rechnungen prüfen", "vertraulich", "Buchhaltung", "ja", "0", "121 €"],
            ["Extraktion", "2.5", "Cloud A", "Felder aus Dokumenten", "intern", "geteilt", "ja", "1", "64 €"],
            ["Ticket-Sortierer", "2.0", "lokal", "Tickets einordnen", "intern", "IT", "ja", "0", "0 €"],
          ], actions: ["Agent aktivieren"] },
          { type: "note", text: "Aktivieren geht nur über Policy und Berechtigung (Zieldatei 21.3)." },
        ],
      },
      members: {
        title: "Mitglieder & Verbindungen",
        intro: "Rollen, verbundene persönliche Agenten und Work-Scopes. Keine privaten Präferenzen.",
        blocks: [
          { type: "table", title: "Mitglieder", cols: ["Name", "Adresse", "Rolle", "Verbindung", "Work-Scopes"], rows: [
            ["Kim Muster", "kim.muster@example.org", "Abteilungsleitung Vertrieb", "aktiv", "Vertrieb"],
            ["Robin Probe", "robin.probe@example.org", "Buchhaltung", "eingeschränkt", "Rechnungen (nur lesen)"],
            ["Alex Beispiel", "alex.beispiel@example.org", "IT-Betrieb", "aktiv", "IT, geteilt"],
            ["Sam Platzhalter", "sam.platzhalter@example.org", "ehemals Vertrieb", "widerrufen", "—"],
          ], actions: ["Verbindung widerrufen", "Offboarding starten"] },
          { type: "note", text: "Hier steht, wer verbunden ist und was er darf. Wie viel jemand arbeitet, steht hier nicht (Zieldatei 21.4)." },
        ],
      },
      policies: {
        title: "Richtlinien & Sicherheit",
        intro: "Datenklassen, erlaubte Anbieter und Werkzeuge, Freigabepflichten.",
        blocks: [
          { type: "table", title: "Datenklassen", cols: ["Klasse", "erlaubte Verarbeitung", "Freigabe nötig"], rows: [
            ["öffentlich", "lokal, Cloud A, Cloud B", "nein"],
            ["intern", "lokal, Cloud A", "nein"],
            ["vertraulich", "nur lokal", "ja, Abteilungsleitung"],
          ] },
          { type: "table", title: "Policy-Versionen", cols: ["Version", "Änderung", "von", "am"], rows: [
            ["7", "Cloud B für „intern“ gesperrt", "IT-Betrieb", "10.11."],
            ["6", "Freigabe für Angebote über 10.000 €", "Vertrieb", "28.10."],
          ] },
          { type: "list", title: "Auffällige Zugriffe", items: [
            { text: "Extraktion wollte „vertraulich“ an Cloud A senden — blockiert", tag: "3×", state: "err" },
          ] },
        ],
      },
      analytics: {
        title: "Analyse & Kosten",
        intro: "Kosten und Qualität auf Ebene von Prozessen und Workflows, nie von Personen (Zieldatei 21.4, 22.3).",
        blocks: [
          { type: "table", title: "Kosten", cols: ["Workflow", "Abteilung", "Agent", "Modell", "Kosten (Monat)"], rows: [
            ["Angebot erstellen", "Vertrieb", "Angebots-Agent", "Cloud A", "188 €"],
            ["Rechnungsprüfung", "Buchhaltung", "Rechnungsprüfer", "lokal + Cloud A", "121 €"],
            ["Ticket-Eingang", "IT", "Ticket-Sortierer", "lokal", "0 €"],
          ] },
          { type: "metrics", title: "Prozessqualität", items: [
            m("Durchlaufzeit Angebot", "1,4 Tage", "Median von Anfrage bis versendetem Angebot.", "Workflow-Engine (Mock)", "letzte 30 Tage", "Median aus 61 Instanzen"),
            m("Nacharbeit Angebot", "12 %", "Angebote, die nach der Freigabe geändert werden mussten.", "Review-Ergebnis (Mock)", "letzte 30 Tage", "nur Angebote mit Review"),
            m("Retry-Rate", "3,1 %", "Wiederholte Schritte durch alle Schritte.", "Workflow-Engine (Mock)", "letzte 7 Tage", "±0,4 Prozentpunkte"),
            m("menschliche Freigaben", "57", "Freigabepunkte, die ein Mensch entschieden hat.", "Workflow-Engine (Mock)", "letzte 7 Tage", "exakt"),
          ] },
          { type: "note", text: "Kein Ranking von Mitarbeitenden, keine Aktivitätsprofile. Viele Tokens oder Nachrichten heißen nicht viel Nutzen." },
        ],
      },
      audit: {
        title: "Audit",
        intro: "Wer oder was hat wann was getan, und welche Regel hat entschieden.",
        blocks: [
          { type: "audit", title: "Audit-Protokoll", cols: ["Zeit", "Task", "Agent", "Benutzer", "Ressource", "Entscheidung"], filters: ["Task", "Agent", "Benutzer", "Ressource"], rows: [
            ["16.11. 09:12", "Angebot #207", "Angebots-Agent", "Kim Muster", "Preisliste 2027", "erlaubt (Policy 6)"],
            ["16.11. 09:40", "Rechnungsprüfung #41", "Rechnungsprüfer", "Robin Probe", "Rechnungseingang", "abgelehnt (kein Scope)"],
            ["16.11. 10:05", "Extraktion #88", "Extraktion", "—", "Vertrag (vertraulich)", "blockiert (Policy 7)"],
            ["16.11. 10:31", "Ticket #530", "Ticket-Sortierer", "Alex Beispiel", "Ticket-Queue", "erlaubt (Policy 7)"],
            ["15.11. 17:02", "Offboarding", "—", "Sam Platzhalter", "Verbindung", "widerrufen"],
          ], actions: ["Export für Prüfer"] },
          { type: "note", text: "Export nur für autorisierte Prüfer. Das Protokoll ist gegen Änderung geschützt (Zieldatei 21.3)." },
        ],
      },
    },
  };

  return { private: privateApp, enterprise: enterpriseApp };
});

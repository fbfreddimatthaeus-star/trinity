(function (root, factory) {
  // Läuft im Browser (window.TrinityPanelHelp, vor panels.js geladen) UND in Node (require) für die Tests
  // (electron/test/panel-help.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityPanelHelp = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // 2026-11-18 (Zieldatei 27.7, kontextbezogene Hilfe): kurze Hilfe je Seiten-Panel, geöffnet über den
  // „?“-Knopf im Panel-Kopf. Nur Text — panels.js setzt ihn per textContent, nie als HTML.
  const TEXTS = {
    notices: "Hier sammelt Trinity, was deine Aufmerksamkeit braucht: Störungen bei Hardware und Anbietern, fertige Aufgaben, Ziel-Erinnerungen, offene Freigaben und Sicherheitshinweise. Den Fehlercode und den Lösungshinweis zu einer Störung zeigt der Chat unter der Meldung.",
    skills: "Im Learn Mode lernt Trinity ein Thema in der Zeit, die du vorgibst, und legt das Ergebnis als Skill ab. Oben steht die laufende Lern-Session, darunter die gelernten Skills. Eine laufende Session siehst du auch in der Aufgabenleiste.",
    junior: "Der Junior-Modus ist für Nutzer unter 18: Trinity hält dann zusätzliche Schutzregeln ein, und Eltern bekommen eigene Funktionen. Hier schaltest du ihn ein und aus.",
    goals: "Ziele sind Langzeit-Vorhaben, an denen Trinity dauerhaft weiterarbeitet. Unter „Neues Ziel“ legst du eins an. In den Ruhezeiten hält Trinity Ziel-Nachrichten an Telegram zurück, im HUD erscheinen sie trotzdem.",
    sleep: "Trinity kennt drei Zustände: arbeiten, Standby mit Herzschlag und schlafen. Im Schlaf prüft Trinity die gemerkten Fakten und korrigiert sie. Unter „Letzte Nacht“ steht, was sich geändert hat, jede Korrektur lässt sich einzeln zurücknehmen.",
    learning: "Hier legst du Lernziele an, mit Lernprofil, Plan zum Abhaken und Lernkarten. Fällige Karten fragst du ab und bewertest dich selbst: gewusst, teilweise oder nicht gewusst. Vorschläge von Trinity kommen nur auf Wunsch und gelten erst, wenn du sie übernimmst.",
    timeline: "Hier siehst du Ereignisse aus Zielen, Entscheidungen und Lernzielen, aber nur aus Quellen, die du freigibst. Alte Stände vergleichst du nebeneinander und löschst sie einzeln, das Original bleibt. Szenarien rechnen nur mit deinen Annahmen und ändern am Ziel nichts.",
    graph: "Hier siehst du, wie deine Ziele, Teilziele, Entscheidungen und Lernziele zusammenhängen. Trinity zeigt nur, was in deinen Dateien steht, jede Beziehung nennt ihre Datei. Die Quellen gibst du im Panel Zeitleiste frei, gespeichert wird nichts.",
    agents: "Jeder Agent hat einen Vertrag mit Stufen, Modellen, Werkzeugen und Gedächtnisbereichen, und die Policy Engine erlaubt ihm nur, was darin steht. „Testen“ zeigt, was ein Agent wirklich darf, ändern kannst nur du. Unten steht das Audit-Protokoll jeder Entscheidung, ohne Inhalte.",
    workflows: "Ein Workflow ist eine Aufgabe in mehreren Schritten mit einer Prüfung am Ende. Der Pilot ist der Recherche-Bericht. Schritte, die deine Freigabe brauchen, warten auf dich.",
    models: "Hier legst du fest, welche Modelle Trinity nutzt: lokale über Ollama, Cloud-Anbieter und welches Modell welche Aufgabe übernimmt. Cloud-Aufrufe laufen immer durch die Datenschleuse, ohne dein Opt-in bleibt alles lokal. „Status je Dienst“ zeigt, was gerade erreichbar ist.",
    wallet: "Zurückgestellt (nicht in 1.0): Das Wallet für Aufgaben, die etwas kosten, ist aus und im Menü verborgen. Zahlungen brauchen deine Freigabe, offene stehen unter „Wartet auf dich“. Die Grenzen gelten immer, auch nach einer Freigabe.",
    memory: "Trinity merkt sich Dinge im Obsidian-Vault auf diesem PC. Hier siehst du den Vault, die heutige Sitzung und das Codebase-Wissen und kannst deine Erinnerungen durchsuchen. Die Fakten fließen in jede Antwort ein.",
    health: "Hier siehst du, ob Trinity gesund ist: lokales Modell, Anbieter, Vault, Speicherplatz, Arbeitsspeicher, Aufgaben, Sicherung und Version. Jeder Punkt hat Stufe, Prüfzeitpunkt und nächsten Schritt, und was nie oder vor zu langer Zeit geprüft wurde, gilt als unbekannt. Das Panel ändert nichts.",
    ops: "Hier steht alle Arbeit von Trinity an einer Stelle: was läuft, was wartet, was eine Freigabe braucht und was fehlgeschlagen ist. Freigaben erteilst du in der Inbox. Die Liste liegt nur im Speicher und ist nach einem Neustart leer.",
    traces: "Zu den letzten Antworten zeigt Trinity Modell, Weg durch die Datenschleuse und Dauer. Inhalte werden dabei nicht gespeichert. Die Liste liegt nur im Speicher und ist nach einem Neustart leer.",
    discover: "Kurze Vorführungen, was Trinity kann. Eine Vorführung startet nur, wenn du sie auswählst.",
    extensions: "Erweiterungen ändern Aussehen oder Verhalten oder bringen Skills mit. Hier siehst du, was installiert ist.",
    settings: "Hier schaltest du einzelne Funktionen an und aus, jede Änderung landet in config/settings.json. Unter „Dateizugriff“ gibst du Ordner frei, in denen Trinity lesen darf. Unter „Hilfe bei Problemen“ erstellst du nach deiner Freigabe ein Diagnose-Paket ohne Schlüssel und Gesprächsverlauf.",
    identity: "identity.md legt fest, wer Trinity ist und wie Trinity spricht. Darunter stehen die Fakten, die Trinity sich gemerkt hat. Beides liegt im Vault auf diesem PC.",
    connect: "Hier verwaltest du Kontakte, deine eigenen Geräte (Trinity Connect) und weitere Integrationen. Verbindungen zu Trinity anderer Personen sind geplant, bis dahin spricht Trinity mit keiner fremden Instanz.",
    privacy: "Hier siehst du, was auf diesem Rechner bleibt und was ihn verlassen darf. Die Datenschleuse bestimmt, welche Daten zu welchem Anbieter dürfen.",
    languages: "Trinity erkennt Deutsch und Englisch und antwortet in der Sprache, die du sprichst. Unter „Stimmen“ wählst du die Stimme je Sprache. Alles läuft auf diesem PC.",
  };

  function text(id) {
    return Object.prototype.hasOwnProperty.call(TEXTS, id) ? TEXTS[id] : "";
  }

  return { TEXTS, text };
});

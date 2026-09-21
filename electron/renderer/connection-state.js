(function (root, factory) {
  // Läuft im Browser (window.TrinityConnection) UND in Node (require) — die
  // Zeitlogik ist so ohne DOM testbar (electron/test/connection-state.test.js).
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.TrinityConnection = factory();
  }
})(typeof self !== "undefined" ? self : this, function () {
  // Beta-Vorbereitung 1.3 — was der Nutzer statt "GETRENNT — VERSUCHE
  // ERNEUT..." sieht. Keine rohen WebSocket-Zustände, keine Codes.
  //
  //   ok          verbunden und das Backend meldet sich regelmäßig
  //   connecting  Backend startet noch / kurzer Aussetzer (bis startupGraceMs)
  //   timeout     zu lange keine Verbindung ODER verbunden, aber stumm
  //               (hängt): Neustart-Button
  //   restarting  Neustart wurde angestoßen, wir warten auf das Backend
  //
  // Das Backend sendet alle 25s einen service_status-Broadcast — 90s Stille
  // bei offener Verbindung heißt: der Event-Loop steht.
  const MESSAGES = {
    connecting: "Trinity Backend startet noch... bitte warte kurz.",
    timeout: "Trinity antwortet nicht. Versuche neu zu starten.",
    restarting: "Trinity wird neu gestartet…",
    restartFailed:
      "Der Neustart hat nicht geklappt. Bitte schließe Trinity und starte start-trinity.bat noch einmal.",
  };

  function create({ startupGraceMs = 60000, silenceMs = 90000, restartGraceMs = 90000, now = () => Date.now() } = {}) {
    let connected = false;
    let since = now(); // seit wann besteht der aktuelle Zustand (Start der App / letzte Trennung)
    let lastMessageAt = now();
    let restartingSince = null;

    return {
      onOpen() {
        connected = true;
        lastMessageAt = now();
        restartingSince = null;
      },
      onClose() {
        if (connected) since = now(); // erst ab der Trennung zählen, nicht ab dem App-Start
        connected = false;
      },
      onMessage() {
        lastMessageAt = now();
      },
      startRestart() {
        restartingSince = now();
        if (connected) {
          connected = false;
          since = now();
        }
      },
      // Der Neustart ließ sich gar nicht anstoßen (z.B. start-trinity-backend.bat
      // fehlt): zurück in den Timeout-Zustand, damit der Button wieder erscheint
      // und der Nutzer es erneut versuchen kann.
      cancelRestart() {
        restartingSince = null;
      },
      evaluate() {
        const t = now();
        if (connected) return t - lastMessageAt > silenceMs ? "timeout" : "ok";
        if (restartingSince !== null && t - restartingSince < restartGraceMs) return "restarting";
        return t - since < startupGraceMs ? "connecting" : "timeout";
      },
    };
  }

  return { MESSAGES, create };
});

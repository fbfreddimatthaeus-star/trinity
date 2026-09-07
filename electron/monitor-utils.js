// Monitor-Auflösung für die TrinityOS Display (zweiter Monitor, siehe
// CLAUDE.md "Ambient Display"). Eigenständiges Modul statt Inline-Logik in
// trinity-display.js, damit es unabhängig testbar bleibt (siehe
// test/trinity-display.test.js).

/**
 * Löst `setting` (aus config/settings.json: `display.index`) gegen die
 * tatsächlich angeschlossenen Monitore auf.
 *
 * - Zahl N        -> displays[N], mit Fallback auf den primären Monitor +
 *                    console.warn() falls N nicht existiert (Regel 10: kein
 *                    Absturz bei fehlendem zweiten Monitor, aber sauber
 *                    geloggt statt still falsch).
 * - "primary"     -> primärer Monitor
 * - alles andere/
 *   nicht gesetzt -> Monitor mit dem kleinsten bounds.y (bei vertikalem
 *                    Stack der oberste) — sinnvoller Default ohne explizite
 *                    Konfiguration.
 *
 * @param {Electron.Screen} screen
 * @param {number|string|undefined} setting
 * @returns {Electron.Display}
 */
function resolveDisplay(screen, setting) {
  const displays = screen.getAllDisplays();
  const primary = screen.getPrimaryDisplay();

  if (typeof setting === "number") {
    const target = displays[setting];
    if (target) return target;
    console.warn(
      `TrinityOS Display: Monitor-Index ${setting} nicht gefunden (nur ${displays.length} Monitor(e) angeschlossen) — falle auf den primären Monitor zurück.`
    );
    return primary;
  }

  if (setting === "primary") {
    return primary;
  }

  return displays.reduce((topmost, d) => (d.bounds.y < topmost.bounds.y ? d : topmost), displays[0]);
}

module.exports = { resolveDisplay };

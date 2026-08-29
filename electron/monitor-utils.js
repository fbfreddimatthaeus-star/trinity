// TRINITY — gemeinsame Monitor-Auswahl fuer trinity-shell.js und
// trinity-display.js. 'upper' (Standard): Monitor mit dem kleinsten
// bounds.y (am weitesten oben bei vertikal gestapelten Monitoren). Bei nur
// einem Monitor faellt das automatisch auf den einzigen/primaeren zurueck.
function resolveDisplay(screen, setting) {
  const displays = screen.getAllDisplays();

  if (typeof setting === 'number') {
    return displays[setting] || screen.getPrimaryDisplay();
  }
  if (setting === 'primary') {
    return screen.getPrimaryDisplay();
  }
  return displays.reduce((top, d) => (d.bounds.y < top.bounds.y ? d : top), displays[0]);
}

module.exports = { resolveDisplay };

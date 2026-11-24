"""Global Capture (Zieldatei 46.2, Produktreife Schritt 5f, PROTOTYP hinter capture.enabled, Standard aus).

Hält einen Gedanken als Zeile im Datenraum des aktiven Kontexts fest (Personal: Vault, Work: eigener Ordner,
ADR 0001). Nichts davon wird ausgeführt oder einem Modell gezeigt: `Capture/` gehört nicht zu den Quellen
des Langzeit-Gedächtnisses (memory_recall.SOURCES). Ist der Datenraum nicht erreichbar, wird nichts zwischen-
gespeichert, die Antwort sagt es (46.2: kein unsicherer lokaler Zwischenspeicher).
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

KINDS = {"note": "Notiz", "task": "Aufgabe"}
MAX_CHARS = 2000
MAX_FACT_CHARS = 300


def clean(text) -> str:
    """Eine Zeile, Leerraum zusammengefasst (eine Notiz bleibt ein Listenpunkt)."""
    return " ".join(str(text or "").split())


def append(base: Path | None, kind: str, text, now: datetime) -> dict:
    """Hängt `- HH:MM [Art] Text` an Capture/JJJJ-MM-TT.md an. {"ok", "target"} oder {"ok": False, "error"}."""
    line = clean(text)
    if not line:
        return {"ok": False, "error": "Leerer Text, nichts gespeichert."}
    if len(line) > MAX_CHARS:
        return {"ok": False, "error": f"Zu lang (höchstens {MAX_CHARS} Zeichen), nichts gespeichert."}
    if kind not in KINDS:
        return {"ok": False, "error": "Unbekannte Art, nichts gespeichert."}
    if base is None or not Path(base).is_dir():
        return {"ok": False, "error": "Datenraum nicht erreichbar, nichts gespeichert."}
    rel = f"Capture/{now:%Y-%m-%d}.md"
    path = Path(base) / rel
    try:
        path.parent.mkdir(exist_ok=True)
        head = "" if path.exists() else f"# Capture {now:%Y-%m-%d}\n\n"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"{head}- {now:%H:%M} [{KINDS[kind]}] {line}\n")
    except OSError as exc:
        return {"ok": False, "error": f"Nicht gespeichert: {exc.strerror or 'Schreibfehler'}."}
    return {"ok": True, "target": rel}

"""„Entdecken“-Kacheln im HUD (Zieldatei Anhang D.8, D.10 Schritt 4b).

Wiederholbar, jede startet eine kurze geführte Demo — nur auf Wunsch (Regel ④, kein ungefragtes Eingreifen). Zeigen
statt erzählen: die Demo hebt die Stelle hervor, der Nutzer löst die Aktion selbst aus. Fehlt eine Voraussetzung, sagt
die Kachel „geht, sobald …“ statt etwas zu versprechen. Texte fest als Daten, du/Sie wie im Setup.
"""
from __future__ import annotations

from backend.services import tour
from backend.services.config import get as cfg_get

TILES: list[dict] = [
    {"id": "kurztour", "title": "Kurztour",
     "du": "Die Tour vom Anfang noch einmal, gut eineinhalb Minuten.",
     "sie": "Die Tour vom Anfang noch einmal, gut eineinhalb Minuten."},
    {"id": "aufgaben", "title": "Hintergrund-Aufgaben",
     "du": "Ich arbeite länger an etwas, während wir weiterreden.", "sie": "Ich arbeite länger an etwas, während wir weiterreden.",
     "steps": [{"highlight": "composer", "wait": "intent:learn", "timeout": 40,
                "du": "Sag zum Beispiel: Lerne in fünf Minuten etwas über Bienen. Danach kannst du einfach weiterfragen.",
                "sie": "Sagen Sie zum Beispiel: Lerne in fünf Minuten etwas über Bienen. Danach können Sie einfach weiterfragen."},
               {"highlight": "activity", "wait": None,
                "du": "Rechts unter Activity siehst du, wie weit ich bin. Stopp oder Pause geht jederzeit.",
                "sie": "Rechts unter Activity sehen Sie, wie weit ich bin. Stopp oder Pause geht jederzeit."}]},
    {"id": "builder", "title": "Builder",
     "du": "Sieh dir an, woraus ich bestehe.", "sie": "Sehen Sie sich an, woraus ich bestehe.",
     "steps": [{"highlight": "builder", "wait": None,
                "du": "Drück Alt+B oder klick oben auf Build. Dort siehst du meine Bausteine und wie sie zusammenhängen.",
                "sie": "Drücken Sie Alt+B oder klicken Sie oben auf Build. Dort sehen Sie meine Bausteine und wie sie "
                       "zusammenhängen."}]},
    {"id": "display", "title": "Zweiter Bildschirm", "requires": "display",
     "missing": "Geht, sobald ein zweiter Bildschirm angeschlossen und das Display eingeschaltet ist.",
     "du": "Ich zeige Karten, Bilder und Notizen auf dem oberen Monitor.",
     "sie": "Ich zeige Karten, Bilder und Notizen auf dem oberen Monitor.",
     "steps": [{"highlight": "composer", "wait": "intent:project", "timeout": 40,
                "du": "Sag: Zeig eine Karte von Wien auf dem Display.",
                "sie": "Sagen Sie: Zeig eine Karte von Wien auf dem Display."}]},
    {"id": "addons", "title": "Add-ons",
     "du": "Verhalten und Skills, die du an- und abschalten kannst.", "sie": "Verhalten und Skills, die Sie an- und abschalten können.",
     "steps": [{"highlight": "addons", "wait": None,
                "du": "Links unter Add-ons stehen Verhalten und Skills. Dein Stil aus der Einrichtung ist schon als "
                      "Verhalten dabei, dort kannst du ihn abschalten.",
                "sie": "Links unter Add-ons stehen Verhalten und Skills. Ihr Stil aus der Einrichtung ist schon als "
                       "Verhalten dabei, dort können Sie ihn abschalten."}]},
    {"id": "recherche", "title": "Recherche", "requires": "web_research",
     "missing": "Geht, sobald die Web-Recherche eingeschaltet ist: Panel Settings → „Web-Recherche“.",
     "du": "Ich suche im Netz und fasse zusammen.", "sie": "Ich suche im Netz und fasse zusammen.",
     "steps": [{"highlight": "composer", "wait": "intent:research", "timeout": 40,
                "du": "Sag: Recherchiere im Web nach den Öffnungszeiten vom Hallenbad. Die Suchfrage geht ohne deine "
                      "Daten hinaus.",
                "sie": "Sagen Sie: Recherchiere im Web nach den Öffnungszeiten vom Hallenbad. Die Suchfrage geht ohne "
                       "Ihre Daten hinaus."}]},
    {"id": "schleuse", "title": "Datenschleuse",
     "du": "Was nach draußen geht und was nicht.", "sie": "Was nach draußen geht und was nicht."},
    {"id": "selbst", "title": "Selbstentwicklung", "teaser": True,
     "du": "Ich kann mich auf deinen Befehl selbst verbessern. Jede Änderung gibst du frei, nichts passiert von allein.",
     "sie": "Ich kann mich auf Ihren Befehl selbst verbessern. Jede Änderung geben Sie frei, nichts passiert von allein."},
]


def _form(settings: dict) -> str:
    behavior = cfg_get(settings, "setup.behavior", {}) or {}
    return "sie" if isinstance(behavior, dict) and behavior.get("address") == "sie" else "du"


def _available(tile: dict, settings: dict) -> bool:
    need = tile.get("requires")
    if need == "display":
        return bool(cfg_get(settings, "display.enabled", False))
    if need == "web_research":
        return bool(cfg_get(settings, "web_research.enabled", True))
    return True


def gate_text(settings: dict, form: str) -> str:
    """Die Station „Datenschleuse“: was gerade wirklich hinausdarf — aus den echten Einstellungen, nicht erzählt."""
    opt_in = cfg_get(settings, "specialists.enabled", False) and cfg_get(settings, "specialists.roles.fast.enabled", False)
    local = str(cfg_get(settings, "setup.operating_mode", "local") or "local") == "local"
    if local or not opt_in or not cfg_get(settings, "data_gate.enabled", True):
        return ("Gerade geht nichts nach draußen: alles beantwortet das lokale Modell auf diesem PC. "
                + ("Das änderst du" if form == "du" else "Das ändern Sie") + " in der Einrichtung beim Betriebsmodell.")
    return ("Nach draußen dürfen nur Wissens-, Rechen- und Code-Fragen ohne Persönliches, und nur zu den Anbietern, die "
            "im Panel Models freigegeben sind. Gedächtnis, Namen und Schlüssel bleiben hier; Namen ersetzt die Schleuse "
            "durch Platzhalter, bevor etwas hinausgeht.")


def tiles(settings: dict) -> list[dict]:
    form = _form(settings)
    return [{"id": t["id"], "title": t["title"], "text": t[form], "available": _available(t, settings),
             "missing": "" if _available(t, settings) else t.get("missing", ""), "demo": not t.get("teaser", False)}
            for t in TILES]


def demo_steps(tile_id: str, settings: dict) -> list[dict] | None:
    """Schritte einer Kachel im Format von tour.steps(); None = unbekannt, nicht verfügbar oder nur ein Teaser."""
    tile = next((t for t in TILES if t["id"] == tile_id), None)
    if tile is None or tile.get("teaser") or not _available(tile, settings):
        return None
    form = _form(settings)
    if tile_id == "schleuse":
        raw = [{"highlight": "models", "wait": None, "du": gate_text(settings, "du"), "sie": gate_text(settings, "sie")}]
    else:
        raw = tile.get("steps") or []
    return [{"id": f"{tile_id}-{i}", "text": s[form], "highlight": s["highlight"], "wait": s["wait"],
             "timeout": s.get("timeout", 0), "seconds": round(len(s[form]) / tour.CHARS_PER_SECOND + 1.5, 1)}
            for i, s in enumerate(raw)]

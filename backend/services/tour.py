"""Kurztour nach dem Setup (Zieldatei Anhang D.8, D.10 Schritt 4a, Ablauf vom Nutzer am 2026-11-09 freigegeben).

Etwa 100 Sekunden, gesprochen und immer mit Untertitel, „Überspringen“ ist immer sichtbar. Die Texte sind feste Daten
(das 7B erfindet bei Selbstfragen) und folgen der Anrede aus dem Setup (du/Sie). Zeigen statt erzählen: das HUD hebt
die Stelle hervor, der Nutzer löst die Aktion selbst aus. Nur, was hier funktioniert: ohne Mikrofon wird getippt, ohne
Windows-Steuerung entfällt die Aufgabe. Das Modell antwortet nur auf die Züge des Nutzers, wie sonst auch.
"""
from __future__ import annotations

STEPS: list[dict] = [
    {"id": "hallo", "highlight": "core", "wait": None,
     "du": "Kurze Tour, gut eineinhalb Minuten. Das hier in der Mitte bin ich: Die Linien zeigen, ob ich zuhöre, "
           "nachdenke oder spreche. Mit „Überspringen“ beendest du die Tour jederzeit.",
     "sie": "Eine kurze Tour, gut eineinhalb Minuten. Das hier in der Mitte bin ich: Die Linien zeigen, ob ich zuhöre, "
            "nachdenke oder spreche. Mit „Überspringen“ beenden Sie die Tour jederzeit."},
    {"id": "sprechen", "highlight": "composer", "wait": "turn", "timeout": 40,
     "du": "Jetzt du. Sag einfach etwas, zum Beispiel: Wie spät ist es? Tippen unten geht genauso.",
     "sie": "Jetzt Sie. Sagen Sie einfach etwas, zum Beispiel: Wie spät ist es? Tippen unten geht genauso.",
     "du_ohne_mikrofon": "Jetzt du. Tipp unten etwas ein, zum Beispiel: Wie spät ist es? Sprechen geht, sobald ein "
                         "Mikrofon angeschlossen ist.",
     "sie_ohne_mikrofon": "Jetzt Sie. Tippen Sie unten etwas ein, zum Beispiel: Wie spät ist es? Sprechen geht, sobald "
                          "ein Mikrofon angeschlossen ist."},
    {"id": "aufgabe", "highlight": "composer", "wait": "intent:windows", "timeout": 40, "requires": "windows",
     "du": "Jetzt etwas Echtes: Sag „Öffne den Rechner“. Ich mache das auf diesem PC, nichts geht nach draußen.",
     "sie": "Jetzt etwas Echtes: Sagen Sie „Öffne den Rechner“. Ich mache das auf diesem PC, nichts geht nach draußen."},
    {"id": "unterbrechen", "highlight": "mic", "wait": None,
     "du": "Wenn ich zu lange rede: einfach reinsprechen, dann höre ich sofort auf.",
     "sie": "Wenn ich zu lange rede: einfach hineinsprechen, dann höre ich sofort auf."},
    {"id": "entdecken", "highlight": "discover", "wait": None,
     "du": "Mehr zeige ich dir unter „Entdecken“ links, immer nur, wenn du willst. Das war's. Sag mir einfach, was du "
           "brauchst.",
     "sie": "Mehr zeige ich Ihnen unter „Entdecken“ links, immer nur, wenn Sie wollen. Das war's. Sagen Sie mir einfach, "
            "was Sie brauchen."},
]
CHARS_PER_SECOND = 14          # grob die Sprechgeschwindigkeit; so lange bleibt ein Schritt ohne Warten stehen


def steps(address: str = "du", microphone: bool = True, windows: bool = True) -> list[dict]:
    """Die Schritte dieser Installation: Anrede du/Sie, ohne Mikrofon getippt, ohne Windows-Steuerung ohne Aufgabe."""
    form = "sie" if address == "sie" else "du"
    result = []
    for step in STEPS:
        if step.get("requires") == "windows" and not windows:
            continue
        text = step.get(f"{form}_ohne_mikrofon") if not microphone and f"{form}_ohne_mikrofon" in step else step[form]
        result.append({"id": step["id"], "text": text, "highlight": step["highlight"], "wait": step["wait"],
                       "timeout": step.get("timeout", 0), "seconds": round(len(text) / CHARS_PER_SECOND + 1.5, 1)})
    return result


def matches(wait: str | None, intent: str) -> bool:
    """Erfüllt ein Zug des Nutzers mit diesem Intent die Wartebedingung des Schritts?"""
    if wait == "turn":
        return True
    if wait and wait.startswith("intent:"):
        return intent == wait.split(":", 1)[1]
    return False

"""
_selfdev_canary.py — dedizierte, harmlose Wegwerf-Datei für den
Kanarienvogel-Testmodus der Selbstentwicklungs-Pipeline (Zieldatei Block 5,
Nutzer-Entscheidung: automatische Genehmigung NUR für diese eine Datei,
siehe self_dev.canary_mode + self_dev.canary_target_file in
settings.example.json und SelfDevOrchestrator._run_pipeline()).

Wird von KEINEM anderen Modul importiert — eine Änderung hier hat keinerlei
Auswirkung auf das laufende System. Existiert einzig, damit sich der
komplette Zyklus (Vorschlag -> Code-Generierung -> Test -> automatische
Genehmigung -> Deploy -> Neustart) end-to-end und wiederholt beweisen
lässt, ohne dass echte Vorschläge riskiert werden müssen.
"""
from __future__ import annotations


def canary_greeting() -> str:
    """Gibt einen harmlosen Test-Text zurück. Der Rückgabewert wird von
    echten Kanarienvogel-Zyklen absichtlich leicht verändert, um jeden Zyklus eindeutig
    backend/tests/test_selfdev_canary.py), um jeden Zyklus eindeutig
    nachweisbar zu machen."""
    return "canary v2"

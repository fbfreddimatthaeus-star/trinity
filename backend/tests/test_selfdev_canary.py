"""
Test für die Kanarienvogel-Wegwerf-Datei (siehe backend/services/
_selfdev_canary.py). Bewusst LOCKER formuliert (nur "ist ein nicht-leerer,
mit 'canary' beginnender String"), NICHT auf einen exakten Text geprüft —
Selbstentwicklungs-Zyklen dürfen `canary_greeting()`'s Rückgabewert
verändern (das ist der ganze Sinn des Kanarienvogel-Tests), aber niemals
diese Testdatei selbst (SELF_DEV_PROTECTED_PATHS/backend/tests/-Ausschluss
in self_optimize.validate_target_files() verbietet das strukturell). Eine
zu strenge Prüfung hier würde jeden erfolgreichen Kanarienvogel-Zyklus
künstlich als 'Test fehlgeschlagen' zählen.
"""
from backend.services._selfdev_canary import canary_greeting


def test_canary_greeting_returns_nonempty_string_starting_with_canary():
    result = canary_greeting()
    assert isinstance(result, str)
    assert result.strip()
    assert result.lower().startswith("canary")

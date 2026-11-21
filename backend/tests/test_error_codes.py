"""Fehlercodes mit Lösungshinweis (Zieldatei 27.7, Produktreife Schritt 7).

Statischer Abgleich: jede Störungsmeldung im Backend hat einen Code, kein Code ist verwaist, jeder Code ist
einmalig und docs/product/fehlercodes.md nennt genau die Codes aus der Tabelle.
"""
from __future__ import annotations

import re
from pathlib import Path

from backend.services import error_codes

ROOT = Path(__file__).resolve().parents[2]
NOTICE_CALL = re.compile(r'\bnotice\(\s*f?"([a-z_{}]+)"')
# Bestätigungen und Hinweise ohne Störung bekommen bewusst keinen Code
NO_CODE = {"ollama_back", "microphone_back", "calibrated", "calibrating", "wake_hint", "update_installed", "update_available"}


def _notice_codes() -> set[str]:
    found = set()
    for path in (ROOT / "backend").rglob("*.py"):
        if "tests" in path.parts:
            continue
        for code in NOTICE_CALL.findall(path.read_text(encoding="utf-8")):
            found.add("voice_missing" if code.startswith("voice_missing_") else code)
    return found


def test_every_fault_notice_has_a_code_and_no_code_is_dead():
    found = _notice_codes()
    assert "ollama_down" in found and "voice_missing" in found  # der Scan findet die Aufrufe
    assert found - NO_CODE - set(error_codes.CODES) == set()
    assert set(error_codes.CODES) - found == set()
    assert NO_CODE <= found  # sonst steht hier ein veralteter Eintrag


def test_codes_are_unique_well_formed_and_have_a_hint():
    numbers = [number for number, _ in error_codes.CODES.values()]
    assert len(numbers) == len(set(numbers))
    for number, fix in error_codes.CODES.values():
        assert re.fullmatch(r"T-[1-6]\d\d", number) and len(fix) > 20


def test_the_docs_list_exactly_the_codes_from_the_table():
    doc = (ROOT / "docs" / "product" / "fehlercodes.md").read_text(encoding="utf-8")
    listed = re.findall(r"^\| (T-\d{3}) \|", doc, flags=re.M)
    assert sorted(listed) == sorted(number for number, _ in error_codes.CODES.values())


def test_lookup_maps_each_language_of_a_missing_voice_and_ignores_the_rest():
    assert error_codes.lookup("voice_missing_de") == error_codes.lookup("voice_missing_en") == error_codes.CODES["voice_missing"]
    assert error_codes.lookup("ollama_back") is None and error_codes.lookup("payment-abc123") is None

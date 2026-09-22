"""Tests für MemoryGuard (Beta-Vorbereitung 1.6): RAM-Schwellen vor dem Laden
eines Ollama-Modells. psutil wird gemockt — echte RAM-Werte der Testmaschine
dürfen das Ergebnis nie beeinflussen."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from backend.services import memory_guard as mg

GB = 1024 ** 3


def make_guard(**overrides):
    settings = {"memory_guard": {"enabled": True, **overrides}}
    return mg.MemoryGuard(settings)


def with_available(guard, gigabytes):
    guard.available_gb = lambda: gigabytes
    return guard


def test_disabled_by_default_in_code():
    """Wie llm.streaming_enabled: ohne Eintrag in settings.json ändert sich
    nichts (bestehende Aufrufer/Tests mit Minimal-Settings)."""
    guard = mg.MemoryGuard({})
    assert guard.enabled is False
    assert guard.status() == (mg.OK, None)


def test_default_thresholds_are_4_and_2_gb():
    guard = make_guard()
    assert guard.warn_free_gb == 4.0
    assert guard.abort_free_gb == 2.0


@pytest.mark.parametrize(
    "available, expected",
    [
        (16.0, mg.OK),
        (4.0, mg.OK),       # genau an der Grenze: noch ok
        (3.99, mg.LOW),
        (2.0, mg.LOW),      # genau an der Abbruchgrenze: noch nur "knapp"
        (1.99, mg.CRITICAL),
        (0.3, mg.CRITICAL),
    ],
)
def test_status_thresholds(available, expected):
    status, value = with_available(make_guard(), available).status()
    assert status == expected
    assert value == available


def test_thresholds_are_configurable():
    guard = with_available(make_guard(warn_free_gb=8, abort_free_gb=6), 7.0)
    assert guard.status()[0] == mg.LOW
    assert with_available(make_guard(warn_free_gb=8, abort_free_gb=6), 5.0).status()[0] == mg.CRITICAL


def test_garbage_config_falls_back_to_defaults():
    guard = make_guard(warn_free_gb="viel", abort_free_gb=None)
    assert (guard.warn_free_gb, guard.abort_free_gb) == (4.0, 2.0)


def test_available_gb_uses_psutil_available_not_free():
    fake = MagicMock()
    fake.available = 6 * GB
    fake.free = 1 * GB
    with patch("psutil.virtual_memory", return_value=fake):
        assert make_guard().available_gb() == pytest.approx(6.0)


def test_psutil_failure_never_blocks():
    """Regel 4/10: kann der RAM nicht ermittelt werden, wird nichts verhindert."""
    with patch("psutil.virtual_memory", side_effect=OSError("kaputt")):
        guard = make_guard()
        assert guard.available_gb() is None
        assert guard.status() == (mg.OK, None)

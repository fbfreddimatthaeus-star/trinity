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


# ---- 2026-09-26 (STATUS.md B2): Schwellen nach Modellgröße ----
@pytest.mark.parametrize("model_gb, warn, abort", [
    (None, 4.0, 2.0),          # Größe unbekannt: wie bisher
    (9.0, 4.0, 2.0),           # 14B-Modell: unverändert
    (20.0, 4.0, 2.0),          # größer: nie strenger als eingestellt
    (4.5, 2.0, 1.0),           # halb so groß: halbe Schwellen
    (0.4, 1.0, 0.5),           # 0,5B-Reflexmodell: Mindestwerte
])
def test_thresholds_scale_with_the_model_size(model_gb, warn, abort):
    assert make_guard().thresholds(model_gb) == pytest.approx((warn, abort))


def test_a_small_model_still_loads_where_a_14b_would_be_blocked():
    guard = with_available(make_guard(), 1.5)
    assert guard.status(9.0)[0] == mg.CRITICAL
    assert guard.status(0.4)[0] == mg.OK


def test_scaling_can_be_switched_off():
    guard = with_available(make_guard(scale_by_model_size=False), 1.5)
    assert guard.thresholds(0.4) == (4.0, 2.0)
    assert guard.status(0.4)[0] == mg.CRITICAL

"""Tests für backend/dashboard/mdns.py — kein echtes Netzwerk in Unit-Tests,
der reale mDNS-Broadcast wird separat live gegen die echte Maschine geprüft
(siehe STATUS.md Phase 10)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from backend.dashboard import mdns


def test_local_ip_returns_none_on_socket_error():
    with patch("socket.socket", side_effect=OSError("kein Netzwerk")):
        assert mdns._local_ip() is None


def test_local_ip_returns_a_real_looking_address():
    ip = mdns._local_ip()
    # Auf einer echten Maschine mit Netzwerkadapter (auch ohne Internet)
    # liefert das Standard-Trick-Verfahren fast immer eine Adresse zurück.
    assert ip is None or ip.count(".") == 3


def test_register_returns_none_when_ip_cannot_be_determined():
    with patch.object(mdns, "_local_ip", return_value=None):
        assert mdns.register(8080) is None


def test_register_returns_none_on_zeroconf_failure_never_raises():
    with patch.object(mdns, "_local_ip", return_value="192.168.1.50"):
        with patch("zeroconf.Zeroconf", side_effect=RuntimeError("kein Socket erlaubt")):
            assert mdns.register(8080) is None  # Regel 4/10


def test_register_builds_expected_service_info():
    fake_zc_instance = MagicMock()
    with patch.object(mdns, "_local_ip", return_value="192.168.1.50"):
        with patch("zeroconf.Zeroconf", return_value=fake_zc_instance) as mock_zc_cls:
            with patch("zeroconf.ServiceInfo") as mock_info_cls:
                result = mdns.register(8080)

    mock_info_cls.assert_called_once_with(
        "_http._tcp.local.",
        "Trinity._http._tcp.local.",
        port=8080,
        server="trinity.local.",
        parsed_addresses=["192.168.1.50"],
    )
    fake_zc_instance.register_service.assert_called_once()
    assert result is fake_zc_instance


def test_unregister_none_is_noop():
    mdns.unregister(None)  # darf nicht crashen


def test_unregister_calls_close():
    zc = MagicMock()
    mdns.unregister(zc)
    zc.close.assert_called_once()


def test_unregister_survives_close_failure():
    zc = MagicMock()
    zc.close.side_effect = RuntimeError("schon zu")
    mdns.unregister(zc)  # Regel 4: darf nicht crashen

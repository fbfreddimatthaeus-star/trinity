"""Tests für backend/dashboard/auth.py (Zieldatei Block 10.4, GATE).

WebAuthn-Registrierung/-Login werden hier NICHT mit einer echten
Browser-Signatur getestet (das würde einen echten Authenticator brauchen)
— dafür gibt es den Playwright-Virtual-Authenticator-Test gegen den
laufenden Server (siehe STATUS.md Phase 10, dort auch live gegen eine
echte simulierte Passkey ausgeführt). Hier: PIN komplett echt (Hashing,
Lockout, Sessions), WebAuthn nur bis zur Grenze zur echten Kryptografie
(Optionen-Erzeugung, Ablehnung kaputter/gefälschter Antworten)."""
from __future__ import annotations

import pytest

from backend.dashboard import auth


@pytest.fixture(autouse=True)
def _clean_auth_state(tmp_path, monkeypatch):
    # save_settings() schreibt normalerweise nach config/settings.json —
    # in Tests immer in ein Wegwerf-Verzeichnis umleiten (Regel: nie die
    # echte lokale Config eines Nutzers aus einem Testlauf heraus verändern).
    from backend.services import config as config_service

    monkeypatch.setattr(config_service, "SETTINGS_PATH", tmp_path / "settings.json")
    auth.reset_state_for_tests()
    yield
    auth.reset_state_for_tests()


def _settings(**auth_overrides) -> dict:
    return {"dashboard": {"auth": {"enabled": True, **auth_overrides}}}


# ----------------------------------------------------------------------
# is_enabled / is_configured / available_methods
# ----------------------------------------------------------------------
def test_is_enabled_defaults_false_without_dashboard_key():
    assert auth.is_enabled({}) is False


def test_is_configured_false_with_nothing_set_up():
    assert auth.is_configured(_settings()) is False


def test_is_configured_true_with_pin():
    assert auth.is_configured(_settings(pin_hash="x", pin_salt="y")) is True


def test_available_methods_reflects_what_is_set_up():
    assert auth.available_methods(_settings()) == []
    assert auth.available_methods(_settings(pin_hash="x", pin_salt="y")) == ["pin"]
    assert auth.available_methods(_settings(webauthn_credentials=[{"credential_id": "a"}])) == ["webauthn"]


# ----------------------------------------------------------------------
# PIN
# ----------------------------------------------------------------------
def test_set_pin_rejects_non_6_digit():
    settings = _settings()
    ok, msg = auth.set_pin(settings, "123")
    assert ok is False
    assert "6" in msg
    ok, msg = auth.set_pin(settings, "abcdef")
    assert ok is False


def test_set_pin_then_verify_round_trip():
    settings = _settings()
    ok, _ = auth.set_pin(settings, "123456")
    assert ok is True
    assert settings["dashboard"]["auth"]["pin_hash"]  # persistiert im übergebenen dict

    ok, msg = auth.verify_pin(settings, "123456")
    assert ok is True
    assert msg == "OK"


def test_verify_pin_wrong_value_fails():
    settings = _settings()
    auth.set_pin(settings, "123456")
    ok, msg = auth.verify_pin(settings, "000000")
    assert ok is False
    assert "Falsch" in msg


def test_verify_pin_without_setup_fails_cleanly():
    ok, msg = auth.verify_pin(_settings(), "123456")
    assert ok is False
    assert "eingerichtet" in msg


def test_pin_hash_is_salted_and_not_plaintext():
    settings = _settings()
    auth.set_pin(settings, "123456")
    stored = settings["dashboard"]["auth"]
    assert stored["pin_hash"] != "123456"
    assert len(bytes.fromhex(stored["pin_salt"])) == 16


def test_pin_lockout_after_max_attempts():
    settings = _settings()
    auth.set_pin(settings, "123456")
    for _ in range(auth.MAX_PIN_ATTEMPTS):
        ok, _ = auth.verify_pin(settings, "000000")
        assert ok is False

    ok, msg = auth.verify_pin(settings, "123456")  # selbst der RICHTIGE PIN wird jetzt blockiert
    assert ok is False
    assert "Fehlversuche" in msg


def test_pin_success_resets_attempt_counter():
    settings = _settings()
    auth.set_pin(settings, "123456")
    for _ in range(auth.MAX_PIN_ATTEMPTS - 1):
        auth.verify_pin(settings, "000000")
    ok, _ = auth.verify_pin(settings, "123456")
    assert ok is True  # noch nicht gesperrt gewesen

    ok, _ = auth.verify_pin(settings, "000000")
    assert ok is False  # Zähler wurde durch den Erfolg zurückgesetzt, kein Lockout hier


# ----------------------------------------------------------------------
# Sessions
# ----------------------------------------------------------------------
def test_create_session_is_valid_immediately():
    token = auth.create_session()
    assert auth.is_valid_session(token) is True


def test_invalid_or_missing_session_rejected():
    assert auth.is_valid_session(None) is False
    assert auth.is_valid_session("does-not-exist") is False


def test_invalidate_session_logs_out():
    """Real beobachtet (2026-09-20): ohne Logout blieb eine Session bis zu
    12h gültig, ein Nutzer kam nie wieder zum Sperrbildschirm zurück."""
    token = auth.create_session()
    assert auth.is_valid_session(token) is True

    auth.invalidate_session(token)

    assert auth.is_valid_session(token) is False


def test_invalidate_session_unknown_or_none_token_is_noop():
    auth.invalidate_session(None)  # darf nicht crashen (Regel 4)
    auth.invalidate_session("does-not-exist")


def test_expired_session_is_rejected(monkeypatch):
    token = auth.create_session()
    monkeypatch.setattr(auth.time, "time", lambda: 999_999_999_999.0)  # weit in der Zukunft
    assert auth.is_valid_session(token) is False


# ----------------------------------------------------------------------
# can_modify_auth_setup — verhindert, dass irgendwer im LAN sich einfach
# eine neue PIN setzt, sobald schon etwas eingerichtet ist
# ----------------------------------------------------------------------
def test_can_modify_when_nothing_configured_yet():
    assert auth.can_modify_auth_setup(_settings(), None, from_this_pc=True) is True
    # Security-Review 2026-11-11: die allererste Einrichtung nur von diesem PC
    assert auth.can_modify_auth_setup(_settings(), None) is False


def test_cannot_modify_once_configured_without_session():
    settings = _settings()
    auth.set_pin(settings, "123456")
    assert auth.can_modify_auth_setup(settings, None) is False
    assert auth.can_modify_auth_setup(settings, "garbage") is False


def test_can_modify_once_configured_with_valid_session():
    settings = _settings()
    auth.set_pin(settings, "123456")
    token = auth.create_session()
    assert auth.can_modify_auth_setup(settings, token) is True


# ----------------------------------------------------------------------
# WebAuthn — Optionen-Erzeugung + Ablehnung ungültiger Antworten (echte
# Signaturprüfung siehe Playwright-Live-Test, STATUS.md Phase 10)
# ----------------------------------------------------------------------
def test_build_registration_options_produces_valid_json_with_challenge():
    import json

    settings = _settings()
    raw = auth.build_registration_options(settings)
    data = json.loads(raw)
    assert data["rp"]["id"] == "localhost"
    assert "challenge" in data
    assert auth._pending_registration_challenge is not None


def test_build_registration_options_forces_platform_authenticator():
    """Real beobachtet (2026-09-20, echtes Android-Handy): ohne explizites
    authenticatorAttachment=platform bot Chrome für Android einen Passkey-
    Dialog an, der nie den Fingerabdrucksensor ansprach (Nutzer kam nicht
    zum Fingerabdruck) — ein anderer Chromium-Browser kam weiter. platform
    erzwingt den eingebauten Sensor statt eines Cross-Device/QR-Flows."""
    import json

    raw = auth.build_registration_options(_settings())
    data = json.loads(raw)
    assert data["authenticatorSelection"]["authenticatorAttachment"] == "platform"


def test_verify_registration_without_prior_options_call_fails():
    ok, msg = auth.verify_registration(_settings(), {"id": "x"}, 8080)
    assert ok is False
    assert "Challenge" in msg


def test_verify_registration_rejects_garbage_credential():
    settings = _settings()
    auth.build_registration_options(settings)
    ok, msg = auth.verify_registration(settings, {"id": "not-a-real-credential"}, 8080)
    assert ok is False


def test_build_authentication_options_without_credentials_still_works():
    import json

    raw = auth.build_authentication_options(_settings())
    data = json.loads(raw)
    assert "challenge" in data
    assert data.get("allowCredentials") in (None, [])


def test_verify_authentication_unknown_credential_id_rejected():
    settings = _settings(webauthn_credentials=[{"credential_id": "AAAA", "public_key": "BBBB", "sign_count": 0}])
    auth.build_authentication_options(settings)
    ok, msg = auth.verify_authentication(settings, {"id": "does-not-match-anything"}, 8080)
    assert ok is False
    assert "Unbekanntes" in msg


def test_verify_authentication_without_prior_options_call_fails():
    ok, msg = auth.verify_authentication(_settings(), {"id": "x"}, 8080)
    assert ok is False
    assert "Challenge" in msg


# ----------------------------------------------------------------------
# Block B2 — Tailscale-HTTPS: `dashboard.https_enabled` + `tailscale_url`
# schalten die WebAuthn-rp_id/erwarteten Origins auf den echten Tailscale-
# Hostnamen um (Moduldoc: das IST ein echter secure context, anders als die
# LAN-IP), OHNE Tailscale bleibt alles beim alten "localhost"-Verhalten.
# ----------------------------------------------------------------------
def test_rp_id_defaults_to_localhost_without_tailscale():
    assert auth._rp_id({"dashboard": {}}) == "localhost"


def test_rp_id_ignores_tailscale_url_when_https_disabled():
    settings = {"dashboard": {"https_enabled": False, "tailscale_url": "https://mein-pc.ts.net"}}
    assert auth._rp_id(settings) == "localhost"


def test_rp_id_uses_tailscale_hostname_when_https_enabled():
    settings = {"dashboard": {"https_enabled": True, "tailscale_url": "https://mein-pc.tailnet-name.ts.net"}}
    assert auth._rp_id(settings) == "mein-pc.tailnet-name.ts.net"


def test_expected_origins_adds_https_tailscale_origin_without_port():
    settings = {"dashboard": {"https_enabled": True, "tailscale_url": "https://mein-pc.tailnet-name.ts.net"}}
    origins = auth._expected_origins(settings, 8090)
    assert "https://mein-pc.tailnet-name.ts.net" in origins
    assert "http://localhost:8090" in origins  # bestehendes Verhalten bleibt zusätzlich bestehen


def test_expected_origins_unchanged_without_tailscale():
    origins = auth._expected_origins({"dashboard": {}}, 8090)
    assert set(origins) == {"http://localhost:8090", "http://127.0.0.1:8090"}

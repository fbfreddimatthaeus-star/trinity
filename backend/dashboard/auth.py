"""
Dashboard-Authentifizierung — Zieldatei Block 10.4 (GATE).

Erst implementiert, nachdem 10.1-10.3 live stabil liefen (siehe STATUS.md
Phase 10) — genau wie die Zieldatei es verlangt ("nur implementieren wenn
10.1-10.3 stabil laufen").

Schützt sicherheitsrelevante Endpunkte (POST /api/chat, künftige
Self-Optimize-Freigaben) NUR wenn dashboard.auth.enabled=true ist
(Regel 9 — Default false, ändert nichts am bisherigen Verhalten von
10.1-10.3 und an allen bestehenden Tests).

Zwei Faktoren, wie von der Zieldatei gefordert:
- WebAuthn (Fingerabdruck/Face ID) über die echte Browser-API
  (navigator.credentials), Server-seitig über die `webauthn`-Bibliothek
  verifiziert (echte Signaturprüfung, kein Eigenbau-Krypto).
- PIN-Fallback (6 Ziffern, PBKDF2-HMAC-SHA256-gehasht in settings.json,
  200.000 Iterationen) für den Fall, dass WebAuthn nicht verfügbar ist.

WICHTIGE ECHTE EINSCHRÄNKUNG (live verifiziert, siehe STATUS.md Phase 10):
WebAuthn verlangt einen "secure context" — HTTPS oder den WÖRTLICHEN
Origin "localhost"/"127.0.0.1". http://trinity.local:PORT und
http://<LAN-IP>:PORT (also genau der Handy-/LAN-Zugriff, den Zieldatei
10.3 verlangt) sind KEIN secure context — dort liefert der Browser
`navigator.credentials` gar nicht erst aus (`window.PublicKeyCredential`
ist dann undefined). WebAuthn funktioniert deshalb nur, wenn das
Dashboard auf DEMSELBEN PC über http://localhost:PORT geöffnet wird. Für
den Handy-/LAN-Fall bleibt der PIN-Fallback der einzige tatsächlich
funktionierende Weg — das ist keine Lücke in dieser Implementierung,
sondern eine Browser-Sicherheitsregel, die kein Server umgehen kann. Das
Frontend zeigt den Fingerabdruck-Button deshalb nur an, wenn
`window.PublicKeyCredential` existiert, und bietet sonst direkt PIN an.

Sessions sind bewusst NUR In-Memory (überleben keinen Backend-Neustart) —
einfacher/sicherer als eine weitere Geheimnis-Klasse in settings.json, und
die Zieldatei verlangt nirgends "Login übersteht Neustart".
"""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import time
from datetime import datetime, timezone
from typing import Any

from backend.services import config as config_service

logger = logging.getLogger("trinity.dashboard.auth")

RP_NAME = "Trinity"
PIN_ITERATIONS = 200_000
SESSION_TTL_SECONDS = 12 * 60 * 60  # 12h — ein Dashboard-Tag, kein Dauer-Login
MAX_PIN_ATTEMPTS = 5
PIN_LOCKOUT_SECONDS = 60

# In-Memory-Zustand (bewusst nicht in settings.json, siehe Moduldoc):
_sessions: dict[str, float] = {}  # token -> expires_at (epoch)
_pin_attempts: list[float] = []  # Zeitpunkte fehlgeschlagener Versuche
_pending_registration_challenge: bytes | None = None
_pending_authentication_challenge: bytes | None = None


def reset_state_for_tests() -> None:
    """Nur für Tests: _sessions/_pin_attempts/Challenges sind Modul-
    globaler Zustand, der sonst zwischen Testfällen durchsickern würde."""
    _sessions.clear()
    _pin_attempts.clear()
    global _pending_registration_challenge, _pending_authentication_challenge
    _pending_registration_challenge = None
    _pending_authentication_challenge = None


def _auth_settings(settings: dict[str, Any]) -> dict[str, Any]:
    return config_service.get(settings, "dashboard.auth", {}) or {}


def _save_auth_settings(settings: dict[str, Any], auth: dict[str, Any]) -> None:
    settings.setdefault("dashboard", {})["auth"] = auth
    config_service.save_settings(settings)


def is_enabled(settings: dict[str, Any]) -> bool:
    return bool(_auth_settings(settings).get("enabled", False))


def is_configured(settings: dict[str, Any]) -> bool:
    """True sobald mindestens ein Faktor eingerichtet ist — steuert im
    Frontend, ob "Einrichten" oder "Entsperren" gezeigt wird."""
    auth = _auth_settings(settings)
    return bool(auth.get("pin_hash")) or bool(auth.get("webauthn_credentials"))


def available_methods(settings: dict[str, Any]) -> list[str]:
    auth = _auth_settings(settings)
    methods = []
    if auth.get("webauthn_credentials"):
        methods.append("webauthn")
    if auth.get("pin_hash"):
        methods.append("pin")
    return methods


def can_modify_auth_setup(settings: dict[str, Any], session_token: str | None, from_this_pc: bool = False) -> bool:
    """Einrichten/Ändern von PIN oder WebAuthn-Gerät ist nur erlaubt, wenn
    noch NICHTS eingerichtet ist (allererster Besuch) ODER der Aufrufer
    bereits eine gültige Session hat — sonst könnte irgendwer im selben
    LAN sich einfach selbst eine neue PIN setzen und den Zugang
    übernehmen.

    Security-Review 2026-11-11 (auf Nutzer-Anweisung): den allerersten Zugang richtet nur dieser PC ein
    (`from_this_pc`, Verbindung von 127.0.0.1/::1). Seit die Anmeldung auch Selbstentwicklungs-Vorschläge freigibt,
    hätte sonst wer zuerst im WLAN war, die PIN gesetzt und Code genehmigt."""
    if not is_configured(settings):
        return bool(from_this_pc)
    return is_valid_session(session_token)


# ----------------------------------------------------------------------
# Sessions
# ----------------------------------------------------------------------
def create_session() -> str:
    token = secrets.token_urlsafe(32)
    _sessions[token] = time.time() + SESSION_TTL_SECONDS
    return token


def invalidate_session(token: str | None) -> None:
    """Explizites Abmelden (`POST /api/auth/logout`). Real beobachtet
    (2026-09-20): ohne diese Funktion blieb eine einmal erteilte Session bis
    zu 12h gültig (SESSION_TTL_SECONDS) — ein Nutzer, der PIN/Fingerabdruck
    erneut testen wollte, kam nie wieder zum Sperrbildschirm zurück. Regel 4:
    ein unbekannter/fehlender Token ist kein Fehler, einfach No-Op."""
    _sessions.pop(token, None)


def is_valid_session(token: str | None) -> bool:
    if not token:
        return False
    expires_at = _sessions.get(token)
    if expires_at is None:
        return False
    if time.time() > expires_at:
        del _sessions[token]
        return False
    return True


# ----------------------------------------------------------------------
# PIN
# ----------------------------------------------------------------------
def _hash_pin(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, PIN_ITERATIONS).hex()


def set_pin(settings: dict[str, Any], pin: str) -> tuple[bool, str]:
    if not (pin.isdigit() and len(pin) == 6):
        return False, "PIN muss genau 6 Ziffern haben"
    salt = os.urandom(16)
    auth = _auth_settings(settings)
    auth["pin_salt"] = salt.hex()
    auth["pin_hash"] = _hash_pin(pin, salt)
    _save_auth_settings(settings, auth)
    return True, "PIN gesetzt"


def _pin_locked_out() -> tuple[bool, float]:
    now = time.time()
    while _pin_attempts and now - _pin_attempts[0] >= PIN_LOCKOUT_SECONDS:
        _pin_attempts.pop(0)
    if len(_pin_attempts) >= MAX_PIN_ATTEMPTS:
        return True, PIN_LOCKOUT_SECONDS - (now - _pin_attempts[0])
    return False, 0.0


def verify_pin(settings: dict[str, Any], pin: str) -> tuple[bool, str]:
    locked, retry_after = _pin_locked_out()
    if locked:
        return False, f"Zu viele Fehlversuche — {max(int(retry_after), 1)}s warten"

    auth = _auth_settings(settings)
    stored_hash = auth.get("pin_hash")
    stored_salt = auth.get("pin_salt")
    if not stored_hash or not stored_salt:
        return False, "Kein PIN eingerichtet"

    computed = _hash_pin(pin, bytes.fromhex(stored_salt))
    if hmac.compare_digest(computed, stored_hash):
        _pin_attempts.clear()
        return True, "OK"

    _pin_attempts.append(time.time())
    return False, "Falscher PIN"


# ----------------------------------------------------------------------
# WebAuthn — siehe Moduldoc für die secure-context-Einschränkung
# ----------------------------------------------------------------------
def _tailscale_hostname(settings: dict[str, Any]) -> str | None:
    """Block B2: läuft das Dashboard über Tailscale Serve/Funnel (siehe
    infos/TAILSCALE_SETUP.md), ist `dashboard.tailscale_url` die echte
    HTTPS-Adresse (z.B. "https://mein-pc.tailnet-name.ts.net") — DAS ist
    dann ein echter "secure context" (Tailscale terminiert TLS selbst, siehe
    Moduldoc-Einschränkung oben), WebAuthn funktioniert darüber also auch
    vom Handy aus, nicht nur über localhost. `None` wenn nicht konfiguriert
    (Regel 9/10: Standardverhalten unverändert ohne Tailscale)."""
    if not config_service.get(settings, "dashboard.https_enabled", False):
        return None
    tailscale_url = config_service.get(settings, "dashboard.tailscale_url", "")
    if not tailscale_url:
        return None
    from urllib.parse import urlparse

    return urlparse(tailscale_url).hostname or None


def _rp_id(settings: dict[str, Any]) -> str:
    return _tailscale_hostname(settings) or _auth_settings(settings).get("webauthn_rp_id", "localhost")


def _expected_origins(settings: dict[str, Any], port: int) -> list[str]:
    rp_id = _rp_id(settings)
    origins = {f"http://{rp_id}:{port}", f"http://localhost:{port}", f"http://127.0.0.1:{port}"}
    tailscale_host = _tailscale_hostname(settings)
    if tailscale_host:
        # Tailscale Serve/Funnel läuft auf dem Standard-HTTPS-Port (443),
        # nicht auf `port` (dem lokalen uvicorn-Port dahinter) — eigener,
        # portloser Origin-Eintrag.
        origins.add(f"https://{tailscale_host}")
    return list(origins)


def build_registration_options(settings: dict[str, Any]) -> str:
    from webauthn import generate_registration_options, options_to_json
    from webauthn.helpers.structs import (
        AuthenticatorAttachment,
        AuthenticatorSelectionCriteria,
        UserVerificationRequirement,
    )

    global _pending_registration_challenge
    options = generate_registration_options(
        rp_id=_rp_id(settings),
        rp_name=RP_NAME,
        user_name="trinity-owner",
        user_display_name="Trinity-Besitzer",
        authenticator_selection=AuthenticatorSelectionCriteria(
            user_verification=UserVerificationRequirement.REQUIRED,
            # Real beobachtet (2026-09-20, echtes Android-Handy): ohne
            # authenticator_attachment darf der Browser laut WebAuthn-Spec
            # zwischen platform (Fingerabdruck) und cross-platform (Sicherheits-
            # schlüssel/QR-Code-Hybrid-Flow) waehlen — Chrome auf Android zeigte
            # dabei einen Passkey-Dialog ohne je den Fingerabdrucksensor
            # anzusprechen, waehrend ein anderer Chromium-Browser (Comet)
            # weiterkam. PLATFORM erzwingt den eingebauten Sensor direkt.
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
        ),
    )
    _pending_registration_challenge = options.challenge
    return options_to_json(options)


def verify_registration(settings: dict[str, Any], credential: str | dict, port: int) -> tuple[bool, str]:
    from webauthn import verify_registration_response
    from webauthn.helpers import bytes_to_base64url

    global _pending_registration_challenge
    if _pending_registration_challenge is None:
        return False, "Keine Registrierung angefordert (Challenge abgelaufen?)"
    challenge = _pending_registration_challenge
    _pending_registration_challenge = None  # einmalig verwendbar

    try:
        verification = verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=_rp_id(settings),
            expected_origin=_expected_origins(settings, port),
        )
    except Exception as exc:  # noqa: BLE001 — Regel 4: eine ungültige Antwort ist kein Server-Fehler
        logger.warning("WebAuthn-Registrierung fehlgeschlagen: %s", exc)
        return False, "Registrierung fehlgeschlagen"

    auth = _auth_settings(settings)
    credentials = auth.setdefault("webauthn_credentials", [])
    credentials.append({
        "credential_id": bytes_to_base64url(verification.credential_id),
        "public_key": bytes_to_base64url(verification.credential_public_key),
        "sign_count": verification.sign_count,
        "created_at": datetime.now(timezone.utc).isoformat(),
    })
    _save_auth_settings(settings, auth)
    return True, "Gerät registriert"


def build_authentication_options(settings: dict[str, Any]) -> str:
    from webauthn import generate_authentication_options, options_to_json
    from webauthn.helpers import base64url_to_bytes
    from webauthn.helpers.structs import PublicKeyCredentialDescriptor, UserVerificationRequirement

    global _pending_authentication_challenge
    stored = _auth_settings(settings).get("webauthn_credentials", [])
    allow_credentials = [
        PublicKeyCredentialDescriptor(id=base64url_to_bytes(c["credential_id"])) for c in stored
    ]
    options = generate_authentication_options(
        rp_id=_rp_id(settings),
        allow_credentials=allow_credentials or None,
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    _pending_authentication_challenge = options.challenge
    return options_to_json(options)


def verify_authentication(settings: dict[str, Any], credential: dict, port: int) -> tuple[bool, str]:
    from webauthn import verify_authentication_response
    from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

    global _pending_authentication_challenge
    if _pending_authentication_challenge is None:
        return False, "Kein Login angefordert (Challenge abgelaufen?)"
    challenge = _pending_authentication_challenge
    _pending_authentication_challenge = None

    credential_id = credential.get("id") if isinstance(credential, dict) else None
    auth = _auth_settings(settings)
    stored = auth.get("webauthn_credentials", [])
    match = next((c for c in stored if c["credential_id"] == credential_id), None)
    if match is None:
        return False, "Unbekanntes Gerät"

    try:
        verification = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=_rp_id(settings),
            expected_origin=_expected_origins(settings, port),
            credential_public_key=base64url_to_bytes(match["public_key"]),
            credential_current_sign_count=match["sign_count"],
        )
    except Exception as exc:  # noqa: BLE001 — Regel 4: ungültige/gefälschte Antwort ist kein Server-Fehler
        logger.warning("WebAuthn-Login fehlgeschlagen: %s", exc)
        return False, "Login fehlgeschlagen"

    match["sign_count"] = verification.new_sign_count
    _save_auth_settings(settings, auth)
    return True, "OK"

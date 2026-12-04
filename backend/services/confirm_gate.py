"""Marketplace Schritt 3b (ADR 0006 Punkt 3, 2026-11-28): Bestätigungen kritischer Aktionen stellt der Server aus.

Ein `confirm: true` vom Client zählt nicht mehr. Der Ablauf:

1. Der Client schickt die Aktion ohne Nonce. Der Server antwortet mit `confirm_offer`: Text, Nonce
   (128 Bit, einmalig, 120 s gültig), gebunden an Aktion, Ziel (sha256 der kanonischen Felder) und Verbindung.
2. Stufe A: das HUD fragt den Nutzer und schickt die Aktion mit derselben Nonce noch einmal.
3. Stufe B (Restore, Update, Modul mit Rechten aktivieren, Modul mit Daten löschen): zusätzlich prüft Electron Main `mac_b` mit dem Schlüssel K aus `config/confirm_key`,
   zeigt einen eigenen modalen Dialog und gibt bei Zustimmung `sig` zurück. K geht nie über IPC oder WebSocket.
   Ein kompromittierter Renderer kann Stufe A selbst bestätigen, Stufe B nicht.

Ohne Verbindungs-Token (websocket.require_token aus) ist jede kritische Aktion gesperrt, ohne K jede der Stufe B.
Die Stufe steht in TIER; ein Angebot kann sie je Ziel nur hochstufen (offer(tier="B")), nie herab. Sie gilt
für genau diese Nonce.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time

TTL_SECONDS = 120
MAX_PENDING = 64          # offene Angebote; das älteste fällt zuerst
TIER = {
    "memory_change": "A",
    "area_merge": "A",
    "extension_delete": "A",
    # Marketplace Schritt 4b (Lifecycle §7): Installation und Berechtigungen getrennt bestätigt
    "extension_activate": "A",
    "extension_install": "A",
    "marketplace_install": "A",
    "extension_rollback": "A",
    "backup_restore": "B",
    "update_install": "B",
    "selfdev_approve": "B",
}
# Nur diese Felder werden bestätigt UND danach ausgeführt — was nicht hier steht, kommt nicht an.
TARGET_FIELDS = {
    "memory_change": ("action", "text", "path", "category", "status", "data_class", "valid_until", "use", "area"),
    "area_merge": ("source", "target"),
    "extension_delete": ("id", "with_data"),
    "extension_activate": ("id", "fingerprint", "choose"),
    "extension_install": ("file",),
    "marketplace_install": ("name",),
    "extension_rollback": ("id",),
    "backup_restore": ("name", "areas"),
    "update_install": ("target",),
    "selfdev_approve": ("suggestion_id",),
}


def target(action: str, data: dict) -> dict:
    return {k: data[k] for k in TARGET_FIELDS.get(action, ()) if data.get(k) is not None}


def digest(action: str, fields: dict) -> str:
    canonical = json.dumps({"action": action, "target": fields}, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def mac(key: bytes, label: str, nonce: str, text: str | None = None) -> str:
    """req: nonce + sha256(text) — beweist Electron Main, dass Text und Nonce vom Backend kommen.
    ok: nonce — beweist dem Backend, dass Electron Main den eigenen Dialog gezeigt hat."""
    message = f"{label}:{nonce}"
    if text is not None:
        message += ":" + hashlib.sha256(text.encode("utf-8")).hexdigest()
    return hmac.new(key, message.encode("utf-8"), hashlib.sha256).hexdigest()


class ConfirmGate:
    def __init__(self, key: bytes | None = None, enabled: bool = True, now=time.monotonic):
        self._key = key
        self.enabled = enabled
        self._now = now
        self._pending: dict[str, dict] = {}

    def refusal(self, action: str, tier: str | None = None) -> str | None:
        if not self.enabled:
            return ("Gesperrt: Ohne Verbindungs-Token (websocket.require_token) nimmt Trinity keine kritischen "
                    "Aktionen an.")
        if (tier or TIER.get(action)) == "B" and not self._key:
            return "Gesperrt: Die Gegenzeichnung fehlt (config/confirm_key). Bitte Trinity neu starten."
        return None

    def offer(self, conn: int, action: str, fields: dict, text: str, extra: dict | None = None,
              tier: str | None = None) -> dict:
        now = self._now()
        for nonce in [n for n, e in self._pending.items() if e["expires"] < now]:
            del self._pending[nonce]
        while len(self._pending) >= MAX_PENDING:
            del self._pending[next(iter(self._pending))]
        nonce = secrets.token_hex(16)
        tier = "B" if tier == "B" else TIER[action]          # nur hochstufen
        self._pending[nonce] = {"conn": conn, "action": action, "digest": digest(action, fields),
                                "expires": now + TTL_SECONDS, "extra": dict(extra or {}), "tier": tier}
        offer = {"type": "confirm_offer", "action": action, "nonce": nonce, "text": text, "tier": tier,
                 "expires_in": TTL_SECONDS}
        if tier == "B":
            offer["mac_b"] = mac(self._key, "req", nonce, text)
        return offer

    def redeem(self, conn: int, action: str, fields: dict, nonce, sig=None) -> tuple[str | None, dict]:
        """(None, extra) bei gültiger Bestätigung, sonst (Grund, {}). Die Nonce ist danach immer verbraucht."""
        entry = self._pending.pop(nonce, None) if isinstance(nonce, str) else None
        if entry is None:
            return "Bestätigung unbekannt oder schon benutzt. Bitte noch einmal auslösen.", {}
        if self._now() > entry["expires"]:
            return "Bestätigung abgelaufen. Bitte noch einmal auslösen.", {}
        if entry["conn"] != conn or entry["action"] != action \
                or not hmac.compare_digest(entry["digest"], digest(action, fields)):
            return "Bestätigung passt nicht zu dieser Aktion.", {}
        # compare_digest wirft bei Nicht-ASCII-str einen TypeError statt False
        if entry["tier"] == "B" and not (self._key and isinstance(sig, str) and sig.isascii()
                                        and hmac.compare_digest(sig, mac(self._key, "ok", nonce))):
            return "Gegenzeichnung fehlt oder ist falsch.", {}
        return None, entry["extra"]

    def forget(self, conn: int) -> None:
        """Verbindung zu: ihre Angebote verfallen (id() kann später wiederkommen)."""
        for nonce in [n for n, e in self._pending.items() if e["conn"] == conn]:
            del self._pending[nonce]

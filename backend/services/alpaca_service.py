"""
AlpacaService — liest den Kontostand eines Alpaca-PAPER-Trading-Kontos
(Depotwert, Tagesveraenderung, Positionen, Marktstatus) fuer die Ambient-
Display-Anzeige (siehe TRINITY_DISPLAY_SPEC.md §6).

Architektur-Regel 1/4: eigener, isolierter Service, Try/Except+Fallback,
Keys nur aus config/settings.json. Absichtlich OHNE Order-Endpunkte — es
ist technisch nicht moeglich, ueber diesen Service zu handeln (gleiches
Prinzip wie der fehlende gmail.send-Scope bei GmailService und die
fehlende delete_file()-Methode bei WindowsAgentService). Reine Anzeige,
kein Handel.
"""
from typing import Optional

import requests

from .config import load_settings
from .logger import get_logger

logger = get_logger("alpaca_service")


class AlpacaService:
    def __init__(self):
        settings = load_settings()
        cfg = settings.get("alpaca", {})
        self.enabled = cfg.get("enabled", False)
        self._key_id = cfg.get("key_id", "")
        self._secret_key = cfg.get("secret_key", "")
        self._base_url = cfg.get("base_url", "https://paper-api.alpaca.markets").rstrip("/")
        self.poll_seconds = int(cfg.get("poll_seconds", 60))

        if self.enabled and not (self._key_id and self._secret_key):
            logger.warning("alpaca.enabled=true, aber key_id/secret_key fehlen — Feature bleibt inaktiv.")
            self.enabled = False

        # Fuer graph_state_service.py (Builder-Modus, Trinity Interface Redesign
        # Phase 3): Ergebnis des letzten Polls cachen, statt fuer den Node-Status
        # zusaetzlich zum ohnehin laufenden start_alpaca_polling_thread erneut
        # abzufragen. None = noch kein Poll gelaufen (z.B. direkt nach Start).
        self.last_poll_ok: Optional[bool] = None

    def _headers(self) -> dict:
        return {
            "APCA-API-KEY-ID": self._key_id,
            "APCA-API-SECRET-KEY": self._secret_key,
        }

    def get_snapshot(self) -> Optional[dict]:
        """Ein kompakter Schnappschuss fuer die Ambient-Anzeige. None bei
        Fehler/deaktiviert — der Aufrufer zeigt dann 'nicht verbunden' statt
        abzustuerzen (Architektur-Regel 4)."""
        if not self.enabled:
            return None
        try:
            account = requests.get(f"{self._base_url}/v2/account", headers=self._headers(), timeout=8)
            account.raise_for_status()
            acc = account.json()

            clock = requests.get(f"{self._base_url}/v2/clock", headers=self._headers(), timeout=8)
            clock.raise_for_status()
            market_open = clock.json().get("is_open", False)

            positions_resp = requests.get(f"{self._base_url}/v2/positions", headers=self._headers(), timeout=8)
            positions_resp.raise_for_status()
            positions = sorted(
                positions_resp.json(), key=lambda p: float(p.get("market_value", 0)), reverse=True,
            )[:5]

            equity = float(acc.get("equity", 0))
            last_equity = float(acc.get("last_equity", equity))
            day_change = equity - last_equity
            day_change_pct = (day_change / last_equity * 100) if last_equity else 0.0

            self.last_poll_ok = True
            return {
                "provider": "alpaca",
                "market": "open" if market_open else "closed",
                "equity": equity,
                "day_change": day_change,
                "day_change_pct": day_change_pct,
                "buying_power": float(acc.get("buying_power", 0)),
                "cash": float(acc.get("cash", 0)),
                "positions": [
                    {
                        "symbol": p.get("symbol", "?"),
                        "qty": float(p.get("qty", 0)),
                        "market_value": float(p.get("market_value", 0)),
                        "unrealized_plpc": float(p.get("unrealized_plpc", 0)) * 100,
                    }
                    for p in positions
                ],
            }
        except Exception as e:
            logger.warning(f"Alpaca-Abfrage fehlgeschlagen: {e}")
            self.last_poll_ok = False
            return None


if __name__ == "__main__":
    # Direkter Test ohne laufendes Backend: python -m backend.services.alpaca_service
    svc = AlpacaService()
    print(f"enabled={svc.enabled}")
    print(svc.get_snapshot())

"""Tageszyklus (Zieldatei 11.6, Nutzer-Entscheidung 2026-11-10): arbeiten, Standby mit Herzschlag, schlafen.

  - Arbeiten: normal. Jede Eingabe (TrinityCore.process_turn/handle_user_text -> touch) weckt sofort.
  - Standby: nach `cycle.standby_after_min` (15) ohne Nutzung und ohne laufende Aufgabe — lokale Modelle entladen,
    Modellvergleich und Codebase-Lernen pausieren (background_allowed). Herzschlag alle `cycle.heartbeat_min` (15):
    einmal alles prüfen, ein Problem einmal melden.
  - Schlafen: höchstens einmal am Tag — im Nachtfenster (`sleep.window`, 02:00-05:00) nach `sleep.idle_min` (30),
    sonst nach `sleep.fallback_idle_hours` (3) ohne Nutzung; nie während Spiel/Aufgabe (TrinityCore.quiet_for);
    jederzeit auf Befehl. Was der Schlaf tut: sleep_review.py. Danach zurück in den Standby.
"""
from __future__ import annotations

import json
import logging
import shutil
import threading
import time
from datetime import datetime, time as dtime
from pathlib import Path

from backend.services import self_optimize
from backend.services.config import PROJECT_ROOT, get as cfg_get

logger = logging.getLogger("trinity.day_cycle")

WORK, STANDBY, SLEEP = "work", "standby", "sleep"
LABELS = {WORK: "arbeitet", STANDBY: "Standby", SLEEP: "schläft"}
STATE_PATH = PROJECT_ROOT / "memory" / "day_cycle.json"
MIN_FREE_DISK_GB = 2.0
MIN_FREE_RAM_GB = 1.0


def _window(value: str) -> tuple[dtime, dtime] | None:
    try:
        start, end = (datetime.strptime(part.strip(), "%H:%M").time() for part in str(value).split("-", 1))
    except (ValueError, TypeError):
        return None
    return start, end


def in_window(now: datetime, value: str) -> bool:
    span = _window(value)
    if span is None:
        return False
    start, end, t = span[0], span[1], now.time()
    return start <= t < end if start <= end else (t >= start or t < end)   # auch über Mitternacht


def load_state() -> dict:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(data: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE_PATH)


class DayCycle:
    def __init__(self, core, settings: dict, sleeper=None, clock=datetime.now):
        self.core = core
        self.settings = settings
        self.clock = clock
        self.sleeper = sleeper              # Callable(abort: Callable[[], bool]) -> dict (sleep_review.run)
        self.state = WORK
        self.since = time.time()
        self.last_heartbeat: dict | None = None
        self._wake = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._reported_problems: set[str] = set()

    # --- Einstellungen ---------------------------------------------------------------------------------------------
    def enabled(self) -> bool:
        return bool(cfg_get(self.settings, "cycle.enabled", True))

    def _num(self, key: str, default: float) -> float:
        try:
            return max(0.0, float(cfg_get(self.settings, key, default)))
        except (TypeError, ValueError):
            return default

    def background_allowed(self) -> bool:
        """Modellvergleich und Codebase-Lernen nur beim Arbeiten (11.6: Standby spart Strom)."""
        return not self.enabled() or self.state == WORK

    # --- Übergänge -------------------------------------------------------------------------------------------------
    def _set(self, state: str, reason: str) -> None:
        if state == self.state:
            return
        logger.info("Tageszyklus: %s -> %s (%s)", self.state, state, reason)
        self.state, self.since = state, time.time()
        self_optimize.log_event("day_cycle", state=state, reason=reason)
        try:
            self.core.broadcast(self.info())
        except Exception:  # noqa: BLE001 — Regel 4
            pass

    def touch(self) -> None:
        """Eine echte Eingabe: sofort arbeiten (bricht einen Schlaf zwischen zwei Schritten ab)."""
        if self.state == WORK:
            return
        self._wake.set()
        self._set(WORK, "Eingabe")
        self.announce_report()

    def tick(self, now: datetime | None = None) -> None:
        """Alle 60 s aus der Schleife in main.py."""
        if not self.enabled():
            self._set(WORK, "ausgeschaltet")
            return
        now = now or self.clock()
        if self.state == WORK and self.core.quiet_for(self._num("cycle.standby_after_min", 15)):
            self._enter_standby()
        if self.state in (WORK, STANDBY) and self.sleep_due(now):
            self.start_sleep("Nachtfenster" if in_window(now, self._window_value()) else "lange Ruhe")
        if self.state in (STANDBY, SLEEP) and self._heartbeat_due():
            self.heartbeat()

    def _enter_standby(self) -> None:
        self._set(STANDBY, "Ruhe")
        try:
            self.core.local.unload_all()            # Grafik- und Arbeitsspeicher frei, der Rechner kann ruhen
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Modelle im Standby nicht entladen: %s", exc)

    def _window_value(self) -> str:
        return str(cfg_get(self.settings, "sleep.window", "02:00-05:00") or "02:00-05:00")

    def sleep_due(self, now: datetime) -> bool:
        if not cfg_get(self.settings, "sleep.enabled", True) or self.sleeper is None:
            return False
        if load_state().get("last_sleep_date") == now.date().isoformat():
            return False                            # höchstens einmal am Tag
        if in_window(now, self._window_value()):
            return self.core.quiet_for(self._num("sleep.idle_min", 30))
        return self.core.quiet_for(self._num("sleep.fallback_idle_hours", 3) * 60)

    def start_sleep(self, reason: str) -> bool:
        with self._lock:
            if self.sleeper is None or (self._thread is not None and self._thread.is_alive()):
                return False
            self._wake.clear()
            self._set(SLEEP, reason)
            self._thread = threading.Thread(target=self._sleep, name="memory-sleep", daemon=True)
            self._thread.start()
            return True

    def _sleep(self) -> None:
        report: dict = {}
        try:
            report = self.sleeper(self._wake.is_set) or {}
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein kaputter Schlaf darf Trinity nie stören
            logger.warning("Schlaf abgebrochen: %s", exc)
            report = {"error": type(exc).__name__}
        state = load_state()
        state.update(last_sleep_date=self.clock().date().isoformat(), last_report=report, announced=False)
        save_state(state)
        if self.state == SLEEP:                     # niemand hat geweckt: weiter ruhen
            self._enter_standby()
        else:
            self.announce_report()

    def announce_report(self) -> None:
        """Beim ersten Kontakt nach dem Schlaf ein Satz (11.6) — nur einmal je Bericht."""
        state = load_state()
        report = state.get("last_report") or {}
        if state.get("announced") is not False or not report:
            return
        state["announced"] = True
        save_state(state)
        changes = len([c for c in report.get("changes", []) if not c.get("undone")])
        text = (f"Ich habe geschlafen: {changes} Korrektur(en) an den Fakten, {len(report.get('mistakes', []))} eigene "
                f"Fehler notiert, {len(report.get('conclusions', []))} Einschätzung(en). Bericht: "
                f"{report.get('path', 'Schlaf/')}. Rückgängig machen kannst du jede Korrektur im Panel „Schlaf“.")
        try:
            self.core.notice("sleep-report", text, level="info", min_interval=0)
        except Exception:  # noqa: BLE001
            pass

    # --- Herzschlag ------------------------------------------------------------------------------------------------
    def _heartbeat_due(self) -> bool:
        last = (self.last_heartbeat or {}).get("ts", 0)
        return time.time() - last >= self._num("cycle.heartbeat_min", 15) * 60

    def heartbeat(self) -> dict:
        """Einmal alles prüfen (11.6). Kein Netz außer dem, was ohnehin eingeschaltet ist."""
        checks: dict[str, bool | None] = {}
        problems: dict[str, str] = {}

        def check(name: str, fn, problem: str) -> None:
            try:
                ok = bool(fn())
            except Exception:  # noqa: BLE001 — ein Fehler ist ein Befund, kein Absturz
                ok = False
            checks[name] = ok
            if not ok:
                problems[name] = problem

        core = self.core
        check("ollama", lambda: core.local.is_reachable(), "Der Modell-Dienst (Ollama) antwortet nicht.")
        vault = getattr(getattr(core, "memory", None), "vault_path", None)
        check("vault", lambda: vault is not None and _writable(Path(vault)), "Der Gedächtnis-Ordner ist nicht beschreibbar.")
        check("disk", lambda: shutil.disk_usage(PROJECT_ROOT).free / 1e9 >= MIN_FREE_DISK_GB,
              f"Weniger als {MIN_FREE_DISK_GB:.0f} GB frei auf dem Laufwerk von Trinity.")
        check("ram", _ram_ok, f"Weniger als {MIN_FREE_RAM_GB:.0f} GB Arbeitsspeicher frei.")
        from backend.services import config, keystore

        check("settings", lambda: not config.settings_file_is_invalid(), "config/settings.json ist beschädigt.")
        check("keystore", keystore.available, "Der geschützte Schlüsselspeicher ist nicht erreichbar.")
        if cfg_get(self.settings, "wallet.enabled", False):
            from backend.services import wallet

            check("wallet", lambda: wallet.address() is None or wallet.balances(self.settings) is not None,
                  "Das Base-Netz für das Wallet antwortet nicht.")
        result = {"ts": time.time(), "at": self.clock().isoformat(timespec="seconds"), "checks": checks,
                  "problems": list(problems.values())}
        self.last_heartbeat = result
        for name, text in problems.items():
            if name not in self._reported_problems:          # ein Problem nur einmal melden, bis es weg ist
                self._reported_problems.add(name)
                try:
                    core.notice(f"heartbeat-{name}", f"Herzschlag: {text}", level="warning", min_interval=0)
                except Exception:  # noqa: BLE001
                    pass
        self._reported_problems &= set(problems)
        self_optimize.log_event("heartbeat", ok=not problems, problems=sorted(problems))
        try:
            core.broadcast(self.info())
        except Exception:  # noqa: BLE001
            pass
        return result

    def info(self) -> dict:
        state = load_state()
        return {"type": "cycle_state", "state": self.state, "label": LABELS[self.state], "since": self.since,
                "enabled": self.enabled(), "heartbeat": {k: v for k, v in (self.last_heartbeat or {}).items() if k != "ts"},
                "last_sleep_date": state.get("last_sleep_date"), "report": state.get("last_report") or {}}


def _writable(path: Path) -> bool:
    probe = path / ".trinity-heartbeat"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink()
    return True


def _ram_ok() -> bool:
    import psutil

    return psutil.virtual_memory().available / 1e9 >= MIN_FREE_RAM_GB

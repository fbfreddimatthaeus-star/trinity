"""
Zentrales Logging-Setup.

- Konsole: INFO+
- Datei: logs/trinity.log, RotatingFileHandler 5MB x 7 Backups (Architektur-Regel 7)
- Interaktions-/State-Log läuft separat über self_optimize.log_interaction() nach
  logs/interactions.json (strukturiertes JSON, kein Text-Log) — hier nur Text-Logs.
"""
from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
LOG_DIR = PROJECT_ROOT / "logs"

_configured = False


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    global _configured
    root = logging.getLogger("trinity")
    if _configured:
        return root

    root.setLevel(level)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)

    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            LOG_DIR / "trinity.log",
            maxBytes=5 * 1024 * 1024,
            backupCount=7,
            encoding="utf-8",
        )
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)
    except OSError as exc:
        # Kein Absturz, falls das Log-Verzeichnis nicht beschreibbar ist (Regel 10)
        root.warning("Datei-Logging nicht verfügbar: %s", exc)

    _configured = True
    return root

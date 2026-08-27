"""
Zentrales Logging-Setup fuer Trinity.
Regel: RotatingFileHandler 5MB x 7 Backups. Alle Module holen sich ihren
Logger ueber get_logger(__name__) statt eigene Handler zu bauen.
"""
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import get_root_dir

LOG_DIR = get_root_dir() / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)
LOG_FILE = LOG_DIR / "trinity.log"

_configured = False

# Windows-Konsolen nutzen oft cp1252 statt UTF-8. Claude-Antworten (oder Umlaute,
# Emojis) wuerden print()/StreamHandler sonst mit UnicodeEncodeError abstuerzen
# lassen (Architektur-Regel 4: kein Absturz durch externe Inhalte).
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def _configure_root():
    global _configured
    if _configured:
        return
    root = logging.getLogger("trinity")
    root.setLevel(logging.INFO)

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=7, encoding="utf-8"
    )
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter("[%(levelname)s] %(name)s: %(message)s"))

    root.addHandler(file_handler)
    root.addHandler(console_handler)
    _configured = True


def get_logger(name: str) -> logging.Logger:
    _configure_root()
    return logging.getLogger(f"trinity.{name}")

"""
Zentrales Laden der config/settings.json.
Alle Services beziehen ihre Konfiguration NUR ueber load_settings().
"""
import json
from pathlib import Path
from functools import lru_cache

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
SETTINGS_PATH = ROOT_DIR / "config" / "settings.json"


@lru_cache(maxsize=1)
def load_settings() -> dict:
    if not SETTINGS_PATH.exists():
        raise FileNotFoundError(
            f"config/settings.json nicht gefunden unter {SETTINGS_PATH}. "
            "Kopiere config/settings.example.json und trage deine Keys ein."
        )
    with open(SETTINGS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def get_root_dir() -> Path:
    return ROOT_DIR

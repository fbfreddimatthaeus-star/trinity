"""Kurzbericht des Tagestests per Telegram an den Nutzer — über Trinitys eigenen Bot (TelegramService).

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.melden --datei BERICHT.md [--trocken]
    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.tagestest.melden --text "Tagestest übersprungen: …"

Vor dem Senden: Vorname/Benutzername durch „[Nutzer]“ ersetzt (s2.anonymize), Schlüssel- und Token-Muster der
Datenschleuse entfernt, höchstens MAX_CHARS Zeichen. Der Token kommt nur aus config/settings.json (Regel 5) und wird nie
ausgegeben. `--trocken` zeigt nur, was gesendet würde.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[4]
MAX_CHARS = 3500


def clean(text: str) -> str:
    sys.path.insert(0, str(PROJECT_ROOT))
    from backend.services.data_gate import _SECRET_PATTERNS
    from tools.beta_scenarios.linie_s import s2

    text = s2.anonymize(str(text or ""), s2.personal_names())
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[SCHLÜSSEL]", text)
    text = text.strip()
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS - 40].rstrip() + "\n… (ganzer Bericht in STATUS.md)"
    return text


def send(text: str) -> bool:
    sys.path.insert(0, str(PROJECT_ROOT))
    from backend.services.config import load_settings
    from backend.services.telegram_service import TelegramService

    service = TelegramService(load_settings())
    return bool(service.send_message_sync(text))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--datei", type=Path)
    group.add_argument("--text")
    parser.add_argument("--trocken", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    text = clean(args.datei.read_text(encoding="utf-8") if args.datei else args.text)
    if args.trocken:
        print(text)
        return 0
    ok = send(text)
    print("gesendet" if ok else "nicht gesendet (Telegram nicht eingerichtet oder nicht erreichbar)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

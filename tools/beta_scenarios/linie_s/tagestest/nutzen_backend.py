"""Das ECHTE Trinity-Backend nur mit Text (Nutzer-Entscheidung 2026-11-01): kein Voice Loop, kein Wake-Word, keine
Sprachausgabe — das Mikrofon bleibt zu (backend.main.apply_text_only). Echte Einstellungen, Logs und Vault.

Eigener Modulname, damit `laeufe aufraeumen` genau diesen Prozess findet und nie ein normal gestartetes Trinity.
Nur über `tagestest.nutzen` starten."""
from __future__ import annotations

import os


def main() -> None:
    os.environ["TRINITY_TEXT_ONLY"] = "1"
    from backend.main import main as backend_main

    backend_main()


if __name__ == "__main__":
    main()

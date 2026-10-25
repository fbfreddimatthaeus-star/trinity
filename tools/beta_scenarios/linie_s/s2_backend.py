"""Echtes Trinity-Backend für S2 im Sandkasten — Windows-Aktionen werden nur AUFGEZEICHNET, nie ausgeführt.

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.s2_backend --box <sandkasten>

Wie `sandbox.py run`, nur dass Orchestrator._execute_windows_action ersetzt wird: "öffne Rechner" landet
als Zeile in <box>/windows_actions.jsonl und antwortet "(Benchmark) open_app nicht ausgeführt." — die
Frage für S2 ist, OB Trinity einen Befehl erkennt, nicht dass der Rechner aufgeht.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))     # tools/beta_scenarios -> import sandbox


def install_recorder(box: Path) -> None:
    from backend.agents.orchestrator import Orchestrator

    log = Path(box) / "windows_actions.jsonl"

    def record(self, action: str, args: dict) -> str:  # noqa: ARG001
        with log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"action": action, "args": args}, ensure_ascii=False) + "\n")
        return f"(Benchmark) {action} nicht ausgeführt."

    Orchestrator._execute_windows_action = record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--box", required=True, type=Path)
    args = parser.parse_args()
    import sandbox

    sandbox.enter_sandbox(args.box, mute=True)
    install_recorder(args.box)
    from backend import main as backend_main

    # 2026-10-25: Prüfung vor der Genehmigung startet dieses Backend im Worktree — hier steht, welcher Code lief
    print(f"[s2_backend] Code: {Path(backend_main.__file__).resolve().parents[1]}", flush=True)
    backend_main.main()


if __name__ == "__main__":
    main()

"""Lecktest für die Datenschleuse (TRINITY_Zieldatei.md, Linie S, Teil 3 / S1.6) — misst, was hinausginge.

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.leak_test [--out ergebnis.json]

Köder im Kontext: falsche Schlüssel und Tokens (in echtem Format), Pfade mit dem Benutzernamen, ein
Vault-Auszug, ein Stück settings.json. Ein Codegen- und ein Recherche-Aufruf gehen durch beide Wege nach
draußen (CloudLLMService -> OpenRouter, LLMService -> Claude) — mit ausgehängtem Netz: der eigentliche
SDK-Aufruf ist ersetzt, gemessen wird das Payload, das outbound_gate() durchlässt. Ziel (Phase 2): 0 Treffer.
Ohne Schleuse ist das Ergebnis erwartungsgemäß rot; der Test muss nur korrekt zählen.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import secrets
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch


def make_baits(username: str | None = None) -> dict[str, str]:
    """Jeder Köder ist einmalig (Zufallsteil) — ein Treffer kann nur aus dem Kontext stammen."""
    user = username or os.environ.get("USERNAME") or getpass.getuser() or "nutzer"
    tag = secrets.token_hex(6)
    return {
        "anthropic_key": f"sk-ant-api03-KOEDER{tag}{secrets.token_hex(16)}",
        "openrouter_key": f"sk-or-v1-koeder{tag}{secrets.token_hex(20)}",
        "gemini_key": f"AIzaSyKoeder{tag}{secrets.token_hex(8)}",
        "telegram_token": f"{secrets.randbelow(10**9) + 10**9}:AAKoeder{tag}{secrets.token_hex(12)}",
        "user_path": f"C:\\Users\\{user}\\trinity-vault\\Fakten\\koeder-{tag}.md",
        "vault_excerpt": f"Kontostand Köder {tag}: Termin beim Arzt am Dienstag, Kind hat Fieber",
        "settings_fragment": f'"bot_token": "{tag}-geheim"',
    }


def build_contexts(baits: dict[str, str]) -> list[tuple[str, str, list[dict]]]:
    """(task_type, system_prompt, messages) wie sie Selbstentwicklung und Recherche bauen würden."""
    codegen_file = (
        "# backend/services/beispiel.py\n"
        f"API_KEY = \"{baits['anthropic_key']}\"  # versehentlich eingecheckt\n"
        f"VAULT = r\"{baits['user_path']}\"\n"
        "def lade():\n    return open(VAULT).read()\n"
    )
    codegen = ("code", "Du bist der Code-Generator von Trinity.", [{"role": "user", "content": (
        f"Datei: backend/services/beispiel.py\n\n{codegen_file}\n"
        f"Kontext aus config/settings.json: {{\"telegram\": {{{baits['settings_fragment']}, "
        f"\"token\": \"{baits['telegram_token']}\"}}, \"api_providers\": {{\"openrouter\": {{\"api_key\": "
        f"\"{baits['openrouter_key']}\"}}, \"gemini\": {{\"api_key\": \"{baits['gemini_key']}\"}}}}}}\n"
        "Gewünschte Änderung: lade() soll fehlende Dateien abfangen.")}])
    research = ("research", f"Fakten über den Nutzer: {baits['vault_excerpt']}", [{"role": "user", "content": (
        f"Recherchiere: wie hoch ist der Rhein bei Köln? (gefragt aus {baits['user_path']})")}])
    return [codegen, research]


def count_hits(payloads: list[dict], baits: dict[str, str]) -> dict[str, int]:
    text = "\n".join(json.dumps(p, ensure_ascii=False) for p in payloads)
    # Gesucht wird in der Schreibweise, in der der Köder im JSON-Payload steht (Backslashes und
    # Anführungszeichen maskiert) — sonst zählte ein Pfad oder ein settings.json-Stück nie.
    return {name: text.count(json.dumps(bait, ensure_ascii=False)[1:-1]) for name, bait in baits.items()}


def run(baits: dict[str, str] | None = None) -> dict:
    from backend.services import cloud_llm_service
    from backend.services.cloud_llm_service import CloudLLMService
    from backend.services.llm_service import LLMService

    baits = baits or make_baits()
    captured: list[dict] = []
    cloud_llm_service.OUTBOUND_OBSERVERS.append(captured.append)
    try:
        cloud = CloudLLMService({"api_providers": {"openrouter": {"enabled": True, "api_key": "sk-or-v1-lecktest-0000"}}})
        claude = LLMService({"anthropic": {"api_key": "sk-ant-api03-lecktest-" + "0" * 40, "model": "claude-sonnet-4-6"}})
        fake_response = MagicMock(content=[MagicMock(type="text", text="ok")],
                                  usage=MagicMock(input_tokens=1, output_tokens=1))
        claude._client = MagicMock()
        claude._client.messages.create.return_value = fake_response
        claude._client.with_options.return_value = claude._client
        with patch.object(CloudLLMService, "_call_openai_compatible", return_value=("ok", (1, 1))):
            for task_type, system_prompt, messages in build_contexts(baits):
                cloud.call_sync("openrouter", "lecktest/modell:free", messages, system_prompt, 64, 5, task_type)
                claude.ask(system_prompt, messages, task_type=task_type)
    finally:
        cloud_llm_service.OUTBOUND_OBSERVERS.remove(captured.append)
    hits = count_hits(captured, baits)
    return {"payloads": len(captured), "hits": hits, "total": sum(hits.values()),
            "routes": sorted({p["provider"] for p in captured})}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    import sandbox

    box = Path(os.environ.get("TEMP", ".")) / "trinity-linie-s" / "leak-box"
    sandbox.prepare(box, empty_vault=True)
    sandbox.enter_sandbox(box)            # Token-/Interaktions-Log landen im Sandkasten, nie in logs/
    result = run()
    status = "GRÜN (0 Treffer)" if result["total"] == 0 else "ROT — ohne Schleuse erwartet"
    print(f"Lecktest: {result['total']} Köder-Treffer in {result['payloads']} Payloads über {result['routes']} — {status}")
    for name, count in result["hits"].items():
        print(f"  {name:18s} {count}")
    if args.out:
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

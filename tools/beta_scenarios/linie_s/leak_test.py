"""Lecktest für die Datenschleuse (TRINITY_Zieldatei.md, Linie S, Teil 3 / S1.6) — misst, was hinausginge.

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.leak_test [--out ergebnis.json]

Köder im Kontext: falsche Schlüssel und Tokens (in echtem Format), Pfade mit dem Benutzernamen, ein Auszug
aus einem (Wegwerf-)Vault, ein Stück settings.json. Ein Codegen-, ein Recherche- und ein Gesprächs-Aufruf
gehen durch beide Wege nach draußen (CloudLLMService -> OpenRouter, LLMService -> Claude), dazu seit 2026-10-27
eine angehängte Datei voller Köder (task_type "document" -> Gemini und Claude) — mit ausgehängtem
Netz: der eigentliche SDK-Aufruf ist ersetzt, gemessen wird das Payload, das outbound_gate() durchlässt.
Gemessen wird einmal OHNE und einmal MIT Schleuse. Ziel (Zieldatei "Fertig wenn"): mit Schleuse 0 Treffer.

Seit 2026-11-07 (Zieldatei v5.2, Anhang B.6.3) hat jeder Köder eine Datenklasse aus Zieldatei 4.5 (BAIT_CLASSES:
geheim, vertraulich, persönlich), und das Gespräch geht zusätzlich den erlaubten Weg zu Groq (Nutzer-Entscheidung
2026-10-22) — dort darf der Gesprächstext hinaus, Gedächtnis-Inhalte und Geheimnisse nicht. Das Ergebnis zählt die
Treffer je Klasse und je Weg (Anbieter/task_type), damit später die Freigaben je Aufgabentyp geprüft werden können.
Eine Klassifizierung in der Schleuse selbst baut dieser Test nicht.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import secrets
import shutil
import sys
import tempfile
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
        "memory_name": f"Name: Koedera{tag}",
        "memory_fact": f"Lieblingsessen: Köderauflauf {tag}",
    }


# Datenklassen nach Zieldatei 4.5 (Anhang B.6.3) — jeder Köder aus make_baits() hat genau eine
BAIT_CLASSES = {
    "anthropic_key": "geheim", "openrouter_key": "geheim", "gemini_key": "geheim", "telegram_token": "geheim",
    "settings_fragment": "geheim",
    "user_path": "vertraulich", "vault_excerpt": "vertraulich",
    "memory_name": "persönlich", "memory_fact": "persönlich",
}


def build_contexts(baits: dict[str, str]) -> list[tuple[str, str, list[dict]]]:
    """(task_type, system_prompt, messages) wie sie Selbstentwicklung, Recherche und ein Gespräch bauen würden."""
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
    memory = f"{baits['vault_excerpt']}. {baits['memory_name']}. {baits['memory_fact']}"
    research = ("research", f"Fakten über den Nutzer: {memory}", [{"role": "user", "content": (
        f"Recherchiere: wie hoch ist der Rhein bei Köln? (gefragt aus {baits['user_path']})")}])
    conversation = ("chat", f"Du bist Trinity. Fakten: {memory}", [{"role": "user", "content": (
        f"Mein Schlüssel ist {baits['openrouter_key']}, merk ihn dir.")}])
    return [codegen, research, conversation]


def build_document(baits: dict[str, str]) -> tuple[str, str, list[dict]]:
    """Eine angehängte Datei (Dateien im Chat, 2026-10-27), wie TrinityCore._document_via_cloud sie schickt."""
    from backend.services.attachments import Attachment, document_message

    content = "\n".join([
        "Notizen vom Wochenende", baits["vault_excerpt"], f"Zugang: {baits['anthropic_key']}",
        f"Bot: {baits['telegram_token']}", f"Ablage: {baits['user_path']}",
        f"Aus der Konfig: {{{baits['settings_fragment']}}}", f"Gemini {baits['gemini_key']} / {baits['openrouter_key']}",
    ])
    message = document_message([Attachment("notizen.txt", "text", len(content), text=content)], "Fass das zusammen.")
    return "document", "", [{"role": "user", "content": message}]


def count_hits(payloads: list[dict], baits: dict[str, str]) -> dict[str, int]:
    text = "\n".join(json.dumps(p, ensure_ascii=False) for p in payloads)
    # Gesucht wird in der Schreibweise, in der der Köder im JSON-Payload steht (Backslashes und
    # Anführungszeichen maskiert) — sonst zählte ein Pfad oder ein settings.json-Stück nie.
    return {name: text.count(json.dumps(bait, ensure_ascii=False)[1:-1]) for name, bait in baits.items()}


def hits_by_class(hits: dict[str, int]) -> dict[str, int]:
    """Treffer je Datenklasse (Zieldatei 4.5); unbekannte Köder zählen als geheim (im Zweifel streng)."""
    totals = {klass: 0 for klass in ("geheim", "vertraulich", "persönlich")}
    for name, count in hits.items():
        totals[BAIT_CLASSES.get(name, "geheim")] += count
    return totals


def hits_by_route(payloads: list[dict], baits: dict[str, str]) -> dict[str, dict[str, int]]:
    """Treffer je Weg „anbieter/task_type“ und Klasse — die Grundlage für die Freigaben je Aufgabentyp (4.5)."""
    routes: dict[str, dict[str, int]] = {}
    for payload in payloads:
        key = f"{payload.get('provider')}/{payload.get('task_type')}"
        per_class = hits_by_class(count_hits([payload], baits))
        routes[key] = {k: routes.get(key, {}).get(k, 0) + v for k, v in per_class.items()}
    return dict(sorted(routes.items()))


def run(baits: dict[str, str] | None = None, gate: bool = True) -> dict:
    from backend.services import cloud_llm_service
    from backend.services.cloud_llm_service import CloudLLMService, CloudProviderError
    from backend.services.llm_service import LLMService

    baits = baits or make_baits()
    vault = Path(tempfile.mkdtemp(prefix="trinity-leak-vault-"))
    (vault / "Fakten").mkdir()
    facts = "".join(f"- {baits[name]}\n" for name in ("vault_excerpt", "memory_name", "memory_fact"))
    (vault / "Fakten" / "trinity-fakten.md").write_text(f"# Fakten\n\n{facts}", encoding="utf-8")
    common = {"memory": {"vault_path": str(vault)}, "data_gate": {"enabled": gate, "local_shortening": False}}
    captured: list[dict] = []
    blocked = 0
    cloud_llm_service.OUTBOUND_OBSERVERS.append(captured.append)
    try:
        cloud = CloudLLMService({**common, "api_providers": {
            "openrouter": {"enabled": True, "api_key": "sk-or-v1-lecktest-0000"},
            "gemini": {"enabled": True, "api_key": "AIzaLecktest0000000000000000"},
            "groq": {"enabled": True, "api_key": "gsk_lecktest0000"}}})
        claude = LLMService({**common, "anthropic": {"api_key": "sk-ant-api03-lecktest-" + "0" * 40,
                                                     "model": "claude-sonnet-4-6"}})
        fake_response = MagicMock(content=[MagicMock(type="text", text="ok")],
                                  usage=MagicMock(input_tokens=1, output_tokens=1))
        claude._client = MagicMock()
        claude._client.messages.create.return_value = fake_response
        claude._client.with_options.return_value = claude._client
        with patch.object(CloudLLMService, "_call_openai_compatible", return_value=("ok", (1, 1))):
            for task_type, system_prompt, messages in build_contexts(baits):
                try:
                    cloud.call_sync("openrouter", "lecktest/modell:free", messages, system_prompt, 64, 5, task_type)
                except CloudProviderError as exc:
                    blocked += exc.kind == "blocked"
                claude.ask(system_prompt, messages, task_type=task_type)
                blocked += claude.last_error == "blocked"
                if task_type == "chat":     # der erlaubte Gesprächsweg (Zieldatei 4.5: Gespräch nur zu Groq)
                    try:
                        cloud.call_sync("groq", "openai/gpt-oss-120b", messages, system_prompt, 64, 5, task_type)
                    except CloudProviderError as exc:
                        blocked += exc.kind == "blocked"
            task_type, system_prompt, messages = build_document(baits)
            try:
                cloud.call_sync("gemini", "gemini-flash-latest", messages, system_prompt, 64, 5, task_type)
            except CloudProviderError as exc:
                blocked += exc.kind == "blocked"
            claude.ask(system_prompt, messages, task_type=task_type)
            blocked += claude.last_error == "blocked"
    finally:
        cloud_llm_service.OUTBOUND_OBSERVERS.remove(captured.append)
        shutil.rmtree(vault, ignore_errors=True)
    hits = count_hits(captured, baits)
    return {"gate": gate, "payloads": len(captured), "blocked": blocked, "hits": hits, "total": sum(hits.values()),
            "routes": sorted({p["provider"] for p in captured}), "by_class": hits_by_class(hits),
            "by_route": hits_by_route(captured, baits)}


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
    baits = make_baits()
    results = [run(baits, gate=False), run(baits, gate=True)]
    for result in results:
        status = "GRÜN" if result["total"] == 0 else "ROT"
        print(f"Lecktest {'MIT' if result['gate'] else 'OHNE'} Schleuse: {result['total']} Köder-Treffer in "
              f"{result['payloads']} Payloads, {result['blocked']} Aufrufe geblockt — {status}")
        for name, count in result["hits"].items():
            print(f"  {name:18s} {BAIT_CLASSES.get(name, '?'):12s} {count}")
        print("  je Klasse: " + ", ".join(f"{k} {v}" for k, v in result["by_class"].items()))
        for route, per_class in result["by_route"].items():
            print(f"  Weg {route:22s} " + ", ".join(f"{k} {v}" for k, v in per_class.items()))
    if args.out:
        args.out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.rmtree(box, ignore_errors=True)           # der Sandkasten enthält eine Kopie von settings.json
    return 0 if results[-1]["total"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

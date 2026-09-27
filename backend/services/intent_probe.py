"""
IntentProbe — Rauchtest für einen von der Selbstentwicklung ergänzten Intent
(4.2a, 2026-09-27).

Die Testsuite im Worktree beweist nur, dass nichts Bestehendes kaputtgeht —
kein Test ruft den neuen Handler auf, und ob die Stichwörter im fertigen Code
noch die Anfragen treffen, aus denen der Intent entstand, prüft sie auch nicht
(der Codegen kann sie verändert haben). Das hier prüft genau das:

1. Erkennung: mindestens die Hälfte dieser Anfragen landet über
   classify_intent() beim neuen Intent (gleiche Regel wie beim Vorschlag, C1).
2. Keine fremden Anfragen: keine andere Anfrage des Nutzers, die mit der
   Gruppe nichts außer dem Stichwort teilt, landet dort (gleiche Regel wie
   „zu allgemein“ beim Vorschlag).
3. Probelauf: handle_<intent>() läuft für bis zu MAX_HANDLER_RUNS Beispiele
   mit nachgebildeten Diensten (Sprachmodell, Web-Recherche, PC-Steuerung …)
   ohne Exception und liefert Text ohne Platzhalter.

Läuft als eigener Prozess IM WORKTREE (SelfTestService.run_intent_probe,
cwd = Worktree), damit `backend.*` gegen den KANDIDATEN-Code auflöst. Im
Prozess-Modus ist das Netzwerk gesperrt und alle Log-/Zustandsdateien gehen
in ein Temp-Verzeichnis — vor der Genehmigung verlässt nichts den Rechner und
nichts landet in echten Dateien (Regel ④). `uses` nennt die Dienste, die der
Handler tatsächlich aufgerufen hat; die Telegram-Nachricht zeigt das als
Ergebnis, nicht als Code.
"""
from __future__ import annotations

import importlib
import json
import sys
import tempfile
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

MAX_HANDLER_RUNS = 3
PROBE_TEXT = "Ergebnis aus dem Probelauf."

# Orchestrator-Attribut -> was der Nutzer darunter versteht
SERVICE_LABELS = {
    "router": "Sprachmodell",
    "web_research_agent": "Web-Recherche",
    "windows_agent": "PC-Steuerung",
    "control_service": "PC-Steuerung",
    "memory": "Notizen/Gedächtnis",
    "vision_service": "Bildschirm-Analyse",
    "image_gen_service": "Bild-Generierung",
    "learn_agent": "Lern-Modus",
    "goal_agent": "Ziele",
    "fugu": "Mehr-Modell-Denken",
}

# Wie conftest._REDIRECTED_FILES: jede Datei, in die ein Handler über ein Modul schreiben könnte.
_SANDBOXED_FILES = (
    ("backend.services.config", "SETTINGS_PATH", "settings.json"),
    ("backend.services.self_optimize", "INTERACTIONS_PATH", "interactions.json"),
    ("backend.services.self_optimize", "OPTIMIZE_QUEUE_PATH", "optimize_queue.json"),
    ("backend.services.token_log", "TOKENS_PATH", "tokens.json"),
    ("backend.services.budget_guard", "STATE_PATH", "budget_state.json"),
    ("backend.services.self_test_service", "SELF_TESTS_LOG_PATH", "self_tests.json"),
    ("backend.services.builder_service", "GRAPH_STATE_PATH", "builder_graph.json"),
    ("backend.services.fugu_router", "STATE_PATH", "fugu_router.json"),
)


def block_network() -> None:
    """Jeder Verbindungsversuch (auch DNS) scheitert mit OSError — nur im eigenen Prozess."""
    import socket

    def refuse(*args, **kwargs):
        raise OSError("Netzwerk ist im Rauchtest gesperrt")

    socket.socket.connect = refuse
    socket.socket.connect_ex = refuse
    socket.create_connection = refuse
    socket.getaddrinfo = refuse


def sandbox_files(folder: Path) -> None:
    for module_name, attribute, filename in _SANDBOXED_FILES:
        try:
            module = importlib.import_module(module_name)
        except Exception:  # noqa: BLE001 — ein optionales Modul fehlt: dann schreibt es auch nichts
            continue
        if hasattr(module, attribute):
            setattr(module, attribute, folder / filename)


def _services() -> dict[str, MagicMock]:
    router = MagicMock(name="router")
    router.ask.return_value = {"text": PROBE_TEXT, "source": "probe"}
    research = MagicMock(name="web_research_agent")
    research.research.return_value = PROBE_TEXT
    research.youtube_research.return_value = PROBE_TEXT
    services = {name: MagicMock(name=name) for name in SERVICE_LABELS}
    services["router"] = router
    services["web_research_agent"] = research
    return services


def _reply_text(reply: Any) -> str:
    if isinstance(reply, str):
        return reply
    if isinstance(reply, dict):
        return " ".join(str(reply.get(key) or "") for key in ("chat", "speech") if isinstance(reply.get(key), str))
    return ""


def _hijacked(text: str, keywords: list[str], group_words: set[str], keyword_hit, request_words) -> bool:
    """Trifft der Intent eine fremde Anfrage, die mit der Gruppe nichts außer dem Stichwort teilt?
    Eine knapp nicht gruppierte Schwester-Frage („Wie ist der Rheinpegel in Köln?“ teilt „köln“) zählt
    nicht — genau wie bei self_optimize._describe_new_intent."""
    lowered = text.lower()
    hits = [k for k in keywords if keyword_hit(k, lowered)]
    keyword_words: set[str] = set()
    for keyword in hits:
        keyword_words |= request_words(keyword.replace("+", " "))
    return not ((request_words(text) & group_words) - keyword_words)


def probe(intent: str, examples: list[str], others: list[str] | None = None) -> dict[str, Any]:
    """Nie eine Exception: jedes Problem steht in `problems`, `ok` ist dann False."""
    result: dict[str, Any] = {"ok": False, "intent": intent, "problems": [], "uses": []}
    problems: list[str] = result["problems"]
    try:
        from backend.agents import orchestrator as orch_module
        from backend.services.code_gen_service import _PLACEHOLDER_MARKERS
        from backend.services.self_optimize import _request_words
    except Exception as exc:  # noqa: BLE001 — z.B. Syntaxfehler im Kandidaten
        problems.append(f"Kandidaten-Code lässt sich nicht laden: {exc}")
        return result

    keywords = orch_module.INTENT_KEYWORDS.get(intent)
    if not keywords:
        problems.append(f"INTENT_KEYWORDS hat keinen Eintrag „{intent}“")
        return result
    result["keywords"] = list(keywords)
    handler = getattr(orch_module.Orchestrator, f"handle_{intent}", None)
    if not callable(handler):
        problems.append(f"Die Klasse Orchestrator hat keine Methode handle_{intent}")

    examples = [text for text in examples if str(text).strip()]
    routed = {text: orch_module.classify_intent(text) for text in examples}
    matched = [text for text, got in routed.items() if got == intent]
    result["examples_matched"] = f"{len(matched)}/{len(examples)}"
    if not matched or len(matched) * 2 < len(examples):
        missed = [f"„{text}“ → {got}" for text, got in routed.items() if got != intent][:3]
        problems.append(f"erkennt nur {len(matched)} von {len(examples)} Beispiel-Anfragen ({'; '.join(missed)})")

    group_words = _request_words(" ".join(examples))
    foreign = [text for text in (others or []) if str(text).strip() and text not in routed]
    hijacked = [text for text in foreign
                if orch_module.classify_intent(text) == intent
                and _hijacked(text, keywords, group_words, orch_module.keyword_hit, _request_words)]
    result["foreign_checked"] = len(foreign)
    result["foreign_hijacked"] = hijacked[:5]
    if hijacked:
        problems.append(f"fängt {len(hijacked)} fremde Anfrage(n) ab, z.B. „{hijacked[0]}“")

    if callable(handler):
        services = _services()
        orch = orch_module.Orchestrator(
            services["router"], services["memory"], services["windows_agent"],
            control_service=services["control_service"], vision_service=services["vision_service"],
            image_gen_service=services["image_gen_service"], web_research_agent=services["web_research_agent"],
            learn_agent=services["learn_agent"], decision_engine=None, goal_agent=services["goal_agent"],
            fugu_coordinator=services["fugu"],
        )
        for text in (matched or examples)[:MAX_HANDLER_RUNS]:
            try:
                reply = getattr(orch, f"handle_{intent}")(text)
            except Exception as exc:  # noqa: BLE001 — genau das soll der Rauchtest finden
                problems.append(f"handle_{intent} bricht ab bei „{text}“: {type(exc).__name__}: {exc}")
                break
            reply_text = _reply_text(reply).strip()
            if not reply_text:
                problems.append(f"handle_{intent} liefert keinen Text (sondern {type(reply).__name__})")
                break
            marker = next((m for m in _PLACEHOLDER_MARKERS if m in reply_text.lower() and m != "mock"), None)
            if marker:
                problems.append(f"Antwort enthält einen Platzhalter („{marker}“): {reply_text[:120]}")
                break
        result["uses"] = sorted({label for name, label in SERVICE_LABELS.items() if services[name].mock_calls})

    result["ok"] = not problems
    return result


def main() -> int:
    """Prozess-Modus: Auftrag als JSON auf stdin, Ergebnis als letzte Zeile JSON auf stdout."""
    try:
        spec = json.loads(sys.stdin.read() or "{}")
    except json.JSONDecodeError as exc:
        print(json.dumps({"ok": False, "problems": [f"ungültiger Auftrag: {exc}"], "uses": []}))
        return 2
    block_network()
    with tempfile.TemporaryDirectory(prefix="trinity-probe-") as folder:
        sandbox_files(Path(folder))
        result = probe(str(spec.get("intent") or ""), list(spec.get("examples") or []), list(spec.get("others") or []))
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())

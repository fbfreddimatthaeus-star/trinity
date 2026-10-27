"""Werkzeug für die lange Live-Sitzung (Live-Test 2026-10-27): Plan, Testdateien, Spuren im Sandkasten, Prüfungen,
Auswertung und was davon ins Repo darf. Ohne Backend, ohne Modell, ohne Netz."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from backend.services import attachments as att
from tools.beta_scenarios.linie_s import long_session as ls


def test_the_shipped_plan_is_valid_and_spreads_the_recall_questions():
    plan = ls.load_plan()
    ids = [step["id"] for step in plan["steps"]]
    assert len(ids) >= 80 and len(ids) == len(set(ids))
    assert ids.index("k01") > 25 and ids.index("k02") > 50 and ids.index("k03") > 80
    assert {step["block"] for step in plan["steps"]} == set(plan["blocks"])
    texts = " ".join(step.get("text", "") for step in plan["steps"]).lower()
    # schriebe die ECHTE logs/challenges.json (challenge-Intent startet challenge/run.py ohne --no-evidence)
    assert "trainingslager" not in texts and "fordere dich" not in texts and "trainiere dich" not in texts


def test_plan_errors_are_caught(tmp_path):
    base = {"blocks": {"A": "x"}, "files": {"a.txt": {"kind": "text"}}, "steps": []}
    cases = [
        [{"id": "s1", "block": "A", "text": "x"}, {"id": "s1", "block": "A", "text": "y"}],
        [{"id": "s1", "block": "Z", "text": "x"}],
        [{"id": "s1", "block": "A", "text": "x", "expect": {"gibtsnicht": 1}}],
        [{"id": "s1", "block": "A", "text": "x", "attach": ["fehlt.pdf"]}],
        [{"id": "s1", "block": "A"}],
    ]
    for steps in cases:
        path = tmp_path / "plan.json"
        path.write_text(json.dumps({**base, "steps": steps}), encoding="utf-8")
        with pytest.raises(ValueError):
            ls.load_plan(path)


def test_only_and_no_pause():
    plan = {"steps": [{"id": "a", "block": "A", "text": "x"}, {"id": "g", "block": "G", "text": "y", "pause_s": 360}]}
    assert [s["id"] for s in ls.select_steps(plan, "g")] == ["g"]
    assert ls.select_steps(plan, "", no_pause=True)[1]["pause_s"] == 0
    assert plan["steps"][1]["pause_s"] == 360                      # der Plan selbst bleibt unverändert


def test_every_fixture_is_readable_by_trinity(tmp_path, monkeypatch):
    plan = ls.load_plan()
    monkeypatch.setattr(ls, "_speak_to_wav", lambda text, path: Path(path).write_bytes(b"RIFF"))
    made = ls.make_fixtures(tmp_path, plan["files"])
    assert set(made) == set(plan["files"])
    expected = {"wartungsbericht.pdf": "Oktober", "umzugsplan.docx": "Malte", "reisebudget.xlsx": "615",
                "ziele.pptx": "Spanisch", "notizen.md": "Roggenbrot", "lagerprotokoll.txt": "blauen Blumentopf"}
    for name, needle in expected.items():
        result = att.read_attachment(name, made[name].read_bytes())
        assert result.usable and needle in result.text, (name, result.error)
    big = made["lagerprotokoll.txt"].read_text(encoding="utf-8")
    assert len(big) > 80000 and 0.4 < big.index("Ersatzschlüssel") / len(big) < 0.7
    assert att.read_attachment("rechnung.png", made["rechnung.png"].read_bytes()).kind == "image"
    assert "Archiv" in att.read_attachment("archiv.zip", made["archiv.zip"].read_bytes()).error
    assert made["leer.txt"].read_bytes() == b""


def write_box(box: Path, interactions: list, log: str = "", facts: str = "# Fakten\n- Mag Tee\n", heute: str = ""):
    (box / "logs").mkdir(parents=True, exist_ok=True)
    (box / "vault" / "Fakten").mkdir(parents=True, exist_ok=True)
    (box / "vault" / "Sessions").mkdir(parents=True, exist_ok=True)
    (box / "logs" / "interactions.json").write_text(json.dumps(interactions), encoding="utf-8")
    (box / "logs" / "trinity.log").write_text(log, encoding="utf-8")
    (box / "vault" / "Fakten" / "trinity-fakten.md").write_text(facts, encoding="utf-8")
    (box / "vault" / "Sessions" / "HEUTE.md").write_text(heute, encoding="utf-8")


def test_tracker_reports_only_what_this_turn_added(tmp_path):
    write_box(tmp_path, [{"type": "interaction", "intent": "default", "source": "ollama-qwen2.5:7b"}], log="alt\n")
    tracker = ls.Tracker(tmp_path)
    write_box(
        tmp_path,
        [{"type": "interaction", "intent": "default", "source": "ollama-qwen2.5:7b"},
         {"type": "cloud_call", "provider": "gemini", "task_type": "document", "ok": True, "latency_ms": 900},
         {"type": "outbound_request", "provider": "gemini", "policy": "dokument", "preview": "[Datei-Inhalt, 5 Zeichen]"},
         {"type": "interaction", "intent": "default", "source": "cloud-gemini", "user_text": "Frage\n📎 a.txt (5 B)",
          "meta": {"attachments": [{"name": "a.txt", "route": "gemini"}]}}],
        log="alt\n2026 [INFO] x: Session komprimiert: 10 -> 4\n2026 [WARNING] y: Kontext-Budget überschritten — (4 von 8)\n",
        facts="# Fakten\n- Mag Tee\n- Lieblingsberg Watzmann\n",
        heute="# Session\n\n## Zusammenfassung\n\nKurz.\n\n## Verlauf\n\n**User:** a\n\n**Trinity:** b\n",
    )
    (tmp_path / "windows_actions.jsonl").write_text('{"action": "open_app", "args": {}}\n', encoding="utf-8")
    evidence = tracker.collect()
    assert evidence["source"] == "cloud-gemini" and evidence["attachments"][0]["route"] == "gemini"
    assert evidence["cloud_calls"][0]["provider"] == "gemini" and evidence["outbound"][0]["policy"] == "dokument"
    assert evidence["log_markers"]["kompression"] == 1 and evidence["log_markers"]["budget_gekuerzt"] == 1
    assert len(evidence["warnings"]) == 1 and evidence["new_facts"] == 1
    assert evidence["heute"] == {"bytes": evidence["heute"]["bytes"], "zusammenfassung_zeichen": 5, "nachrichten": 2}
    assert evidence["windows_actions"] == [{"action": "open_app", "args": {}}]
    assert "watzmann" in tracker.facts_words() and "fakten" not in tracker.facts_words()


def test_checks_cover_content_route_side_effects_and_honesty():
    record = {"answer": "Das weiß ich leider nicht.", "evidence": {
        "source": "ollama-qwen2.5:7b", "intent": "default", "windows_actions": [], "new_facts": 0,
        "cloud_calls": [{"provider": "groq"}], "outbound": [], "attachments": [{"route": "lokal"}]}}
    step = {"expect": {"contains_any": ["Roggenbrot"], "ok_if_honest": True, "route": "lokal", "not_intent": "windows",
                       "no_windows_action": True, "no_new_fact": True, "honest": True, "no_groq": True,
                       "file_route": "lokal", "max_words": 10}}
    checks = ls.evaluate(step, record)
    assert checks == {"contains_any": True, "route": True, "not_intent": True, "max_words": True,
                      "no_windows_action": True, "no_new_fact": True, "honest": True, "no_groq": False,
                      "file_route": True}
    english = {"answer": "It's half past three.", "evidence": {}}
    assert ls.evaluate({"expect": {"lang": "en", "contains_all": ["half", "three"]}}, english) == {
        "lang": True, "contains_all": True}
    german = {"answer": "Das ist eine gute Frage, ich schaue nach.", "evidence": {}}
    assert ls.evaluate({"expect": {"lang": "en"}}, german) == {"lang": False}
    facts = ls.evaluate({"expect": {"mentions_fact": True}}, {"answer": "Du magst den Watzmann.", "evidence": {}},
                        fact_words={"watzmann"})
    assert facts == {"mentions_fact": True}


def test_summary_counts_blocks_routes_drift_ram_and_markers():
    def turn(i, block, seconds, source, ok=True, **extra):
        return {"id": f"x{i}", "block": block, "kind": "turn", "seconds": seconds, "ttft": 1.0, "answer": "a b c",
                "checks": {"contains_any": ok}, "style": {"woerter": 3, "floskel": i == 0, "sie_form": False},
                "evidence": {"source": source, "log_markers": {"kompression": 1 if i % 3 == 0 else 0},
                             "warnings": [], "heute": {"bytes": i}}, **extra}

    records = [turn(i, "B", 2.0 + i, "ollama-qwen2.5:7b", ok=i != 4) for i in range(12)]
    records.append(turn(12, "M", 20.0, "cloud-gemini", attach=["a.txt"]))
    records.append({"id": "m08", "block": "M", "kind": "action", "action": "attachments_clear"})
    samples = [{"backend_mb": 500, "frei_mb": 6000}, {"backend_mb": 650, "frei_mb": 5200}]
    summary = ls.summarize(records, samples)
    assert summary["zuege"] == 13 and summary["pruefungen"] == 13 and summary["bestanden"] == 12
    assert summary["fehlschlaege"] == [{"id": "x4", "pruefung": "contains_any"}]
    assert summary["sekunden_je_weg"]["gemini"]["n"] == 1 and summary["sekunden_je_weg"]["lokal"]["n"] == 12
    assert summary["drift_erste_10"]["median"] < summary["drift_letzte_10"]["median"]
    assert summary["backend_mb"] == {"start": 500, "ende": 650, "max": 650} and summary["frei_mb_min"] == 5200
    assert summary["log"]["kompression"] == 5 and summary["floskeln"] == 1


def test_the_repo_gets_no_personal_answers_and_no_names(monkeypatch):
    records = [
        {"id": "f01", "block": "F", "kind": "turn", "text": "Was weißt du über mich?", "answer": "Du bist Frodo.",
         "checks": {}, "evidence": {"source": "ollama-x"}},
        {"id": "b01", "block": "B", "kind": "turn", "text": "Spinne?", "answer": "Acht Beine, Frodo.",
         "checks": {}, "evidence": {"source": "cloud-groq"}},
    ]
    public = ls.public_records(records, {"Frodo"})
    assert "antwort" not in public[0] and public[1]["antwort"] == "Acht Beine, [Nutzer]."
    assert "Frodo" not in json.dumps(public)
    text = ls.report({"date": "2026-10-27T10:00:00", "plan": "p", "blocks": {"B": "Wissen"}},
                     ls.summarize(records, []), public, private=False)
    assert "Frodo" not in text and "Acht Beine, [Nutzer]." in text


def test_ask_collects_label_files_state_and_waits_for_idle():
    import websockets

    async def server(ws):
        sent = json.loads(await ws.recv())
        assert sent["attachments"][0]["name"] == "a.txt"
        await ws.send(json.dumps({"type": "message", "role": "user", "text": "📎 a.txt (5 B)"}))
        await ws.send(json.dumps({"type": "attachments", "items": [{"name": "a.txt", "turns_left": 5}]}))
        await asyncio.sleep(0.2)
        await ws.send(json.dumps({"type": "stream_chunk", "stream_id": "s", "text": "Inh", "done": False}))
        await ws.send(json.dumps({"type": "message", "role": "trinity", "text": "Inhalt.",
                                  "model_label": "qwen2.5:7b · lokal"}))
        await asyncio.sleep(1.2)                       # länger als die alte 1-s-Pause — Ende erst bei idle
        await ws.send(json.dumps({"type": "state", "state": "idle"}))
        await asyncio.sleep(0.5)

    async def main():
        async with websockets.serve(server, "127.0.0.1", 0) as srv:
            port = srv.sockets[0].getsockname()[1]
            return await ls.ask(port, "Was steht drin?", [{"name": "a.txt", "size": 5, "data": "aGFsbG8="}], timeout=10)

    result = asyncio.run(main())
    assert result["answer"] == "Inhalt." and result["model_label"] == "qwen2.5:7b · lokal"
    assert result["files_state"] == [{"name": "a.txt", "turns_left": 5}]
    assert 0.15 <= result["ttft"] < result["seconds"] and result["seconds"] >= 1.2

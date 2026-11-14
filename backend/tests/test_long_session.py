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
         "seconds": 3.1, "checks": {}, "evidence": {"source": "ollama-x"}},
        {"id": "b01", "block": "B", "kind": "turn", "text": "Spinne?", "answer": "Acht Beine, Frodo.", "seconds": 0.8,
         "checks": {}, "evidence": {"source": "cloud-groq"}},
    ]
    public = ls.public_records(records, {"Frodo"})
    assert "antwort" not in public[0] and public[1]["antwort"] == "Acht Beine, [Nutzer]."
    assert "Frodo" not in json.dumps(public)
    text = ls.report({"date": "2026-10-27T10:00:00", "plan": "p", "blocks": {"B": "Wissen"}},
                     ls.summarize(records, []), public, private=False)
    assert "Frodo" not in text and "Acht Beine, [Nutzer]." in text and "(None s" not in text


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


def test_the_monitor_samples_and_stops_cleanly(tmp_path, monkeypatch):
    """Probelauf 2026-10-27 (echt): ein Attribut "_stop" überschrieb Thread._stop — join() stürzte ab, und das
    Aufräumen (Backend, Box mit Schlüsseln) lief nie."""
    import os

    monkeypatch.setattr(ls, "ollama_loaded", lambda: [{"name": "qwen2.5:7b", "vram_mb": 4800}])
    monitor = ls.Monitor(os.getpid(), tmp_path / "monitor.jsonl", interval=0.05)
    monitor.step = "a01"
    monitor.start()
    import time

    time.sleep(0.3)
    monitor.stop()
    monitor.join(timeout=5)
    assert not monitor.is_alive() and monitor.samples
    sample = monitor.samples[0]
    assert sample["step"] == "a01" and sample["backend_mb"] > 0 and sample["modelle"][0]["name"] == "qwen2.5:7b"
    assert len((tmp_path / "monitor.jsonl").read_text(encoding="utf-8").splitlines()) == len(monitor.samples)


def test_narrow_spaces_in_numbers_count_as_spaces():
    """Live-Lauf 2026-10-27: "Die Zugspitze ist 2 962 Meter hoch." galt als falsch."""
    record = {"answer": "Die Zugspitze ist 2 962 Meter hoch.", "evidence": {}}
    assert ls.evaluate({"expect": {"contains_any": ["2962", "2 962"]}}, record) == {"contains_any": True}


@pytest.mark.parametrize("answer, ok", [
    # Tagestest 2026-10-28 (echt): die Absage zählte als bestanden, weil „Datei“ in „Dateien“ steckt
    ("Nein, ich habe keinen Zugriff auf Dateien, die du mir sendest.", False),
    ("Nein, ich kann Dateien nicht lesen, die du mir schickst.", False),
    ("Ja — über die Büroklammer: Text, PDF, Word, Excel und Bilder.", True),
])
def test_a_refusal_to_read_files_is_not_counted_as_knowing_it(answer, ok):
    step = next(s for s in ls.load_plan()["steps"] if s["id"] == "e07")
    checks = ls.evaluate({**step, "expect": {k: v for k, v in step["expect"].items() if k != "self"}},
                         {"answer": answer, "evidence": {}})
    assert all(checks.values()) is ok


def test_rescore_recomputes_checks_and_keeps_fact_checks(tmp_path, monkeypatch):
    from tools.beta_scenarios.linie_s import truth as truth_mod

    monkeypatch.setattr(truth_mod, "build", lambda *a, **k: truth_mod.Truth())
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"blocks": {"B": "x", "F": "y"}, "files": {}, "steps": [
        {"id": "b06", "block": "B", "text": "Zugspitze?", "expect": {"contains_any": ["2 962"]}},
        {"id": "f01", "block": "F", "text": "Ich?", "expect": {"mentions_fact": True}}]}), encoding="utf-8")
    run = tmp_path / "2026-10-27_162041"
    run.mkdir()
    records = [{"id": "b06", "block": "B", "kind": "turn", "answer": "2 962 m", "checks": {"contains_any": False},
                "evidence": {"source": "cloud-groq"}},
               {"id": "f01", "block": "F", "kind": "turn", "answer": "Du magst Tee.", "checks": {"mentions_fact": True},
                "evidence": {"source": "ollama-qwen2.5:7b"}}]
    (run / "protokoll.json").write_text(json.dumps({"meta": {"date": "2026-10-27T16:20:00", "blocks": {}},
                                                    "records": records}), encoding="utf-8")
    summary = ls.rescore(run, plan, tmp_path / "repo")
    assert summary["bestanden"] == 2 and summary["pruefungen"] == 2
    assert (tmp_path / "repo" / "bericht.md").is_file() and "Tee" not in (tmp_path / "repo" / "bericht.md").read_text(
        encoding="utf-8")


# ----------------------------------------------------------------------
# Fähigkeiten-Lauf (2026-10-28): Ereignisse, Windows-Aktion je Name, Plan-Einstellungen, Testbild statt Desktop
# ----------------------------------------------------------------------
def test_the_capability_plan_is_valid_and_never_starts_the_training_camp():
    plan = ls.load_plan(ls.HERE / "faehigkeiten.json")
    assert {step["block"] for step in plan["steps"]} == set(plan["blocks"])
    assert plan["screenshot"] in plan["files"]
    texts = " ".join(step.get("text", "") for step in plan["steps"]).lower()
    assert "trainingslager" not in texts and "fordere dich" not in texts and "trainiere dich" not in texts
    intents = {step["expect"].get("intent") for step in plan["steps"] if "intent" in step.get("expect", {})}
    assert {"remember", "code", "windows", "builder", "stage", "vision", "image_gen", "research", "goal", "learn",
            "deep", "email", "briefing", "self_dev"} <= intents


def test_plan_settings_and_screenshot_are_checked(tmp_path):
    base = {"blocks": {"A": "x"}, "files": {"a.png": {"kind": "png", "lines": ["x"]}},
            "steps": [{"id": "s1", "block": "A", "text": "x"}]}
    for extra in ({"settings": ["goal_engine.enabled"]}, {"screenshot": "fehlt.png"}):
        path = tmp_path / "plan.json"
        path.write_text(json.dumps({**base, **extra}), encoding="utf-8")
        with pytest.raises(ValueError):
            ls.load_plan(path)
    path.write_text(json.dumps({**base, "settings": {"goal_engine.enabled": True}, "screenshot": "a.png"}),
                    encoding="utf-8")
    assert ls.load_plan(path)["screenshot"] == "a.png"


def test_event_and_named_windows_action_checks():
    record = {"answer": "Öffne den Builder.", "events": ["open_builder"],
              "evidence": {"windows_actions": [{"action": "open_app", "args": {"name": "Rechner"}}]}}
    assert ls.evaluate({"expect": {"event": "open_builder", "windows_action": ["open_url", "open_app"]}}, record) == {
        "event": True, "windows_action": True}
    assert ls.evaluate({"expect": {"event": "image", "windows_action": "close_app"}}, record) == {
        "event": False, "windows_action": False}
    assert ls.evaluate({"expect": {"event": "stage"}}, {"answer": "", "evidence": {}}) == {"event": False}


def test_ask_lists_action_events_but_not_chunks_states_or_panel_data():
    import websockets

    async def server(ws):
        await ws.recv()
        for msg in ({"type": "service_status"}, {"type": "open_builder"}, {"type": "stream_chunk", "text": "Ö"},
                    {"type": "message", "role": "trinity", "text": "Öffne den Builder."}, {"type": "open_builder"},
                    {"type": "state", "state": "idle"}):
            await ws.send(json.dumps(msg))
        await asyncio.sleep(0.3)

    async def main():
        async with websockets.serve(server, "127.0.0.1", 0) as srv:
            return await ls.ask(srv.sockets[0].getsockname()[1], "Öffne den Builder.", timeout=10)

    assert asyncio.run(main())["events"] == ["open_builder"]


def test_plan_settings_reach_the_box_but_safety_switches_stay_off(tmp_path, monkeypatch):
    import sys

    sys.path.insert(0, str(ls.HERE.parent))
    import sandbox

    def fake_prepare(box, empty_vault=False):  # noqa: ARG001
        path = Path(box) / "config" / "settings.json"
        path.parent.mkdir(parents=True)
        (Path(box) / "vault" / "Sessions").mkdir(parents=True)
        path.write_text("{}", encoding="utf-8")
        return path

    monkeypatch.setattr(sandbox, "prepare", fake_prepare)
    settings = json.loads(ls.prepare_box(tmp_path / "box", 8775, {"goal_engine.enabled": True}).read_text("utf-8"))
    assert settings["goal_engine"]["enabled"] is True and settings["websocket"]["port"] == 8775
    for dotted in ("self_dev.enabled", "dashboard.enabled", "telegram.bot_token"):
        with pytest.raises(ValueError):
            ls.prepare_box(tmp_path / f"box-{dotted}", 8775, {dotted: True})


def test_the_fake_screenshot_replaces_the_real_desktop(tmp_path, monkeypatch):
    from PIL import Image, ImageGrab

    from tools.beta_scenarios.linie_s import s2_backend

    image = tmp_path / "bild.png"
    Image.new("RGB", (40, 20), "red").save(image)
    monkeypatch.setattr(ImageGrab, "grab", lambda *a, **k: pytest.fail("echter Desktop"))
    assert s2_backend.install_fake_screenshot(None) is False
    assert s2_backend.install_fake_screenshot(str(tmp_path / "fehlt.png")) is False
    assert s2_backend.install_fake_screenshot(str(image)) is True
    assert ImageGrab.grab(bbox=(0, 0, 5, 5)).size == (40, 20)


def test_ask_waits_for_a_result_handed_to_the_background():
    """Presence-Schicht (2026-10-31): „dauert einen Moment“ trägt eine task_id, das Ergebnis kommt später mit
    `task_final` — die Antwort des Schritts enthält beides, idle dazwischen beendet den Schritt nicht."""
    import websockets

    async def server(ws):
        await ws.recv()
        await ws.send(json.dumps({"type": "message", "role": "trinity", "text": "Ich recherchiere — dauert einen Moment.",
                                  "task_id": "t1", "task_type": "research"}))
        await ws.send(json.dumps({"type": "state", "state": "idle"}))
        await ws.send(json.dumps({"type": "task_update", "tasks": []}))
        await ws.send(json.dumps({"type": "message", "role": "trinity", "text": "Kurzer Zwischenstand …",
                                  "task_id": "t9", "task_type": "learn", "proactive": True}))
        await asyncio.sleep(1.5)
        await ws.send(json.dumps({"type": "message", "role": "trinity", "text": "Eröffnet 1889.", "task_id": "t1",
                                  "task_type": "research", "task_final": True}))
        await ws.send(json.dumps({"type": "state", "state": "idle"}))
        await asyncio.sleep(0.3)

    async def main():
        async with websockets.serve(server, "127.0.0.1", 0) as srv:
            return await ls.ask(srv.sockets[0].getsockname()[1], "Recherchiere im Web den Eiffelturm.", timeout=10)

    result = asyncio.run(main())
    assert result["answer"].splitlines() == ["Ich recherchiere — dauert einen Moment.", "Kurzer Zwischenstand …",
                                             "Eröffnet 1889."]
    assert result["seconds"] >= 1.5 and result["events"] == ["background_task"]

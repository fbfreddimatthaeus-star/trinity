"""Builder Projection System im Orchestrator (2026-10-29): Intent `project`, Direktbefehle, automatische Projektion."""
from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

import pytest

from backend.agents import orchestrator as orch
from backend.agents.orchestrator import (
    Orchestrator, classify_intent, dependency_graph_from_text, looks_like_document, parse_projection_command,
)
from backend.services import language
from backend.services.projection_service import ProjectionService

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@pytest.mark.parametrize("text,kind,subject", [
    ("Zeig mir ein Bild von dem Eiffelturm", "image", "Eiffelturm"),
    ("Zeig mir ein Foto vom Mond auf dem Display", "image", "Mond"),
    ("Projiziere ein Bild von Rom", "image", "Rom"),
    ("Zeig mir ein 3D-Modell von einem Elefanten", "model_3d", "Elefanten"),
    ("Öffne modell.glb", "model_3d", "modell.glb"),
    ("Zeig mir eine Statistik über die Einwohner von Berlin", "chart", "Einwohner von Berlin"),
    ("Statistik über Arbeitslosigkeit in Deutschland", "chart", "Arbeitslosigkeit in Deutschland"),
    ("Erstelle einen Graph für Montag 5, Dienstag 7, Mittwoch 3", "chart", "Montag 5, Dienstag 7, Mittwoch 3"),
    ("Visualisiere das", "chart", "das"),
    ("Zeichne den Ablauf des Voice Loops", "sketch", "Ablauf des Voice Loops"),
    ("Skizziere eine Mondrakete", "sketch", "Mondrakete"),
    ("Erstelle ein Diagramm für den Login-Ablauf", "sketch", "Login-Ablauf"),
    ("Zeichne mir eine Katze", "sketch", "Katze"),
    ("Zeig mir die Webseite heise.de", "screenshot", "heise.de"),
    ("Mach einen Screenshot von https://example.org", "screenshot", "https://example.org"),
    ("Zeig das auf dem Bildschirm", "last", ""),
    ("Projiziere das", "last", ""),
    ("Show me a picture of a lighthouse", "image", "lighthouse"),
])
def test_projection_commands(text, kind, subject):
    assert classify_intent(text) == "project"
    command = parse_projection_command(text)
    assert command["kind"] == kind and command["subject"] == subject


@pytest.mark.parametrize("text,intent", [
    ("Zeichne mir ein Bild von einem Sonnenuntergang", "image_gen"),     # Bild-Generierung bleibt
    ("Generiere ein Bild von einem roten Apfel auf einem Holztisch.", "image_gen"),
    ("Draw me a picture of a cat", "image_gen"),
    ("Wie zeichne ich einen Kreis in Python?", "chat"),                   # Wissensfragen bleiben Gespräch
    ("Was ist ein 3D-Modell?", "chat"),
    ("Was steht auf der Karte?", "chat"),                                # Speisekarte, kein Kartenbefehl
    ("Zeig mir den Builder-Graph", "builder"),
    ("Zeig mir die Seite 3", "windows"),                                 # ohne Adresse kein Screenshot
    ("Zeig mir wikipedia.org auf Bildschirm 2", "windows"),            # 2026-11-28: kein stage-Intent mehr
    ("Projiziere https://example.org", "chat"),
    ("Zeig Paris auf der Karte", "chat"),                                 # Karten seit 2026-11-28 entfernt
    ("Show Berlin on the map", "chat"),
    ("Ich habe gestern eine Statistik über Arbeitslose gelesen", "chat"),
    ("Und wo ist er gestorben?", "chat"),
    ("Wo liegt der Ersatzschlüssel für das Gartenhaus?", "chat"),
    ("Zeig mir das Wetter in Berlin", "weather"),
    ("Öffne Spotify", "windows"),
])
def test_other_sentences_keep_their_intent(text, intent):
    assert classify_intent(text) == intent


def test_project_is_a_checked_builtin_intent():
    assert "project" in orch.BUILTIN_INTENTS and "project" in orch.INTENT_CHECK_ACTIONS
    keys = list(orch.INTENT_KEYWORDS)
    assert keys.index("project") < keys.index("builder") < keys.index("image_gen") < keys.index("windows")


def test_short_title_cuts_at_a_word_boundary():
    assert orch.short_title("Wie viele Beine hat eine Spinne?") == "Wie viele Beine hat eine Spinne"
    long = "Rechne bitte aus, wie viel 12 mal 3, 15 mal 4 und 20 mal 5 ist, und gib die Ergebnisse als Liste"
    assert orch.short_title(long) == "Rechne bitte aus, wie viel 12 mal 3, 15 mal 4 und 20 mal 5 ist, und …"
    assert orch.short_title("") == "" and orch.short_title("Zeile eins\nZeile zwei") == "Zeile eins"


def test_dependency_graph_and_document_detection():
    graph = dependency_graph_from_text("Ablauf: main.py → orchestrator.py → model_router.py")
    assert graph["edges"] == [{"from": "main.py", "to": "orchestrator.py"},
                              {"from": "orchestrator.py", "to": "model_router.py"}]
    assert dependency_graph_from_text("A -> B") is None
    code = "```python\nimport requests\nfrom backend.services import tts_service\n```"
    assert {e["to"] for e in dependency_graph_from_text(code, with_code=True)["edges"]} == {"requests", "backend.services"}
    assert looks_like_document("# Titel\nText")
    assert looks_like_document("- a\n- b\n- c\n- d")
    assert looks_like_document("x" * 900)
    assert not looks_like_document("Acht Beine.")


# ----------------------------------------------------------------------------
# handle_project
# ----------------------------------------------------------------------------
class Sent(list):
    def __call__(self, message):
        self.append(message)
        return True

    def shown(self):
        return [m for m in self if m.get("type") == "projection"]


def make(workspace=True, settings=None, **services):
    sent = Sent()
    projection = ProjectionService(settings or {}, send_fn=sent, has_workspace_fn=lambda: workspace,
                                   screenshot_fn=services.pop("screenshot_fn", None))
    o = Orchestrator(MagicMock(), MagicMock(), MagicMock(), projection_service=projection, **services)
    return o, projection, sent


def test_handle_project_without_service_or_workspace():
    o = Orchestrator(MagicMock(), MagicMock(), MagicMock())
    assert "ausgeschaltet" in o.handle_project("Skizziere eine Mondrakete")["chat"]
    o, _, sent = make(workspace=False)
    reply = o.handle_project("Skizziere eine Mondrakete")
    assert "Workspace ist gerade nicht offen" in reply["chat"] and reply["speech"] == reply["chat"] and not sent


def test_handle_project_chart_from_spoken_numbers():
    o, projection, sent = make()
    reply = o.handle_project("Erstelle einen Graph für Montag 5, Dienstag 7, Mittwoch 3")
    assert reply["chat"] == "Hier ist das Diagramm."
    chart = sent.shown()[-1]
    assert chart["content_type"] == "chart"
    assert [(r["label"], r["value"]) for r in chart["data"]["data"]["values"]] == [
        ("Montag", 5.0), ("Dienstag", 7.0), ("Mittwoch", 3.0)]


def test_handle_project_chart_from_last_answer_and_research():
    o, _, sent = make()
    assert "keine Zahlen" in o.handle_project("Visualisiere das")["chat"]
    o.remember_answer("- Berlin: 3,6 Mio.\n- Hamburg: 1,9 Mio.\n- München: 1,5 Mio.")
    assert "letzten Antwort" in o.handle_project("Visualisiere das")["chat"]
    assert sent.shown()[-1]["data"]["data"]["values"][0] == {"label": "Berlin", "value": 3_600_000.0}

    search = MagicMock()
    search.wikipedia_search.return_value = [{"title": "Großstadt", "url": "u"}]
    search.wikipedia_extract.return_value = "Berlin hat 3,6 Millionen Einwohner."
    sketch = MagicMock()
    sketch.chart_spec.return_value = {"mark": "bar", "title": "Städte", "data": {"values": [{"label": "B", "value": 1}]}}
    o, _, sent = make(web_research_agent=MagicMock(web_search=search), sketch_service=sketch)
    reply = o.handle_project("Zeig mir eine Statistik über Großstädte")
    assert "Wikipedia-Artikel „Großstadt“" in reply["chat"]
    assert sketch.chart_spec.call_args.args == ("Großstädte", {"text": "Berlin hat 3,6 Millionen Einwohner."})
    assert sent.shown()[-1]["caption"] == "Quelle: Wikipedia – Großstadt" and sent.shown()[-1]["title"] == "Städte"
    sketch.chart_spec.return_value = None
    assert "keine belastbaren Zahlen" in o.handle_project("Zeig mir eine Statistik über Großstädte")["chat"]


def test_handle_project_image_from_wikipedia_then_image_gen():
    search = MagicMock()
    search.wikipedia_image.return_value = {"title": "Eiffelturm", "bytes": PNG}
    o, _, sent = make(web_research_agent=MagicMock(web_search=search))
    reply = o.handle_project("Zeig mir ein Bild vom Eiffelturm")
    assert "aus der Wikipedia" in reply["chat"] and sent.shown()[-1]["caption"] == "Wikipedia · Eiffelturm"
    assert o.last_image.startswith("data:image/png")

    search.wikipedia_image.return_value = None
    generator = MagicMock(enabled=True)
    generator.generate.return_value = MagicMock(path=None, data_url="data:image/png;base64,iVBORw0KGgoAAAA=")
    o, _, sent = make(web_research_agent=MagicMock(web_search=search), image_gen_service=generator)
    o.projection_service._prepare_image = MagicMock(return_value="data:image/png;base64,AAAA")
    assert "generiert" in o.handle_project("Zeig mir ein Bild von einem Drachen")["chat"]
    o, _, _ = make(web_research_agent=MagicMock(web_search=search))
    assert "kein Bild gefunden" in o.handle_project("Zeig mir ein Bild von einem Drachen")["chat"]


def test_handle_project_model_sketch_screenshot(tmp_path, monkeypatch):
    import socket

    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: [(2, 1, 6, "", ("93.184.215.14", 0))])
    o, _, sent = make(screenshot_fn=lambda url: PNG, sketch_service=MagicMock(**{
        "sketch.return_value": '<svg viewBox="0 0 8 6"><rect width="1" height="1"/></svg>'}))
    # seit 2026-11-28 keine Sketchfab-Suche mehr: ein 3D-Modell braucht eine eigene Datei
    assert ".glb" in o.handle_project("Zeig mir ein 3D-Modell von einem Elefanten")["chat"]
    model = tmp_path / "auto.glb"
    model.write_bytes(b"glTF" + b"\x00" * 20)
    assert o.handle_project(f"Öffne {model}")["chat"] == "auto.glb liegt im Workspace."
    assert "finde ich nicht" in o.handle_project("Öffne gibtsnicht.glb")["chat"]
    assert o.handle_project("Skizziere eine Mondrakete")["chat"] == "Hier ist meine Skizze: Mondrakete."
    assert o.handle_project("Zeig mir die Webseite example.org")["chat"] == "Hier ist example.org."
    assert [m["content_type"] for m in sent.shown()] == ["model_3d", "sketch", "screenshot"]


def test_handle_project_failures_are_spoken_plainly():
    o, _, _ = make(sketch_service=MagicMock(**{"sketch.return_value": None}))
    assert "nicht gelungen" in o.handle_project("Skizziere eine Mondrakete")["chat"]
    o._project_chart = MagicMock(side_effect=RuntimeError("kaputt"))
    assert o.handle_project("Visualisiere das")["chat"] == "Das konnte ich gerade nicht in den Workspace bringen."


def test_handle_project_last_answer_or_image():
    o, _, sent = make()
    assert "nichts, was ich zeigen könnte" in o.handle_project("Zeig das auf dem Bildschirm")["chat"]
    o.remember_answer("Kurze Antwort.")
    assert o.handle_project("Zeig das auf dem Bildschirm")["chat"] == "Liegt im Workspace."
    assert sent.shown()[-1]["content_type"] == "markdown" and sent.shown()[-1]["data"] == "Kurze Antwort."
    o.remember_image("data:image/png;base64,iVBORw0KGgoAAAA=")
    o.projection_service._prepare_image = MagicMock(return_value="data:image/png;base64,AAAA")
    o.handle_project("Projiziere das")
    assert sent.shown()[-1]["content_type"] == "image"


def test_handle_project_answers_in_english():
    o, _, _ = make()
    o.turn_language = language.ENGLISH
    o.remember_answer("Short answer.")
    assert o.handle_project("Show that on the screen")["chat"] == "It's in the workspace."
    o, _, _ = make(workspace=False)
    o.turn_language = language.ENGLISH
    assert "workspace isn't open" in o.handle_project("Show that on the screen")["chat"]


# ----------------------------------------------------------------------------
# _auto_project
# ----------------------------------------------------------------------------
TABLE = ("| Land | Einwohner (Mio.) |\n|---|---|\n| Deutschland | 84,4 |\n| Frankreich | 68,2 |\n"
         "| Italien | 58,9 |\n")


def auto(o, text, **context):
    return asyncio.run(o._auto_project(text, context))


def test_auto_project_chart_first_document_queued():
    o, projection, sent = make()
    assert auto(o, TABLE, user_text="Wie viele Einwohner haben die größten EU-Länder?") == ["chart", "markdown"]
    assert sent.shown()[0]["content_type"] == "chart" and sent.shown()[0]["title"] == "Einwohner (Mio.)"
    assert [i["content_type"] for i in projection.get_queue()] == ["markdown"]
    projection.shutdown()


def test_auto_project_shows_no_maps_any_more():
    """Seit 2026-11-28 (Ambient Display entfernt) gibt es keine Karten: Ortsantworten projizieren nichts."""
    o, _, sent = make()
    assert auto(o, "Bamberg liegt in Oberfranken, Bayern.", user_text="Wo liegt Bamberg?") == []
    assert auto(o, "Koordinaten: 48.14° N, 11.58° E") == [] and not sent


def test_auto_project_code_graph_and_images():
    o, projection, sent = make()
    answer = "So hängt es zusammen: main.py → orchestrator.py → model_router.py → local_llm_service.py"
    assert auto(o, answer, user_text="Wie sind die Abhängigkeiten?") == ["code_graph"]
    o.projection_service._prepare_image = MagicMock(return_value="data:image/png;base64,AAAA")
    assert auto(o, "Auf dem Bild ist ein Hund.", images=["AAAA"], file_name="hund.png", source="file")[0] == "image"
    projection.shutdown()


def test_auto_project_does_nothing_without_workspace_or_when_switched_off():
    o, _, sent = make(workspace=False)
    assert auto(o, TABLE) == []
    o, _, sent = make(settings={"projection": {"auto": False}})
    assert auto(o, TABLE) == [] and not sent
    assert auto(o, "Acht Beine.", user_text="Wie viele Beine hat eine Spinne?") == []


def test_auto_project_never_raises():
    o, projection, _ = make()
    projection.project = MagicMock(side_effect=RuntimeError("kaputt"))
    assert auto(o, TABLE) == []

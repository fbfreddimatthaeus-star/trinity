"""Wetter über Open-Meteo (Nutzer-Entscheidung 2026-10-29) und das Briefing ohne Gmail — ohne Netz (requests gemockt)."""
from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent
from backend.services import language
from backend.services.weather_service import WeatherService, parse_day, parse_place, weather_problem

THURSDAY = date(2026, 10, 29)
FORECAST = {
    "current": {"temperature_2m": 9.4, "weather_code": 61, "wind_speed_10m": 12},
    "daily": {
        "time": [f"2026-10-{d}" for d in (29, 30, 31)] + ["2026-11-01", "2026-11-02", "2026-11-03", "2026-11-04"],
        "weather_code": [61, 3, 0, 80, 2, 2, 2],
        "temperature_2m_max": [11.2, 13.6, 15.0, 12.0, 10, 10, 10],
        "temperature_2m_min": [4.4, 3.1, 5.0, 6.0, 2, 2, 2],
        "precipitation_probability_max": [70, 10, 0, 55, 5, 5, 5],
    },
}
GEO = {"results": [
    {"name": "Bamberg", "country": "Vereinigte Staaten", "country_code": "US", "population": 3383, "latitude": 33.3, "longitude": -81.0},
    {"name": "Bamberg", "country": "Deutschland", "country_code": "DE", "population": 70047, "latitude": 49.9, "longitude": 10.9},
]}


def _fake_get(url, params=None, timeout=None):  # noqa: ARG001
    response = MagicMock()
    response.json.return_value = GEO if "geocoding" in url else FORECAST
    return response


@pytest.mark.parametrize("text, place", [
    ("Wie wird das Wetter morgen in Bamberg?", "Bamberg"), ("Wetter in Bad Kissingen am Wochenende", "Bad Kissingen"),
    ("What's the weather in London?", "London"), ("Wie wird das Wetter morgen?", None), ("Wetter für Samstag", None),
    ("Wetter in Bamberg am Wochenende", "Bamberg"), ("Wetter in Frankfurt am Main", "Frankfurt am Main"),
    ("Regnet es in Hamburg am Samstag?", "Hamburg"),
    # klein getippt (2026-10-29)
    ("wie wird das wetter morgen in berlin?", "berlin"), ("weather in new york tomorrow", "new york"),
    ("regnet es in köln am samstag", "köln"), ("wie ist das wetter in der nacht?", None),
    ("wetter in meiner stadt", None), ("wie warm wird es heute in münchen bitte", "münchen"),
    ("Wie ist das Wetter gerade bei mir?", None), ("wetter bei uns", None), ("weather at home", None),
])
def test_the_place_is_read_from_the_question(text, place):
    assert parse_place(text) == place


@pytest.mark.parametrize("text, day", [
    ("Wie ist das Wetter?", None), ("Wetter morgen", (1, "day")), ("übermorgen", (2, "day")),
    ("am Samstag", (2, "day")), ("am Wochenende", (2, "weekend")), ("next Thursday", (0, "day")),
    ("Guten Morgen, wie ist das Wetter?", None),
])
def test_the_day_is_read_from_the_question(text, day):
    assert parse_day(text, THURSDAY) == day


def test_the_populous_place_at_home_wins_and_the_answer_is_built_without_a_model():
    service = WeatherService({})
    with patch("backend.services.weather_service.requests.get", side_effect=_fake_get) as get:
        assert service.answer("Wie wird das Wetter morgen in Bamberg?", today=THURSDAY) == \
            "Morgen in Bamberg: bedeckt, 3 bis 14 Grad, Regen-Wahrscheinlichkeit 10 %."
        forecast_call = [c for c in get.call_args_list if "forecast" in c.args[0]][0]
        assert forecast_call.kwargs["params"]["latitude"] == 49.9                     # Bayern, nicht South Carolina
        now = service.answer("Wie ist das Wetter in Bamberg?", today=THURSDAY)
        assert now.startswith("Gerade in Bamberg: 9 Grad, leichter Regen. Heute: leichter Regen, 4 bis 11 Grad")
        weekend = service.answer("Wetter in Bamberg am Wochenende", today=THURSDAY)
        assert weekend.startswith("Am Wochenende in Bamberg: Samstag klar, 5 bis 15 Grad") and "Sonntag" in weekend
        english = service.answer("What's the weather in Bamberg tomorrow?", english=True, today=THURSDAY)
        assert english == "Tomorrow in Bamberg: overcast, 3 to 14 degrees, 10% chance of rain."
    assert sum("geocoding" in c.args[0] for c in get.call_args_list) == 2             # je Sprache einmal gesucht


def test_only_the_place_name_leaves_the_device():
    service = WeatherService({})
    with patch("backend.services.weather_service.requests.get", side_effect=_fake_get) as get:
        service.answer("Wie wird das Wetter morgen in Bamberg? Ich habe übrigens Kopfschmerzen.", today=THURSDAY)
    geo = [c for c in get.call_args_list if "geocoding" in c.args[0]][0]
    assert geo.kwargs["params"]["name"] == "Bamberg"
    assert "Kopfschmerzen" not in str(get.call_args_list)


@pytest.mark.parametrize("settings, text, error", [
    ({"weather": {"enabled": False}}, "Wetter in Bamberg", "off"),
    ({}, "Wie wird das Wetter morgen?", "no_place"),
])
def test_missing_place_or_switched_off_is_said_honestly(settings, text, error):
    service = WeatherService(settings)
    with patch("backend.services.weather_service.requests.get") as get:
        assert service.answer(text) is None and service.last_error == error
    get.assert_not_called()
    assert weather_problem(error)


def test_the_configured_place_is_used_and_network_errors_never_crash():
    import requests

    service = WeatherService({"weather": {"location": "Bamberg"}})
    with patch("backend.services.weather_service.requests.get", side_effect=requests.ConnectionError("weg")):
        assert service.answer("Wie wird das Wetter morgen?") is None and service.last_error == "network"
    assert "erreiche ich gerade nicht" in weather_problem("network")


def test_weather_questions_are_their_own_intent():
    for text in ("Wie wird das Wetter morgen in Bamberg?", "Lies mir den Wetterbericht für morgen vor.",
                 "Regnet es heute?", "Brauche ich morgen einen Schirm?", "What's the weather in London?"):
        assert classify_intent(text) == "weather", text
    for text, intent in (("Ich brauche einen neuen Bildschirm", "chat"), ("Schreib mir Code für eine Wetter-App", "code"),
                         ("Merk dir, dass ich Regenwetter mag", "remember"), ("Wetten, dass ich gewinne?", "chat")):
        assert classify_intent(text) == intent, text


def test_the_weather_handler_answers_or_explains():
    service = MagicMock()
    service.answer.return_value = "Morgen in Bamberg: bedeckt, 3 bis 14 Grad."
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), weather_service=service)
    assert orch.handle_weather("Wie wird das Wetter morgen in Bamberg?") == "Morgen in Bamberg: bedeckt, 3 bis 14 Grad."
    service.answer.return_value, service.last_error = None, "no_place"
    assert "Für welchen Ort?" in orch.handle_weather("Wie wird das Wetter morgen?")
    orch.turn_language = language.ENGLISH
    assert "For which place?" in orch.handle_weather("What's the weather tomorrow?")
    assert "ausgeschaltet" in Orchestrator(MagicMock(), MagicMock(), MagicMock()).handle_weather("Wetter?")


def test_the_briefing_names_weather_goals_costs_and_the_missing_gmail(monkeypatch):
    from backend.services import token_log

    monkeypatch.setattr(token_log, "weekly_report", lambda: {"message": "Diese Woche: 58 Anfragen lokal."})
    weather = MagicMock(enabled=True, location="Bamberg")
    weather.answer.return_value = "Gerade in Bamberg: 9 Grad, leichter Regen."
    goals = MagicMock(enabled=True)
    goals.visible_goals.return_value = [{"status": "active", "title": "Spanisch üben", "milestones": [
        {"title": "Kalender anlegen", "done": True}, {"title": "Zehn Minuten am Tag", "done": False}]}]
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), goal_agent=goals, weather_service=weather)
    reply = orch.handle_briefing("Was steht heute an?")
    assert "Heute ist" in reply and "Gerade in Bamberg" in reply
    assert "Spanisch üben (als Nächstes: Zehn Minuten am Tag)" in reply
    assert "58 Anfragen" in reply and "Gmail" in reply


def test_the_briefing_without_place_or_goals_still_works(monkeypatch):
    from backend.services import token_log

    monkeypatch.setattr(token_log, "weekly_report", lambda: (_ for _ in ()).throw(RuntimeError("kaputt")))
    weather = MagicMock(enabled=True, location="")
    orch = Orchestrator(MagicMock(), MagicMock(), MagicMock(), weather_service=weather)
    reply = orch.handle_briefing("Was steht heute an?")
    weather.answer.assert_not_called()
    assert reply.startswith(("Guten Morgen!", "Guten Tag!", "Guten Abend!")) and "Gmail" in reply


def test_english_questions_get_the_english_place_name():
    """2026-10-29 (echt): „Weekend in Wien“ — die Ortssuche lief immer auf Deutsch."""
    service = WeatherService({})
    with patch("backend.services.weather_service.requests.get", side_effect=_fake_get) as get:
        service.answer("What's the weather in Bamberg tomorrow?", english=True, today=THURSDAY)
        service.answer("Wie wird das Wetter morgen in Bamberg?", today=THURSDAY)
    languages = [c.kwargs["params"]["language"] for c in get.call_args_list if "geocoding" in c.args[0]]
    assert languages == ["en", "de"]

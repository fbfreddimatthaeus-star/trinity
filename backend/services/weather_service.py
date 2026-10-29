"""
WeatherService — Wetter über Open-Meteo (Nutzer-Entscheidung 2026-10-29: „Wetter über Open-Meteo, ohne Schlüssel“).

Fähigkeiten-Test 2026-10-28: „Lies mir den Wetterbericht für morgen vor.“ -> ehrliche Absage, Trinity hatte kein
Wetter. Open-Meteo braucht keinen Schlüssel und kein Konto; das Gerät verlässt nur der Ortsname (Geocoding) und
danach dessen Koordinaten — nie etwas aus dem Gespräch oder dem Gedächtnis. Kein Modellaufruf, deshalb nicht über die
Datenschleuse (Regel 11 gilt für externe MODELLE); der Text der Antwort entsteht hier fest, ohne LLM.

Ort: aus der Frage („Wetter in Bamberg“), sonst `weather.location` in settings.json, sonst fragt Trinity danach.
`weather.enabled: false` schaltet alles ab (Regel 9). Jeder Netzfehler -> None + `last_error`, nie eine Exception
(Regel 4).
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, datetime

import requests

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.weather_service")

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 7
CACHE_SECONDS = 15 * 60

# WMO-Wettercodes (Open-Meteo) -> (deutsch, englisch)
WMO = {
    0: ("klar", "clear"), 1: ("überwiegend klar", "mostly clear"), 2: ("teils bewölkt", "partly cloudy"),
    3: ("bedeckt", "overcast"), 45: ("Nebel", "fog"), 48: ("Nebel mit Reif", "freezing fog"),
    51: ("leichter Nieselregen", "light drizzle"), 53: ("Nieselregen", "drizzle"), 55: ("starker Nieselregen", "heavy drizzle"),
    56: ("gefrierender Nieselregen", "freezing drizzle"), 57: ("gefrierender Nieselregen", "freezing drizzle"),
    61: ("leichter Regen", "light rain"), 63: ("Regen", "rain"), 65: ("starker Regen", "heavy rain"),
    66: ("gefrierender Regen", "freezing rain"), 67: ("gefrierender Regen", "freezing rain"),
    71: ("leichter Schneefall", "light snow"), 73: ("Schneefall", "snow"), 75: ("starker Schneefall", "heavy snow"),
    77: ("Schneegriesel", "snow grains"), 80: ("leichte Regenschauer", "light showers"), 81: ("Regenschauer", "showers"),
    82: ("heftige Regenschauer", "heavy showers"), 85: ("Schneeschauer", "snow showers"), 86: ("starke Schneeschauer", "heavy snow showers"),
    95: ("Gewitter", "thunderstorms"), 96: ("Gewitter mit Hagel", "thunderstorms with hail"),
    99: ("Gewitter mit Hagel", "thunderstorms with hail"),
}
_WEEKDAYS_DE = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]
_WEEKDAYS_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_DAY_NAMES_DE = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
_NOT_A_PLACE = set(_WEEKDAYS_DE) | set(_WEEKDAYS_EN) | {"heute", "morgen", "übermorgen", "uebermorgen", "wochenende",
                                                         "today", "tomorrow", "weekend", "der", "die", "das", "den"}
_PLACE_RE = re.compile(r"\b(?:in|für|fuer|bei|at|for|around)\s+((?:[A-ZÄÖÜ][\w\-äöüß.]+)(?:\s+(?:am|an\s+der|im|"
                       r"bei|ob\s+der)?\s*[A-ZÄÖÜ][\w\-äöüß.]+)?)")
_PLACE_LOWER_RE = re.compile(r"\b(?:in|für|fuer|bei|at|for|around)\s+([a-zäöüß][\w\-äöüß.]*(?:\s+[a-zäöüß][\w\-äöüß.]*){0,2})")
_NOT_A_PLACE_START = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einer", "einem", "the", "a", "an", "my",
                      "our", "this", "next", "mein", "meine", "meiner", "meinem", "unser", "unsere", "unserer", "dein",
                      "deiner", "diese", "dieser", "diesem", "ca", "etwa",
                      # 2026-10-29 (echt, lange Sitzung h02): „bei mir“ wurde zum Ort „Mir“ (Belarus)
                      "mir", "mich", "uns", "dir", "euch", "ihm", "ihr", "zuhause", "hause", "draußen", "drinnen",
                      "me", "us", "you", "home", "here", "there", "hier", "dort", "da"}
_TIME_WORDS = {"nacht", "früh", "frueh", "abend", "abends", "mittag", "mittags", "nachmittag", "vormittag", "woche",
               "night", "evening", "morning", "afternoon", "week", "heute", "jetzt", "gerade", "now", "bitte", "please"}


def parse_day(text: str, today: date | None = None) -> tuple[int, str] | None:
    """(Tage ab heute, Art) aus der Frage — Art "day" oder "weekend"; None = heute (mit „jetzt“)."""
    t = str(text or "").lower()
    today = today or date.today()
    if "übermorgen" in t or "uebermorgen" in t or "day after tomorrow" in t:
        return 2, "day"
    if re.search(r"\bmorgen\b|\btomorrow\b", t) and "guten morgen" not in t:
        return 1, "day"
    if "wochenende" in t or "weekend" in t:
        return max(0, (5 - today.weekday()) % 7), "weekend"
    for names in (_WEEKDAYS_DE, _WEEKDAYS_EN):
        for index, name in enumerate(names):
            if re.search(rf"\b{name}\b", t):
                return (index - today.weekday()) % 7, "day"
    return None


def parse_place(text: str) -> str | None:
    """„Wie wird das Wetter morgen in Bad Kissingen?“ -> „Bad Kissingen“ (großgeschriebene Wörter nach in/für/bei)."""
    for match in _PLACE_RE.finditer(str(text or "")):
        words = match.group(1).strip(" .,!?").split()
        # „Bamberg am Wochenende“ ist Bamberg (wie „Frankfurt am Main“ gebaut, aber mit einem Tag am Ende)
        while words and words[-1].lower() in _NOT_A_PLACE | {"am", "an", "im", "bei"}:
            words.pop()
        place = " ".join(words)
        if place and place.lower() not in _NOT_A_PLACE:
            return place
    # 2026-10-29: getippt wird oft klein („wetter morgen in berlin“) — dann bis zu drei Wörter nach in/für/bei, ohne
    # Artikel und Besitzwörter davor („in der Nacht“, „in meiner Stadt“) und ohne Tages-/Zeitwörter dahinter
    for match in _PLACE_LOWER_RE.finditer(str(text or "").lower()):
        words = match.group(1).strip(" .,!?").split()
        if not words or words[0] in _NOT_A_PLACE_START:
            continue
        cut = next((i for i, w in enumerate(words) if w in _NOT_A_PLACE | _TIME_WORDS | {"am", "an", "im", "bei"}),
                   len(words))
        if cut:
            return " ".join(words[:cut])
    return None


class WeatherService:
    def __init__(self, settings: dict):
        self.enabled = bool(cfg_get(settings, "weather.enabled", True))
        self.location = str(cfg_get(settings, "weather.location", "") or "").strip()
        self.timeout = float(cfg_get(settings, "weather.timeout_seconds", 8) or 8)
        # 2026-10-29 (echt): „Bamberg“ war bei Open-Meteo zuerst Bamberg in South Carolina (28 Grad im Oktober) —
        # gewählt wird der einwohnerstärkste Treffer, Orte in diesen Ländern zählen zehnfach
        countries = cfg_get(settings, "weather.countries", ["DE", "AT", "CH"])
        self.countries = {str(c).upper() for c in countries} if isinstance(countries, list) else set()
        self.last_error: str | None = None
        self._places: dict[str, dict] = {}
        self._forecasts: dict[str, tuple[float, dict]] = {}

    # ------------------------------------------------------------------
    def geocode(self, name: str, lang: str = "de") -> dict | None:
        """{"name", "country", "latitude", "longitude"} oder None (unbekannt / Netzfehler). `lang`: Sprache des
        Ortsnamens in der Antwort („Wien“ / „Vienna“)."""
        key = f"{lang}:{name.strip().lower()}"
        if key in self._places:
            return self._places[key]
        try:
            r = requests.get(GEOCODING_URL, params={"name": name, "count": 10, "language": lang, "format": "json"},
                             timeout=self.timeout)
            r.raise_for_status()
            results = r.json().get("results") or []
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Wetter: Ort %r nicht abrufbar: %s", name, exc)
            self.last_error = "network"
            return None
        if not results:
            self.last_error = "unknown_place"
            return None
        def weight(hit: dict) -> float:
            population = float(hit.get("population") or 0) + 1
            return population * (10 if str(hit.get("country_code") or "").upper() in self.countries else 1)

        hit = max(results, key=weight)
        place = {"name": hit.get("name") or name, "country": hit.get("country") or "",
                 "latitude": hit["latitude"], "longitude": hit["longitude"],
                 "home": str(hit.get("country_code") or "").upper() in self.countries}
        self._places[key] = place
        return place

    def forecast(self, place: dict) -> dict | None:
        key = f"{place['latitude']:.3f},{place['longitude']:.3f}"
        cached = self._forecasts.get(key)
        if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
            return cached[1]
        params = {
            "latitude": place["latitude"], "longitude": place["longitude"], "timezone": "auto",
            "forecast_days": FORECAST_DAYS,
            "current": "temperature_2m,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        }
        try:
            r = requests.get(FORECAST_URL, params=params, timeout=self.timeout)
            r.raise_for_status()
            data = r.json()
        except (requests.RequestException, ValueError) as exc:
            logger.warning("Wetter: Vorhersage nicht abrufbar: %s", exc)
            self.last_error = "network"
            return None
        self._forecasts[key] = (time.monotonic(), data)
        return data

    # ------------------------------------------------------------------
    def answer(self, text: str, english: bool = False, today: date | None = None) -> str | None:
        """Ein, zwei Sätze zum Wetter für die Frage — None mit `last_error` ("off", "no_place", "unknown_place",
        "network"), wenn es nicht geht."""
        self.last_error = None
        if not self.enabled:
            self.last_error = "off"
            return None
        name = parse_place(text) or self.location
        if not name:
            self.last_error = "no_place"
            return None
        place = self.geocode(name, "en" if english else "de")
        data = self.forecast(place) if place else None
        if not data:
            return None
        day = parse_day(text, today)
        try:
            return self._describe(place, data, day, english)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            logger.warning("Wetter: unerwartete Antwort von Open-Meteo: %s", exc)
            self.last_error = "network"
            return None

    def _day_text(self, daily: dict, index: int, english: bool) -> str:
        code = WMO.get(int(daily["weather_code"][index]), ("wechselhaft", "changeable"))[1 if english else 0]
        low, high = round(daily["temperature_2m_min"][index]), round(daily["temperature_2m_max"][index])
        rain = daily.get("precipitation_probability_max", [None] * (index + 1))[index]
        if english:
            text = f"{code}, {low} to {high} degrees"
            return text + (f", {rain}% chance of rain" if rain is not None else "")
        text = f"{code}, {low} bis {high} Grad"
        return text + (f", Regen-Wahrscheinlichkeit {rain} %" if rain is not None else "")

    def _describe(self, place: dict, data: dict, day: tuple[int, str] | None, english: bool) -> str:
        daily = data["daily"]
        days = [datetime.strptime(d, "%Y-%m-%d").date() for d in daily["time"]]
        home = place.get("home", True) or not place.get("country")
        where = place["name"] if home else f"{place['name']}, {place['country']}"
        if day is None:
            current = data.get("current") or {}
            now = WMO.get(int(current.get("weather_code", -1)), ("", ""))[1 if english else 0]
            temp = current.get("temperature_2m")
            if english:
                head = f"Right now in {where}: {round(temp)} degrees" + (f", {now}" if now else "") if temp is not None else f"In {where}"
                return f"{head}. Today: {self._day_text(daily, 0, english)}."
            head = f"Gerade in {where}: {round(temp)} Grad" + (f", {now}" if now else "") if temp is not None else f"In {where}"
            return f"{head}. Heute: {self._day_text(daily, 0, english)}."
        offset, kind = day
        if offset >= len(days):
            self.last_error = "too_far"
            return ("I only have the forecast for the next seven days." if english
                    else "So weit reicht die Vorhersage nicht — ich habe nur die nächsten sieben Tage.")
        if kind == "weekend":
            parts = [i for i in (offset, offset + 1) if i < len(days)]
            if english:
                return f"Weekend in {where}: " + "; ".join(
                    f"{_WEEKDAYS_EN[days[i].weekday()].capitalize()} {self._day_text(daily, i, english)}" for i in parts) + "."
            return f"Am Wochenende in {where}: " + "; ".join(
                f"{_DAY_NAMES_DE[days[i].weekday()]} {self._day_text(daily, i, english)}" for i in parts) + "."
        if english:
            label = {0: "Today", 1: "Tomorrow"}.get(offset, _WEEKDAYS_EN[days[offset].weekday()].capitalize())
            return f"{label} in {where}: {self._day_text(daily, offset, english)}."
        label = {0: "Heute", 1: "Morgen", 2: "Übermorgen"}.get(offset, f"Am {_DAY_NAMES_DE[days[offset].weekday()]}")
        return f"{label} in {where}: {self._day_text(daily, offset, english)}."


def weather_problem(error: str | None, english: bool = False) -> str:
    """Ehrliche Antwort, wenn answer() None lieferte."""
    if error == "off":
        return ("The weather feature is switched off (weather.enabled)." if english
                else "Das Wetter ist ausgeschaltet (weather.enabled in settings.json).")
    if error == "no_place":
        return ("For which place? Ask e.g. \"What's the weather in Berlin tomorrow?\" — or set weather.location."
                if english else "Für welchen Ort? Frag zum Beispiel „Wie wird das Wetter morgen in Bamberg?“ — oder "
                                "trag deinen Ort unter weather.location in settings.json ein.")
    if error == "unknown_place":
        return "I couldn't find that place." if english else "Diesen Ort finde ich nicht."
    return ("I can't reach the weather service right now." if english
            else "Den Wetterdienst erreiche ich gerade nicht — versuch es gleich nochmal.")

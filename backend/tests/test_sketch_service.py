"""SketchService (Builder Projection System, 2026-10-29): SVG-Bereinigung, Zahlen-Erkennung, Vega-Lite-Specs."""
from __future__ import annotations

import asyncio
import json

import pytest

from backend.services import sketch_service as sk
from backend.services.sketch_service import (
    SketchService, chart_spec, extract_series, numbers_backed_by, parse_number, sanitize_svg, validate_vega_lite,
)


# ----------------------------------------------------------------------------
# sanitize_svg
# ----------------------------------------------------------------------------
def test_sanitize_svg_removes_scripts_handlers_and_external_references():
    raw = ('Hier ist es: ```<svg width="100" height="50"><script>alert(1)</script>'
           '<rect onclick="x()" x="1" y="2" width="3" height="4" fill="url(#g)" style="fill:url(http://e.vil/x)"/>'
           '<use href="http://evil/y#z"/><use xlink:href="#ok"/><image href="http://evil/p.png"/>'
           '<foreignObject><div>x</div></foreignObject><circle cx="5" cy="5" r="2" onload="steal()"/></svg>```')
    svg = sanitize_svg(raw)
    assert svg is not None
    for bad in ("script", "onclick", "onload", "evil", "e.vil", "foreignObject", "<image"):
        assert bad not in svg
    assert 'fill="url(#g)"' in svg and 'href="#ok"' in svg and "<circle" in svg
    assert 'xmlns="http://www.w3.org/2000/svg"' in svg and 'viewBox="0 0 100 50"' in svg


def test_sanitize_svg_rejects_doctype_and_entities():
    assert sanitize_svg('<!DOCTYPE svg [<!ENTITY a "aaaa">]><svg>&a;</svg>') is None
    assert sanitize_svg('<svg><!ENTITY x SYSTEM "file:///c:/windows/win.ini"></svg>') is None


def test_sanitize_svg_repairs_common_model_mistakes_and_keeps_link_text():
    svg = sanitize_svg('<svg><a href="https://x.org"><text>&nbsp;Kaffee & Kuchen</text></a></svg>')
    assert svg is not None and "Kaffee &amp; Kuchen" in svg and "<g>" in svg and "https" not in svg
    assert 'viewBox="0 0 800 600"' in svg


def test_sanitize_svg_only_allows_inline_raster_images():
    ok = sanitize_svg('<svg><image href="data:image/png;base64,iVBORw0KGgo=" width="4" height="4"/></svg>')
    assert ok is not None and "data:image/png" in ok
    assert "data:text" not in (sanitize_svg('<svg><image href="data:text/html;base64,PHNjcmlwdD4="/></svg>') or "")


def test_sanitize_svg_rejects_non_svg_and_oversized_input():
    assert sanitize_svg("Ich kann leider nicht zeichnen.") is None
    assert sanitize_svg("<svg>" + "<g/>" * 10 + "</svg>", max_bytes=20) is None
    assert sanitize_svg("<svg><rect></svg>") is None   # kaputtes XML


def test_sanitize_svg_drops_href_animations():
    svg = sanitize_svg('<svg><a><set attributeName="href" to="javascript:alert(1)"/></a>'
                       '<animate attributeName="href" values="javascript:alert(1)"/><rect/></svg>')
    assert svg is not None and "javascript" not in svg and "animate" not in svg and "<rect" in svg


# ----------------------------------------------------------------------------
# Zahlen
# ----------------------------------------------------------------------------
@pytest.mark.parametrize("raw,expected", [
    ("1.234,5", 1234.5), ("1,234.5", 1234.5), ("3,2", 3.2), ("1.500", 1500.0), ("2.5", 2.5), ("-4", -4.0),
    ("−7", -7.0), ("1,234,567", 1234567.0), ("0.125", 0.125), ("12", 12.0), ("abc", None), ("", None),
])
def test_parse_number(raw, expected):
    assert parse_number(raw) == expected


def test_extract_series_from_markdown_table():
    text = ("| Land | Einwohner (Mio.) | Fläche |\n|---|---|---|\n| Deutschland | 84,4 | 357.588 km² |\n"
            "| Frankreich | 68,2 | 551.695 km² |\n| Italien | 58,9 | 302.073 km² |\n")
    found = extract_series(text)
    assert found["values"] == [("Deutschland", 84.4), ("Frankreich", 68.2), ("Italien", 58.9)]
    assert found["title"] == "Einwohner (Mio.)"


def test_extract_series_from_label_lines_with_multiplier_and_unit():
    found = extract_series("- Berlin: 3,6 Mio. Einwohner\n- Hamburg: 1,9 Mio. Einwohner\n- München: 1,5 Mio. Einwohner")
    assert found["values"] == [("Berlin", 3_600_000.0), ("Hamburg", 1_900_000.0), ("München", 1_500_000.0)]
    assert found["unit"] == "Einwohner"


@pytest.mark.parametrize("text", [
    "- Start: 9 Uhr\n- Pause: 12 Uhr\n- Ende: 17 Uhr",                       # Uhrzeiten sind keine Statistik
    "Geburtstag: 12. März\nHochzeit: 3. Mai\nUmzug: 5. Juni",                # Daten auch nicht
    "Schritt 1: Öffne die App\nSchritt 2: Klicke\nSchritt 3: Fertig",        # Anleitungen nicht
    "- Höhe: 3 m\n- Gewicht: 40 kg\n- Preis: 30 €",                          # verschiedene Größen
    "Nur eine Zahl: 42",
])
def test_extract_series_ignores_things_that_are_not_a_chart(text):
    assert extract_series(text) is None


def test_extract_series_inline_for_commands():
    assert extract_series("Äpfel 3, Birnen 5 und Kirschen 7", min_points=2, inline=True)["values"] == [
        ("Äpfel", 3.0), ("Birnen", 5.0), ("Kirschen", 7.0)]
    assert extract_series("Ich habe 3 Katzen, 2 Hunde und 1 Fisch.", min_points=2, inline=True)["values"] == [
        ("Katzen", 3.0), ("Hunde", 2.0), ("Fisch", 1.0)]
    umsatz = extract_series("Umsatz Q1 12 Mio €, Q2 15 Mio €, Q3 9 Mio €", min_points=2, inline=True)
    assert [v for _, v in umsatz["values"]] == [12e6, 15e6, 9e6] and umsatz["unit"] == "€"
    assert extract_series("Äpfel 3, Birnen 5", min_points=2) is None   # ohne inline keine Aufzählungen


# ----------------------------------------------------------------------------
# Vega-Lite
# ----------------------------------------------------------------------------
def test_chart_spec_bar_line_and_arc():
    bar = chart_spec([("A", 1), ("B", 2), ("C", 3)], "Test", "€")
    assert bar["mark"]["type"] == "bar" and bar["data"]["values"][0] == {"label": "A", "value": 1.0}
    assert bar["encoding"]["y"]["title"] == "€" and bar["title"] == "Test"
    assert bar["$schema"] == sk.VEGA_LITE_SCHEMA
    line = chart_spec([("2022", 160), ("2019", 120), ("2020", 90)])
    assert line["mark"]["type"] == "line" and [r["label"] for r in line["data"]["values"]] == ["2019", "2020", "2022"]
    arc = chart_spec([{"label": "X", "value": 2}, {"label": "Y", "value": 3}], mark="arc")
    assert arc["mark"]["type"] == "arc" and "theta" in arc["encoding"]
    assert chart_spec([("A", 1)]) is None and chart_spec([("A", "kein")]) is None


def test_validate_vega_lite_keeps_inline_data_and_strips_remote_parts():
    assert validate_vega_lite({"mark": "bar", "data": {"url": "http://x/data.csv"}}) is None
    spec = validate_vega_lite({"mark": "bar", "data": {"values": [{"a": 1}], "url": "http://x"},
                               "encoding": {"href": {"field": "u"}, "x": {"field": "a"}}, "usermeta": {"x": 1}})
    assert spec["data"] == {"values": [{"a": 1}]} and "href" not in spec["encoding"] and "usermeta" not in spec
    nested = validate_vega_lite({"layer": [{"mark": "line", "data": {"url": "https://evil/x.json"}}]})
    assert nested is None
    assert validate_vega_lite(json.dumps({"mark": "point", "data": {"values": []}}))["mark"] == "point"
    assert validate_vega_lite({"data": {"values": []}}) is None          # keine Darstellung
    assert validate_vega_lite("kein json") is None
    assert validate_vega_lite({"mark": "bar", "data": {"values": ["x" * 400_000]}}) is None


def test_numbers_backed_by_drops_invented_values():
    values = [("Deutschland", 84.4), ("Stadt", 1_500_000.0), ("erfunden", 99.0)]
    assert numbers_backed_by(values, "Deutschland hat 84,4 Mio, die Stadt 1,5 Mio Einwohner") == values[:2]


# ----------------------------------------------------------------------------
# SketchService
# ----------------------------------------------------------------------------
class FakeRouter:
    def __init__(self, text, source="ollama-qwen2.5:7b"):
        self.text, self.source, self.calls = text, source, []

    def ask(self, system_prompt, messages, **kwargs):
        self.calls.append({"system": system_prompt, "messages": messages, **kwargs})
        return {"text": self.text, "source": self.source}


def test_sketch_asks_the_local_model_and_sanitizes():
    router = FakeRouter('Gern! <svg viewBox="0 0 800 600"><script>x</script><circle cx="1" cy="1" r="1"/></svg>')
    svg = SketchService(router).sketch("eine Rakete")
    assert svg is not None and "<circle" in svg and "script" not in svg
    call = router.calls[0]
    assert call["local_only"] is True and call["task_type"] == "default"
    assert call["messages"][0]["content"] == "eine Rakete" and "#00d4ff" in call["system"]
    assert asyncio.run(SketchService(router).generate_sketch("x")).startswith("<svg")


def test_sketch_failures_return_none_with_reason():
    service = SketchService(FakeRouter("", source="fallback"))
    assert service.sketch("Rakete") is None and service.last_error == "model"
    service = SketchService(FakeRouter("Ich zeichne lieber nicht."))
    assert service.sketch("Rakete") is None and service.last_error == "invalid_svg"
    assert asyncio.run(service.generate_sketch("Rakete")) == ""
    assert SketchService(None).sketch("Rakete") is None


def test_chart_spec_without_model_for_given_numbers():
    router = FakeRouter("{}")
    service = SketchService(router)
    spec = service.chart_spec("Obst", {"Äpfel": 3, "Birnen": 5, "Kirschen": 7})
    assert [r["value"] for r in spec["data"]["values"]] == [3.0, 5.0, 7.0] and spec["title"] == "Obst"
    assert service.chart_spec("Obst", [("a", 1), ("b", 2)])["mark"]["type"] == "bar"
    assert service.chart_spec("Obst", {"values": [{"label": "x", "value": 1}, {"label": "y", "value": 2}],
                                       "unit": "kg"})["encoding"]["y"]["title"] == "kg"
    assert service.chart_spec("Äpfel 3, Birnen 5") is not None
    assert router.calls == []


def test_chart_spec_from_text_keeps_only_numbers_that_appear_in_the_source():
    source = "Berlin hat etwa 3,6 Millionen Einwohner, Hamburg 1,9 Millionen. München ist kleiner."
    router = FakeRouter(json.dumps({"title": "Großstädte", "unit": "Einwohner", "mark": "bar", "values": [
        {"label": "Berlin", "value": 3600000}, {"label": "Hamburg", "value": 1900000},
        {"label": "München", "value": 1500000}]}))
    service = SketchService(router)
    spec = service.chart_spec("Einwohner deutscher Städte", {"text": source})
    assert [r["label"] for r in spec["data"]["values"]] == ["Berlin", "Hamburg"]   # München war erfunden
    assert router.calls[0]["local_only"] is True and router.calls[0]["response_format"] == sk.CHART_DATA_SCHEMA
    assert asyncio.run(service.generate_chart_spec("x", {"text": source}))["mark"]["type"] == "bar"


def test_chart_spec_from_text_without_numbers_says_so():
    service = SketchService(FakeRouter(json.dumps({"title": "", "unit": "", "mark": "bar", "values": []})))
    assert service.chart_spec("Katzen", {"text": "Katzen sind Haustiere."}) is None
    assert service.last_error == "no_numbers"
    assert asyncio.run(service.generate_chart_spec("Katzen", {"text": "Katzen."})) == {}

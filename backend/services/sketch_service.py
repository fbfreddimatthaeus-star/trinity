"""
SketchService — SVG-Skizzen und Vega-Lite-Diagramme für das Builder Projection System (Nutzer-Auftrag 2026-10-29).

- `generate_sketch(description)`: SVG vom lokalen Modell, danach bereinigt (`sanitize_svg`): keine Skripte, keine
  Ereignis-Attribute, keine externen Verweise — das Display setzt das SVG direkt in die Seite.
- `generate_chart_spec(data_description, data)`: fertige Vega-Lite-Spec. Liegen die Zahlen schon vor (Tabelle,
  „Äpfel 3, Birnen 5“), baut der Code die Spec ohne Modell. Nur bei freiem Text zieht das Modell Werte heraus — und
  jeder Wert muss im Text stehen (Linie S: keine erfundenen Zahlen). Die Spec selbst schreibt immer der Code: ein
  7B-Modell schreibt Vega-Lite oft kaputt, und eine Spec mit `data.url` würde fremde Daten nachladen.

Bewusste Abweichung vom Auftrag („via LLMService“): die Aufrufe laufen über den ModelRouter mit `local_only` —
LLMService ist in diesem Projekt nur Claude (Schlüssel bewusst Platzhalter, CLAUDE.md), der Router nimmt das lokale
Modell, und nichts verlässt den Rechner.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import xml.etree.ElementTree as ET

from backend.services.data_gate import register_safe_system_prompt

logger = logging.getLogger("trinity.sketch_service")

VEGA_LITE_SCHEMA = "https://vega.github.io/schema/vega-lite/v5.json"
SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"
MAX_SVG_BYTES = 500_000
MAX_SVG_ELEMENTS = 5000
MAX_SPEC_BYTES = 300_000
MAX_CHART_POINTS = 60

SKETCH_SYSTEM_PROMPT = register_safe_system_prompt(
    "Du bist ein SVG-Zeichner. Erstelle ein sauberes, einfaches SVG für die Beschreibung des Nutzers. "
    "Nur SVG, kein Text drum herum. Farbschema: Hintergrund transparent, Linien #00d4ff, Akzente #7a68d8, "
    "Beschriftungen als <text> mit fill=\"#a0c8e0\". viewBox=\"0 0 800 600\". Höchstens 60 Elemente, "
    "keine Skripte, keine Bilder, keine Links."
)

CHART_DATA_SYSTEM_PROMPT = register_safe_system_prompt(
    "Du ziehst Zahlen für ein Diagramm aus einem Text. Antworte nur mit JSON: "
    "{\"title\": kurzer Titel, \"unit\": Einheit oder \"\", \"mark\": \"bar\"|\"line\"|\"arc\", "
    "\"values\": [{\"label\": Bezeichnung, \"value\": Zahl}]}. Nimm NUR Zahlen, die wörtlich im Text stehen — "
    "nichts schätzen, nichts ergänzen. 2 bis 20 Werte derselben Art. Gibt der Text keine passenden Zahlen her, "
    "antworte {\"title\": \"\", \"unit\": \"\", \"mark\": \"bar\", \"values\": []}."
)

CHART_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "unit": {"type": "string"},
        "mark": {"type": "string", "enum": ["bar", "line", "arc"]},
        "values": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"label": {"type": "string"}, "value": {"type": "number"}},
                "required": ["label", "value"],
            },
        },
    },
    "required": ["title", "unit", "mark", "values"],
}

# ----------------------------------------------------------------------------
# SVG bereinigen
# ----------------------------------------------------------------------------
SVG_TAGS = frozenset({
    "svg", "g", "path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "text", "tspan", "textPath",
    "defs", "linearGradient", "radialGradient", "stop", "title", "desc", "marker", "clipPath", "mask", "pattern",
    "symbol", "use", "filter", "feGaussianBlur", "feOffset", "feBlend", "feMerge", "feMergeNode", "feColorMatrix",
    "feFlood", "feComposite", "feDropShadow", "animate", "animateTransform", "animateMotion", "image", "style",
})
_BAD_VALUE_RE = re.compile(r"javascript:|vbscript:|data:text|expression\s*\(", re.IGNORECASE)
_EXTERNAL_URL_RE = re.compile(r"url\(\s*['\"]?(?!#)[^)]*\)", re.IGNORECASE)
_DATA_IMAGE_RE = re.compile(r"^data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=\s]+$")


def _local(tag: str) -> tuple[str | None, str]:
    """('{ns}name' | 'name') -> (ns, name)."""
    if tag.startswith("{"):
        ns, _, name = tag[1:].partition("}")
        return ns, name
    return None, tag


def _clean_css(css: str) -> str:
    css = re.sub(r"@import[^;]*;?", "", css, flags=re.IGNORECASE)
    css = _EXTERNAL_URL_RE.sub("none", css)
    return _BAD_VALUE_RE.sub("", css)


def _clean_element(src: ET.Element, budget: list[int]) -> ET.Element | None:
    ns, name = _local(src.tag) if isinstance(src.tag, str) else (None, "")
    if name == "a" and ns in (None, SVG_NS):
        name = "g"                          # Link ohne Ziel: Inhalt bleibt, das Display navigiert nie weg
    if (ns not in (None, SVG_NS)) or name not in SVG_TAGS or budget[0] <= 0:
        return None
    budget[0] -= 1
    attrs: dict[str, str] = {}
    for key, value in src.attrib.items():
        a_ns, a_name = _local(key)
        if a_ns == XLINK_NS and a_name == "href":
            a_name = "href"
        elif a_ns is not None:
            continue
        value = str(value)
        if a_name.lower().startswith("on") or _BAD_VALUE_RE.search(value):
            continue
        if a_name == "href":
            if name == "image":
                if not _DATA_IMAGE_RE.match(value.strip()):
                    continue
            elif not value.strip().startswith("#"):
                continue
        if name in ("animate", "animateTransform", "animateMotion") and a_name == "attributeName" \
                and value.strip().lower() in ("href", "xlink:href"):
            return None
        if a_name == "style":
            value = _clean_css(value)
        elif _EXTERNAL_URL_RE.search(value):
            continue
        attrs[a_name] = value
    if name == "image" and "href" not in attrs:
        return None
    out = ET.Element(name, attrs)
    out.text = _clean_css(src.text) if (name == "style" and src.text) else src.text
    for child in src:
        cleaned = _clean_element(child, budget)
        if cleaned is not None:
            cleaned.tail = child.tail
            out.append(cleaned)
    return out


def sanitize_svg(text: str, max_bytes: int = MAX_SVG_BYTES) -> str | None:
    """Gibt ein bereinigtes SVG zurück oder None (kein SVG, kaputt, zu groß). Erlaubt sind nur Zeichen-Elemente
    (SVG_TAGS); entfernt werden Skripte, foreignObject, Ereignis-Attribute (on*), externe Verweise (href nur auf
    '#…', Bilder nur als data:image) und url(...) außer auf '#…'.

    XML-Sicherheit ohne defusedxml (nicht installiert): ein SVG mit DOCTYPE/ENTITY wird vor dem Parsen abgelehnt —
    ohne DTD gibt es keine Entities, also weder externe Entities (XXE) noch Entity-Bomben."""
    if not isinstance(text, str) or len(text.encode("utf-8", "replace")) > max_bytes:
        return None
    match = re.search(r"<svg\b[\s\S]*</svg\s*>", text, re.IGNORECASE)
    if not match:
        return None
    raw = match.group(0)
    if re.search(r"<!(?:DOCTYPE|ENTITY)", raw, re.IGNORECASE):
        return None
    raw = raw.replace("&nbsp;", "&#160;")
    raw = re.sub(r"&(?!#\d+;|#x[0-9a-fA-F]+;|[A-Za-z]+;)", "&amp;", raw)
    if "xlink:" in raw and "xmlns:xlink" not in raw:
        raw = re.sub(r"<svg\b", f'<svg xmlns:xlink="{XLINK_NS}"', raw, count=1, flags=re.IGNORECASE)
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        logger.info("SVG nicht lesbar: %s", exc)
        return None
    if _local(root.tag)[1] != "svg":
        return None
    clean = _clean_element(root, [MAX_SVG_ELEMENTS])
    if clean is None:
        return None
    clean.set("xmlns", SVG_NS)
    if "viewBox" not in clean.attrib:
        try:
            width = float(re.sub(r"[^\d.]", "", clean.get("width", "")) or 0)
            height = float(re.sub(r"[^\d.]", "", clean.get("height", "")) or 0)
        except ValueError:
            width = height = 0
        clean.set("viewBox", f"0 0 {width:g} {height:g}" if width > 0 and height > 0 else "0 0 800 600")
    try:
        return ET.tostring(clean, encoding="unicode")
    except (TypeError, ValueError) as exc:
        logger.info("SVG nicht serialisierbar: %s", exc)
        return None


# ----------------------------------------------------------------------------
# Zahlen erkennen
# ----------------------------------------------------------------------------
NUMBER_PATTERN = r"[-−]?\d(?:[\d.,  ]*\d)?"
_MULTIPLIERS = (
    (re.compile(r"^(?:tsd|tausend|thousand|k)\b\.?", re.IGNORECASE), 1e3),
    (re.compile(r"^(?:mio|millionen|million|millions|mn)\b\.?", re.IGNORECASE), 1e6),
    (re.compile(r"^(?:mrd|milliarden|milliarde|billion|billions|bn)\b\.?", re.IGNORECASE), 1e9),
)
_MONTHS = ("januar", "februar", "märz", "maerz", "april", "mai", "juni", "juli", "august", "september", "oktober",
           "november", "dezember", "january", "february", "march", "june", "july", "october", "december")
_SKIP_UNITS = {"uhr", "h:", "am", "pm"}


def parse_number(raw: str) -> float | None:
    """'1.234,5' / '1,234.5' / '3,2' / '1.500' (deutsch: 1500) / '−4' -> float. None, wenn es keine Zahl ist."""
    s = str(raw or "").strip().replace("−", "-").replace(" ", "").replace(" ", "").replace(" ", "")
    if not s or not re.fullmatch(r"-?[\d.,]+", s) or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", "") if s.count(",") > 1 else s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    elif "." in s:
        head, tail = s.split(".")
        digits = head.lstrip("-")
        if len(tail) == 3 and digits and digits != "0" and len(digits) <= 3:
            s = head + tail
    try:
        return float(s)
    except ValueError:
        return None


def _clean_label(label: str) -> str:
    label = re.sub(r"[*_`#]+", "", str(label or "")).strip(" \t-–—:•|")
    label = re.sub(r"^\d+[.)]\s+", "", label)
    return label[:40].strip()


def _value_with_unit(num_raw: str, after: str) -> tuple[float | None, str]:
    value = parse_number(num_raw)
    if value is None:
        return None, ""
    after = after.lstrip()
    unit = ""
    for pattern, factor in _MULTIPLIERS:
        hit = pattern.match(after)
        if hit:
            value *= factor
            after = after[hit.end():].lstrip()
            break
    unit_match = re.match(r"(%|€|\$|°C|°|km²|km|kg|kWh|MW|GW|t\b|m\b|cm\b|ms\b|s\b|Euro\b|Dollar\b|Prozent\b"
                          r"|Einwohner\b|Menschen\b|Tokens?\b)", after, re.IGNORECASE)
    if unit_match:
        unit = unit_match.group(1)
        unit = {"prozent": "%", "euro": "€", "dollar": "$"}.get(unit.lower(), unit)
    return value, unit


_TABLE_SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


def _table_series(text: str, min_points: int) -> tuple[list[tuple[str, float]], str, str]:
    lines = [line.strip() for line in str(text).splitlines()]
    block: list[str] = []
    blocks: list[list[str]] = []
    for line in lines + [""]:
        if line.startswith("|"):
            block.append(line)
        elif block:
            blocks.append(block)
            block = []
    for rows in blocks:
        if len(rows) < 3 or not _TABLE_SEPARATOR_RE.match(rows[1]):
            continue
        cells = [[c.strip() for c in row.strip("|").split("|")] for row in rows]
        header, body = cells[0], cells[2:]
        for col in range(1, len(header)):
            series = []
            units = set()
            for row in body:
                if col >= len(row):
                    continue
                match = re.match(rf"^\s*[~≈ca.\s]*({NUMBER_PATTERN})(.*)$", re.sub(r"[*_`]", "", row[col]))
                if not match:
                    continue
                value, unit = _value_with_unit(match.group(1), match.group(2))
                label = _clean_label(row[0])
                if value is not None and label:
                    series.append((label, value))
                    units.add(unit)
            if len(series) >= min_points:
                unit = units.pop() if len(units) == 1 else ""
                return series[:MAX_CHART_POINTS], _clean_label(header[col]), unit
    return [], "", ""


_LINE_RE = re.compile(
    rf"^\s*(?:[-*•]|\d+[.)])?\s*(?P<label>[^:=\n|]{{1,60}}?)\s*(?::|=|–|—|\s-\s)\s*[~≈]?\s*(?:ca\.\s*|etwa\s*|rund\s*)?"
    rf"(?P<num>{NUMBER_PATTERN})(?![\d]|[.,:]\d)(?P<after>.*)$"
)


def _line_series(text: str, min_points: int) -> tuple[list[tuple[str, float]], str]:
    series: list[tuple[str, float]] = []
    units: list[str] = []
    for line in str(text).splitlines():
        match = _LINE_RE.match(line)
        if not match:
            continue
        after = match.group("after")
        first_word = after.strip().lstrip(".").strip().split(" ")[0].lower() if after.strip() else ""
        if first_word in _MONTHS or first_word in _SKIP_UNITS or after.startswith(":"):
            continue
        value, unit = _value_with_unit(match.group("num"), after)
        label = _clean_label(match.group("label"))
        if value is None or not label or len(label.split()) > 6:
            continue
        series.append((label, value))
        units.append(unit)
    if len(series) < min_points:
        return [], ""
    # nur eine Einheit (oder keine) — sonst sind es verschiedene Größen, kein Diagramm
    distinct = {u for u in units if u}
    if len(distinct) > 1:
        return [], ""
    return series[:MAX_CHART_POINTS], (distinct.pop() if distinct else "")


_INLINE_RE = re.compile(
    rf"(?P<label>[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß .'&/-]{{0,40}}?)\s*(?::|=|mit|hat|hatte|bei|has|had)?\s*"
    rf"(?<![\wÄÖÜäöüß])(?P<num>{NUMBER_PATTERN})(?![\d])(?P<after>[^,;]*)",
    re.IGNORECASE,
)
_INLINE_NUM_FIRST_RE = re.compile(rf"^\s*(?P<num>{NUMBER_PATTERN})(?P<after>\s*(?:%|€|\$|tsd\.?|mio\.?|mrd\.?)?)\s+"
                                  rf"(?P<label>[A-Za-zÄÖÜäöüß][\wÄÖÜäöüß .'&/-]{{0,40}})$", re.IGNORECASE)
_INLINE_FILLER_RE = re.compile(r"^(?:(?:visualisiere|visualisier|zeige?|mir|bitte|die|der|das|für|fuer|von|ich|wir|"
                               r"habe|haben|hab|hat|es|gibt|sind|waren)\s+)+", re.IGNORECASE)


def _inline_series(text: str, min_points: int) -> tuple[list[tuple[str, float]], str]:
    parts = re.split(r"\s*(?:,|;|\bund\b|\band\b|\n)\s*", str(text))
    series, units = [], set()
    for part in parts:
        part = _INLINE_FILLER_RE.sub("", part.strip().rstrip(".!?"))
        match = _INLINE_NUM_FIRST_RE.match(part) or _INLINE_RE.search(part)
        if not match:
            continue
        value, unit = _value_with_unit(match.group("num"), match.group("after"))
        label = _clean_label(_INLINE_FILLER_RE.sub("", match.group("label").strip()))
        if value is None or not label:
            continue
        series.append((label, value))
        units.add(unit)
    distinct = {u for u in units if u}
    if len(series) < min_points or len(distinct) > 1:
        return [], ""
    return series[:MAX_CHART_POINTS], (distinct.pop() if distinct else "")


def extract_series(text: str, min_points: int = 3, inline: bool = False) -> dict | None:
    """Findet eine Zahlenreihe in einem Text: Markdown-Tabelle, Zeilen „Bezeichnung: Zahl“ oder (inline=True, für
    Befehle wie „visualisiere Äpfel 3, Birnen 5“) eine Aufzählung. {'values': [(label, value)], 'title', 'unit'}
    oder None. Eine Reihe braucht min_points Werte mit einheitlicher Einheit."""
    values, title, unit = _table_series(text, min_points)
    if not values:
        values, unit = _line_series(text, min_points)
        title = ""
    if not values and inline:
        values, unit = _inline_series(text, min_points)
    if not values:
        return None
    labels = [label for label, _ in values]
    if len(set(labels)) < len(labels) // 2 + 1:
        return None
    return {"values": values, "title": title, "unit": unit}


# ----------------------------------------------------------------------------
# Vega-Lite
# ----------------------------------------------------------------------------
_YEAR_RE = re.compile(r"^(1[5-9]|20)\d{2}$")


def chart_spec(values: list, title: str = "", unit: str = "", mark: str | None = None) -> dict | None:
    """Vega-Lite-Spec (nur Inline-Daten) für [(Bezeichnung, Zahl)]. Jahreszahlen als Bezeichnung -> Linie, sonst
    Balken; mark 'arc' -> Kreisdiagramm."""
    rows = []
    for item in values or []:
        try:
            label, value = (item["label"], item["value"]) if isinstance(item, dict) else item
            rows.append({"label": _clean_label(str(label)) or "?", "value": float(value)})
        except (KeyError, TypeError, ValueError):
            continue
    rows = rows[:MAX_CHART_POINTS]
    if len(rows) < 2:
        return None
    years = all(_YEAR_RE.match(r["label"]) for r in rows)
    if years:
        rows.sort(key=lambda r: r["label"])
    mark = mark if mark in ("bar", "line", "arc", "point") else ("line" if years else "bar")
    y_title = unit or "Wert"
    spec: dict = {"$schema": VEGA_LITE_SCHEMA, "data": {"values": rows}}
    if title:
        spec["title"] = str(title)[:120]
    if mark == "arc":
        spec["mark"] = {"type": "arc", "innerRadius": 60, "tooltip": True}
        spec["encoding"] = {
            "theta": {"field": "value", "type": "quantitative", "title": y_title},
            "color": {"field": "label", "type": "nominal", "title": None, "sort": None},
        }
        return spec
    spec["mark"] = {"type": mark, "tooltip": True, **({"point": True} if mark == "line" else {})}
    spec["encoding"] = {
        "x": {"field": "label", "type": "ordinal" if years else "nominal", "sort": None,
              "title": "Jahr" if years else None, "axis": {"labelAngle": 0 if len(rows) <= 8 else -40}},
        "y": {"field": "value", "type": "quantitative", "title": y_title},
    }
    return spec


_SPEC_ROOT_KEYS = ("mark", "layer", "hconcat", "vconcat", "concat", "facet", "repeat", "spec")


def _strip_remote_data(node, problems: list[str]) -> None:
    if isinstance(node, dict):
        data = node.get("data")
        if isinstance(data, dict) and "url" in data:
            data.pop("url", None)
            data.pop("format", None)
            if not any(k in data for k in ("values", "name", "sequence", "sphere", "graticule")):
                problems.append("data.url")
        encoding = node.get("encoding")
        if isinstance(encoding, dict):
            encoding.pop("href", None)
        node.pop("usermeta", None)
        for value in node.values():
            _strip_remote_data(value, problems)
    elif isinstance(node, list):
        for value in node:
            _strip_remote_data(value, problems)


def validate_vega_lite(spec) -> dict | None:
    """Prüft eine Vega-Lite-Spec fürs Display: Objekt, nicht zu groß, mit Darstellung (mark/layer/…), nur
    Inline-Daten (data.url fliegt raus — sonst lädt das Display fremde Daten), keine Links (href)."""
    if isinstance(spec, str):
        try:
            spec = json.loads(spec)
        except ValueError:
            return None
    if not isinstance(spec, dict):
        return None
    try:
        if len(json.dumps(spec)) > MAX_SPEC_BYTES:
            return None
        spec = json.loads(json.dumps(spec))
    except (TypeError, ValueError):
        return None
    if not any(key in spec for key in _SPEC_ROOT_KEYS):
        return None
    problems: list[str] = []
    _strip_remote_data(spec, problems)
    if problems:
        return None
    spec["$schema"] = VEGA_LITE_SCHEMA
    return spec


def _digits(value: float) -> set[str]:
    """Schreibweisen einer Zahl, an denen man sie im Quelltext wiederfindet."""
    forms = set()
    if float(value).is_integer():
        n = int(value)
        forms |= {str(n), f"{n:,}", f"{n:,}".replace(",", "."), f"{n:,}".replace(",", " "),
                  f"{n:,}".replace(",", " "), f"{n:,}".replace(",", " ")}
        for factor in (1e3, 1e6, 1e9):
            if n % factor == 0 and n >= factor:
                forms.add(str(int(n // factor)))
            elif n >= factor:
                scaled = n / factor
                forms |= {f"{scaled:g}", f"{scaled:g}".replace(".", ",")}
    else:
        text = f"{value:g}"
        forms |= {text, text.replace(".", ",")}
    return {f for f in forms if f}


def numbers_backed_by(values: list, source: str) -> list:
    """Nur Werte, deren Zahl im Quelltext vorkommt — gegen erfundene Zahlen des Modells."""
    haystack = str(source or "")
    return [item for item in values if any(form in haystack for form in _digits(item[1]))]


class SketchService:
    """Generiert SVG-Sketches und Vega-Lite-Specs (lokales Modell über den ModelRouter)."""

    def __init__(self, model_router, settings: dict | None = None):
        self.router = model_router
        cfg = (settings or {}).get("projection", {}) if isinstance(settings, dict) else {}
        self.timeout_seconds = float(cfg.get("sketch_timeout_seconds", 120) or 120)
        self.last_error: str | None = None

    # ------------------------------------------------------------------
    def sketch(self, description: str) -> str | None:
        """Synchroner Kern von generate_sketch (der Orchestrator läuft in Threads)."""
        description = str(description or "").strip()
        if not description or self.router is None:
            self.last_error = "empty"
            return None
        try:
            result = self.router.ask(
                SKETCH_SYSTEM_PROMPT, [{"role": "user", "content": description[:1500]}], task_type="default",
                timeout_seconds=self.timeout_seconds, local_only=True,
            )
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Sketch-Aufruf fehlgeschlagen: %s", exc)
            self.last_error = "model"
            return None
        if not isinstance(result, dict) or result.get("source") == "fallback":
            self.last_error = "model"
            return None
        svg = sanitize_svg(str(result.get("text", "")))
        self.last_error = None if svg else "invalid_svg"
        if svg is None:
            logger.info("Sketch: Modell lieferte kein brauchbares SVG (%d Zeichen)", len(str(result.get("text", ""))))
        return svg

    async def generate_sketch(self, description: str) -> str:
        """Gibt SVG-String zurück ('' wenn es nicht geklappt hat — dann steht der Grund in last_error)."""
        return await asyncio.to_thread(self.sketch, description) or ""

    # ------------------------------------------------------------------
    def chart_spec(self, data_description: str, data=None) -> dict | None:
        """Synchroner Kern von generate_chart_spec. `data`: {'values': [...]}, {Bezeichnung: Zahl}, eine Liste
        [(Bezeichnung, Zahl)] oder {'text': Quelltext} (dann zieht das Modell die Zahlen heraus)."""
        title = str(data_description or "").strip()[:120]
        values = None
        unit, mark = "", None
        if isinstance(data, dict) and isinstance(data.get("values"), list):
            values, unit, mark = data["values"], str(data.get("unit", "")), data.get("mark")
            title = str(data.get("title") or title)
        elif isinstance(data, dict) and data and all(isinstance(v, (int, float)) for v in data.values()):
            values = list(data.items())
        elif isinstance(data, list):
            values = data
        if values is not None:
            spec = chart_spec(values, title, unit, mark)
            self.last_error = None if spec else "no_numbers"
            return spec
        source = str((data or {}).get("text", "") if isinstance(data, dict) else "") or title
        found = extract_series(source, min_points=2, inline=not isinstance(data, dict))
        if found:
            self.last_error = None
            return chart_spec(found["values"], found["title"] or title, found["unit"])
        return self._chart_from_model(title, source)

    def _chart_from_model(self, title: str, source: str) -> dict | None:
        if self.router is None or not source.strip():
            self.last_error = "no_numbers"
            return None
        prompt = f"Thema: {title}\n\nText:\n{source[:6000]}"
        try:
            result = self.router.ask(
                CHART_DATA_SYSTEM_PROMPT, [{"role": "user", "content": prompt}], task_type="default",
                timeout_seconds=self.timeout_seconds, response_format=CHART_DATA_SCHEMA, local_only=True,
            )
            raw = str(result.get("text", "")) if isinstance(result, dict) else ""
            match = re.search(r"\{[\s\S]*\}", raw)
            parsed = json.loads(match.group(0)) if match else {}
        except Exception as exc:  # noqa: BLE001 — Regel 4 (Modell, JSON)
            logger.warning("Diagramm-Daten nicht lesbar: %s", exc)
            self.last_error = "model"
            return None
        rows = []
        for item in parsed.get("values", []) if isinstance(parsed, dict) else []:
            try:
                rows.append((str(item["label"]), float(item["value"])))
            except (KeyError, TypeError, ValueError):
                continue
        backed = numbers_backed_by(rows, source)
        if len(backed) < len(rows):
            logger.info("Diagramm: %d von %d Modell-Werten stehen nicht im Text — verworfen", len(rows) - len(backed),
                        len(rows))
        spec = chart_spec(backed, str(parsed.get("title") or title), str(parsed.get("unit") or ""),
                          parsed.get("mark")) if len(backed) >= 2 else None
        self.last_error = None if spec else "no_numbers"
        return spec

    async def generate_chart_spec(self, data_description: str, data: dict) -> dict:
        """Vega-Lite-Spec als dict für vega-embed ({} wenn es keine belastbaren Zahlen gab)."""
        return await asyncio.to_thread(self.chart_spec, data_description, data) or {}

"""Rechen-Anschlussfragen rechnet der Code (Tagestest-Befund „rechenkette“, 2026-10-30/31).

Lange Sitzung, echt: nach „18.“ kam auf „Und das mal drei?“ „45.“ (d12, 30.10.), nach „Ein Viertel von 360 ist 90.“
auf „Und das plus 15?“ „75.“ (t1031-07, 31.10.) — qwen2.5:7b nahm die falsche Zahl oder die falsche Rechenart. Groq
darf Anschlussfragen nicht beantworten (kein Verlauf durch die Datenschleuse). Die Frage selbst ist eindeutig: das
Ergebnis der vorigen Antwort, eine Rechenart, höchstens ein Operand. Alles andere (unbekannte Wendung, mehrere Zahlen
ohne klares Ergebnis, lange Erklärung davor) -> None, dann antwortet das Modell wie bisher.

Die Antwort nennt die Rechnung („18 mal 3 ist 54.“): nimmt der Code einmal die falsche Zahl, sieht und hört man es.
"""
from __future__ import annotations

import math
import re

MAX_WORDS = 7
# die vorige Antwort: kurze Ergebnisse („36.“, „Ein Viertel von 360 ist 90.“) — in einer langen Erklärung ist offen,
# welche Zahl gemeint ist
MAX_PREVIOUS_WORDS = 40

_NUMBER_WORDS = {
    "null": 0, "ein": 1, "eins": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "fuenf": 5, "sechs": 6,
    "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "zwoelf": 12, "zwanzig": 20,
    "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50, "fuenfzig": 50, "hundert": 100, "tausend": 1000,
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "twenty": 20, "thirty": 30, "fifty": 50, "hundred": 100, "thousand": 1000,
}
_FRACTIONS = {"hälfte": 2, "haelfte": 2, "drittel": 3, "viertel": 4, "fünftel": 5, "fuenftel": 5, "zehntel": 10,
              "half": 2, "third": 3, "quarter": 4, "fifth": 5, "tenth": 10}
_MULTIPLES = {"doppelte": 2, "dreifache": 3, "vierfache": 4, "fünffache": 5, "fuenffache": 5, "zehnfache": 10,
              "double": 2, "triple": 3}

# Füllwörter am Anfang („Und davon …“, „Was ist das …“, „And that …“) — „mal“ gehört NICHT dazu, es ist die Rechenart
_LEAD_RE = re.compile(
    r"^(?:(?:und|dann|jetzt|nun|also|davon|das|dies|dieses|es|noch|ergebnis|was ist|was sind|wie viel ist|"
    r"wie viel sind|wieviel ist|wieviel sind|and|then|now|so|that|this|it|the result|what about|what's|whats|"
    r"what is|how much is)\s+)+", re.IGNORECASE)
_TAIL_RE = re.compile(r"(?:\s+(?:bitte|denn|please))?\s*[?!.]*\s*$", re.IGNORECASE)
_OF_THAT = r"(?:\s+(?:davon|daraus|of that|of it|of this))?"
_N = r"(?P<n>\d+(?:[.,]\d+)*|[a-zäöüß]+)"
_OPERATIONS = [
    (re.compile(rf"^(?:mal|x|×|\*|multipliziert mit|times|multiplied by)\s+{_N}$"), "mul"),
    (re.compile(rf"^(?:durch|geteilt durch|dividiert durch|/|÷|divided by)\s+{_N}$"), "div"),
    (re.compile(rf"^(?:plus|\+|added to)\s+{_N}$"), "add"),
    (re.compile(rf"^{_N}\s+(?:dazu|mehr|more)$"), "add"),
    (re.compile(rf"^(?:minus|−|-|abzüglich|abzueglich|less)\s+{_N}$"), "sub"),
    (re.compile(rf"^{_N}\s+(?:weniger|less)$"), "sub"),
    (re.compile(rf"^{_N}\s*(?:prozent|%|percent){_OF_THAT}$"), "pct"),
    (re.compile(rf"^(?:die |eine |ein |the |a |one )?(?P<f>{'|'.join(_FRACTIONS)}){_OF_THAT}$"), "frac"),
    (re.compile(rf"^(?:das |the )?(?P<m>{'|'.join(_MULTIPLES)}){_OF_THAT}$"), "multiple"),
]
_NUM = r"-?\d{1,3}(?:[.,   ]\d{3})+(?:[.,]\d+)?|-?\d+(?:[.,]\d+)?"
_NUM_RE = re.compile(rf"(?<![\w.,])(?:{_NUM})(?![\w]|[.,]\d)")
_EQUALS_RE = re.compile(rf"=\s*({_NUM})")
_RESULT_WORD_RE = re.compile(
    rf"\b(?:ist|sind|ergibt|ergeben|macht|machen|beträgt|betraegt|is|are|equals|makes|gives)\s+"
    rf"(?:also\s+|genau\s+|ungefähr\s+|etwa\s+|rund\s+|about\s+|exactly\s+|roughly\s+)?({_NUM})(?![\w]|[.,]\d)",
    re.IGNORECASE)

_TEMPLATES = {
    "add": ("{a} plus {b} ist {r}.", "{a} plus {b} is {r}."),
    "sub": ("{a} minus {b} ist {r}.", "{a} minus {b} is {r}."),
    "mul": ("{a} mal {b} ist {r}.", "{a} times {b} is {r}."),
    "div": ("{a} geteilt durch {b} ist {r}.", "{a} divided by {b} is {r}."),
    "pct": ("{b} Prozent von {a} sind {r}.", "{b} percent of {a} is {r}."),
}


def parse_number(token: str, english: bool = False) -> float | None:
    """„1.000,5“ (deutsch), „1,000.5“ (englisch), „2 962“, „1,5“, „drei“ -> Zahl; sonst None."""
    t = str(token or "").strip().lower()
    if t in _NUMBER_WORDS:
        return float(_NUMBER_WORDS[t])
    t = t.replace(" ", "").replace(" ", "").replace(" ", "").replace("−", "-")
    if english and re.fullmatch(r"-?\d{1,3}(?:,\d{3})+(?:\.\d+)?", t):
        t = t.replace(",", "")
    elif not english and re.fullmatch(r"-?\d{1,3}(?:\.\d{3})+(?:,\d+)?", t):
        t = t.replace(".", "").replace(",", ".")
    else:
        t = t.replace(",", ".")
    try:
        value = float(t)
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def format_number(value: float, english: bool = False) -> str:
    if math.isclose(value, round(value), abs_tol=1e-9):
        return str(int(round(value)))
    text = f"{round(value, 2):.2f}".rstrip("0").rstrip(".")
    return text if english else text.replace(".", ",")


def previous_result(answer: str, english: bool = False) -> float | None:
    """Das Ergebnis der vorigen Antwort: nach dem letzten „=“, sonst nach dem letzten „ist/sind/ergibt …“, sonst die
    einzige Zahl darin. Unklar (mehrere Zahlen, lange Erklärung) -> None."""
    text = str(answer or "")
    if not text.strip() or len(text.split()) > MAX_PREVIOUS_WORDS:
        return None
    for pattern in (_EQUALS_RE, _RESULT_WORD_RE):
        hits = list(pattern.finditer(text))
        if hits:
            return parse_number(hits[-1].group(1), english)
    values = {parse_number(m.group(0), english) for m in _NUM_RE.finditer(text)} - {None}
    return values.pop() if len(values) == 1 else None


def parse_question(text: str, english: bool = False) -> tuple[str, float] | None:
    """„Und das mal drei?“ -> ("mul", 3.0); „Und davon die Hälfte?“ -> ("div", 2.0); keine Rechen-Anschlussfrage -> None."""
    t = " ".join(str(text or "").split())
    if not t or len(t.split()) > MAX_WORDS:
        return None
    rest = _TAIL_RE.sub("", _LEAD_RE.sub("", t.lower())).strip()
    for pattern, kind in _OPERATIONS:
        match = pattern.match(rest)
        if not match:
            continue
        if kind == "frac":
            return "div", float(_FRACTIONS[match.group("f")])
        if kind == "multiple":
            return "mul", float(_MULTIPLES[match.group("m")])
        operand = parse_number(match.group("n"), english)
        return (kind, operand) if operand is not None else None
    return None


def answer(question: str, previous_answer: str, english: bool = False) -> str | None:
    """Die Antwort auf eine Rechen-Anschlussfrage („18 mal 3 ist 54.“) — oder None, wenn das Modell antworten soll."""
    parsed = parse_question(question, english)
    if parsed is None:
        return None
    base = previous_result(previous_answer, english)
    if base is None:
        return None
    kind, operand = parsed
    if kind == "add":
        result = base + operand
    elif kind == "sub":
        result = base - operand
    elif kind == "mul":
        result = base * operand
    elif kind == "div":
        if operand == 0:
            return None
        result = base / operand
    else:                                               # pct
        result = base * operand / 100
    if not math.isfinite(result) or abs(result) >= 1e15:
        return None
    shown = format_number(result, english)
    if not math.isclose(result, round(result, 2), abs_tol=1e-9):
        shown = ("about " if english else "etwa ") + shown            # 10 durch 3 -> „etwa 3,33“
    template = _TEMPLATES[kind][1 if english else 0]
    return template.format(a=format_number(base, english), b=format_number(operand, english), r=shown)

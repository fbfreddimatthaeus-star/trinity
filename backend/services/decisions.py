"""
Jev-Prinzip — typsichere interne Entscheidungen (TRINITY_Zieldatei.md,
"Technische Langzeit-Konzepte"; Nutzer-Auftrag 2026-09-25).

    "Modelle geben keine freien Antworten sondern strukturierte Entscheidungen
     mit Wahrscheinlichkeiten in maschinenlesbaren Formaten."

Dieses Modul ist der eine Katalog aller Entscheidungen, die Trinitys Agenten
untereinander austauschen (Schritt 1 vom 2026-09-20 war `StageCommand` im
Orchestrator — die Klasse lebt jetzt hier, der Orchestrator importiert sie):

    RoutingDecision    welches Modell eine Antwort bekommt (ModelRouter/Fugu)
    QualityScore       wie gut eine Antwort ist (Fugu-Verifier, Nutzer-Feedback)
    BuilderValidation  ob der Bauplan im Builder gesund ist
    IntentDecision     ob ein Stichwort-Treffer wirklich der Intent ist
    WindowsCommand     geparster Windows-Befehl (vorher rohes dict)
    StageCommand       geparster Bildschirm-2-Befehl
    GoalPlan / ActionProposal   Goal Engine (Teilziele, nächster Schritt)
    Choice             Ergebnis einer Auswahl mit echter Wahrscheinlichkeit

Zwei Wege, eine Entscheidung zu erzeugen (DecisionEngine):

1. `choose()` — Auswahl aus festen Optionen. Die Wahrscheinlichkeiten kommen
   aus Ollamas `logprobs` für das erste Antwort-Token ("A"/"B"/…), sind also
   echte Modell-Wahrscheinlichkeiten. Ein kleines Modell, das "confidence":
   0.99 in sein JSON schreibt, behauptet das nur (real geprüft: qwen2.5:0.5b
   schrieb 0.9999999 zu einer falschen Einordnung). Ist Colibri eingerichtet
   und `colibri.use_for_decisions` an, kann stattdessen dessen `/v1/brio`
   die Verteilung liefern.
2. `structured()` — eine ganze Entscheidung als JSON. Über den ModelRouter mit
   Ollamas JSON-Schema-Ausgabe (`format`): das lokale Modell kann dann nur
   schema-konformes JSON erzeugen. Validiert wird immer mit Pydantic.

Parsen ist nie eine Absturzquelle (Regel 4): `parse_decision()` liefert bei
kaputtem JSON den übergebenen Default, die Schemas normalisieren unbekannte
Werte auf einen sicheren Rückfallwert statt zu werfen.
"""
from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
from collections import deque
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from backend.services.config import DEFAULT_PRIMARY_MODEL
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.decisions")

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL)
_THINK_RE = re.compile(r"<think>.*?(?:</think>|$)", re.DOTALL | re.IGNORECASE)
OPTION_LABELS = "ABCDEFGHIJ"


# ----------------------------------------------------------------------
# Hilfen
# ----------------------------------------------------------------------
def strip_think(text: str) -> str:
    """DeepSeek-R1 schreibt seine Überlegungen in <think>…</think> vor die
    Antwort — für Entscheidungen und für Nutzer-Antworten zählt nur der Rest."""
    if not isinstance(text, str):
        return ""
    return _THINK_RE.sub("", text).strip()


def _clamp01(value: Any, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if math.isnan(number):
        return default
    return max(0.0, min(1.0, number))


def extract_json(text: str) -> Any | None:
    """Das erste JSON-Objekt aus einer Modell-Antwort (Code-Fences, <think>-
    Blöcke und Text drumherum werden ignoriert). None, wenn keins drin ist."""
    if not isinstance(text, str) or not text.strip():
        return None
    raw = strip_think(text)
    fence = _JSON_FENCE_RE.search(raw)
    if fence:
        raw = fence.group(1).strip()
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        pass
    start = raw.find("{")
    while start != -1:
        depth, in_string, escaped = 0, False, False
        for index in range(start, len(raw)):
            char = raw[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(raw[start:index + 1])
                    except (json.JSONDecodeError, ValueError):
                        break
        start = raw.find("{", start + 1)
    return None


def parse_decision(model_cls: type[BaseModel], raw: Any, default: Any = None) -> Any:
    """Text/dict -> validierte Entscheidung, oder `default` (nie eine Exception)."""
    data = extract_json(raw) if isinstance(raw, str) else raw
    if not isinstance(data, dict):
        return default
    try:
        return model_cls.model_validate(data)
    except ValidationError as exc:
        logger.debug("%s nicht validierbar: %s", model_cls.__name__, exc)
        return default


def _null_to_empty(data: Any) -> Any:
    """LLMs liefern gelegentlich JSON-null statt eines leeren Felds."""
    if not isinstance(data, dict):
        return data
    return {key: ("" if value is None else value) for key, value in data.items()}


def _string_list(value: Any, limit: int = 12, max_chars: int = 240) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    items = []
    for item in value:
        if isinstance(item, (str, int, float)) and str(item).strip():
            items.append(str(item).strip()[:max_chars])
    return items[:limit]


# ----------------------------------------------------------------------
# Schemas
# ----------------------------------------------------------------------
class RoutingDecision(BaseModel):
    """Welches Modell eine Anfrage bekommt — und wie sicher das war. Jede vom
    Nutzer gestellte Anfrage bekommt eine (ModelRouter.last_decision()), sie
    landet in logs/interactions.json als `meta.routing` und ist damit genau das
    Trainingsmaterial des Fugu-Routers."""

    task_type: str = "default"
    model: str = ""
    provider: str = "ollama"
    confidence: float = 1.0
    method: str = "rule"                       # rule | learned
    reason: str = ""
    alternatives: dict[str, float] = Field(default_factory=dict)
    learned_choice: str | None = None          # was der gelernte Router wollte (auch im shadow-Modus)
    learned_confidence: float | None = None
    outcome_source: str = ""                   # wer tatsächlich geantwortet hat
    latency_ms: int = 0
    attempts: int = 0

    @field_validator("confidence")
    @classmethod
    def _conf(cls, value: float) -> float:
        return _clamp01(value, 1.0)

    @field_validator("method")
    @classmethod
    def _method(cls, value: str) -> str:
        return value if value in ("rule", "learned") else "rule"


QUALITY_CATEGORIES = ("ok", "incorrect", "incomplete", "off_topic", "unclear", "style", "routing_error", "other")


class QualityScore(BaseModel):
    """Bewertung einer Antwort, Skala 1-5 (Zieldatei-Beispiel: score=3.2,
    needs_improvement=True, category="routing_error")."""

    score: float = 3.0
    needs_improvement: bool = False
    category: str = "ok"
    issues: list[str] = Field(default_factory=list)
    confidence: float = 0.5
    method: str = "llm"                         # llm | user | implicit
    model: str = ""

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        data = _null_to_empty(data)
        if isinstance(data, dict):
            data = dict(data)
            if "issues" in data:
                data["issues"] = _string_list(data["issues"], limit=6)
            if data.get("needs_improvement") == "":
                data.pop("needs_improvement")
        return data

    @field_validator("score", mode="before")
    @classmethod
    def _score(cls, value: Any) -> float:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 3.0
        if math.isnan(number):
            return 3.0
        return max(1.0, min(5.0, number))

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, value: Any) -> str:
        text = str(value or "").strip().lower()
        if not text:
            return "ok"
        return text if text in QUALITY_CATEGORIES else "other"

    @field_validator("confidence", mode="before")
    @classmethod
    def _confidence(cls, value: Any) -> float:
        return _clamp01(value, 0.5)

    @model_validator(mode="after")
    def _consistent(self) -> "QualityScore":
        # Eine schlechte Note ohne Verbesserungsbedarf ist ein Widerspruch —
        # die Note gewinnt (kleine Modelle vergessen das Flag gern).
        if self.score < 3.0:
            self.needs_improvement = True
        return self

    @property
    def reward(self) -> float:
        """Note 1..5 -> Belohnung 0..1 für den Fugu-Router."""
        return (self.score - 1.0) / 4.0

    @staticmethod
    def llm_json_schema() -> dict:
        return {
            "type": "object",
            "properties": {
                "score": {"type": "number", "minimum": 1, "maximum": 5},
                "needs_improvement": {"type": "boolean"},
                "category": {"type": "string", "enum": list(QUALITY_CATEGORIES)},
                "issues": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["score", "needs_improvement", "category", "issues"],
        }


class BuilderValidation(BaseModel):
    """Ist Trinitys Bauplan (Builder) gesund? `probability` = Anteil der
    Bausteine ohne Fehler (0..1), `warnings` maschinenlesbare Kürzel wie
    "model_missing:qwen2.5-coder:14b" oder "high_latency"."""

    valid: bool = True
    warnings: list[str] = Field(default_factory=list)
    probability: float = 1.0
    checked: int = 0

    @field_validator("probability")
    @classmethod
    def _prob(cls, value: float) -> float:
        return _clamp01(value, 1.0)


class IntentDecision(BaseModel):
    intent: str
    confidence: float = 1.0
    probabilities: dict[str, float] = Field(default_factory=dict)
    method: str = "keyword"                     # keyword | logprobs | brio | fallback
    model: str = ""
    overridden_from: str | None = None


class Choice(BaseModel):
    """Ergebnis von DecisionEngine.choose(): gewählte Option + Verteilung."""

    option: str | None = None
    probabilities: dict[str, float] = Field(default_factory=dict)
    confidence: float = 0.0
    entropy: float = 0.0
    method: str = "fallback"                    # logprobs | brio | fallback
    model: str = ""
    latency_ms: int = 0

    @property
    def usable(self) -> bool:
        return self.method != "fallback" and self.option is not None


WINDOWS_ACTIONS = (
    "open_app", "switch_window", "copy_file", "move_file", "clipboard_set",
    "open_browser", "open_file", "open_url", "close_app",
)
_WINDOWS_ARG_KEYS = ("name", "title", "src", "dst", "text", "url", "path")


class WindowsCommand(BaseModel):
    """Geparster Windows-Befehl (Orchestrator.handle_windows) — vorher ein rohes
    dict. Unbekannte Aktionen werden zu "unknown", args sind immer Strings."""

    action: str = "unknown"
    args: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        data = dict(data)
        raw_args = data.get("args")
        args: dict[str, str] = {}
        if isinstance(raw_args, dict):
            for key, value in raw_args.items():
                if value is None:
                    continue
                if isinstance(value, (list, dict)):
                    value = json.dumps(value, ensure_ascii=False)
                args[str(key)] = str(value)
        data["args"] = args
        if data.get("action") is None:
            data["action"] = "unknown"
        return data

    @field_validator("action")
    @classmethod
    def _known(cls, value: str) -> str:
        value = str(value or "").strip()
        return value if value in WINDOWS_ACTIONS else "unknown"

    @staticmethod
    def llm_json_schema() -> dict:
        return {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": [*WINDOWS_ACTIONS, "unknown"]},
                "args": {"type": "object", "properties": {key: {"type": "string"} for key in _WINDOWS_ARG_KEYS}},
            },
            "required": ["action", "args"],
        }


class StageCommand(BaseModel):
    """Jev-Prinzip, erster Schritt (2026-09-20, damals in orchestrator.py):
    ersetzt das rohe dict aus dem handle_stage()-LLM-JSON-Parse. Unbekannte
    Werte fallen auf "unknown" zurück (Regel 4), null-Felder werden zu leeren
    Strings (das LLM liefert "src": null bei action="clear")."""

    action: str = "unknown"
    kind: str = "unknown"
    src: str = ""
    title: str = ""

    @model_validator(mode="before")
    @classmethod
    def _null_to_empty(cls, data):
        return _null_to_empty(data)

    @field_validator("action")
    @classmethod
    def _known_action(cls, v: str) -> str:
        return v if v in ("show", "clear") else "unknown"

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, v: str) -> str:
        return v if v in ("url", "note") else "unknown"

    @staticmethod
    def llm_json_schema() -> dict:
        return {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["show", "clear", "unknown"]},
                "kind": {"type": "string", "enum": ["url", "note", "unknown"]},
                "src": {"type": "string"},
                "title": {"type": "string"},
            },
            "required": ["action", "kind", "src", "title"],
        }


# --- Goal Engine ------------------------------------------------------------
GOAL_TYPES = ("business", "personal", "technical")
GOAL_TYPE_LABELS = {"business": "Geschäftlich", "personal": "Persönlich", "technical": "Technisch"}
_GOAL_TYPE_ALIASES = {
    "geschäftlich": "business", "geschaeftlich": "business", "business": "business", "beruflich": "business",
    "karriere": "business", "finanziell": "business", "persönlich": "personal", "persoenlich": "personal",
    "personal": "personal", "privat": "personal", "gesundheit": "personal", "technisch": "technical",
    "technical": "technical", "tech": "technical", "software": "technical",
}
ACTION_KINDS = ("research", "learn", "note", "task")
PLAN_EXTRA_LISTS = ("open_questions", "assumptions", "risks", "resources", "decision_points")


def normalize_goal_type(value: Any) -> str:
    text = str(value or "").strip().lower()
    return _GOAL_TYPE_ALIASES.get(text, "personal" if not text else ("technical" if "tech" in text else "personal"))


class GoalPlan(BaseModel):
    """Zerlegung eines Langzeit-Ziels (Goal Engine: "Trinity bricht Ziele in
    Teilziele auf")."""

    title: str
    goal_type: str = "personal"
    why: str = ""
    success_criteria: list[str] = Field(default_factory=list)
    horizon: str = ""
    milestones: list[str] = Field(default_factory=list)
    # Zieldatei 39.3: nur, was der Nutzer genannt hat. Leer statt erfunden.
    open_questions: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    resources: list[str] = Field(default_factory=list)
    decision_points: list[str] = Field(default_factory=list)
    effort: str = ""

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        data = _null_to_empty(data)
        if isinstance(data, dict):
            data = dict(data)
            data["success_criteria"] = _string_list(data.get("success_criteria"), limit=6)
            for key in PLAN_EXTRA_LISTS:
                data[key] = _string_list(data.get(key), limit=5, max_chars=160)
            data["effort"] = str(data.get("effort") or "").strip()[:160]
            raw_milestones = data.get("milestones")
            if isinstance(raw_milestones, list):
                # Manche Modelle liefern [{"title": ...}] statt ["..."].
                raw_milestones = [m.get("title") if isinstance(m, dict) else m for m in raw_milestones]
            data["milestones"] = _string_list(raw_milestones, limit=8, max_chars=160)
            # Live gesehen: "… in 1 Monat." -> im Satz "das erste: … in 1 Monat.." ein Punkt zu viel.
            data["milestones"] = [m.rstrip(" .;") for m in data["milestones"] if m.rstrip(" .;")]
            data["goal_type"] = normalize_goal_type(data.get("goal_type") or data.get("type"))
            for key in ("title", "why", "horizon"):
                if key in data:
                    data[key] = str(data[key]).strip()[:400]
        return data

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = value.strip().strip("\"'").strip()
        if not value:
            raise ValueError("Ziel ohne Titel")
        return value[:120]

    @staticmethod
    def llm_json_schema() -> dict:
        return {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "goal_type": {"type": "string", "enum": list(GOAL_TYPES)},
                "why": {"type": "string"},
                "success_criteria": {"type": "array", "items": {"type": "string"}},
                "horizon": {"type": "string"},
                "milestones": {"type": "array", "items": {"type": "string"}},
                **{key: {"type": "array", "items": {"type": "string"}} for key in PLAN_EXTRA_LISTS},
                "effort": {"type": "string"},
            },
            "required": ["title", "goal_type", "why", "success_criteria", "horizon", "milestones"],
        }


class ActionProposal(BaseModel):
    """Ein konkreter nächster Schritt zu einem Ziel, den Trinity zur
    Genehmigung vorschlägt. `kind` begrenzt, was eine Genehmigung auslösen
    kann: recherchieren, lernen, eine Notiz schreiben oder eine Aufgabe für
    den Nutzer notieren — nie eine Aktion nach außen (Zieldatei ④)."""

    title: str
    rationale: str = ""
    kind: str = "task"
    query: str = ""
    milestone: str = ""
    effort_minutes: int = 30

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        data = _null_to_empty(data)
        if isinstance(data, dict):
            data = dict(data)
            for key in ("title", "rationale", "query", "milestone"):
                if key in data:
                    data[key] = str(data[key]).strip()[:400]
        return data

    @field_validator("title")
    @classmethod
    def _title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Vorschlag ohne Titel")
        return value[:160]

    @field_validator("kind", mode="before")
    @classmethod
    def _kind(cls, value: Any) -> str:
        text = str(value or "").strip().lower()
        return text if text in ACTION_KINDS else "task"

    @field_validator("effort_minutes", mode="before")
    @classmethod
    def _effort(cls, value: Any) -> int:
        try:
            return max(5, min(480, int(float(value))))
        except (TypeError, ValueError):
            return 30

    @staticmethod
    def llm_json_schema() -> dict:
        return {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "rationale": {"type": "string"},
                "kind": {"type": "string", "enum": list(ACTION_KINDS)},
                "query": {"type": "string"},
                "milestone": {"type": "string"},
                "effort_minutes": {"type": "integer"},
            },
            "required": ["title", "rationale", "kind", "query", "milestone", "effort_minutes"],
        }


class DecisionOption(BaseModel):
    """Eine Option der Entscheidungs-Akte (Zieldatei 42.2) — alle Felder sind Einschätzungen des Modells."""

    name: str
    pros_short: list[str] = Field(default_factory=list)
    cons_short: list[str] = Field(default_factory=list)
    pros_long: list[str] = Field(default_factory=list)
    cons_long: list[str] = Field(default_factory=list)
    costs_risks: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        data = _null_to_empty(data)
        if isinstance(data, str):
            data = {"name": data}
        if isinstance(data, dict):
            data = dict(data)
            data["name"] = str(data.get("name") or data.get("title") or "").strip()[:160]
            for key in ("pros_short", "cons_short", "pros_long", "cons_long", "costs_risks"):
                data[key] = _string_list(data.get(key), limit=6)
        return data

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        if not value:
            raise ValueError("Option ohne Namen")
        return value


class DecisionDraft(BaseModel):
    """Entwurf einer Entscheidungs-Akte (Zieldatei 42, Trinity Personal, Schritt 7). Das Modell liefert NUR
    Einschätzungen: keine Fakten und Quellen, keine Gewichtung und nie die Wahl des Nutzers — die stehen nicht im
    Schema (42.2/42.3, 8.1)."""

    goal: str = ""
    options: list[DecisionOption] = Field(default_factory=list)
    criteria: list[str] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
    missing_info: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    counterarguments: list[str] = Field(default_factory=list)
    leaning: str = ""
    deciding_criteria: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        data = _null_to_empty(data)
        if isinstance(data, dict):
            data = dict(data)
            options = data.get("options")
            valid = []
            for item in options if isinstance(options, list) else []:
                try:
                    valid.append(DecisionOption.model_validate(item))
                except ValidationError:
                    continue
            data["options"] = valid[:6]
            for key in ("criteria", "assumptions", "missing_info", "dependencies", "uncertainties",
                        "counterarguments", "deciding_criteria"):
                data[key] = _string_list(data.get(key), limit=8)
            for key in ("goal", "leaning"):
                data[key] = str(data.get(key) or "").strip()[:400]
        return data

    @staticmethod
    def llm_json_schema() -> dict:
        texts = {"type": "array", "items": {"type": "string"}}
        option = {
            "type": "object",
            "properties": {"name": {"type": "string"}, "pros_short": texts, "cons_short": texts, "pros_long": texts,
                           "cons_long": texts, "costs_risks": texts},
            "required": ["name", "pros_short", "cons_short", "pros_long", "cons_long", "costs_risks"],
        }
        return {
            "type": "object",
            "properties": {
                "goal": {"type": "string"},
                "options": {"type": "array", "items": option},
                "criteria": texts, "assumptions": texts, "missing_info": texts, "dependencies": texts,
                "uncertainties": texts, "counterarguments": texts,
                "leaning": {"type": "string"},
                "deciding_criteria": texts,
            },
            "required": ["goal", "options", "criteria", "assumptions", "missing_info", "dependencies",
                         "uncertainties", "counterarguments", "leaning", "deciding_criteria"],
        }


class LearningCardDraft(BaseModel):
    """Eine vorgeschlagene Lernkarte (Zieldatei 41, Trinity Personal, Schritt 10)."""

    front: str
    back: str

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        data = _null_to_empty(data)
        if isinstance(data, dict):
            data = {"front": " ".join(str(data.get("front") or "").split())[:240],
                    "back": " ".join(str(data.get("back") or "").split())[:500]}
        return data


class LearningProposal(BaseModel):
    """Vorschlag für Plan-Schritte oder Lernkarten (Zieldatei 41). Bewusst ohne Feld für Niveau, Bewertung oder
    Prüfungsanforderungen — das Modell kann so etwas gar nicht abliefern (41.2/41.3)."""

    steps: list[str] = Field(default_factory=list)
    cards: list[LearningCardDraft] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _normalize(cls, data: Any) -> Any:
        data = _null_to_empty(data)
        if isinstance(data, dict):
            data = dict(data)
            data["steps"] = _string_list(data.get("steps"), limit=8, max_chars=200)
            valid = []
            for item in data.get("cards") if isinstance(data.get("cards"), list) else []:
                try:
                    card = LearningCardDraft.model_validate(item)
                except ValidationError:
                    continue
                if card.front and card.back:
                    valid.append(card)
            data["cards"] = valid[:10]
        return data

    @staticmethod
    def llm_json_schema() -> dict:
        card = {"type": "object", "properties": {"front": {"type": "string"}, "back": {"type": "string"}},
                "required": ["front", "back"]}
        return {"type": "object",
                "properties": {"steps": {"type": "array", "items": {"type": "string"}},
                               "cards": {"type": "array", "items": card}},
                "required": ["steps", "cards"]}


# ----------------------------------------------------------------------
# DecisionEngine — "kleines lokales Modell für interne Entscheidungen"
# ----------------------------------------------------------------------
def _entropy(probabilities: dict[str, float]) -> float:
    return -sum(p * math.log(p) for p in probabilities.values() if p > 0)


class DecisionEngine:
    """Erzeugt Jev-Entscheidungen. Spricht für `choose()` direkt mit
    LocalLLMService (gleicher Präzedenzfall wie das Reflex-Modell in
    TrinityCore: ein eigenes, kleines Modell ohne Fallback-Kette — scheitert
    es, entscheidet der Aufrufer regelbasiert) und für `structured()` mit dem
    ModelRouter (Regel 1: Claude/Cloud nur über den Router)."""

    def __init__(self, settings: dict, local_llm_service=None, model_router=None, colibri_service=None):
        self.enabled = bool(cfg_get(settings, "jev.enabled", True))
        # Leer = das lokale Hauptmodell. Real gemessen (2026-09-25, 9 echte und
        # konstruierte Sätze "Befehl oder Gespräch?"): qwen2.5:14b 9/9 richtig in
        # ~0,5 s (warm), qwen2.5:0.5b nur 4/9 — für diese Entscheidungen zu schwach.
        primary = str(cfg_get(settings, "local_llm.primary_model", DEFAULT_PRIMARY_MODEL) or DEFAULT_PRIMARY_MODEL)
        self.decision_model = str(cfg_get(settings, "jev.decision_model", "") or "") or primary
        self.timeout = float(cfg_get(settings, "jev.decision_timeout_seconds", 10) or 10)
        # Liegt das Entscheidungsmodell nicht im Speicher, muss Ollama es erst
        # laden (14B: ~20 s) — dann gilt dieses längere Limit.
        self.cold_timeout = float(cfg_get(settings, "jev.cold_decision_timeout_seconds", 45) or 45)
        self.structured_output = bool(cfg_get(settings, "jev.structured_output", True))
        self.use_brio = bool(cfg_get(settings, "colibri.use_for_decisions", False))
        self.local = local_llm_service
        self.router = model_router
        self.colibri = colibri_service
        self._lock = threading.Lock()
        # Die letzten Entscheidungen fürs Debugging/Panel — bewusst NICHT jede
        # in logs/interactions.json (das wären mehrere Einträge pro Turn).
        self.recent: deque = deque(maxlen=50)
        self.stats = {"choose": 0, "choose_fallback": 0, "structured": 0, "structured_fallback": 0}

    def _remember(self, kind: str, payload: dict) -> None:
        with self._lock:
            self.recent.append({"kind": kind, "at": time.time(), **payload})

    # ------------------------------------------------------------------
    def choose(
        self,
        question: str,
        options: dict[str, str],
        context: str = "",
        model: str | None = None,
        timeout: float | None = None,
    ) -> Choice:
        """Wählt eine Option aus `options` ({schlüssel: beschreibung}, max. 10).
        Nie eine Exception: ohne Modell/bei Fehler kommt `method="fallback"`
        mit Gleichverteilung zurück (`Choice.usable` ist dann False)."""
        keys = [str(key) for key in list(options)[: len(OPTION_LABELS)]]
        uniform = {key: 1.0 / len(keys) for key in keys} if keys else {}
        fallback = Choice(option=None, probabilities=uniform, confidence=0.0, entropy=_entropy(uniform))
        if not self.enabled or not keys:
            return fallback
        started = time.monotonic()
        self.stats["choose"] += 1

        if self.use_brio and self.colibri is not None and getattr(self.colibri, "enabled", False):
            try:
                result = self.colibri.brio(question, [f"{key}: {options[key]}" for key in keys], state=context)
                probs = {keys[i]: float(p) for i, p in enumerate(result.get("probabilities", [])[: len(keys)])}
                total = sum(probs.values())
                if total > 0:
                    probs = {k: v / total for k, v in probs.items()}
                    best = max(probs, key=probs.get)
                    choice = Choice(
                        option=best, probabilities=probs, confidence=probs[best], entropy=_entropy(probs),
                        method="brio", model=getattr(self.colibri, "model", "colibri"),
                        latency_ms=int((time.monotonic() - started) * 1000),
                    )
                    self._remember("choose", {"question": question[:200], **choice.model_dump()})
                    return choice
            except Exception as exc:  # noqa: BLE001 — Colibri ist optional, Ollama bleibt der Standardweg
                logger.debug("Colibri-Brio-Entscheidung fehlgeschlagen, nutze Ollama: %s", exc)

        if self.local is None:
            self.stats["choose_fallback"] += 1
            return fallback
        labels = OPTION_LABELS[: len(keys)]
        lines = [f"{label}) {options[key]}" for label, key in zip(labels, keys)]
        prompt = (
            (f"{context.strip()}\n\n" if context and context.strip() else "")
            + f"Frage: {question.strip()}\n\nOptionen:\n" + "\n".join(lines)
            + "\n\nAntwort (nur der Buchstabe):"
        )
        system = (
            "Du triffst eine interne Entscheidung für den Assistenten Trinity. "
            "Antworte ausschließlich mit dem Buchstaben der passenden Option."
        )
        used_model = model or self.decision_model
        if timeout is None:
            loaded = None
            is_loaded = getattr(self.local, "is_model_loaded", None)
            if callable(is_loaded):
                try:
                    loaded = is_loaded(used_model)
                except Exception:  # noqa: BLE001 — im Zweifel das längere Limit
                    loaded = None
            timeout = self.timeout if loaded else self.cold_timeout
        try:
            distribution = self.local.first_token_distribution(
                used_model, system, [{"role": "user", "content": prompt}], top_k=10, timeout=timeout,
            )
        except Exception as exc:  # noqa: BLE001 — Regel 4: der Aufrufer entscheidet dann regelbasiert
            logger.debug("Entscheidung per logprobs fehlgeschlagen (%s): %s", used_model, exc)
            self.stats["choose_fallback"] += 1
            return fallback

        mass = {label: 0.0 for label in labels}
        for token, logprob in distribution:
            label = token.strip().strip(")").strip(".").upper()
            if label in mass and logprob > -50:
                mass[label] += math.exp(logprob)
        total = sum(mass.values())
        if total <= 1e-9:
            self.stats["choose_fallback"] += 1
            return fallback.model_copy(update={"model": used_model})
        probs = {key: mass[label] / total for label, key in zip(labels, keys)}
        best = max(probs, key=probs.get)
        choice = Choice(
            option=best, probabilities=probs, confidence=probs[best], entropy=_entropy(probs),
            method="logprobs", model=used_model, latency_ms=int((time.monotonic() - started) * 1000),
        )
        self._remember("choose", {"question": question[:200], **choice.model_dump()})
        return choice

    # ------------------------------------------------------------------
    def structured(
        self,
        schema_cls: type[BaseModel],
        system_prompt: str,
        prompt: str,
        task_type: str = "default",
        timeout_seconds: float | None = None,
        default: Any = None,
    ) -> Any:
        """Eine Entscheidung als validiertes Pydantic-Objekt (oder `default`).
        Läuft über ModelRouter.ask() mit JSON-Schema-Ausgabe für lokale Modelle
        (`response_format`); Cloud-/Claude-Stufen bekommen denselben Prompt und
        werden genauso validiert. Nie eine Exception."""
        if self.router is None:
            return default
        self.stats["structured"] += 1
        kwargs: dict[str, Any] = {"task_type": task_type}
        schema_fn = getattr(schema_cls, "llm_json_schema", None)
        if self.structured_output and callable(schema_fn):
            kwargs["response_format"] = schema_fn()
        if timeout_seconds is not None:
            kwargs["timeout_seconds"] = timeout_seconds
        try:
            result = self.router.ask(system_prompt, [{"role": "user", "content": prompt}], **kwargs)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Strukturierte Entscheidung (%s) fehlgeschlagen: %s", schema_cls.__name__, exc)
            self.stats["structured_fallback"] += 1
            return default
        if not isinstance(result, dict) or result.get("source") == "fallback":
            self.stats["structured_fallback"] += 1
            return default
        parsed = parse_decision(schema_cls, result.get("text", ""), default=None)
        if parsed is None:
            self.stats["structured_fallback"] += 1
            logger.info("%s: Modell-Antwort war kein gültiges Schema: %r", schema_cls.__name__, str(result.get("text"))[:200])
            return default
        self._remember("structured", {"schema": schema_cls.__name__, "source": result.get("source", "")})
        return parsed

    def public_state(self) -> dict:
        with self._lock:
            recent = list(self.recent)[-10:]
        return {
            "enabled": self.enabled, "decision_model": self.decision_model,
            "structured_output": self.structured_output, "use_brio": self.use_brio,
            "stats": dict(self.stats), "recent": recent,
        }

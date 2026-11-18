"""
Spezialisten der Ziel-Architektur (TRINITY_Zieldatei.md, "Ziel-Architektur — Modell-Routing") —
Linie Z, Schritt 3a (2026-10-21): VORBEREITET, ALLES AUS. Noch nicht im ModelRouter verdrahtet.

Rollen (der lokale Orchestrator qwen2.5:7b wählt per Jev, welche eine Anfrage braucht). Nutzer-Entscheidung
2026-10-22: nur die Modelle der Ziel-Architektur (Haupt- und Backup-Modell je Rolle), keine anderen:
  code           Code & Software          OpenRouter Free: Poolside Laguna S 2.1 / XS 2.1, Cohere North Mini Code
  large_context  riesige Kontexte, Repos  Gemini (Google AI Studio) — 2.5 Flash/1.5 Pro hat Google für neue
                                          Nutzer abgeschaltet (26.09.), daher das Gemini-Modell aus api_providers
  research       Deep Research & Logik    OpenRouter Free: DeepSeek-R1, Qwen3 Reasoning
  fast           Echtzeit-Eilfragen       Groq: Llama 3.3 70B, Mixtral 8x7B
  extract        Text -> JSON             OpenRouter Free: Liquid LFM 2.5
  evaluate       Gespräche bewerten       OpenRouter Free: Respan
  decide         Wahrscheinlichkeiten     OpenRouter Free: Inception Mercury Decide
Ist ein Modell (gerade) nicht gelistet — z.B. gibt es DeepSeek-R1 und Mercury am 22.10. nicht als :free —,
bleibt die Rolle lokal; es wird nie auf ein fremdes Modell ausgewichen.

Es geht NICHTS hinaus, solange nicht alles gilt (target() nennt jeweils den Grund):
  1. specialists.enabled und die Rolle selbst sind eingeschaltet (Standard: aus)
  2. die Datenschleuse ist aktiv (S1.6, data_gate.py; abschaltbar mit data_gate.enabled)
  3. Rollen, die GESPRÄCHE nach draußen schicken (fast, evaluate), nur zu Anbietern, die die Datenschleuse
     für Gespräche freigibt (data_gate.conversation_providers; Nutzer-Entscheidung 2026-10-22: Groq) —
     alle anderen brauchen specialists.allow_conversation
  4. der Anbieter ist nutzbar (aktiviert, Key, SDK) und ein passendes Modell steht in seiner Liste
Modellnamen nie fest: `model` aus settings.json, sonst die Stichwörter (`hints`) gegen die aktuelle
Modellliste des Anbieters; bei OpenRouter nur IDs mit ":free" (S1.7).
"""
from __future__ import annotations

import logging
import re
from typing import Any

from backend.services import policy_engine
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.specialists")

ROLES: dict[str, dict[str, Any]] = {
    "code": {"label": "Code schreiben, Fehler beheben, Tests", "provider": "openrouter",
             "hints": ("laguna-s-2.1", "laguna-xs-2.1", "north-mini-code"), "conversation": False},
    "large_context": {"label": "sehr lange Texte, ganze Dokumente oder Repositories", "provider": "gemini",
                      "hints": (), "provider_default": True, "conversation": False},
    "research": {"label": "Recherche, Logik, Mathematik, schwierige Begründungen", "provider": "openrouter",
                 "hints": ("deepseek-r1", "qwen3"), "conversation": False},
    # Llama 3.3 70B/Mixtral gibt es bei Groq nicht mehr (22.10.) — Nutzer-Entscheidung: gpt-oss-120b
    "fast": {"label": "kurze Alltagsfragen, die sofort beantwortet werden sollen", "provider": "groq",
             "hints": ("gpt-oss-120b", "llama-3.3-70b", "mixtral-8x7b"), "conversation": True},
    "extract": {"label": "aus Freitext strukturierte Daten (JSON) machen", "provider": "openrouter",
                "hints": ("lfm-2.5",), "conversation": False},
    "evaluate": {"label": "ein Gespräch oder einen Text bewerten", "provider": "openrouter",
                 "hints": ("respan",), "conversation": True},
    "decide": {"label": "Wahrscheinlichkeiten und Unsicherheit einer Entscheidung", "provider": "openrouter",
               "hints": ("mercury",), "conversation": False},
}
LOCAL = "local"

# ----------------------------------------------------------------------
# Rolle "fast" im Gespräch (Nutzer-Entscheidung 2026-10-22): kurze Alltags- und Wissensfragen zuerst zu Groq,
# alles mit Bezug zum Nutzer, zu Trinity oder zum laufenden Gespräch bleibt lokal — Groq sieht weder das
# Gedächtnis noch den Gesprächsverlauf (Datenschleuse), dort wäre die Antwort falsch oder erfunden.
# ----------------------------------------------------------------------
FAST_MAX_CHARS = 300
# Nutzer-Entscheidung 2026-10-29: auch Erklär-/Warum-Fragen („reasoning“) ohne Persönliches zuerst zu Groq — lokal
# erklärte qwen2.5:7b „Warum ist der Himmel blau?“ falsch („ausradiert und diffraktiert“, Fähigkeiten-Test 28.10.)
FAST_TASK_TYPES = frozenset({"chat", "default", "quick", "research", "reasoning"})
# Jev (lokaler Orchestrator) hält eine Frage erst ab dieser Sicherheit für persönlich -> lokal
FAST_JEV_THRESHOLD = 0.6
# "Erzähl mir …", "Kannst du mir sagen …", "Tell me …": der Nutzer ist nur Empfänger, nicht Thema.
# Tagestest 2026-10-30 (lange Sitzung d07, seit 27.10. in 8 von 10 Läufen): „Empfiehl mir ein gutes Buch über die
# Geschichte Europas.“ galt als persönlich — das lokale 7B erfand Bücher und Autoren („John Ledwith“, „Veit Haubold“)
_RECIPIENT_RE = re.compile(
    r"\b(?:erzähl\w*|erzaehl\w*|sag\w*|zeig\w*|erklär\w*|erklaer\w*|gib|nenn\w*|beschreib\w*|hilf|verrat\w*|"
    r"empfiehl|empfehl\w*|schlag)"
    r"\s+(?:du\s+)?mir\b|\b(?:kannst|könntest|koenntest|würdest|wuerdest)\s+du\s+mir\b|"
    r"\b(?:tell|show|give|explain to|help)\s+me\b|\b(?:can|could|would) you tell me\b", re.IGNORECASE)
_PERSONAL_RE = re.compile(r"\b(?:ich|mich|mir|mein\w*|wir|uns|unser\w*|i|i'm|i've|me|my|mine|we|us|our|ours)\b",
                          re.IGNORECASE)
_MEMORY_RE = re.compile(r"erinner|weißt du noch|weisst du noch|gestern|vorhin|letzte woche|neulich|merk dir|"
                        r"notier|remember|yesterday|earlier today|last week", re.IGNORECASE)
# Fähigkeiten-Test 2026-10-28 (echt): „Wie viele Planeten hat unser Sonnensystem?“ -> lokal „neun“, „Wie öffne ich den
# Task-Manager?“ -> erfundener Befehl. Ein Pronomen allein macht eine Frage nicht persönlich: „ich“ gleich nach einem
# Fragewort („Wie öffne ich …“, „Kann ich …“) und „wir/uns/unser“ heißen nur „vielleicht“ (fast_local_reason ->
# "pronomen") — dann entscheidet Jev. Possessiva (mein, mir, mich), andere Ich-Sätze und Lebens-Wörter bleiben lokal.
# 2026-10-29 (Datenschutz-Stresstest): nur nach Anleitungs-Anfängen („Wie öffne ich …“, „Kann ich …“, „Wo finde
# ich …“) — „Was trinke ich morgens?“, „Welche Sprache lerne ich?“, „What do I do for a living?“ fragen nach dem
# eigenen Leben und gehen nie zu Groq; Jev irrte bei „Was mache ich beruflich?“ (lange Sitzung f04)
_WEAK_I_RE = re.compile(
    r"^(\s*(?:wie|wo|kann|könnte|koennte|darf|muss|soll|sollte)\b"
    r"(?:\s+[\w-]+){0,2}?)\s+ich\b|"
    r"^(\s*(?:how|where|can|could|should)\b(?:\s+[\w-]+){0,2}?)\s+i\b", re.IGNORECASE)
_WEAK_WE_RE = re.compile(r"\b(?:wir|uns|unser\w*|we|us|our|ours)\b", re.IGNORECASE)
_LIFE_RE = re.compile(
    r"\b(?:gern|gerne|lieblings\w*|mag|magst|heute|morgen|gestern|nächste\w*|naechste\w*|letzte\w*|termin\w*|"
    r"geburtstag\w*|urlaub\w*|familie|frau|mann|freund\w*|mutter|vater|eltern|schwester|bruder|kind\w*|chef\w*|"
    r"arbeit\w*|job|heiße|heisse|wohne|bin|war|habe|hab|hatte|fahren|fliegen|ziehen|"
    # 2026-10-29 (echt, lange Sitzung f04): „Was mache ich beruflich?“ ging zu Groq — Jev hielt es diesmal für
    # allgemein. Beruf/Ausbildung, Pläne und Wochenende sind mit „ich/wir“ immer persönlich
    r"beruf\w*|studier\w*|studium|ausbildung|schule|wohnort|plan|plans|plän\w*|vorhab\w*|wochenende|weekend|"
    r"live|living|work|study|born|"
    # 2026-10-29 (echt, Grenzfälle g06): „Why do we have leap years?“ blieb lokal — „have/had/was“ sind im Englischen
    # bloße Hilfsverben; „I have …“ ist über das „I“ ohnehin persönlich
    r"like|favou?rite|today|tomorrow|yesterday|birthday|wife|husband|friend\w*|mother|father|boss|am)\b"
    # „What did I have for lunch?“, „Where was I?“ — eigene Erlebnisse; „How do I …“ bleibt eine Anleitung
    r"|\b(?:did|was|were|have|had)\s+i\b",
    re.IGNORECASE)


# Tagestest-Befund „redewendung-mir-lokal“ (31.10., echt, t1031-12/Trainingslager b15): „Öffne mir mal die Augen: Warum
# ist der Himmel eigentlich blau?“ galt wegen „mir“ als persönlich, das lokale 7B erklärte die Physik falsch. Ein kurzer
# Vorspann vor „: “ zählt nicht, wenn er selbst nichts Persönliches trägt (kein ich/mein/wir, kein Lebens-Wort) — dann
# entscheidet die Frage dahinter. „Mein Arzt sagt …: Was ist Insulin?“ bleibt lokal.
IDIOM_LEAD_MAX_WORDS = 6
_STRONG_PERSONAL_RE = re.compile(r"\b(?:ich|mein\w*|wir|uns|unser\w*|i|i'm|i've|my|mine|we|us|our|ours)\b",
                                 re.IGNORECASE)


def _without_idiom_lead(text: str) -> str:
    parts = re.split(r":\s+", text, maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        return text
    lead, rest = parts
    if len(lead.split()) > IDIOM_LEAD_MAX_WORDS or _STRONG_PERSONAL_RE.search(lead) or _LIFE_RE.search(lead):
        return text
    return rest.strip()


def _only_weak_pronouns(text: str) -> bool:
    """Steckt das Persönliche nur in einem „Wie … ich“ oder einem „wir/unser“, ohne Lebens-Bezug?"""
    if _LIFE_RE.search(text):
        return False
    rest = _WEAK_I_RE.sub(lambda m: m.group(1) or m.group(2) or "", text)
    return not _PERSONAL_RE.search(_WEAK_WE_RE.sub(" ", rest))


_FOLLOWUP_RE = re.compile(r"^\s*(?:und|aber|also|dann|das|dies\w*|davon|dazu|darüber|"
                          r"and|but|so|then|that|this|it|what about)\b", re.IGNORECASE)
# „Warum …“ ist nur dann eine Anschlussfrage, wenn sie kurz ist („Warum?“, „Wieso nicht?“) oder sich auf etwas
# Vorheriges bezieht („Warum gerade das?“, „Wieso ist er gestorben?“) — „Warum ist der Himmel blau?“ steht für sich.
# „es/it“ zählen nicht: meist Platzhalter („Warum regnet es?“).
_WHY_RE = re.compile(r"^\s*(?:warum|wieso|weshalb|why)\b", re.IGNORECASE)
# „das/dies“ nur als Fürwort („Erklär das genauer.“), nicht als Artikel vor einem Substantiv („Warum ist das Meer …“)
_REFERENT_RE = re.compile(r"\b(?:das|dies\w*)\b(?!\s+(?-i:[A-ZÄÖÜ]))|"
                          r"\b(?:er|sie|ihn|ihm|ihr|ihnen|dort|daran|darauf|dabei|dafür|deshalb|davon|darüber|"
                          r"that|this|these|those|he|she|they|him|her|them|there)\b", re.IGNORECASE)
WHY_FOLLOWUP_MAX_WORDS = 3
# 2026-10-29 (lange Sitzung d05): kurze Nachrichten, die auf Vorheriges zeigen, sind Anschlussfragen — seit die
# Erklärfragen zu Groq dürfen, ging „Erklär das genauer.“ sonst ohne Verlauf hinaus
SHORT_REFERENT_MAX_WORDS = 5
# Tagestest-Befund „anschluss-ohne-signalwort“ (27.–31.10., echt): „Zeig mir ein Beispiel.“ (d06) und „Gibt es das auch
# als Hörbuch?“ (d09) gingen ohne Verlauf an Groq („Hier ein Beispiel-Dialog …“, „Wenn du mir sagst, worauf du dich
# beziehst …“), „In welcher Stadt wurde er geboren?“ (t1031-05, 6 Wörter) blieb ohne Bezug. Kurze Bitten um mehr zum
# Vorigen, ein alleinstehendes „das“ („das auch“, „das?“) und Personen-Fürwörter in kurzen Fragen zeigen zurück.
CONTEXT_REQUEST_MAX_WORDS = 6
# Grenztest 2026-11-02 (echt): „Kannst du das nochmal auf Deutsch sagen?“ (7 Wörter) ging an Groq, das die vorige
# Antwort nicht kennt und seinen eigenen System-Prompt aufsagte. Wiederholen/Übersetzen der eigenen Antwort ist immer
# eine Anschlussfrage — bis REPEAT_MAX_WORDS, wenn sie sich auf das Gesagte bezieht.
REPEAT_MAX_WORDS = 12
_REPEAT_RE = re.compile(r"\b(?:noch\s*(?:ein)?mal|wiederhol\w*|übersetz\w*|uebersetz\w*|translate|repeat|again)\b",
                        re.IGNORECASE)
_SAID_RE = re.compile(r"\b(?:das|dies\w*|it|that|(?:deine|die|your)\s+(?:letzte\s+|last\s+)?(?:antwort|answer)|"
                      r"was\s+du\s+(?:gerade|eben|vorhin)\s+gesagt|what\s+you\s+(?:just\s+)?said)\b", re.IGNORECASE)
_CONTEXT_REQUEST_RE = re.compile(
    r"\b(?:beispiel\w*|genauer|ausführlicher|ausfuehrlicher|einfacher|anschaulicher|mehr\s+dazu|"
    r"noch\s*mal|nochmal|example|more\s+detail|in\s+more\s+detail|simpler)\b", re.IGNORECASE)
_STANDALONE_DAS_RE = re.compile(
    r"\b(?:das|dies(?:es)?)\s+(?:auch|genau|denn|eigentlich|wirklich|überhaupt|ueberhaupt|schon|noch|heute|jetzt)\b|"
    r"\b(?:das|dies(?:es)?)\s*[?.!]*\s*$", re.IGNORECASE)
_PERSON_REFERENT_RE = re.compile(r"\b(?:er|ihn|ihm|sein\w*|he|him|his|she)\b", re.IGNORECASE)
REFERENT_MAX_WORDS = 8
_ABOUT_YOU_EN = re.compile(r"\b(?:who are you|what are you|you|your|yourself)\b", re.IGNORECASE)
_SELF_TOPIC_EN = re.compile(r"\b(?:model|ai|voice|speech|setting|memory|remember|learn|built|programm|work|run|"
                            r"feature|capab|who are you|what are you)", re.IGNORECASE)


def fast_local_reason(text: str) -> str | None:
    """Warum diese Frage LOKAL bleibt — None heißt: sie darf zuerst zu Groq."""
    from backend.services.model_router import asks_about_trinity

    t = str(text or "").strip()
    if not t:
        return "leer"
    if len(t) > FAST_MAX_CHARS:
        return "lang"
    if asks_about_trinity(t) or (_ABOUT_YOU_EN.search(t) and _SELF_TOPIC_EN.search(t)):
        return "trinity"             # nur lokal kennt Trinity ihre echten Einstellungen (self_facts)
    if _MEMORY_RE.search(t):
        return "gedaechtnis"
    if _FOLLOWUP_RE.match(t):
        return "anschluss"
    if len(t.split()) <= REPEAT_MAX_WORDS and _REPEAT_RE.search(t) and _SAID_RE.search(t) and not re.search(
            r"[\"'‚‘„“»«]", t):        # „Übersetze 'good morning' …“ bringt den Text selbst mit
        return "anschluss"
    if _WHY_RE.match(t) and (len(t.split()) <= WHY_FOLLOWUP_MAX_WORDS or _REFERENT_RE.search(t)):
        return "anschluss"
    if len(t.split()) <= SHORT_REFERENT_MAX_WORDS and _REFERENT_RE.search(t):
        return "anschluss"
    words = len(t.split())
    if (words <= CONTEXT_REQUEST_MAX_WORDS and _CONTEXT_REQUEST_RE.search(t)) or (words <= REFERENT_MAX_WORDS and (
            _STANDALONE_DAS_RE.search(t) or _PERSON_REFERENT_RE.search(t))):
        return "anschluss"
    t = _without_idiom_lead(t)
    without_recipient = _RECIPIENT_RE.sub(" ", t)
    if _PERSONAL_RE.search(without_recipient):
        return "pronomen" if _only_weak_pronouns(without_recipient) else "persoenlich"
    return None


def data_gate_active(settings: dict | None = None) -> bool:
    """Seit Linie S Phase 2 (2026-10-22) gibt es die Datenschleuse (data_gate.py). Ist sie abgeschaltet
    (`data_gate.enabled: false`), darf kein Spezialist etwas hinausschicken."""
    return bool(cfg_get(settings or {}, "data_gate.enabled", True))


class SpecialistRouter:
    def __init__(self, settings: dict, cloud=None, decisions=None):
        self.enabled = bool(cfg_get(settings, "specialists.enabled", False))
        self.allow_conversation = bool(cfg_get(settings, "specialists.allow_conversation", False))
        from backend.services.data_gate import DEFAULT_CONVERSATION_PROVIDERS, _provider_set

        self.conversation_providers = _provider_set(cfg_get(settings, "data_gate.conversation_providers",
                                                            list(DEFAULT_CONVERSATION_PROVIDERS)))
        configured = cfg_get(settings, "specialists.roles", {}) or {}
        self.roles: dict[str, dict[str, Any]] = {}
        for name, default in ROLES.items():
            own = configured.get(name) if isinstance(configured, dict) else None
            own = own if isinstance(own, dict) else {}
            self.roles[name] = {**default, "enabled": bool(own.get("enabled", False)),
                                "provider": str(own.get("provider") or default["provider"]),
                                "model": str(own.get("model") or "").strip()}
        self.cloud = cloud
        self.decisions = decisions
        self._settings = settings

    def pick_role(self, text: str) -> tuple[str, float]:
        """Welche Rolle braucht die Anfrage? Der lokale Orchestrator entscheidet per Jev; "local" heißt:
        Trinity antwortet selbst. Ausgeschaltet oder ohne Entscheidungs-Modell immer ("local", 1.0)."""
        if not self.enabled or self.decisions is None:
            return LOCAL, 1.0
        options = {LOCAL: "Trinity kann es selbst beantworten (Alltag, Gespräch, kurze Fragen)"}
        options.update({name: role["label"] for name, role in self.roles.items() if role["enabled"]})
        if len(options) == 1:
            return LOCAL, 1.0
        choice = self.decisions.choose("Welche Fähigkeit braucht diese Anfrage?", options, context=text[:1500])
        if not choice.usable:
            return LOCAL, 0.0
        return str(choice.option), float(choice.confidence)

    def resolve_model(self, role: dict) -> str | None:
        found = self.resolve_models(role)
        return found[0] if found else None

    def resolve_models(self, role: dict) -> list[str]:
        """Alle gelisteten Modelle der Rolle in der Reihenfolge der Architektur (Haupt-, dann Backup-Modell)."""
        if role["model"]:
            return [role["model"]]
        if self.cloud is None:
            return []
        listing = self.cloud.list_models(role["provider"])
        models = [str(m) for m in listing.get("models", [])] if listing.get("ok") else []
        if role["provider"] == "openrouter":
            models = [m for m in models if m.endswith(":free")]
        result: list[str] = []
        for hint in role["hints"]:
            for model in sorted(m for m in models if hint in m.lower()):
                if model not in result:
                    result.append(model)
        if not result and role.get("provider_default"):
            from backend.services.cloud_llm_service import PROVIDERS

            default = str(cfg_get(self._settings, f"api_providers.{role['provider']}.default_model", "") or
                          PROVIDERS.get(role["provider"], {}).get("default_model") or "").strip()
            return [default] if default and default in models else []
        return result

    def target(self, role_name: str) -> tuple[str, str] | tuple[None, str]:
        """(provider, model) — oder (None, Grund), warum die Anfrage lokal bleibt."""
        role = self.roles.get(role_name)
        if role is None:
            return None, "unbekannte Rolle"
        if not self.enabled or not role["enabled"]:
            return None, "Spezialist ausgeschaltet"
        if not data_gate_active(self._settings):
            return None, "Datenschleuse abgeschaltet (data_gate.enabled)"
        if role["conversation"] and not (self.allow_conversation or role["provider"] in self.conversation_providers):
            return None, "Rolle schickt Gespräche nach draußen — braucht specialists.allow_conversation"
        if self.cloud is None or not self.cloud.is_usable(role["provider"]):
            return None, f"{role['provider']} nicht nutzbar (aktiviert, Key, SDK?)"
        model = self.resolve_model(role)
        if not model:
            return None, f"kein passendes Modell bei {role['provider']} gelistet"
        return role["provider"], model

    def status(self) -> list[dict]:
        rows = []
        for name, role in self.roles.items():
            provider, detail = self.target(name)
            rows.append({"role": name, "label": role["label"], "provider": role["provider"],
                         "active": provider is not None, "detail": detail})
        return rows


class CodeSpecialistRouter:
    """Selbstentwicklung über den Code-Spezialisten — Zieldatei, Hardware-Entscheidung: "liegt ein Free-Modell klar
    über dem lokalen und das große nicht, wird Selbstentwicklung über OpenRouter (Opt-in, durch die Schleuse)
    betrieben, lokal bleibt Fallback".

    Für CodeGenService sieht er aus wie der ModelRouter. Opt-in über dieselben Schalter wie jede Rolle:
    `specialists.enabled` und `specialists.roles.code.enabled` (Standard aus). Die Einstellungen werden je Aufruf
    frisch gelesen (`settings_fn`), damit ein Umschalten ohne Neustart gilt. Jeder Fehler, jede leere Antwort und
    jeder andere task_type -> der lokale Router wie bisher (Regel 4)."""

    # Die Code-Modelle der Architektur (Laguna, North Mini Code) denken vor dem Antworten — mit 4.096 Tokens
    # kam real oft gar kein Code (Linie S, 2026-10-22); 16k + 7 min Frist, Free kostet nichts.
    def __init__(self, local_router, cloud, settings_fn, max_tokens: int = 16384, timeout: float = 420):
        self.local = local_router
        self.cloud = cloud
        self.settings_fn = settings_fn
        self.max_tokens, self.timeout = max_tokens, timeout

    def __getattr__(self, name: str):
        # alles außer ask() (code_model, last_text, …) wie beim lokalen Router
        return getattr(self.__dict__["local"], name)

    def target(self) -> tuple[str | None, str]:
        try:
            return SpecialistRouter(self.settings_fn() or {}, cloud=self.cloud).target("code")
        except Exception as exc:  # noqa: BLE001 — kaputte Einstellungen: lokal
            return None, f"Spezialist nicht prüfbar: {exc}"

    def candidates(self) -> list[tuple[str, str]]:
        """(Anbieter, Modell) in der Reihenfolge der Architektur: Laguna S 2.1, dann die Backups (Linie S
        2026-10-22: B2 Laguna 67 %, C2 North Mini Code 71 % — gleichauf, Free-Modelle fallen aber zeitweise aus)."""
        try:
            router = SpecialistRouter(self.settings_fn() or {}, cloud=self.cloud)
            provider, _detail = router.target("code")
            if provider is None:
                return []
            return [(provider, model) for model in router.resolve_models(router.roles["code"])]
        except Exception as exc:  # noqa: BLE001 — kaputte Einstellungen: lokal
            logger.debug("Code-Spezialist nicht prüfbar: %s", exc)
            return []

    def ask(self, system_prompt, messages, task_type="code", **kwargs) -> dict:
        if task_type == "code" and self.cloud is not None:
            for provider, model in self.candidates():
                try:
                    with policy_engine.agent_scope("specialist-code"):  # nur dieser Aufruf; der lokale Rückfall bleibt beim Aufrufer
                        result = self.cloud.call_sync(provider, model, messages, system_prompt, self.max_tokens,
                                                      self.timeout, task_type="code")
                    text = str(result.get("text") or "")
                    if text.strip():
                        return {"text": text, "source": f"cloud-{provider}", "model": model}
                    logger.warning("Code-Spezialist %s/%s: leere Antwort — nächstes Modell", provider, model)
                except Exception as exc:  # noqa: BLE001 — Regel 4: Backup-Modell, dann lokal
                    logger.warning("Code-Spezialist %s/%s fehlgeschlagen (%s) — nächstes Modell", provider, model, exc)
        return self.local.ask(system_prompt, messages, task_type=task_type, **kwargs)

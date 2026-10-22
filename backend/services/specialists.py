"""
Spezialisten der Ziel-Architektur (TRINITY_Zieldatei.md, "Ziel-Architektur — Modell-Routing") —
Linie Z, Schritt 3a (2026-10-21): VORBEREITET, ALLES AUS. Noch nicht im ModelRouter verdrahtet.

Rollen (der lokale Orchestrator qwen2.5:7b wählt per Jev, welche eine Anfrage braucht):
  code           Code & Software          OpenRouter Free (Coder)
  large_context  riesige Kontexte/Bilder  Gemini (Google AI Studio)
  research       Deep Research & Logik    OpenRouter Free (DeepSeek-R1)
  fast           Echtzeit-Eilfragen       Groq (Llama 3.3 70B)
  extract        Text -> JSON             OpenRouter Free (Liquid LFM)
  evaluate       Gespräche bewerten       OpenRouter Free (Respan)
  decide         Wahrscheinlichkeiten     OpenRouter Free (Inception/Mercury)

Es geht NICHTS hinaus, solange nicht alles gilt (target() nennt jeweils den Grund):
  1. specialists.enabled und die Rolle selbst sind eingeschaltet (Standard: aus)
  2. die Datenschleuse ist aktiv (S1.6, data_gate.py; abschaltbar mit data_gate.enabled)
  3. Rollen, die GESPRÄCHE nach draußen schicken (fast, evaluate), brauchen zusätzlich
     specialists.allow_conversation — die Zieldatei widerspricht sich hier (S1.6 "Gespräch: nichts"),
     das entscheidet der Nutzer
  4. der Anbieter ist nutzbar (aktiviert, Key, SDK) und ein passendes Modell steht in seiner Liste
Modellnamen nie fest: `model` aus settings.json, sonst die Stichwörter (`hints`) gegen die aktuelle
Modellliste des Anbieters; bei OpenRouter nur IDs mit ":free" (S1.7).
"""
from __future__ import annotations

import logging
from typing import Any

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.specialists")

ROLES: dict[str, dict[str, Any]] = {
    "code": {"label": "Code schreiben, Fehler beheben, Tests", "provider": "openrouter",
             "hints": ("laguna", "codestral", "north", "coder", "devstral"), "conversation": False},
    "large_context": {"label": "sehr lange Texte, ganze Dokumente, Bilder", "provider": "gemini",
                      "hints": ("flash", "pro"), "conversation": False},
    "research": {"label": "Recherche, Logik, Mathematik, schwierige Begründungen", "provider": "openrouter",
                 "hints": ("deepseek-r1", "r1", "qwen3", "reason"), "conversation": False},
    "fast": {"label": "kurze Alltagsfragen, die sofort beantwortet werden sollen", "provider": "groq",
             "hints": ("llama-3.3-70b", "70b"), "conversation": True},
    "extract": {"label": "aus Freitext strukturierte Daten (JSON) machen", "provider": "openrouter",
                "hints": ("lfm", "liquid"), "conversation": False},
    "evaluate": {"label": "ein Gespräch oder einen Text bewerten", "provider": "openrouter",
                 "hints": ("respan",), "conversation": True},
    "decide": {"label": "Wahrscheinlichkeiten und Unsicherheit einer Entscheidung", "provider": "openrouter",
               "hints": ("mercury", "inception"), "conversation": False},
}
LOCAL = "local"


def data_gate_active(settings: dict | None = None) -> bool:
    """Seit Linie S Phase 2 (2026-10-22) gibt es die Datenschleuse (data_gate.py). Ist sie abgeschaltet
    (`data_gate.enabled: false`), darf kein Spezialist etwas hinausschicken."""
    return bool(cfg_get(settings or {}, "data_gate.enabled", True))


class SpecialistRouter:
    def __init__(self, settings: dict, cloud=None, decisions=None):
        self.enabled = bool(cfg_get(settings, "specialists.enabled", False))
        self.allow_conversation = bool(cfg_get(settings, "specialists.allow_conversation", False))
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
        if role["model"]:
            return role["model"]
        if self.cloud is None:
            return None
        listing = self.cloud.list_models(role["provider"])
        models = [str(m) for m in listing.get("models", [])] if listing.get("ok") else []
        if role["provider"] == "openrouter":
            models = [m for m in models if m.endswith(":free")]
        for hint in role["hints"]:
            found = sorted(m for m in models if hint in m.lower())
            if found:
                return found[0]
        return None

    def target(self, role_name: str) -> tuple[str, str] | tuple[None, str]:
        """(provider, model) — oder (None, Grund), warum die Anfrage lokal bleibt."""
        role = self.roles.get(role_name)
        if role is None:
            return None, "unbekannte Rolle"
        if not self.enabled or not role["enabled"]:
            return None, "Spezialist ausgeschaltet"
        if not data_gate_active(self._settings):
            return None, "Datenschleuse abgeschaltet (data_gate.enabled)"
        if role["conversation"] and not self.allow_conversation:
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

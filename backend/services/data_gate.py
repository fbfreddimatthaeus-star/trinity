"""
Datenschleuse (TRINITY_Zieldatei.md, Linie S, S1.6) — Linie S Phase 2 (2026-10-22).

Alles, was an ein externes Modell geht (CloudLLMService.call_sync, LLMService.ask), läuft hier durch —
eingehängt über cloud_llm_service.outbound_gate(). Reihenfolge je Anfrage:

  1. Erlaubnisliste je Aufgabentyp: Selbstentwicklung (code) und Recherche (research, learn) dürfen
     hinaus, feste Test-Aufrufe (provider_test) auch. GESPRÄCHE (chat, default, quick, reasoning, …, auch die
     Vorschlags-Analyse der Selbstentwicklung — sie liest Unterhaltungen) dürfen nur zu den Anbietern in
     `data_gate.conversation_providers` (Nutzer-Entscheidung 2026-10-22: Groq für Eil- und Sprachantworten,
     Ziel-Architektur Rolle 5) oder überallhin mit `data_gate.allow_conversation`. Ganze Repositories (task_type
     `repo`) nur zu `data_gate.repo_providers` (Nutzer-Entscheidung 2026-10-22: Gemini, Rolle 3), angehängte
     Dateien, die lokal nicht passen (task_type `document`), nur zu `data_gate.document_providers`
     (Nutzer-Entscheidung 2026-10-27: Gemini). Sonst
     GateBlocked, der Router antwortet lokal (Regel 5).
     Gespräche bekommen einen festen, unpersönlichen Trinity-Prompt statt des Gedächtnis-Prompts, Vault-Zeilen
     bleiben draußen ("Vault nie", S1.6) — außer der Nutzer erlaubt es mit `data_gate.conversation_memory`.
  1b. System-Prompts: nur registrierte, feste Texte (register_safe_system_prompt) gehen hinaus; jeder andere
     (aus dem Gedächtnis gebaut, mit Skills, …) wird durch einen neutralen ersetzt. Code und Recherche schicken
     nur die letzte Nachricht, nie den Gesprächsverlauf.
  2. Feste Regeln, unabhängig von jedem Modell: Schlüssel/Tokens (Muster + die echten Werte aus
     settings.json) -> [SCHLÜSSEL]; Zeilen aus dem Vault (identity, Fakten, Sitzung, Skills) ->
     [aus dem Gedächtnis entfernt]; settings.json-Fragmente mit Geheimnissen -> [SCHLÜSSEL].
  3. Recherche: nur die letzte Frage geht hinaus (kein Gesprächsverlauf); bei `research` kürzt ein lokales
     Modell (Jev) sie auf das Nötigste — danach laufen die festen Regeln
     NOCHMAL. Das lokale Modell ist nie der alleinige Schutz; scheitert es, bleibt die regel-bereinigte Fassung.
  4. Pseudonymisierung: Namen, Benutzer-Pfade, E-Mails -> <NAME_1>, <PFAD_1>, <EMAIL_1>; die Antwort wird
     lokal zurückübersetzt (GatePass.restore).
  5. Größenbegrenzung je Aufgabentyp, dann ein Log-Eintrag je Anfrage ("outbound_request": Anbieter, Modell,
     Typ, gesendet/geblockt, Ersetzungen je Art, Zeichen vorher/nachher, Prüfsumme und eine kurze Vorschau
     des BEREINIGTEN Payloads — nie das Original).

`data_gate.enabled: false` schaltet die Schleuse ab (Regel 9) — dann geht alles unverändert hinaus.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from backend.services import language, policy_engine
from backend.services.config import PROJECT_ROOT
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.data_gate")

CONVERSATION, CODE, RESEARCH, FIXED, REPO, IMAGE, DOCUMENT = (
    "gespraech", "code", "recherche", "fest", "repo", "bild", "dokument")
TASK_POLICIES = {
    "code": CODE,
    # research = eine Chat-Frage, die der Router als Recherche einstuft; learn = Lern-Modus (Anweisung +
    # öffentlicher Seitentext zum Zusammenfassen, Nutzer-Entscheidung D3 2026-09-26: Gemini nur fürs Lernen)
    "research": RESEARCH, "learn": RESEARCH,
    "provider_test": FIXED, "colibri_test": FIXED,
    "repo": REPO,                # ganzes Repository als Kontext (repo_context.build), nur zu repo_providers
    "vision": IMAGE,             # Bild/Bildschirmfoto + Frage (VisionService), nur zu image_providers
    "document": DOCUMENT,        # angehängte Datei + Frage (attachments.py), nur zu document_providers
}
SHORTEN_TASKS = {"research"}     # nur echte Suchfragen kürzen — eine Lern-Anweisung würde das Kürzen zerstören
# REPO: ~3 Mio. Zeichen ≈ 750k Tokens — passt in Geminis 1M-Kontext (Ziel-Architektur Rolle 3)
# CODE 48k: Linie S B3 (2026-10-22, echt) — Anfragen über zwei Dateien (~18k Zeichen) wurden bei 16k gekappt, die
# Aufgabe am Ende fiel weg; die Code-Modelle der Architektur fassen 262k Tokens
# DOCUMENT 2 Mio. ≈ 500k Tokens — eine angehängte Datei samt Frage, Rest von Geminis Kontext bleibt für die Antwort
DEFAULT_MAX_CHARS = {CODE: 48000, RESEARCH: 24000, FIXED: 2000, CONVERSATION: 12000, REPO: 3_000_000, IMAGE: 4000,
                     DOCUMENT: 2_000_000}
DEFAULT_CONVERSATION_PROVIDERS = ("groq",)
DEFAULT_REPO_PROVIDERS = ("gemini",)
# Nutzer-Entscheidung 2026-10-22: Bilder und Bildschirmfotos dürfen zu Gemini (Ziel-Architektur Rolle 3). Ein Bild
# lässt sich nicht bereinigen wie Text — was auf dem Bildschirm steht, geht mit hinaus.
DEFAULT_IMAGE_PROVIDERS = ("gemini",)
# Nutzer-Entscheidung 2026-10-27: angehängte Dateien, die das lokale Modell nicht am Stück lesen kann, dürfen
# bereinigt zu Gemini (wie ganze Repositories). Kleine Dateien bleiben lokal (TrinityCore._attachment_answer).
DEFAULT_DOCUMENT_PROVIDERS = ("gemini",)
MIN_VAULT_LINE = 20          # kürzere Zeilen ("# Fakten", "- Tee") wären zu oft Zufallstreffer
SECRET_KEY_HINTS = ("key", "token", "secret", "password", "passwort", "pin")

_SECRET_PATTERNS = [
    re.compile(r"\bsk-(?:ant-|or-v1-|proj-)?[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"\bgsk_[A-Za-z0-9]{20,}"),
    re.compile(r"\b(?:ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[abpr]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_\-]{20,}"),                               # Telegram-Bot-Token
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}"),
    re.compile(r"(?i)[\"']?(?:api_?key|bot_token|access_token|secret|password|passwort|pin)[\"']?\s*[:=]\s*[\"'][^\"']{4,}[\"']"),
    re.compile(r"\b0x[0-9a-fA-F]{64}\b"),         # 4.6: privater Wallet-Schlüssel (auch Transaktions-Hashes — lieber zu viel)
    re.compile(r"\b(?:trp|trd|whsec)_[A-Za-z0-9_\-]{12,}"),  # Trinity Dock Protocol Tokens & Webhook Secret
]
# 4.6 (2026-11-10): Geheimnisse, die nicht in settings.json stehen (Wiederherstellungs-Wörter, Wallet-Schlüssel). Ihr
# Dienst meldet sie hier an, sobald er sie lädt — ab dann schwärzt jede Schleuse sie wortgenau.
_RUNTIME_SECRETS: set[str] = set()


def register_runtime_secret(value: str) -> None:
    if isinstance(value, str) and len(value.strip()) >= 8:
        _RUNTIME_SECRETS.add(value.strip())
_PATH_RE = re.compile(r"[A-Za-z]:[\\/]+(?:Users|Benutzer)[\\/]+[^\s\"'<>|,;)\]]+", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b[\w.+\-]+@[\w\-]+\.[\w.\-]+\b")
_PLACEHOLDER_RE = re.compile(r"<(NAME|PFAD|EMAIL)_(\d+)>")


# System-Prompts, die nachweislich nichts Persönliches enthalten (feste Texte im Code, beim Import registriert).
# Jeder andere System-Prompt — z.B. aus dem Gedächtnis gebaut (identity, Fakten, Sitzung) oder mit angehängten
# Skills — wird für draußen durch einen neutralen ersetzt. Sicherheits-Review 2026-10-22: der Abgleich mit
# Vault-Zeilen allein erkennt umformatierte Gedächtnis-Inhalte ("Nutzer: …" statt "**User:** …") nicht.
_SAFE_SYSTEM_PROMPTS: set[str] = set()
NEUTRAL_SYSTEM_PROMPTS = {
    CODE: "Du bist ein erfahrener Python-Entwickler. Antworte präzise, mit Code und knappen Erklärungen auf Deutsch.",
    RESEARCH: "Du bist ein sachlicher Recherche-Assistent. Antworte knapp, korrekt und auf Deutsch.",
    FIXED: None,
    # Gespräche ohne Gedächtnis: Trinitys Stil (CLAUDE.md "Persönlichkeit"), aber nichts Persönliches
    CONVERSATION: ("Du bist Trinity, ein persönlicher Assistent. Antworte wie ein kluger Freund: kurz (höchstens "
                   "3-4 Sätze), direkt, immer per du, ohne Floskeln wie \"Gerne!\" oder \"Natürlich!\". Du hast "
                   "keinen Zugriff auf Live-Daten wie Wetter, Nachrichten oder Kurse. Erfinde nichts — wenn du etwas "
                   "nicht weißt, sag es. "
                   # Tagestest-Befund „empfehlung-erfunden“ (2026-10-30, echt, d07): neben einem echten Buch je ein
                   # zweifelhafter Titel („The European Story“ von „John H. Moyes“)
                   "Empfiehlst du Bücher, Filme oder Musik, nenne nur Werke, die du sicher kennst, mit richtigem "
                   "Autor bzw. Regie — lieber eins als mehrere, und keinen selbst übersetzten Titel. "
                   "Antworte in der Sprache, in der der Nutzer schreibt."),
    REPO: "Du analysierst ein Software-Repository. Antworte präzise, nenne Dateien und Funktionen beim Namen.",
    DOCUMENT: ("Du beantwortest Fragen zu Dateien, die der Nutzer angehängt hat. Halte dich an ihren Inhalt; steht "
               "etwas nicht darin, sag das. Antworte knapp, direkt und in der Sprache der Frage."),
    IMAGE: "Du beschreibst Bilder und Bildschirmfotos sachlich und knapp. Antworte in der Sprache der Frage.",
}


# Englische Fragen bekommen den Prompt auf Englisch — live gemessen (2026-10-22, gpt-oss-120b auf Groq): mit dem
# deutschen Prompt kam auf "What is the capital of Australia?" eine deutsche Antwort.
NEUTRAL_CONVERSATION_EN = (
    "You are Trinity, a personal assistant. Answer like a smart friend: short (at most 3-4 sentences), direct, no "
    "filler phrases. You have no access to live data such as weather, news or prices. Never make things up — if "
    "you don't know something, say so. When recommending books, films or music, name only works you know for sure, "
    "with the correct author or director — one rather than several. Answer in English."
)
_WEEKDAYS = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")
_WEEKDAYS_EN = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _now_line(now: datetime | None = None, english: bool = False) -> str:
    """Live gemessen: "Jetzt ist …" allein überging gpt-oss ("keinen Zugriff auf die Uhrzeit") — deshalb
    ausdrücklich als Antwort auf Fragen nach Uhrzeit und Datum."""
    now = now or datetime.now()
    if english:
        return (f" The current date and time is {_WEEKDAYS_EN[now.weekday()]}, {now:%d.%m.%Y}, {now:%H:%M} — "
                "if asked for the time or date, give exactly this.")
    return (f" Aktuell ist {_WEEKDAYS[now.weekday()]}, {now:%d.%m.%Y}, {now:%H:%M} Uhr — fragt der Nutzer nach "
            "Uhrzeit oder Datum, nenne genau das.")


def register_safe_system_prompt(text: str) -> str:
    """Einen FESTEN, unpersönlichen System-Prompt für draußen freigeben (gibt ihn unverändert zurück)."""
    _SAFE_SYSTEM_PROMPTS.add(str(text).strip())
    return text


class GateBlocked(Exception):
    """Diese Anfrage darf das Gerät nicht verlassen (Gespräch ohne Erlaubnis)."""


@dataclass
class GatePass:
    messages: list[dict]
    system_prompt: str | None
    policy: str
    mapping: dict[str, str] = field(default_factory=dict)       # Platzhalter -> Original
    redactions: dict[str, int] = field(default_factory=dict)

    def restore(self, text: str) -> str:
        """Platzhalter in der Antwort lokal zurückübersetzen."""
        if not self.mapping or not text:
            return text
        return _PLACEHOLDER_RE.sub(lambda m: self.mapping.get(m.group(0), m.group(0)), text)

    @property
    def pseudonymized(self) -> bool:
        return bool(self.mapping)


def _personal_names() -> set[str]:
    names = {os.environ.get("USERNAME", ""), Path(os.environ.get("USERPROFILE", "")).name}
    parts = PROJECT_ROOT.parts
    if len(parts) > 2 and parts[1].lower() == "users":
        names.add(parts[2])
    return {n for n in names if n and len(n) >= 3 and n.lower() not in {"administrator", "public", "default", "user"}}


def _secret_values(node: Any, key: str = "") -> set[str]:
    found: set[str] = set()
    if isinstance(node, dict):
        for k, v in node.items():
            found |= _secret_values(v, str(k).lower())
    elif isinstance(node, list):
        for item in node:
            found |= _secret_values(item, key)
    elif isinstance(node, str) and len(node) >= 8 and any(h in key for h in SECRET_KEY_HINTS):
        if not node.lower().startswith(("your", "dein", "<", "sk-ant-xxx", "placeholder")):
            found.add(node)
    return found


def _provider_set(value: Any) -> set[str]:
    if isinstance(value, str):
        value = [value]
    return {str(v).strip().lower() for v in value or [] if str(v).strip()} if isinstance(value, (list, tuple)) else set()


class DataGate:
    def __init__(self, settings: dict | None, shortener: Callable[[str], str | None] | None = None,
                 log_fn: Callable[..., None] | None = None):
        settings = settings or {}
        self._settings = settings  # Verträge der Agenten (28.1), falls keine aktuelle Quelle gesetzt ist
        self.enabled = bool(cfg_get(settings, "data_gate.enabled", True))
        self.allow_conversation = bool(cfg_get(settings, "data_gate.allow_conversation", False))
        self.conversation_providers = _provider_set(cfg_get(settings, "data_gate.conversation_providers",
                                                            list(DEFAULT_CONVERSATION_PROVIDERS)))
        self.conversation_memory = bool(cfg_get(settings, "data_gate.conversation_memory", False))
        # 18.4: für den Arbeitskontext freigegebene Anbieter, Stand der aktuellen Einstellungen
        self.work_providers = set(policy_engine.work_providers(settings))
        self.repo_providers = _provider_set(cfg_get(settings, "data_gate.repo_providers", list(DEFAULT_REPO_PROVIDERS)))
        self.image_providers = _provider_set(cfg_get(settings, "data_gate.image_providers",
                                                     list(DEFAULT_IMAGE_PROVIDERS)))
        self.document_providers = _provider_set(cfg_get(settings, "data_gate.document_providers",
                                                        list(DEFAULT_DOCUMENT_PROVIDERS)))
        self.local_shortening = bool(cfg_get(settings, "data_gate.local_shortening", True))
        configured_max = cfg_get(settings, "data_gate.max_chars", {}) or {}
        self.max_chars = {**DEFAULT_MAX_CHARS, **{TASK_POLICIES.get(k, k): int(v) for k, v in configured_max.items()
                                                  if isinstance(v, (int, float))}}
        terms = cfg_get(settings, "data_gate.private_terms", []) or []
        self.private_terms = {str(t) for t in terms if isinstance(t, str) and len(t) >= 3} | _personal_names()
        self.secrets = _secret_values(settings)
        vault = str(cfg_get(settings, "memory.vault_path", "") or "").strip()
        self.vault_path = Path(vault) if vault else None
        self.shortener = shortener
        self.log_fn = log_fn
        self._vault_lines: set[str] = set()
        self._vault_stamp: float | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    @staticmethod
    def policy_for(task_type: str) -> str:
        return TASK_POLICIES.get(str(task_type or ""), CONVERSATION)

    def blocked_reason(self, provider: str, task_type: str) -> str | None:
        """Warum diese Anfrage das Gerät NICHT verlassen darf — None heißt: erlaubt (dann wird bereinigt)."""
        policy, name = self.policy_for(task_type), str(provider or "").strip().lower()
        if policy == CONVERSATION and not (self.allow_conversation or name in self.conversation_providers):
            allowed = ", ".join(sorted(self.conversation_providers)) or "keinen Anbieter"
            return (f"Gespräche verlassen das Gerät nicht — nur zu {allowed} erlaubt "
                    f"(task_type '{task_type}', Datenschleuse S1.6)")
        if policy == REPO and name not in self.repo_providers:
            allowed = ", ".join(sorted(self.repo_providers)) or "keinen Anbieter"
            return f"Ganze Repositories gehen nur zu {allowed} (Datenschleuse S1.6)"
        if policy == IMAGE and name not in self.image_providers:
            allowed = ", ".join(sorted(self.image_providers)) or "keinen Anbieter"
            return f"Bilder gehen nur zu {allowed} (Datenschleuse S1.6)"
        if policy == DOCUMENT and name not in self.document_providers:
            allowed = ", ".join(sorted(self.document_providers)) or "keinen Anbieter"
            return f"Angehängte Dateien gehen nur zu {allowed} (Datenschleuse S1.6)"
        return None

    def vault_lines(self) -> set[str]:
        """Zeilen aus dem Vault, die nie hinausdürfen — zwischengespeichert, neu gelesen bei Änderung."""
        if self.vault_path is None or not self.vault_path.is_dir():
            return set()
        files = [p for p in self.vault_path.rglob("*.md") if "rag_index" not in p.parts]
        stamp = max((p.stat().st_mtime for p in files), default=0.0) + len(files)
        with self._lock:
            if stamp != self._vault_stamp:
                lines: set[str] = set()
                for path in files:
                    try:
                        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                            text = line.strip().lstrip("-*#> ").strip()
                            if len(text) >= MIN_VAULT_LINE:
                                lines.add(text)
                    except OSError:
                        continue
                self._vault_lines, self._vault_stamp = lines, stamp
            return set(self._vault_lines)

    # ------------------------------------------------------------------
    def _rules(self, text: str, counts: dict[str, int], vault: set[str]) -> str:
        for secret in sorted(self.secrets | _RUNTIME_SECRETS, key=len, reverse=True):
            if secret in text:
                counts["schluessel"] = counts.get("schluessel", 0) + text.count(secret)
                text = text.replace(secret, "[SCHLÜSSEL]")
        for pattern in _SECRET_PATTERNS:
            text, n = pattern.subn("[SCHLÜSSEL]", text)
            if n:
                counts["schluessel"] = counts.get("schluessel", 0) + n
        for line in sorted(vault, key=len, reverse=True):
            if line in text:
                counts["gedaechtnis"] = counts.get("gedaechtnis", 0) + text.count(line)
                text = text.replace(line, "[aus dem Gedächtnis entfernt]")
        return text

    def _pseudonymize(self, text: str, mapping: dict[str, str], counts: dict[str, int]) -> str:
        reverse = {v: k for k, v in mapping.items()}

        def placeholder(kind: str, original: str) -> str:
            if original in reverse:
                return reverse[original]
            number = sum(1 for k in mapping if k.startswith(f"<{kind}_")) + 1
            token = f"<{kind}_{number}>"
            mapping[token], reverse[original] = original, token
            counts[kind.lower()] = counts.get(kind.lower(), 0) + 1
            return token

        text = _PATH_RE.sub(lambda m: placeholder("PFAD", m.group(0)), text)
        text = _EMAIL_RE.sub(lambda m: placeholder("EMAIL", m.group(0)), text)
        for name in sorted(self.private_terms, key=len, reverse=True):
            pattern = re.compile(r"\b" + re.escape(name) + r"\b", re.IGNORECASE)
            text = pattern.sub(lambda m: placeholder("NAME", m.group(0)), text)
        return text

    def _clean(self, text: str, counts: dict[str, int], mapping: dict[str, str], vault: set[str]) -> str:
        return self._pseudonymize(self._rules(text, counts, vault), mapping, counts)

    def _shorten(self, text: str, counts: dict[str, int]) -> str:
        if not (self.local_shortening and self.shortener) or len(text) > 2000:
            return text
        try:
            shorter = self.shortener(text)
        except Exception as exc:  # noqa: BLE001 — das lokale Modell ist nie der alleinige Schutz
            logger.debug("Kürzen per lokalem Modell fehlgeschlagen: %s", exc)
            return text
        if isinstance(shorter, str) and shorter.strip() and len(shorter) < len(text):
            counts["gekuerzt"] = counts.get("gekuerzt", 0) + 1
            return shorter.strip()
        return text

    # ------------------------------------------------------------------
    def _contract(self, agent_id: str) -> dict | None:
        try:
            from backend.services import agent_registry

            return agent_registry.contract(self._settings, agent_id)
        except Exception:  # noqa: BLE001 — ohne Vertrag lehnt die Policy Engine ab
            return None

    def apply(self, provider: str, model: str, task_type: str, messages: list[dict],
              system_prompt: str | None) -> GatePass:
        policy = self.policy_for(task_type)
        # Policy Engine (ADR 0003): dieselbe Schleusen-Frage als Prüfschritt, dazu das Audit-Protokoll.
        # Kontext aus dem laufenden Ablauf (18.4): im Arbeitskontext nur Anbieter, die beim Start UND jetzt
        # freigegeben sind — eine spätere Freigabe gilt nie rückwirkend, ein Rückzug sofort.
        context_id, started_with = policy_engine.current_scope()
        approved = tuple(p for p in started_with if p in self.work_providers) if context_id == "work" else ()
        # Ein Agent fragt als er selbst mit seinem Vertrag (28.1, Schritt 19), alles andere als "trinity"
        agent_id = policy_engine.current_agent()
        decision = policy_engine.decide(
            policy_engine.PolicyRequest(context_id, f"agent:{agent_id}" if agent_id else "trinity", "external",
                                        "model.call", f"{provider}/{model}", data_class=policy,
                                        provider=str(provider or ""), purpose=str(task_type or "chat")),
            checks=(policy_engine.gate_check(self, task_type),), allowed_providers=approved,
            agent=self._contract(agent_id) if agent_id else None)
        if not decision.allowed:
            passed = GatePass([], None, policy)
            self._log(provider, model, task_type, passed, "geblockt", messages, system_prompt)
            raise GateBlocked(decision.reason)
        if not self.enabled:
            passed = GatePass(list(messages), system_prompt, "aus")
            self._log(provider, model, task_type, passed, "gesendet (Schleuse aus)", messages, system_prompt)
            return passed

        counts: dict[str, int] = {}
        mapping: dict[str, str] = {}
        # Gedächtnis im Gespräch nur auf ausdrücklichen Wunsch — Schlüssel und Pseudonyme gelten trotzdem
        keep_memory = policy == CONVERSATION and self.conversation_memory and context_id == "personal"   # 18.3
        vault = set() if keep_memory else self.vault_lines()
        limit = self.max_chars.get(policy, DEFAULT_MAX_CHARS[CONVERSATION])
        cleaned: list[dict] = []
        last_user = max((i for i, m in enumerate(messages) if m.get("role") == "user"), default=-1)
        if policy in (RESEARCH, CODE, REPO, IMAGE, DOCUMENT) and last_user >= 0 and len(messages) > 1:
            # "Recherche: nur Suchfrage", Codegen nur die Aufgabe — der Gesprächsverlauf bleibt zu Hause
            counts["verlauf_entfernt"] = len(messages) - 1
            messages, last_user = [messages[last_user]], 0
        if policy in NEUTRAL_SYSTEM_PROMPTS and not keep_memory and isinstance(system_prompt, str) \
                and system_prompt.strip() not in _SAFE_SYSTEM_PROMPTS:
            counts["systemprompt_ersetzt"] = 1
            system_prompt = NEUTRAL_SYSTEM_PROMPTS[policy]
            if policy == CONVERSATION:
                # Datum/Uhrzeit sind nichts Persönliches — ohne sie riete das Modell bei "Wie spät ist es?"
                question = messages[last_user].get("content") if last_user >= 0 else ""
                english = language.detect(question if isinstance(question, str) else "") == language.ENGLISH
                system_prompt = (NEUTRAL_CONVERSATION_EN if english else system_prompt) + _now_line(english=english)
        for index, message in enumerate(messages):
            content = message.get("content")
            if isinstance(content, list):
                # Mehrteilige Nachricht (Text + Bild): Textteile wie immer bereinigen; Bilder nur bei task_type
                # "vision" (zu image_providers) — vorher gingen nicht-textliche Inhalte ungeprüft durch
                parts = []
                for part in content:
                    if isinstance(part, dict) and part.get("type") == "text" and isinstance(part.get("text"), str):
                        text = self._pseudonymize(self._rules(part["text"], counts, vault), mapping, counts)
                        parts.append({**part, "text": text[:limit]})
                    elif policy == IMAGE:
                        parts.append(part)
                    else:
                        counts["bild_entfernt"] = counts.get("bild_entfernt", 0) + 1
                cleaned.append({**message, "content": parts})
                continue
            if not isinstance(content, str):
                cleaned.append(dict(message))
                continue
            content = self._rules(content, counts, vault)
            if task_type in SHORTEN_TASKS and index == last_user:
                content = self._rules(self._shorten(content, counts), counts, vault)   # Regeln NACH dem Modell
            content = self._pseudonymize(content, mapping, counts)
            if len(content) > limit:
                counts["gekappt"] = counts.get("gekappt", 0) + 1
                content = content[:limit] + "\n[… gekürzt von der Datenschleuse]"
            cleaned.append({**message, "content": content})
        system = self._clean(system_prompt, counts, mapping, vault) if isinstance(system_prompt, str) else system_prompt
        passed = GatePass(cleaned, system, policy, mapping, counts)
        self._log(provider, model, task_type, passed, "gesendet", messages, system_prompt)
        return passed

    def _log(self, provider, model, task_type, passed: GatePass, decision: str, original, original_system) -> None:
        payload = json.dumps({"system": passed.system_prompt, "messages": passed.messages}, ensure_ascii=False)
        before = len(json.dumps({"system": original_system, "messages": original}, ensure_ascii=False))
        entry = {"provider": provider, "model": model, "task_type": task_type, "policy": passed.policy,
                 "decision": decision, "redactions": dict(passed.redactions), "chars_before": before,
                 "chars_after": len(payload) if passed.messages or passed.system_prompt else 0,
                 "payload_sha256": hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16],
                 "preview": payload[:300] if decision.startswith("gesendet") else ""}
        if passed.policy == DOCUMENT and entry["preview"]:
            # Dateiinhalte stehen nie im Log (wie in HEUTE.md und interactions.json nur der Platzhalter)
            entry["preview"] = f"[Datei-Inhalt, {entry['chars_after']} Zeichen]"
        try:
            if self.log_fn is not None:
                self.log_fn("outbound_request", **entry)
            else:
                from backend.services import self_optimize

                self_optimize.log_event("outbound_request", **entry)
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Log-Fehler darf nichts kippen
            logger.debug("Schleusen-Log fehlgeschlagen: %s", exc)


def local_query_shortener(local_llm_service, model: str) -> Callable[[str], str | None]:
    """Jev-Kürzer für Recherche-Anfragen: das lokale Modell gibt nur die eigentliche Suchfrage zurück, ohne
    Persönliches (strukturierte Ausgabe, Temperatur 0)."""
    schema = {"type": "object", "properties": {"suchfrage": {"type": "string"}}, "required": ["suchfrage"]}
    system = ("Du bekommst eine Recherche-Anfrage. Gib NUR die eigentliche Sachfrage zurück, so kurz wie möglich, "
              "ohne Namen, Pfade, Orte des Nutzers, Gesundheit, Termine oder andere persönliche Angaben. Antworte "
              "als JSON {\"suchfrage\": \"...\"}.")

    def shorten(text: str) -> str | None:
        raw = local_llm_service.ask(model, system, [{"role": "user", "content": text}], task_type="data_gate",
                                    timeout=20, response_format=schema, options={"temperature": 0})
        return str(json.loads(raw).get("suchfrage") or "").strip() or None

    return shorten

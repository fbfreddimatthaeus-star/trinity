"""
MemoryService — einziger Zugriffspunkt auf den Obsidian Vault (Regel 8: nie
rohe JSON-Dateien für Inhalte, immer der Vault als echte Markdown-Dateien).

Baut den Kontext für jeden Trinity-Call exakt nach dem in CLAUDE.md
festgelegten Schema:

    [SYSTEM]     identity.md — ~300 Tokens — nie komprimiert
    [FAKTEN]     Fakten/*.md — ~400 Tokens — nie komprimiert
    [SESSION]    Sessions/HEUTE.md komprimiert — ~200 Tokens
    [AKTIV]      Letzte 8 Nachrichten — ~600 Tokens
    GESAMT:      ~1.500 Tokens konstant

Kein Absturz wenn der Vault (noch) nicht existiert oder Dateien fehlen
(Regel 4/10) — `get_context()` liefert dann einfach leere Abschnitte.

Token-Schätzung bewusst einfach (Zeichen/4) statt eines echten Tokenizers —
reicht als Budget-Richtwert, keine exakte Abrechnung (analog token_log.py).
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.memory_service")

VERLAUF_HEADER = "## Verlauf"
ZUSAMMENFASSUNG_HEADER = "## Zusammenfassung"

_ENTRY_RE = re.compile(r"\*\*(User|Trinity):\*\*\s*(.+?)(?=\n\*\*(?:User|Trinity):\*\*|\Z)", re.DOTALL)


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4) if text else 0


class MemoryService:
    def __init__(self, settings: dict):
        vault_path = cfg_get(settings, "memory.vault_path", "")
        self.vault_path = Path(vault_path) if vault_path else None
        self.facts_file = cfg_get(settings, "memory.facts_file", "Fakten/trinity-fakten.md")
        self.compress_after = cfg_get(settings, "memory.session_compress_after_messages", 10)
        self.token_budget = cfg_get(settings, "memory.context_token_budget", 1500)

        if self.vault_path is None or not self.vault_path.exists():
            logger.warning(
                "Obsidian-Vault nicht gefunden (%s) — MemoryService läuft mit leerem Kontext",
                self.vault_path,
            )

    # ------------------------------------------------------------------
    def _read(self, rel_path: str) -> str:
        if self.vault_path is None:
            return ""
        path = self.vault_path / rel_path
        try:
            return path.read_text(encoding="utf-8")
        except OSError:
            return ""

    def _write(self, rel_path: str, content: str) -> None:
        if self.vault_path is None:
            return
        path = self.vault_path / rel_path
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as exc:
            logger.warning("Konnte Vault-Datei nicht schreiben (%s): %s", rel_path, exc)

    # ------------------------------------------------------------------
    def identity(self) -> str:
        return self._read("identity.md").strip()

    def facts(self) -> str:
        return self._read(self.facts_file).strip()

    def append_fact(self, fact: str) -> None:
        """Hängt einen neuen Fakt an die Fakten-Datei an (für den
        `remember`-Intent des Orchestrators — deterministisch, kein LLM
        nötig)."""
        existing = self._read(self.facts_file)
        new_content = (existing.rstrip() + f"\n- {fact}\n") if existing.strip() else f"# Fakten\n\n- {fact}\n"
        self._write(self.facts_file, new_content)

    # ------------------------------------------------------------------
    def _heute_path(self) -> str:
        return "Sessions/HEUTE.md"

    def _today_header(self) -> str:
        return f"# Session {datetime.now().date().isoformat()}"

    def _ensure_today(self) -> str:
        """
        Gibt den aktuellen Inhalt von Sessions/HEUTE.md zurück. Gehört die
        Datei einem anderen Tag, wird sie zuerst nach Sessions/YYYY-MM-DD.md
        archiviert (Regel: "Sessions/YYYY-MM-DD.md # Archiv vergangener
        Sessions") und eine frische HEUTE.md für heute angelegt.
        """
        content = self._read(self._heute_path())
        today_header = self._today_header()

        if not content.strip():
            fresh = f"{today_header}\n\n{ZUSAMMENFASSUNG_HEADER}\n\n\n{VERLAUF_HEADER}\n"
            self._write(self._heute_path(), fresh)
            return fresh

        first_line = content.splitlines()[0].strip()
        if first_line != today_header:
            # alter Tag -> archivieren
            old_date_match = re.match(r"# Session (\d{4}-\d{2}-\d{2})", first_line)
            archive_name = f"Sessions/{old_date_match.group(1)}.md" if old_date_match else "Sessions/archiv-unbekannt.md"
            self._write(archive_name, content)
            fresh = f"{today_header}\n\n{ZUSAMMENFASSUNG_HEADER}\n\n\n{VERLAUF_HEADER}\n"
            self._write(self._heute_path(), fresh)
            logger.info("Neuer Tag erkannt — alte Session nach %s archiviert", archive_name)
            return fresh

        return content

    def _parse_heute(self, content: str) -> tuple[str, list[dict]]:
        """Gibt (zusammenfassung, [{'role': 'user'|'trinity', 'text': str}, ...]) zurück."""
        summary = ""
        if ZUSAMMENFASSUNG_HEADER in content:
            after = content.split(ZUSAMMENFASSUNG_HEADER, 1)[1]
            summary = after.split(VERLAUF_HEADER, 1)[0].strip() if VERLAUF_HEADER in after else after.strip()

        messages: list[dict] = []
        if VERLAUF_HEADER in content:
            verlauf = content.split(VERLAUF_HEADER, 1)[1]
            for match in _ENTRY_RE.finditer(verlauf):
                role = "user" if match.group(1) == "User" else "trinity"
                text = match.group(2).strip()
                if text:
                    messages.append({"role": role, "text": text})
        return summary, messages

    # ------------------------------------------------------------------
    def log_message(self, role: str, text: str) -> None:
        """role: 'user' oder 'trinity'. Hängt an Sessions/HEUTE.md an."""
        content = self._ensure_today()
        label = "User" if role == "user" else "Trinity"
        content = content.rstrip("\n") + f"\n\n**{label}:** {text}\n"
        self._write(self._heute_path(), content)

    def maybe_compress_session(self, model_router=None) -> bool:
        """
        Fasst Sessions/HEUTE.md zusammen, sobald >= compress_after Nachrichten
        im Verlauf stehen. Mit `model_router`: echte LLM-Zusammenfassung.
        Ohne: einfache Kürzung auf die letzten paar Nachrichten (kein Absturz
        ohne Router, Regel 4). Gibt True zurück wenn komprimiert wurde.
        """
        content = self._ensure_today()
        summary, messages = self._parse_heute(content)
        if len(messages) < self.compress_after:
            return False

        keep_tail = messages[-4:]
        if model_router is not None:
            transcript = "\n".join(f"{m['role']}: {m['text']}" for m in messages)
            prompt = (
                "Fasse dieses Gespräch in maximal 3 kurzen Sätzen zusammen "
                "(worum ging es, was wurde entschieden/erledigt):\n\n" + transcript
            )
            result = model_router.ask(
                "Du fasst Gespräche knapp und sachlich zusammen.",
                [{"role": "user", "content": prompt}],
                task_type="chat",
            )
            new_summary = result["text"].strip()
        else:
            new_summary = (summary + " " if summary else "") + f"[{len(messages) - len(keep_tail)} ältere Nachrichten gekürzt]"

        verlauf_text = "".join(
            f"\n\n**{'User' if m['role']=='user' else 'Trinity'}:** {m['text']}" for m in keep_tail
        )
        new_content = (
            f"{self._today_header()}\n\n{ZUSAMMENFASSUNG_HEADER}\n\n{new_summary}\n\n"
            f"{VERLAUF_HEADER}{verlauf_text}\n"
        )
        self._write(self._heute_path(), new_content)
        logger.info("Session komprimiert: %d -> %d Nachrichten im Verlauf", len(messages), len(keep_tail))
        return True

    # ------------------------------------------------------------------
    def get_context(self) -> dict:
        identity = self.identity()
        facts = self.facts()
        content = self._ensure_today()
        summary, messages = self._parse_heute(content)
        active = messages[-8:]

        parts = [
            f"[IDENTITÄT]\n{identity}" if identity else "",
            f"[FAKTEN]\n{facts}" if facts else "",
            f"[SESSION]\n{summary}" if summary else "",
        ]
        for m in active:
            label = "Nutzer" if m["role"] == "user" else "Trinity"
            parts.append(f"{label}: {m['text']}")

        combined = "\n\n".join(p for p in parts if p)
        estimated_tokens = _estimate_tokens(combined)
        if estimated_tokens > self.token_budget:
            logger.warning(
                "MemoryService.get_context() über Budget: ~%d Tokens (Ziel: %d)",
                estimated_tokens,
                self.token_budget,
            )

        return {
            "identity": identity,
            "facts": facts,
            "session_summary": summary,
            "active_messages": active,
            "combined": combined,
            "estimated_tokens": estimated_tokens,
        }

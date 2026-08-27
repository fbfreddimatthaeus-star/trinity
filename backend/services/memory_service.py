"""
MemoryService — Gedaechtnis ueber Obsidian Vault (Markdown), keine rohen JSON-Inhalte.

Kontext-Aufbau (konstant, siehe CLAUDE.md):
  [SYSTEM]   identity.md               — ~300 Tokens, nie komprimiert
  [FAKTEN]   /Fakten/trinity-fakten.md  — ~400 Tokens, nie komprimiert
  [SESSION]  /Sessions/HEUTE.md komprimiert — ~200 Tokens
  [AKTIV]    letzte 8 Nachrichten       — ~600 Tokens
  GESAMT:    ~1500 Tokens konstant
"""
from datetime import date
from pathlib import Path
from typing import Optional

from .config import load_settings
from .logger import get_logger

logger = get_logger("memory_service")

DEFAULT_IDENTITY = """# Trinity — Identity

Ich bin Trinity, ein persoenlicher KI-Assistent. Ich spreche Deutsch, bin direkt,
knapp und hilfreich. Ich merke mir Fakten ueber meinen Nutzer im Fakten-Ordner
und fasse Sessions komprimiert zusammen, damit mein Kontext klein und schnell bleibt.
"""

DEFAULT_FAKTEN = """# Trinity Fakten

> Automatisch und manuell gepflegte Fakten ueber den Nutzer.
"""

# Grobe Heuristik: ~4 Zeichen pro Token (fuer Logging/DoD-Check, keine exakte Tokenizer-Messung)
CHARS_PER_TOKEN = 4


class MemoryService:
    def __init__(self):
        settings = load_settings()
        vault_cfg = settings.get("obsidian", {})
        self._vault_path = Path(vault_cfg.get("vault_path", "")).resolve()
        self._fakten_dir = self._vault_path / "Fakten"
        self._sessions_dir = self._vault_path / "Sessions"
        self._identity_path = self._vault_path / "identity.md"
        self._fakten_path = self._fakten_dir / "trinity-fakten.md"
        self._session_path = self._sessions_dir / "HEUTE.md"
        self._ensure_vault()

    def _ensure_vault(self):
        try:
            self._vault_path.mkdir(parents=True, exist_ok=True)
            self._fakten_dir.mkdir(parents=True, exist_ok=True)
            self._sessions_dir.mkdir(parents=True, exist_ok=True)

            if not self._identity_path.exists():
                self._identity_path.write_text(DEFAULT_IDENTITY, encoding="utf-8")
                logger.info(f"identity.md angelegt unter {self._identity_path}")

            if not self._fakten_path.exists():
                self._fakten_path.write_text(DEFAULT_FAKTEN, encoding="utf-8")
                logger.info(f"trinity-fakten.md angelegt unter {self._fakten_path}")

            if not self._session_path.exists():
                self._new_session_file()
        except Exception as e:
            logger.error(f"Konnte Obsidian Vault nicht initialisieren: {e}")

    def _new_session_file(self):
        header = f"# Session {date.today().isoformat()}\n\n"
        self._session_path.write_text(header, encoding="utf-8")

    @staticmethod
    def _read(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8") if path.exists() else ""
        except Exception as e:
            logger.error(f"Konnte {path} nicht lesen: {e}")
            return ""

    def log_message(self, role: str, content: str):
        """Haengt eine Nachricht an die heutige Session-Datei an."""
        try:
            existing = self._read(self._session_path)
            if not existing.startswith(f"# Session {date.today().isoformat()}"):
                # Neuer Tag begonnen (Datei ist von gestern) -> vorherigen Tag archivieren
                self._archive_session(existing)
                self._new_session_file()
            with open(self._session_path, "a", encoding="utf-8") as f:
                f.write(f"**{role}:** {content}\n\n")
        except Exception as e:
            logger.error(f"Konnte Nachricht nicht loggen: {e}")

    def _archive_session(self, content: str):
        if not content.strip():
            return
        first_line = content.splitlines()[0] if content.splitlines() else ""
        old_date = first_line.replace("# Session ", "").strip() or "unbekannt"
        archive_path = self._sessions_dir / f"{old_date}.md"
        try:
            if not archive_path.exists():
                archive_path.write_text(content, encoding="utf-8")
        except Exception as e:
            logger.error(f"Konnte alte Session nicht archivieren: {e}")

    def _get_active_messages(self, limit: int = 8) -> str:
        content = self._read(self._session_path)
        blocks = [b.strip() for b in content.split("\n\n") if b.strip()]
        blocks = [b for b in blocks if not b.startswith("# Session")]
        return "\n\n".join(blocks[-limit:])

    def _compress_session(self, max_chars: int = 200 * CHARS_PER_TOKEN) -> str:
        """Komprimiert die Session auf ~200 Tokens. Volle LLM-Zusammenfassung
        passiert im naechtlichen Self-Optimize-Job; hier ein schneller,
        kostenloser Fallback per Kuerzung auf die juengsten Inhalte."""
        content = self._read(self._session_path)
        if len(content) <= max_chars:
            return content
        return "[...gekuerzt...]\n" + content[-max_chars:]

    def get_context(self) -> str:
        """Baut den vollstaendigen ~1500-Token-Kontext fuer einen Trinity-Call."""
        identity = self._read(self._identity_path)
        fakten = self._read(self._fakten_path)
        session = self._compress_session()
        active = self._get_active_messages()

        parts = []
        if identity:
            parts.append(f"[SYSTEM]\n{identity.strip()}")
        if fakten:
            parts.append(f"[FAKTEN]\n{fakten.strip()}")
        if session:
            parts.append(f"[SESSION]\n{session.strip()}")
        if active:
            parts.append(f"[AKTIV]\n{active.strip()}")
        return "\n\n".join(parts)

    def estimate_tokens(self, text: str) -> int:
        return max(1, len(text) // CHARS_PER_TOKEN)

    def add_fakt(self, fakt: str):
        """Haengt einen neuen Fakt an /Fakten/trinity-fakten.md an."""
        try:
            with open(self._fakten_path, "a", encoding="utf-8") as f:
                f.write(f"- {fakt}\n")
        except Exception as e:
            logger.error(f"Konnte Fakt nicht speichern: {e}")


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.memory_service
    svc = MemoryService()
    svc.log_message("User", "Hallo Trinity, wie geht's?")
    svc.log_message("Trinity", "Mir geht es gut, danke der Nachfrage!")

    context = svc.get_context()
    tokens = svc.estimate_tokens(context)
    print(context)
    print(f"\n--- Geschaetzte Tokens: {tokens} (Ziel: <1500) ---")
    print(f"Vault-Pfad: {svc._vault_path}")

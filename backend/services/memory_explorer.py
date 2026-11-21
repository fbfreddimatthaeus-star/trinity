"""Memory Explorer (Zieldatei 27.2): Erinnerungen ansehen, durchsuchen, korrigieren und löschen.

- Notizen: jede .md im Vault außer versteckten Ordnern und `rag_index`. Kategorie ist der oberste Ordner, dazu Art
  (temporär, projektbezogen, langfristig), Herkunft, Datum und ob sie in Antworten einfließt.
- Fakten: jede Zeile `- …` der Fakten-Datei einzeln, mit Herkunft und Zeitpunkt, wenn sie ab dem 18.11.2026
  gespeichert wurde (`MemoryService.fact_origins`).
- Nur lesen: `identity.md` (Sicherheitskern), Notizen in der Vault-Wurzel, laufende Sitzungen (`HEUTE*`, in jeder
  Schreibweise) und die Ordner, die eine Funktion verwaltet (Ziele, Skills, Kontakte, Workflows, Finanzen).
- Löschen ist endgültig und braucht `confirm=True` (Rückfrage im Panel). Gelöschte Notizen fallen sofort aus dem
  Vektor-Index der Langzeit-Erinnerung. Eine Korrektur der Nacht, deren Rücknahme einen gelöschten oder geänderten
  Fakt zurückbrächte, lässt sich danach nicht mehr zurücknehmen.
- Prüfhinweise: doppelte Fakten, mögliche Widersprüche (gemeinsame Wortstämme), vielleicht veraltete Einträge.
- Metadaten je Fakt (36.4, 2026-11-21): Status FAKT/EINSCHÄTZUNG/SPEKULATION, Bestätigung, Datenklasse, Gültigkeit,
  „nicht automatisch verwenden“ und alte Fassungen (Zurück auf eine alte Fassung = Korrektur). Ein gelöschter Fakt
  fällt auch aus dem Suchindex: Abschnitte alter Gespräche, die ihn enthalten, werden dauerhaft übersprungen (36.5).
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime, timedelta
from pathlib import Path

from backend.services import day_cycle, self_optimize
from backend.services.backup import _is_link
from backend.services.memory_recall import SOURCES
from backend.services.memory_service import (DATA_CLASSES, FACT_STATUSES, _expired, complete_fact_record,
                                             fact_key)
from backend.services.sleep_review import _facts, _norm, _stems

logger = logging.getLogger("trinity.memory_explorer")

ROOT = "(Vault-Wurzel)"
KIND = {"Sessions": "temporär", "Schlaf": "temporär", "Projekte": "projektbezogen", "Ziele": "projektbezogen",
        "Workflows": "projektbezogen", "research": "projektbezogen"}          # alles andere: langfristig
ORIGIN = {"Fakten": "„Merke dir“, automatische Erkennung oder Einrichtung", "Sessions": "Gesprächsprotokoll",
          "Schlaf": "Nachtlauf (Schlafbericht)", "research": "Web-Recherche", "Skills": "Lernmodus",
          "Ziele": "Ziele", "Kontakte": "Kontakte", "Workflows": "Workflows", "Finanzen": "Wallet",
          ROOT: "Vorlage oder von dir angelegt"}                           # sonst: von dir angelegt (Obsidian)
FUNCTION_FOLDERS = ("Ziele", "Skills", "Kontakte", "Workflows", "Finanzen")
DELETABLE = ("Sessions", "Projekte", "Entscheidungen", "FAQs", "research", "Schlaf")
FACT_SOURCES = {"remember": "„Merke dir“ im Gespräch", "auto": "automatisch aus dem Gespräch erkannt",
                "setup": "Einrichtung", "edit": "von dir im Memory Explorer korrigiert"}
# Was es nach dem Löschen noch geben kann — der Nutzer soll es wissen (27.2: „soweit technisch möglich“)
OTHER_COPIES = (
    "Sitzungsprotokolle (Sessions/*.md): dort steht ein gelöschter Fakt oft noch wörtlich, die Langzeit-Erinnerung "
    "kann ihn daraus wiederfinden",
    "Schlafberichte (Schlaf/)",
    "Gesprächsprotokoll (logs/interactions.json)",
    "Backups (outputs/backups)",
    "Sicherungen vor dem Schlaf (memory/sleep_backups)",
)
MAX_FACT = 200
MAX_NOTE_CHARS = 20_000
LIST_LIMIT = 300
OLD_DAYS = 365
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_BIRTH_RE = re.compile(r"(?i)geboren|born|jahrgang")
_TIME_WORD_RE = re.compile(r"(?i)\b(?:heute|morgen|gestern|zurzeit|derzeit|momentan|gerade|aktuell|"
                           r"diese woche|nächste woche|naechste woche|diesen monat|today|tomorrow|currently)\b")


def _category(rel: str) -> str:
    parts = rel.split("/")
    return parts[0] if len(parts) > 1 else ROOT


def _running(rel: str) -> bool:
    """Laufende Sitzung (`HEUTE.md`, `heute-…`): Windows unterscheidet keine Groß-/Kleinschreibung."""
    return rel.rsplit("/", 1)[-1].lower().startswith("heute")


def _uses(rel: str, category: str, facts_file: str, recall: bool) -> str:
    if rel in ("identity.md", facts_file) or (category == "Sessions" and _running(rel)):
        return "immer"
    if recall and category in SOURCES and not _running(rel):
        return "bei Rückfragen zu früheren Tagen"
    return "in ihrer Funktion" if category in FUNCTION_FOLDERS else "nein"


def _deletable(rel: str) -> bool:
    return _category(rel) in DELETABLE and not _running(rel)


def _hidden(part: str) -> bool:
    return part.startswith(".") or part == "rag_index"


def note_path(vault: Path | None, rel) -> tuple[Path, str] | None:
    """Nur eine .md im Vault, nie außerhalb, nie in versteckten Ordnern oder im Index — auch nicht über einen
    Windows-Kurznamen (`OBSIDI~1`), denn geprüft wird zusätzlich der aufgelöste Pfad. Gibt den Pfad und den
    aufgelösten relativen Namen zurück (Schreibweise wie auf der Platte) — alle weiteren Prüfungen laufen auf dem."""
    if vault is None or not isinstance(rel, str) or not rel.endswith(".md") or "\\" in rel or ":" in rel \
            or rel.startswith("/"):
        return None
    if any(p in ("", ".", "..") or _hidden(p) for p in rel.split("/")):
        return None
    try:
        base, path = vault.resolve(), (vault / rel).resolve()
        if not path.is_relative_to(base) or not path.is_file():
            return None
        resolved = path.relative_to(base)
        if any(_hidden(p) for p in resolved.parts):
            return None
        return path, resolved.as_posix()
    except OSError:
        return None


def _date(ts: float) -> str:
    return datetime.fromtimestamp(ts).isoformat(timespec="seconds")


def _read(path: Path, limit: int = MAX_NOTE_CHARS) -> str:
    try:
        with path.open(encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return ""


def _title_preview(text: str, stem: str) -> tuple[str, str]:
    if text.startswith("---\n"):
        end = text.find("\n---", 4)
        text = text[end + 4:] if end != -1 else text
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = next((line[2:].strip() for line in lines if line.startswith("# ")), stem)
    preview = next((line for line in lines if not line.startswith("#")), "")
    return title, preview[:160]


def _note(memory, rel: str, path: Path, text: str) -> dict:
    category = _category(rel)
    stat = path.stat()
    title, preview = _title_preview(text, path.stem)
    old = KIND.get(category) is None and datetime.now().timestamp() - stat.st_mtime > OLD_DAYS * 86400
    return {
        "path": rel, "title": title, "preview": preview, "category": category,
        "kind": KIND.get(category, "langfristig"), "origin": ORIGIN.get(category, "von dir angelegt (Obsidian)"),
        "uses": _uses(rel, category, memory.facts_file, memory.long_term is not None),
        "deletable": _deletable(rel),
        "created": _date(getattr(stat, "st_birthtime", stat.st_ctime)), "modified": _date(stat.st_mtime),
        "flags": ["seit über einem Jahr unverändert"] if old else [],
    }


def _walk(vault: Path):
    for root, dirs, files in os.walk(vault):
        dirs[:] = sorted(d for d in dirs if not _hidden(d) and not _is_link(Path(root) / d))
        for name in sorted(files):
            if name.endswith(".md"):
                yield Path(root) / name


def _stale(fact: str, time: str) -> bool:
    if _TIME_WORD_RE.search(fact):
        return True
    if not _BIRTH_RE.search(fact) and any(int(y) < datetime.now().year for y in _YEAR_RE.findall(fact)):
        return True
    try:
        return bool(time) and datetime.now() - datetime.fromisoformat(time) > timedelta(days=OLD_DAYS)
    except (ValueError, TypeError):
        return False


def _related(a: set[str], b: set[str]) -> bool:
    shared = len(a & b)
    return shared > 0 and shared >= 0.5 * min(len(a), len(b))


def facts(memory) -> list[dict]:
    lines = _facts(memory._read(memory.facts_file))
    origins = memory.fact_origins()
    norms = [_norm(f) for f in lines]
    stems = [_stems(f) for f in lines]
    out = []
    for i, fact in enumerate(lines):
        meta = complete_fact_record(origins.get(fact_key(fact)), fact_key(fact))
        related = [lines[j] for j in range(len(lines))
                   if j != i and norms[j] != norms[i] and _related(stems[i], stems[j])][:3]
        flags = (["doppelt"] if norms.count(norms[i]) > 1 else []) + (["möglicher Widerspruch"] if related else []) \
            + (["vielleicht veraltet"] if _stale(fact, meta["time"]) else []) \
            + (["abgelaufen"] if _expired(meta["valid_until"]) else [])
        out.append({"text": fact, "source": FACT_SOURCES.get(meta["source"], "unbekannt (vor dem 18.11.2026)"),
                    "time": str(meta["time"] or ""), "flags": flags, "related": related,
                    **{k: meta[k] for k in ("id", "status", "confirmed", "confirmed_by", "data_class", "context",
                                            "valid_until", "use", "area")},
                    "history": memory.fact_history(meta["id"])})
    return out


def explore(memory, query: str = "", category: str = "") -> dict:
    vault = memory.vault_path
    if vault is None or not vault.is_dir():
        return {"ok": False, "error": "Kein Vault gefunden.", "categories": [], "notes": [], "facts": [], "total": 0}
    query = str(query or "").strip().lower()
    category = str(category or "")
    counts: dict[str, int] = {}
    notes = []
    for path in _walk(vault):
        rel = path.relative_to(vault).as_posix()
        cat = _category(rel)
        counts[cat] = counts.get(cat, 0) + 1
        if category and cat != category:
            continue
        text = _read(path)
        if query and query not in rel.lower() and query not in text.lower():
            continue
        try:
            notes.append(_note(memory, rel, path, text))
        except OSError:
            continue
    notes.sort(key=lambda n: n["modified"], reverse=True)
    categories = [{"name": name, "notes": n, "kind": KIND.get(name, "langfristig"),
                   "origin": ORIGIN.get(name, "von dir angelegt (Obsidian)"),
                   "deletable": name in DELETABLE} for name, n in sorted(counts.items())]
    fact_list = [f for f in facts(memory) if not query or query in f["text"].lower()]
    return {"ok": True, "categories": categories, "notes": notes[:LIST_LIMIT], "total": len(notes),
            "facts": fact_list, "facts_file": memory.facts_file, "query": query, "category": category,
            "other_copies": list(OTHER_COPIES), "statuses": list(FACT_STATUSES), "data_classes": list(DATA_CLASSES)}


def read_note(memory, rel) -> dict:
    found = note_path(memory.vault_path, rel)
    if found is None:
        return {"ok": False, "error": "Diese Notiz gibt es nicht oder sie ist nicht lesbar."}
    path, rel = found
    text = _read(path, MAX_NOTE_CHARS + 1)
    return {"ok": True, **_note(memory, rel, path, text),
            "text": text[:MAX_NOTE_CHARS], "truncated": len(text) > MAX_NOTE_CHARS}


def _change_fact_line(memory, old: str, new: str | None) -> list[str] | None:
    """Genau die erste Zeile `- old` ersetzen (new) oder entfernen (None); alle anderen Zeilen bleiben, wo sie sind.
    Die Metadaten wandern zum neuen Text; ist kein gleicher Fakt mehr übrig, fallen sie weg, und die Abschnitte des
    Suchindex mit dem alten Text werden übersprungen. Rückgabe: Dateien mit Abschnitten, die ihn noch wörtlich
    enthalten (Kopien), None wenn sich nichts geändert hat."""
    with memory.facts_lock:
        lines = memory._read(memory.facts_file).splitlines()
        index = next((i for i, line in enumerate(lines) if line.startswith("- ") and line[2:].strip() == old), None)
        if not old or index is None:
            return None
        if new is None:
            del lines[index]
        else:
            lines[index] = f"- {new}"
        memory._write(memory.facts_file, "\n".join(lines).rstrip() + "\n")
        old_remains = _norm(old) in {_norm(f) for f in _facts("\n".join(lines))}
        if new is not None:
            memory.move_fact_meta(old, new, old_remains)
        elif not old_remains:
            memory.forget_fact(old)
    if old_remains or (new is not None and _norm(new) == _norm(old)):
        return []
    try:
        hits = memory.long_term.chunks_with(old) if memory.long_term is not None else []
        memory.exclude_chunks([h["hash"] for h in hits])
    except Exception as exc:  # noqa: BLE001 — der Fakt ist geändert, der Index darf das nicht verhindern (Regel 4)
        logger.warning("Suchindex nicht angepasst: %s", exc)
        hits = []
    return sorted({h["file"] for h in hits})


def _close_sleep_changes(fact: str) -> None:
    """Eine Korrektur der Nacht, deren Rücknahme den gelöschten oder geänderten Fakt zurückbrächte, gilt als erledigt
    (`sleep_review.undo` nimmt nichts zurück, was `undone` ist)."""
    state = day_cycle.load_state()
    report = state.get("last_report") or {}
    hit = False
    for change in report.get("changes", []):
        if isinstance(change, dict) and not change.get("undone") and fact in (change.get("old"), change.get("new")):
            change["undone"] = change["changed_in_explorer"] = hit = True
    if hit:
        state["last_report"] = report
        try:
            day_cycle.save_state(state)
        except OSError as exc:
            logger.warning("Schlafbericht nicht angepasst: %s", exc)


def change(memory, data: dict) -> dict:
    """Ein Auftrag aus dem Panel: edit_fact, confirm_fact, set_fact_meta, delete_fact, delete_note, delete_category."""
    action = data.get("action")
    if action == "edit_fact":
        old = str(data.get("old") or "")
        new = " ".join(str(data.get("new") or "").split())
        if not new or len(new) > MAX_FACT:
            return {"ok": False, "action": action, "error": f"Ein Fakt braucht Text, höchstens {MAX_FACT} Zeichen."}
        if _change_fact_line(memory, old, new) is None:
            return {"ok": False, "action": action, "error": "Der Fakt hat sich inzwischen geändert. Bitte neu laden."}
        _close_sleep_changes(old)
        self_optimize.log_event("memory_explorer", action=action)
        return {"ok": True, "action": action, "message": "Fakt korrigiert."}
    if action in ("confirm_fact", "set_fact_meta"):
        fields = {"confirmed": True} if action == "confirm_fact" else \
            {k: data[k] for k in ("status", "data_class", "valid_until", "use", "area") if k in data}
        text, confirmed = str(data.get("text") or ""), data.get("confirm") is True
        before = complete_fact_record(memory.fact_origins().get(fact_key(text)), fact_key(text))
        moves = "area" in fields and fields["area"] != before["area"]
        if moves and not confirmed and {before["data_class"], fields.get("data_class")} & {"vertraulich", "geheim"}:
            return {"ok": False, "action": action, "needs_confirm": True,
                    "error": "Vertrauliche oder geheime Fakten wechseln den Bereich nur nach Bestätigung."}
        if not fields or memory.update_fact_meta(text, transfer_ok=confirmed, **fields) is None:
            return {"ok": False, "action": action, "error": "Nicht geändert: Fakt nicht gefunden oder Wert ungültig."}
        if moves:   # 37.5: woher, wohin, welche Datenklasse - nie der Text
            self_optimize.log_event("memory_explorer", action="move_fact_area", source_area=before["area"] or "allgemein",
                                    target_area=fields["area"] or "allgemein",
                                    data_class=fields.get("data_class") or before["data_class"])
        self_optimize.log_event("memory_explorer", action=action)
        return {"ok": True, "action": action, "message": "Fakt bestätigt." if action == "confirm_fact"
                else "Angaben zum Fakt gespeichert."}
    if action not in ("delete_fact", "delete_note", "delete_category"):
        return {"ok": False, "action": action, "error": "Unbekannter Auftrag."}
    if data.get("confirm") is not True:
        return {"ok": False, "action": action, "error": "Löschen nur nach Bestätigung."}
    if action == "delete_fact":
        fact = str(data.get("text") or "")
        copies = _change_fact_line(memory, fact, None)
        if copies is None:
            return {"ok": False, "action": action, "error": "Der Fakt hat sich inzwischen geändert. Bitte neu laden."}
        _close_sleep_changes(fact)
        self_optimize.log_event("memory_explorer", action=action, count=1)
        return {"ok": True, "action": action, "deleted": 1, "message": "Fakt gelöscht.",
                "copies": copies, "other_copies": list(OTHER_COPIES)}
    vault = memory.vault_path
    if action == "delete_note":
        rels = [data.get("path")]
    else:
        name = str(data.get("category") or "")
        if name not in DELETABLE:
            return {"ok": False, "action": action, "error": "Diese Kategorie lässt sich hier nicht löschen."}
        base = vault / name if vault else None
        rels = [p.relative_to(vault).as_posix() for p in _walk(base)] if base and base.is_dir() else []
    deleted = []
    for rel in rels:
        found = note_path(vault, rel)
        if found is None or not _deletable(found[1]):
            continue
        try:
            found[0].unlink()
            deleted.append(found[1])
        except OSError as exc:
            logger.warning("Notiz nicht gelöscht: %s", exc)
    if not deleted:
        return {"ok": False, "action": action, "error": "Nichts gelöscht: nur Notizen in löschbaren Ordnern, "
                                                        "nie identity.md oder die laufende Sitzung."}
    if memory.long_term is not None:
        memory.long_term.forget(deleted)
    self_optimize.log_event("memory_explorer", action=action, count=len(deleted))
    return {"ok": True, "action": action, "deleted": len(deleted), "other_copies": list(OTHER_COPIES),
            "message": f"{len(deleted)} Notiz(en) gelöscht."}

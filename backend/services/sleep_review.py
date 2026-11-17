"""Was Trinity im Schlaf tut (Zieldatei 11.6, Nutzer-Entscheidung 2026-11-10) — nur lokal, nichts geht nach außen.

  1. Sicherung der Fakten-Datei (memory/sleep_backups/<Datum>/).
  2. Fakten prüfen: Doppeltes entfernen (fester Code), Widersprüche und Veraltetes korrigieren (lokales Modell). Eine
     Korrektur gilt nur, wenn ihr Beleg WÖRTLICH in den gespeicherten Gesprächen steht — sonst verworfen (das 7B
     erfindet manchmal). Höchstens `sleep.max_changes` (5) je Nacht. Jede Änderung ist einzeln rücknehmbar (undo).
  3. Eigene Antworten seit dem letzten Schlaf prüfen: wo der Nutzer widersprach („nein“, „falsch“, „stimmt nicht“,
     👎) oder Trinity nicht antworten konnte — fester Code, nur ein Bericht, keine Selbstentwicklung.
  4. Neue Schlüsse: höchstens 3, nur als „EINSCHÄTZUNG“ in Schlaf/Einschätzungen.md, nie in die Fakten.
  5. Schlafbericht im Vault unter Schlaf/<Datum>.md.
Nie: identity.md, Sicherheitskern, Einstellungen, Code, Zahlungen, Nachrichten nach außen.
"""
from __future__ import annotations

import contextlib
import json
import logging
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from backend.services import day_cycle, self_optimize
from backend.services.config import PROJECT_ROOT, get as cfg_get

logger = logging.getLogger("trinity.sleep_review")

BACKUP_DIR = PROJECT_ROOT / "memory" / "sleep_backups"
MAX_CORPUS_CHARS = 9000
MIN_EVIDENCE_CHARS = 12
_CORRECTION_RE = re.compile(r"(?i)^\s*(?:nein\b|falsch\b|das stimmt nicht|stimmt nicht|das ist nicht richtig|"
                            r"quatsch\b|du irrst|that'?s wrong|no,)")
_JSON_RE = re.compile(r"\[.*\]", re.DOTALL)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", str(text).lower())).strip()


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip().lower()


def _facts(text: str) -> list[str]:
    return [line[2:].strip() for line in text.splitlines() if line.startswith("- ") and line[2:].strip()]


def _with_facts(text: str, facts: list[str]) -> str:
    """Die Fakten-Zeilen ersetzen, alles andere (Überschriften, Absätze) bleibt, wo es war."""
    out, it, placed = [], iter(facts), False
    for line in text.splitlines():
        if line.startswith("- "):
            if not placed:
                out.extend(f"- {f}" for f in it)
                placed = True
            continue
        out.append(line)
    if not placed:
        out.extend(f"- {f}" for f in facts)
    return "\n".join(out).rstrip() + "\n"


def _corpus(memory) -> str:  # noqa: ARG001 — Signatur bleibt, das Gedächtnis wird bewusst NICHT gelesen
    """Was der Nutzer selbst gesagt hat — nur aus dem strukturierten Interaktions-Log (`user_text`), nie aus dem
    Markdown der Sitzungen. Sicherheitsprüfung 2026-11-11: Trinitys eigene Antworten können Text von Webseiten
    enthalten; eine Zeile „**User:** …“ darin sähe im Markdown wie ein Satz des Nutzers aus und lieferte einen
    gefälschten „Beleg“."""
    parts = [str(e["user_text"]) for e in self_optimize._read_interactions()[-300:]
             if e.get("type") == "interaction" and e.get("user_text")]
    return "\n".join(parts)[-MAX_CORPUS_CHARS * 2:]


def _ask_json(router, prompt: str) -> list:
    reply = router.ask("Du bist Trinitys Gedächtnis-Prüfer. Antworte nur mit gültigem JSON, ohne Erklärung.",
                       [{"role": "user", "content": prompt}], task_type="learn", local_only=True)
    match = _JSON_RE.search(str((reply or {}).get("text") or ""))
    try:
        data = json.loads(match.group(0)) if match else []
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def _dedupe(facts: list[str], changes: list[dict]) -> list[str]:
    seen, kept = set(), []
    for fact in facts:
        key = _norm(fact)
        if key in seen:
            changes.append({"id": f"c-{uuid.uuid4().hex[:8]}", "kind": "dedupe", "old": fact, "new": None,
                            "reason": "doppelt", "evidence": None})
            continue
        seen.add(key)
        kept.append(fact)
    return kept


_STOP = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "und", "oder", "aber",
         "nutzer", "nutzers", "user", "trinity", "nicht", "mehr", "auch", "noch", "sich", "sein", "seine", "seinen",
         "ihr", "ihre", "hat", "haben", "ist", "sind", "war", "wird", "ich", "mein", "meine", "mich", "mir", "du",
         "jetzt", "inzwischen", "schon", "immer", "sehr", "mit", "von", "für", "fuer", "auf", "aus", "bei", "nach",
         "über", "ueber", "einem", "dass", "wie", "was", "als", "zum", "zur", "the", "and"}
MAX_CANDIDATES = 20


def _stems(text: str) -> set[str]:
    """Grobe Wortstämme (erste 4 Buchstaben bedeutungstragender Wörter) — „wohnt“ und „wohne“ passen zusammen."""
    return {w[:4] for w in _norm(text).split() if len(w) >= 4 and w not in _STOP}


def _corrections(router, facts: list[str], corpus: str, limit: int, changes: list[dict]) -> list[str]:
    """Live-Befund 2026-11-10 (qwen2.5:7b, nummerierte Liste): das Modell verwechselte die Nummern und löschte richtige
    Fakten mit fremden Belegen. Deshalb: eine Frage je Fakt; der Beleg muss wörtlich in den Gesprächen stehen UND
    inhaltlich zum Fakt passen (gemeinsame Wortstämme); der neue Fakt muss sich auf den Beleg stützen; das Modell darf
    nur ersetzen, nie löschen (gelöscht wird nur exakt Doppeltes, fester Code)."""
    if not facts or not corpus.strip() or limit <= 0:
        return facts
    corpus_flat, corpus_stems = _flat(corpus), _stems(corpus)
    candidates = [i for i, f in enumerate(facts) if _stems(f) & corpus_stems][:MAX_CANDIDATES]
    applied = 0
    for index in candidates:
        if applied >= limit:
            break
        fact = facts[index]
        prompt = (
            f"Fakt über den Nutzer: „{fact}“\n\nAusschnitte aus gespeicherten Gesprächen:\n{corpus[-MAX_CORPUS_CHARS:]}\n\n"
            "Zeigt ein Satz aus den Gesprächen EINDEUTIG, dass genau dieser Fakt veraltet oder falsch ist? Antworte als "
            'Liste mit höchstens einem Objekt: [{"neu": "<der richtige Fakt als ganzer Satz>", "beleg": "<WÖRTLICHES '
            'Zitat dieses Satzes>", "grund": "<kurz>"}]. Sonst: [].')
        items = [i for i in _ask_json(router, prompt) if isinstance(i, dict)][:1]
        if not items:
            continue
        item = items[0]
        evidence = str(item.get("beleg") or "").strip()
        new = re.sub(r"\s+", " ", str(item.get("neu") or "")).strip()[:200]
        if (len(evidence) < MIN_EVIDENCE_CHARS or _flat(evidence) not in corpus_flat      # wörtlich belegt
                or not _stems(fact) & _stems(evidence)                                   # Beleg gehört zu diesem Fakt
                or not new or len(_stems(new) & _stems(evidence)) < 1                   # neuer Fakt stützt sich darauf
                or _norm(new) == _norm(fact)):
            continue
        changes.append({"id": f"c-{uuid.uuid4().hex[:8]}", "kind": "replace", "old": fact, "new": new,
                        "reason": str(item.get("grund") or "")[:200], "evidence": evidence[:300]})
        facts[index] = new
        applied += 1
    return facts


def _mistakes(since: datetime | None) -> list[dict]:
    """Eigene Fehler seit dem letzten Schlaf — fester Code, kein Modell."""
    entries = [e for e in self_optimize._read_interactions() if e.get("type") == "interaction"]
    found = []
    for before, after in zip(entries, entries[1:]):
        try:
            at = datetime.fromisoformat(str(before.get("timestamp")))
        except ValueError:
            continue
        at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
        if since is not None and at < since:
            continue
        corrected = bool(_CORRECTION_RE.match(str(after.get("user_text") or "")))
        failed = before.get("source") == "fallback"
        if corrected or failed:
            found.append({"at": str(before.get("timestamp"))[:16], "question": str(before.get("user_text") or "")[:200],
                          "answer": str(before.get("trinity_text") or "")[:200],
                          "why": "du hast widersprochen" if corrected else "ich konnte nicht antworten",
                          "correction": str(after.get("user_text") or "")[:200] if corrected else ""})
    return found[-10:]


def _conclusions(router, facts: list[str], corpus: str) -> list[dict]:
    if not facts:
        return []
    prompt = ("Fakten über den Nutzer:\n" + "\n".join(f"- {f}" for f in facts) + "\n\nGespräche (Auszug):\n"
              + corpus[-4000:] + "\n\nWelche höchstens 3 vorsichtigen neuen Schlüsse lassen sich daraus ziehen, die "
              'NICHT schon als Fakt dastehen? Je Objekt: {"einschaetzung": "<ein Satz>", "grund": "<worauf gestützt>"}. '
              "Nichts Sicheres: [].")
    out = []
    for item in _ask_json(router, prompt)[:3]:
        if isinstance(item, dict) and 10 <= len(str(item.get("einschaetzung") or "")) <= 240:
            out.append({"text": str(item["einschaetzung"]).strip(), "reason": str(item.get("grund") or "")[:200]})
    return out


def run(core, settings: dict, abort=lambda: False, now: datetime | None = None) -> dict:
    """Ein Schlaf. Gibt den Bericht zurück (wird von day_cycle gespeichert). Prüft `abort` zwischen den Schritten."""
    now = now or datetime.now()
    memory = core.memory
    facts_file = memory.facts_file
    report = {"date": now.date().isoformat(), "changes": [], "mistakes": [], "conclusions": [], "aborted": False,
              "facts_file": facts_file}
    previous = day_cycle.load_state().get("last_sleep_date")
    since = datetime.fromisoformat(previous).replace(tzinfo=timezone.utc) if previous else None
    text = memory._read(facts_file)
    # 1. Sicherung
    backup = BACKUP_DIR / now.date().isoformat()
    backup.mkdir(parents=True, exist_ok=True)
    (backup / Path(facts_file).name).write_text(text, encoding="utf-8")
    report["backup"] = str(backup)
    steps_done = ["Sicherung"]
    # 2. Fakten
    facts = _dedupe(_facts(text), report["changes"])
    if not abort():
        corpus = _corpus(memory)
        facts = _corrections(core.router, facts, corpus, int(cfg_get(settings, "sleep.max_changes", 5) or 5),
                             report["changes"])
        steps_done.append("Fakten")
    else:
        corpus = ""
    if report["changes"]:
        # Panel-Nachrichten wecken Trinity nicht: Memory Explorer oder „Merke dir“ können die Datei während des
        # Schlafs geändert haben — dann gewinnt deren Stand, die Korrekturen dieser Nacht entfallen.
        with getattr(memory, "facts_lock", None) or contextlib.nullcontext():
            if memory._read(facts_file) == text:
                memory._write(facts_file, _with_facts(text, facts))
            else:
                logger.info("Fakten während des Schlafs geändert — %d Korrekturen verworfen", len(report["changes"]))
                report["changes"], report["facts_changed"] = [], True
                facts = _facts(memory._read(facts_file))
    # 3. eigene Antworten
    if not abort():
        report["mistakes"] = _mistakes(since)
        steps_done.append("eigene Antworten")
    # 4. Einschätzungen
    if not abort() and cfg_get(settings, "sleep.conclusions", True):
        report["conclusions"] = _conclusions(core.router, facts, corpus or _corpus(memory))
        if report["conclusions"]:
            note = memory._read("Schlaf/Einschätzungen.md") or "# Einschätzungen aus dem Schlaf\n\nNur Einschätzungen, keine Fakten (Zieldatei 8.1, 11.6).\n"
            lines = "\n".join(f"- EINSCHÄTZUNG ({report['date']}): {c['text']} — Grund: {c['reason']}"
                              for c in report["conclusions"])
            memory._write("Schlaf/Einschätzungen.md", note.rstrip() + "\n" + lines + "\n")
        steps_done.append("Einschätzungen")
    report["aborted"] = abort()
    report["steps"] = steps_done
    # 5. Bericht
    report["path"] = f"Schlaf/{report['date']}.md"
    memory._write(report["path"], render(report))
    self_optimize.log_event("sleep", changes=len(report["changes"]), mistakes=len(report["mistakes"]),
                            conclusions=len(report["conclusions"]), aborted=report["aborted"])
    return report


def render(report: dict) -> str:
    lines = [f"# Schlafbericht {report['date']}", "",
             "Nur lokal geprüft (Zieldatei 11.6). Jede Korrektur ist im Panel „Schlaf“ einzeln rücknehmbar.", ""]
    if report.get("aborted"):
        lines += ["Abgebrochen (geweckt) nach: " + ", ".join(report.get("steps", [])), ""]
    lines += ["## Korrekturen an den Fakten", ""]
    for c in report["changes"] or []:
        what = {"dedupe": "doppelt, entfernt", "remove": "entfernt", "replace": f"ersetzt durch „{c['new']}“"}[c["kind"]]
        lines.append(f"- „{c['old']}“ — {what}" + (f". Beleg: „{c['evidence']}“" if c.get("evidence") else ""))
    if not report["changes"]:
        lines.append("- keine" + (" (die Fakten wurden während des Schlafs geändert, deren Stand gilt)"
                                  if report.get("facts_changed") else ""))
    lines += ["", "## Wo ich danebenlag", ""]
    for m in report["mistakes"] or []:
        lines.append(f"- {m['at']}: „{m['question']}“ — {m['why']}" + (f": „{m['correction']}“" if m["correction"] else ""))
    if not report["mistakes"]:
        lines.append("- nichts gefunden")
    lines += ["", "## Einschätzungen (keine Fakten)", ""]
    for c in report["conclusions"] or []:
        lines.append(f"- EINSCHÄTZUNG: {c['text']} — Grund: {c['reason']}")
    if not report["conclusions"]:
        lines.append("- keine")
    return "\n".join(lines) + "\n"


def undo(memory, change_id: str) -> tuple[bool, str]:
    """Eine Korrektur der letzten Nacht zurücknehmen (11.6)."""
    state = day_cycle.load_state()
    report = state.get("last_report") or {}
    change = next((c for c in report.get("changes", []) if c.get("id") == change_id), None)
    if change is None or change.get("undone"):
        return False, "Diese Korrektur gibt es nicht (mehr)."
    facts_file = report.get("facts_file") or memory.facts_file
    with getattr(memory, "facts_lock", None) or contextlib.nullcontext():
        text = memory._read(facts_file)
        facts = _facts(text)
        if change["kind"] == "replace" and change["new"] in facts:
            facts[facts.index(change["new"])] = change["old"]
        elif change["old"] not in facts:
            facts.append(change["old"])
        memory._write(facts_file, _with_facts(text, facts))
    change["undone"] = True
    state["last_report"] = report
    day_cycle.save_state(state)
    self_optimize.log_event("sleep_undo", id=change_id, kind=change["kind"])
    return True, f"Zurückgenommen: „{change['old']}“ steht wieder in den Fakten."

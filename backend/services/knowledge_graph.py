"""
Zusammenhänge — Wissensgraph aus Quellen (Zieldatei 36.3, Trinity Personal, Schritt 12, 2026-11-22) — PROTOTYP.

36.3: Der Graph ist eine Navigations- und Zusammenhangsschicht. Er erzeugt keine zusätzlichen Tatsachen.
  - Er wird bei jedem Öffnen aus den Quellen berechnet und nirgends gespeichert. Löschen oder Korrigieren in einer
    Quelle wirkt deshalb sofort (36.5), und es gibt keine abgeleitete Kopie, die liegen bleiben könnte (44).
  - Quellen sind dieselben wie bei der Zeitleiste (Ziele, Entscheidungs-Akten, Lernziele). Freigegeben werden sie im
    Panel „Zeitleiste“, ohne Freigabe bleibt der Graph leer.
  - Jede Beziehung hat eine Grundlage, die relative Datei im Vault. Es gibt zwei Arten:
      struktur — steht so in der Quelle: Ziel hat Teilziel, Teilziel wartet auf Teilziel, Notiz liegt im Zielordner,
                 Entscheidung oder Lernziel gehört zu einem Bereich.
      verweis  — ein Obsidian-Link [[…]], den jemand in die Quelldatei geschrieben hat.
  - Schlussfolgerungen (ähnliche Themen, vermutete Personen, Modell-Vorschläge) baut der Graph nicht.

Nur im Kontext Personal, nur die sichtbaren Bereiche. Inhalte kommen nie in den Gesprächskontext (CLAUDE.md,
Kontext-Aufbau), nur ins Panel. Weitergegeben wird nichts.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.knowledge_graph")

MAX_NODES = 300
MAX_EDGES = 900
MAX_FILE_BYTES = 200_000
OFF_REPLY = "Die Zusammenhänge sind aus (knowledge_graph.enabled)."
WORK_REPLY = "Die Zusammenhänge gibt es nur im Kontext Personal."
NO_VAULT_REPLY = "Ohne Vault gibt es keine Zusammenhänge."
NO_SOURCE_NOTE = "Noch keine Quelle freigegeben. Freigeben kannst du sie im Panel „Zeitleiste“."
NOTE = ("Nur was in deinen Dateien steht, keine Schlussfolgerungen. Jede Beziehung nennt ihre Datei. "
        "Berechnet beim Öffnen, nichts gespeichert.")
# Reihenfolge beim Kürzen: was zuerst steht, bleibt.
TYPE_ORDER = ("bereich", "ziel", "entscheidung", "lernen", "teilziel", "notiz")
_LINK_RE = re.compile(r"\[\[([^\]|#\n]+)(?:#[^\]|\n]*)?(?:\|[^\]\n]*)?\]\]")


def _one_line(text, limit: int = 120) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _key(target: str) -> str:
    target = target.strip().replace("\\", "/").strip("/")
    if target.lower().endswith(".md"):
        target = target[:-3]
    return target.casefold()


def links_in(text: str) -> list[str]:
    """Ziele der Obsidian-Links in einem Text, ohne Abschnitt und Anzeigename, in Reihenfolge, ohne Doppelte."""
    seen, out = set(), []
    for match in _LINK_RE.finditer(text or ""):
        target = match.group(1).strip()
        if target and _key(target) not in seen:
            seen.add(_key(target))
            out.append(target)
    return out


class KnowledgeGraph:
    def __init__(self, settings: dict, timeline):
        self.enabled = bool(cfg_get(settings, "knowledge_graph.enabled", True))
        self.timeline = timeline  # liefert Quellen-Freigabe, Leser und Bereichsnamen (personal_timeline.py)

    def _vault(self) -> Path | None:
        vault = getattr(self.timeline.memory, "vault_path", None)
        return Path(vault) if vault is not None else None

    def _guard(self) -> str | None:
        if not self.enabled:
            return OFF_REPLY
        if self.timeline.context_fn() != "personal":
            return WORK_REPLY
        if self._vault() is None:
            return NO_VAULT_REPLY
        return None

    @staticmethod
    def _read(path: Path) -> str:
        try:
            if path.is_file() and path.stat().st_size <= MAX_FILE_BYTES:
                return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            pass
        return ""

    def build(self) -> dict:
        """Knoten und Beziehungen aus den freigegebenen Quellen. Liest nur, schreibt nie."""
        vault = self._vault()
        sources = self.timeline._meta()["sources"]
        nodes: dict[str, dict] = {}
        edges: list[dict] = []
        names: dict[str, str] = {}       # Link-Schlüssel → Knoten
        texts: list[tuple[str, str, str]] = []  # (Knoten, Grundlage, Text) für die Links

        def rel(path: Path) -> str:
            try:
                return path.relative_to(vault).as_posix()
            except ValueError:
                return path.name

        def node(nid, ntype, label, path="", detail="", source=""):
            nodes.setdefault(nid, {"id": nid, "type": ntype, "label": _one_line(label) or nid, "detail": detail,
                                   "path": path, "source": source})
            return nid

        def edge(a, b, relation, kind, basis):
            if a != b:
                edges.append({"from": a, "to": b, "relation": relation, "kind": kind, "basis": basis})

        def name(nid, *keys):
            for k in keys:
                if k:
                    names.setdefault(_key(str(k)), nid)

        def area(nid, area_id, basis):
            if area_id:
                label = self.timeline._area_label(area_id) or area_id
                edge(nid, node(f"bereich:{area_id}", "bereich", label, detail="Bereich"), "gehört zu Bereich",
                     "struktur", basis)

        if sources.get("goals"):
            for goal in self.timeline._goal_items():
                slug = str(goal.get("slug") or goal.get("id") or "")
                if not slug:
                    continue
                folder = vault / "Ziele" / (".archiv" if goal.get("archived") else "") / slug
                basis = rel(folder / "meta.json")
                kind = {"projekt": "Projekt", "routine": "Routine"}.get(goal.get("kind"), "Ziel")
                detail = kind + (" · archiviert" if goal.get("archived") else f" · {goal.get('status')}"
                                 if goal.get("status") else "")
                gid = node(f"ziel:{slug}", "ziel", goal.get("title", slug), rel(folder / "ziel.md"), detail, "goals")
                name(gid, rel(folder / "ziel"), f"Ziele/{slug}/ziel", slug, goal.get("title"))
                by_id = {}
                for m in goal.get("milestones") or []:
                    mid = node(f"teilziel:{slug}:{m.get('id')}", "teilziel", m.get("title", ""), basis,
                               "erledigt" if m.get("done") else "offen", "goals")
                    by_id[m.get("id")] = mid
                    edge(gid, mid, "hat Teilziel", "struktur", basis)
                for m in goal.get("milestones") or []:
                    if m.get("after") in by_id:
                        edge(by_id[m.get("id")], by_id[m["after"]], "wartet auf", "struktur", basis)
                texts.append((gid, rel(folder / "ziel.md"), self._read(folder / "ziel.md")))
                for note_path in sorted(folder.glob("*.md"))[:50] if folder.is_dir() else []:
                    if note_path.name == "ziel.md":
                        continue
                    nid = node(f"notiz:{_key(rel(note_path))}", "notiz", note_path.stem, rel(note_path), "Notiz",
                               "goals")
                    name(nid, rel(note_path), note_path.stem)
                    edge(gid, nid, "hat Notiz", "struktur", rel(note_path))
                    texts.append((nid, rel(note_path), self._read(note_path)))
        if sources.get("decisions"):
            for record in self.timeline._decision_items():
                meta, path = record.get("meta") or {}, Path(record.get("path") or "")
                if not meta.get("id"):
                    continue
                basis = rel(path)
                detail = "Entscheidung" + (f" · {meta.get('status')}" if meta.get("status") else "")
                did = node(f"entscheidung:{meta['id']}", "entscheidung", record.get("question") or meta["id"], basis,
                           detail, "decisions")
                name(did, basis, f"Entscheidungen/{path.stem}", path.stem, meta["id"])
                area(did, meta.get("bereich", ""), basis)
                texts.append((did, basis, record.get("body") or ""))
        if sources.get("learning"):
            for goal in self.timeline._learning_items():
                lid = str(goal.get("id") or "")
                if not lid:
                    continue
                folder = vault / "Lernen" / lid
                basis = rel(folder / "meta.json")
                nid = node(f"lernen:{lid}", "lernen", goal.get("title", lid), rel(folder / "lernziel.md"), "Lernziel",
                           "learning")
                name(nid, rel(folder / "lernziel"), lid, goal.get("title"))
                area(nid, goal.get("bereich", ""), basis)
                texts.append((nid, rel(folder / "lernziel.md"), self._read(folder / "lernziel.md")))

        for source_id, basis, text in texts:
            for target in links_in(text):
                target_id = names.get(_key(target))
                if target_id is None:
                    target_id = node(f"link:{_key(target)}", "notiz", target, "", "nicht in den freigegebenen Quellen")
                edge(source_id, target_id, "verweist auf", "verweis", basis)

        order = {t: i for i, t in enumerate(TYPE_ORDER)}
        kept = sorted(nodes.values(), key=lambda n: order.get(n["type"], len(order)))[:MAX_NODES]
        ids = {n["id"] for n in kept}
        unique, seen = [], set()
        for e in edges:
            sig = (e["from"], e["to"], e["relation"])
            if e["from"] in ids and e["to"] in ids and sig not in seen:
                seen.add(sig)
                unique.append(e)
        truncated = len(nodes) > MAX_NODES or len(unique) > MAX_EDGES
        return {"nodes": kept, "edges": unique[:MAX_EDGES], "truncated": truncated, "sources": dict(sources)}

    def info(self) -> dict:
        blocked = self._guard()
        if blocked:
            return {"ok": False, "available": False, "message": blocked, "nodes": [], "edges": [], "sources": {}}
        try:
            graph = self.build()
        except Exception as exc:  # noqa: BLE001 — eine kaputte Quelle darf das Panel nicht sperren
            logger.warning("Zusammenhänge nicht berechenbar: %s", exc)
            return {"ok": False, "available": True, "message": "Die Zusammenhänge ließen sich gerade nicht berechnen.",
                    "nodes": [], "edges": [], "sources": {}}
        note = NOTE if any(graph["sources"].values()) else NO_SOURCE_NOTE
        return {"ok": True, "available": True, "note": note, **graph}

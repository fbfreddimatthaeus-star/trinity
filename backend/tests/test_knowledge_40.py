"""Zieldatei 40 — Wissenszentrale: Quellen mit Rechten, Einlesen, Suche, Original öffnen (PROTOTYP 2026-11-21)."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

import numpy as np
import pytest

from backend.agents.orchestrator import Orchestrator, classify_intent
from backend.services import data_overview
from backend.services import knowledge_center as kc
from backend.services.knowledge_center import KnowledgeCenter, parse_knowledge_command
from backend.tests.test_backup import ask
from backend.tests.test_main import make_core

GROUPS = (("miete", "vermieter", "wohnung"), ("auto", "werkstatt", "reifen"))


class FakeEmbedder:
    """Zwei Themen-Achsen statt eines echten Modells — „Wohnungskosten“ liegt nahe bei „Vermieter“."""

    def __init__(self, up: bool = True):
        self.up = up
        self.calls = 0

    def available(self) -> bool:
        return self.up

    def encode(self, texts, **_kwargs):
        self.calls += 1
        rows = [[float(sum(word in t.lower() for word in group)) for group in GROUPS] for t in texts]
        return np.asarray(rows, dtype=np.float32)


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def setup(tmp_path, *, embedder=None, context="personal", folders=None):
    docs = tmp_path / "Dokumente"
    write(docs / "Mietvertrag.txt", "Der Vermieter erhöht die Kaltmiete ab März um zwanzig Euro.")
    write(docs / "Notizen" / "werkstatt.md", "Termin in der Werkstatt: Reifenwechsel am Freitag.")
    (docs / "foto.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32)
    write(docs / "credentials.json", '{"token": "nie-lesen"}')
    write(docs / ".versteckt" / "geheim.txt", "versteckter Ordner")
    vault = tmp_path / "vault"
    vault.mkdir()
    settings = {"file_access": {"folders": folders if folders is not None else [{"path": str(docs), "write": False}]},
                "knowledge_center": {"enabled": True, "sources": []}}
    state = {"context": context}
    center = KnowledgeCenter(settings, vault, embedder=embedder or FakeEmbedder(), context_fn=lambda: state["context"])
    return center, settings, docs, vault, state


def add(settings, path, context="personal", data_class="persönlich", vault=None) -> dict:
    patch, msg = kc.add_patch(settings, str(path), context, data_class, vault=vault)
    assert patch is not None, msg
    settings["knowledge_center"] = {**settings["knowledge_center"], **patch["knowledge_center"]}
    return kc.sources(settings)[-1]


def digest(folder: Path) -> dict[str, str]:
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(folder.rglob("*")) if p.is_file()}


# ── Befehl im Chat ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, query", [
    ("Durchsuche meine Dokumente nach Mietvertrag", "Mietvertrag"),
    ("Such in meinen Unterlagen nach Kündigung Fitnessstudio?", "Kündigung Fitnessstudio"),
    ("Trinity, finde in meinen Dateien die Steuererklärung", "die Steuererklärung"),
    ("Was steht in meinen Notizen zu Reifenwechsel?", "Reifenwechsel"),
    ("Wissenszentrale: Garantie", "Garantie"),
])
def test_parse_search(text, query):
    assert parse_knowledge_command(text) == {"action": "search", "query": query}


def test_parse_sources():
    assert parse_knowledge_command("Welche Wissensquellen hast du?") == {"action": "sources"}


@pytest.mark.parametrize("text", [
    "Such im Internet nach Wetter", "Öffne die Datei Mietvertrag", "zeig mir den Ordner Dokumente",
    "Mein Ziel ist eine neue Wohnung", "Durchsuche das Web nach Mietpreisen", "", "x" * 400,
])
def test_parse_negative(text):
    assert parse_knowledge_command(text) is None


def test_classify_intent():
    assert classify_intent("Durchsuche meine Dokumente nach Mietvertrag") == "knowledge"
    assert classify_intent("Such im Internet nach Wetter") != "knowledge"


# ── Quellen und Rechte ─────────────────────────────────────────────────────

def test_add_only_inside_released_folder(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path, folders=[])
    patch, msg = kc.add_patch(settings, str(docs), "personal", vault=vault)
    assert patch is None and "nicht freigegeben" in msg
    settings["file_access"]["folders"] = [{"path": str(tmp_path)}]
    patch, msg = kc.add_patch(settings, str(vault), "personal", vault=vault)
    assert patch is None and "Vault" in msg
    patch, msg = kc.add_patch(settings, str(tmp_path), "personal", vault=vault)
    assert patch is None and "Vault" in msg                       # Quelle, die den Vault enthält, auch nicht
    patch, _ = kc.add_patch(settings, str(docs / "credentials.json"), "personal", vault=vault)
    assert patch is None
    patch, msg = kc.add_patch(settings, str(tmp_path / "gibtsnicht"), "personal", vault=vault)
    assert patch is None and "gibt es nicht" in msg
    patch, _ = kc.add_patch(settings, str(kc.PROJECT_ROOT / "backend"), "personal", vault=vault)
    assert patch is None


def test_add_sets_read_and_search_with_time_rest_never(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path)
    source = add(settings, docs, data_class="vertraulich", vault=vault)
    assert source["rights"]["read"] and source["rights"]["search"]
    assert all(source["rights"][r] == "" for r in ("create", "modify", "delete", "send"))
    assert source["data_class"] == "vertraulich" and source["context"] == "personal"
    patch, msg = kc.add_patch(settings, str(docs), "personal", vault=vault)
    assert patch is None and "schon" in msg


def test_rights_read_off_turns_search_off_and_unknown_right_refused(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path)
    source = add(settings, docs, vault=vault)
    patch, _ = kc.rights_patch(settings, source["id"], "read", False)
    rights = patch["knowledge_center"]["sources"][0]["rights"]
    assert rights["read"] == "" and rights["search"] == ""
    for right in ("delete", "send", "modify", "create"):
        assert kc.rights_patch(settings, source["id"], right, True)[0] is None
    assert kc.rights_patch(settings, "000000000000", "read", True)[0] is None
    manual = {"knowledge_center": {"sources": [{"path": str(docs), "rights": {"read": "x", "send": "2026-01-01"}}]}}
    assert kc.sources(manual)[0]["rights"]["send"] == ""          # von Hand eingetragen zählt nicht


# ── Einlesen ───────────────────────────────────────────────────────────────

def test_scan_reads_only_and_counts(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path)
    source = add(settings, docs, vault=vault)
    before = digest(docs)
    result = center.scan(source["id"])
    assert result["ok"] is True, result
    assert result["new"] == 3 and result["skipped"] == 1          # credentials.json übersprungen, .versteckt nie besucht
    assert digest(docs) == before                                 # Quelle unverändert
    stored = json.loads((vault / "rag_index" / "knowledge" / "documents.json").read_text(encoding="utf-8"))
    assert stored["derived"] is True
    names = {m["name"]: m for m in stored["docs"].values()}
    assert set(names) == {"Mietvertrag.txt", "werkstatt.md", "foto.png"}
    assert names["foto.png"]["status"] == "nur Dateiname" and names["foto.png"]["parts"] == []
    assert names["Mietvertrag.txt"]["semantic"] is True and len(names["Mietvertrag.txt"]["sha256"]) == 64
    assert "nie-lesen" not in json.dumps(stored)

    again = center.scan(source["id"])
    assert again["same"] == 3 and again["new"] == again["changed"] == 0
    path = docs / "Mietvertrag.txt"
    path.write_text("Der Vermieter erhöht die Kaltmiete ab April.", encoding="utf-8")
    os.utime(path, ns=(time.time_ns(), time.time_ns() + 10_000_000))
    (docs / "Notizen" / "werkstatt.md").unlink()
    third = center.scan(source["id"])
    assert third["changed"] == 1 and third["removed"] == 1 and third["same"] == 1


def test_scan_without_embedder_keeps_classic_search(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path, embedder=FakeEmbedder(up=False))
    source = add(settings, docs, vault=vault)
    result = center.scan(source["id"])
    assert result["ok"] is True and "Bedeutung fehlt" in result["message"]
    found = center.search(query="Kaltmiete")
    assert [r["name"] for r in found["results"]] == ["Mietvertrag.txt"] and found["semantic"] is False


def test_scan_refuses_without_read_right(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path)
    source = add(settings, docs, vault=vault)
    patch, _ = kc.rights_patch(settings, source["id"], "read", False)
    settings["knowledge_center"] = patch["knowledge_center"]
    result = center.scan(source["id"])
    assert result["ok"] is False and "Lesen ist aus" in result["message"]


def test_extract_marks_limits(tmp_path):
    long = kc.extract(Path("lang.txt"), ("Wort " * 30_000).encode(), {})
    assert long.status == "unvollständig" and len(long.text) == kc.MAX_DOC_CHARS
    broken = kc.extract(Path("kaputt.txt"), ("\ufffd" * 50 + "abc").encode(), {})
    assert broken.status == "unsicher"
    empty = kc.extract(Path("leer.txt"), b"   ", {})
    assert empty.status in ("leer", "Fehler") and empty.text == ""
    audio = kc.extract(Path("ton.mp3"), b"ID3", {})
    assert audio.kind == "audio" and audio.status == "nur Dateiname"


# ── Suche ──────────────────────────────────────────────────────────────────

def scanned(tmp_path, **kw):
    center, settings, docs, vault, state = setup(tmp_path, **kw)
    source = add(settings, docs, vault=vault)
    assert center.scan(source["id"])["ok"] is True
    return center, settings, docs, vault, state, source


def test_search_name_wortlaut_and_bedeutung(tmp_path):
    center, *_ = scanned(tmp_path)
    by_name = center.search(query="Mietvertrag")["results"]
    assert by_name[0]["match"] == "Dateiname" and by_name[0]["snippet"] == ""
    by_text = center.search(query="Kaltmiete März")["results"]
    assert by_text[0]["match"] == "Wortlaut" and "Kaltmiete ab März" in by_text[0]["snippet"]
    assert len(by_text[0]["snippet"]) <= kc.SNIPPET_CHARS and by_text[0]["score"] is None
    by_meaning = center.search(query="Wohnungskosten")
    assert by_meaning["semantic"] is True
    assert [(r["name"], r["match"]) for r in by_meaning["results"]] == [("Mietvertrag.txt", "Bedeutung")]
    assert by_meaning["results"][0]["score"] >= kc.MIN_SCORE
    assert center.search(query="Steuererklärung")["results"] == []
    assert by_meaning["note"] == kc.DIRECT_NOTE


def test_search_filters_name_date_kind(tmp_path):
    center, *_ = scanned(tmp_path)
    listed = center.search()
    assert {r["match"] for r in listed["results"]} == {"Liste"} and listed["total"] == 3
    assert all(r["snippet"] == "" for r in listed["results"])
    assert [r["name"] for r in center.search(kind="image")["results"]] == ["foto.png"]
    assert [r["name"] for r in center.search(name="werk")["results"]] == ["werkstatt.md"]
    assert center.search(date_from="2999-01-01")["results"] == []
    assert len(center.search(date_to="2999-01-01")["results"]) == 3
    image = center.search(kind="image")["results"][0]
    assert "Inhalt nicht gelesen" in image["limits"]


def test_search_marks_changed_and_missing_files(tmp_path):
    center, _s, docs, *_ = scanned(tmp_path)
    path = docs / "Mietvertrag.txt"
    path.write_text("ganz anderer Inhalt, viel länger als vorher", encoding="utf-8")
    hit = center.search(name="Mietvertrag")["results"][0]
    assert "seit dem Einlesen geändert — neu einlesen" in hit["limits"]
    path.unlink()
    hit = center.search(name="Mietvertrag")["results"][0]
    assert "Datei nicht mehr da" in hit["limits"]


def test_search_only_in_active_context(tmp_path):
    center, settings, docs, vault, state = setup(tmp_path)
    source = add(settings, docs, context="work", vault=vault)
    center.scan(source["id"])
    assert center.search(query="Kaltmiete")["results"] == []
    state["context"] = "work"
    assert len(center.search(query="Kaltmiete")["results"]) == 1


def test_search_off_hides_source(tmp_path):
    center, settings, _docs, _vault, _state, source = scanned(tmp_path)
    patch, _ = kc.rights_patch(settings, source["id"], "search", False)
    settings["knowledge_center"] = patch["knowledge_center"]
    assert center.search(query="Kaltmiete")["results"] == []


# ── Widerruf ───────────────────────────────────────────────────────────────

def test_revoked_folder_purges_index_and_vectors(tmp_path):
    center, settings, _docs, vault, _state, source = scanned(tmp_path)
    vectors = vault / "rag_index" / "knowledge" / f"{kc.COLLECTION}.json"
    assert json.loads(vectors.read_text(encoding="utf-8"))["ids"]
    settings["file_access"]["folders"] = []                       # Freigabe in den Settings entzogen
    assert center.search(query="Kaltmiete")["results"] == []
    stored = json.loads((vault / "rag_index" / "knowledge" / "documents.json").read_text(encoding="utf-8"))
    assert stored["docs"] == {}
    fresh = KnowledgeCenter(settings, vault, embedder=FakeEmbedder())
    assert fresh._store().count() == 0
    info = center.info()
    assert "nicht freigegeben" in info["sources"][0]["problem"] and info["sources"][0]["documents"] == 0


def test_purge_on_remove(tmp_path):
    center, settings, _docs, vault, _state, source = scanned(tmp_path)
    assert center.purge(source["id"]) == 3
    assert center.search()["results"] == []


# ── Original öffnen ────────────────────────────────────────────────────────

def test_open_target_only_known_visible_file(tmp_path):
    center, settings, docs, *_ = scanned(tmp_path)
    doc_id = center.search(name="Mietvertrag")["results"][0]["id"]
    assert center.open_target(doc_id) == str(docs / "Mietvertrag.txt")
    for bad in ("../x", str(docs / "Mietvertrag.txt"), "0" * 16, None, 5):
        assert center.open_target(bad) is None
    settings["file_access"]["folders"] = []
    assert center.open_target(doc_id) is None


def test_scripts_are_never_opened_directly_only_revealed(tmp_path, monkeypatch):
    """Sicherheitsprüfung 2026-11-22: .py/.js/.vbs werden als Text eingelesen — öffnen hieße ausführen."""
    for name in ("a.py", "b.js", "c.vbs", "d.reg", "e.hta", "f.xlsm", "g.wsf", "h"):
        assert KnowledgeCenter.opens_directly(name) is False, name
    for name in ("a.txt", "b.PDF", "c.docx", "d.md", "e.png", "f.mp3"):
        assert KnowledgeCenter.opens_directly(name) is True, name
    calls = []
    monkeypatch.setattr("subprocess.Popen", lambda cmd, *a, **k: calls.append(cmd))
    assert KnowledgeCenter.reveal("C:\\Docs\\x.py") is True and calls == ['explorer.exe /select,"C:\\Docs\\x.py"']


# ── Chat und Übersicht ─────────────────────────────────────────────────────

def test_chat_lists_names_without_snippets_and_hides_confidential(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path)
    public = add(settings, docs / "Notizen", vault=vault)
    secret = add(settings, docs / "Mietvertrag.txt", data_class="vertraulich", vault=vault)
    center.scan(public["id"])
    center.scan(secret["id"])
    reply = center.handle_command({"action": "search", "query": "Werkstatt"})
    assert "werkstatt.md" in reply["chat"] and "Reifenwechsel" not in reply["chat"]
    assert "Memory-Panel" in reply["chat"] and "keine Schlussfolgerung" in reply["chat"]
    hidden = center.handle_command({"action": "search", "query": "Kaltmiete"})
    assert "Mietvertrag" not in hidden["chat"] and "1 weitere in vertraulichen Quellen" in hidden["chat"]
    assert "Kaltmiete ab" not in hidden["chat"] + hidden["speech"]
    sources = center.handle_command({"action": "sources"})
    assert "2 durchsuchbare Quellen" in sources["chat"]


def test_chat_without_sources_points_to_panel(tmp_path):
    center, *_ = setup(tmp_path)
    reply = center.handle_command({"action": "search", "query": "Mietvertrag"})
    assert "Memory-Panel" in reply["chat"]


def test_orchestrator_handler_and_fallback(tmp_path):
    center, settings, _docs, _vault, _state, _source = scanned(tmp_path)
    orch = Orchestrator.__new__(Orchestrator)
    orch.knowledge = None
    assert "nicht eingerichtet" in orch.handle_knowledge("Durchsuche meine Dokumente nach Miete")["chat"]
    orch.knowledge = center
    assert "Mietvertrag.txt" in orch.handle_knowledge("Durchsuche meine Dokumente nach Kaltmiete")["chat"]


def test_info_has_rights_and_counts_but_no_content(tmp_path):
    center, *_ = scanned(tmp_path)
    info = center.info()
    row = info["sources"][0]
    assert row["documents"] == 3 and row["problems"] == 1 and row["semantic"] == 2 and row["indexed_at"]
    assert [r["id"] for r in info["rights"] if r["settable"]] == ["read", "search"]
    assert "Kaltmiete" not in json.dumps(info)


def test_disabled_center_does_nothing(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path)
    settings["knowledge_center"]["enabled"] = False
    source = add(settings, docs, vault=vault)
    assert center.scan(source["id"])["ok"] is False
    assert center.search(query="x")["results"] == []
    assert KnowledgeCenter(settings, None).enabled is False


def test_data_overview_lists_index_and_grants(tmp_path):
    center, settings, docs, vault, _ = setup(tmp_path)
    add(settings, docs, vault=vault)
    items = data_overview.grants(folders=[], events=[], extensions=[], devices=[], agents=[], dev_mode=None,
                                 knowledge=kc.sources(settings))
    grant = next(i for i in items if i["kind"] == "knowledge")
    assert grant["detail"] == "lesen, suchen, Kontext personal" and grant["since"] and grant["note"] == ""
    stores = {s["label"]: s for s in data_overview.stores(vault=vault, project_root=tmp_path, code_index=None,
                                                         folders=1, secrets=0, plaintext=0)}
    assert stores["Suchindex der Wissenszentrale"]["kind"] == "derived"


# ── WebSocket ──────────────────────────────────────────────────────────────

def test_ws_add_rights_scan_search_open_remove(tmp_path, monkeypatch):
    core = make_core()
    monkeypatch.setattr("backend.main.update_settings", lambda patch: True)
    docs = tmp_path / "Dokumente"
    write(docs / "Mietvertrag.txt", "Der Vermieter erhöht die Kaltmiete.")
    core.settings["file_access"] = {"folders": [{"path": str(docs), "write": False}]}
    core.knowledge._embedder = FakeEmbedder()
    opened = []
    core.control_service.open_file = lambda path: opened.append(path) or True

    info = ask(core, {"type": "knowledge_get"})[-1]
    assert info["type"] == "knowledge_info" and info["sources"] == []
    added = ask(core, {"type": "knowledge_add", "path": str(docs), "data_class": "persönlich"})[-1]
    assert added["type"] == "knowledge_saved" and added["ok"] is True, added
    source_id = added["sources"][0]["id"]
    scanned_reply = ask(core, {"type": "knowledge_scan", "id": source_id})[-1]
    assert scanned_reply["type"] == "knowledge_scanned" and scanned_reply["ok"] is True
    found = ask(core, {"type": "knowledge_search", "query": "Kaltmiete"})[-1]
    assert found["type"] == "knowledge_results" and found["results"][0]["match"] == "Wortlaut"
    open_reply = ask(core, {"type": "knowledge_open", "id": found["results"][0]["id"]})[-1]
    assert open_reply == {"type": "knowledge_opened", "ok": True, "message": ""} and opened == [str(docs / "Mietvertrag.txt")]
    bad = ask(core, {"type": "knowledge_open", "path": "C:\\Windows\\notepad.exe"})[-1]
    assert bad["ok"] is False and len(opened) == 1
    revealed = []
    monkeypatch.setattr(core.knowledge, "open_target", lambda _id: str(docs / "skript.py"))
    monkeypatch.setattr(core.knowledge, "reveal", lambda path: revealed.append(path) or True)
    script = ask(core, {"type": "knowledge_open", "id": "0" * 16})[-1]
    assert script["ok"] is True and "Explorer" in script["message"] and len(opened) == 1 and revealed == [str(docs / "skript.py")]
    off = ask(core, {"type": "knowledge_rights", "id": source_id, "right": "read", "on": False})[-1]
    assert off["ok"] is True and off["sources"][0]["rights"]["search"] == ""
    assert ask(core, {"type": "knowledge_search", "query": "Kaltmiete"})[-1]["results"] == []
    removed = ask(core, {"type": "knowledge_remove", "id": source_id})[-1]
    assert removed["ok"] is True and removed["sources"] == []


def test_ws_add_refused_outside_release(tmp_path, monkeypatch):
    core = make_core()
    calls = []
    monkeypatch.setattr("backend.main.update_settings", lambda patch: calls.append(patch) or True)
    reply = ask(core, {"type": "knowledge_add", "path": str(tmp_path)})[-1]
    assert reply["ok"] is False and "nicht freigegeben" in reply["message"] and calls == []

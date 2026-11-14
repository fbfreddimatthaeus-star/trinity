"""Kontakte nach Zieldatei Anhang E.2 (2026-11-14): Notizen im Vault unter Kontakte/, Geräte nur als Verweis,
Zugriff immer "keiner", keine Namen im Protokoll, nie im Gesprächskontext."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.services import contacts_service, memory_recall
from backend.tests.test_main_panels import ask, make_core

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
PNG_URL = "data:image/png;base64," + base64.b64encode(PNG).decode("ascii")


@pytest.fixture()
def vault(tmp_path):
    path = tmp_path / "vault"
    path.mkdir()
    return path


def contacts_core(tmp_path, devices=(), **overrides):
    (tmp_path / "vault").mkdir(exist_ok=True)
    core = make_core(tmp_path, **overrides)
    core.connect = MagicMock()
    core.connect.list_devices.return_value = [{"device_id": d, "name": f"Gerät {d}"} for d in devices]
    return core


# ---- Dienst ---------------------------------------------------------------
def test_create_writes_frontmatter_note(vault):
    result = contacts_service.save_contact(vault, {"name": "Jörg Groß", "category": "Freunde", "context": "Kennt sich mit Rädern aus."})
    assert result == {"ok": True, "message": "Kontakt gespeichert.", "slug": "joerg-gross"}
    text = (vault / "Kontakte" / "joerg-gross.md").read_text(encoding="utf-8")
    assert text.startswith("---\ntyp: person\nname: Jörg Groß\nkategorie: Freunde\n")
    assert text.rstrip().endswith("Kennt sich mit Rädern aus.")
    [contact] = contacts_service.list_contacts(vault)
    assert contact["name"] == "Jörg Groß" and contact["category"] == "Freunde"
    assert contact["access"] == "keiner" and contact["trinity_identity"] is None and contact["image"] is None


def test_same_name_gets_its_own_note(vault):
    assert contacts_service.save_contact(vault, {"name": "Anna"})["slug"] == "anna"
    assert contacts_service.save_contact(vault, {"name": "Anna"})["slug"] == "anna-2"
    assert len(contacts_service.list_contacts(vault)) == 2


def test_update_keeps_foreign_frontmatter_keys(vault):
    contacts_service.save_contact(vault, {"name": "Anna"})
    note = vault / "Kontakte" / "anna.md"
    note.write_text(note.read_text(encoding="utf-8").replace("typ: person\n", "typ: person\ntags: [nachbarn]\n"), encoding="utf-8")
    result = contacts_service.save_contact(vault, {"slug": "anna", "name": "Anna B.", "category": "Kletterhalle", "context": "neu"})
    assert result["ok"] and result["slug"] == "anna"
    text = note.read_text(encoding="utf-8")
    assert "tags:" in text and "name: Anna B." in text and "kategorie: Kletterhalle" in text


def test_hand_written_note_without_frontmatter_is_listed(vault):
    (vault / "Kontakte").mkdir()
    (vault / "Kontakte" / "Max Muster.md").write_text("Kollege aus dem Labor.", encoding="utf-8")
    [contact] = contacts_service.list_contacts(vault)
    assert contact["slug"] == "Max Muster" and contact["name"] == "Max Muster" and contact["context"] == "Kollege aus dem Labor."
    assert contacts_service.save_contact(vault, {"slug": "Max Muster", "name": "Max Muster", "context": "x"})["ok"]


@pytest.mark.parametrize("slug", ["../identity", "..\\identity", "Sub/x", ".hidden", "a:b"])
def test_path_escape_is_rejected(vault, slug):
    (vault / "identity.md").write_text("ich", encoding="utf-8")
    assert contacts_service.save_contact(vault, {"slug": slug, "name": "x"})["ok"] is False
    assert contacts_service.delete_contact(vault, slug) is False
    assert (vault / "identity.md").read_text(encoding="utf-8") == "ich"


@pytest.mark.parametrize("data, message", [
    ({"name": "  "}, "Name fehlt."),
    ({"name": "x" * 81}, "Zu lang"),
    ({"name": "a", "context": "c" * 2001}, "Zu lang"),
    ({"name": "a\nb"}, "einzeilig"),
])
def test_invalid_input_is_rejected(vault, data, message):
    result = contacts_service.save_contact(vault, data)
    assert result["ok"] is False and message in result["message"]


def test_no_vault_means_no_contacts(tmp_path):
    assert contacts_service.list_contacts(None) == []
    assert contacts_service.list_contacts(tmp_path / "fehlt") == []
    assert contacts_service.save_contact(tmp_path / "fehlt", {"name": "a"})["message"] == "Kein Vault verbunden."


def test_image_roundtrip_and_removal(vault):
    slug = contacts_service.save_contact(vault, {"name": "Bea", "image": PNG_URL})["slug"]
    assert (vault / "Kontakte" / "Bilder" / "bea.png").read_bytes() == PNG
    assert contacts_service.list_contacts(vault)[0]["image"] == PNG_URL
    contacts_service.save_contact(vault, {"slug": slug, "name": "Bea"})  # ohne image: behalten
    assert contacts_service.list_contacts(vault)[0]["image"] == PNG_URL
    contacts_service.save_contact(vault, {"slug": slug, "name": "Bea", "image": ""})
    assert not (vault / "Kontakte" / "Bilder" / "bea.png").exists()
    assert contacts_service.list_contacts(vault)[0]["image"] is None


@pytest.mark.parametrize("image", [
    "data:image/png;base64," + base64.b64encode(b"<svg onload=x>").decode(),  # Inhalt passt nicht zum Typ
    "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode(),
    "data:image/png;base64,###",
    "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * contacts_service.MAX_IMAGE_BYTES).decode(),
    "https://example.org/bild.png",
], ids=["falscher-inhalt", "svg", "kaputt", "zu-gross", "url"])
def test_bad_images_are_rejected(vault, image):
    result = contacts_service.save_contact(vault, {"name": "Bea", "image": image})
    assert result["ok"] is False and "Bild ungültig" in result["message"]
    assert not (vault / "Kontakte" / "Bilder").exists() or not any((vault / "Kontakte" / "Bilder").iterdir())


def test_image_reference_outside_bilder_is_ignored(vault):
    (vault / "Kontakte").mkdir()
    (vault / "geheim.png").write_bytes(PNG)
    (vault / "Kontakte" / "x.md").write_text("---\nname: X\nbild: ../geheim.png\n---\n", encoding="utf-8")
    assert contacts_service.list_contacts(vault)[0]["image"] is None
    contacts_service.delete_contact(vault, "x")
    assert (vault / "geheim.png").exists()


def test_endpoints_are_references_filtered_to_known_devices(vault):
    data = {"name": "Kim", "endpoints": ["tablet1", "fremd", "tablet1", "../x"]}
    contacts_service.save_contact(vault, data, known_endpoints={"tablet1", "pc2"})
    assert contacts_service.list_contacts(vault)[0]["endpoints"] == ["tablet1"]
    contacts_service.save_contact(vault, {"name": "Lou", "endpoints": ["tablet1"]}, known_endpoints={"tablet1"})
    assert [c["endpoints"] for c in contacts_service.list_contacts(vault)] == [["tablet1"], ["tablet1"]]  # ein Gerät, mehrere Personen


def test_delete_removes_note_and_image(vault):
    slug = contacts_service.save_contact(vault, {"name": "Bea", "image": PNG_URL})["slug"]
    assert contacts_service.delete_contact(vault, slug) is True
    assert contacts_service.list_contacts(vault) == []
    assert not (vault / "Kontakte" / "Bilder" / "bea.png").exists()
    assert contacts_service.delete_contact(vault, slug) is False


def test_contacts_never_reach_conversation_context():
    assert all(contacts_service.CONTACTS_DIR not in str(source) for source in memory_recall.SOURCES)


# ---- WebSocket --------------------------------------------------------------
def test_ws_roundtrip_create_list_delete(tmp_path):
    core = contacts_core(tmp_path, devices=["tablet1"])
    replies = ask(core, {"type": "contact_save", "name": "Jörg", "category": "Familie", "endpoints": ["tablet1", "fremd"]})
    assert replies[0] == {"type": "contact_saved", "ok": True, "message": "Kontakt gespeichert.", "slug": "joerg"}
    listing = replies[1]
    assert listing["type"] == "contacts_list" and listing["enabled"] is True and listing["vault_ok"] is True
    assert listing["categories"] == ["Freunde", "Familie", "Arbeitskollegen"]
    assert listing["contacts"][0]["endpoints"] == ["tablet1"]

    replies = ask(core, {"type": "contact_delete", "slug": "joerg"})
    assert replies[0] == {"type": "contact_deleted", "ok": True, "slug": "joerg"}
    assert replies[1]["contacts"] == []


def test_ws_logs_actions_without_names(tmp_path, monkeypatch):
    events = []
    monkeypatch.setattr("backend.main.self_optimize.log_event", lambda kind, **fields: events.append((kind, fields)))
    core = contacts_core(tmp_path)
    ask(core, {"type": "contact_save", "name": "Geheimname", "context": "Privat"})
    ask(core, {"type": "contact_delete", "slug": "geheimname"})
    assert events == [("contact_save", {"ok": True, "new": True}), ("contact_delete", {"ok": True})]
    assert "Geheimname" not in json.dumps(events)


def test_ws_disabled_toggle(tmp_path):
    core = contacts_core(tmp_path, contacts={"enabled": False})
    listing = ask(core, {"type": "contacts_get"})[0]
    assert listing["enabled"] is False and listing["contacts"] == []
    saved = ask(core, {"type": "contact_save", "name": "Anna"})[0]
    assert saved["ok"] is False and "ausgeschaltet" in saved["message"]
    assert not (tmp_path / "vault" / "Kontakte").exists()


def test_ws_without_vault(tmp_path):
    core = make_core()
    core.connect = MagicMock()
    core.connect.list_devices.return_value = []
    core.memory.vault_path = None
    listing = ask(core, {"type": "contacts_get"})[0]
    assert listing["vault_ok"] is False and listing["contacts"] == []
    assert ask(core, {"type": "contact_save", "name": "a"})[0]["message"] == "Kein Vault verbunden."

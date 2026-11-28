"""Marketplace Schritt 4a: v1-Erweiterungen behalten byte-gleiche Fingerprints.

Die Freigabe in settings.json (`extensions.active[{id, fingerprint}]`) hängt am Fingerprint. Ändert der Umbau auf
Manifest v2 die Berechnung für v1, kippt jede bestehende Installation auf „verändert“. Die Hex-Werte unten sind mit
dem UNVERÄNDERTEN extensions.py (Stand f9fb50b) berechnet. Die Dateien werden als exakte Bytes geschrieben, damit
autocrlf sie nicht verändert.
"""
from __future__ import annotations

import pytest

from backend.services import extensions

FIXTURES = {
    "fp-theme": (
        b'{"id": "fp-theme", "name": "Test Thema", "version": "1.0.0", "origin": "self", "type": "theme",\n'
        b' "description": "Fixture", "permissions": ["ui.theme"], "data_access": [], "network": [], "depends": []}\n',
        "theme.json",
        b'{"vars": {"--accent": "#00d4ff", "--bg": "#050a0e"}}\n',
    ),
    "fp-behavior": (
        '{"id": "fp-behavior", "name": "Test Verhalten", "version": "1.0", "origin": "self", "type": "behavior",'
        ' "description": "Förmlich", "permissions": ["prompt.profile"], "data_access": [], "network": [],'
        ' "depends": []}'.encode("utf-8"),
        "profile.md",
        "Antworte etwas förmlicher und nenne Quellen, wenn du welche hast.\r\n".encode("utf-8"),
    ),
    "fp-layout": (
        b'{"id": "fp-layout", "name": "Test Layout", "version": "2", "origin": "self", "type": "layout",'
        b' "description": "Fixture", "permissions": ["ui.layout"], "data_access": [], "network": [], "depends": []}',
        "layout.json",
        b'{"right_column": true, "right_width": "breit", "density": "kompakt", "font": "geist",'
        b' "hide_sections": ["memory"]}',
    ),
    "fp-skill": (
        b'{"id": "fp-skill", "name": "Test Skill", "version": "1.2.3", "origin": "marketplace", "type": "skill",'
        b' "description": "Fixture", "permissions": ["intent.keywords"], "data_access": [], "network": [],'
        b' "depends": ["fp-theme"]}',
        "skill.json",
        b'{"keywords": ["kaffeepause"], "answer": "Zeit f\xc3\xbcr einen Kaffee."}',
    ),
}

EXPECTED = {
    "fp-theme": "1707d1368390c90cdbe94cefa8ffba7fcaf4da241bbf7cad83f4f7bbf16b7413",
    "fp-behavior": "e77ff0d235987d2842f7d8deb7e6b474e4bb26dc1c8e6f542e655b70e377a221",
    "fp-layout": "563b9dfe5e3c8536b6cea1a8df4616001599108841c6f4b1079e0b63a9240e98",
    "fp-skill": "57e4acc1c4daf29a93afda658049f7431fee1c5aeeaf6fe15556f98d976a8de1",
}


@pytest.mark.parametrize("ext_id", sorted(FIXTURES))
def test_v1_fingerprint_is_unchanged(tmp_path, ext_id):
    manifest, content_name, content = FIXTURES[ext_id]
    folder = tmp_path / ext_id
    folder.mkdir()
    (folder / "manifest.json").write_bytes(manifest)
    (folder / content_name).write_bytes(content)
    ext = extensions.load_extension(folder)
    assert ext.valid, ext.errors
    assert ext.fingerprint == EXPECTED[ext_id]

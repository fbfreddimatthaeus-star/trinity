"""Paket-Pipeline und Schlüssel (`tools/make_modules.py`, Marketplace-Plan v1.1 §8, §12, ADR 0008, Schritt 8).
Alle Schlüssel sind Wegwerf-Schlüssel in tmp; der echte Ordner `trinity-build/marketplace` wird nie berührt."""
from __future__ import annotations

import json

import pytest

from backend.services import catalog
from backend.services import extensions
from backend.services.extensions import ExtensionManager
from tools import make_modules
from tools.beta_scenarios import scan_files
from tools.beta_scenarios.marketplace_lab import katalog

NOW = catalog.utc_now().replace(microsecond=0)
META = {"license": "MIT", "homepage": "https://example.org/lab", "support": "https://example.org/lab/hilfe",
        "security_contact": "security@example.org"}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "root.json"
    made = make_modules.Repo.init(tmp_path / "repo", tmp_path / "keys", NOW, setup_root=root,
                                  publishers={"trinity": ["trinity.*"], "acme": ["acme.*"]})
    monkeypatch.setattr(catalog, "ROOT_PATH", root)
    return made


def folder(tmp_path, name: str = "modul", content: str = "Synthetischer Text.", **manifest):
    files = katalog.package("acme.blick", [("ansicht", "ui.view.contribute@1",
                                            {"slot": "home.hero", "title": "Blick", "content": content})],
                            [katalog.perm("ui.view", "Startansicht zeigen")], **{**META, **manifest})
    out = tmp_path / name
    out.mkdir()
    for rel, data in files.items():
        (out / rel).write_bytes(data)
    return out


def test_init_never_overwrites_and_no_private_key_lands_in_the_repo(repo, tmp_path):
    keys = {p.name: p.read_bytes() for p in (tmp_path / "keys").glob("*.pem")}
    assert set(keys) == {f"{r}.pem" for r in catalog.ROLES} | {"publisher-trinity.pem", "publisher-acme.pem"}
    with pytest.raises(make_modules.PipelineError, match="nichts überschrieben"):
        make_modules.Repo.init(tmp_path / "repo2", tmp_path / "keys", NOW)
    assert {p.name: p.read_bytes() for p in (tmp_path / "keys").glob("*.pem")} == keys
    assert (tmp_path / "root.json").read_bytes() == (repo.dir / "root" / "1.root.json").read_bytes()
    for path in repo.dir.rglob("*"):
        assert not path.is_file() or b"PRIVATE KEY" not in path.read_bytes(), path


def test_build_is_immutable_and_lands_in_internal(repo, tmp_path):
    entry = make_modules.build(folder(tmp_path), repo, NOW, bundled=[])
    assert (entry["id"], entry["version"], entry["channel"]) == ("acme.blick", "1.0.0", "internal")
    assert make_modules.build(folder(tmp_path, "gleich"), repo, NOW, bundled=[]) == entry
    with pytest.raises(make_modules.PipelineError, match="wird nie geändert"):
        make_modules.build(folder(tmp_path, "anders", content="Anderer Text."), repo, NOW, bundled=[])
    assert [p["id"] for p in repo.entries()] == ["acme.blick"]


def test_promote_one_step_and_never_a_revoked_version(repo, tmp_path):
    make_modules.build(folder(tmp_path), repo, NOW, bundled=[])
    with pytest.raises(make_modules.PipelineError, match="nur eine Stufe höher"):
        repo.promote("acme.blick", "1.0.0", "beta", NOW)
    repo.promote("acme.blick", "1.0.0", "preview", NOW)
    assert repo.entries()[0]["channel"] == "preview"
    repo.revoke("acme.blick", "1.0.0", "Lücke", NOW)
    with pytest.raises(make_modules.PipelineError, match="gesperrt"):
        repo.promote("acme.blick", "1.0.0", "beta", NOW)
    with pytest.raises(make_modules.PipelineError, match="nicht im Katalog"):
        repo.promote("acme.fehlt", "1.0.0", "preview", NOW)


@pytest.mark.parametrize("change, expected", [
    ({"license": None}, "keine erlaubte SPDX-ID"),
    ({"license": "GPL-9"}, "keine erlaubte SPDX-ID"),
    ({"kind": "functional"}, "Extension Host"),
    ({"publisher": "local"}, "publisher „local“"),
    ({"source": "bundled"}, "source „bundled“"),
    ({"requires": [{"id": "acme.fehlt", "range": "^1.0.0"}]}, "weder mitgeliefert noch im signierten Katalog"),
])
def test_check_rejects(tmp_path, repo, change, expected):
    with pytest.raises(make_modules.PipelineError, match=expected):
        make_modules.check(folder(tmp_path, **change), repo, bundled=[])


def test_check_finds_secrets(tmp_path, repo):
    token = "sk-" + "or-v1-" + "a" * 40
    with pytest.raises(make_modules.PipelineError, match="Secret-Scan"):
        make_modules.check(folder(tmp_path, content=f"Schlüssel {token}"), repo, bundled=[])


def test_scan_files_flags_a_private_pem_whatever_the_suffix(tmp_path):
    private = tmp_path / "key.bin"
    private.write_bytes(b"-----BEGIN " + b"PRIVATE KEY-----\nabc\n")
    public = tmp_path / "pub.bin"
    public.write_bytes(b"-----BEGIN PUBLIC KEY-----\nabc\n")
    assert "privater Schlüssel (PEM)" in scan_files.check(private)
    assert scan_files.check(public) == []


def test_cli_prints_only_key_ids_and_refuses_a_second_init(tmp_path, capsys):
    assert make_modules.main(["--init-keys", "--keys", str(tmp_path)]) == 0
    out = capsys.readouterr()
    assert out.out.startswith("Schlüssel angelegt (nur IDs): ") and "PRIVATE" not in out.out + out.err
    assert (tmp_path / "root.json").read_bytes() == (tmp_path / "repo" / "root" / "1.root.json").read_bytes()
    assert make_modules.main(["--refresh", "--keys", str(tmp_path)]) == 0
    assert make_modules.main(["--init-keys", "--keys", str(tmp_path)]) == 1
    assert "Abgebrochen: Schlüssel oder Katalog gibt es schon" in capsys.readouterr().err
    assert make_modules.main(["--promote", "acme.blick", "--keys", str(tmp_path)]) == 1


def test_built_package_installs_through_the_manager(repo, tmp_path, monkeypatch):
    lab = tmp_path / "extensions"
    lab.mkdir()
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", lab)
    make_modules.build(folder(tmp_path), repo, NOW, bundled=[])
    mgr = ExtensionManager({"extensions": {"enabled": True, "active": []},
                            "marketplace": {"channel": "internal", "sources": [str(repo.dir)]}})
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    offer = mgr.catalog_check("acme.blick-1.0.0.zip", NOW)
    assert isinstance(offer, tuple), offer
    assert mgr.install_package(offer[1]["token"], offer[1]["fingerprint"])[0] is True
    item = next(i for i in mgr.info()["items"] if i["id"] == "acme.blick")
    assert item["source"] == "catalog" and item["status"] != "active"      # Rechte sind eine eigene Zustimmung
    assert json.loads((lab / "acme.blick" / "manifest.json").read_text(encoding="utf-8"))["license"] == "MIT"

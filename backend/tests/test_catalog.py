"""Katalog-Client und signiertes Repository (Marketplace-Plan v1.1 §8, §11.4, ADR 0008, Schritt 8): echte
Ed25519-Metadaten aus `tools/make_modules.py`, Wegwerf-Schlüssel in tmp, lokale Ordner als Quellen. conftest leitet
Settings, Module, Moduldaten und Audit um; kein Netz, kein Modell."""
from __future__ import annotations

import json
import shutil
from datetime import timedelta

import pytest

from backend.services import catalog
from backend.services import extensions
from backend.services import policy_engine
from backend.services.extensions import ExtensionManager
from tools import make_modules
from tools.beta_scenarios.marketplace_lab import katalog

NOW = catalog.utc_now().replace(microsecond=0)
META = {"license": "MIT", "homepage": "https://example.org/lab", "support": "https://example.org/lab/hilfe",
        "security_contact": "security@example.org"}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    folder = tmp_path / "extensions"
    folder.mkdir()
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", folder)
    return folder


@pytest.fixture
def repo(tmp_path, monkeypatch):
    root = tmp_path / "root.json"
    made = make_modules.Repo.init(tmp_path / "repo", tmp_path / "keys", NOW, setup_root=root,
                                  publishers={"trinity": ["trinity.*"], "acme": ["acme.*"]})
    monkeypatch.setattr(catalog, "ROOT_PATH", root)
    return made


def files(mod_id: str = "acme.blick", version: str = "1.0.0", title: str = "Blick") -> dict[str, bytes]:
    return katalog.package(mod_id, [("ansicht", "ui.view.contribute@1",
                                     {"slot": "home.hero", "title": title, "content": "Synthetischer Text."})],
                           [katalog.perm("ui.view", "Startansicht zeigen")], version=version, **META)


def publish(repo, f: dict[str, bytes], now=NOW) -> dict:
    return repo.add_package(katalog.zip_bytes(f), json.loads(f["manifest.json"]), now)


def name_of(mod_id: str, version: str = "1.0.0") -> str:
    return f"{mod_id}-{version}.zip"


def manager(sources, channel: str = "internal") -> ExtensionManager:
    return ExtensionManager({"extensions": {"enabled": True, "active": []},
                             "marketplace": {"channel": channel, "sources": [str(s) for s in sources]}})


def install(mgr: ExtensionManager, name: str, now=NOW) -> dict:
    offer = mgr.catalog_check(name, now)
    assert isinstance(offer, tuple), offer
    ok, message = mgr.install_package(offer[1]["token"], offer[1]["fingerprint"])
    assert ok, message
    return offer[1]


def activate(mgr: ExtensionManager, mod_id: str) -> tuple[bool, str]:
    fingerprint = next(e for e in mgr.scan() if e.id == mod_id).fingerprint
    return mgr.activate(mod_id, fingerprint)


def item(mgr: ExtensionManager, mod_id: str = "acme.blick") -> dict:
    return next(i for i in mgr.info()["items"] if i["id"] == mod_id)


def client(tmp_path, sources) -> catalog.Catalog:
    return catalog.Catalog(tmp_path / "state", sources, root_path=tmp_path / "root.json")


def installed_active(lab, repo) -> ExtensionManager:
    publish(repo, files())
    mgr = manager([repo.dir])
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    install(mgr, name_of("acme.blick"))
    assert activate(mgr, "acme.blick")[0] is True
    return mgr


# ------------------------------------------------------------------ Grundlagen

def test_channels_are_the_same_in_client_and_manager():
    assert catalog.CHANNELS == extensions.CHANNELS


def test_signed_catalog_installs_with_source_catalog(lab, repo):
    mgr = installed_active(lab, repo)
    entry = item(mgr)
    assert (entry["status"], entry["source"], entry["version"]) == ("active", "catalog", "1.0.0")


def test_channel_promotion_is_one_step_and_the_stable_channel_sees_only_stable(lab, repo):
    publish(repo, files())
    stable = manager([repo.dir], channel="stable")
    assert stable.catalog_refresh(NOW)["status"] == "ok"
    assert stable.catalog_entries() == []
    assert stable.catalog_check(name_of("acme.blick"), NOW).startswith("Dieses Paket steht nicht im geprüften Katalog")
    with pytest.raises(make_modules.PipelineError, match="nur eine Stufe höher"):
        repo.promote("acme.blick", "1.0.0", "stable", NOW)
    for channel in ("preview", "beta", "stable"):
        repo.promote("acme.blick", "1.0.0", channel, NOW)
    assert stable.catalog_refresh(NOW)["status"] == "ok"
    assert [e["name"] for e in stable.catalog_entries()] == [name_of("acme.blick")]


def test_delegation_cannot_publish_into_a_foreign_namespace(repo, tmp_path):
    """Publisher-Imitation (§11.4, §8): acme trägt ein trinity-Paket ein — es landet nur als Hinweis."""
    blob = katalog.zip_bytes(files("trinity.blick"))
    repo._update_delegation("acme", NOW, lambda pkgs: pkgs.append(
        {"id": "trinity.blick", "version": "1.0.0", "length": len(blob), "sha256": catalog.sha256(blob),
         "channel": "internal", "publisher": "acme"}))
    repo.publish(NOW)
    c = client(tmp_path, [repo.dir])
    result = c.refresh(NOW)
    assert result["status"] == "ok" and result["packages"] == 0
    assert any("Publisher passt nicht zur Delegation „acme“" in n for n in result["notices"])
    assert c.entries("internal") == []
    with pytest.raises(make_modules.PipelineError, match="Publisher passt nicht"):
        repo.add_package(blob, {"id": "trinity.blick", "version": "1.0.0", "publisher": "acme"}, NOW)


def test_package_entry_rules():
    delegation = {"name": "acme", "publisher": "acme", "namespaces": ["acme.*"], "channels": ["internal"]}
    good = {"id": "acme.blick", "version": "1.0.0", "length": 10, "sha256": "a" * 64, "channel": "internal",
            "publisher": "acme"}
    assert catalog._package(good, delegation)["name"] == "acme.blick-1.0.0.zip"
    assert "Felder" in catalog._package({**good, "extra": 1}, delegation)
    assert "Publisher passt nicht" in catalog._package({**good, "id": "trinity.blick"}, delegation)
    assert "Kanal beta" in catalog._package({**good, "channel": "beta"}, delegation)
    assert "Prüfsumme" in catalog._package({**good, "sha256": "x"}, delegation)
    assert "Länge" in catalog._package({**good, "length": 0}, delegation)


# ------------------------------------------------------------------ §11.4

def test_veraltete_oder_fremde_metadaten_werden_abgelehnt(lab, repo, tmp_path):
    fremd = make_modules.Repo.init(tmp_path / "fremd", tmp_path / "fremdkeys", NOW,
                                   publishers={"acme": ["acme.*"]})
    publish(fremd, files())
    mgr = manager([fremd.dir])
    result = mgr.catalog_refresh(NOW)
    assert (result["status"], result["code"]) == ("blocked", "meta.signature")
    assert mgr.catalog_entries() == []
    # veraltet: der geprüfte Stand läuft ab, ohne neue Prüfung wird nichts geladen
    publish(repo, files())
    mgr = manager([repo.dir])
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    later = NOW + timedelta(days=8)
    assert mgr.catalog_check(name_of("acme.blick"), later).startswith("Der Katalog ist veraltet")
    result = mgr.catalog_refresh(later)
    assert (result["status"], result["code"]) == ("blocked", "meta.expired")
    assert mgr.catalog_check(name_of("acme.blick"), NOW).startswith("Der Katalog ist gesperrt")


def test_download_unterbrochen_quelle_weg_geht_weiter(repo, tmp_path):
    publish(repo, files())
    name = name_of("acme.blick")
    real = (repo.dir / "packages" / name).read_bytes()
    half = len(real) // 2
    halb = tmp_path / "halb"
    shutil.copytree(repo.dir, halb)
    (halb / "packages" / name).write_bytes(real[:half])
    c = client(tmp_path, [halb])
    assert c.refresh(NOW)["status"] == "ok"
    entry = c.entries("internal")[0]
    with pytest.raises(catalog.CatalogError) as err:
        c.fetch(entry, NOW)
    part = tmp_path / "state" / catalog.DOWNLOADS / (name + ".part")
    assert err.value.code == "download.aborted" and part.stat().st_size == half
    # Spiegel B hat vorne Nullen: nur wer an derselben Stelle weitermacht, kommt auf die richtige Prüfsumme
    b = tmp_path / "b"
    shutil.copytree(repo.dir, b)
    (b / "packages" / name).write_bytes(b"\0" * half + real[half:])
    path = client(tmp_path, [halb, b]).fetch(entry, NOW)
    assert path.read_bytes() == real and not part.exists()
    # ein falscher Teil wird verworfen, nicht installiert
    path.unlink()
    part.write_bytes(b"\0" * 10)
    with pytest.raises(catalog.CatalogError) as err:
        client(tmp_path, [repo.dir]).fetch(entry, NOW)
    assert err.value.code == "package.hash" and not part.exists()
    # eine fehlende Quelle wird übersprungen
    assert client(tmp_path, [tmp_path / "weg", repo.dir]).fetch(entry, NOW).read_bytes() == real
    # eine Quelle mit überlangem Paket liefert nicht das signierte Paket
    (tmp_path / "state" / catalog.DOWNLOADS / name).unlink()
    lang = tmp_path / "lang"
    shutil.copytree(repo.dir, lang)
    (lang / "packages" / name).write_bytes(real + b"x")
    with pytest.raises(catalog.CatalogError) as err:
        client(tmp_path, [lang]).fetch(entry, NOW)
    assert err.value.code == "download.aborted" and not part.exists()
    assert client(tmp_path, [lang, repo.dir]).fetch(entry, NOW).read_bytes() == real


def test_abgelaufene_metadaten_rollback_und_freeze(lab, repo, tmp_path):
    mgr = installed_active(lab, repo)
    alt = tmp_path / "alt"
    shutil.copytree(repo.dir, alt)
    publish(repo, files("acme.zwei", title="Zwei"))
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    # Rollback: ein Spiegel mit dem älteren Stand
    old = manager([alt])
    result = old.catalog_refresh(NOW)
    assert (result["status"], result["code"]) == ("blocked", "meta.rollback")
    assert old.catalog_check(name_of("acme.zwei"), NOW).startswith("Der Katalog ist gesperrt")
    assert item(mgr)["status"] == "active"
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    assert "blocked" not in mgr.catalog().state()
    # Freeze: gleiche timestamp-Version, anderer Inhalt
    frozen = tmp_path / "frozen"
    shutil.copytree(repo.dir, frozen)
    ts = json.loads((frozen / "timestamp.json").read_text(encoding="utf-8"))["signed"]
    ts["expires"] = catalog.iso(NOW + timedelta(days=6))
    make_modules.Repo(frozen, repo.keys_dir).put("timestamp.json", ts, [repo.key("timestamp")])
    result = manager([frozen]).catalog_refresh(NOW)
    assert (result["status"], result["code"]) == ("blocked", "meta.freeze")
    # abgelaufen: der timestamp gilt 7 Tage, installierte Module laufen weiter
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    result = mgr.catalog_refresh(NOW + timedelta(days=8))
    assert (result["status"], result["code"]) == ("blocked", "meta.expired")
    assert "installierte Module laufen weiter" in result["text"]
    assert item(mgr)["status"] == "active"


def test_rotation_und_widerruf_eines_schluessels(repo, tmp_path):
    publish(repo, files())
    c = client(tmp_path, [repo.dir])
    assert c.refresh(NOW)["status"] == "ok"
    for role in ("timestamp", "root", "publisher-acme", "targets", "snapshot"):
        repo.rotate(role, NOW)
        result = c.refresh(NOW)
        assert (result["status"], result["packages"]) == ("ok", 1), (role, result)
    assert c.state()["root"]["signed"]["version"] == 5          # init + timestamp, root, targets, snapshot
    retired = sorted((repo.keys_dir / "retired").glob("*.pem"))
    assert len(retired) == 5
    # der zurückgezogene timestamp-Schlüssel gilt nicht mehr
    mirror = tmp_path / "mirror"
    shutil.copytree(repo.dir, mirror)
    ts = json.loads((mirror / "timestamp.json").read_text(encoding="utf-8"))["signed"]
    ts["version"] += 1
    old_ts = make_modules.load_key(next(p for p in retired if p.name.startswith("timestamp-")))
    make_modules.Repo(mirror, repo.keys_dir).put("timestamp.json", ts, [old_ts])
    result = client(tmp_path, [mirror]).refresh(NOW)
    assert (result["status"], result["code"]) == ("blocked", "meta.signature")
    # der zurückgezogene Publisher-Schlüssel auch nicht
    mirror2, keys2 = tmp_path / "mirror2", tmp_path / "keys2"
    shutil.copytree(repo.dir, mirror2)
    shutil.copytree(repo.keys_dir, keys2)
    shutil.copy(next(p for p in retired if p.name.startswith("publisher-acme-")), keys2 / "publisher-acme.pem")
    forged = make_modules.Repo(mirror2, keys2)
    forged._update_delegation("acme", NOW, lambda pkgs: None)
    forged.publish(NOW)
    result = client(tmp_path, [mirror2]).refresh(NOW)
    assert (result["status"], result["code"]) == ("blocked", "meta.signature")
    assert client(tmp_path, [repo.dir]).refresh(NOW)["status"] == "ok"


def test_gesperrte_version_wird_angehalten_und_bleibt_aus(lab, repo):
    mgr = installed_active(lab, repo)
    data = extensions.MODULE_DATA_DIR / "acme.blick" / "notiz.txt"
    data.parent.mkdir(parents=True)
    data.write_text("bleibt", encoding="utf-8")
    repo.revoke("acme.blick", "1.0.0", "Lücke", NOW)
    result = mgr.catalog_refresh(NOW)
    assert result["status"] == "ok" and result["stopped"] == ["Lab acme.blick"]
    assert "Gesperrt und angehalten: Lab acme.blick" in result["text"]
    assert item(mgr)["status"] != "active" and data.read_text(encoding="utf-8") == "bleibt"
    ok, message = activate(mgr, "acme.blick")
    assert not ok and "gesperrt" in message and "Lücke" in message
    assert "module.revoked" in [e["action"] for e in policy_engine.read_audit(20)]
    assert mgr.catalog_entries() == []
    repo.unrevoke("acme.blick@1.0.0", NOW)
    assert "stopped" not in mgr.catalog_refresh(NOW)
    assert activate(mgr, "acme.blick")[0] is True
    # ein gesperrter Publisher hält alle seine Module an
    repo.revoke_publisher("acme", "Schlüssel verloren", NOW)
    assert mgr.catalog_refresh(NOW)["stopped"] == ["Lab acme.blick"]
    assert not activate(mgr, "acme.blick")[0]


def test_katalog_nicht_erreichbar_installierte_laufen_weiter(lab, repo, tmp_path):
    mgr = installed_active(lab, repo)
    state = (lab / ".catalog" / catalog.STATE_NAME).read_bytes()
    result = manager([tmp_path / "nirgends"]).catalog_refresh(NOW)
    assert result["status"] == "offline" and "Installierte Module laufen weiter" in result["text"]
    assert (lab / ".catalog" / catalog.STATE_NAME).read_bytes() == state
    assert item(mgr)["status"] == "active"
    assert manager([]).catalog_refresh(NOW)["status"] == "none"


def test_rueckkehr_zur_letzten_guten_version(lab, repo):
    mgr = installed_active(lab, repo)
    publish(repo, files(version="1.1.0", title="Blick neu"))
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    offer = install(mgr, name_of("acme.blick", "1.1.0"))
    entry = item(mgr)
    assert (entry["version"], entry["status"], entry["update"]["version"]) == ("1.0.0", "active", "1.1.0")
    ok, message = mgr.activate("acme.blick", offer["fingerprint"])
    assert ok, message
    assert (item(mgr)["version"], item(mgr)["status"]) == ("1.1.0", "active")
    # ein Downgrade über den Katalog ist gesperrt, nur „Vorversion wiederherstellen“
    assert "älter als die installierte 1.1.0" in mgr.catalog_check(name_of("acme.blick"), NOW)
    text, extra = mgr.rollback_offer("acme.blick")
    assert "auf Version 1.0.0 zurücksetzen" in text
    ok, message = mgr.rollback("acme.blick", extra["previous"], extra["fingerprint"])
    assert ok, message
    entry = item(mgr)
    assert (entry["version"], entry["status"], entry["source"]) == ("1.0.0", "active", "catalog")


def test_gesperrte_vorversion_wird_nicht_zurueckgeholt(lab, repo):
    mgr = installed_active(lab, repo)
    publish(repo, files(version="1.1.0", title="Blick neu"))
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    offer = install(mgr, name_of("acme.blick", "1.1.0"))
    assert mgr.activate("acme.blick", offer["fingerprint"])[0] is True
    _, extra = mgr.rollback_offer("acme.blick")
    repo.revoke("acme.blick", "1.0.0", "Lücke", NOW)
    assert mgr.catalog_refresh(NOW)["status"] == "ok"
    assert "gesperrt" in mgr.rollback_offer("acme.blick")
    ok, message = mgr.rollback("acme.blick", extra["previous"], extra["fingerprint"])
    assert not ok and "Lücke" in message
    assert (item(mgr)["version"], item(mgr)["status"]) == ("1.1.0", "active")


@pytest.mark.parametrize("kaputt", ["keyid", "surrogat", "tief"])
def test_kaputte_metadaten_sperren_und_der_naechste_spiegel_zaehlt(lab, repo, tmp_path, kaputt):
    publish(repo, files())
    mirror = tmp_path / "spiegel"
    shutil.copytree(repo.dir, mirror)
    ts = mirror / "timestamp.json"
    if kaputt == "keyid":
        env = json.loads(ts.read_bytes())
        env["signatures"][0]["keyid"] = ["nicht", "hashbar"]
        ts.write_text(json.dumps(env), encoding="utf-8")
    elif kaputt == "surrogat":
        ts.write_bytes(b'{"signed": {"_type": "timestamp", "x": "\\ud800"}, "signatures": []}')
    else:
        ts.write_bytes(b"[" * 100_000)
    result = manager([mirror]).catalog_refresh(NOW)
    assert result["status"] == "blocked"
    assert result["code"] == ("meta.signature" if kaputt == "keyid" else "meta.format")
    assert manager([mirror, repo.dir]).catalog_refresh(NOW)["status"] == "ok"

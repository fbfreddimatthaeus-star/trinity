"""Geschützter Schlüsselspeicher (Zieldatei 4.4, Kriterium 3; Nutzer-Entscheidung 2026-11-07). Alle Tests nutzen die
Attrappe aus conftest — außer dem einen Rundlauf gegen die echte Windows-Anmeldeinformationsverwaltung mit einem
eigenen Test-Eintrag, der danach gelöscht wird."""
from __future__ import annotations

import json
import sys
import uuid

import pytest

from backend import run_supervised
from backend.services import config, keystore
from backend.tests.conftest import FakeCredentials

SETTINGS = {
    "anthropic": {"api_key": ""},
    "telegram": {"bot_token": "123456:AAgeheim", "chat_id": "42"},
    "trinity_connect_master_token": "connect-geheim",
    "api_providers": {"groq": {"api_key": "gsk_geheim", "enabled": True}, "openai": {"api_key": "", "enabled": False}},
    "ui": {"show_model_label": True},
}


def test_extract_moves_every_secret_out_and_resolve_brings_it_back(_fake_credentials):
    data, stored = keystore.extract(SETTINGS, persist=True)
    assert stored == 3
    assert data["telegram"]["bot_token"] == keystore.REF and data["telegram"]["chat_id"] == "42"
    assert data["trinity_connect_master_token"] == keystore.REF
    assert data["api_providers"]["groq"]["api_key"] == keystore.REF
    assert data["api_providers"]["openai"]["api_key"] == ""                     # leerer Slot bleibt leer
    assert "geheim" not in json.dumps(data)
    assert _fake_credentials.data["Trinity/api_providers.groq.api_key"] == "gsk_geheim"
    assert keystore.resolve(data) == SETTINGS                                  # in place und vollständig
    assert SETTINGS["telegram"]["bot_token"] == "123456:AAgeheim"              # Original unberührt


def test_tests_and_sandboxes_never_write_the_store(_fake_credentials):
    data, stored = keystore.extract(SETTINGS, persist=False)
    assert stored == 0 and data == SETTINGS and _fake_credentials.data == {}


def test_a_secret_is_only_replaced_after_it_was_read_back(monkeypatch):
    class Lossy(FakeCredentials):
        def get(self, target):
            return None                                     # schreiben „klappt“, zurücklesen nicht
    monkeypatch.setattr(keystore, "_backend", Lossy())
    data, stored = keystore.extract(SETTINGS, persist=True)
    assert stored == 0 and data["api_providers"]["groq"]["api_key"] == "gsk_geheim"   # nichts verloren


def test_missing_entry_leaves_an_empty_slot_and_emptied_slot_deletes_the_entry(_fake_credentials):
    data = keystore.resolve({"api_providers": {"groq": {"api_key": keystore.REF}}})
    assert data["api_providers"]["groq"]["api_key"] == ""
    # 2026-11-29: fehlt der Eintrag (anderer Windows-Nutzer), bleibt beim Speichern der Verweis — nie ""
    assert keystore.extract(data, persist=True)[0]["api_providers"]["groq"]["api_key"] == keystore.REF
    _fake_credentials.data["Trinity/api_providers.groq.api_key"] = "alt"
    data = keystore.resolve({"api_providers": {"groq": {"api_key": keystore.REF}}})
    data["api_providers"]["groq"]["api_key"] = ""                              # Nutzer leert den Slot
    assert keystore.extract(data, persist=True)[0]["api_providers"]["groq"]["api_key"] == ""
    assert "Trinity/api_providers.groq.api_key" not in _fake_credentials.data


def test_saving_as_another_windows_user_keeps_the_owners_references(real_file, _fake_credentials):
    real_file.write_text(json.dumps({"telegram": {"bot_token": keystore.REF, "chat_id": "42"}}), encoding="utf-8")
    assert config.update_settings({"ui": {"show_model_label": False}})     # Tresor ohne den Eintrag
    stored = json.loads(real_file.read_text(encoding="utf-8"))
    assert stored["telegram"]["bot_token"] == keystore.REF and stored["ui"]["show_model_label"] is False
    _fake_credentials.data["Trinity/telegram.bot_token"] = "123456:AAgeheim"  # zurück beim Besitzer
    assert config.load_settings()["telegram"]["bot_token"] == "123456:AAgeheim"


def test_placeholders_stay_in_the_file():
    data, stored = keystore.extract({"anthropic": {"api_key": "sk-ant-DEIN-KEY"}}, persist=True)
    assert stored == 0 and data["anthropic"]["api_key"] == "sk-ant-DEIN-KEY"


def test_store_accepts_only_known_secret_paths(_fake_credentials):
    assert keystore.store("api_providers.gemini.api_key", " AIza-geheim \n")
    assert _fake_credentials.data["Trinity/api_providers.gemini.api_key"] == "AIza-geheim"
    assert not keystore.store("memory.vault_path", "x") and not keystore.store("api_providers.x.y.api_key", "x")
    assert keystore.store("api_providers.gemini.api_key", "")                  # leeren = löschen
    assert "Trinity/api_providers.gemini.api_key" not in _fake_credentials.data


@pytest.fixture
def real_file(tmp_path, monkeypatch):
    """config schreibt „die echte“ Datei — hier eine Wegwerf-Datei, der Speicher ist die Attrappe."""
    path = tmp_path / "settings.json"
    monkeypatch.setattr(config, "SETTINGS_PATH", path)
    monkeypatch.setattr(config, "_is_real_settings_file", lambda: True)
    return path


def test_config_save_and_load_round_trip_without_plaintext(real_file):
    assert config.save_settings(SETTINGS)
    assert "geheim" not in real_file.read_text(encoding="utf-8")
    assert config.load_settings() == SETTINGS
    assert config.update_settings({"ui": {"show_model_label": False}})
    assert "geheim" not in real_file.read_text(encoding="utf-8")
    assert config.load_settings()["api_providers"]["groq"]["api_key"] == "gsk_geheim"


def test_migration_moves_plaintext_once_and_reports_it(real_file):
    real_file.write_text(json.dumps(SETTINGS), encoding="utf-8")
    assert config.migrate_secrets() == 3
    assert "geheim" not in real_file.read_text(encoding="utf-8")
    assert config.migrate_secrets() == 0                                      # wiederholbar, nichts mehr zu tun
    assert config.load_settings()["telegram"]["bot_token"] == "123456:AAgeheim"


def test_migration_never_touches_a_sandbox_file(tmp_path, monkeypatch, _fake_credentials):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps(SETTINGS), encoding="utf-8")
    monkeypatch.setattr(config, "SETTINGS_PATH", path)
    assert config.migrate_secrets() == 0 and _fake_credentials.data == {}
    assert "gsk_geheim" in path.read_text(encoding="utf-8")


def test_supervisor_reads_the_telegram_token_from_the_store(tmp_path, monkeypatch, _fake_credentials):
    _fake_credentials.data["Trinity/telegram.bot_token"] = "123456:AAgeheim"
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"telegram": {"bot_token": keystore.REF}}), encoding="utf-8")
    monkeypatch.setattr(run_supervised, "SETTINGS_PATH", path)
    assert run_supervised._read_settings()["telegram"]["bot_token"] == "123456:AAgeheim"


@pytest.mark.skipif(sys.platform != "win32", reason="nur unter Windows")
def test_real_windows_credentials_round_trip_with_a_throwaway_entry():
    real = keystore._WindowsCredentials()
    name = f"Trinity-test/{uuid.uuid4().hex}"
    try:
        assert real.set(name, "wert-äöü") and real.get(name) == "wert-äöü"
    finally:
        assert real.delete(name)
    assert real.get(name) is None and real.delete(name)                     # zweimal löschen ist kein Fehler


def test_purge_removes_every_trinity_entry_and_nothing_else(_fake_credentials):
    keystore.extract(SETTINGS, persist=True)
    _fake_credentials.data["Fremd/eintrag"] = "bleibt"
    assert keystore.purge({"api_providers": {"eigener": {}}}) == 3
    assert _fake_credentials.data == {"Fremd/eintrag": "bleibt"}
    assert keystore.purge() == 0                                              # zweimal ist kein Fehler

def test_connect_example_reads_the_protected_master_token(_fake_credentials, tmp_path, monkeypatch):
    """2026-11-09: In settings.json steht seit der Migration nur "@keystore" — das Beispiel schickte diesen Text als
    Master-Token, und das Koppeln scheiterte."""
    import connect_example

    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.json").write_text(json.dumps({"trinity_connect_master_token": "@keystore"}),
                                                       encoding="utf-8")
    monkeypatch.setattr(connect_example, "PROJECT_ROOT", tmp_path)
    monkeypatch.delenv("TRINITY_MASTER_TOKEN", raising=False)
    _fake_credentials.data[keystore.target("trinity_connect_master_token")] = "echter-token-123"
    assert connect_example.find_master_token(None) == "echter-token-123"


# ----------------------------------------------------------------------
# Befund 2026-11-11: eine zweite Installation löschte die Schlüssel der ersten (gemeinsames „Trinity/<Pfad>“)
# ----------------------------------------------------------------------
def _installation(monkeypatch, tmp_path, inner, name):
    monkeypatch.setattr(keystore, "INSTANCE_FILE", tmp_path / name / "instance_id")
    store = keystore._PerInstallation(inner)
    store.instance()
    monkeypatch.setattr(keystore, "_backend", store)
    return store


def test_a_second_installation_never_deletes_or_overwrites_the_first_ones_keys(monkeypatch, tmp_path):
    inner = FakeCredentials()
    legacy = {"Trinity/api_providers.groq.api_key": "gsk_echt", "Trinity/api_providers.gemini.api_key": "AIza_echt",
              "Trinity/telegram.bot_token": "123:echt"}
    inner.data.update(legacy)
    main = _installation(monkeypatch, tmp_path, inner, "haupt")
    resolved = keystore.resolve({"telegram": {"bot_token": keystore.REF},
                                 "api_providers": {"groq": {"api_key": keystore.REF}, "gemini": {"api_key": keystore.REF}}})
    assert resolved["api_providers"]["groq"]["api_key"] == "gsk_echt"            # alte Einträge gelesen …
    assert len(inner.data) == 3                                                 # … ohne zu schreiben (Sandkästen!)
    keystore.extract(resolved, persist=True)                                    # erst das echte Speichern übernimmt
    assert inner.data[main.own("Trinity/api_providers.groq.api_key")] == "gsk_echt"

    # die Probe-Installation vom 09.11.: frische Einstellungen mit leeren Slots, dann speichern
    clone = _installation(monkeypatch, tmp_path, inner, "klon")
    assert clone.instance() != main.instance()
    keystore.extract({"telegram": {"bot_token": ""}, "trinity_connect_master_token": "neues-token",
                      "api_providers": {"groq": {"api_key": ""}, "gemini": {"api_key": ""}}}, persist=True)
    for target, value in legacy.items():
        assert inner.data[target] == value                                     # nichts gelöscht
        assert inner.data[main.own(target)] == value
    assert "Trinity/trinity_connect_master_token" not in inner.data             # nicht in den gemeinsamen Namen
    assert inner.data[clone.own("Trinity/trinity_connect_master_token")] == "neues-token"


def test_wallet_words_of_another_installation_are_never_overwritten(monkeypatch, tmp_path):
    inner = FakeCredentials()
    _installation(monkeypatch, tmp_path, inner, "haupt")
    assert keystore.secret_set("wallet.seed", "eins zwei drei")
    first = dict(inner.data)
    _installation(monkeypatch, tmp_path, inner, "zweite")
    assert keystore.secret_set("wallet.seed", "andere woerter")
    assert all(inner.data[k] == v for k, v in first.items())                   # das erste Wallet bleibt


def test_purge_only_removes_this_installation_and_its_own_old_entries(monkeypatch, tmp_path):
    inner = FakeCredentials()
    inner.data.update({"Trinity/api_providers.groq.api_key": "gsk_echt", "Trinity/telegram.bot_token": "fremd"})
    main = _installation(monkeypatch, tmp_path, inner, "haupt")
    keystore.extract(keystore.resolve({"api_providers": {"groq": {"api_key": keystore.REF}}}), persist=True)
    keystore.store("telegram.bot_token", "eigener-bot")
    assert keystore.purge() == 2
    assert inner.data == {"Trinity/telegram.bot_token": "fremd"}                # fremder alter Eintrag bleibt
    assert not any(k.startswith(f"Trinity/{main.instance()}/") for k in inner.data)


def test_instance_id_is_created_once_kept_and_repaired(monkeypatch, tmp_path):
    path = tmp_path / "config" / "instance_id"
    monkeypatch.setattr(keystore, "INSTANCE_FILE", path)
    first = keystore._PerInstallation(FakeCredentials()).instance()
    assert len(first) == 12 and path.read_text(encoding="ascii") == first
    assert keystore._PerInstallation(FakeCredentials()).instance() == first      # verschobener Ordner behält sie
    path.write_text("../kaputt", encoding="ascii")
    repaired = keystore._PerInstallation(FakeCredentials()).instance()
    assert repaired != first and len(repaired) == 12


def test_deleting_stops_the_fallback_to_an_old_shared_entry(monkeypatch, tmp_path):
    """Security-Review 2026-11-11: gelöscht heißt gelöscht — auch wenn es den alten gemeinsamen Eintrag noch gibt."""
    inner = FakeCredentials()
    inner.data.update({"Trinity/wallet.card": "4111 alte karte", "Trinity/api_providers.groq.api_key": "gsk_alt"})
    store = _installation(monkeypatch, tmp_path, inner, "haupt")
    assert keystore.secret_get("wallet.card") == "4111 alte karte"            # vorher: Rückgriff auf den alten
    assert keystore.secret_delete("wallet.card")
    assert keystore.secret_get("wallet.card") is None                         # Marker stoppt den Rückgriff
    assert inner.data["Trinity/wallet.card"] == "4111 alte karte"             # der gemeinsame bleibt unberührt
    assert keystore.store("api_providers.groq.api_key", "")
    resolved = keystore.resolve({"api_providers": {"groq": {"api_key": keystore.REF}}})
    assert resolved["api_providers"]["groq"]["api_key"] == ""
    assert store.DELETED not in [keystore.secret_get("wallet.card"), resolved["api_providers"]["groq"]["api_key"]]
    assert keystore.secret_set("wallet.card", "5500 neue karte")              # neu speichern überschreibt den Marker
    assert keystore.secret_get("wallet.card") == "5500 neue karte"
    assert keystore.purge() >= 1 and inner.data["Trinity/wallet.card"] == "4111 alte karte"
    own = [k for k in inner.data if k.startswith(f"Trinity/{store.instance()}/")]
    assert own == [store.own("Trinity/wallet.card")]                          # Marker mit weg, Wallet lässt purge stehen


def test_without_an_old_entry_deleting_leaves_no_marker(monkeypatch, tmp_path):
    inner = FakeCredentials()
    store = _installation(monkeypatch, tmp_path, inner, "haupt")
    assert keystore.store("api_providers.groq.api_key", "gsk_neu")
    assert keystore.store("api_providers.groq.api_key", "")
    assert inner.data == {} and store.get("Trinity/api_providers.groq.api_key") is None


# --- 30.3 (Schritt 24): jeder Zugriff im Audit-Protokoll, nie der Wert ----------------------------------------

def _key_lines():
    from backend.services import policy_engine

    return [e for e in reversed(policy_engine.read_audit(1000)) if e["action"].startswith("key.")]


def _audit_raw():
    from pathlib import Path

    from backend.services import policy_engine

    path = Path(policy_engine.AUDIT_PATH)
    return path.read_text(encoding="utf-8") if path.exists() else ""


def test_a_read_is_logged_with_name_and_service_never_the_value(_fake_credentials):
    _fake_credentials.data["Trinity/api_providers.groq.api_key"] = "gsk_geheim"
    keystore.resolve({"api_providers": {"groq": {"api_key": keystore.REF}, "openai": {"api_key": keystore.REF}}})
    [line] = _key_lines()                                                      # openai fehlt: kein Zugriff, keine Zeile
    assert line["action"] == "key.read" and line["resource"] == "api_providers.groq.api_key"
    assert line["actor"] == "dienst:test_keystore" and line["level"] == "read" and line["data_class"] == "secret"
    assert line["decision"] == "allow" and line["at"]
    assert "gsk_geheim" not in _audit_raw()


def test_reads_are_logged_once_per_hour_per_key_and_service(tmp_path, monkeypatch, _fake_credentials):
    _fake_credentials.data["Trinity/telegram.bot_token"] = "123456:AAgeheim"
    for _ in range(3):
        keystore.resolve({"telegram": {"bot_token": keystore.REF}})
    assert len(_key_lines()) == 1
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"telegram": {"bot_token": keystore.REF}}), encoding="utf-8")
    monkeypatch.setattr(run_supervised, "SETTINGS_PATH", path)
    run_supervised._read_settings()                                           # anderer Dienst: eigene Zeile
    assert [e["actor"] for e in _key_lines()] == ["dienst:test_keystore", "dienst:run_supervised"]
    start = keystore._now()
    monkeypatch.setattr(keystore, "_now", lambda: start + keystore.AUDIT_READ_SECONDS + 1)
    keystore.resolve({"telegram": {"bot_token": keystore.REF}})
    assert len(_key_lines()) == 3                                              # eine Stunde später wieder


def test_writes_and_deletes_are_always_logged(_fake_credentials):
    assert keystore.store("api_providers.gemini.api_key", "AIza-geheim")
    assert keystore.store("api_providers.gemini.api_key", "AIza-geheim2")
    assert keystore.store("api_providers.gemini.api_key", "")
    assert not keystore.store("memory.vault_path", "x")                     # abgelehnt: keine Zeile
    lines = _key_lines()
    assert [e["action"] for e in lines] == ["key.write", "key.write", "key.delete"]
    assert {e["level"] for e in lines} == {"data_change"}
    assert {e["resource"] for e in lines} == {"api_providers.gemini.api_key"}
    assert "AIza" not in _audit_raw()


def test_settings_save_and_load_are_logged_as_config(real_file):
    assert config.save_settings(SETTINGS)
    lines = _key_lines()
    assert [e["action"] for e in lines] == ["key.write"] * 3                   # leere Slots: kein „gelöscht“
    assert {e["actor"] for e in lines} == {"dienst:config"}
    assert config.save_settings(SETTINGS) and len(_key_lines()) == 3          # unverändert: nichts neu geschrieben
    emptied = json.loads(json.dumps(SETTINGS))
    emptied["api_providers"]["groq"]["api_key"] = ""
    assert config.save_settings(emptied)
    assert [(e["action"], e["resource"]) for e in _key_lines()[3:]] == [("key.delete", "api_providers.groq.api_key")]
    config.load_settings()
    reads = [e for e in _key_lines() if e["action"] == "key.read"]
    assert len(reads) == 2 and {e["actor"] for e in reads} == {"dienst:config"}
    assert "geheim" not in _audit_raw()


def test_own_secrets_are_logged_too(_fake_credentials):
    assert keystore.secret_get("wallet.card") is None                       # fehlt: keine Zeile
    assert keystore.secret_set("wallet.card", "4111-geheim")
    assert keystore.secret_get("wallet.card") == keystore.secret_get("wallet.card") == "4111-geheim"
    assert keystore.secret_delete("wallet.card")
    assert [e["action"] for e in _key_lines()] == ["key.write", "key.read", "key.delete"]
    assert "4111" not in _audit_raw()


def test_purge_logs_every_removed_entry(_fake_credentials):
    _fake_credentials.data["Trinity/telegram.bot_token"] = "123456:AAgeheim"
    _fake_credentials.data["Trinity/api_providers.groq.api_key"] = "gsk_geheim"
    assert keystore.purge() == 2
    assert sorted((e["action"], e["resource"]) for e in _key_lines()) == [
        ("key.delete", "api_providers.groq.api_key"), ("key.delete", "telegram.bot_token")]


def test_a_broken_audit_never_blocks_a_key(monkeypatch, _fake_credentials):
    from backend.services import policy_engine

    monkeypatch.setattr(policy_engine, "PolicyRequest", None)
    _fake_credentials.data["Trinity/telegram.bot_token"] = "123456:AAgeheim"
    assert keystore.resolve({"telegram": {"bot_token": keystore.REF}})["telegram"]["bot_token"] == "123456:AAgeheim"
    assert keystore.store("api_providers.gemini.api_key", "AIza-geheim")
    assert _key_lines() == []

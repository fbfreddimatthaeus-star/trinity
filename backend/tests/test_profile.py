"""Produktreife Schritt 5g (Zieldatei 8.4, 58.1, PROTOTYP): persönliches Profil mit freiwilligem Geburtsdatum.
Verschlüsselt, Schlüssel nur im (nachgebauten) Schlüsselspeicher, nie im Log, keine Übernahme aus settings.json.
Alles im Wegwerf-Ordner aus conftest.py."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from backend.services import config, junior, keystore, profile, self_optimize
from backend.tests.test_main_panels import ask, make_core

TODAY = date.today()                     # die WS-Handler rechnen mit dem echten Datum
ADULT = date(TODAY.year - 30, 1, 15).isoformat()
TEEN = date(TODAY.year - 17, 1, 1).isoformat()
CHILD = date(TODAY.year - 10, 1, 1).isoformat()


@pytest.fixture(autouse=True)
def _fresh_pin_state():
    junior.reset_state_for_tests()
    yield
    junior.reset_state_for_tests()


def enc_path() -> Path:
    return Path(config.SETTINGS_PATH).parent / profile.FILE_NAME


def test_age_group_counts_the_birthday_and_29_february():
    assert profile.age_group(date(2010, 11, 25), date(2026, 11, 24)) == "u16"       # morgen erst 16
    assert profile.age_group(date(2010, 11, 25), date(2026, 11, 25)) == "16-17"     # am Geburtstag zählt das neue Jahr
    assert profile.age_group(date(2008, 11, 25), date(2026, 11, 25)) == "18+"
    assert profile.age_group(date(2008, 11, 26), date(2026, 11, 25)) == "16-17"
    assert profile.age_group(date(2008, 2, 29), date(2026, 2, 28)) == "16-17"       # kein 29.02.: erst am 01.03. älter
    assert profile.age_group(date(2008, 2, 29), date(2026, 3, 1)) == "18+"
    assert profile.age_group(date(2012, 2, 29), date(2028, 2, 28)) == "u16"
    assert profile.age_group(date(2012, 2, 29), date(2028, 2, 29)) == "16-17"       # Schaltjahr: am 29.02.


def test_parse_birth_refuses_what_is_not_a_plausible_date():
    today = date(2026, 11, 25)
    assert profile.parse_birth(" 2009-04-30 ", today) == (date(2009, 4, 30), "")
    for bad in ("", None, "30.04.2009", "2009-02-30", "2026-11-26", "1900-01-01"):
        assert profile.parse_birth(bad, today)[0] is None, bad


def test_birth_date_is_encrypted_never_logged_exported_and_deleted_with_its_key():
    core = make_core()
    replies = ask(core, {"type": "profile_set", "birth_date": ADULT})
    assert replies[0] == {"type": "profile_result", "ok": True, "message": "Gespeichert."}
    assert (replies[1]["birth_date"], replies[1]["age_group"], replies[1]["source"]) == (ADULT, "18+", "birth_date")
    assert "Selbstauskunft" in replies[1]["self_report"]
    assert ADULT.encode() not in enc_path().read_bytes()                        # verschlüsselt auf der Platte
    assert keystore.secret_get(profile.KEY_NAME)                                # Schlüssel nur im Speicher
    assert not list(enc_path().parent.glob("*.key")) and not enc_path().with_name("profile.enc.tmp").exists()
    log = Path(self_optimize.INTERACTIONS_PATH).read_text(encoding="utf-8")
    assert '"profile_settings"' in log and ADULT not in log

    exported = ask(core, {"type": "profile_export"})[0]
    assert exported["ok"] and exported["profile"] == {"birth_date": ADULT}

    gone = ask(core, {"type": "profile_delete"})
    assert gone[0]["ok"] and not enc_path().exists() and keystore.secret_get(profile.KEY_NAME) is None
    assert (gone[1]["birth_date"], gone[1]["age_group"], gone[1]["source"]) == (None, None, None)


def test_unreadable_profile_is_never_overwritten_and_can_be_deleted(_fake_credentials):
    core = make_core()
    assert ask(core, {"type": "profile_set", "birth_date": ADULT})[0]["ok"]
    _fake_credentials.data.clear()                                              # Schlüssel verloren
    info = ask(core, {"type": "profile_get"})[0]
    assert not info["ok"] and "Schlüssel fehlt" in info["error"] and info["birth_date"] is None
    before = enc_path().read_bytes()
    assert not ask(core, {"type": "profile_set", "birth_date": TEEN})[0]["ok"]
    assert enc_path().read_bytes() == before
    assert ask(core, {"type": "profile_delete"})[0]["ok"] and not enc_path().exists()


def test_minors_turn_junior_on_and_the_parent_pin_guards_changes():
    core = make_core()
    refused = ask(core, {"type": "profile_set", "birth_date": CHILD})[0]
    assert not refused["ok"] and "Eltern-PIN" in refused["message"] and not enc_path().exists()

    replies = ask(core, {"type": "profile_set", "birth_date": TEEN})
    assert replies[0]["ok"] and "Junior-Modus ist jetzt an" in replies[0]["message"]
    assert core.settings["junior"]["enabled"] is True
    assert replies[2]["type"] == "junior_info" and replies[2]["enabled"]
    saved = Path(config.SETTINGS_PATH).read_text(encoding="utf-8")
    assert json.loads(saved)["junior"]["enabled"] is True and TEEN not in saved and "age_group" not in saved

    core.settings["junior"].update(junior.pin_patch("4711"))
    assert not ask(core, {"type": "profile_set", "birth_date": CHILD})[0]["ok"]
    assert not ask(core, {"type": "profile_set", "birth_date": CHILD, "pin": "0000"})[0]["ok"]
    with_pin = ask(core, {"type": "profile_set", "birth_date": CHILD, "pin": "4711"})
    assert with_pin[0]["ok"] and with_pin[1]["age_group"] == "u16"
    assert not ask(core, {"type": "profile_delete"})[0]["ok"] and enc_path().exists()
    assert ask(core, {"type": "profile_delete", "pin": "4711"})[0]["ok"] and not enc_path().exists()


def test_setup_choice_is_only_the_fallback_and_never_rewritten(tmp_path, monkeypatch):
    path = tmp_path / profile.FILE_NAME
    settings = {"setup": {"age_group": "16-17"}, "junior": {"enabled": True}}
    info = profile.info(settings, path, TODAY)
    assert (info["age_group"], info["source"]) == ("16-17", "setup") and not path.exists()   # keine Übernahme
    ok, _message, patch = profile.change(settings, path, {"birth_date": ADULT}, TODAY)
    assert ok and patch is None                                                 # schaltet Junior nie aus
    assert profile.info(settings, path, TODAY)["age_group"] == "18+"
    assert settings == {"setup": {"age_group": "16-17"}, "junior": {"enabled": True}}

    monkeypatch.setattr(keystore, "_backend", None)                             # kein Schlüsselspeicher
    other = tmp_path / "other.enc"
    ok, message, _patch = profile.change({}, other, {"birth_date": ADULT}, TODAY)
    assert not ok and "Schlüsselspeicher" in message and not other.exists()

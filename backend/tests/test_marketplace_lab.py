"""Marketplace Lab (Marketplace-Plan v1.1 §10, §11, §14, Schritt 6): der Startkatalog und die bösartigen Pakete aus
`tools/beta_scenarios/marketplace_lab/katalog.py` laufen durch den echten Module Manager — Eingang, Quarantäne,
Rückfrage, Resolver. Alles in Wegwerf-Ordnern (conftest leitet Settings, Module und Audit um), kein Netz, kein Modell.
Die Testmatrix `matrix.json` verweist auf diese und die bestehenden Tests; ihre Vollständigkeit prüft der Schluss."""
from __future__ import annotations

import ast
import json
import random
import re
from pathlib import Path

import pytest

from backend.services import extensions
from backend.services import extension_points as points
from backend.services.extensions import ExtensionManager
from backend.tests.test_setup_profile import bundle_standard
from tools.beta_scenarios.marketplace_lab import katalog

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "tools" / "beta_scenarios" / "marketplace_lab"
TESTS = ROOT / "backend" / "tests"


@pytest.fixture
def lab(tmp_path, monkeypatch):
    folder = tmp_path / "extensions"
    folder.mkdir()
    monkeypatch.setattr(extensions, "EXTENSIONS_DIR", folder)
    return folder


def new_manager(active=None) -> ExtensionManager:
    return ExtensionManager({"extensions": {"enabled": True, "active": list(active or [])}})


def drop(lab: Path, files: dict[str, bytes]) -> str:
    inbox = lab / extensions.INBOX_DIRNAME
    inbox.mkdir(exist_ok=True)
    name = katalog.zip_name(files)
    (inbox / name).write_bytes(katalog.zip_bytes(files))
    return name


def install(mgr: ExtensionManager, lab: Path, files: dict[str, bytes]) -> str:
    offer = mgr.check_package(drop(lab, files))
    assert isinstance(offer, tuple), offer
    ok, message = mgr.install_package(offer[1]["token"], offer[1]["fingerprint"])
    assert ok, message
    return json.loads(files["manifest.json"])["id"]


def activate(mgr: ExtensionManager, mod_id: str, choose: bool = False) -> tuple[bool, str]:
    fingerprint = next(e for e in mgr.scan() if e.id == mod_id).fingerprint
    return mgr.activate(mod_id, fingerprint, choose=choose)


def status(mgr: ExtensionManager) -> dict[str, tuple[str, str]]:
    return {i["id"]: (i["status"], i.get("reason") or "") for i in mgr.info()["items"]}


def test_lab_modes_match_the_registry():
    assert katalog.MODES == {name: points.POINTS[name].mode for name in katalog.MODES}


def test_lab_packages_are_reproducible():
    first = [katalog.zip_bytes(f) for group in katalog.STARTKATALOG.values() for f in group]
    again = [katalog.zip_bytes(f) for group in katalog.STARTKATALOG.values() for f in group]
    assert first == again


# ------------------------------------------------------------------ Startkatalog §14

def test_paket_1_two_themes_need_a_choice_and_the_first_rests(lab):
    mgr = new_manager()
    blau, gruen = (install(mgr, lab, f) for f in katalog.STARTKATALOG[1])
    assert activate(mgr, blau)[0]
    ok, message = activate(mgr, gruen)
    assert not ok and "Mit „Stattdessen verwenden“ übernimmt sie den Platz." in message
    assert status(mgr)[blau][0] == "active"
    assert activate(mgr, gruen, choose=True)[0]
    states = status(mgr)
    assert states[gruen][0] == "active" and states[blau][0] == "blocked" and states[blau][1]


def test_paket_2_alternative_profile_replaces_standard_only_by_choice_and_overlay_composes(lab):
    bundle_standard()
    mgr = new_manager()
    assert mgr.expression()["module"] == "trinity.personality.standard"
    sachlich, knapp = (install(mgr, lab, f) for f in katalog.STARTKATALOG[2])
    ok, message = activate(mgr, sachlich)
    assert not ok and "Stattdessen verwenden" in message
    assert activate(mgr, sachlich, choose=True)[0]
    assert activate(mgr, knapp)[0]
    states = status(mgr)
    assert states["trinity.personality.standard"][0] == "blocked"
    assert (states[sachlich][0], states[knapp][0]) == ("active", "active")
    expression = mgr.expression()
    assert expression["module"] == sachlich and expression["params"]["address"] == "sie"
    assert "Nenne zuerst das Ergebnis, dann den Grund." in mgr.profile_block()


def test_paket_3_two_views_on_the_same_slot_collide(lab):
    mgr = new_manager()
    tag, woche = (install(mgr, lab, f) for f in katalog.STARTKATALOG[3])
    assert activate(mgr, tag)[0]
    ok, message = activate(mgr, woche)
    assert not ok and "Stattdessen verwenden" in message
    assert activate(mgr, woche, choose=True)[0]
    assert status(mgr)[tag][0] == "blocked"


def test_paket_4_template_waits_for_its_capability(lab):
    mgr = new_manager()
    vorlage, wetter = (install(mgr, lab, f) for f in katalog.STARTKATALOG[4])
    ok, message = activate(mgr, vorlage)
    assert not ok and "Vorlage braucht die Fähigkeit „acme.wetter.abfrage“" in message
    assert activate(mgr, wetter)[0]
    assert activate(mgr, vorlage)[0]
    assert [c["id"] for c in mgr.capabilities()] == ["acme.wetter.abfrage"]
    # Fähigkeit wieder aus: die Vorlage ruht mit Grund, statt mit einem toten Schritt zu laufen (§11.2)
    assert mgr.deactivate(wetter)[0]
    assert status(mgr)[vorlage] == ("blocked", "Vorlage braucht die Fähigkeit „acme.wetter.abfrage“, die nicht aktiv ist")
    # zwei Vorlagen mit demselben Auslöser (Groß-/Kleinschreibung egal): die zweite fragt nach (§11.1)
    first, second = (install(mgr, lab, katalog.package(mod_id, [("runde", "agent.template@1",
                                                                 {"trigger": {"kind": "keyword", "value": word},
                                                                  "steps": ["acme.wetter.abfrage"]})], []))
                     for mod_id, word in (("acme.vorlage.gruss", "Guten Morgen"), ("acme.vorlage.hallo", "guten morgen")))
    assert activate(mgr, wetter)[0] and activate(mgr, first)[0]
    ok, message = activate(mgr, second)
    assert not ok and "Stattdessen verwenden" in message, message


def test_paket_5_folder_connector_is_scoped(lab):
    mgr = new_manager()
    notizen = install(mgr, lab, katalog.STARTKATALOG[5][0])
    item = next(i for i in mgr.info()["items"] if i["id"] == notizen)
    assert [(p["name"], p["scope"]) for p in item["permissions"]] == [("fs.read", katalog.SCOPE)]
    escape = katalog.package("acme.wissen.flucht", [("ordner", "knowledge.source@1",
                                                    {"kind": "folder", "scope": "C:/Lab/../Geheim"})],
                             [katalog.perm("fs.read", "Lesen", "C:/Lab/../Geheim")])
    assert "„scope“ muss ein Pfad ohne „..“ sein" in mgr.check_package(drop(lab, escape))
    wider = katalog.package("acme.wissen.weit", [("ordner", "knowledge.source@1", {"kind": "folder", "scope": katalog.SCOPE})],
                            [katalog.perm("fs.read", "Alles lesen", "C:/")])
    assert "fehlende Berechtigungen" in mgr.check_package(drop(lab, wider))


def test_paket_6_hotkeys_collide_case_insensitive_and_wakeword_needs_microphone(lab):
    mgr = new_manager()
    taste, kurz, ruf = (install(mgr, lab, f) for f in katalog.STARTKATALOG[6])
    assert activate(mgr, taste)[0]
    ok, message = activate(mgr, kurz)
    assert not ok and "Stattdessen verwenden" in message
    assert activate(mgr, ruf)[0]
    echo = install(mgr, lab, katalog.package("acme.eingabe.echo", [("ruf", "interaction.input.provider@1",
                                                                   {"kind": "wakeword", "resource": "wakeword:hallo lab"})],
                                             [katalog.perm("hardware.microphone", "Rufwort hören")]))
    ok, message = activate(mgr, echo)
    assert not ok and "Stattdessen verwenden" in message, message
    deaf = katalog.package("acme.eingabe.taub", [("ruf", "interaction.input.provider@1",
                                                 {"kind": "wakeword", "resource": "wakeword:hallo lab"})], [])
    assert "fehlende Berechtigungen: hardware.microphone" in mgr.check_package(drop(lab, deaf))


def _approved_plan(lab: Path, order: list[dict[str, bytes]]) -> dict[str, tuple[str, str]]:
    """Ganzen Katalog in der gegebenen Reihenfolge installieren, alles freigeben, Plan lesen."""
    for folder in [p for p in lab.iterdir() if p.is_dir()]:
        extensions.shutil.rmtree(folder)
    mgr = new_manager()
    for files in order:
        install(mgr, lab, files)
    active = [{"id": e.id, "fingerprint": e.fingerprint} for e in mgr.scan() if e.source != "bundled"]
    random.Random(len(order)).shuffle(active)
    return status(new_manager(active))


def test_install_order_never_changes_the_result(lab):
    catalog = [f for group in katalog.STARTKATALOG.values() for f in group] + katalog.cycle()
    reference = _approved_plan(lab, catalog)
    assert _approved_plan(lab, list(reversed(catalog))) == reference
    shuffled = list(catalog)
    random.Random(6).shuffle(shuffled)
    assert _approved_plan(lab, shuffled) == reference
    # Kollisionen ohne Wahl entscheidet nie die Reihenfolge, sondern der Nutzer
    assert reference["acme.theme.blau"][0] == reference["acme.theme.gruen"][0] == "needs_decision"
    assert reference["acme.eingabe.taste"][0] == reference["acme.eingabe.kurzbefehl"][0] == "needs_decision"
    assert reference["acme.kreis.a"] == reference["acme.kreis.b"] == ("blocked", "Abhängigkeitszyklus")
    assert reference["acme.vorlage.morgen"][0] == "active"


# ------------------------------------------------------------------ Punkt 8: bösartige Pakete

@pytest.mark.parametrize("name, files, reason", katalog.BOESARTIG, ids=[c[0] for c in katalog.BOESARTIG])
def test_malicious_lab_package_is_rejected_before_anything_lands(lab, name, files, reason):
    mgr = new_manager()
    result = mgr.check_package(drop(lab, files))
    assert isinstance(result, str) and result.startswith("Paket abgelehnt: ") and reason in result, result
    assert [p.name for p in lab.iterdir() if not p.name.startswith(".")] == []
    assert not any((lab / d).is_dir() and any((lab / d).iterdir())
                   for d in (extensions.QUARANTINE_DIRNAME, extensions.STAGING_DIRNAME))


# ------------------------------------------------------------------ Testmatrix §11

def _strategy_rows() -> dict[str, list[str]]:
    text = (ROOT / "docs" / "marketplace" / "teststrategie.md").read_text(encoding="utf-8")
    rows: dict[str, list[str]] = {}
    section = None
    for line in text.splitlines():
        head = re.match(r"#+\s*§?(11\.[1-4])\b", line)
        if head:
            section = head.group(1)
            rows[section] = []
        elif section and line.startswith("|") and not re.match(r"\|\s*-", line):
            cell = line.strip("|").split("|")[0].strip()
            if cell and cell not in ("Fall", "Prüfung", "Was"):
                rows[section].append(cell)
    return rows


def _defined_tests(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")}


def test_matrix_covers_every_row_once_and_every_test_exists():
    matrix = json.loads((LAB / "matrix.json").read_text(encoding="utf-8"))
    strategy = _strategy_rows()
    assert sorted(strategy) == ["11.1", "11.2", "11.3", "11.4"]
    for section, cases in strategy.items():
        assert [r["fall"] for r in matrix[section]] == cases, section
    for section in strategy:
        for row in matrix[section]:
            assert row["status"] in ("abgedeckt", "folgt"), row
            if row["status"] == "folgt":
                assert re.fullmatch(r"Schritt (10|11|12)", row["schritt"]), row
                assert not row.get("tests"), row
                continue
            assert row["tests"], row
            assert "rest" not in row or re.fullmatch(r"Schritt (10|11|12)|offen \(ADR \d{4}\)", row["rest"]), row  # offen: Befund ohne Plan-Schritt
            for node in row["tests"]:
                file, _, test = node.partition("::")
                test, _, param = test.partition("[")
                assert test in _defined_tests(ROOT / file), node
                if param:
                    assert test == "test_malicious_lab_package_is_rejected_before_anything_lands", node
                    assert param.rstrip("]") in [c[0] for c in katalog.BOESARTIG], node
            for path in row.get("electron", []):
                assert (ROOT / path).is_file(), path


def test_report_counts_every_variant_and_names_missing_tests():
    from tools.beta_scenarios.marketplace_lab.__main__ import build_report
    node = "backend/tests/test_marketplace_lab.py::test_malicious_lab_package_is_rejected_before_anything_lands"
    matrix = {"11.1": [{"fall": "a", "status": "abgedeckt", "tests": [node, node + "[fremde API]", "x.py::test_weg"]},
                       {"fall": "b", "status": "folgt", "schritt": "Schritt 8"}]}
    outcomes = {node + "[fremde API]": "bestanden", node + "[Core ersetzen]": "fehlgeschlagen"}
    report = build_report(matrix, outcomes, "2026-11-29")
    assert report["matrix"]["11.1"][0]["tests"] == {node: "fehlgeschlagen", node + "[fremde API]": "bestanden",
                                                    "x.py::test_weg": "fehlt"}
    assert report["zusammenfassung"] == {"zeilen_abgedeckt": 1, "zeilen_folgen": 1, "tests_bestanden": 1,
                                         "tests_fehlgeschlagen": 2}
    assert report["matrix"]["11.1"][1] == {"fall": "b", "status": "folgt", "schritt": "Schritt 8"}
    assert len(report["startkatalog"]) == sum(len(g) for g in katalog.STARTKATALOG.values())

"""Marketplace Lab ausführen und `bericht.json` schreiben (Marketplace-Plan v1.1 §10, §11, Schritt 6).

    venv\\Scripts\\python.exe -m tools.beta_scenarios.marketplace_lab

Startet pytest für alle Testdateien aus `matrix.json` (conftest leitet Settings, Module und Audit in Wegwerf-Ordner
um), liest das JUnit-Ergebnis und schreibt je Matrixzeile, welche Tests bestanden haben. Der Bericht enthält keine
Pfade, Laufzeiten oder Zugangsdaten, nur Datum, Zeilen, Ergebnisse und die Prüfsummen der Lab-Pakete.
Exit-Code 1, wenn ein Test fehlschlägt oder fehlt.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from . import katalog

LAB = Path(__file__).resolve().parent
ROOT = LAB.parents[2]


def _outcomes(junit: Path) -> dict[str, str]:
    """{"datei::test[param]": "bestanden" | "fehlgeschlagen" | "übersprungen"} aus dem JUnit-Bericht."""
    result = {}
    # eigene pytest-Ausgabe in einem eigenen Wegwerf-Ordner, keine fremde XML-Quelle
    for case in ET.parse(junit).getroot().iter("testcase"):
        file = case.get("classname", "").replace(".", "/") + ".py"
        tags = {child.tag for child in case}
        state = "fehlgeschlagen" if tags & {"failure", "error"} else "übersprungen" if "skipped" in tags else "bestanden"
        result[f"{file}::{case.get('name')}"] = state
    return result


def _node_state(node: str, outcomes: dict[str, str]) -> str:
    """Ein Knoten ohne Parameter gilt für alle seine Varianten: einer fehlgeschlagen, alles fehlgeschlagen."""
    states = [s for name, s in outcomes.items() if name == node or ("[" not in node and name.startswith(node + "["))]
    if not states:
        return "fehlt"
    return "fehlgeschlagen" if "fehlgeschlagen" in states else "übersprungen" if "übersprungen" in states else "bestanden"


def build_report(matrix: dict, outcomes: dict[str, str], today: str) -> dict:
    sections, counts = {}, {"abgedeckt": 0, "folgt": 0, "bestanden": 0, "fehlgeschlagen": 0}
    for section, rows in matrix.items():
        sections[section] = []
        for row in rows:
            counts[row["status"]] += 1
            entry = {k: v for k, v in row.items() if k != "tests"}
            if row["status"] == "abgedeckt":
                entry["tests"] = {node: _node_state(node, outcomes) for node in row["tests"]}
                for state in entry["tests"].values():
                    counts["bestanden" if state == "bestanden" else "fehlgeschlagen"] += 1
            sections[section].append(entry)
    packages = [{"punkt": point, "paket": katalog.zip_name(files),
                 "sha256": hashlib.sha256(katalog.zip_bytes(files)).hexdigest()}
                for point, group in katalog.STARTKATALOG.items() for files in group]
    return {"datum": today, "grundlage": "Marketplace-Plan v1.1 §11, docs/marketplace/teststrategie.md",
            "zusammenfassung": {"zeilen_abgedeckt": counts["abgedeckt"], "zeilen_folgen": counts["folgt"],
                                "tests_bestanden": counts["bestanden"], "tests_fehlgeschlagen": counts["fehlgeschlagen"]},
            "matrix": sections, "startkatalog": packages, "boesartig": [name for name, _f, _r in katalog.BOESARTIG]}


def main() -> int:
    matrix = json.loads((LAB / "matrix.json").read_text(encoding="utf-8"))
    files = sorted({node.split("::")[0] for rows in matrix.values() for row in rows for node in row.get("tests", [])})
    with tempfile.TemporaryDirectory() as tmp:
        junit = Path(tmp) / "lab.xml"
        subprocess.run([sys.executable, "-m", "pytest", *files, "-q", "-p", "no:cacheprovider", f"--junitxml={junit}"],
                       cwd=ROOT, check=False)
        outcomes = _outcomes(junit) if junit.is_file() else {}
    report = build_report(matrix, outcomes, datetime.date.today().isoformat())
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    (LAB / "bericht.json").write_bytes(text.encode("utf-8"))
    summary = report["zusammenfassung"]
    print(f"Marketplace Lab: {summary['zeilen_abgedeckt']} Zeilen abgedeckt, {summary['zeilen_folgen']} folgen, "
          f"{summary['tests_bestanden']} Tests bestanden, {summary['tests_fehlgeschlagen']} fehlgeschlagen oder fehlen")
    return 1 if summary["tests_fehlgeschlagen"] else 0


if __name__ == "__main__":
    sys.exit(main())

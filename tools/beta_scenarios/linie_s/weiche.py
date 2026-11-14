"""Weichen-Messung (Zieldatei Anhang D.2, D.10 Schritt 3a): trifft die Sekretär-Vordertür die richtige Aufgabenklasse?

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.weiche [--ohne-modell] [--nur-offen] [--out <datei>]

Misst front_door.decide() gegen den offenen Satz (`weiche_offen.json`) und den verdeckten im Privatordner
(`weiche_verdeckt.json`, siehe private.py). Gemessen: Trefferquote gesamt und je Teil, Verwechslungen, Anteil
Regel/Modell/Rückfall, Entscheidungszeit. Bestanden ab 90 % in BEIDEN Teilen (Nutzer-Entscheidung 2026-11-09).
Liest settings.json nur, fragt nur das lokale Modell (Jev), schickt nichts nach außen, beantwortet nichts.
Der verdeckte Teil erscheint in der Ausgabe nur als Zahlen, nie mit Text.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

OPEN_SET = Path(__file__).with_name("weiche_offen.json")
HIDDEN_NAME = "weiche_verdeckt.json"
THRESHOLD = 0.90


def load(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data["anfragen"] if isinstance(data, dict) else data)


def measure(items: list[dict], jev, use_model: bool, show_text: bool, log=print) -> dict:
    from backend.services import front_door

    hits, by, confusion, seconds, misses = 0, Counter(), Counter(), [], []
    for item in items:
        decision = front_door.decide(item["text"], jev=jev, attachment_chars=item.get("anhang_zeichen", 0),
                                     use_model=use_model)
        ok = decision.klass == item["soll"]
        hits += ok
        by[decision.by] += 1
        seconds.append(decision.seconds)
        if not ok:
            confusion[f"{item['soll']}->{decision.klass}"] += 1
            if show_text:
                misses.append({"text": item["text"], "soll": item["soll"], "ist": decision.klass, "durch": decision.by,
                               "grund": decision.reason})
                log(f"  daneben: {item['text'][:70]!r} soll {item['soll']}, ist {decision.klass} ({decision.by}: "
                    f"{decision.reason})")
    total = len(items)
    return {"anzahl": total, "treffer": hits, "quote": round(hits / total, 3) if total else None,
            "durch": dict(by), "verwechslungen": dict(confusion), "median_s": round(statistics.median(seconds), 3)
            if seconds else None, "max_s": round(max(seconds), 3) if seconds else None, "daneben": misses}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ohne-modell", action="store_true", help="nur Regeln, Unsicheres bleibt lokal")
    parser.add_argument("--nur-offen", action="store_true", help="verdeckten Teil auslassen")
    parser.add_argument("--out", help="Ergebnis als JSON hierhin")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")

    from backend.services import config

    settings = config.load_settings()
    jev = None
    if not args.ohne_modell:
        from backend.services.decisions import DecisionEngine
        from backend.services.local_llm_service import LocalLLMService

        jev = DecisionEngine(settings, LocalLLMService(settings))
    result = {"zeit": datetime.now().isoformat(timespec="seconds"), "modell": not args.ohne_modell,
              "schwelle": THRESHOLD}
    print("Offener Teil:")
    result["offen"] = measure(load(OPEN_SET), jev, not args.ohne_modell, show_text=True)
    print(f"  {result['offen']['treffer']}/{result['offen']['anzahl']} = {result['offen']['quote']:.0%}, "
          f"durch {result['offen']['durch']}, Median {result['offen']['median_s']} s")
    if not args.nur_offen:
        from tools.beta_scenarios.linie_s.private import private_dir

        hidden = private_dir() / HIDDEN_NAME
        if hidden.is_file():
            result["verdeckt"] = measure(load(hidden), jev, not args.ohne_modell, show_text=False)
            print(f"Verdeckter Teil: {result['verdeckt']['treffer']}/{result['verdeckt']['anzahl']} = "
                  f"{result['verdeckt']['quote']:.0%}, Verwechslungen {result['verdeckt']['verwechslungen']}")
        else:
            print(f"Verdeckter Teil fehlt ({hidden})")
    parts = [result[k]["quote"] for k in ("offen", "verdeckt") if k in result]
    result["bestanden"] = bool(parts) and "verdeckt" in result and all(q >= THRESHOLD for q in parts)
    print("BESTANDEN" if result["bestanden"] else "nicht bestanden (Schwelle 90 % in beiden Teilen)")
    if args.out:
        Path(args.out).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

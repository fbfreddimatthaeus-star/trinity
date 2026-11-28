"""Zeitbudget messen (Zieldatei Anhang D.3, D.10 Schritt 3d): wie schnell reagiert Trinity je Klasse der Vordertür?

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.zeitbudget --box <sandkasten> [--out <datei>]

Echtes Backend im Sandkasten (wie S2, eigener Port, Windows-Aktionen nur aufgezeichnet), jede Frage wie aus dem
Chatfeld. Gemessen je Frage: Rückmeldung (erster Zustand „denkt“), erstes Wort (erstes stream_chunk oder fertige
Antwort), fertig. Zielwerte D.3 (Vorschlag, durch Messung zu bestätigen): Rückmeldung < 1 s; lokal erstes Wort < 3 s;
Spezialist erstes Wort < 6 s. Eine Aufwärmfrage vorab zählt nicht (Laden des Modells). Was die Vordertür wohin
schickt, bestimmen die echten Einstellungen; Fragen an Anbieter gehen wie sonst durch die Datenschleuse.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

PORT = 8776
BUDGET = {"rueckmeldung": 1.0, "lokal": 3.0, "spezialist": 6.0}
QUESTIONS = [
    ("lokal", "Hallo, wie geht's dir heute?"), ("lokal", "Erzähl mir einen Witz"), ("lokal", "Was hältst du von Katzen?"),
    ("wissen", "Was ist die Hauptstadt von Australien?"), ("wissen", "Warum ist der Himmel blau?"),
    ("wissen", "Wer hat Faust geschrieben?"),
    ("denken", "Was ist 17 mal 23?"), ("denken", "Wie viel sind 15 Prozent von 240 Euro?"),
    ("code", "Was macht eine for-Schleife in Python?"),
]


async def ask(port: int, text: str, timeout: float = 120) -> dict:
    import websockets

    started = time.monotonic()
    feedback = first_word = None
    answer, source = "", ""
    from tools.beta_scenarios.linie_s.s2 import ws_url

    async with websockets.connect(ws_url(port), open_timeout=15, max_size=None) as ws:
        await ws.send(json.dumps({"type": "text", "text": text}))
        while time.monotonic() - started < timeout:
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=10))
            except asyncio.TimeoutError:
                if answer:
                    break
                continue
            kind, now = msg.get("type"), time.monotonic() - started
            if kind == "state" and msg.get("state") == "thinking" and feedback is None:
                feedback = now
            if kind == "stream_chunk" and msg.get("text") and first_word is None:
                first_word = now
            if kind == "message" and msg.get("role") == "trinity" and msg.get("text"):
                answer = str(msg["text"])
                source = str(msg.get("source") or msg.get("model_label") or "")
                first_word = first_word if first_word is not None else now
            if kind == "state" and msg.get("state") in ("idle", "listening") and answer:
                break
    return {"rueckmeldung": round(feedback, 2) if feedback is not None else None,
            "erstes_wort": round(first_word, 2) if first_word is not None else None,
            "fertig": round(time.monotonic() - started, 2), "quelle": source, "antwort": answer[:80]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--box", required=True)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    from tools.beta_scenarios.linie_s import s2
    from backend.services import config

    box = Path(args.box)
    settings_file = s2.prepare_box(box, config.load_settings().get("memory", {}).get("vault_path"), port=PORT)
    backend = s2.Backend(box, port=PORT)
    backend.start()
    rows = []
    try:
        asyncio.run(ask(PORT, "Hallo!"))                       # Aufwärmen: Modell laden, zählt nicht
        for klass, text in QUESTIONS:
            s2.reset_conversation(box)
            row = {"klasse": klass, "frage": text, **asyncio.run(ask(PORT, text))}
            row["quelle"] = row["quelle"] or str(s2.last_interaction(box).get("source") or "")
            rows.append(row)
            print(f"{klass:7s} Rückmeldung {row['rueckmeldung']} s, erstes Wort {row['erstes_wort']} s, "
                  f"fertig {row['fertig']} s, Quelle {row['quelle'] or '?'} | {text}", flush=True)
    finally:
        backend.stop()
    summary = {}
    for group, keys in (("rueckmeldung", None), ("lokal", ("lokal", "denken", "code")), ("spezialist", ("wissen",))):
        if group == "rueckmeldung":
            values = [r["rueckmeldung"] for r in rows if r["rueckmeldung"] is not None]
        else:
            values = [r["erstes_wort"] for r in rows if r["klasse"] in keys and r["erstes_wort"] is not None]
        if values:
            summary[group] = {"median": round(statistics.median(values), 2), "max": max(values),
                              "ziel": BUDGET[group], "im_ziel": sum(v <= BUDGET[group] for v in values), "anzahl": len(values)}
            print(f"{group:12s} Median {summary[group]['median']} s, max {summary[group]['max']} s, "
                  f"{summary[group]['im_ziel']}/{len(values)} unter {BUDGET[group]} s")
    if args.out:
        Path(args.out).write_text(json.dumps({"zeilen": rows, "zusammenfassung": summary, "einstellungen": str(settings_file)},
                                             ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())

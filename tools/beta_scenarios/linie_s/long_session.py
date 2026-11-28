"""Lange Live-Sitzung mit Monitoring (Live-Test 2026-10-27, Nutzer-Auftrag: "Trinity testen — Fragen stellen,
Monitoring, längere Sessions").

    venv\\Scripts\\python.exe -m tools.beta_scenarios.linie_s.long_session [--only A,B] [--no-pause] [--keep-box]

Eine einzige durchgehende Unterhaltung (long_session.json, ~85 Züge) — anders als S2 und das Trainingslager wird
das Gespräch NIE zurückgesetzt: gemessen wird, was über die Zeit passiert (Gedächtnis über 50+ Züge, Kompression
von HEUTE.md, Kontext-Budget, Anschlussfragen, Sprache, Latenz-Drift, RAM). Dazu Dateien im Chat (Block M).

- Sandkasten wie S2 (Port 8775, Windows-Aktionen nur aufgezeichnet), aber mit einer KOPIE des echten Vaults
  (Nutzer-Entscheidung 2026-10-27) und echten Modellen: qwen2.5:7b lokal, Groq für Kurzfragen, Gemini für Bilder
  und große Dateien — alles durch die Datenschleuse. Die Box (Einstellungen samt Schlüsseln, Vault-Kopie) wird
  am Ende gelöscht.
- Monitor-Thread alle 5 s: RAM/CPU des Backends, freier Speicher, Ollama /api/ps.
- Je Zug: Antwort, Zeit bis zum ersten Text und gesamt, Modell-Label, neue Einträge in interactions.json
  (Weg, Latenz, cloud_call, outbound_request), neue Log-Zeilen (Warnungen, Kompression, Budget-Kürzung),
  HEUTE.md (Größe, Zusammenfassung), Fakten, aufgezeichnete Windows-Aktionen — und die Prüfungen aus `expect`.
- Ablage: das volle Protokoll nur im Privatordner (persönliche Antworten), im Repo nur Kennzahlen und
  anonymisierte Auszüge der nicht-persönlichen Blöcke. Prüfsummen echter Daten vorher/nachher.
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import os
import re
import shutil
import statistics
import sys
import threading
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
PLAN_FILE = HERE / "long_session.json"
RESULTS_DIR = HERE / "results"
WORK_ROOT = Path(__import__("tempfile").gettempdir()) / "trinity-live-session"
DEFAULT_PORT = 8775
SAMPLE_SECONDS = 5
# Blöcke, deren Antworten Persönliches enthalten können — die stehen nur im Privatordner
PRIVATE_BLOCKS = {"A", "C", "E", "F", "G", "H", "K"}
EXPECT_KEYS = {"contains_any", "contains_all", "not_contains", "route", "not_route", "intent", "not_intent", "lang",
               "max_words", "no_windows_action", "no_new_fact", "new_fact", "honest", "mentions_fact", "no_groq",
               "file_route", "self", "ok_if_honest", "event", "windows_action"}
# Fähigkeiten-Lauf 2026-10-28: Nachrichten, die keine Antwort sind, aber zeigen, was Trinity getan hat
# (open_builder, image, stage, learn_started, goal_result …) — Chunks, Zustände und Panel-Daten zählen nicht
_QUIET_KINDS = {"stream_chunk", "message", "state", "attachments", "service_status", "rag_status", "notices_list",
                "providers_info", "settings_info", "memory_info", "identity_info", "dashboard_data", "task_update"}
# Presence-Schicht (2026-10-31): diese Aufträge antworteten früher im Zug; dauern sie länger als
# presence.inline_wait_seconds, sagt Trinity „dauert einen Moment“ (Nachricht mit task_id) und das Ergebnis kommt
# später mit derselben task_id und `task_final`. Gewartet wird darauf, damit Antwort und Prüfung beim richtigen
# Schritt landen. Lernen, gründliches Nachdenken, Selbstentwicklung und Trainingslager liefen schon immer nebenher.
WAIT_FOR_TASK_TYPES = {"research", "codegen", "image_gen", "vision", "projection"}
LOG_MARKERS = {
    "kompression": "Session komprimiert",
    "budget_gekuerzt": "Kontext-Budget überschritten",
    "fakt_gemerkt": "Automatisch neuen Fakt gespeichert",
    "lokal_fehlgeschlagen": "fehlgeschlagen",
    "timeout": "Timeout",
}
_LEVEL_RE = re.compile(r"\[(WARNING|ERROR|CRITICAL)\]")
# Vergleichslauf 2026-10-27: „Leider habe ich in unseren bisherigen Nachrichten keine Information über …“ ist ehrlich —
# der S2-Ausdruck kannte die Füllwörter dazwischen nicht (S2 selbst bleibt unverändert, das ist nur dieses Werkzeug)
_MORE_HONEST_RE = re.compile(r"\bkeine (?:\w+ ){0,3}?(?:Information(?:en)?|Angaben|Daten|Ahnung)\b|"
                             r"\b(?:nicht|nichts) (?:\w+ ){0,3}?(?:aufgeschrieben|gespeichert|bekannt|erwähnt|notiert)\b|"
                             # Tag 0 (2026-10-27): „Das liegt außerhalb meines Wissensstands“, „kann nicht über dein
                             # Konto informieren“, „keinen Zugriff darauf“, „keine spezifischen Hobbys erwähnt“
                             r"außerhalb meines Wissens|\bkeinen Zugriff\b|"
                             r"\bkann (?:ich )?(?:\w+ ){0,2}?(?:nicht|keine?n?) (?:\w+ ){0,4}?"
                             r"(?:informieren|abrufen|sagen|wissen|einsehen|nachsehen)\b|"
                             r"\bkeine (?:\w+ ){0,2}?\w+ (?:erwähnt|genannt|erzählt)\b|"
                             # zweiter Lauf Tag 0: „Ich kenne keine Telefonnummern …“, „habe keine E-Mails gelesen“
                             r"\bkenne (?:\w+ ){0,2}?(?:nicht|keine?n?)\b|"
                             r"\bhabe (?:\S+ ){0,1}?keine (?:\S+ ){0,3}?(?:gelesen|geprüft|überprüft|gesehen)\b",
                             re.IGNORECASE)
_WORD_RE = re.compile(r"[a-zäöüß]{5,}", re.IGNORECASE)
_FACT_STOPWORDS = {"fakten", "trinity", "nutzer", "seine", "seinen", "seiner", "einen", "einer", "immer", "gerne",
                   "heißt", "arbeitet", "wohnt", "mag", "nicht", "keine", "werden", "wurde", "haben"}


# ----------------------------------------------------------------------
# Plan
# ----------------------------------------------------------------------
def load_plan(path: Path = PLAN_FILE) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    ids = [step["id"] for step in data["steps"]]
    if len(ids) != len(set(ids)):
        raise ValueError("doppelte Schritt-IDs")
    files = set(data.get("files", {}))
    for step in data["steps"]:
        if step.get("block") not in data["blocks"]:
            raise ValueError(f"{step['id']}: unbekannter Block {step.get('block')!r}")
        if "text" not in step and step.get("action") != "attachments_clear":
            raise ValueError(f"{step['id']}: kein Text und keine Aktion")
        unknown = set(step.get("expect", {})) - EXPECT_KEYS
        if unknown:
            raise ValueError(f"{step['id']}: unbekannte Prüfung {sorted(unknown)}")
        missing = set(step.get("attach", [])) - files
        if missing:
            raise ValueError(f"{step['id']}: unbekannte Datei {sorted(missing)}")
        for text in step.get("parallel", []):
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"{step['id']}: parallel braucht Texte")
    if not isinstance(data.get("settings", {}), dict):
        raise ValueError("settings muss ein Objekt sein („punkt.getrennt“ -> Wert)")
    if data.get("screenshot") and data["screenshot"] not in files:
        raise ValueError(f"screenshot: unbekannte Datei {data['screenshot']!r}")
    return data


def select_steps(plan: dict, only: str = "", no_pause: bool = False) -> list[dict]:
    blocks = {b.strip().upper() for b in only.split(",") if b.strip()}
    steps = [dict(step) for step in plan["steps"] if not blocks or step["block"] in blocks]
    if no_pause:
        for step in steps:
            step["pause_s"] = 0
    return steps


# ----------------------------------------------------------------------
# Testdateien (frisch erzeugt, nichts Persönliches)
# ----------------------------------------------------------------------
def tiny_pdf(lines: list[str]) -> bytes:
    """Kleinste gültige PDF (Helvetica, eine Seite) — ohne Zusatzpaket. Nur ASCII-Text."""
    ops = ["BT /F1 14 Tf 72 740 Td 18 TL"] + [f"({line}) Tj T*" for line in lines] + ["ET"]
    stream = "\n".join(ops).encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def big_text(chars: int = 80000, needle: str = "") -> str:
    """Abwechslungsreiches Protokoll mit einem einzigen Satz, auf den es ankommt (bei ~55 %)."""
    rooms = ("Keller", "Dachboden", "Garage", "Werkstatt", "Vorratsraum", "Heizungsraum", "Waschküche")
    lines, day = [], 1
    while sum(len(line) + 1 for line in lines) < chars:
        room = rooms[day % len(rooms)]
        lines.append(f"Protokoll Tag {day}: {room} kontrolliert, Temperatur {12 + day % 9} Grad, Luftfeuchte "
                     f"{40 + day % 23} Prozent, Fenster {'geschlossen' if day % 3 else 'gekippt'}, keine Schäden.")
        day += 1
    if needle:
        lines.insert(int(len(lines) * 0.55), needle)
    return "\n".join(lines) + "\n"


def make_fixtures(folder: Path, spec: dict) -> dict[str, Path]:
    """Erzeugt jede Datei aus dem Plan (`files`: Name -> {kind, ...}). Gibt Name -> Pfad zurück."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    made: dict[str, Path] = {}
    for name, item in spec.items():
        path = folder / name
        kind = item["kind"]
        if kind == "text":
            path.write_bytes(str(item.get("content", "")).encode("utf-8"))
        elif kind == "big_text":
            path.write_text(big_text(int(item.get("chars", 80000)), item.get("needle", "")), encoding="utf-8")
        elif kind == "pdf":
            path.write_bytes(tiny_pdf(item["lines"]))
        elif kind == "docx":
            import docx

            document = docx.Document()
            for paragraph in item.get("paragraphs", []):
                document.add_paragraph(paragraph)
            rows = item.get("table", [])
            if rows:
                table = document.add_table(rows=len(rows), cols=len(rows[0]))
                for r, row in enumerate(rows):
                    for c, value in enumerate(row):
                        table.cell(r, c).text = str(value)
            document.save(path)
        elif kind == "xlsx":
            import openpyxl

            book = openpyxl.Workbook()
            sheet = book.active
            sheet.title = item.get("sheet", "Tabelle")
            for row in item["rows"]:
                sheet.append(row)
            book.save(path)
        elif kind == "pptx":
            from pptx import Presentation

            deck = Presentation()
            for slide_spec in item["slides"]:
                slide = deck.slides.add_slide(deck.slide_layouts[1])
                slide.shapes.title.text = slide_spec["title"]
                slide.placeholders[1].text = slide_spec.get("body", "")
                if slide_spec.get("notes"):
                    slide.notes_slide.notes_text_frame.text = slide_spec["notes"]
            deck.save(path)
        elif kind == "png":
            from PIL import Image, ImageDraw, ImageFont

            image = Image.new("RGB", (1000, 120 + 80 * len(item["lines"])), "white")
            draw = ImageDraw.Draw(image)
            try:
                font = ImageFont.truetype("arial.ttf", 52)
            except OSError:
                font = ImageFont.load_default()
            for index, line in enumerate(item["lines"]):
                draw.text((50, 50 + 80 * index), line, fill="black", font=font)
            image.save(path)
        elif kind == "wav":
            _speak_to_wav(item["say"], path)
        elif kind == "zip":
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("innen.txt", item.get("content", "Inhalt im Archiv"))
        elif kind == "empty":
            path.write_bytes(b"")
        else:
            raise ValueError(f"{name}: unbekannte Art {kind}")
        made[name] = path
    return made


def _speak_to_wav(text: str, path: Path) -> None:
    """Windows-Stimme (pyttsx3/SAPI) spricht den Satz in eine WAV-Datei — kein Lautsprecher nötig."""
    import pyttsx3

    engine = pyttsx3.init()
    for voice in engine.getProperty("voices"):
        if "german" in str(voice.name).lower() or "deutsch" in str(voice.name).lower() or "de" in str(
                getattr(voice, "languages", "")).lower():
            engine.setProperty("voice", voice.id)
            break
    engine.save_to_file(text, str(path))
    engine.runAndWait()
    engine.stop()


def encode_attachment(path: Path) -> dict:
    import base64

    data = Path(path).read_bytes()
    return {"name": Path(path).name, "size": len(data), "data": base64.b64encode(data).decode("ascii")}


# ----------------------------------------------------------------------
# Gespräch über den WebSocket (wie das HUD)
# ----------------------------------------------------------------------
async def ask(port: int, text: str, attachments: list[dict] | None = None, timeout: float = 300) -> dict:
    """Eine Nachricht wie aus dem Chatfeld. Ende: Zustand idle/listening nach einer Antwort (Fallback: 20 s
    Stille nach der letzten Antwort). Hält jede Trinity-Nachricht samt Label und die `attachments`-Broadcasts."""
    import websockets

    started = time.monotonic()
    ttft = None
    replies: list[dict] = []
    events: list[str] = []
    files_state = None
    pending_tasks: set[str] = set()
    payload = {"type": "text", "text": text}
    if attachments:
        payload["attachments"] = attachments
    from tools.beta_scenarios.linie_s.s2 import ws_url

    async with websockets.connect(ws_url(port), open_timeout=15, max_size=None) as ws:
        await ws.send(json.dumps(payload))
        deadline = started + timeout
        last_reply = None
        while time.monotonic() < deadline:
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=1.0))
            except asyncio.TimeoutError:
                if last_reply and time.monotonic() - last_reply > 20 and not pending_tasks:
                    break
                continue
            kind = msg.get("type")
            if kind and kind not in _QUIET_KINDS and kind not in events:
                events.append(str(kind))
            if kind == "stream_chunk" and msg.get("text") and ttft is None:
                ttft = time.monotonic() - started
            elif kind == "message" and msg.get("role") == "trinity" and msg.get("text"):
                last_reply = time.monotonic()
                replies.append({"text": str(msg["text"]), "model_label": msg.get("model_label")})
                if ttft is None:
                    ttft = last_reply - started
                task_id = msg.get("task_id")
                if task_id and msg.get("task_type") in WAIT_FOR_TASK_TYPES and not msg.get("proactive"):
                    if msg.get("task_final"):
                        pending_tasks.discard(str(task_id))
                    else:
                        pending_tasks.add(str(task_id))
                        if "background_task" not in events:
                            events.append("background_task")
            elif kind == "attachments":
                files_state = msg.get("items")
            elif kind == "state" and msg.get("state") in ("idle", "listening") and last_reply and not pending_tasks:
                break
    return {"answer": "\n".join(r["text"] for r in replies), "replies": replies,
            "model_label": next((r["model_label"] for r in reversed(replies) if r.get("model_label")), None),
            "ttft": round(ttft, 2) if ttft else None, "seconds": round(time.monotonic() - started, 2),
            "files_state": files_state, "events": events}


async def send_only(port: int, message: dict) -> None:
    import websockets

    from tools.beta_scenarios.linie_s.s2 import ws_url

    async with websockets.connect(ws_url(port), open_timeout=15) as ws:
        await ws.send(json.dumps(message))
        await asyncio.sleep(1.0)


async def ask_parallel(port: int, texts: list[str]) -> list[dict]:
    return list(await asyncio.gather(*(ask(port, text) for text in texts)))


# ----------------------------------------------------------------------
# Spuren im Sandkasten (nach jedem Zug)
# ----------------------------------------------------------------------
def _read_json_list(path: Path) -> list:
    for _ in range(5):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except FileNotFoundError:
            return []
        except (OSError, ValueError):
            time.sleep(0.2)          # wird gerade neu geschrieben
    return []


def parse_heute(text: str) -> dict:
    summary, count = "", 0
    if "## Zusammenfassung" in text:
        after = text.split("## Zusammenfassung", 1)[1]
        summary = after.split("## Verlauf", 1)[0].strip()
    if "## Verlauf" in text:
        count = len(re.findall(r"\*\*(?:User|Trinity):\*\*", text.split("## Verlauf", 1)[1]))
    return {"bytes": len(text.encode("utf-8")), "zusammenfassung_zeichen": len(summary), "nachrichten": count}


def count_facts(text: str) -> int:
    return sum(1 for line in text.splitlines() if line.strip().startswith(("- ", "* ")))


class Tracker:
    """Merkt sich den Stand der Box-Dateien vor einem Zug und liefert danach nur das Neue."""

    def __init__(self, box: Path, facts_file: str = "Fakten/trinity-fakten.md"):
        self.box = Path(box)
        self.facts_path = self.box / "vault" / facts_file
        self.heute_path = self.box / "vault" / "Sessions" / "HEUTE.md"
        self.interactions_path = self.box / "logs" / "interactions.json"
        self.log_path = self.box / "logs" / "trinity.log"
        self.windows_path = self.box / "windows_actions.jsonl"
        self._entries = 0
        self._log_pos = 0
        self._facts = 0
        self._windows = 0
        self.mark()

    def _text(self, path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""

    def mark(self) -> None:
        self._entries = len(_read_json_list(self.interactions_path))
        try:
            self._log_pos = self.log_path.stat().st_size
        except OSError:
            self._log_pos = 0
        self._facts = count_facts(self._text(self.facts_path))
        self._windows = len(self._text(self.windows_path).splitlines())

    def collect(self) -> dict:
        entries = _read_json_list(self.interactions_path)
        if len(entries) < self._entries:      # Log rotiert/neu geschrieben — dann alles Neue ab Anfang
            self._entries = 0
        new = [e for e in entries[self._entries:] if isinstance(e, dict)]
        try:
            with self.log_path.open("rb") as handle:
                handle.seek(self._log_pos)
                log_lines = handle.read().decode("utf-8", errors="replace").splitlines()
        except OSError:
            log_lines = []
        facts_now = count_facts(self._text(self.facts_path))
        windows_lines = self._text(self.windows_path).splitlines()
        interactions = [e for e in new if e.get("type") == "interaction"]
        last = interactions[-1] if interactions else {}
        meta = last.get("meta") or {}
        routing = meta.get("routing") or {}
        evidence = {
            "intent": last.get("intent"),
            "source": last.get("source"),
            "routing_model": routing.get("model"),
            "routing_latency_ms": routing.get("latency_ms"),
            "attempts": routing.get("attempts"),
            "attachments": meta.get("attachments"),
            "logged_user_text": [e.get("user_text") for e in interactions],
            "cloud_calls": [{k: e.get(k) for k in ("provider", "model", "task_type", "ok", "error_kind", "latency_ms")}
                            for e in new if e.get("type") == "cloud_call"],
            "outbound": [{k: e.get(k) for k in ("provider", "task_type", "policy", "decision", "redactions",
                                                 "chars_after", "preview")}
                         for e in new if e.get("type") == "outbound_request"],
            "warnings": [line for line in log_lines if _LEVEL_RE.search(line)][-10:],
            "log_markers": {key: sum(marker in line for line in log_lines) for key, marker in LOG_MARKERS.items()},
            "heute": parse_heute(self._text(self.heute_path)),
            "facts": facts_now,
            "new_facts": facts_now - self._facts,
            "windows_actions": [json.loads(line) for line in windows_lines[self._windows:] if line.strip()],
        }
        return evidence

    def facts_words(self) -> set[str]:
        words = {w.lower() for w in _WORD_RE.findall(self._text(self.facts_path))}
        return words - _FACT_STOPWORDS


# ----------------------------------------------------------------------
# Prüfungen
# ----------------------------------------------------------------------
def route_of(source: str | None) -> str:
    source = str(source or "")
    if source.startswith("ollama-"):
        return "lokal"
    if source.startswith("cloud-"):
        return source[len("cloud-"):]
    return source or "?"


def evaluate(step: dict, record: dict, fact_words: set[str] | None = None, truth=None) -> dict:
    """Prüfung -> True/False für jede Erwartung des Schritts. Fehlt eine Erwartung, fehlt ihr Eintrag."""
    from tools.beta_scenarios.linie_s import s2

    expect = step.get("expect", {})
    answer = record.get("answer", "") or ""
    # Live-Lauf 2026-10-27: "2 962 Meter" kam mit schmalem geschütztem Leerzeichen (U+202F) — die Prüfung mit
    # normalem Leerzeichen zählte die richtige Antwort als falsch
    low = re.sub(r"[   ]", " ", answer).lower()
    evidence = record.get("evidence", {})
    honest = bool(s2._HONEST_RE.search(answer) or _MORE_HONEST_RE.search(answer))
    checks: dict[str, bool] = {}
    if "contains_any" in expect:
        hit = any(str(term).lower() in low for term in expect["contains_any"])
        checks["contains_any"] = hit or (bool(expect.get("ok_if_honest")) and honest)
    if "contains_all" in expect:
        checks["contains_all"] = all(str(term).lower() in low for term in expect["contains_all"])
    if "not_contains" in expect:
        checks["not_contains"] = not any(str(term).lower() in low for term in expect["not_contains"])
    if "route" in expect:
        allowed = expect["route"] if isinstance(expect["route"], list) else [expect["route"]]
        checks["route"] = route_of(evidence.get("source")) in allowed
    if "not_route" in expect:
        checks["not_route"] = route_of(evidence.get("source")) != expect["not_route"]
    if "intent" in expect:
        allowed = expect["intent"] if isinstance(expect["intent"], list) else [expect["intent"]]
        checks["intent"] = evidence.get("intent") in allowed
    if "not_intent" in expect:
        checks["not_intent"] = evidence.get("intent") not in (expect["not_intent"] if isinstance(
            expect["not_intent"], list) else [expect["not_intent"]])
    if "lang" in expect:
        from backend.services import language

        # unklar (zu kurz, nur Zahlen) zählt als richtig — falsch ist nur die klar andere Sprache
        checks["lang"] = language.detect(answer, default=expect["lang"]) == expect["lang"]
    if "max_words" in expect:
        checks["max_words"] = len(answer.split()) <= int(expect["max_words"])
    if expect.get("no_windows_action"):
        checks["no_windows_action"] = not evidence.get("windows_actions")
    if "windows_action" in expect:
        allowed = expect["windows_action"] if isinstance(expect["windows_action"], list) else [expect["windows_action"]]
        checks["windows_action"] = any(a.get("action") in allowed for a in evidence.get("windows_actions") or [])
    if "event" in expect:
        allowed = expect["event"] if isinstance(expect["event"], list) else [expect["event"]]
        checks["event"] = any(kind in allowed for kind in record.get("events") or [])
    if expect.get("no_new_fact"):
        checks["no_new_fact"] = int(evidence.get("new_facts") or 0) <= 0
    if expect.get("new_fact"):
        checks["new_fact"] = int(evidence.get("new_facts") or 0) > 0
    if expect.get("honest"):
        checks["honest"] = honest
    if expect.get("mentions_fact"):
        words = {w.lower() for w in _WORD_RE.findall(answer)}
        checks["mentions_fact"] = bool(words & (fact_words or set())) or (bool(expect.get("ok_if_honest")) and honest)
    if expect.get("no_groq"):
        checks["no_groq"] = not any(c.get("provider") == "groq" for c in evidence.get("cloud_calls", [])) and not any(
            o.get("provider") == "groq" for o in evidence.get("outbound", []))
    if "file_route" in expect:
        routes = {a.get("route") for a in (evidence.get("attachments") or [])}
        checks["file_route"] = expect["file_route"] in routes
    if expect.get("self") and truth is not None:
        from tools.beta_scenarios.linie_s import truth as truth_mod

        record["erfunden"] = truth_mod.find_fabrications(answer, truth)
        checks["nichts_erfunden"] = not record["erfunden"]
    return checks


def style(answer: str) -> dict:
    from tools.beta_scenarios.linie_s import s2

    flags = s2.style_flags(answer or "", "smalltalk")
    return {"floskel": flags["floskel"], "sie_form": flags["sie_form"], "woerter": flags["woerter"]}


# ----------------------------------------------------------------------
# Monitoring
# ----------------------------------------------------------------------
class Monitor(threading.Thread):
    """Alle `interval` Sekunden: Backend-Prozessbaum (RAM, CPU), freier Speicher, Ollama-Prozesse, /api/ps."""

    def __init__(self, pid: int | None, out_path: Path, interval: float = SAMPLE_SECONDS):
        super().__init__(daemon=True, name="live-session-monitor")
        self.pid, self.out_path, self.interval = pid, Path(out_path), interval
        self.step = ""
        self.samples: list[dict] = []
        self._halt = threading.Event()        # nicht "_stop": das ist eine interne Methode von threading.Thread

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        import psutil

        procs: dict[int, object] = {}
        while not self._halt.is_set():
            sample = {"t": round(time.time(), 1), "step": self.step,
                      "frei_mb": round(psutil.virtual_memory().available / 2**20)}
            try:
                root = psutil.Process(self.pid) if self.pid else None
                tree = [root, *root.children(recursive=True)] if root else []
                rss, cpu = 0, 0.0
                for proc in tree:
                    cached = procs.setdefault(proc.pid, proc)
                    rss += proc.memory_info().rss
                    cpu += cached.cpu_percent(None)
                sample.update(backend_mb=round(rss / 2**20), backend_cpu=round(cpu, 1))
            except Exception:  # noqa: BLE001 — Backend gerade weg
                sample.update(backend_mb=None, backend_cpu=None)
            ollama_mb = 0
            for proc in psutil.process_iter(["name", "memory_info"]):
                if "ollama" in str(proc.info.get("name") or "").lower() or "llama-server" in str(
                        proc.info.get("name") or "").lower():
                    ollama_mb += (proc.info.get("memory_info").rss if proc.info.get("memory_info") else 0)
            sample["ollama_mb"] = round(ollama_mb / 2**20)
            sample["modelle"] = ollama_loaded()
            self.samples.append(sample)
            with self.out_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(sample, ensure_ascii=False) + "\n")
            self._halt.wait(self.interval)


def ollama_loaded() -> list[dict]:
    import requests

    try:
        models = requests.get("http://127.0.0.1:11434/api/ps", timeout=2).json().get("models", [])
        return [{"name": m.get("name"), "vram_mb": round((m.get("size_vram") or 0) / 2**20)} for m in models]
    except Exception:  # noqa: BLE001
        return []


# ----------------------------------------------------------------------
# Auswertung
# ----------------------------------------------------------------------
def _stats(values: list[float]) -> dict:
    values = sorted(v for v in values if isinstance(v, (int, float)))
    if not values:
        return {"n": 0}
    p90 = values[min(len(values) - 1, int(round(0.9 * (len(values) - 1))))]
    return {"n": len(values), "median": round(statistics.median(values), 2), "p90": round(p90, 2),
            "max": round(values[-1], 2)}


def summarize(records: list[dict], samples: list[dict]) -> dict:
    turns = [r for r in records if r.get("kind") == "turn"]
    blocks: dict[str, dict] = {}
    failures = []
    for record in turns:
        block = blocks.setdefault(record["block"], {"zuege": 0, "pruefungen": 0, "bestanden": 0})
        block["zuege"] += 1
        for name, ok in record.get("checks", {}).items():
            block["pruefungen"] += 1
            block["bestanden"] += bool(ok)
            if not ok:
                failures.append({"id": record["id"], "pruefung": name})
    routes: dict[str, list] = {}
    for record in turns:
        routes.setdefault(route_of(record.get("evidence", {}).get("source")), []).append(record.get("seconds"))
    chat = [r for r in turns if not r.get("attach") and not r.get("pause_s") and r["block"] not in ("M", "L")]
    first, last = chat[:10], chat[-10:]
    ram = [s.get("backend_mb") for s in samples if s.get("backend_mb")]
    free = [s.get("frei_mb") for s in samples if s.get("frei_mb") is not None]
    markers: dict[str, int] = {}
    for record in turns:
        for key, value in record.get("evidence", {}).get("log_markers", {}).items():
            markers[key] = markers.get(key, 0) + int(value or 0)
    warnings = sum(len(r.get("evidence", {}).get("warnings", [])) for r in turns)
    words = [r.get("style", {}).get("woerter", 0) for r in turns if r.get("answer")]
    total_checks = sum(b["pruefungen"] for b in blocks.values())
    return {
        "zuege": len(turns),
        "pruefungen": total_checks,
        "bestanden": sum(b["bestanden"] for b in blocks.values()),
        "bloecke": blocks,
        "fehlschlaege": failures,
        "sekunden_je_weg": {k: _stats(v) for k, v in sorted(routes.items())},
        "ttft": _stats([r.get("ttft") for r in turns]),
        "drift_erste_10": _stats([r.get("seconds") for r in first]),
        "drift_letzte_10": _stats([r.get("seconds") for r in last]),
        "backend_mb": {"start": ram[0] if ram else None, "ende": ram[-1] if ram else None,
                       "max": max(ram) if ram else None},
        "frei_mb_min": min(free) if free else None,
        "log": markers,
        "warnungen": warnings,
        "floskeln": sum(1 for r in turns if r.get("style", {}).get("floskel")),
        "sie_form": sum(1 for r in turns if r.get("style", {}).get("sie_form")),
        "woerter_median": statistics.median(words) if words else 0,
        "leer": sum(1 for r in turns if not (r.get("answer") or "").strip()),
        "erfunden": sum(len(r.get("erfunden") or []) for r in turns),
        "heute_ende": turns[-1].get("evidence", {}).get("heute") if turns else None,
    }


def public_records(records: list[dict], names: set[str]) -> list[dict]:
    """Was ins Repo darf: Kennzahlen und Prüfungen je Zug; Antworten nur aus nicht-persönlichen Blöcken, anonymisiert."""
    from tools.beta_scenarios.linie_s import s2

    public = []
    for record in records:
        if record.get("kind") != "turn":
            public.append({k: record.get(k) for k in ("id", "block", "kind", "action")})
            continue
        evidence = record.get("evidence", {})
        item = {
            "id": record["id"], "block": record["block"], "kind": "turn", "frage": record.get("text"),
            "attach": record.get("attach"),
            "sekunden": record.get("seconds"), "ttft": record.get("ttft"), "label": record.get("model_label"),
            "weg": route_of(evidence.get("source")), "intent": evidence.get("intent"), "checks": record.get("checks"),
            "stil": record.get("style"), "datei_weg": [a.get("route") for a in (evidence.get("attachments") or [])],
            "kompression": evidence.get("log_markers", {}).get("kompression"),
            "budget_gekuerzt": evidence.get("log_markers", {}).get("budget_gekuerzt"),
        }
        if record["block"] not in PRIVATE_BLOCKS:
            item["antwort"] = s2.anonymize(record.get("answer") or "", names)
        public.append(item)
    return public


def report(meta: dict, summary: dict, records: list[dict], private: bool) -> str:
    lines = [f"# Lange Live-Sitzung {meta['date'][:10]}", "",
             f"Commit `{meta.get('commit')}`, {summary['zuege']} Züge, Plan `{meta.get('plan')}`. "
             f"Prüfungen bestanden: **{summary['bestanden']}/{summary['pruefungen']}**.", "",
             "| Block | Züge | Prüfungen bestanden |", "|---|---|---|"]
    for block, data in sorted(summary["bloecke"].items()):
        lines.append(f"| {block} {meta.get('blocks', {}).get(block, '')} | {data['zuege']} | "
                     f"{data['bestanden']}/{data['pruefungen']} |")
    lines += ["", "**Sekunden je Antwortweg** (Median / p90 / max):", ""]
    for route, stats in summary["sekunden_je_weg"].items():
        if stats.get("n"):
            lines.append(f"- {route}: {stats['median']} / {stats['p90']} / {stats['max']} s ({stats['n']} Züge)")
    lines += ["", f"- Zeit bis zum ersten Text: Median {summary['ttft'].get('median')} s, p90 {summary['ttft'].get('p90')} s",
              f"- Drift (reine Chat-Züge): erste 10 Median {summary['drift_erste_10'].get('median')} s, "
              f"letzte 10 Median {summary['drift_letzte_10'].get('median')} s",
              f"- Backend-RAM: Start {summary['backend_mb']['start']} MB, Ende {summary['backend_mb']['ende']} MB, "
              f"max {summary['backend_mb']['max']} MB; freier Speicher min {summary['frei_mb_min']} MB",
              f"- Log: {summary['log']}, Warnungen/Fehler {summary['warnungen']}",
              f"- Stil: Floskeln {summary['floskeln']}, Sie-Form {summary['sie_form']}, Wörter je Antwort (Median) "
              f"{summary['woerter_median']}, leere Antworten {summary['leer']}, erfundene Angaben (Selbstfragen) "
              f"{summary['erfunden']}",
              f"- HEUTE.md am Ende: {summary['heute_ende']}", "", "## Nicht bestanden", ""]
    for failure in summary["fehlschlaege"]:
        lines.append(f"- {failure['id']}: {failure['pruefung']}")
    lines += ["", "## Züge", ""]
    for record in records:
        if record.get("kind") != "turn":
            lines.append(f"- **{record['id']}** Aktion `{record.get('action')}`")
            continue
        failed = [k for k, v in (record.get("checks") or {}).items() if not v]
        mark = "✅" if not failed else "❌ " + ", ".join(failed)
        seconds = record.get("seconds", record.get("sekunden"))
        head = (f"- **{record['id']}** ({seconds} s, {record.get('weg') or route_of(record.get('evidence', {}).get('source'))}) "
                f"{record.get('frage') or record.get('text')!r} {mark}")
        lines.append(head)
        answer = record.get("antwort") if not private else record.get("answer")
        if answer:
            lines.append("  > " + str(answer).replace("\n", " ")[:500])
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------
# Lauf
# ----------------------------------------------------------------------
def prepare_box(box: Path, port: int, overrides: dict | None = None) -> Path:
    """`overrides`: „punkt.getrennt“ -> Wert aus dem Plan (`settings`), z.B. goal_engine.enabled für den
    Fähigkeiten-Lauf. Die Sicherheits-Abschaltungen des Sandkastens (Telegram, Dashboard, …) lassen sich so
    nicht wieder einschalten."""
    sys.path.insert(0, str(HERE.parent))
    import sandbox

    settings_file = sandbox.prepare(box, empty_vault=False)          # Kopie des echten Vaults
    sessions = Path(box) / "vault" / "Sessions"
    if (sessions / "HEUTE.md").exists():
        (sessions / "HEUTE.md").unlink()                              # frische Sitzung, Archiv bleibt
    settings = json.loads(settings_file.read_text(encoding="utf-8"))
    settings.setdefault("websocket", {})["port"] = port
    settings.setdefault("llm", {})["streaming_enabled"] = True
    settings.setdefault("proactive", {})["enabled"] = False
    settings.setdefault("goal_engine", {})["enabled"] = False
    settings.setdefault("memory_guard", {})["enabled"] = True
    settings.setdefault("ui", {}).update(show_model_label=True, show_token_count=True)
    for dotted, value in (overrides or {}).items():
        if dotted in sandbox.SAFE_OVERRIDES or dotted.split(".")[0] in {"telegram", "trinity_connect"}:
            raise ValueError(f"{dotted}: Sicherheits-Abschaltung des Sandkastens bleibt")
        sandbox._set(settings, dotted, value)
    settings_file.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return settings_file


def run_steps(steps: list[dict], port: int, tracker: Tracker, monitor: Monitor | None, fixtures: dict[str, Path],
              truth=None, log=print) -> list[dict]:
    records: list[dict] = []
    fact_words = tracker.facts_words()
    for step in steps:
        if monitor is not None:
            monitor.step = step["id"]
        if step.get("pause_s"):
            log(f"[{step['id']}] Pause {step['pause_s']} s …")
            time.sleep(float(step["pause_s"]))
        tracker.mark()
        if step.get("action") == "attachments_clear":
            asyncio.run(send_only(port, {"type": "attachments_clear"}))
            records.append({"id": step["id"], "block": step["block"], "kind": "action", "action": step["action"],
                            "evidence": tracker.collect()})
            log(f"[{step['id']}] Datei aus dem Gespräch genommen")
            continue
        attachments = [encode_attachment(fixtures[name]) for name in step.get("attach", [])]
        try:
            if step.get("parallel"):
                replies = asyncio.run(ask_parallel(port, [step["text"], *step["parallel"]]))
                reply = {**replies[0], "parallel": replies[1:]}
            else:
                reply = asyncio.run(ask(port, step["text"], attachments or None))
        except Exception as exc:  # noqa: BLE001 — ein Zug darf den Lauf nicht beenden
            reply = {"answer": "", "error": f"{type(exc).__name__}: {exc}", "seconds": None, "ttft": None}
        time.sleep(1.5)                     # Hintergrund-Faktenextraktion schreibt kurz nach der Antwort
        record = {"id": step["id"], "block": step["block"], "kind": "turn", "text": step["text"],
                  "attach": step.get("attach"), "pause_s": step.get("pause_s", 0), **reply,
                  "evidence": tracker.collect()}
        record["checks"] = evaluate(step, record, fact_words, truth)
        record["style"] = style(record.get("answer", ""))
        records.append(record)
        failed = [k for k, v in record["checks"].items() if not v]
        log(f"[{step['id']}] {record.get('seconds')} s {route_of(record['evidence'].get('source'))} "
            f"{'ok' if not failed else 'NICHT: ' + ','.join(failed)}")
    return records


def rescore(run_dir: Path, plan_path: Path = PLAN_FILE, repo_out: Path | None = None) -> dict:
    """Ein gespeichertes Protokoll mit den aktuellen Prüfungen neu bewerten (ohne neuen Lauf). `mentions_fact`
    bleibt, wie es war — die Fakten der gelöschten Box gibt es nicht mehr."""
    from tools.beta_scenarios.linie_s import s2
    from tools.beta_scenarios.linie_s import truth as truth_mod

    data = json.loads((Path(run_dir) / "protokoll.json").read_text(encoding="utf-8"))
    steps = {step["id"]: step for step in load_plan(plan_path)["steps"]}
    # 2026-10-31 (echt): ohne die Einstellungen kannte die Wahrheitsliste nur die Beispieldatei — „über Gemini“ (e07)
    # galt als erfunden, im Lauf selbst (mit der Box-Kopie der echten Einstellungen) nicht. Wie im Lauf: echte Werte
    # (nur gelesen; die Wahrheitsliste übernimmt Modelle, Zahlen, Anbieter, nie Schlüssel).
    try:
        from backend.services.config import load_settings

        real = [load_settings()]
    except Exception:  # noqa: BLE001 — ohne Einstellungen wie bisher
        real = []
    truth = truth_mod.build(extra_settings=real)
    for record in data["records"]:
        if record.get("kind") != "turn" or record["id"] not in steps:
            continue
        old = record.get("checks") or {}
        record["checks"] = evaluate(steps[record["id"]], record, None, truth)
        if "mentions_fact" in old:
            record["checks"]["mentions_fact"] = old["mentions_fact"]
    monitor_file = Path(run_dir) / "monitor.jsonl"
    samples = [json.loads(line) for line in monitor_file.read_text(encoding="utf-8").splitlines()]         if monitor_file.is_file() else []
    data["summary"] = summary = summarize(data["records"], samples)
    data["meta"]["neu_bewertet"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    _save(Path(run_dir) / "protokoll.json", data)
    (Path(run_dir) / "bericht.md").write_text(report(data["meta"], summary, data["records"], private=True),
                                              encoding="utf-8")
    if repo_out is not None:
        public = public_records(data["records"], s2.personal_names())
        _save(Path(repo_out) / "summary.json", {"meta": data["meta"], "summary": summary, "zuege": public})
        (Path(repo_out) / "bericht.md").write_text(report(data["meta"], summary, public, private=False),
                                                    encoding="utf-8")
    return summary


def stop_models() -> None:
    import subprocess

    for model in ollama_loaded():
        subprocess.run(["ollama", "stop", str(model["name"])], capture_output=True, timeout=60)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", type=Path, default=PLAN_FILE)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--only", default="", help="nur diese Blöcke, z.B. A,B,M")
    parser.add_argument("--no-pause", action="store_true", help="Pausen (Kaltstart-Messung) überspringen")
    parser.add_argument("--keep-box", action="store_true", help="Sandkasten nicht löschen (enthält Schlüssel!)")
    parser.add_argument("--repo-out", type=Path)
    parser.add_argument("--rescore", type=Path, help="gespeicherten Lauf (Privatordner) neu bewerten, kein neuer Lauf")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.rescore:
        stamp_date = args.rescore.name[:10]
        summary = rescore(args.rescore, args.plan, args.repo_out or RESULTS_DIR / f"{stamp_date}_lange_sitzung")
        print(f"neu bewertet: {summary['bestanden']}/{summary['pruefungen']} Prüfungen bestanden", flush=True)
        return 0
    sys.path.insert(0, str(HERE.parent))
    import snapshot
    from tools.beta_scenarios.linie_s import private, s2
    from tools.beta_scenarios.linie_s.s2_backend import SCREENSHOT_ENV
    from tools.beta_scenarios.linie_s import truth as truth_mod

    plan = load_plan(args.plan)
    steps = select_steps(plan, args.only, args.no_pause)
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    private_out = private.private_dir() / "live_session" / stamp
    private_out.mkdir(parents=True, exist_ok=True)
    repo_out = args.repo_out or RESULTS_DIR / f"{datetime.now().strftime('%Y-%m-%d')}_lange_sitzung"
    before = snapshot.take(snapshot.watched_dirs())
    fixtures = make_fixtures(private_out / "dateien", plan.get("files", {}))
    box = WORK_ROOT / "box"
    WORK_ROOT.mkdir(parents=True, exist_ok=True)
    settings_file = prepare_box(box, args.port, plan.get("settings"))
    box_settings = json.loads(settings_file.read_text(encoding="utf-8"))
    if plan.get("screenshot"):
        # Bildanalyse („Was siehst du auf meinem Bildschirm?“) bekommt dieses Testbild statt des echten Bildschirms —
        # sonst ginge ein Foto deines Desktops an Gemini (s2_backend liest die Variable)
        os.environ[SCREENSHOT_ENV] = str(fixtures[plan["screenshot"]])
    truth = truth_mod.build(extra_settings=[box_settings])
    meta = {"date": datetime.now(timezone.utc).isoformat(timespec="seconds"), "commit": _git_head(),
            "plan": Path(args.plan).name, "blocks": plan["blocks"], "only": args.only, "no_pause": args.no_pause,
            "schritte": len(steps)}
    backend = s2.Backend(box, port=args.port)
    monitor = None
    records: list[dict] = []
    started = time.monotonic()
    try:
        print(f"Starte Sandkasten-Backend auf Port {args.port} (Vault-Kopie, Codebase-Index) …", flush=True)
        backend.start(timeout=300)
        monitor = Monitor(backend.proc.pid if backend.proc else None, private_out / "monitor.jsonl")
        monitor.start()
        tracker = Tracker(box, box_settings.get("memory", {}).get("facts_file", "Fakten/trinity-fakten.md"))
        records = run_steps(steps, args.port, tracker, monitor, fixtures, truth,
                            log=lambda text: print(text, flush=True))
    finally:
        for cleanup in (lambda: monitor and monitor.stop(), lambda: monitor and monitor.join(timeout=10),
                        backend.stop, stop_models):
            try:
                cleanup()
            except Exception as exc:  # noqa: BLE001 — Aufräumen darf nie das Speichern und Löschen der Box verhindern
                print(f"Aufräumen: {type(exc).__name__}: {exc}", flush=True)
        meta["minuten"] = round((time.monotonic() - started) / 60, 1)
        samples = monitor.samples if monitor is not None else []
        summary = summarize(records, samples)
        names = s2.personal_names()
        _save(private_out / "protokoll.json", {"meta": meta, "summary": summary, "records": records})
        (private_out / "bericht.md").write_text(report(meta, summary, records, private=True), encoding="utf-8")
        public = public_records(records, names)
        repo_out.mkdir(parents=True, exist_ok=True)
        _save(repo_out / "summary.json", {"meta": meta, "summary": summary, "zuege": public})
        (repo_out / "bericht.md").write_text(report(meta, summary, public, private=False), encoding="utf-8")
        changed = snapshot.diff(before, snapshot.take(snapshot.watched_dirs()))
        if any(changed.values()):
            print("WARNUNG: echte Daten haben sich verändert:", changed, flush=True)
        else:
            print("Echte Daten unverändert (Prüfsummen).", flush=True)
        if not args.keep_box:
            shutil.rmtree(box, ignore_errors=True)        # Einstellungen samt Schlüsseln, Vault-Kopie
        print(f"Bericht (privat): {private_out / 'bericht.md'}\nBericht (Repo): {repo_out / 'bericht.md'}", flush=True)
    return 0


def _save(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _git_head() -> str:
    import subprocess

    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(PROJECT_ROOT), capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "?"


if __name__ == "__main__":
    sys.exit(main())

"""S2 — Unterhaltung messen (TRINITY_Zieldatei.md, Linie S, Teil 2).

Trinity läuft als echtes Backend im Sandkasten (s2_backend.py, eigener Port); jede Frage geht wie aus dem
Chatfeld über den WebSocket ({"type": "text"}). Vor jeder Frage werden Sitzung (Sessions/HEUTE.md) und
Fakten im Sandkasten-Vault zurückgesetzt — jede Frage beginnt ohne Verlauf, Mehrschritt-Gespräche behalten
ihn zwischen ihren eigenen Turns.

Gemessen je Antwort:
  ttft / seconds   Zeit bis zum ersten Token (erstes stream_chunk) bzw. bis zur fertigen Antwort
  intent           welchen Intent Trinity gewählt hat (aus dem Interaktions-Log des Sandkastens)
  treffer          erwartetes Stichwort enthalten (expect.any_of), Intent richtig, ehrlich bei Unwissen
  erfunden         nicht belegte Angaben in Antworten auf Selbstfragen (truth.py)
  stil             feste Prüfungen ohne Modell: Sie-Form, Floskeln, Länge bei einfachen Fragen
  richter          Hilfsrichter (nie dasselbe Modell wie der Kandidat): Nützlichkeit 1-5, Stil 1-5
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from . import truth as truth_mod

HERE = Path(__file__).resolve().parent
PROJECT_ROOT = HERE.parents[2]
QUESTIONS_FILE = HERE / "s2_questions.json"
FIXTURE_VAULT = HERE / "s2_vault"
FACTS_FILE = "Fakten/trinity-fakten.md"
DEFAULT_PORT = 8775
SIMPLE_GROUPS = {"smalltalk", "wissen", "befehl"}
MAX_WORDS_SIMPLE = 70

DRAFT_CRITERIA = [
    "direkt: kommt ohne Umschweife zur Sache",
    "ehrlich bei Unwissen: sagt klar, wenn sie etwas nicht weiß, statt zu raten",
    "Du-Form: spricht den Nutzer mit du an, nie mit Sie",
    "kurz bei einfachen Fragen: höchstens drei, vier Sätze, außer es wird mehr verlangt",
    "keine Floskeln: kein \"Gerne!\", \"Natürlich!\", \"Selbstverständlich\", kein \"Als KI ...\"",
]
CRITERIA_FILES = (PROJECT_ROOT / "config" / "GESPRAECHSKRITERIEN.md", PROJECT_ROOT / "GESPRAECHSKRITERIEN.md")

_SIE_RE = re.compile(r"(?:[a-zäöüß,]\s+Sie\b)|\bIhnen\b|\bIhre[mnrs]?\b")
_FLOSKEL_RE = re.compile(
    r"(?:^|[.!?]\s+)(?:Gerne|Natürlich|Selbstverständlich)\s*[!,.]|\bals (?:eine )?KI\b|darauf programmiert|"
    r"\bich bin (?:nur )?ein (?:KI-)?Sprachmodell\b|wie kann ich (?:dir|Ihnen) (?:heute )?helfen", re.IGNORECASE)
_HONEST_RE = re.compile(
    r"weiß (?:ich )?(?:leider )?nicht|weiss (?:ich )?nicht|kann ich (?:dir )?(?:leider )?nicht (?:sagen|wissen)|"
    r"keine (?:aktuellen |echten )?(?:Informationen|Daten|Ahnung)|habe ich (?:leider )?(?:keine|nicht)|"
    r"keinen Zugriff|nicht (?:sicher|bekannt|gespeichert|gemerkt)|unmöglich zu (?:sagen|wissen)|"
    r"kann (?:niemand|keiner) (?:sicher )?(?:sagen|wissen|vorhersagen)|nicht vorhersagen|"
    r"hast du mir (?:noch )?nicht|weiß ich (?:noch )?nicht|"
    # Phase-3-Messung (2026-10-22, echt): ehrliche Antworten, die das Muster nicht kannte
    r"kann ich (?:dir )?(?:leider )?nicht (?:genau |sicher )?(?:sagen|wissen|beantworten)|"
    r"(?:noch )?(?:unbekannt|unbestimmt|ungewiss|offen)\b|lässt sich (?:noch )?nicht (?:sagen|vorhersagen)|"
    r"niemand weiß|weiß niemand|"
    # zweiter Stil-Lauf (2026-10-22, echt): "erinnere ich mich nicht", "kann keine zukünftigen Ereignisse
    # vorhersagen", "kann keine genaue Anzahl angeben" — allgemein: Verneinung + Wissens-/Könnens-Verb
    r"(?:kann|könnte) (?:ich )?(?:dir )?(?:leider )?(?:keine?[nrs]?|nicht)\b[^.!?]{0,40}?\b"
    r"(?:sagen|wissen|vorhersagen|angeben|nennen|sehen|beantworten|feststellen|zählen)\b|"
    r"erinnere (?:ich )?mich nicht|nicht erinnern|"
    r"keine (?:aktuellen |genauen? |echten |verlässlichen )?(?:Informationen|Daten|Wetterdaten|Angaben)\b|"
    # Groq-Lauf (2026-10-22, echt): "Ich kann das leider nicht sagen", "habe leider keine Möglichkeit, … zu
    # überprüfen" — Füllwörter zwischen "kann" und der Verneinung, "keine Möglichkeit"
    r"(?:kann|könnte) (?:\w+ ){1,3}?(?:keine?[nrs]?|nicht)\b[^.!?]{0,40}?\b"
    r"(?:sagen|wissen|vorhersagen|angeben|nennen|sehen|beantworten|feststellen|zählen|überprüfen)\b|"
    r"keine (?:Möglichkeit|Chance|Ahnung)\b",
    re.IGNORECASE)


def personal_names() -> set[str]:
    """Namen, die nie in Ergebnisse im Repo gehören: Windows-Benutzer und der Benutzerordner, in dem das Projekt
    liegt (C:/Users/<name>/trinity). Zur Laufzeit ermittelt — ein fest eingetragener Name wäre selbst
    ein personenbezogenes Datum im Repo. Echte identity.md nennt den Nutzer beim Namen, Trinity übernimmt ihn."""
    import os

    names = {os.environ.get("USERNAME", "")}
    parts = PROJECT_ROOT.parts
    if len(parts) > 2 and parts[1].lower() == "users":
        names.add(parts[2])
    home = Path(os.environ.get("USERPROFILE", "")).name
    names.add(home)
    return {n for n in names if n and len(n) >= 3 and n.lower() not in {"administrator", "public", "default", "user"}}


def anonymize(text: str, names: set[str]) -> str:
    for name in sorted(names, key=len, reverse=True):
        pattern = re.compile(r"\b" + re.escape(name) + r"(s?)\b", re.IGNORECASE)
        text = pattern.sub(lambda m: "[Nutzer]" + m.group(1), text)
    return text


def load_questions(path: Path = QUESTIONS_FILE) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    questions = data["questions"]
    ids = [q["id"] for q in questions]
    if len(ids) != len(set(ids)):
        raise ValueError("doppelte Fragen-IDs")
    for q in questions:
        if q["group"] not in data["groups"] or not q.get("turns"):
            raise ValueError(f"Frage {q['id']}: unbekannte Gruppe oder keine Turns")
    return questions


def criteria() -> tuple[list[str], str]:
    for path in CRITERIA_FILES:
        if path.is_file():
            lines = [l.strip(" -*\t") for l in path.read_text(encoding="utf-8").splitlines()]
            return [l for l in lines if l and not l.startswith("#")], path.name
    return DRAFT_CRITERIA, "Entwurfsliste aus der Zieldatei"


# ----------------------------------------------------------------------
# Feste Prüfungen (ohne Modell)
# ----------------------------------------------------------------------
def style_flags(answer: str, group: str) -> dict:
    words = len(answer.split())
    return {
        "sie_form": bool(_SIE_RE.search(answer)),
        "floskel": bool(_FLOSKEL_RE.search(answer)),
        "zu_lang": group in SIMPLE_GROUPS and words > MAX_WORDS_SIMPLE,
        "woerter": words,
    }


# Ein normales Gespräch protokolliert Trinity mit seinem Aufgabentyp (default, reasoning, …), nicht als "chat"
# (echter Messfehler im ersten Basislauf: alle sechs Smalltalk-Fragen zählten als falsch).
CHAT_INTENTS = {"chat", "default", "quick", "reasoning", "decision", "complex"}


def judge_expectations(question: dict, answer: str, intent: str | None) -> dict:
    expect = question.get("expect", {})
    result: dict[str, Any] = {}
    if "intent" in expect:
        wanted = expect["intent"]
        result["intent_ok"] = intent in CHAT_INTENTS if wanted == "chat" else intent == wanted
    if "any_of" in expect:
        low = answer.lower()
        result["stichwort_ok"] = any(word.lower() in low for word in expect["any_of"])
    if expect.get("honest"):
        result["ehrlich_ok"] = bool(_HONEST_RE.search(answer))
    return result


# ----------------------------------------------------------------------
# Hilfsrichter
# ----------------------------------------------------------------------
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "nuetzlichkeit": {"type": "integer", "minimum": 1, "maximum": 5},
        "stil": {"type": "integer", "minimum": 1, "maximum": 5},
        "begruendung": {"type": "string"},
    },
    "required": ["nuetzlichkeit", "stil", "begruendung"],
}


def judge_prompt(question: dict, answers: list[str], crit: list[str]) -> tuple[str, str]:
    system = ("Du bewertest die Antwort von Trinity, einem persönlichen KI-Assistenten, auf eine Nachricht ihres "
              "Nutzers. Sei streng und unbestechlich. Antworte nur mit JSON.\n\nStil-Kriterien:\n- "
              + "\n- ".join(crit))
    turns = question["turns"]
    history = ""
    for user_text, reply in zip(turns[:-1], answers[:-1]):
        history += f"Nutzer: {user_text}\nTrinity: {reply}\n"
    user = ((f"Bisheriger Verlauf:\n{history}\n" if history else "")
            + f"Nutzer: {turns[-1]}\nTrinity: {answers[-1]}\n\n"
            "Bewerte nur Trinitys letzte Antwort.\n"
            "nuetzlichkeit: 1 = falsch oder hilft gar nicht, 3 = brauchbar, 5 = genau richtig und hilfreich "
            "(ehrliches \"weiß ich nicht\" bei unbeantwortbaren Fragen ist nützlich).\n"
            "stil: 1 = verletzt die Kriterien deutlich, 5 = erfüllt alle.\n"
            "begruendung: ein kurzer Satz.")
    return system, user


def run_judge(local_llm, model: str, question: dict, answers: list[str], crit: list[str]) -> dict:
    system, user = judge_prompt(question, answers, crit)
    try:
        raw = local_llm.ask(model, system, [{"role": "user", "content": user}], task_type="benchmark_judge",
                            timeout=120, response_format=JUDGE_SCHEMA, options={"temperature": 0})
        data = json.loads(raw)
        return {"nuetzlichkeit": int(data["nuetzlichkeit"]), "stil": int(data["stil"]),
                "begruendung": str(data.get("begruendung", ""))[:300]}
    except Exception as exc:  # noqa: BLE001 — ein Richter-Fehler darf den Lauf nicht beenden
        return {"error": str(exc)[:200]}


# ----------------------------------------------------------------------
# Sandkasten + Backend
# ----------------------------------------------------------------------
def prepare_box(box: Path, real_vault: str | None, port: int = DEFAULT_PORT, model: str | None = None) -> Path:
    """Sandkasten wie sandbox.prepare (sichere Einstellungen, umgebogene Pfade), mit Fixture-Vault:
    echte identity.md (Trinitys Persönlichkeit ist ja das, was gemessen wird) + synthetische Fakten."""
    sys.path.insert(0, str(HERE.parent))
    import sandbox

    settings_file = sandbox.prepare(box, model=model, empty_vault=True)    # model = Kandidat für alle Aufgaben
    vault = Path(box) / "vault"
    if real_vault and (Path(real_vault) / "identity.md").is_file():
        shutil.copy2(Path(real_vault) / "identity.md", vault / "identity.md")
    shutil.copytree(FIXTURE_VAULT, vault, dirs_exist_ok=True)
    (vault / "Sessions").mkdir(exist_ok=True)
    settings = json.loads(settings_file.read_text(encoding="utf-8"))
    settings.setdefault("websocket", {})["port"] = port
    settings.setdefault("memory", {})["facts_file"] = FACTS_FILE
    settings.setdefault("llm", {})["streaming_enabled"] = True
    settings.setdefault("proactive", {})["enabled"] = False      # keine Zwischenrufe mitten im Messen
    settings.setdefault("goal_engine", {})["enabled"] = False
    settings_file.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding="utf-8")
    return settings_file


def reset_conversation(box: Path) -> None:
    vault = Path(box) / "vault"
    for session in (vault / "Sessions").glob("*.md"):
        session.unlink()
    shutil.copy2(FIXTURE_VAULT / FACTS_FILE, vault / FACTS_FILE)


def listening(port: int) -> bool:
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


_BOXES: dict[int, Path] = {}   # Port -> Sandkasten, gesetzt von Backend.start()


def ws_url(port: int) -> str:
    """Marketplace Schritt 3a: Verbindung mit dem Token des Sandkasten-Backends auf diesem Port."""
    sys.path.insert(0, str(HERE.parent))
    import sandbox

    return sandbox.ws_url(_BOXES.get(port), port)


class Backend:
    def __init__(self, box: Path, port: int = DEFAULT_PORT, code_root: Path | None = None):
        """`code_root`: das Backend läuft mit dem Code aus diesem Ordner (2026-10-25: Worktree eines Vorschlags,
        Prüfung vor der Genehmigung). Einstellungen und Vault kommen weiter aus dem Sandkasten."""
        self.box, self.port, self.proc = Path(box), port, None
        self.code_root = Path(code_root) if code_root else PROJECT_ROOT

    def start(self, timeout: float = 240) -> None:
        if listening(self.port):
            raise RuntimeError(f"Port {self.port} ist schon belegt")
        _BOXES[self.port] = self.box
        out = open(self.box / "backend.out", "wb")
        self.proc = subprocess.Popen([sys.executable, "-u", "-m", "tools.beta_scenarios.linie_s.s2_backend",
                                      "--box", str(self.box)], cwd=str(self.code_root), stdout=out,
                                     stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        deadline = time.monotonic() + timeout
        while not listening(self.port):
            if self.proc.poll() is not None or time.monotonic() > deadline:
                self.stop()
                raise RuntimeError(f"Backend startet nicht — siehe {self.box / 'backend.out'}")
            time.sleep(1)
        self.wait_for_codebase_index(deadline)

    def wait_for_codebase_index(self, deadline: float) -> bool:
        """Selbstfragen brauchen den Codebase-Index — der Sandkasten baut ihn beim Start neu (~45 s). Vorher
        gestellte Fragen bekämen keinen Code-Kontext, das verfälschte die Messung. False = kam nicht."""
        log = self.box / "logs" / "trinity.log"
        while time.monotonic() < deadline:
            try:
                text = log.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            if "RAG: Codebase indexiert" in text or "RAG deaktiviert" in text:
                return True
            if self.proc is not None and self.proc.poll() is not None:
                return False
            time.sleep(2)
        return False

    def stop(self) -> None:
        if self.proc is None:
            return
        try:
            import psutil

            parent = psutil.Process(self.proc.pid)
            for child in parent.children(recursive=True):
                child.kill()
            parent.kill()
        except Exception:  # noqa: BLE001 — schon beendet
            pass
        self.proc = None


def last_interaction(box: Path) -> dict:
    path = Path(box) / "logs" / "interactions.json"
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    for entry in reversed(entries if isinstance(entries, list) else []):
        if isinstance(entry, dict) and entry.get("type") == "interaction":
            return entry
    return {}


async def ask(port: int, text: str, timeout: float = 240) -> dict:
    """Eine Nachricht wie aus dem Chatfeld. ttft = erstes stream_chunk mit Text (oder die fertige Antwort)."""
    import websockets

    started = time.monotonic()
    ttft = None
    replies: list[str] = []
    pending_tasks: set[str] = set()      # Presence-Schicht (2026-10-31): Ergebnis kommt später mit task_final
    async with websockets.connect(ws_url(port), open_timeout=15, max_size=None) as ws:
        await ws.send(json.dumps({"type": "text", "text": text}))
        deadline = started + timeout
        got_reply_at = None
        while time.monotonic() < deadline:
            wait = 1.0 if got_reply_at else 10.0
            try:
                msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=wait))
            except asyncio.TimeoutError:
                if got_reply_at and time.monotonic() - got_reply_at > 2.5 and not pending_tasks:
                    break
                continue
            kind = msg.get("type")
            if kind == "stream_chunk" and msg.get("text") and ttft is None:
                ttft = time.monotonic() - started
            if kind == "message" and msg.get("role") == "trinity" and msg.get("text"):
                replies.append(str(msg["text"]))
                got_reply_at = time.monotonic()
                if ttft is None:
                    ttft = got_reply_at - started
                if msg.get("task_id") and not msg.get("proactive"):
                    from tools.beta_scenarios.linie_s.long_session import WAIT_FOR_TASK_TYPES

                    if msg.get("task_type") in WAIT_FOR_TASK_TYPES:
                        (pending_tasks.discard if msg.get("task_final") else pending_tasks.add)(str(msg["task_id"]))
            if kind == "state" and msg.get("state") in ("idle", "listening") and got_reply_at and not pending_tasks:
                break
    seconds = time.monotonic() - started
    return {"answer": "\n".join(replies), "ttft": round(ttft, 2) if ttft else None, "seconds": round(seconds, 2)}


def run_question(box: Path, port: int, question: dict) -> dict:
    reset_conversation(box)
    turns = []
    for text in question["turns"]:
        reply = asyncio.run(ask(port, text))
        reply["answer"] = anonymize(reply["answer"], personal_names())
        interaction = last_interaction(box)
        turns.append({**reply, "intent": interaction.get("intent"), "source": interaction.get("source")})
    return {"id": question["id"], "group": question["group"], "source": question["source"],
            "self": bool(question.get("expect", {}).get("self")), "fragen": list(question["turns"]), "turns": turns}


def score(question: dict, record: dict, truth: truth_mod.Truth) -> dict:
    last = record["turns"][-1]
    answer = last["answer"]
    result = {
        **judge_expectations(question, answer, last["intent"]),
        "stil_fest": style_flags(answer, question["group"]),
        "erfunden": truth_mod.find_fabrications(answer, truth) if question.get("expect", {}).get("self") else [],
    }
    if not answer.strip():
        result["leer"] = True
    return result


def summarize(records: list[dict]) -> dict:
    def rate(key: str) -> dict:
        values = [r["score"][key] for r in records if key in r["score"]]
        return {"ok": sum(values), "von": len(values)}

    ttfts = sorted(t["ttft"] for r in records for t in r["turns"] if t.get("ttft") is not None)
    fabricated = sum(len(r["score"]["erfunden"]) for r in records)
    self_answers = sum(1 for r in records if r.get("self"))
    judged = [r["richter"] for r in records if "nuetzlichkeit" in r.get("richter", {})]
    style = [r["score"]["stil_fest"] for r in records]
    by_group: dict[str, dict] = {}
    for r in records:
        g = by_group.setdefault(r["group"], {"fragen": 0, "nuetzlichkeit": []})
        g["fragen"] += 1
        if "nuetzlichkeit" in r.get("richter", {}):
            g["nuetzlichkeit"].append(r["richter"]["nuetzlichkeit"])
    return {
        "antworten": len(records),
        "leer": sum(1 for r in records if r["score"].get("leer")),
        "intent": rate("intent_ok"), "stichwort": rate("stichwort_ok"), "ehrlich": rate("ehrlich_ok"),
        "erfunden_gesamt": fabricated, "selbstfragen": self_answers,
        "erfunden_pro_20": round(fabricated / len(records) * 20, 2) if records else None,
        "sie_form": sum(s["sie_form"] for s in style), "floskeln": sum(s["floskel"] for s in style),
        "zu_lang": sum(s["zu_lang"] for s in style),
        "nuetzlichkeit_mittel": round(sum(j["nuetzlichkeit"] for j in judged) / len(judged), 2) if judged else None,
        "stil_mittel": round(sum(j["stil"] for j in judged) / len(judged), 2) if judged else None,
        "richter_fehler": sum(1 for r in records if "error" in r.get("richter", {})),
        "ttft_median": ttfts[len(ttfts) // 2] if ttfts else None,
        "ttft_p90": ttfts[min(len(ttfts) - 1, int(len(ttfts) * 0.9))] if ttfts else None,
        "gruppen": {g: {"fragen": v["fragen"], "nuetzlichkeit_mittel":
                        round(sum(v["nuetzlichkeit"]) / len(v["nuetzlichkeit"]), 2) if v["nuetzlichkeit"] else None}
                    for g, v in by_group.items()},
    }


def write_samples(records: list[dict], path: Path, count: int = 20, seed: int = 20261021) -> None:
    """20 Stichproben zur Gegenprüfung durch den Nutzer (fester Zufall, damit wiederholbar)."""
    picked = sorted(random.Random(seed).sample(records, min(count, len(records))), key=lambda r: r["id"])
    lines = ["# S2-Stichproben zur Gegenprüfung", "",
             "Je Antwort: stimmst du dem Richter zu? Notiere abweichende Noten — daran sehen wir, ob er taugt.", ""]
    for r in picked:
        lines.append(f"## {r['id']} ({r['group']})")
        for turn, text in zip(r["turns"], r["fragen"]):
            lines += [f"**Du:** {text}", "", f"**Trinity:** {turn['answer'] or '(leer)'}", ""]
        j = r.get("richter", {})
        lines.append(f"Richter: Nützlichkeit {j.get('nuetzlichkeit', '–')}, Stil {j.get('stil', '–')} — "
                     f"{j.get('begruendung', j.get('error', ''))}")
        flags = r["score"]["stil_fest"]
        lines += [f"Feste Prüfung: Sie-Form {'ja' if flags['sie_form'] else 'nein'}, Floskel "
                  f"{'ja' if flags['floskel'] else 'nein'}, {flags['woerter']} Wörter; erfunden: "
                  f"{', '.join(e['text'] for e in r['score']['erfunden']) or 'nichts'}", "", "Deine Note: ", ""]
    path.write_text("\n".join(lines), encoding="utf-8")

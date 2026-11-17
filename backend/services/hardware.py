"""Hardware-Erkennung und Modell-Empfehlung (Zieldatei 7.1 Kriterium 6, Regel ①: vorhandene Hardware erkennen und
Eignung einschätzen — keine eigene Hardware).

GPU und Grafikspeicher aus der Windows-Registry (Klasse Display; WMI deckelt AdapterRAM bei 4 GB), Arbeitsspeicher über
GlobalMemoryStatusEx, installierte Modelle über Ollama. Daraus eine Empfehlung: welche lokalen Modelle passen, welches
Betriebsmodell sinnvoll ist (Standard Lokal, ohne passende GPU der API-Betrieb, Zieldatei 1.1).

Herunterladen (ollama pull) nur auf Knopfdruck. Seit 2026-11-17 (Nutzer-Auftrag) jedes Ollama-Modell: CATALOG ist nur
eine Auswahl-Liste mit Größen, ein freier Name wird lediglich auf eine gültige Form geprüft (valid_model_name).
Kein Absturz ohne Windows, ohne GPU oder ohne Ollama (Regel 10).
"""
from __future__ import annotations

import ctypes
import json
import logging
import os
import re
import shutil
import sys
import threading
from pathlib import Path
from typing import Any, Callable

logger = logging.getLogger("trinity.hardware")

# Modell -> (Download in GB, Zweck). Nur diese darf das Setup laden (Zielmodelle der Architektur + ein kleines).
RECOMMENDABLE = {
    "qwen2.5:7b": (4.7, "Hauptmodell: Gespräch, Entscheidungen, Code im Chat"),
    "llama3.1:8b": (4.9, "Rückfallmodell und zweite Meinung"),
    "qwen2.5:3b": (1.9, "kleines Modell für schwache Grafikkarten oder nur Prozessor"),
    "qwen3:4b-instruct-2507-q4_K_M": (2.5, "kleines Modell für schwache Grafikkarten oder nur Prozessor (Apache-2.0)"),
    # 2026-11-11 (Vorschlag 3 der Bestandsaufnahme, Zieldatei 5.6): Bild-Analyse lokal statt Gemini. Nur auf
    # Knopfdruck im Models-Panel, recommend() schlägt es nie vor.
    "llava:13b": (8.0, "Bild-Analyse lokal (älter, gemessen schwach)"),
    # 2026-11-11: gemessen 3/3 gegen 1/3 bei llava:13b (STATUS.md) — die Empfehlung für Bilder
    "qwen3-vl:8b": (6.2, "Bild-Analyse lokal: Bilder und Screenshots bleiben auf diesem PC"),
    # 2026-11-11 (eigenes Gedächtnis, vector_store.py): Code-Wissen und Langzeit-Erinnerung statt chromadb/MiniLM
    "qwen3-embedding:0.6b": (0.6, "Gedächtnis-Suche lokal: Code-Wissen und Erinnerung an frühere Tage"),
}
# 2026-11-17 (1.0, Schritt 4): qwen2.5:3b steht unter der Qwen Research License (nur nicht kommerziell). Mit
# hardware.small_model: "qwen3:4b-instruct-2507-q4_K_M" empfiehlt das Setup die Apache-2.0-Alternative; Standard
# bleibt, bis die Lizenz von Trinity entschieden ist. Bewusst die Instruct-Variante: `qwen3:4b` ist bei Ollama die
# Thinking-2507-Variante, sie ignoriert think=false und schreibt englisches Nachdenken in die Antwort (gemessen auf
# dem Prozessor Median 29.7 s statt 2.2 s).
SMALL_MODELS = ("qwen2.5:3b", "qwen3:4b-instruct-2507-q4_K_M")
# 2026-11-17 (Nutzer-Auftrag: alle Ollama-Modelle laden und zuweisen): gängige Modelle aus ollama.com/library zur
# Auswahl in Setup und Models-Panel. Größe = ungefährer Download der Standard-Variante, nur für den Hinweis „passt
# wohl nicht in den Grafikspeicher“. Jedes andere Modell geht über das freie Namensfeld. Die Liste steht in
# model_catalog.json, nicht im Code: die Erfunden-Prüfung der Linie S zählt Modellnamen im Code als „benutzt“.
def _load_catalog() -> dict[str, tuple[float, str]]:
    try:
        raw = json.loads(Path(__file__).with_name("model_catalog.json").read_text(encoding="utf-8"))
        return {n: (float(v[0]), str(v[1])) for n, v in raw.items() if not n.startswith("_")}
    except (OSError, ValueError, TypeError, IndexError, AttributeError) as exc:
        logger.warning("Modell-Katalog nicht lesbar (%s) — nur die empfohlenen Modelle", exc)
        return {}


CATALOG = {**RECOMMENDABLE, **_load_catalog()}
# Ollama-Namen: optional Host/Namensraum (z. B. hf.co/nutzer/repo), Name, optional :Tag
_MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*(/[A-Za-z0-9][A-Za-z0-9._-]*){0,2}(:[A-Za-z0-9][A-Za-z0-9._-]*)?")
_DISPLAY_CLASS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
_IGNORED_GPUS = ("microsoft basic", "remote display", "parsec", "virtual", "citrix", "meta virtual")


def _gpus() -> list[dict[str, Any]]:
    if sys.platform != "win32":
        return []
    import winreg

    found = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _DISPLAY_CLASS)
    except OSError:
        return []
    index = 0
    while True:
        try:
            sub = winreg.EnumKey(root, index)
        except OSError:
            break
        index += 1
        if not sub.isdigit():
            continue
        try:
            key = winreg.OpenKey(root, sub)
            name = str(winreg.QueryValueEx(key, "DriverDesc")[0])
        except OSError:
            continue
        memory = None
        for value_name in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
            try:
                raw = winreg.QueryValueEx(key, value_name)[0]
            except OSError:
                continue
            memory = int.from_bytes(raw, "little") if isinstance(raw, bytes) else int(raw)
            break
        if any(word in name.lower() for word in _IGNORED_GPUS):
            continue
        found.append({"name": name, "vram_gb": round(memory / 2**30, 1) if memory else None})
    return found


def _ram_gb() -> float | None:
    if sys.platform != "win32":
        return None

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    try:
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
    except (OSError, AttributeError):
        return None
    return round(status.ullTotalPhys / 2**30, 1)


_pdh: tuple | None = None   # (Abfrage, GPU-Zähler, VRAM-Zähler) bleibt offen: Raten brauchen zwei Messpunkte
_pdh_failed = False


def _gpu_load() -> dict[str, Any]:
    """GPU-Auslastung (3D-Engines, in %) und belegter Grafikspeicher über Windows-Leistungsindikatoren. Ohne Windows,
    pywin32 oder Indikatoren None; der erste Aufruf liefert für die GPU None (noch kein zweiter Messpunkt)."""
    global _pdh, _pdh_failed
    if sys.platform != "win32" or _pdh_failed:
        return {"gpu": None, "vram_used_gb": None}
    try:
        import win32pdh

        first = _pdh is None
        if first:
            query = win32pdh.OpenQuery()
            _pdh = (query,
                    win32pdh.AddEnglishCounter(query, r"\GPU Engine(*engtype_3D)\Utilization Percentage"),
                    win32pdh.AddEnglishCounter(query, r"\GPU Adapter Memory(*)\Dedicated Usage"))
        query, gpu_counter, vram_counter = _pdh
        win32pdh.CollectQueryData(query)
        vram = win32pdh.GetFormattedCounterArray(vram_counter, win32pdh.PDH_FMT_LARGE)
        used = round(max(vram.values(), default=0) / 2**30, 1) if vram else None
        if first:
            return {"gpu": None, "vram_used_gb": used}
        engines = win32pdh.GetFormattedCounterArray(gpu_counter, win32pdh.PDH_FMT_DOUBLE)
        return {"gpu": min(100, round(sum(engines.values()))), "vram_used_gb": used}
    except Exception as exc:  # noqa: BLE001 — Regel 10: ohne Indikatoren eben ohne GPU-Werte
        logger.debug("GPU-Auslastung nicht lesbar: %s", exc)
        _pdh_failed = _pdh is None   # nur aufgeben, wenn schon das Einrichten scheitert
        return {"gpu": None, "vram_used_gb": None}


def load() -> dict[str, Any]:
    """Aktuelle Auslastung für die Übersicht (OE-17): CPU und RAM über psutil, GPU über Windows-Leistungsindikatoren.
    Alles wird nur auf diesem PC gelesen und nie gespeichert. Unbekannte Werte sind None."""
    out: dict[str, Any] = {"cpu": None, "ram": None, "ram_used_gb": None, "ram_total_gb": None}
    try:
        import psutil

        out["cpu"] = round(psutil.cpu_percent(interval=None))
        mem = psutil.virtual_memory()
        out.update(ram=round(mem.percent), ram_used_gb=round(mem.used / 2**30, 1),
                   ram_total_gb=round(mem.total / 2**30, 1))
    except Exception as exc:  # noqa: BLE001
        logger.debug("CPU/RAM nicht lesbar: %s", exc)
    out.update(_gpu_load())
    return out


DISK_RESERVE_GB = 2.0   # Platz, der nach einem Download frei bleiben soll (Windows, Vault, Protokolle)


def _disk_free_gb(path: str | Path | None = None) -> float | None:
    """Freier Platz auf dem Laufwerk, auf das Ollama Modelle lädt (Zieldatei 27.1 Punkt 2): OLLAMA_MODELS, sonst
    ~/.ollama/models. Fehlt der Ordner noch, zählt der nächste vorhandene Elternordner; nicht lesbar: None (Regel 10)."""
    target = Path(path or os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")
    existing = next((p for p in (target, *target.parents) if p.exists()), None)
    try:
        return round(shutil.disk_usage(existing).free / 2**30, 1) if existing else None
    except OSError:
        return None


def detect(installed_models: list[str] | None = None) -> dict[str, Any]:
    gpus = _gpus()
    best = max((g["vram_gb"] or 0 for g in gpus), default=0)
    return {"gpus": gpus, "vram_gb": best or None, "ram_gb": _ram_gb(), "installed": list(installed_models or []),
            "disk_free_gb": _disk_free_gb()}


def no_space(size_gb: float, info: dict[str, Any]) -> bool:
    """Download passt nicht mehr auf die Platte (mit Reserve); freier Platz unbekannt: nie."""
    free = info.get("disk_free_gb")
    return free is not None and size_gb + DISK_RESERVE_GB > free


def recommend(info: dict[str, Any], small_model: str = SMALL_MODELS[0]) -> dict[str, Any]:
    """Empfehlung aus erkannter Hardware. Schwellen: zwei 7-8B-Modelle gleichzeitig ab ~12 GB Grafikspeicher, eins ab
    ~6 GB; darunter das kleine Modell oder API-Betrieb. Eine Empfehlung, keine Entscheidung — der Nutzer wählt."""
    vram, ram = info.get("vram_gb") or 0, info.get("ram_gb") or 0
    installed = set(info.get("installed") or [])
    if vram >= 12 and ram >= 15:
        names, mode = ["qwen2.5:7b", "llama3.1:8b"], "local"
        text = "Deine Grafikkarte trägt beide lokalen Modelle gleichzeitig — alles kann auf diesem PC bleiben."
    elif vram >= 6:
        names, mode = ["qwen2.5:7b"], "local"
        text = "Ein lokales Hauptmodell passt in den Grafikspeicher; für ein zweites wird es knapp."
    elif ram >= 8:
        names, mode = [small_model if small_model in SMALL_MODELS else SMALL_MODELS[0]], "mixed"
        text = ("Ohne passende Grafikkarte laufen lokale Modelle langsam auf dem Prozessor. Empfehlung: das kleine "
                "Modell für Persönliches und Gemischt-Betrieb mit freigegebenen Cloud-Anbietern für den Rest.")
    else:
        # Anhang D.2: ohne lokales Modell empfiehlt das Setup Gemischt; Cloud als erste Stufe nur mit Zustimmung
        names, mode = [], "mixed"
        text = ("Für lokale Modelle reicht der Speicher nicht — Trinity braucht Cloud-Anbieter (Schlüssel im nächsten "
                "Schritt). „Cloudbasiert“ schickt alles, was du schreibst, an den Anbieter und geht nur mit deiner "
                "ausdrücklichen Zustimmung.")
    models = [{"name": n, "size_gb": RECOMMENDABLE[n][0], "why": RECOMMENDABLE[n][1], "installed": n in installed,
               "no_space": n not in installed and no_space(RECOMMENDABLE[n][0], info)} for n in names]
    return {"mode": mode, "text": text, "models": models}


def valid_model_name(name: Any) -> bool:
    """Form eines Ollama-Modellnamens (kein Pfad, keine Steuerzeichen) — ob es das Modell gibt, sagt erst Ollama."""
    return (isinstance(name, str) and len(name) <= 100 and ".." not in name
            and _MODEL_NAME.fullmatch(name) is not None)


def too_big(size_gb: float, info: dict[str, Any]) -> bool:
    """Größer als der Grafikspeicher (ohne erkannte Grafikkarte: der Arbeitsspeicher); nichts erkannt: nie."""
    limit = info.get("vram_gb") or info.get("ram_gb") or 0
    return bool(limit) and size_gb > limit


def catalog(info: dict[str, Any]) -> list[dict[str, Any]]:
    """Auswahl-Liste für Setup und Models-Panel. too_big: laden geht, zuweisen nicht (main._assign_check)."""
    installed = set(info.get("installed") or [])
    rows = [{"name": n, "size_gb": size, "why": why, "installed": n in installed or f"{n}:latest" in installed,
             "too_big": too_big(size, info)} for n, (size, why) in CATALOG.items()]
    return [{**r, "no_space": not r["installed"] and no_space(r["size_gb"], info)} for r in rows]


def capabilities(base_url: str, model: str, session=None) -> list[str] | None:
    """Fähigkeiten laut Ollama (/api/show: completion, vision, embedding, tools, …); None, wenn Ollama nicht antwortet."""
    if session is None:
        import requests

        session = requests
    url = base_url.replace("localhost", "127.0.0.1").rstrip("/") + "/api/show"
    try:
        response = session.post(url, json={"model": model}, timeout=10)
        if getattr(response, "status_code", 200) != 200:
            return None
        caps = response.json().get("capabilities")
        return [str(c) for c in caps] if isinstance(caps, list) else None
    except Exception as exc:  # noqa: BLE001 — Regel 4
        logger.info("ollama show %s: %s", model, exc)
        return None


def pull_model(base_url: str, model: str, progress: Callable[[float, str], None] | None = None,
               session=None, timeout: float = 3600) -> tuple[bool, str]:
    """ollama pull über die HTTP-Schnittstelle, mit Fortschritt (0..1, Status). Jeder gültige Modellname."""
    if not valid_model_name(model):
        return False, "Ungültiger Modellname."
    if session is None:
        import requests

        session = requests
    url = base_url.replace("localhost", "127.0.0.1").rstrip("/") + "/api/pull"
    try:
        with session.post(url, json={"model": model, "stream": True}, stream=True, timeout=timeout) as response:
            if getattr(response, "status_code", 200) != 200:
                return False, f"Ollama antwortet mit {response.status_code}"
            last = ""
            for line in response.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event.get("error"):
                    return False, str(event["error"])[:200]
                last = str(event.get("status") or last)
                total, done = event.get("total"), event.get("completed")
                if progress is not None and total:
                    progress(min(1.0, (done or 0) / total), last)
            return last == "success", last or "keine Antwort"
    except Exception as exc:  # noqa: BLE001 — Regel 4: ein Download darf nie etwas kippen
        logger.warning("ollama pull %s fehlgeschlagen: %s", model, exc)
        return False, f"Download fehlgeschlagen: {exc}"[:200]


_pull_lock = threading.Lock()


def pull_once(*args, **kwargs) -> tuple[bool, str]:
    """Immer nur ein Download gleichzeitig (Speicher, Netz)."""
    if not _pull_lock.acquire(blocking=False):
        return False, "Es läuft schon ein Download"
    try:
        return pull_model(*args, **kwargs)
    finally:
        _pull_lock.release()

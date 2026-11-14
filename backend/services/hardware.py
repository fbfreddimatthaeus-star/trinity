"""Hardware-Erkennung und Modell-Empfehlung (Zieldatei 7.1 Kriterium 6, Regel ①: vorhandene Hardware erkennen und
Eignung einschätzen — keine eigene Hardware).

GPU und Grafikspeicher aus der Windows-Registry (Klasse Display; WMI deckelt AdapterRAM bei 4 GB), Arbeitsspeicher über
GlobalMemoryStatusEx, installierte Modelle über Ollama. Daraus eine Empfehlung: welche lokalen Modelle passen, welches
Betriebsmodell sinnvoll ist (Standard Lokal, ohne passende GPU der API-Betrieb, Zieldatei 1.1).

Herunterladen (ollama pull) nur auf Knopfdruck und nur Modelle aus RECOMMENDABLE (Nutzer-Entscheidung 2026-11-07).
Kein Absturz ohne Windows, ohne GPU oder ohne Ollama (Regel 10).
"""
from __future__ import annotations

import ctypes
import json
import logging
import sys
import threading
from typing import Any, Callable

logger = logging.getLogger("trinity.hardware")

# Modell -> (Download in GB, Zweck). Nur diese darf das Setup laden (Zielmodelle der Architektur + ein kleines).
RECOMMENDABLE = {
    "qwen2.5:7b": (4.7, "Hauptmodell: Gespräch, Entscheidungen, Code im Chat"),
    "llama3.1:8b": (4.9, "Rückfallmodell und zweite Meinung"),
    "qwen2.5:3b": (1.9, "kleines Modell für schwache Grafikkarten oder nur Prozessor"),
    # 2026-11-11 (Vorschlag 3 der Bestandsaufnahme, Zieldatei 5.6): Bild-Analyse lokal statt Gemini. Nur auf
    # Knopfdruck im Models-Panel, recommend() schlägt es nie vor.
    "llava:13b": (8.0, "Bild-Analyse lokal (älter, gemessen schwach)"),
    # 2026-11-11: gemessen 3/3 gegen 1/3 bei llava:13b (STATUS.md) — die Empfehlung für Bilder
    "qwen3-vl:8b": (6.2, "Bild-Analyse lokal: Bilder und Screenshots bleiben auf diesem PC"),
    # 2026-11-11 (eigenes Gedächtnis, vector_store.py): Code-Wissen und Langzeit-Erinnerung statt chromadb/MiniLM
    "qwen3-embedding:0.6b": (0.6, "Gedächtnis-Suche lokal: Code-Wissen und Erinnerung an frühere Tage"),
}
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


def detect(installed_models: list[str] | None = None) -> dict[str, Any]:
    gpus = _gpus()
    best = max((g["vram_gb"] or 0 for g in gpus), default=0)
    return {"gpus": gpus, "vram_gb": best or None, "ram_gb": _ram_gb(), "installed": list(installed_models or [])}


def recommend(info: dict[str, Any]) -> dict[str, Any]:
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
        names, mode = ["qwen2.5:3b"], "mixed"
        text = ("Ohne passende Grafikkarte laufen lokale Modelle langsam auf dem Prozessor. Empfehlung: das kleine "
                "Modell für Persönliches und Gemischt-Betrieb mit freigegebenen Cloud-Anbietern für den Rest.")
    else:
        # Anhang D.2: ohne lokales Modell empfiehlt das Setup Gemischt; Cloud als erste Stufe nur mit Zustimmung
        names, mode = [], "mixed"
        text = ("Für lokale Modelle reicht der Speicher nicht — Trinity braucht Cloud-Anbieter (Schlüssel im nächsten "
                "Schritt). „Cloudbasiert“ schickt alles, was du schreibst, an den Anbieter und geht nur mit deiner "
                "ausdrücklichen Zustimmung.")
    models = [{"name": n, "size_gb": RECOMMENDABLE[n][0], "why": RECOMMENDABLE[n][1], "installed": n in installed}
              for n in names]
    return {"mode": mode, "text": text, "models": models}


def pull_model(base_url: str, model: str, progress: Callable[[float, str], None] | None = None,
               session=None, timeout: float = 3600) -> tuple[bool, str]:
    """ollama pull über die HTTP-Schnittstelle, mit Fortschritt (0..1, Status). Nur Modelle aus RECOMMENDABLE."""
    if model not in RECOMMENDABLE:
        return False, f"{model} ist kein empfohlenes Modell"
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

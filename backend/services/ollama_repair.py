"""Zieldatei Anhang D.9.3 / D.11 (2026-11-09): hängenden Ollama-Server erkennen und neu starten.

Auf diesem PC startet die Ollama-App ihren Server nach dem Hochfahren oft nicht (Tray-App läuft, Port 11434 bleibt
stumm); `ollama serve` von Hand läuft sofort. Trinity macht das jetzt selbst: Ist Ollama zweimal hintereinander nicht
erreichbar, beendet Trinity einen hängenden `ollama serve`-Prozess und startet den Server neu — nur für ein lokales
Ollama, höchstens dreimal je Sitzung und frühestens alle fünf Minuten. Abschaltbar mit `local_llm.auto_restart: false`
(Regel 9). Die Ollama-App selbst wird nie beendet.

Dazu D.11 „Setup installiert Ollama auf Knopfdruck“: `install()` lädt den offiziellen Installer von ollama.com (nur über
ollama.com/GitHub), startet ihn nur mit gültiger Signatur von Ollama Inc. und nur nach Bestätigung im Setup.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import urlparse

import requests

from backend.services.config import get as cfg_get

logger = logging.getLogger(__name__)

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
MIN_GAP_SECONDS = 300
MAX_ATTEMPTS = 3
STARTUP_WAIT_SECONDS = 20
INSTALLER_URL = "https://ollama.com/download/OllamaSetup.exe"
INSTALLER_HOSTS = {"ollama.com", "github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
SIGNER_PREFIX = "CN=Ollama Inc.,"


def find_exe() -> str | None:
    """ollama.exe aus PATH, sonst der Standardort des offiziellen Installers."""
    found = shutil.which("ollama")
    if found:
        return found
    default = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
    return str(default) if os.environ.get("LOCALAPPDATA") and default.is_file() else None


def is_local(base_url: str) -> bool:
    try:
        return (urlparse(base_url).hostname or "") in LOCAL_HOSTS
    except ValueError:
        return False


def server_processes() -> list:
    """Laufende `ollama serve`-Prozesse — nicht die Tray-App („ollama app.exe“) und kein `ollama run` des Nutzers."""
    import psutil

    found = []
    for proc in psutil.process_iter(["name", "cmdline"]):
        try:
            name = (proc.info.get("name") or "").lower()
            args = [str(a).lower() for a in (proc.info.get("cmdline") or [])[1:]]
        except (psutil.Error, OSError):
            continue
        if name in ("ollama.exe", "ollama") and "serve" in args:
            found.append(proc)
    return found


def stop_processes(procs: list) -> None:
    import psutil

    for proc in procs:
        try:
            proc.terminate()
        except psutil.Error:
            pass
    _, alive = psutil.wait_procs(procs, timeout=5)
    for proc in alive:
        try:
            proc.kill()
        except psutil.Error:
            pass


def spawn(exe: str) -> None:
    """Server ohne Fenster und vom Backend gelöst starten — er läuft weiter, wenn Trinity endet (wie die App)."""
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    # cwd: nie Trinitys Programmordner — der Server lief nach der Deinstallation weiter und hielt ihn fest (Probe 12.11.)
    subprocess.Popen([exe, "serve"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, cwd=os.path.dirname(exe) or None,
                     stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)


class OllamaRepair:
    def __init__(self, settings: dict, *, clock=time.monotonic, sleep=time.sleep):
        self.enabled = bool(cfg_get(settings, "local_llm.enabled", True)) \
            and bool(cfg_get(settings, "local_llm.auto_restart", True))
        self.base_url = str(cfg_get(settings, "local_llm.base_url", "http://localhost:11434"))
        self.attempts = 0
        self._last: float | None = None
        self._clock = clock
        self._sleep = sleep

    def installed(self) -> bool:
        return find_exe() is not None

    def due(self) -> bool:
        """Darf jetzt ein Neustart versucht werden? Billig, ohne Seiteneffekt — läuft im Event-Loop."""
        if not self.enabled or not is_local(self.base_url) or self.attempts >= MAX_ATTEMPTS:
            return False
        if self._last is not None and self._clock() - self._last < MIN_GAP_SECONDS:
            return False
        return find_exe() is not None

    def restart(self, is_reachable) -> bool:
        """Hängenden Server beenden, neu starten, bis zu 20 s auf Antwort warten. Nie eine Ausnahme nach außen."""
        self.attempts += 1
        self._last = self._clock()
        exe = find_exe()
        if not exe:
            return False
        try:
            hanging = server_processes()
            if hanging:
                logger.warning("Ollama-Server hängt (%d Prozess(e)) — beende und starte neu", len(hanging))
                stop_processes(hanging)
            else:
                logger.warning("Ollama-Server läuft nicht — starte `ollama serve`")
            spawn(exe)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Ollama-Neustart fehlgeschlagen: %s", exc)
            return False
        deadline = self._clock() + STARTUP_WAIT_SECONDS
        while self._clock() < deadline:
            self._sleep(1)
            if is_reachable():
                logger.info("Ollama-Server läuft wieder (Versuch %d)", self.attempts)
                return True
        return False


def signer(path: Path) -> str:
    """Zertifikats-Inhaber, wenn die Authenticode-Signatur gültig ist, sonst ""."""
    script = ("$s = Get-AuthenticodeSignature -LiteralPath $env:TRINITY_CHECK_FILE; "
              "if ($s.Status -eq 'Valid') { $s.SignerCertificate.Subject }")
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                         env={**os.environ, "TRINITY_CHECK_FILE": str(path)}, capture_output=True, text=True,
                         timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return out.stdout.strip()


def launch_installer(path: Path) -> None:
    os.startfile(str(path))  # noqa: S606 — nur nach Signaturprüfung, der Installer hat eine eigene Oberfläche


def download_installer(dest: Path, progress, get=requests.get) -> None:
    """Lädt den Installer nach `dest`; Umleitungen nur über ollama.com/GitHub. Fortschritt in ganzen Prozent."""
    with get(INSTALLER_URL, stream=True, timeout=(10, 60)) as response:
        hosts = {urlparse(r.url).hostname for r in [*response.history, response]}
        if not hosts <= INSTALLER_HOSTS:
            raise ValueError(f"unerwartete Download-Adresse: {sorted(h or '?' for h in hosts - INSTALLER_HOSTS)}")
        response.raise_for_status()
        total = int(response.headers.get("content-length") or 0)
        done, shown = 0, -1
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part")
        with open(part, "wb") as handle:
            for chunk in response.iter_content(chunk_size=1 << 20):
                handle.write(chunk)
                done += len(chunk)
                percent = int(done * 100 / total) if total else 0
                if percent != shown:
                    shown = percent
                    progress(percent / 100)
        part.replace(dest)


def install(progress, *, dest: Path | None = None, get=requests.get) -> tuple[bool, str]:
    """Setup-Knopf „Ollama installieren“. Gibt (ok, Meldung mit nächster Handlung) zurück, nie eine Ausnahme."""
    if find_exe():
        return True, "Ollama ist schon installiert."
    dest = dest or Path(tempfile.gettempdir()) / "trinity-ollama" / "OllamaSetup.exe"
    try:
        download_installer(dest, progress, get)
    except Exception as exc:  # noqa: BLE001 — Regel 4
        logger.warning("Ollama-Installer: Download fehlgeschlagen: %s", exc)
        return False, ("Der Download hat nicht geklappt. Prüfe die Internetverbindung und versuch es noch einmal "
                       "— oder lade Ollama selbst von ollama.com.")
    try:
        trusted = signer(dest).startswith(SIGNER_PREFIX)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Ollama-Installer: Signatur nicht prüfbar: %s", exc)
        trusted = False
    if not trusted:
        dest.unlink(missing_ok=True)
        return False, ("Der Installer trägt keine gültige Signatur von Ollama Inc. — ich habe ihn gelöscht und nicht "
                       "gestartet. Lade Ollama bitte selbst von ollama.com.")
    try:
        launch_installer(dest)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Ollama-Installer: Start fehlgeschlagen: %s", exc)
        return False, f"Der Installer liegt unter {dest}, ließ sich aber nicht starten. Starte ihn bitte per Doppelklick."
    return True, "Der Ollama-Installer läuft — folge seinen Schritten. Danach erkennt Trinity Ollama von selbst."

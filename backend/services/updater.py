"""Updates für die Setup-Installation (Nutzer-Entscheidung 2026-11-11: „Update-Adresse einstellbar“).

Das Repository ist privat, Kunden können kein `git pull`. Darum legt tools/make_setup.py neben jede Setup-Datei eine
`latest.json` (Version, Bauzeit, Dateiname, SHA-256, Größe). Wo sie liegt, legt der Nutzer fest: `update.url` in
settings.json bzw. Settings → Updates — eine HTTPS-Adresse (eigener Server, öffentliches Release-Repo …).

- `check()` liest die latest.json (nur HTTPS, nur http://localhost zum Testen, höchstens 64 KB, ohne Umleitung) und
  prüft ihre Ed25519-Signatur gegen den öffentlichen Schlüssel im Programm (tools/setup/update_signing.pub; den privaten
  hat nur, wer die Setup-Dateien baut). Dann vergleicht es die Bauzeit mit der VERSION-Datei der Installation.
- `download()` lädt die Setup-Datei neben der latest.json (Umleitungen nur über HTTPS), höchstens 6 GB, und prüft die
  SHA-256.
  Stimmt sie nicht, wird die Datei gelöscht und nichts gestartet.
- `launch()` startet das geprüfte Setup mit seiner Oberfläche. Es beendet Trinity selbst und lässt Einstellungen,
  Schlüssel, Erweiterungen und Gedächtnis stehen (tools/setup/trinity.iss).
Geladen und gestartet wird nur nach Bestätigung (HUD oder update.bat), nie von selbst.

Schritt 21 (27.5, 27.6, PE-6, Nutzer-Freigabe „Updater“ 2026-11-18):
- Kanäle: `update.channel` stable (Standard) liest `update.url` selbst, beta die `latest-beta.json` daneben.
- Vorversion: neben der latest.json liegt die signierte latest.json des Builds davor als `previous.json`
  (`previous-beta.json`), tools/make_setup.py legt sie an. Angeboten wird sie nur, wenn sie älter ist als die
  Installation, und installiert nur nach Bestätigung. Die alte Setup-Datei muss dafür an der Update-Adresse bleiben.
  Security-Review 2026-11-21: nur der Build, den die latest.json der Installation unter einer zweiten Signatur
  (`link_signature` über Kanal und `previous_build`) als Vorgänger nennt. Die erste Signatur bleibt wie sie war.
- Vor dem Start des Setups schreibt `mark_pending()` auf, was installiert werden soll. Beim nächsten Start
  vergleicht `settle_pending()` das mit der VERSION-Datei: so fällt ein abgebrochenes Update auf.
  Befund B (2026-11-22, Nutzer-Freigabe): Builds vor dem 21.11. kennen die Marke nicht. Nach einer Rückkehr auf so
  einen Build blieb sie liegen und der nächste neue Build meldete ein falsches „nicht abgeschlossen“. Lief nach der
  Marke ein Setup vollständig durch (Inno Setup schreibt `unins000.dat` am Ende jeder Installation neu), ist die
  Marke veraltet und wird ohne Meldung verworfen.

Schritt 22 (27.6, Nutzer-Freigabe „Updater“ 2026-11-21: täglich prüfen, nur melden):
- Die latest.json trägt Änderungsnotizen (`notes`) und was der neue Build kennt (`compat`: Erweiterungstypen, Rechte,
  Skill-Aktionen, Agenten-Werkzeuge und -Stufen) unter einer dritten Signatur (`info_signature`). Ohne gültige Signatur
  zeigt Trinity beides nicht an. `incompatible_here()` nennt eigene Erweiterungen und Agenten, die der neue Build nicht
  mehr kennt — eine Warnung vor der Bestätigung, keine Sperre.
- main.py prüft zwei Minuten nach dem Start und einmal am Tag und meldet eine neue Version (`update.auto_check`).
  Installiert wird weiter nur nach Bestätigung.

Aufruf (update.bat in der Setup-Installation): python -m backend.services.updater [--check]
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.updater")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_KEY = PROJECT_ROOT / "tools" / "setup" / "update_signing.pub"
SIGNED_FIELDS = ("version", "build", "commit", "file", "sha256", "size")
# Security-Review 2026-11-21: zweite Signatur, ältere Installationen prüfen weiter nur SIGNED_FIELDS
LINK_FIELDS = SIGNED_FIELDS + ("channel", "previous_build")
# Schritt 22 (27.6): dritte Signatur über Änderungsnotizen und Kompatibilität; signature und link_signature bleiben wie
# sie waren. Achtung: jede Änderung an SIGNED_FIELDS, LINK_FIELDS oder INFO_FIELDS macht die Signaturen aller
# veröffentlichten latest.json ungültig (canonical setzt fehlende Felder auf null).
INFO_FIELDS = SIGNED_FIELDS + ("notes", "compat")
COMPAT_KEYS = ("extension_types", "permissions", "skill_actions", "agent_tools", "agent_levels", "extension_points")
MAX_NOTES = 20
MAX_NOTE_CHARS = 200
_NOTE_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
MAX_MANIFEST = 64 * 1024
MAX_SETUP = 6 * 1024 ** 3
_FILE_RE = re.compile(r"[A-Za-z0-9._-]{1,120}\.exe")
_SHA_RE = re.compile(r"[0-9a-f]{64}")
CHANNELS = ("stable", "beta")
LICENSE = "Apache 2.0, keine Lizenzprüfung"     # 27.6: kein Lizenzserver, keine Freischaltung (PE-1 offen)
PENDING = Path("memory") / "update_pending.json"


class UpdateError(Exception):
    pass


def installed(root: Path = PROJECT_ROOT) -> dict:
    try:
        data = json.loads((root / "VERSION").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _allowed_url(url: str) -> bool:
    parts = urlparse(url)
    if parts.scheme == "https" and parts.hostname:
        return True
    return parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1")   # nur zum Testen auf diesem PC


def update_url(settings: dict) -> str:
    return str(cfg_get(settings, "update.url", "") or "").strip()


def channel(settings: dict) -> str:
    value = str(cfg_get(settings, "update.channel", "stable") or "stable")
    return value if value in CHANNELS else "stable"


def manifest_url(settings: dict, previous: bool = False) -> str:
    """stable: `update.url` selbst (wie vor Schritt 21). Sonst eine Datei daneben: latest-beta.json, previous.json oder
    previous-beta.json. Die Setup-Dateien liegen alle im selben Ordner (download)."""
    beta = channel(settings) == "beta"
    if not previous and not beta:
        return update_url(settings)
    return urljoin(update_url(settings), ("previous" if previous else "latest") + ("-beta" if beta else "") + ".json")


def canonical(manifest: dict, fields: tuple = SIGNED_FIELDS) -> bytes:
    """Was signiert wird: die festen Felder, sortiert, ohne Leerraum (make_setup.py signiert genau das)."""
    return json.dumps({k: manifest.get(k) for k in fields}, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def verify_signature(manifest: dict, public_key: Path = PUBLIC_KEY, field: str = "signature",
                     fields: tuple = SIGNED_FIELDS) -> None:
    """Security-Review 2026-11-11: die latest.json muss vom Bauenden signiert sein — wer den Server oder die Leitung
    übernimmt, kann sonst Datei und Prüfsumme gleich mit austauschen."""
    import base64

    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    try:
        key = load_pem_public_key(public_key.read_bytes())
        key.verify(base64.b64decode(str(manifest.get(field) or ""), validate=True), canonical(manifest, fields))
    except (OSError, ValueError, TypeError, InvalidSignature) as exc:
        raise UpdateError("Die latest.json ist nicht gültig signiert — nichts geladen.") from exc


def verify_bytes(data: bytes, signature_b64: str, public_key: Path = PUBLIC_KEY) -> bool:
    """Ed25519-Signatur über rohe Bytes, gleicher Schlüssel wie die latest.json (ADR 0005 §9: Index der
    gebündelten Module, make_setup.write_module_index signiert genau diese Bytes)."""
    import base64

    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    try:
        load_pem_public_key(public_key.read_bytes()).verify(base64.b64decode(signature_b64.strip(), validate=True),
                                                           data)
    except (OSError, ValueError, TypeError, AttributeError, InvalidSignature):
        return False
    return True


def fetch_manifest(url: str, get=requests.get, public_key: Path = PUBLIC_KEY) -> dict:
    if not _allowed_url(url):
        raise UpdateError("Die Update-Adresse muss mit https:// beginnen.")
    # Security-Review 2026-11-11: keine Umleitung — sonst könnte ein Sprung auf http die latest.json austauschen
    with get(url, stream=True, timeout=(10, 30), allow_redirects=False) as response:
        if 300 <= int(getattr(response, "status_code", 200)) < 400:
            raise UpdateError("Die Update-Adresse leitet um — bitte die endgültige https-Adresse eintragen.")
        response.raise_for_status()
        body = b""
        for chunk in response.iter_content(chunk_size=8192):
            body += chunk
            if len(body) > MAX_MANIFEST:
                raise UpdateError("Die latest.json ist zu groß.")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise UpdateError("Die latest.json ist kein gültiges JSON.") from exc
    if not isinstance(data, dict) or not _FILE_RE.fullmatch(str(data.get("file") or "")) \
            or not _SHA_RE.fullmatch(str(data.get("sha256") or "").lower()) \
            or not isinstance(data.get("size"), int) or not 0 < data["size"] <= MAX_SETUP \
            or not isinstance(data.get("build"), str) or not isinstance(data.get("version"), str):
        raise UpdateError("Die latest.json ist unvollständig (version, build, file, sha256, size).")
    verify_signature(data, public_key)
    data["sha256"] = data["sha256"].lower()
    return data


def _names_previous(settings: dict, latest: dict, previous: dict, build: str, public_key: Path) -> bool:
    """Security-Review 2026-11-21: zurück nur von der neuesten Version aus und nur zu dem Build, den ihre latest.json
    unter der zweiten Signatur als Vorgänger nennt. Sonst könnte, wer den Server übernimmt, jede alte signierte
    Version als Vorversion anbieten."""
    try:
        verify_signature(latest, public_key=public_key, field="link_signature", fields=LINK_FIELDS)
    except UpdateError:
        return False
    return latest["build"] == build and latest.get("channel") == channel(settings) \
        and previous["build"] == latest.get("previous_build") and previous["build"] < build


def _strings(value) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _signed_info(manifest: dict, public_key: Path = PUBLIC_KEY) -> tuple[list[str], dict | None]:
    """Schritt 22 (27.6): Änderungsnotizen und Kompatibilität, aber nur unter gültiger dritter Signatur. Notizen ohne
    Steuerzeichen, gekürzt; von `compat` nur die bekannten Listen. Ohne Signatur: keine Notizen, nicht geprüft."""
    try:
        verify_signature(manifest, public_key=public_key, field="info_signature", fields=INFO_FIELDS)
    except UpdateError:
        return [], None
    cleaned = (_NOTE_CONTROL_RE.sub(" ", n).strip()[:MAX_NOTE_CHARS] for n in _strings(manifest.get("notes")))
    notes = [n for n in cleaned if n][:MAX_NOTES]
    compat = manifest.get("compat")
    if not isinstance(compat, dict):
        return notes, None
    known = {k: sorted(set(_strings(compat[k]))) for k in COMPAT_KEYS if isinstance(compat.get(k), list)}
    return notes, known or None


def compat_data() -> dict:
    """Schritt 22: was dieser Build kennt. tools/make_setup.py schreibt es in die latest.json."""
    from backend.services import agent_registry, extension_points, extensions

    return {"extension_types": sorted(extensions.CONTENT_FILES), "permissions": sorted(extensions.PERMISSIONS),
            "skill_actions": sorted(extensions.SKILL_ACTIONS), "agent_tools": sorted(agent_registry.TOOLS),
            "agent_levels": sorted(agent_registry.AGENT_LEVELS), "extension_points": sorted(extension_points.POINTS)}


def incompatible(compat: dict | None, extensions: list, agents: list[dict]) -> list[str]:
    """Schritt 22: eigene Erweiterungen und Agenten, die ein Build mit `compat` nicht mehr kennt. Fehlt dort ein
    Schlüssel, bleibt dieser Teil ungeprüft. Eine Warnung vor der Bestätigung, keine Sperre."""
    if not compat:
        return []

    def missing(key: str, wanted: list[str]) -> list[str]:
        known = compat.get(key)
        return [] if known is None else [w for w in wanted if w not in known]

    found = []
    for ext in extensions:
        if not ext.valid:
            continue
        if ext.manifest_version == 2:   # Module (ADR 0005): Punkte mit Version statt Typ, Rechte als {id, purpose}
            perms = ext.manifest.get("permissions") or []
            gaps = missing("extension_points", sorted({c.point for c in ext.contributions})) + missing(
                "permissions", sorted({p["id"] for p in perms if isinstance(p, dict) and isinstance(p.get("id"), str)}))
        else:
            action = ext.content.get("action") if ext.type == "skill" and isinstance(ext.content, dict) else None
            gaps = missing("extension_types", [ext.type]) \
                + missing("permissions", _strings(ext.manifest.get("permissions"))) \
                + missing("skill_actions", [action] if isinstance(action, str) else [])
        if gaps:
            found.append(f"Erweiterung „{ext.name}“ ({', '.join(gaps)})")
    for agent in agents:
        gaps = missing("agent_tools", _strings(agent.get("tools"))) + missing("agent_levels", _strings(agent.get("levels")))
        if gaps:
            found.append(f"Agent „{agent.get('name') or agent.get('id')}“ ({', '.join(gaps)})")
    return found


def incompatible_here(settings: dict, compat: dict | None) -> list[str]:
    """Schritt 22: `incompatible()` für die eigenen Erweiterungen und Agenten dieser Installation."""
    if not compat:
        return []
    from backend.services import agent_registry
    from backend.services.extensions import ExtensionManager

    try:
        return incompatible(compat, ExtensionManager(settings).scan(), agent_registry.custom_agents(settings))
    except Exception as exc:  # noqa: BLE001 — die Prüfung ist nur ein Hinweis, das Update-Panel muss trotzdem kommen
        logger.warning("Kompatibilität nicht prüfbar: %s", exc)
        return ["Eigene Erweiterungen und Agenten nicht prüfbar"]


def check(settings: dict, root: Path = PROJECT_ROOT, get=requests.get, public_key: Path = PUBLIC_KEY) -> dict:
    current = installed(root)
    info = {"type": "update_info", "configured": bool(update_url(settings)), "setup_install": bool(current),
            "installed": current, "available": False, "latest": None, "previous": None, "error": None,
            "channel": channel(settings), "license": LICENSE, "notes": [], "compat": None, "previous_compat": None}
    if not current:
        info["error"] = "Entwickler-Ordner: Updates kommen hier über update.bat und Git."
        return info
    if not info["configured"]:
        info["error"] = "Keine Update-Adresse eingestellt — neue Setup-Datei einfach über die Installation installieren."
        return info
    try:
        latest = fetch_manifest(manifest_url(settings), get=get, public_key=public_key)
    except (UpdateError, requests.RequestException) as exc:
        info["error"] = str(exc) if isinstance(exc, UpdateError) else f"Update-Adresse nicht erreichbar ({type(exc).__name__})."
        return info
    info["latest"] = latest
    info["notes"], info["compat"] = _signed_info(latest, public_key)       # Schritt 22: nur unter dritter Signatur
    build = str(current.get("build") or "")
    info["available"] = latest["build"] > build
    try:
        previous = fetch_manifest(manifest_url(settings, previous=True), get=get, public_key=public_key)
        if _names_previous(settings, latest, previous, build, public_key):
            info["previous"], info["previous_compat"] = previous, _signed_info(previous, public_key)[1]
    except (UpdateError, requests.RequestException):
        pass                                 # keine (gültige) Vorversion veröffentlicht: nur kein Knopf
    if info["available"] or info["previous"]:
        from backend.services import git_tools

        # 2026-11-12: eigene Kern-Änderungen aus dem Entwicklermodus überschreibt das Update — vorher sagen
        info["own_changes"] = git_tools.own_changes(root)
    return info


def download(settings: dict, latest: dict, progress=None, get=requests.get, dest_dir: Path | None = None) -> Path:
    base = update_url(settings)
    url = urljoin(base, latest["file"])
    # `file` ist nur ein Dateiname (fetch_manifest), liegt also neben der latest.json; Umleitungen (CDN) sind erlaubt,
    # aber nur über HTTPS — den Inhalt sichert die SHA-256 aus der latest.json
    if not _allowed_url(url):
        raise UpdateError("Die Setup-Datei liegt nicht unter einer HTTPS-Adresse — abgebrochen.")
    folder = dest_dir or Path(tempfile.gettempdir()) / "trinity-update"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / latest["file"]
    digest, done = hashlib.sha256(), 0
    try:
        with get(url, stream=True, timeout=(10, 120)) as response:
            response.raise_for_status()
            hops = [getattr(r, "url", "") for r in getattr(response, "history", [])] + [getattr(response, "url", url) or url]
            if not all(_allowed_url(hop) for hop in hops):     # jede Station, nicht nur die letzte
                raise UpdateError("Die Setup-Datei kam nicht über HTTPS — abgebrochen.")
            with open(target, "wb") as handle:
                for chunk in response.iter_content(chunk_size=1 << 20):
                    done += len(chunk)
                    if done > min(latest["size"], MAX_SETUP):
                        raise UpdateError("Die Setup-Datei ist größer als angekündigt — abgebrochen.")
                    handle.write(chunk)
                    digest.update(chunk)
                    if progress:
                        progress(min(99, int(done * 100 / latest["size"])))
        if done != latest["size"] or digest.hexdigest() != latest["sha256"]:
            raise UpdateError("Die Prüfsumme der Setup-Datei stimmt nicht — nichts installiert.")
    except BaseException:
        target.unlink(missing_ok=True)
        raise
    if progress:
        progress(100)
    return target


def launch(path: Path) -> None:
    os.startfile(str(path))  # noqa: S606 — nur nach geprüfter SHA-256; das Setup hat seine eigene Oberfläche


def mark_pending(target: dict, backup: str = "", root: Path = PROJECT_ROOT) -> None:
    """Direkt vor launch(): was das Setup installieren soll. memory/ bleibt beim Update stehen (trinity.iss).
    Erst nach dem Backup schreiben, sonst landet die Marke im Backup und käme mit einer Wiederherstellung zurück."""
    from datetime import datetime, timezone

    current = installed(root)
    path = root / PENDING
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"build": target["build"], "version": target["version"],
                                "from_build": current.get("build"), "from_version": current.get("version"),
                                "backup": backup, "started": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
                               ensure_ascii=False), encoding="utf-8")


def _setup_finished_after(started, root: Path) -> bool:
    """Lief nach `started` (UTC aus mark_pending) ein Setup vollständig durch? Inno Setup schreibt die
    Deinstallations-Datei `unins000.dat` am Ende jeder Installation neu, ein abgebrochenes Setup nicht.
    Im Entwickler-Ordner gibt es sie nicht: dann False, die Meldung bleibt wie bisher."""
    from datetime import datetime, timezone

    try:
        when = datetime.strptime(str(started), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        return any(p.stat().st_mtime > when for p in root.glob("unins*.dat"))
    except (OSError, ValueError):
        return False


def settle_pending(root: Path = PROJECT_ROOT) -> dict | None:
    """Beim Start (main.announce_startup_problems): lief das letzte Update durch? None, wenn keins anstand.
    Die Marke wird danach gelöscht, die Meldung kommt einmal."""
    path = root / PENDING
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data = data if isinstance(data, dict) else {}
    try:
        path.unlink()
    except OSError as exc:
        logger.warning("Update-Marke nicht gelöscht: %s", exc)
    now = installed(root)
    ok = bool(data.get("build")) and str(now.get("build") or "") == str(data.get("build"))
    if not ok and _setup_finished_after(data.get("started"), root):
        logger.info("Update-Marke veraltet (danach lief ein Setup durch), verworfen.")
        return None
    if ok:
        message = f"Update installiert: Trinity {data.get('version') or now.get('version') or ''}."
    else:
        backup = str(data.get("backup") or "")
        message = (f"Das letzte Update auf Trinity {data.get('version') or '?'} wurde nicht abgeschlossen. "
                   f"Installiert ist weiter Trinity {now.get('version') or '?'}."
                   + (f" Backup von davor: {backup}." if backup else "")
                   + " Unter Settings → Updates kannst du es noch einmal versuchen oder zur Vorversion zurück.")
    return {"ok": ok, "message": message, "backup": str(data.get("backup") or ""),
            "build": data.get("build"), "version": data.get("version")}


def main(argv: list[str]) -> int:
    """update.bat in der Setup-Installation."""
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    from backend.services.config import load_settings

    settings = load_settings()
    info = check(settings)
    current = info["installed"].get("version") or "unbekannt"
    print(f"\n  Installiert: Trinity {current}")
    if info["error"]:
        print(f"  {info['error']}")
        return 0
    latest = info["latest"]
    if not info["available"]:
        print(f"  Aktuell — neuester Stand: {latest['version']}")
        return 0
    print(f"  Neu: Trinity {latest['version']} ({latest['size'] / 1e9:.2f} GB)")
    for note in info.get("notes") or []:                                     # Schritt 22 (27.6)
        print(f"    - {note}")
    broken = incompatible_here(settings, info.get("compat"))
    if broken:
        print("  Achtung: Mit dieser Version laufen nicht mehr: " + "; ".join(broken))
    elif not info.get("compat"):
        print("  Kompatibilität mit deinen Erweiterungen und Agenten nicht geprüft (ältere latest.json).")
    if "--check" in argv or "/check" in argv:
        return 0
    if input("  Jetzt laden und installieren? [j/N]: ").strip().lower() not in ("j", "ja", "y"):
        print("  Nichts geändert.")
        return 0
    try:
        path = download(settings, latest, progress=lambda pct: print(f"\r  Lade … {pct} %", end="", flush=True))
    except (UpdateError, requests.RequestException, OSError) as exc:
        print(f"\n  {exc}")
        return 1
    print("\n  Prüfsumme stimmt. Das Setup startet und beendet Trinity für das Update.")
    print("  Ohne Backup: das legt Trinity nur beim Update über Settings → Updates vorher an.")
    mark_pending(latest)
    launch(path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

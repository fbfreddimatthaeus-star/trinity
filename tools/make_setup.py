"""Trinity-Setup.exe bauen (Zieldatei 7.1 Kriterium 7; Nutzer-Auftrag 2026-11-11: Setup.exe mit Inno Setup, alles offline
drin, zum Testen, wie Trinity für Kunden aussieht und funktioniert).

In die Setup-Datei kommen:
- das Programm aus Git (HEAD), wie bei make_portable.py,
- das Python dieses PCs mit den Kern-Paketen aus backend/requirements.txt. Sie werden frisch installiert und auf die
  getesteten Versionen des venv festgelegt; optionale Pakete (torch, XTTS, Bild-Generierung) sind nicht dabei,
- die Electron-Laufzeit,
- die deutsche Stimme Kerstin und die englische Piper-Stimme (Standard-Sprachen Deutsch und Englisch),
- Whisper für die Spracherkennung (stt.model) und fürs Wake-Word (wake_word.whisper_model),
- die Browser für Playwright (Recherche, Browser-Steuerung).

Nie dabei sind settings.json, Logs, Gedächtnis, Vault und Schlüssel des Nutzers sowie openwakeword. Ollama und die
Sprachmodelle holt der Einrichtungsassistent auf Knopfdruck.

Aufruf: venv\\Scripts\\python.exe tools\\make_setup.py [--stage DIR] [--out DIR] [--iscc PATH] [--keep-stage] [--github]
        [--channel beta] [--notes DATEI]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services import piper_voices, setup_prune  # noqa: E402
from tools.make_portable import CACHE_SKIP, PYTHON_SKIP, _git_archive, _long  # noqa: E402

BUILD = ROOT.parent / "trinity-build"
# Privater Schlüssel der Update-Signatur — nie im Repo, nur bei dem, der baut (sichern! ohne ihn prüfen Installationen
# keine neuen latest.json mehr). Der öffentliche liegt in tools/setup/update_signing.pub.
SIGNING_KEY = BUILD / "update-signing-key.pem"
STAGE_MARK = ".trinity-setup-stage"
ISS = ROOT / "tools" / "setup" / "trinity.iss"
ISCC_CANDIDATES = (BUILD / "innosetup" / "ISCC.exe",
                   Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
                   Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"))
# Ab hier passt ein Pfad unter %LOCALAPPDATA%\Programs\Trinity\ mit längerem Benutzernamen nicht mehr in 260 Zeichen
MAX_RELATIVE_PATH = 190


def _fresh_stage(stage: Path) -> Path:
    stage = stage.resolve()
    if stage == ROOT or ROOT in stage.parents:
        raise SystemExit("Der Bauordner darf nicht im Trinity-Ordner liegen.")
    if stage.exists() and any(stage.iterdir()):
        if not (stage / STAGE_MARK).exists():
            raise SystemExit(f"{stage} ist nicht leer und kein alter Bauordner — bitte einen leeren Ordner angeben.")
        shutil.rmtree(_long(stage))
    stage.mkdir(parents=True, exist_ok=True)
    (stage / STAGE_MARK).write_text("Bauordner von tools/make_setup.py\n", encoding="utf-8")
    return stage


def _constraints(path: Path) -> Path:
    """Die Versionen des venv, in dem die Suiten laufen: das Setup bekommt genau den getesteten Stand."""
    frozen = subprocess.run([sys.executable, "-m", "pip", "freeze", "--disable-pip-version-check"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout
    pins = [line for line in frozen.splitlines() if re.fullmatch(r"[A-Za-z0-9_.\-]+==[A-Za-z0-9_.+\-!]+", line.strip())]
    path.write_text("\n".join(pins) + "\n", encoding="utf-8")
    return path


def _packages(app: Path, constraints: Path, log) -> None:
    target = app / "python" / "Lib" / "site-packages"
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                    "--target", str(target), "-r", str(ROOT / "backend" / "requirements.txt"), "-c", str(constraints),
                    "pip"],                       # pip: optionale Pakete der Setup-Seite (optional_packages.py)
                   cwd=ROOT, check=True)
    shutil.rmtree(target / "bin", ignore_errors=True)     # Konsolen-Starter der Pakete braucht niemand
    leftovers = [name for name in ("torch", "TTS", "diffusers", "openwakeword") if (target / name).exists()]
    if leftovers:
        raise SystemExit(f"Optionale Pakete im Kern gelandet: {leftovers}")
    # dieselben Versionen auch für die optionalen Pakete, die das Setup auf Wunsch nachlädt
    shutil.copyfile(constraints, app / "tools" / "setup" / "constraints.txt")
    log(f"   {sum(1 for _ in target.glob('*.dist-info'))} Pakete")


def _voices(app: Path, log) -> None:
    for lang in ("de", "en"):
        voice = piper_voices.voice_for(lang)
        if not piper_voices.installed(voice):
            log(f"   lade Stimme {voice} ...")
            subprocess.run([sys.executable, "-m", "backend.services.piper_voices", voice], cwd=ROOT, check=True)
        shutil.copytree(piper_voices.MODEL_DIR / voice, _long(app / ".tts_models" / "piper" / voice))
        log(f"   Stimme {voice}")


def _whisper(app: Path, log) -> None:
    settings = json.loads((app / "config" / "settings.example.json").read_text(encoding="utf-8-sig"))
    sizes = {(settings.get("stt") or {}).get("model") or "medium",
             (settings.get("wake_word") or {}).get("whisper_model") or "small"}
    hub = Path(os.environ.get("HF_HOME") or Path.home() / ".cache" / "huggingface") / "hub"
    for size in sorted(sizes):
        model = hub / f"models--Systran--faster-whisper-{size}"
        if not (model / "snapshots").is_dir():
            raise SystemExit(f"Whisper {size} fehlt im Zwischenspeicher ({model}) — einmal Trinity damit starten.")
        dest = app / ".hf_cache" / "hub" / model.name
        for part in ("refs", "snapshots"):     # aufgelöste Verknüpfungen, ohne blobs/ (wie make_portable)
            shutil.copytree(model / part, _long(dest / part))
        log(f"   Whisper {size}")


def _browsers(app: Path, log) -> None:
    """Die Chromium-Versionen, die das Playwright im Setup erwartet. Was hier schon liegt, wird kopiert, der Rest geladen."""
    target = app / "ms-playwright"
    package = app / "python" / "Lib" / "site-packages" / "playwright" / "driver" / "package" / "browsers.json"
    wanted = {"chromium", "chromium-headless-shell", "ffmpeg", "winldd"}
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "ms-playwright"
    for browser in json.loads(package.read_text(encoding="utf-8"))["browsers"]:
        if browser["name"] in wanted:
            folder = f"{browser['name'].replace('-', '_')}-{browser['revision']}"
            if (local / folder).is_dir():
                shutil.copytree(local / folder, _long(target / folder))
    env = dict(os.environ, PLAYWRIGHT_BROWSERS_PATH=str(target), PYTHONNOUSERSITE="1")
    env.pop("PYTHONPATH", None)
    subprocess.run([str(app / "python" / "python.exe"), "-m", "playwright", "install", "chromium"], cwd=app, env=env,
                   check=True)
    log(f"   {', '.join(sorted(p.name for p in target.iterdir()))}")


def _icon(app: Path) -> None:
    from PIL import Image

    Image.open(ROOT / "electron" / "assets" / "icon.png").save(
        app / "trinity.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])


def _check_paths(app: Path, log) -> None:
    longest = max((str(p.relative_to(app)) for p in app.rglob("*")), key=len)
    log(f"   längster Pfad im Programmordner: {len(longest)} Zeichen")
    if len(longest) > MAX_RELATIVE_PATH:
        raise SystemExit(f"Pfad zu lang für eine Installation unter %LOCALAPPDATA%: {longest}")


def _size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def _version() -> tuple[str, str, str, str]:
    """(Anzeige, VersionInfo x.x.x.x, Bauzeit UTC zum Vergleichen im Updater, Commit)."""
    from datetime import datetime, timezone

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                            check=True).stdout.strip()
    today = date.today()
    built = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return f"Beta {today:%d.%m.%Y} ({commit})", f"0.9.{today:%y%m}.{today.day}", built, commit


def keep_previous(manifest: Path, new_file: str) -> Path | None:
    """Schritt 21 (27.6): die bisherige latest.json wird zur previous.json (Rückkehr zur Vorversion, updater.check).
    Nur wenn sie auf eine andere Setup-Datei zeigt: ein zweiter Bau am selben Tag überschreibt die alte Datei."""
    try:
        old = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(old, dict) or not old.get("file") or old.get("file") == new_file:
        return None
    target = manifest.with_name(manifest.name.replace("latest", "previous", 1))
    shutil.copyfile(manifest, target)
    return target


def previous_manifest(manifest: Path, new_file: str) -> dict | None:
    """Security-Review 2026-11-21: der Build, zu dem die neue latest.json zurückführt (updater bietet nur ihn an).
    Die alte latest.json, wenn sie auf eine andere Setup-Datei zeigt, sonst die schon liegende previous.json.
    Schritt 22: ihr Commit ist der Anfang der Änderungsnotizen."""
    for path in (manifest, manifest.with_name(manifest.name.replace("latest", "previous", 1))):
        try:
            old = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(old, dict) and old.get("file") and (path != manifest or old.get("file") != new_file):
            return old
    return None


def _manifest_for(setup: Path, channel: str) -> Path:
    return setup.with_name("latest.json" if channel == "stable" else "latest-beta.json")


# Schritt 22 (27.6): aus „feat: Text (Produktreife, Schritt 20)“ wird „Text“; docs/test/chore sind keine Notiz
_NOTE_RE = re.compile(r"^(?:feat|fix)(?:\([^)]{1,40}\))?!?:\s*(.+?)(?:\s*\([^()]*Schritt [^()]*\))?\s*$")
_COMMIT_RE = re.compile(r"[0-9a-f]{4,40}")


def release_notes(since: str | None, until: str | None, notes_file: Path | None = None,
                  run=subprocess.run) -> list[str]:
    """Schritt 22 (27.6): Änderungsnotizen für die latest.json. Aus --notes DATEI (eine Notiz je Zeile), sonst aus den
    feat:/fix:-Commits seit dem Commit der alten latest.json. Ohne beides keine Notizen; ein Bau scheitert daran nie."""
    from backend.services import updater

    try:
        if notes_file:
            lines = notes_file.read_text(encoding="utf-8").splitlines()
        elif _COMMIT_RE.fullmatch(str(since or "")) and _COMMIT_RE.fullmatch(str(until or "")):
            log = run(["git", "log", "--no-merges", "--format=%s", f"{since}..{until}"], cwd=ROOT, capture_output=True,
                      text=True, encoding="utf-8", check=True, timeout=60).stdout
            lines = [m.group(1) for m in map(_NOTE_RE.match, log.splitlines()) if m]
        else:
            return []
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"   Änderungsnotizen übersprungen: {exc}")
        return []
    return [line.strip()[:updater.MAX_NOTE_CHARS] for line in lines if line.strip()][:updater.MAX_NOTES]


def write_manifest(setup: Path, version: str, built: str, commit: str, channel: str = "stable",
                   notes: list[str] | None = None) -> Path:
    """latest.json (Kanal beta: latest-beta.json) neben die Setup-Datei (backend/services/updater.py liest sie von der
    Update-Adresse). Die alte wird vorher zur previous.json."""
    import hashlib

    digest = hashlib.sha256()
    with open(setup, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    import base64

    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    from backend.services import updater

    manifest = _manifest_for(setup, channel)
    old = previous_manifest(manifest, setup.name)
    data = {"version": version, "build": built, "commit": commit, "file": setup.name, "sha256": digest.hexdigest(),
            "size": setup.stat().st_size, "channel": channel, "previous_build": old.get("build") if old else None,
            "notes": [str(n)[:updater.MAX_NOTE_CHARS] for n in (notes or [])][:updater.MAX_NOTES],
            "compat": updater.compat_data()}
    key = load_pem_private_key(SIGNING_KEY.read_bytes(), password=None)
    data["signature"] = base64.b64encode(key.sign(updater.canonical(data))).decode("ascii")
    # Security-Review 2026-11-21: zweite Signatur über Kanal und Vorgänger, die erste lesen ältere Installationen weiter
    data["link_signature"] = base64.b64encode(key.sign(updater.canonical(data, updater.LINK_FIELDS))).decode("ascii")
    updater.verify_signature(data)           # passt der private Schlüssel zum öffentlichen im Programm?
    # Schritt 22 (27.6): dritte Signatur über Änderungsnotizen und Kompatibilität
    data["info_signature"] = base64.b64encode(key.sign(updater.canonical(data, updater.INFO_FIELDS))).decode("ascii")
    updater.verify_signature(data, field="link_signature", fields=updater.LINK_FIELDS)
    updater.verify_signature(data, field="info_signature", fields=updater.INFO_FIELDS)
    keep_previous(manifest, setup.name)
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def write_module_index(modules_dir: Path, key_path: Path = SIGNING_KEY, public_key: Path | None = None) -> Path:
    """Marketplace 4c (ADR 0005 §9): modules/index.json mit Version und sha256 jedes mitgelieferten Manifests,
    dazu index.json.sig (Ed25519 über die rohen Bytes, Schlüssel der Updates). Ein Modul, das die Prüfung beim
    Laden nicht besteht, bricht den Bau ab — ein Setup liefert nie ein Modul aus, das beim Start „defekt“ wäre."""
    import base64
    import hashlib

    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    from backend.services import extensions, updater

    modules_dir.mkdir(parents=True, exist_ok=True)
    index = {}
    for folder in sorted(modules_dir.iterdir()):
        if not folder.is_dir() or folder.name.startswith("."):
            continue
        ext = extensions.load_extension(folder, "bundled")
        problems = list(ext.errors)
        if ext.valid and ext.manifest_version != 2:
            problems.append("braucht Manifest v2")
        if ext.valid and ext.publisher != "trinity":
            problems.append("Publisher muss „trinity“ sein")
        if problems:
            raise SystemExit(f"Mitgeliefertes Modul {folder.name}: {'; '.join(problems)}")
        raw = (folder / "manifest.json").read_bytes()
        index[ext.id] = {"version": ext.version, "manifest_sha256": hashlib.sha256(raw).hexdigest()}
    data = json.dumps(index, sort_keys=True, indent=2, ensure_ascii=False).encode("utf-8") + b"\n"
    key = load_pem_private_key(key_path.read_bytes(), password=None)
    sig = base64.b64encode(key.sign(data)).decode("ascii")
    if not updater.verify_bytes(data, sig, public_key or updater.PUBLIC_KEY):
        raise SystemExit("Signatur der mitgelieferten Module passt nicht zum öffentlichen Schlüssel im Programm.")
    (modules_dir / extensions.MODULE_INDEX).write_bytes(data)
    (modules_dir / extensions.MODULE_INDEX_SIG).write_text(sig + "\n", encoding="ascii")
    return modules_dir / extensions.MODULE_INDEX


def find_iscc(explicit: Path | None) -> Path:
    for candidate in ([explicit] if explicit else []) + list(ISCC_CANDIDATES):
        if candidate and candidate.exists():
            return candidate
    raise SystemExit("Inno Setup 6 (ISCC.exe) nicht gefunden — https://jrsoftware.org/isdl.php oder --iscc angeben.")


def build(stage: Path, out: Path, iscc: Path, log=print, github: bool = False, channel: str = "stable",
          notes_file: Path | None = None) -> Path:
    if not SIGNING_KEY.exists():
        raise SystemExit(f"Signaturschlüssel fehlt ({SIGNING_KEY}) — ohne ihn prüfen Installationen keine Updates.")
    for need in (ROOT / "venv" / "Lib" / "site-packages", ROOT / "electron" / "node_modules" / "electron" / "dist"):
        if not need.is_dir():
            raise SystemExit("Trinity ist hier nicht vollständig installiert (install.bat ausführen).")
    stage = _fresh_stage(stage)
    app = stage / "app"
    log("1/8 Programm (nur Dateien aus Git) ...")
    _git_archive(app)
    write_module_index(app / "modules")
    log(f"2/8 Python {sys.version.split()[0]} ...")
    shutil.copytree(sys.base_prefix, _long(app / "python"), ignore=PYTHON_SKIP)
    log("3/8 Kern-Pakete (getestete Versionen) ...")
    _packages(app, _constraints(stage / "constraints.txt"), log)
    log("4/8 Oberfläche (Electron) ...")
    shutil.copytree(ROOT / "electron" / "node_modules", _long(app / "electron" / "node_modules"), ignore=CACHE_SKIP)
    log("5/8 Stimmen ...")
    _voices(app, log)
    log("6/8 Spracherkennung (Whisper) ...")
    _whisper(app, log)
    log("7/8 Browser für die Recherche ...")
    _browsers(app, log)
    _icon(app)
    version, numeric, built, commit = _version()
    (app / "VERSION").write_text(json.dumps({"version": version, "build": built, "commit": commit},
                                            ensure_ascii=False), encoding="utf-8")
    setup_prune.write_list(app)       # Befund A: das Setup räumt danach weg, was nicht in dieser Liste steht
    _check_paths(app, log)
    log(f"   Programmordner: {_size(app) / 1e9:.2f} GB")
    log("8/8 Setup-Datei (Inno Setup) ...")
    out.mkdir(parents=True, exist_ok=True)
    name = f"Trinity-Setup-{date.today():%Y-%m-%d}" + ("-beta" if channel == "beta" else "")
    iscc_args = [str(iscc), "/Qp", f"/DStageDir={app}", f"/DOutputName={name}", f"/DAppVersion={version}",
                 f"/DVersionInfo={numeric}"]
    subprocess.run([*iscc_args, f"/DOutputDir={out}", str(ISS)], check=True)
    result = out / f"{name}.exe"
    old = previous_manifest(_manifest_for(result, channel), result.name)
    write_manifest(result, version, built, commit, channel,
                   notes=release_notes(old.get("commit") if old else None, commit, notes_file))
    log(f"Fertig: {result} ({result.stat().st_size / 1e9:.2f} GB)")
    log("   Hochladen: Setup-Datei, latest*.json und previous*.json. Die alte Setup-Datei bleibt für die Vorversion liegen.")
    if github:   # GitHub nimmt je Release-Datei höchstens 2 GiB: dasselbe Setup in Teilen, ohne latest.json (Updater lädt eine Datei)
        log("   Teile für GitHub ...")
        subprocess.run([*iscc_args, f"/DOutputDir={out / 'github'}", "/DSpan=1", str(ISS)], check=True)
        for part in sorted((out / "github").glob(f"{name}*")):
            log(f"   {part.name} ({part.stat().st_size / 1e9:.2f} GB)")
    return result


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Trinity-Setup.exe bauen (Inno Setup)")
    parser.add_argument("--stage", type=Path, default=BUILD / "stage")
    parser.add_argument("--out", type=Path, default=BUILD / "out")
    parser.add_argument("--iscc", type=Path)
    parser.add_argument("--keep-stage", action="store_true", help="Bauordner nach dem Bau behalten")
    parser.add_argument("--github", action="store_true", help="zusätzlich in Teilen unter 2 GiB nach out/github")
    parser.add_argument("--channel", choices=("stable", "beta"), default="stable",
                        help="Update-Kanal: beta schreibt latest-beta.json statt latest.json")
    parser.add_argument("--notes", type=Path,
                        help="Änderungsnotizen, eine je Zeile (sonst aus den feat:/fix:-Commits seit dem letzten Build)")
    args = parser.parse_args(argv)
    build(args.stage, args.out, find_iscc(args.iscc), github=args.github, channel=args.channel, notes_file=args.notes)
    if not args.keep_stage:
        shutil.rmtree(_long(args.stage.resolve()), ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

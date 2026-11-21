"""Zieldatei 27.5 — Backup, Export und Wiederherstellung (PROTOTYP 2026-11-17).

Ein Backup ist ein Zip unter `outputs/backups/` mit `manifest.json` (sha256 und Größe je Datei) und den Bereichen
aus einer festen Liste: Vault, Zustandsdateien aus `memory/`, Settings ohne Geheimnisse, Erweiterungen und zwei
Dateien aus `config/`. Das Gesprächsprotokoll ist nur auf Wunsch dabei und wird nie zurückgespielt.

Sicherheit (Regel 34.9: Sicherheit vor Korrektheit vor Stabilität):
- Settings verlieren beim Export alle Schlüssel (Keystore-Pfade, `dashboard.auth`, alles, was wie ein Key heißt).
- Vor dem Speichern prüft ein Lecktest jede Datei gegen die echten Schlüsselwerte und bekannte Key-Muster. Ein Fund
  bricht das Backup ab, gemeldet werden nur Dateipfade, nie Werte.
- Nach jedem Backup und vor jeder Wiederherstellung: Manifest, sichere Pfade, Prüfsummen und eine
  Probe-Wiederherstellung in einen leeren Ordner.
- Wiederherstellen braucht `confirm=True`, legt vorher selbst ein Backup an, überschreibt nur und löscht nie.
  Freigaben (Erweiterungen, Datenschleuse, Wallet, Updates, Geräte, Keys) kommen nie aus einem Backup zurück.
- Security-Review 2026-11-17: Aus den Settings kommen nur Panel-Schalter mit gültigem Wert zurück (dieselbe Prüfung
  wie `settings_update`, `settings_filter`), nie Programmpfade (`apps.json`, freie Pfade in Settings). Versteckte
  Ordner außer `.archiv` (Ziele-Archiv) sind weder im Backup noch in einem geprüften Archiv erlaubt.
- Zieldatei 44 (PROTOTYP 2026-11-21): Suchindizes (`vault/rag_index/`) sind abgeleitet, nur auf Wunsch im Backup
  (Manifest-Eintrag `derived: true`) und kommen nie zurück. `plan()` prüft vor einer Migration, `check_after` nach
  dem Wiederherstellen jede zurückgespielte Datei gegen das Manifest.

Format: docs/product/backup-format.md.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import tempfile
import threading
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable

from backend.services import keystore

logger = logging.getLogger(__name__)

FORMAT = "trinity-backup"
FORMAT_VERSION = 1
MANIFEST = "manifest.json"
AREAS = ("vault", "memory", "settings", "extensions", "config", "interactions")
DEFAULT_AREAS = ("vault", "memory", "settings", "extensions", "config")
RESTORABLE = ("vault", "memory", "settings", "extensions", "config")    # interactions: nur Export
MEMORY_FILES = ("audio_mute.json", "builder_graph.json", "day_cycle.json", "fugu_router.json", "notices.json")
CONFIG_FILES = ("apps.json", "pronunciation_map.json")
# apps.json enthält Programmpfade, die Trinity startet: nur Export, nie aus einem Archiv zurück.
RESTORE_CONFIG = ("pronunciation_map.json",)
SKIP_DIRS = {".trash", ".git", ".obsidian", "__pycache__"}   # .obsidian: Plugins können eigene Keys speichern
ALLOWED_DOT_NAMES = {".archiv"}                              # goal_agent.ARCHIVE_DIR (Ziele/.archiv)
SKIP_SUFFIXES = (".tmp", ".part", ".pyc")
# Zieldatei 44.2 (2026-11-21): abgeleitete Daten (Suchindizes) entstehen neu aus dem Vault. Nur auf Wunsch im
# Backup, nie zurückgespielt: ein alter Index mischt sich mit neuen Dateien und brächte gelöschte Fakten zurück.
# shortcut: ein eigenes `rag.index_path` im Vault erkennt das Präfix nicht, dann Liste hier erweitern
DERIVED_PREFIXES = ("vault/rag_index/",)
DERIVED_REASON = "abgeleitet (Suchindex), wird neu erzeugt"
# 44.4: was nie mit umzieht — Texte für die Prüfung vor einer Migration
NEVER_RESTORED = ("Schlüssel und Tokens (eigenes Verfahren, Abschnitt 4.4)", "PIN des Web-Dashboards",
                  "Freigaben: Ordner, Erweiterungen, Datenschleuse, Geräte, Updates",
                  "Programmpfade (config/apps.json)", "Pfade in den Einstellungen",
                  "abgeleitete Daten (Suchindex)", "Gesprächsprotokoll")
_ABS_PATH = re.compile(r"^([A-Za-z]:[\\/]|\\\\)")


def is_derived(rel: str) -> bool:
    return isinstance(rel, str) and rel.lower().startswith(DERIVED_PREFIXES)
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_ENTRIES = 50_000
MAX_TOTAL_BYTES = 4 * 1024 ** 3
SECRET_KEY = re.compile(r"(^|_)(api_key|key|token|secret|password|passphrase|pin_hash|pin_salt|credentials?)$", re.I)
SECRET_PATTERNS = (re.compile(rb"sk-[A-Za-z0-9_-]{20,}"), re.compile(rb"gsk_[A-Za-z0-9]{20,}"),
                   re.compile(rb"AIza[0-9A-Za-z_-]{35}"), re.compile(rb"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"))
_SHA256 = re.compile(r"[0-9a-f]{64}")


def strip_secrets(settings: dict[str, Any]) -> dict[str, Any]:
    """Kopie der Settings ohne Schlüssel: Keystore-Pfade, `dashboard.auth` und jeder Text-/Listen-/Objektwert, dessen
    Name wie ein Key aussieht. Schalter und Zahlen (`websocket.require_token`) bleiben."""
    clean = copy.deepcopy(settings) if isinstance(settings, dict) else {}
    for path in keystore.secret_paths(clean):
        *parents, last = path.split(".")
        node = clean
        for part in parents:
            node = node.get(part) if isinstance(node, dict) else None
        if isinstance(node, dict):
            node.pop(last, None)
    if isinstance(clean.get("dashboard"), dict):
        clean["dashboard"].pop("auth", None)

    def walk(node):
        if isinstance(node, dict):
            for key in list(node):
                if SECRET_KEY.search(str(key)) and isinstance(node[key], (str, list, dict)):
                    del node[key]
                else:
                    walk(node[key])
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(clean)
    return clean


def _excluded(name: str) -> bool:
    """Ordner oder Datei, die nie ins Backup gehört und nie aus einem Archiv kommt (Windows: Groß/Klein egal)."""
    low = name.lower()
    return (low in SKIP_DIRS or low.endswith(SKIP_SUFFIXES)
            or (low.startswith(".") and low not in ALLOWED_DOT_NAMES))


def safe_member(path: str) -> bool:
    """Nur `bereich/relativer/pfad` mit `/`: kein `..`, kein Laufwerk, kein absoluter Pfad, kein Backslash, kein
    versteckter Ordner (`.obsidian`, `.git` …) und keine Datei, die das Backup selbst auslässt."""
    if not isinstance(path, str) or not path or "\\" in path or ":" in path or path.startswith("/"):
        return False
    parts = path.split("/")
    # Security-Review 2026-11-17: `~` + Ziffer ist ein Windows-Kurzname (8.3), `OBSIDI~1` wäre sonst `.obsidian`
    return (len(parts) >= 2 and parts[0] in AREAS
            and all(p not in ("", ".", "..") and p == p.rstrip(". ") and not _excluded(p)
                    and not re.search(r"~\d", p) for p in parts))


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _is_link(path: Path) -> bool:
    return os.path.islink(path) or bool(getattr(os.path, "isjunction", lambda _p: False)(path))


class BackupService:
    def __init__(self, project_root: Path, vault_path: Path | str | None, *, out_dir: Path | None = None,
                 settings_path: Path | None = None, secrets_fn: Callable[[], Iterable[Any]] = lambda: (),
                 settings_writer: Callable[[dict], bool] | None = None, refresh_fn: Callable[[], Any] | None = None,
                 settings_filter: Callable[[dict], tuple[dict, list[str]]] | None = None,
                 enabled: bool = True, max_file_bytes: int = MAX_FILE_BYTES):
        self.project_root = Path(project_root)
        self.vault_path = Path(vault_path) if vault_path else None
        self.out_dir = Path(out_dir) if out_dir else self.project_root / "outputs" / "backups"
        self.settings_path = Path(settings_path) if settings_path else self.project_root / "config" / "settings.json"
        self.secrets_fn = secrets_fn
        self.settings_writer = settings_writer
        self.settings_filter = settings_filter      # ohne Filter kommen keine Einstellungen zurück
        self.refresh_fn = refresh_fn
        self.enabled = enabled
        self.max_file_bytes = max_file_bytes
        self._lock = threading.RLock()          # Backup und Wiederherstellung nie gleichzeitig

    # ── Liste ────────────────────────────────────────────────────────────────
    def list(self) -> list[dict[str, Any]]:
        if not self.out_dir.is_dir():
            return []
        items = []
        for path in self.out_dir.glob("*.zip"):
            if path.is_file() and not _is_link(path):
                info = path.stat()
                items.append({"name": path.name, "size": info.st_size,
                              "created": datetime.fromtimestamp(info.st_mtime).isoformat(timespec="seconds")})
        return sorted(items, key=lambda i: (i["created"], i["name"]), reverse=True)

    def _resolve(self, name: Any) -> Path:
        """Nur Dateinamen aus der Backup-Liste, nie ein frei gewählter Pfad (kommt über WebSocket)."""
        if not isinstance(name, str) or name != Path(name).name or not name.endswith(".zip") or name.startswith("."):
            raise ValueError("Unbekanntes Backup.")
        path = self.out_dir / name
        if not path.is_file() or _is_link(path):
            raise ValueError("Unbekanntes Backup.")
        return path

    # ── Backup anlegen ───────────────────────────────────────────────────────
    def create(self, areas: Iterable[str] | None = None, interactions: bool = False, label: str = "",
               derived: bool = False) -> dict[str, Any]:
        wanted = [a for a in (areas or DEFAULT_AREAS) if a in AREAS and a != "interactions"]
        if interactions:
            wanted.append("interactions")
        if not wanted:
            return {"ok": False, "error": "Kein Bereich gewählt."}
        with self._lock:
            return self._create(wanted, label, derived=derived)

    def _sources(self, areas: list[str]) -> tuple[list[tuple[str, Path | bytes]], list[dict[str, str]]]:
        files: list[tuple[str, Path | bytes]] = []
        skipped: list[dict[str, str]] = []

        def walk(area: str, root: Path):
            for folder, dirs, names in os.walk(root):
                dirs[:] = sorted(d for d in dirs if not _excluded(d) and not _is_link(Path(folder) / d))
                for name in sorted(names):
                    path = Path(folder) / name
                    rel = f"{area}/{path.relative_to(root).as_posix()}"
                    if _excluded(name):
                        continue
                    if _is_link(path):
                        skipped.append({"path": rel, "reason": "Verknüpfung"})
                    elif not safe_member(rel):
                        skipped.append({"path": rel, "reason": "Dateiname nicht übertragbar"})
                    else:
                        files.append((rel, path))

        for area in areas:
            if area == "vault":
                if self.vault_path and self.vault_path.is_dir():
                    walk("vault", self.vault_path)
                else:
                    skipped.append({"path": "vault", "reason": "kein Vault verbunden"})
            elif area == "extensions":
                if (self.project_root / "extensions").is_dir():
                    walk("extensions", self.project_root / "extensions")
            elif area in ("memory", "config"):
                for name in MEMORY_FILES if area == "memory" else CONFIG_FILES:
                    path = self.project_root / area / name
                    if path.is_file() and not _is_link(path):
                        files.append((f"{area}/{name}", path))
            elif area == "interactions":
                path = self.project_root / "logs" / "interactions.json"
                if path.is_file():
                    files.append(("interactions/interactions.json", path))
            elif area == "settings":
                try:
                    raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
                except FileNotFoundError:
                    skipped.append({"path": "settings", "reason": "keine settings.json"})
                    continue
                except (OSError, ValueError):
                    skipped.append({"path": "settings", "reason": "settings.json unlesbar"})
                    continue
                files.append(("settings/settings.json",
                              json.dumps(strip_secrets(raw), ensure_ascii=False, indent=2).encode("utf-8")))
        return files, skipped

    def _secret_values(self) -> list[bytes]:
        values = set()
        try:
            for value in self.secrets_fn() or ():
                if (isinstance(value, str) and len(value.strip()) >= 8 and value != keystore.REF
                        and "DEIN" not in value.upper() and "YOUR" not in value.upper()):
                    values.add(value.strip().encode("utf-8"))
        except Exception as exc:  # noqa: BLE001 — ohne Schlüsselliste kein Backup (lieber keins als ein undichtes)
            raise RuntimeError("Schlüsselliste für den Lecktest nicht lesbar.") from exc
        return sorted(values)

    def _target_name(self, label: str) -> Path:
        stem = "trinity-backup-" + datetime.now().strftime("%Y%m%d-%H%M%S") + (f"-{label}" if label else "")
        path, n = self.out_dir / f"{stem}.zip", 2
        while path.exists():
            path, n = self.out_dir / f"{stem}-{n}.zip", n + 1
        return path

    def _create(self, areas: list[str], label: str = "", derived: bool = False) -> dict[str, Any]:
        try:
            secrets = self._secret_values()
        except RuntimeError as exc:
            return {"ok": False, "error": str(exc)}
        files, skipped = self._sources(areas)
        if not derived:
            kept = [(rel, src) for rel, src in files if not is_derived(rel)]
            if len(kept) != len(files):
                skipped.append({"path": DERIVED_PREFIXES[0].rstrip("/"), "reason": DERIVED_REASON,
                                "files": len(files) - len(kept)})
            files = kept
        self.out_dir.mkdir(parents=True, exist_ok=True)
        target = self._target_name(label)
        part = target.with_name(target.name + ".part")
        entries, leaks = [], []
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as zf:
                for rel, source in files:
                    if isinstance(source, Path):
                        try:
                            if source.stat().st_size > self.max_file_bytes:
                                skipped.append({"path": rel, "reason": "zu groß"})
                                continue
                            data = source.read_bytes()
                        except OSError:
                            skipped.append({"path": rel, "reason": "nicht lesbar"})
                            continue
                    else:
                        data = source
                    if any(s in data for s in secrets) or any(p.search(data) for p in SECRET_PATTERNS):
                        leaks.append(rel)
                        continue
                    zf.writestr(rel, data)
                    entries.append({"path": rel, "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                                    **({"derived": True} if is_derived(rel) else {})})
                if not leaks:
                    manifest = {"format": FORMAT, "format_version": FORMAT_VERSION,
                                "created": datetime.now().isoformat(timespec="seconds"), "areas": areas,
                                "files": entries, "skipped": skipped}
                    zf.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
        except OSError as exc:
            part.unlink(missing_ok=True)
            logger.warning("Backup fehlgeschlagen: %s", exc)
            return {"ok": False, "error": f"Backup konnte nicht geschrieben werden: {exc.strerror or exc}"}
        if leaks:
            part.unlink(missing_ok=True)
            logger.warning("Backup abgebrochen: möglicher Schlüssel in %d Datei(en)", len(leaks))
            return {"ok": False, "leaks": leaks,
                    "error": "Abgebrochen: in diesen Dateien steht etwas, das wie ein Schlüssel aussieht. "
                             "Bitte dort entfernen und erneut sichern."}
        os.replace(part, target)
        check = self._check_path(target)
        if not check["ok"]:
            target.unlink(missing_ok=True)
            return {"ok": False, "error": "Probe-Wiederherstellung fehlgeschlagen, Backup verworfen.",
                    "problems": check["problems"]}
        logger.info("Backup %s: %d Dateien, Bereiche %s", target.name, len(entries), ",".join(areas))
        return {"ok": True, "name": target.name, "files": len(entries), "areas": areas, "skipped": skipped}

    # ── Prüfen ──────────────────────────────────────────────────────────────
    def check(self, name: str) -> dict[str, Any]:
        try:
            path = self._resolve(name)
        except ValueError as exc:
            return {"ok": False, "problems": [str(exc)]}
        with self._lock:
            return self._check_path(path)

    def _check_path(self, path: Path) -> dict[str, Any]:
        """Manifest, sichere Pfade, Prüfsummen und Probe-Wiederherstellung in einen leeren Ordner."""
        try:
            with zipfile.ZipFile(path) as zf:
                manifest, problems = self._inspect(zf)
                if problems:
                    return {"ok": False, "problems": problems}
                with tempfile.TemporaryDirectory(prefix="trinity-backup-probe-") as probe:
                    problems = self._extract(zf, manifest, Path(probe), AREAS)
                    for entry in manifest["files"] if not problems else ():
                        if _sha256(Path(probe) / entry["path"]) != entry["sha256"]:
                            problems.append(f"{entry['path']}: nach dem Auspacken anders")
        except (OSError, zipfile.BadZipFile, ValueError) as exc:
            return {"ok": False, "problems": [f"Archiv unlesbar: {exc}"]}
        return {"ok": not problems, "problems": problems, "files": len(manifest["files"]),
                "areas": manifest["areas"], "created": manifest.get("created", "")}

    # ── Prüfen vor einer Migration (Zieldatei 44.4, PROTOTYP 2026-11-21) ─────
    def plan(self, name: str) -> dict[str, Any]:
        """Nur lesen: was dieses Backup hier zurückbringt, was nie mitkommt, welche Pfade auf diesem Gerät fehlen und
        welche lokalen Modelle es erwartet. Pfade nur als Name der Einstellung, nie ihr Wert."""
        try:
            path = self._resolve(name)
        except ValueError as exc:
            return {"ok": False, "problems": [str(exc)]}
        with self._lock:
            check = self._check_path(path)
            if not check["ok"]:
                return {"ok": False, "problems": check["problems"]}
            try:
                with zipfile.ZipFile(path) as zf:
                    manifest = json.loads(zf.read(MANIFEST).decode("utf-8"))
                    listed = {e["path"] for e in manifest["files"]}
                    raw = zf.read("settings/settings.json") if "settings/settings.json" in listed else None
            except (OSError, zipfile.BadZipFile, ValueError, KeyError) as exc:
                return {"ok": False, "problems": [f"Archiv unlesbar: {exc}"]}
        areas: dict[str, dict[str, Any]] = {}
        for entry in manifest["files"]:
            area = entry["path"].split("/", 1)[0]
            item = areas.setdefault(area, {"area": area, "files": 0, "bytes": 0, "derived": 0,
                                           "restore": area in RESTORABLE})
            item["files"] += 1
            item["bytes"] += entry["size"]
            item["derived"] += is_derived(entry["path"])
        settings, paths, models = {}, [], []
        if raw is not None:
            try:
                data = strip_secrets(json.loads(raw.decode("utf-8")))
            except (ValueError, UnicodeDecodeError):
                data = {}
            if self.settings_filter:
                patch, rejected = self.settings_filter(data)
                settings = {"restored": len(_leaf_keys(patch)), "kept_here": len(rejected)}
            paths = _path_settings(data)
            llm = data.get("local_llm") if isinstance(data.get("local_llm"), dict) else {}
            models = sorted({v for k, v in llm.items() if k.endswith("_model") and isinstance(v, str) and v})
        return {"ok": True, "created": manifest.get("created", ""), "areas": list(areas.values()),
                "never": list(NEVER_RESTORED), "settings": settings, "paths": paths, "models": models}

    def _inspect(self, zf: zipfile.ZipFile) -> tuple[dict | None, list[str]]:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRIES:
            return None, ["Zu viele Einträge."]
        if sum(i.file_size for i in infos) > MAX_TOTAL_BYTES:
            return None, ["Ausgepackt zu groß."]
        names = [i.filename for i in infos]
        if MANIFEST not in names:
            return None, ["manifest.json fehlt."]
        try:
            manifest = json.loads(zf.read(MANIFEST).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return None, ["manifest.json unlesbar."]
        if (not isinstance(manifest, dict) or manifest.get("format") != FORMAT
                or manifest.get("format_version") != FORMAT_VERSION):
            return None, ["Unbekanntes Format oder unbekannte Version."]
        areas, files = manifest.get("areas"), manifest.get("files")
        if not isinstance(areas, list) or not all(a in AREAS for a in areas) or not isinstance(files, list):
            return None, ["Manifest unvollständig."]
        problems = []
        if len(set(names)) != len(names):
            problems.append("Doppelte Einträge im Archiv.")
        listed = set()
        for entry in files:
            if not (isinstance(entry, dict) and safe_member(entry.get("path"))
                    and isinstance(entry.get("sha256"), str) and _SHA256.fullmatch(entry["sha256"])
                    and isinstance(entry.get("size"), int) and entry["size"] >= 0):
                problems.append(f"Ungültiger Manifest-Eintrag: {str(entry)[:80]}")
                continue
            if entry["path"].split("/", 1)[0] not in areas:
                problems.append(f"{entry['path']}: Bereich nicht im Manifest")
            listed.add(entry["path"])
        if len(listed) != len(files):
            problems.append("Manifest nennt Dateien doppelt.")
        for info in infos:
            if info.filename == MANIFEST:
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                problems.append(f"{info.filename}: Verknüpfung im Archiv")
            elif not safe_member(info.filename):
                problems.append(f"{info.filename[:80]}: unsicherer Pfad")
            elif info.filename not in listed:
                problems.append(f"{info.filename}: nicht im Manifest")
        problems += [f"{p}: fehlt im Archiv" for p in sorted(listed - set(names))]
        return manifest, problems

    def _extract(self, zf: zipfile.ZipFile, manifest: dict, dest: Path, areas: Iterable[str]) -> list[str]:
        problems, root = [], dest.resolve()
        for entry in manifest["files"]:
            rel = entry["path"]
            if rel.split("/", 1)[0] not in areas:
                continue
            target = dest / rel
            if not target.resolve().is_relative_to(root):
                problems.append(f"{rel}: unsicherer Pfad")
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            digest, size = hashlib.sha256(), 0
            try:
                with zf.open(rel) as src, open(target, "wb") as out:
                    while chunk := src.read(1 << 20):
                        size += len(chunk)
                        if size > entry["size"]:
                            break                       # mehr als angegeben: nicht weiter auspacken
                        digest.update(chunk)
                        out.write(chunk)
            except (OSError, zipfile.BadZipFile) as exc:
                problems.append(f"{rel}: nicht lesbar ({exc})")
                continue
            if size != entry["size"] or digest.hexdigest() != entry["sha256"]:
                problems.append(f"{rel}: Prüfsumme passt nicht")
        return problems

    # ── Wiederherstellen ─────────────────────────────────────────────────────
    def restore(self, name: str, areas: Iterable[str] | None = None, confirm: bool = False) -> dict[str, Any]:
        if confirm is not True:
            return {"ok": False, "error": "Wiederherstellen braucht deine Bestätigung."}
        try:
            path = self._resolve(name)
        except ValueError as exc:
            return {"ok": False, "error": str(exc)}
        with self._lock:
            try:
                with zipfile.ZipFile(path) as zf:
                    manifest, problems = self._inspect(zf)
                    if problems:
                        return {"ok": False, "error": "Backup ist beschädigt oder unsicher.", "problems": problems}
                    chosen = [a for a in (areas or manifest["areas"]) if a in RESTORABLE and a in manifest["areas"]]
                    if not chosen:
                        return {"ok": False, "error": "Nichts zum Wiederherstellen gewählt."}
                    with tempfile.TemporaryDirectory(prefix="trinity-backup-restore-") as staging:
                        problems = self._extract(zf, manifest, Path(staging), chosen)
                        if problems:
                            return {"ok": False, "error": "Backup ist beschädigt.", "problems": problems}
                        safety = self._create(list(DEFAULT_AREAS), "vor-wiederherstellung")
                        if not safety["ok"]:
                            return {"ok": False, "error": "Das Sicherheits-Backup vor dem Wiederherstellen ging nicht: "
                                                          + safety.get("error", ""), "leaks": safety.get("leaks", [])}
                        report = self._apply(Path(staging), chosen, manifest)
            except (OSError, ValueError, zipfile.BadZipFile) as exc:
                return {"ok": False, "error": f"Wiederherstellen fehlgeschlagen: {exc}"}
        if self.refresh_fn:
            try:
                self.refresh_fn()
            except Exception as exc:  # noqa: BLE001 — Regel 4
                logger.warning("Nach dem Wiederherstellen nicht aufgefrischt: %s", exc)
        logger.info("Backup %s wiederhergestellt: %s", path.name, ",".join(chosen))
        return {"ok": True, "areas": chosen, "safety_backup": safety["name"], "restart": True, **report}

    def _apply(self, staging: Path, areas: list[str], manifest: dict | None = None) -> dict[str, Any]:
        written, restored_settings, rejected_settings, not_restored = 0, [], [], []
        derived_skipped, placed = 0, {}

        def place(src: Path, dst: Path, root: Path, rel: str) -> None:
            nonlocal written
            target, base = dst.resolve(), root.resolve()
            # zweite Sperre: der aufgelöste Pfad (Kurznamen ausgeschrieben) darf in keinen versteckten Ordner führen
            if (not target.is_relative_to(base) or _is_link(dst)
                    or any(_excluded(p) for p in target.relative_to(base).parts)):
                return
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".restore.tmp")
            shutil.copyfile(src, tmp)
            os.replace(tmp, dst)
            written += 1
            placed[rel] = dst

        def tree(area: str, root: Path) -> None:
            nonlocal derived_skipped
            base = staging / area
            for src in sorted(p for p in base.rglob("*") if p.is_file()) if base.is_dir() else ():
                rel = f"{area}/{src.relative_to(base).as_posix()}"
                if is_derived(rel):            # auch alte Backups ohne Markierung: Präfix entscheidet
                    derived_skipped += 1
                    continue
                place(src, root / src.relative_to(base), root, rel)

        for area in areas:
            if area == "vault" and self.vault_path:
                tree("vault", self.vault_path)
            elif area == "extensions":
                tree("extensions", self.project_root / "extensions")
            elif area in ("memory", "config"):
                for name in MEMORY_FILES if area == "memory" else RESTORE_CONFIG:
                    if (staging / area / name).is_file():
                        place(staging / area / name, self.project_root / area / name, self.project_root / area,
                              f"{area}/{name}")
                if area == "config":
                    not_restored += [f"config/{n}" for n in CONFIG_FILES
                                     if n not in RESTORE_CONFIG and (staging / "config" / n).is_file()]
            elif area == "settings" and (staging / "settings" / "settings.json").is_file():
                data = strip_secrets(json.loads((staging / "settings" / "settings.json").read_text(encoding="utf-8")))
                patch, rejected_settings = self.settings_filter(data) if self.settings_filter else ({}, [])
                restored_settings = sorted(_leaf_keys(patch))
                writer = self.settings_writer
                if writer is None:
                    from backend.services import config
                    writer = config.update_settings
                if patch and not writer(patch):
                    raise OSError("Einstellungen konnten nicht gespeichert werden.")
        return {"written": written, "settings_restored": restored_settings,
                "settings_rejected": sorted(rejected_settings), "not_restored": not_restored,
                "derived_skipped": derived_skipped, "check_after": self._check_after(manifest, areas, placed)}

    def _check_after(self, manifest: dict | None, areas: list[str], placed: dict[str, Path]) -> dict[str, Any]:
        """44.4 nach der Migration: jede Datei, die zurückkommen sollte, liegt da und hat die Prüfsumme aus dem
        Manifest. Settings zählen nicht (nur Panel-Schalter kommen zurück)."""
        problems, expected = [], 0
        for entry in (manifest or {}).get("files", []):
            rel = entry["path"]
            area, _, name = rel.partition("/")
            if (area not in areas or area == "settings" or is_derived(rel)
                    or (area == "config" and name not in RESTORE_CONFIG)
                    or (area == "memory" and name not in MEMORY_FILES)):
                continue
            expected += 1
            if rel not in placed:
                problems.append(f"{rel}: nicht zurückgespielt")
            elif _sha256(placed[rel]) != entry["sha256"]:
                problems.append(f"{rel}: nach dem Zurückspielen anders")
        return {"ok": not problems, "files": expected, "problems": problems[:50]}


def _path_settings(data: dict) -> list[dict[str, Any]]:
    """Einstellungen mit absolutem Pfad: Name, Anzahl, wie viele hier fehlen. Netzpfade (\\\\server) werden nie
    angefasst — ein Zugriff aus einem fremden Backup könnte Anmeldedaten an einen fremden Rechner schicken."""
    found: dict[str, dict[str, Any]] = {}

    def walk(node, key: str) -> None:
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, f"{key}.{k}" if key else str(k))
        elif isinstance(node, list):
            for item in node:
                walk(item, f"{key}[]")
        elif isinstance(node, str) and _ABS_PATH.match(node):
            item = found.setdefault(key, {"key": key, "count": 0, "missing": 0, "unchecked": 0})
            item["count"] += 1
            if node.startswith("\\\\"):
                item["unchecked"] += 1
            elif not Path(node).exists():
                item["missing"] += 1

    walk(data, "")
    return sorted(found.values(), key=lambda i: i["key"])


def _leaf_keys(node: dict, prefix: str = "") -> list[str]:
    keys = []
    for key, value in node.items():
        keys += _leaf_keys(value, f"{prefix}{key}.") if isinstance(value, dict) else [f"{prefix}{key}"]
    return keys

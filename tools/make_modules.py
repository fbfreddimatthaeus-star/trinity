"""Katalogpakete bauen, signieren und den lokalen Katalog pflegen (ADR 0008, Marketplace-Plan v1.1 §8 und §12).

Schlüssel und Katalog liegen außerhalb des Repositorys unter `trinity-build\\marketplace\\` (privat, nie in Ausgaben).
Im Repository liegt nur die erste öffentliche Root (`tools/setup/marketplace_root.json`). Ein Upload findet nie statt.

Aufruf: venv\\Scripts\\python.exe tools\\make_modules.py BEFEHL
  --init-keys                         Schlüssel und Root 1 anlegen (einmalig, überschreibt nie etwas)
  --check ORDNER                      Pipeline-Schritte 1–8 prüfen, nichts schreiben
  --build ORDNER [--channel internal] prüfen, Paket bauen, im Kanal internal eintragen, signieren
  --promote ID@VERSION --to KANAL     genau eine Stufe höher (internal → preview → beta → stable)
  --revoke ID@VERSION --reason TEXT   Version sperren      --revoke-publisher NAME --reason TEXT
  --unrevoke ID@VERSION|NAME          Sperre aufheben      --recommend ID@VERSION
  --rotate ROLLE                      neuer Schlüssel für root, targets, snapshot, timestamp oder publisher-NAME
  --refresh                           timestamp und snapshot neu signieren (was bald abläuft, ebenso)
"""
from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.services import catalog, data_gate, extensions, module_resolver  # noqa: E402
from tools.beta_scenarios import scan_files  # noqa: E402

KEYS_DIR = ROOT.parent / "trinity-build" / "marketplace"
SETUP_ROOT = ROOT / "tools" / "setup" / "marketplace_root.json"
LICENSES = {"Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0", "CC0-1.0", "CC-BY-4.0"}
RENEW_BEFORE = timedelta(days=30)        # --refresh signiert neu, was in weniger als 30 Tagen abläuft
PUBLISHER_RE = re.compile(r"^publisher-([a-z0-9][a-z0-9-]{0,31})$")


class PipelineError(Exception):
    pass


# ------------------------------------------------------------------ Schlüssel
def new_key(path: Path) -> Ed25519PrivateKey:
    """Erzeugt einen Ed25519-Schlüssel und schreibt ihn nur, wenn die Datei noch nicht existiert ("xb")."""
    key = Ed25519PrivateKey.generate()
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption())
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as handle:
        handle.write(pem)
    return key


def load_key(path: Path) -> Ed25519PrivateKey:
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise PipelineError(f"{path.name} ist kein Ed25519-Schlüssel")
    return key


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _split(ref: str) -> tuple[str, str]:
    ext_id, sep, version = ref.partition("@")
    if not sep or not extensions.valid_id(ext_id) or not catalog._SEMVER.match(version):
        raise PipelineError(f"„{ref}“ ist nicht ID@VERSION")
    return ext_id, version


# ------------------------------------------------------------------ Katalog
class Repo:
    """Datei-Repository: root/N.root.json, targets.json, delegations/<publisher>.json, snapshot.json, timestamp.json,
    packages/<id>-<version>.zip. Jede Änderung erhöht die Version der betroffenen Datei und signiert snapshot und
    timestamp neu (Versionen steigen immer, auch über eine Rotation hinweg)."""

    def __init__(self, repo_dir: Path, keys_dir: Path):
        self.dir, self.keys_dir = Path(repo_dir), Path(keys_dir)

    # ---- Grundlagen
    def key(self, role: str) -> Ed25519PrivateKey:
        return load_key(self.keys_dir / f"{role}.pem")

    def signed(self, rel: str) -> dict:
        return json.loads((self.dir / rel).read_text(encoding="utf-8"))["signed"]

    def put(self, rel: str, signed: dict, keys) -> bytes:
        data = catalog.dump(catalog.sign(signed, keys))
        _write_atomic(self.dir / rel, data)
        return data

    def root_version(self) -> int:
        found = [int(p.name.split(".")[0]) for p in (self.dir / "root").glob("*.root.json")
                 if p.name.split(".")[0].isdigit()]
        if not found:
            raise PipelineError("Kein Katalog: zuerst --init-keys")
        return max(found)

    def root(self) -> dict:
        return self.signed(f"root/{self.root_version()}.root.json")

    def targets(self) -> dict:
        return self.signed("targets.json")

    def _bump(self, signed: dict, kind: str, now: datetime) -> dict:
        signed["version"] += 1
        signed["expires"] = catalog.expires_in(now, kind)
        return signed

    # ---- Anlegen
    @classmethod
    def init(cls, repo_dir: Path, keys_dir: Path, now: datetime, setup_root: Path | None = None,
             publishers: dict | None = None) -> "Repo":
        """Legt Rollen- und Publisher-Schlüssel, Root 1 und leere Delegationen an. Bricht ab, bevor etwas
        überschrieben würde. publishers: {name: [namespaces]} (Standard: nur „trinity“)."""
        repo = cls(repo_dir, keys_dir)
        publishers = publishers or {"trinity": ["trinity.*"]}
        names = list(catalog.ROLES) + [f"publisher-{p}" for p in publishers]
        taken = [n for n in names if (repo.keys_dir / f"{n}.pem").exists()]
        if taken or (repo.dir / "root").exists() or (setup_root is not None and setup_root.exists()):
            raise PipelineError("Schlüssel oder Katalog gibt es schon — nichts überschrieben"
                                + (f" ({', '.join(taken)})" if taken else ""))
        keys = {n: new_key(repo.keys_dir / f"{n}.pem") for n in names}
        root = {"_type": "root", "version": 1, "expires": catalog.expires_in(now, "root"),
                "keys": {catalog.key_id(keys[r]): catalog.public_entry(keys[r]) for r in catalog.ROLES},
                "roles": {r: {"keyids": [catalog.key_id(keys[r])], "threshold": 1} for r in catalog.ROLES}}
        data = repo.put("root/1.root.json", root, [keys["root"]])
        if setup_root is not None:
            _write_atomic(setup_root, data)
        delegations = []
        for name, namespaces in publishers.items():
            k = keys[f"publisher-{name}"]
            delegations.append({"name": name, "publisher": name, "namespaces": list(namespaces),
                                "channels": list(catalog.CHANNELS), "keys": {catalog.key_id(k): catalog.public_entry(k)},
                                "keyids": [catalog.key_id(k)], "threshold": 1})
            repo.put(f"delegations/{name}.json", {"_type": "delegation", "name": name, "version": 1,
                                                   "expires": catalog.expires_in(now, "delegation"),
                                                   "packages": []}, [k])
        repo.put("targets.json", {"_type": "targets", "version": 1, "expires": catalog.expires_in(now, "targets"),
                                  "delegations": delegations, "revoked": {"versions": [], "publishers": []},
                                  "recommended": {}}, [keys["targets"]])
        repo.publish(now, first=True)
        return repo

    # ---- Veröffentlichen
    def publish(self, now: datetime, first: bool = False) -> None:
        """Neuer snapshot (Verweise auf targets und alle Delegationen) und neuer timestamp."""
        meta = {}
        for rel in ["targets.json"] + [f"delegations/{d['name']}.json" for d in self.targets()["delegations"]]:
            data = (self.dir / rel).read_bytes()
            meta[rel] = {"version": json.loads(data)["signed"]["version"], "length": len(data),
                         "sha256": catalog.sha256(data)}
        old_snap = None if first else self.signed("snapshot.json")
        snap = {"_type": "snapshot", "version": 1 if first else old_snap["version"] + 1,
                "expires": catalog.expires_in(now, "snapshot"), "meta": meta}
        snap_bytes = self.put("snapshot.json", snap, [self.key("snapshot")])
        old_ts = None if first else self.signed("timestamp.json")
        self.put("timestamp.json", {"_type": "timestamp", "version": 1 if first else old_ts["version"] + 1,
                                    "expires": catalog.expires_in(now, "timestamp"),
                                    "snapshot": {"version": snap["version"], "length": len(snap_bytes),
                                                 "sha256": catalog.sha256(snap_bytes)}},
                 [self.key("timestamp")])

    def _update_targets(self, now: datetime, change) -> None:
        targets = self.targets()
        change(targets)
        self.put("targets.json", self._bump(targets, "targets", now), [self.key("targets")])

    def _update_delegation(self, publisher: str, now: datetime, change) -> None:
        rel = f"delegations/{publisher}.json"
        if not (self.dir / rel).is_file():
            raise PipelineError(f"Publisher „{publisher}“ hat keine Delegation")
        signed = self.signed(rel)
        change(signed["packages"])
        self.put(rel, self._bump(signed, "delegation", now), [self.key(f"publisher-{publisher}")])

    def _delegation(self, publisher: str) -> dict:
        found = next((d for d in self.targets()["delegations"] if d["name"] == publisher), None)
        if found is None:
            raise PipelineError(f"Publisher „{publisher}“ hat keine Delegation")
        return found

    def entries(self) -> list[dict]:
        return [p for d in self.targets()["delegations"]
                for p in self.signed(f"delegations/{d['name']}.json")["packages"]]

    def add_package(self, zip_bytes: bytes, manifest: dict, now: datetime) -> dict:
        """Trägt ein gebautes Paket im Kanal internal ein. Veröffentlichte Pakete sind unveränderlich."""
        ext_id, version, publisher = manifest["id"], manifest["version"], manifest["publisher"]
        delegation = self._delegation(publisher)
        entry = {"id": ext_id, "version": version, "length": len(zip_bytes), "sha256": catalog.sha256(zip_bytes),
                 "channel": "internal", "publisher": publisher}
        problem = catalog._package(entry, delegation)
        if isinstance(problem, str):
            raise PipelineError(problem)
        known = next((p for p in self.entries() if p["id"] == ext_id and p["version"] == version), None)
        if known is not None:
            if known["sha256"] != entry["sha256"]:
                raise PipelineError(f"{ext_id} {version} ist schon veröffentlicht und wird nie geändert — "
                                    "eine Korrektur ist eine neue Version")
            return known
        path = self.dir / "packages" / problem["name"]
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_bytes() != zip_bytes:
            raise PipelineError(f"{path.name} liegt schon mit anderem Inhalt im Katalog")
        if not path.exists():
            with open(path, "xb") as handle:
                handle.write(zip_bytes)
        self._update_delegation(publisher, now, lambda pkgs: pkgs.append(entry))
        self.publish(now)
        return entry

    def promote(self, ext_id: str, version: str, to: str, now: datetime) -> None:
        """Kanalwechsel nur durch einen neuen signierten Eintrag, genau eine Stufe höher (ADR 0008 §4)."""
        publisher = ext_id.split(".", 1)[0]
        entry = next((p for p in self.entries() if p["id"] == ext_id and p["version"] == version), None)
        if entry is None:
            raise PipelineError(f"{ext_id} {version} steht nicht im Katalog")
        if to not in catalog.CHANNELS or catalog.CHANNELS.index(to) != catalog.CHANNELS.index(entry["channel"]) + 1:
            raise PipelineError(f"{entry['channel']} nach {to}: nur eine Stufe höher erlaubt")
        if to not in self._delegation(publisher)["channels"]:
            raise PipelineError(f"Kanal {to} ist für „{publisher}“ nicht freigegeben")
        if catalog.revocation({"revoked": self.targets()["revoked"]}, ext_id, version, publisher):
            raise PipelineError(f"{ext_id} {version} ist gesperrt")

        def change(pkgs):
            for p in pkgs:
                if p["id"] == ext_id and p["version"] == version:
                    p["channel"] = to
        self._update_delegation(publisher, now, change)
        self.publish(now)

    def revoke(self, ext_id: str, version: str, reason: str, now: datetime) -> None:
        def change(t):
            items = t["revoked"]["versions"]
            if not any(v["id"] == ext_id and v["version"] == version for v in items):
                items.append({"id": ext_id, "version": version, "reason": reason[:200]})
        self._update_targets(now, change)
        self.publish(now)

    def revoke_publisher(self, publisher: str, reason: str, now: datetime) -> None:
        def change(t):
            items = t["revoked"]["publishers"]
            if not any(p["publisher"] == publisher for p in items):
                items.append({"publisher": publisher, "reason": reason[:200]})
        self._update_targets(now, change)
        self.publish(now)

    def unrevoke(self, what: str, now: datetime) -> None:
        def change(t):
            if "@" in what:
                ext_id, version = _split(what)
                t["revoked"]["versions"] = [v for v in t["revoked"]["versions"]
                                            if not (v["id"] == ext_id and v["version"] == version)]
            else:
                t["revoked"]["publishers"] = [p for p in t["revoked"]["publishers"] if p["publisher"] != what]
        self._update_targets(now, change)
        self.publish(now)

    def recommend(self, ext_id: str, version: str, now: datetime) -> None:
        self._update_targets(now, lambda t: t["recommended"].__setitem__(ext_id, version))
        self.publish(now)

    # ---- Rotation und Erneuerung
    def _new_root(self, now: datetime, change=None, new_root_key: Ed25519PrivateKey | None = None) -> None:
        """Root N+1, signiert von der alten und (bei Root-Rotation) der neuen Root."""
        old_key = self.key("root")
        root = self._bump(self.root(), "root", now)
        if change:
            change(root)
        signers = [old_key] + ([new_root_key] if new_root_key is not None else [])
        self.put(f"root/{root['version']}.root.json", root, signers)

    def rotate(self, role: str, now: datetime) -> str:
        """Neuer Schlüssel für eine Rolle. Der alte wandert nach retired/ (nie gelöscht) und gilt ab der neuen Root
        (oder der neuen targets-Version bei Publishern) nicht mehr. Gibt die neue Schlüssel-ID zurück."""
        publisher = PUBLISHER_RE.match(role)
        if role not in catalog.ROLES and not publisher:
            raise PipelineError(f"Unbekannte Rolle „{role}“")
        current, nxt = self.keys_dir / f"{role}.pem", self.keys_dir / f"{role}.next.pem"
        old = load_key(current)
        new = new_key(nxt)
        old_id, new_id = catalog.key_id(old), catalog.key_id(new)
        if publisher:
            name = publisher.group(1)
            self._delegation(name)

            def change(t):
                for d in t["delegations"]:
                    if d["name"] == name:
                        d["keys"], d["keyids"] = {new_id: catalog.public_entry(new)}, [new_id]
            self._update_targets(now, change)
        else:
            def change(root):
                root["roles"][role] = {"keyids": [new_id], "threshold": 1}
                root["keys"][new_id] = catalog.public_entry(new)
                if all(old_id not in spec["keyids"] for spec in root["roles"].values()):
                    root["keys"].pop(old_id, None)
            self._new_root(now, change, new if role == "root" else None)
        retired = self.keys_dir / "retired" / f"{role}-{old_id[:16]}.pem"
        retired.parent.mkdir(parents=True, exist_ok=True)
        os.replace(current, retired)
        os.replace(nxt, current)
        if publisher:
            self._update_delegation(publisher.group(1), now, lambda pkgs: None)
        elif role == "targets":
            self._update_targets(now, lambda t: None)
        self.publish(now)
        return new_id

    def refresh(self, now: datetime) -> list[str]:
        """Signiert timestamp und snapshot neu und erneuert, was in weniger als 30 Tagen abläuft."""
        soon = now + RENEW_BEFORE
        renewed = []
        if catalog.parse_time(self.root()["expires"]) <= soon:
            self._new_root(now)
            renewed.append("root")
        if catalog.parse_time(self.targets()["expires"]) <= soon:
            self._update_targets(now, lambda t: None)
            renewed.append("targets.json")
        for d in self.targets()["delegations"]:
            if catalog.parse_time(self.signed(f"delegations/{d['name']}.json")["expires"]) <= soon:
                self._update_delegation(d["name"], now, lambda pkgs: None)
                renewed.append(f"delegations/{d['name']}.json")
        self.publish(now)
        return renewed + ["snapshot.json", "timestamp.json"]


# ------------------------------------------------------------------ Pipeline (ADR 0008 §7)
def _read_folder(folder: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in sorted(folder.rglob("*")):
        rel = path.relative_to(folder).as_posix()
        if path.is_symlink() or extensions._is_link(path):
            raise PipelineError(f"„{rel}“ ist eine Verknüpfung")
        if path.is_dir():
            continue
        problem = extensions._zip_name_error(rel)
        if problem:
            raise PipelineError(f"„{rel}“: {problem}")
        files[rel] = path.read_bytes()
    if "manifest.json" not in files:
        raise PipelineError("manifest.json fehlt")
    return files


# Code-Module (Schritt 9): Vorprüfung des Quelltexts. Sie ist KEINE Sicherheitsgrenze — die sind Extension Host (Job
# Object, Integritätsstufe Low) und Tool Broker; sie fängt offensichtliche Fehler und Absichten vor dem Signieren ab.
# shortcut: die Sperrliste ist umgehbar (Objekt-Graph ohne __-Namen, Stringtricks), und Netzwerk bleibt laut ADR 0007
# offen, bis der Host eine Netzsperre belegt — dann bleibt die Liste nur noch Lint.
CODE_DENIED_IMPORTS = frozenset({
    "socket", "ssl", "select", "selectors", "asyncio", "http", "urllib", "ftplib", "smtplib", "poplib", "imaplib",
    "nntplib", "telnetlib", "xmlrpc", "socketserver", "webbrowser",                       # Netzwerk
    "os", "subprocess", "multiprocessing", "concurrent", "signal", "pty", "_winapi", "winreg", "msvcrt", "nt",
    "posix", "ctypes", "_ctypes", "mmap",                                                  # Prozesse, System
    "io", "pathlib", "shutil", "glob", "tempfile", "fileinput",                            # Dateien nur über den Broker
    "sysconfig", "importlib", "runpy", "code", "codeop", "zipimport", "pickle", "marshal", "builtins", "sys", "gc",
    "inspect",                                                                             # Code nachladen, Interna
})
CODE_DENIED_NAMES = frozenset({"exec", "eval", "compile", "breakpoint", "globals", "locals", "vars", "getattr",
                               "setattr", "delattr", "open"})


def _check_code(manifest: dict, files: dict[str, bytes]) -> None:
    entry = manifest["entry"]
    try:
        tree = ast.parse(files[entry].decode("utf-8"), filename=entry)
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:     # ValueError: auch UnicodeDecodeError
        raise PipelineError(f"{entry}: Python-Code nicht lesbar ({type(exc).__name__})") from None
    if not any(isinstance(node, ast.FunctionDef) and node.name == "run" for node in tree.body):
        raise PipelineError(f"{entry}: braucht eine Funktion run(api) auf oberster Ebene")
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level or not node.module:
                raise PipelineError(f"{entry}: relativer Import (Zeile {node.lineno})")
            names = [node.module]
        for name in names:
            top = name.split(".", 1)[0]
            if top not in sys.stdlib_module_names:
                raise PipelineError(f"{entry}: Import „{top}“ — Code-Module nutzen nur die Standardbibliothek")
            if top in CODE_DENIED_IMPORTS:
                raise PipelineError(f"{entry}: Import „{top}“ ist für Code-Module gesperrt (Zeile {node.lineno})")
        if isinstance(node, ast.Name) and (node.id in CODE_DENIED_NAMES or node.id.startswith("__")):
            raise PipelineError(f"{entry}: „{node.id}“ ist für Code-Module gesperrt (Zeile {node.lineno})")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            raise PipelineError(f"{entry}: Attribut „{node.attr}“ ist für Code-Module gesperrt (Zeile {node.lineno})")
    try:
        components = json.loads(files["sbom.json"].decode("utf-8")).get("components")
    except (KeyError, ValueError, AttributeError, RecursionError):
        components = None
    if components != []:
        # shortcut: Fremdabhängigkeiten bräuchten gepinnte, mitsignierte Wheels im Host — erst, wenn ein Modul sie braucht
        raise PipelineError("SBOM: Code-Module haben noch keine Fremdabhängigkeiten („components“ muss leer sein)")


def check(folder: Path, repo: Repo | None = None, bundled=None) -> tuple[dict, bytes]:
    """Pipeline-Schritte 1–8 für einen Modulordner. -> (Manifest, Paket-Bytes). Wirft PipelineError mit Grund."""
    files = _read_folder(Path(folder))
    try:
        manifest = json.loads(files["manifest.json"].decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise PipelineError("manifest.json ist kein gültiges JSON") from None
    if not isinstance(manifest, dict):
        raise PipelineError("manifest.json ist kein JSON-Objekt")
    if not extensions.valid_id(manifest.get("id")) or not catalog._SEMVER.match(str(manifest.get("version"))):
        raise PipelineError("„id“ oder „version“ fehlt oder ist ungültig")
    zip_name = f"{manifest['id']}-{manifest['version']}.zip"
    if manifest.get("publisher") == "local" or manifest.get("source") not in (None, "catalog"):
        raise PipelineError("Katalogpakete haben nie publisher „local“ oder source „bundled“/„local“")
    license_id = manifest.get("license")
    if license_id not in LICENSES:
        raise PipelineError(f"Lizenz „{str(license_id)[:40]}“ ist keine erlaubte SPDX-ID ({', '.join(sorted(LICENSES))})")
    blob = zip_bytes(files)
    with tempfile.TemporaryDirectory(prefix="trinity-pkg-") as tmp:
        tmp = Path(tmp)
        zip_path = tmp / zip_name
        zip_path.write_bytes(blob)
        errors: list[str] = []
        # Schritt 1–3, 6: Schema v2, Pflichtangaben, Pfade, Grenzen, Dateiliste mit Hashes, SBOM
        read = extensions.read_package(zip_path, errors)
        if read is None:
            raise PipelineError("; ".join(errors) or "Paket ungültig")
        folder_out = tmp / "unpacked" / manifest["id"]
        extensions._write_tree(folder_out, read[1])
        ext = extensions.load_extension(folder_out, "catalog")
        if not ext.valid:
            raise PipelineError("; ".join(ext.errors))
        if manifest["kind"] == "functional":
            _check_code(manifest, read[1])
        # Schritt 4: Secret-Scan auf jeder Datei (Dateiregeln aus scan_files, Schlüsselmuster der Datenschleuse)
        for rel, data in read[1].items():
            found = scan_files.check(folder_out / rel)
            text = data.decode("utf-8", errors="ignore")
            if any(p.search(text) for p in data_gate._SECRET_PATTERNS):
                found.append("sieht nach Schlüssel oder Token aus")
            if found:
                raise PipelineError(f"Secret-Scan: {rel}: {', '.join(found)}")
    # Schritt 5: Abhängigkeiten nur auf Mitgeliefertes oder schon Signiertes (gegen Dependency Confusion)
    bundled = extensions.scan_bundled()[0] if bundled is None else bundled
    known = {m.id for m in bundled} | ({p["id"] for p in repo.entries()} if repo is not None else set())
    for key in ("requires", "optional"):
        for dep in manifest.get(key) or []:
            if dep["id"] not in known:
                raise PipelineError(f"{key}: „{dep['id']}“ ist weder mitgeliefert noch im signierten Katalog")
    # Schritt 7: Resolver-Probe mit den mitgelieferten Modulen
    probe = module_resolver.resolve([m for m in bundled if m.id != ext.id] + [ext], {ext.id: ext.fingerprint}, {})
    status = probe["modules"].get(ext.id, {})
    if status.get("status") in ("invalid", "broken"):
        raise PipelineError(f"Resolver: {status.get('reason', '')}")
    # Schritt 8 (Lab-Probe) prüft read_package oben auf genau diesen Bytes; Installation im Lab-Profil: test_make_modules
    return manifest, blob


def zip_bytes(files: dict[str, bytes]) -> bytes:
    """Deterministisches Zip (feste Zeit, sortiert): gleicher Ordner, gleiche Bytes, gleicher Hash."""
    import io
    import zipfile
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            zf.writestr(zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0)), files[name])
    return out.getvalue()


def build(folder: Path, repo: Repo, now: datetime, bundled=None) -> dict:
    """Schritte 1–10: prüfen, bauen, im Kanal internal eintragen, snapshot und timestamp signieren."""
    manifest, blob = check(folder, repo, bundled)
    return repo.add_package(blob, manifest, now)


# ------------------------------------------------------------------ CLI
def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--init-keys", action="store_true")
    group.add_argument("--check", metavar="ORDNER")
    group.add_argument("--build", metavar="ORDNER")
    group.add_argument("--promote", metavar="ID@VERSION")
    group.add_argument("--revoke", metavar="ID@VERSION")
    group.add_argument("--revoke-publisher", metavar="NAME")
    group.add_argument("--unrevoke", metavar="ID@VERSION|NAME")
    group.add_argument("--recommend", metavar="ID@VERSION")
    group.add_argument("--rotate", metavar="ROLLE")
    group.add_argument("--refresh", action="store_true")
    parser.add_argument("--to", choices=catalog.CHANNELS)
    parser.add_argument("--channel", choices=["internal"], default="internal")
    parser.add_argument("--reason", default="")
    parser.add_argument("--keys", default=str(KEYS_DIR), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    keys_dir = Path(args.keys)
    repo = Repo(keys_dir / "repo", keys_dir)
    now = catalog.utc_now()
    try:
        if args.init_keys:
            Repo.init(repo.dir, keys_dir, now, SETUP_ROOT if keys_dir == KEYS_DIR else keys_dir / "root.json")
            ids = {r: catalog.key_id(repo.key(r))[:16] for r in catalog.ROLES + ("publisher-trinity",)}
            print("Schlüssel angelegt (nur IDs): " + ", ".join(f"{r} {k}" for r, k in ids.items()))
        elif args.check:
            manifest, blob = check(Path(args.check), repo if (repo.dir / "targets.json").is_file() else None)
            print(f"Geprüft: {manifest['id']} {manifest['version']} ({len(blob)} Bytes, "
                  f"sha256 {catalog.sha256(blob)[:16]})")
        elif args.build:
            entry = build(Path(args.build), repo, now)
            print(f"Im Katalog (internal): {entry['id']} {entry['version']}")
        elif args.promote:
            if not args.to:
                raise PipelineError("--promote braucht --to KANAL")
            repo.promote(*_split(args.promote), args.to, now)
            print(f"{args.promote} nach {args.to}")
        elif args.revoke:
            repo.revoke(*_split(args.revoke), args.reason or "gesperrt", now)
            print(f"Gesperrt: {args.revoke}")
        elif args.revoke_publisher:
            repo.revoke_publisher(args.revoke_publisher, args.reason or "gesperrt", now)
            print(f"Publisher gesperrt: {args.revoke_publisher}")
        elif args.unrevoke:
            repo.unrevoke(args.unrevoke, now)
            print(f"Sperre aufgehoben: {args.unrevoke}")
        elif args.recommend:
            repo.recommend(*_split(args.recommend), now)
            print(f"Empfohlen: {args.recommend}")
        elif args.rotate:
            print(f"Neuer Schlüssel für {args.rotate}: {repo.rotate(args.rotate, now)[:16]}")
        elif args.refresh:
            print("Neu signiert: " + ", ".join(repo.refresh(now)))
    except (PipelineError, catalog.CatalogError, OSError) as exc:
        print(f"Abgebrochen: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

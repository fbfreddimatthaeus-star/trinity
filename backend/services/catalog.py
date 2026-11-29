"""Katalog-Client nach TUF-lite (ADR 0008, Marketplace §8).

Prüft der Reihe nach: Root-Kette (jede neue Root von alter und neuer Root signiert), `timestamp`, `snapshot`,
`targets` und die Delegationen — jeweils Signatur, Ablauf, Rollback (kleinere Version) und Freeze (gleiche
Version, anderer Inhalt). Erst wenn alles stimmt, wird der neue Stand in `state.json` übernommen. Pakete werden
fortsetzbar geladen und erst mit passender Länge und sha256 freigegeben.

Die Uhr kommt als Argument (`now`), damit das Lab Ablauf und Freeze mit fester Zeit prüft.
shortcut: Quellen sind nur lokale Ordner (Datei-Repository, Spiegel der Reihe nach); https kommt erst mit der
Öffnung nach außen (Opt-in des Nutzers, Stopppunkt des Auftrags).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ROOT_PATH = PROJECT_ROOT / "tools" / "setup" / "marketplace_root.json"   # erste Root, kommt mit dem Setup
ROLES = ("root", "targets", "snapshot", "timestamp")
EXPIRY_DAYS = {"root": 365, "targets": 180, "delegation": 180, "snapshot": 30, "timestamp": 7}
CHANNELS = ("internal", "preview", "beta", "stable")      # gleich extensions.CHANNELS (Test)
MAX_META_BYTES = 1_000_000
MAX_PACKAGE_BYTES = 5_000_000                             # ADR 0008 §6: funktional höchstens 5 MB
MAX_ROOT_STEPS = 32
logger = logging.getLogger(__name__)
MAX_SOURCES = 5
CHUNK = 64 * 1024
STATE_NAME = "state.json"
DOWNLOADS = "downloads"

_TIME_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*(?:\.[a-z0-9][a-z0-9-]*)+$")
_NS_RE = re.compile(r"^[a-z0-9][a-z0-9-]*(?:\.[a-z0-9][a-z0-9-]*)*\.\*$")
_SEMVER = re.compile(r"^(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})$")
_ENTRY_KEYS = {"id", "version", "length", "sha256", "channel", "publisher"}


class CatalogError(Exception):
    """Ablehnung mit stabilem Code (Tests, Audit) und einem Text für den Nutzer."""

    def __init__(self, code: str, text: str):
        super().__init__(text)
        self.code = code
        self.text = text


# ------------------------------------------------------------------ Grundlagen
def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def expires_in(now: datetime, kind: str) -> str:
    return iso(now + timedelta(days=EXPIRY_DAYS[kind]))


def parse_time(text) -> datetime:
    if not isinstance(text, str) or not _TIME_RE.match(text):
        raise CatalogError("meta.format", "Ablaufdatum fehlt oder ist ungültig")
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def canonical(signed: dict) -> bytes:
    """Signiert wird genau diese Form: sortierte Schlüssel, feste Trenner, UTF-8 (wie updater.canonical)."""
    return json.dumps(signed, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def raw_public(key: Ed25519PrivateKey | Ed25519PublicKey) -> bytes:
    public = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    return public.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def key_id(key: Ed25519PrivateKey | Ed25519PublicKey) -> str:
    """Schlüssel-ID = sha256 der 32 rohen Bytes des öffentlichen Schlüssels."""
    return sha256(raw_public(key))


def public_entry(key: Ed25519PrivateKey | Ed25519PublicKey) -> dict:
    return {"keytype": "ed25519", "public": base64.b64encode(raw_public(key)).decode("ascii")}


def sign(signed: dict, private_keys) -> dict:
    data = canonical(signed)
    return {"signed": signed,
            "signatures": [{"keyid": key_id(k), "sig": base64.b64encode(k.sign(data)).decode("ascii")}
                           for k in private_keys]}


def dump(envelope: dict) -> bytes:
    """Dateiform der Metadaten. Geprüft wird die Signatur über `canonical(signed)`, der Hash über diese Bytes."""
    return json.dumps(envelope, sort_keys=True, indent=1, ensure_ascii=False).encode("utf-8") + b"\n"


def _json(data: bytes, what: str) -> dict:
    try:
        value = json.loads(data.decode("utf-8"))
        canonical(value)  # einzelne Surrogate (\ud800) ließen sich später nicht signaturgleich kodieren
    except (UnicodeError, ValueError, RecursionError):
        raise CatalogError("meta.format", f"{what}: kein gültiges JSON") from None
    if not isinstance(value, dict):
        raise CatalogError("meta.format", f"{what}: kein JSON-Objekt")
    return value


def verify(envelope: dict, kind: str, keys: dict, keyids, threshold) -> dict:
    """Prüft die Signaturen gegen die Schlüssel der Rolle und gibt `signed` zurück. Jede Schlüssel-ID zählt einmal."""
    if not isinstance(envelope, dict) or set(envelope) != {"signed", "signatures"}:
        raise CatalogError("meta.format", f"{kind}: Aufbau ungültig")
    signed, signatures = envelope["signed"], envelope["signatures"]
    if not isinstance(signed, dict) or signed.get("_type") != kind or not isinstance(signatures, list):
        raise CatalogError("meta.format", f"{kind}: falscher Typ")
    if not isinstance(threshold, int) or isinstance(threshold, bool) or threshold < 1:
        raise CatalogError("meta.format", f"{kind}: Schwelle ungültig")
    data = canonical(signed)
    good: set[str] = set()
    for entry in signatures[:16]:
        kid = entry.get("keyid") if isinstance(entry, dict) else None
        if not isinstance(kid, str) or kid in good or kid not in keyids or not isinstance(keys.get(kid), dict):
            continue
        try:
            public = Ed25519PublicKey.from_public_bytes(base64.b64decode(keys[kid]["public"], validate=True))
            public.verify(base64.b64decode(entry["sig"], validate=True), data)
        except (InvalidSignature, ValueError, TypeError, KeyError, binascii.Error):
            continue
        good.add(kid)
    if len(good) < threshold:
        raise CatalogError("meta.signature", f"{kind}: Signatur ungültig oder von einem fremden Schlüssel")
    return signed


def role_keys(root: dict, role: str) -> tuple[dict, list, int]:
    keys, roles = root.get("keys"), root.get("roles")
    spec = roles.get(role) if isinstance(roles, dict) else None
    if not isinstance(keys, dict) or not isinstance(spec, dict) or not isinstance(spec.get("keyids"), list):
        raise CatalogError("meta.format", f"root: Rolle {role} fehlt")
    return keys, spec["keyids"], spec.get("threshold")


def _version(signed: dict, kind: str) -> int:
    version = signed.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise CatalogError("meta.format", f"{kind}: Version ungültig")
    return version


def _fresh(signed: dict, now: datetime, kind: str) -> datetime:
    expires = parse_time(signed.get("expires"))
    if expires <= now:
        raise CatalogError("meta.expired", f"{kind} ist abgelaufen ({iso(expires)})")
    return expires


def _ref(value, what: str) -> dict:
    """Verweis {version, length, sha256} aus timestamp oder snapshot."""
    if (not isinstance(value, dict) or set(value) != {"version", "length", "sha256"}
            or not isinstance(value["version"], int) or isinstance(value["version"], bool) or value["version"] < 1
            or not isinstance(value["length"], int) or isinstance(value["length"], bool)
            or not 0 < value["length"] <= MAX_META_BYTES or not isinstance(value["sha256"], str)
            or not _HEX64.match(value["sha256"])):
        raise CatalogError("meta.format", f"Verweis auf {what} ungültig")
    return value


def _read_limited(path: Path, limit: int) -> bytes:
    """Liest höchstens limit+1 Bytes: zu große Dateien werden erkannt, bevor gehasht wird."""
    with open(path, "rb") as handle:
        return handle.read(limit + 1)


def _read_ref(path: Path, ref: dict, what: str) -> bytes:
    try:
        data = _read_limited(path, ref["length"])
    except OSError:
        raise CatalogError("meta.missing", f"{what} fehlt in der Quelle") from None
    if len(data) != ref["length"] or sha256(data) != ref["sha256"]:
        raise CatalogError("meta.hash", f"{what} passt nicht zu Länge und Prüfsumme (fremd oder vertauscht)")
    return data


def revocation(state: dict, ext_id: str, version: str, publisher: str) -> str:
    """Grund der Sperre aus dem zuletzt geprüften Stand oder "" (ADR 0008 §5)."""
    revoked = state.get("revoked") if isinstance(state, dict) else None
    if not isinstance(revoked, dict):
        return ""
    for item in revoked.get("publishers", []):
        if item.get("publisher") == publisher:
            return f"Publisher gesperrt: {item.get('reason', '')}".strip()
    for item in revoked.get("versions", []):
        if item.get("id") == ext_id and item.get("version") == version:
            return f"Version gesperrt: {item.get('reason', '')}".strip()
    return ""


# ------------------------------------------------------------------ Prüfung einzelner Teile
def _reason(text) -> str:
    return text[:200] if isinstance(text, str) else ""


def _revoked(targets: dict) -> dict:
    raw = targets.get("revoked", {"versions": [], "publishers": []})
    if not isinstance(raw, dict) or not isinstance(raw.get("versions", []), list) \
            or not isinstance(raw.get("publishers", []), list):
        raise CatalogError("meta.format", "targets: Sperrliste ungültig")
    versions = [{"id": v["id"], "version": v["version"], "reason": _reason(v.get("reason"))}
                for v in raw.get("versions", []) if isinstance(v, dict) and isinstance(v.get("id"), str)
                and isinstance(v.get("version"), str)]
    publishers = [{"publisher": p["publisher"], "reason": _reason(p.get("reason"))}
                  for p in raw.get("publishers", []) if isinstance(p, dict) and isinstance(p.get("publisher"), str)]
    return {"versions": versions, "publishers": publishers}


def _recommended(targets: dict) -> dict:
    raw = targets.get("recommended", {})
    if not isinstance(raw, dict):
        raise CatalogError("meta.format", "targets: Empfehlungen ungültig")
    return {k: v for k, v in raw.items() if isinstance(k, str) and isinstance(v, str) and _SEMVER.match(v)}


def _delegations(targets: dict) -> list[dict]:
    raw = targets.get("delegations")
    if not isinstance(raw, list):
        raise CatalogError("meta.format", "targets: Delegationen fehlen")
    found, names = [], set()
    for d in raw:
        if not isinstance(d, dict):
            raise CatalogError("meta.format", "targets: Delegation ungültig")
        name, publisher = d.get("name"), d.get("publisher")
        namespaces, channels = d.get("namespaces"), d.get("channels")
        if (not isinstance(name, str) or not _NAME_RE.match(name) or name != publisher or name in names
                or publisher == "local"):
            # ADR 0008 §3: `local` wird nie delegiert, je Publisher genau eine Delegation
            raise CatalogError("meta.delegation", f"Delegation „{str(name)[:40]}“ ist ungültig")
        if (not isinstance(namespaces, list) or not namespaces
                or not all(isinstance(ns, str) and _NS_RE.match(ns) and ns.startswith(publisher + ".")
                           for ns in namespaces)):
            raise CatalogError("meta.delegation", f"Delegation „{name}“: Namespace gehört nicht zum Publisher")
        if not isinstance(channels, list) or not channels or not all(c in CHANNELS for c in channels):
            raise CatalogError("meta.delegation", f"Delegation „{name}“: Kanäle ungültig")
        if not isinstance(d.get("keys"), dict) or not isinstance(d.get("keyids"), list):
            raise CatalogError("meta.delegation", f"Delegation „{name}“: Schlüssel fehlen")
        names.add(name)
        found.append(d)
    return found


def _package(pkg, delegation: dict) -> dict | str:
    """Ein Eintrag der Delegation oder der Grund, warum er nicht gilt."""
    if not isinstance(pkg, dict) or set(pkg) != _ENTRY_KEYS:
        return "Eintrag hat nicht genau die Felder id, version, length, sha256, channel, publisher"
    ext_id, version = pkg["id"], pkg["version"]
    if not isinstance(ext_id, str) or not _ID_RE.match(ext_id) or len(ext_id) > 96 \
            or not isinstance(version, str) or not _SEMVER.match(version):
        return "id oder version ungültig"
    if not isinstance(pkg["length"], int) or isinstance(pkg["length"], bool) \
            or not 0 < pkg["length"] <= MAX_PACKAGE_BYTES:
        return f"{ext_id}: Länge fehlt oder ist größer als {MAX_PACKAGE_BYTES // 1_000_000} MB"
    if not isinstance(pkg["sha256"], str) or not _HEX64.match(pkg["sha256"]):
        return f"{ext_id}: Prüfsumme ungültig"
    if pkg["publisher"] != delegation["publisher"] or ext_id.split(".", 1)[0] != delegation["publisher"]:
        return f"{ext_id}: Publisher passt nicht zur Delegation „{delegation['name']}“"
    if not any(ext_id.startswith(ns[:-1]) for ns in delegation["namespaces"]):
        return f"{ext_id}: liegt außerhalb der Namespaces der Delegation „{delegation['name']}“"
    if pkg["channel"] not in delegation["channels"]:
        return f"{ext_id}: Kanal {pkg['channel']} ist für „{delegation['name']}“ nicht freigegeben"
    return {**pkg, "name": f"{ext_id}-{version}.zip"}


# ------------------------------------------------------------------ Client
class Catalog:
    def __init__(self, state_dir: Path, sources, root_path: Path | None = None):
        self.dir = Path(state_dir)
        self.sources = [Path(s) for s in sources][:MAX_SOURCES]
        self.root_path = Path(root_path) if root_path is not None else ROOT_PATH

    # ---- Zustand
    def state(self) -> dict:
        try:
            data = json.loads((self.dir / STATE_NAME).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _save(self, state: dict) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / (STATE_NAME + ".tmp")
        tmp.write_bytes(json.dumps(state, sort_keys=True, ensure_ascii=False, indent=1).encode("utf-8"))
        os.replace(tmp, self.dir / STATE_NAME)

    def fresh(self, now: datetime | None = None) -> bool:
        state = self.state()
        try:
            return bool(state) and parse_time(state.get("expires")) > (now or utc_now())
        except CatalogError:
            return False

    def entries(self, channel: str = "stable") -> list[dict]:
        """Pakete des zuletzt geprüften Stands, die der Kanal sieht (gleich stabil oder stabiler), ohne Gesperrte."""
        state = self.state()
        rank = CHANNELS.index(channel) if channel in CHANNELS else CHANNELS.index("stable")
        return [p for p in state.get("packages", [])
                if isinstance(p, dict) and p.get("channel") in CHANNELS and CHANNELS.index(p["channel"]) >= rank
                and not revocation(state, p["id"], p["version"], p["publisher"])]

    # ---- Prüfung
    def _trusted_root(self, state: dict) -> dict:
        envelope = state.get("root")
        if not isinstance(envelope, dict):
            try:
                envelope = _json(_read_limited(self.root_path, MAX_META_BYTES), "root")
            except OSError:
                raise CatalogError("root.missing", "Die mitgelieferte Root fehlt") from None
        signed = envelope.get("signed") if isinstance(envelope.get("signed"), dict) else {}
        verify(envelope, "root", *role_keys(signed, "root"))
        _version(signed, "root")
        return envelope

    def refresh(self, now: datetime | None = None) -> dict:
        """Neuer geprüfter Stand aus der ersten Quelle, die vollständig besteht. Sonst bleibt der alte Stand."""
        now = now or utc_now()
        state = self.state()
        since = state.get("verified_at")
        if not self.sources:
            return {"status": "none", "text": "Kein Katalog eingerichtet (marketplace.sources)."}
        errors: list[CatalogError] = []
        reachable = False
        for source in self.sources:
            try:
                ts_bytes = _read_limited(source / "timestamp.json", MAX_META_BYTES)
            except OSError:
                continue
            reachable = True
            try:
                new_state = self._verify(source, state, ts_bytes, now)
            except CatalogError as exc:
                errors.append(exc)
                continue
            except Exception as exc:  # Vertrauensgrenze: ein kaputter Spiegel darf den Refresh nicht abbrechen
                logger.warning("Katalogquelle %s: %s", source, type(exc).__name__)
                errors.append(CatalogError("meta.format", f"Quelle fehlerhaft ({type(exc).__name__})"))
                continue
            self._save(new_state)
            return {"status": "ok", "verified_at": new_state["verified_at"], "packages": len(new_state["packages"]),
                    "notices": new_state["notices"],
                    "text": f"Katalog geprüft: {len(new_state['packages'])} Pakete."}
        stand = f" Es gilt der Stand vom {since}." if since else ""
        if not reachable:
            return {"status": "offline", "verified_at": since,
                    "text": "Katalog nicht erreichbar. Installierte Module laufen weiter." + stand}
        if state:
            # Angriffszeichen (Rollback, Freeze, fremde Signatur): Installieren und Aktualisieren ruhen, bis eine
            # Quelle wieder vollständig besteht. Versionen und Pakete des letzten guten Stands bleiben.
            state["blocked"] = {"code": errors[0].code, "text": errors[0].text, "at": iso(now)}
            self._save(state)
        return {"status": "blocked", "code": errors[0].code, "verified_at": since,
                "text": f"Katalog abgelehnt: {errors[0].text}. Installieren und Aktualisieren sind gesperrt, "
                        "installierte Module laufen weiter." + stand}

    def _verify(self, source: Path, state: dict, ts_bytes: bytes, now: datetime) -> dict:
        root_env = self._trusted_root(state)
        root = root_env["signed"]
        # 1. Root-Kette: N+1 muss von Root N und von sich selbst signiert sein, ohne Sprünge
        for _ in range(MAX_ROOT_STEPS):
            nxt = root["version"] + 1
            try:
                data = _read_limited(source / "root" / f"{nxt}.root.json", MAX_META_BYTES)
            except OSError:
                break
            envelope = _json(data, "root")
            new = envelope.get("signed")
            if not isinstance(new, dict) or new.get("version") != nxt:
                raise CatalogError("root.version", f"Root {nxt} trägt eine falsche Version")
            verify(envelope, "root", *role_keys(root, "root"))
            verify(envelope, "root", *role_keys(new, "root"))
            root_env, root = envelope, new
        expiries = [_fresh(root, now, "root")]

        versions = state.get("versions") if isinstance(state.get("versions"), dict) else {}
        hashes = state.get("hashes") if isinstance(state.get("hashes"), dict) else {}
        new_versions, new_hashes = {}, {}

        def accept(name: str, version: int, data: bytes) -> None:
            old, digest = versions.get(name), sha256(data)
            if isinstance(old, int) and version < old:
                raise CatalogError("meta.rollback", f"{name}: Version {version} ist älter als {old} (Rollback)")
            if version == old and hashes.get(name) != digest:
                raise CatalogError("meta.freeze", f"{name}: gleiche Version {version} mit anderem Inhalt")
            new_versions[name], new_hashes[name] = version, digest

        # 2. timestamp
        ts = verify(_json(ts_bytes, "timestamp"), "timestamp", *role_keys(root, "timestamp"))
        expiries.append(_fresh(ts, now, "timestamp"))
        accept("timestamp.json", _version(ts, "timestamp"), ts_bytes)
        snap_ref = _ref(ts.get("snapshot"), "snapshot")
        # 3. snapshot
        snap_bytes = _read_ref(source / "snapshot.json", snap_ref, "snapshot")
        snap = verify(_json(snap_bytes, "snapshot"), "snapshot", *role_keys(root, "snapshot"))
        if _version(snap, "snapshot") != snap_ref["version"]:
            raise CatalogError("meta.version", "snapshot: Version passt nicht zu timestamp")
        expiries.append(_fresh(snap, now, "snapshot"))
        accept("snapshot.json", snap["version"], snap_bytes)
        meta = snap.get("meta")
        if not isinstance(meta, dict) or "targets.json" not in meta:
            raise CatalogError("meta.format", "snapshot: Verweis auf targets fehlt")
        refs = {name: _ref(ref, name) for name, ref in meta.items()}
        for name, ref in refs.items():
            old = versions.get(name)
            if isinstance(old, int) and ref["version"] < old:
                raise CatalogError("meta.rollback", f"{name}: Version {ref['version']} ist älter als {old} (Rollback)")
        # 4. targets und Delegationen
        tg_bytes = _read_ref(source / "targets.json", refs["targets.json"], "targets")
        targets = verify(_json(tg_bytes, "targets"), "targets", *role_keys(root, "targets"))
        if _version(targets, "targets") != refs["targets.json"]["version"]:
            raise CatalogError("meta.version", "targets: Version passt nicht zu snapshot")
        expiries.append(_fresh(targets, now, "targets"))
        accept("targets.json", targets["version"], tg_bytes)
        revoked, recommended = _revoked(targets), _recommended(targets)
        packages, notices = [], []
        for d in _delegations(targets):
            name = f"delegations/{d['name']}.json"
            if name not in refs:
                raise CatalogError("meta.missing", f"snapshot: Verweis auf {name} fehlt")
            data = _read_ref(source / "delegations" / f"{d['name']}.json", refs[name], name)
            signed = verify(_json(data, name), "delegation", d["keys"], d["keyids"], d.get("threshold"))
            if signed.get("name") != d["name"] or _version(signed, name) != refs[name]["version"]:
                raise CatalogError("meta.version", f"{name}: Name oder Version passt nicht zu snapshot")
            expiries.append(_fresh(signed, now, name))
            accept(name, signed["version"], data)
            items = signed.get("packages")
            if not isinstance(items, list):
                raise CatalogError("meta.format", f"{name}: Paketliste fehlt")
            for pkg in items[:500]:
                result = _package(pkg, d)
                if isinstance(result, str):
                    notices.append(result)
                elif any(p["name"] == result["name"] for p in packages):
                    notices.append(f"{result['name']}: doppelt")
                else:
                    packages.append(result)
        return {"root": root_env, "versions": new_versions, "hashes": new_hashes, "verified_at": iso(now),
                "expires": iso(min(expiries)), "packages": packages, "revoked": revoked,
                "recommended": recommended, "notices": notices[:20]}

    # ---- Paket laden
    def fetch(self, entry: dict, now: datetime | None = None) -> Path:
        """Lädt ein Paket des geprüften Stands fortsetzbar nach `downloads/`. Gibt den Pfad erst zurück, wenn Länge
        und sha256 stimmen. Ein unterbrochener Download bleibt als `.part` und geht beim nächsten Mal weiter."""
        state = self.state()
        if not state:
            raise CatalogError("catalog.none", "Es gibt noch keinen geprüften Katalog.")
        blocked = state.get("blocked")
        if isinstance(blocked, dict):
            raise CatalogError(str(blocked.get("code") or "catalog.blocked"),
                               f"Der Katalog ist gesperrt: {blocked.get('text', '')}. Installieren und "
                               "Aktualisieren ruhen, bis er wieder vollständig geprüft ist.")
        if not self.fresh(now):
            raise CatalogError("meta.expired", "Der Katalog ist veraltet. Installieren und Aktualisieren sind "
                                               "gesperrt, bis er neu geprüft ist.")
        pkg = next((p for p in state.get("packages", []) if isinstance(entry, dict)
                    and p.get("id") == entry.get("id") and p.get("version") == entry.get("version")), None)
        if pkg is None:
            raise CatalogError("package.unknown", "Dieses Paket steht nicht im geprüften Katalog.")
        if revocation(state, pkg["id"], pkg["version"], pkg["publisher"]):
            raise CatalogError("package.revoked", "Dieses Paket ist gesperrt.")
        length, digest, name = pkg["length"], pkg["sha256"], pkg["name"]
        folder = self.dir / DOWNLOADS
        folder.mkdir(parents=True, exist_ok=True)
        final, part = folder / name, folder / (name + ".part")
        if final.is_file():
            if final.stat().st_size == length and sha256(final.read_bytes()) == digest:
                return final
            final.unlink()
        for source in self.sources:
            offset = part.stat().st_size if part.is_file() else 0
            if offset > length:
                part.unlink()
                offset = 0
            too_long = False
            try:
                with open(source / "packages" / name, "rb") as src, open(part, "ab") as out:
                    src.seek(offset)
                    while offset < length:
                        chunk = src.read(min(CHUNK, length - offset))
                        if not chunk:
                            break
                        out.write(chunk)
                        offset += len(chunk)
                    too_long = offset == length and bool(src.read(1))
            except OSError:
                continue                         # Quelle weg: der Teil bleibt, der nächste Spiegel macht weiter
            if too_long:
                part.unlink()                    # nicht das signierte Paket: verwerfen, nächster Spiegel
                continue
            if offset < length:
                continue
            if sha256(part.read_bytes()) != digest:
                part.unlink()
                raise CatalogError("package.hash", "Das Paket passt nicht zur Prüfsumme und wurde verworfen.")
            os.replace(part, final)
            return final
        raise CatalogError("download.aborted", "Download abgebrochen. Beim nächsten Versuch geht er an derselben "
                                               "Stelle weiter.")

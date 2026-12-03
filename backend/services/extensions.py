"""Erweiterungssystem (Zieldatei v5.2, Abschnitt 5; 1.0-Kriterium 1) — deklarative Erweiterungen ohne eigenen Code.

Jede Erweiterung ist ein Ordner `extensions/<id>/` mit `manifest.json` und genau einer Inhaltsdatei je Typ:

    theme     theme.json   {"vars": {"--accent": "#00d4ff", …}}       HUD-Farben (nur THEME_VARS, nur Hex-Farben)
    behavior  profile.md   kurzer Profil-Block im Systemprompt lokaler Antworten — nie statt identity.md
    layout    layout.json  {"right_column": true, "right_width": "breit", "hide_sections": ["activity"], …}
                           Anordnung des HUD an festen Stellen (Anhang D.6 Stufe 2, Nutzer-Entscheidung 2026-11-09)
    skill     skill.json   {"keywords": [...], "answer": "…"}  oder  {"keywords": [...], "prompt": "… {text} …"}
                           oder {"keywords": [...], "action": "research" | "weather", "query": "… {text} …"}
                           (Aktion = vorhandener lesender Trinity-Dienst, eigenes Recht service.*, Nutzer-OK 2026-11-07)

Manifest (5.3): id, name, version, origin (self | marketplace), type, description, permissions, data_access, network,
depends, optional files {dateiname: sha256}. Berechtigungen nur aus PERMISSIONS, und zwar genau die, die der Inhalt
braucht (Least Privilege). Daten- und Netzwerkzugriffe bietet keine Schnittstelle an, sie müssen leer sein (5.4).

Aktiv ist eine Erweiterung nur, wenn der Nutzer GENAU diesen Stand freigegeben hat: `settings.json`
`extensions.active` hält je Erweiterung den Fingerabdruck (SHA-256 über Manifest und Inhaltsdatei), den das HUD beim
Aktivieren gezeigt hat. Ändert sich Inhalt, Herkunft oder Rechte, ist sie aus, bis der Nutzer neu freigibt (5.3).
Bei jedem Zugriff wird neu von der Platte gelesen — eine geänderte Datei wirkt nie unbemerkt weiter.
`extensions.enabled: false` schaltet alles ab (Regel 9). Löschen verschiebt in `extensions/.trash/`.

Manifest v2 (ADR 0005, Marketplace Schritt 4a): `manifestVersion: 2`, ID `publisher.name`, Beiträge zu versionierten
Extension Points (`extension_points.py`), Berechtigungen mit Zweck, `files` mit Prüfsumme für JEDE Datei. v1 bleibt
gültig und wird nur im Speicher auf einen Beitrag abgebildet, der Fingerprint bleibt byte-gleich. Was wirkt, entscheidet
der Resolver (`module_resolver.py`): eine Kollision blockiert mit Grund statt still abzuschalten, die Wahl des Nutzers
steht in `extensions.slots`. Nur deklarative Module — Code-Module laufen erst, wenn der Extension Host verdrahtet ist (Schritt 9).
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import stat
import time
import zipfile
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backend.services import catalog as catalog_client
from backend.services import config, module_resolver, policy_engine, prompt_guard
from backend.services import extension_points as points

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS_DIR = PROJECT_ROOT / "extensions"
TRASH_DIRNAME = ".trash"
# Lifecycle (ADR 0005 §6, Marketplace §7, Schritt 4b): Ordner mit Punkt lädt scan() nie
MODULE_DATA_DIR = PROJECT_ROOT / "module_data"       # module_data/<id>/ — Daten eines Moduls, nie im Paket
INBOX_DIRNAME = ".inbox"                             # hier legt der Nutzer Pakete <id>-<version>.zip ab
QUARANTINE_DIRNAME = ".quarantine"                   # entpackt und geprüft, noch nicht bestätigt
STAGING_DIRNAME = ".staging"                         # bestätigt, Smoke-Test läuft
PREVIOUS_DIRNAME = ".previous"                       # Vorversionen für den Rollback: <id>-<zeit>/<id>/
PREVIOUS_KEEP = 2
# Update eines freigegebenen Moduls (Marketplace §11.1): wartet in .pending/<id>/, die alte Version läuft weiter,
# bis der Nutzer die neue aktiviert und ihre Rechte bestätigt
PENDING_DIRNAME = ".pending"
CATALOG_DIRNAME = ".catalog"                         # geprüfter Katalog-Stand, Downloads, verified.json (ADR 0008)
VERIFIED_NAME = "verified.json"                      # {id: [Fingerprints]}: Stände, die über den Katalog kamen
MAX_VERIFIED = 20
APPROVAL_MARK = "freigabe.json"   # in .previous/<id>-<zeit>/: diese Vorversion war beim Update freigegeben
# Gebündelte First-Party-Module (ADR 0005 §9, Schritt 4c): kommen nur mit Setup oder Update, gelten nur mit dem
# signierten Index (gleicher Schlüssel wie latest.json); was nicht passt, ist „broken“ und wird nie geladen
BUNDLED_DIR = PROJECT_ROOT / "modules"
MODULE_INDEX = "index.json"              # {modul-id: {"version": ..., "manifest_sha256": ...}}
MODULE_INDEX_SIG = "index.json.sig"      # Ed25519 über die rohen Bytes von index.json, base64
# Themes (Schritt 5): `appearance.preset` wählt eines der mitgelieferten Theme-Module, die anderen ruhen; das
# aufgelöste Theme steht für Fenster, die nur settings.json lesen (Electron), in `appearance.theme`
THEME_KEY = "ui.theme.global"
BUNDLED_THEMES = {"titanium": "trinity.theme.titanium-copper",
                  "graphit": "trinity.theme.graphit", "nacht": "trinity.theme.nacht", "glut": "trinity.theme.glut"}
DEFAULT_PRESET = "titanium"              # Neuinstallationen; bestehende behalten ihr Aussehen (Startmigration)
_THEME_IDS = frozenset(BUNDLED_THEMES.values())
# Ausdrucksprofil (Schritt 5b): das mitgelieferte Hauptprofil; die Wahl aus der Einrichtung sind seine Parameter
PROFILE_KEY = "personality.expression.profile"
STANDARD_PROFILE = "trinity.personality.standard"
QUARANTINE_TTL_SECONDS = 600
# ADR 0008 §6: Grenzen eines Pakets (deklarativ); Code-Module (5 MB) kommen mit dem verdrahteten Extension Host (Schritt 9)
MAX_ZIP_BYTES = 2_000_000
MAX_UNPACKED_BYTES = 1_000_000
MAX_ZIP_ENTRIES = 200
MAX_RATIO = 100
_RESERVED_NAMES = frozenset({"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)),
                             *(f"lpt{i}" for i in range(1, 10))})
_ANY_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")
_TOKEN_RE = re.compile(r"^[0-9a-f]{32}$")
_STAMP_RE = re.compile(r"^\d{8}-\d{6}(?:-\d+)?$")

CONTENT_FILES = {"theme": "theme.json", "behavior": "profile.md", "skill": "skill.json", "layout": "layout.json"}
TYPE_LABELS = {"theme": "Aussehen", "behavior": "Verhalten", "skill": "Skill", "layout": "Layout", "module": "Modul"}
PERMISSIONS = points.PERMISSIONS   # Katalog mit Texten (ADR 0005 §7)
V1_PERMISSIONS = frozenset({
    "ui.theme", "ui.layout", "prompt.profile", "intent.keywords", "model.local",
    # 2026-11-07 (Nutzer-Freigabe: nur lesende Dienste) — der Skill ruft Trinitys vorhandenen Befehl auf
    "service.research", "service.weather",
})
# Manifest v2 (ADR 0005 §3)
V2_REQUIRED = ("manifestVersion", "id", "publisher", "name", "description", "version", "kind", "extensionApi",
               "contributes", "permissions", "activation", "files")
V2_OPTIONAL = ("category", "channel", "platforms", "requires", "optional", "conflictsWith", "network", "resources",
               "entry", "source", "license", "homepage", "support", "security_contact", "migrations", "uninstall")
V2_TEXT_FIELDS = ("category", "license", "homepage", "support", "security_contact")
CATALOG_REQUIRED = ("license", "homepage", "support", "security_contact")
EXTENSION_API = "1.0.0"            # Version der Extension-Point-Schnittstelle dieses Core
SOURCES = {"local": "selbst erstellt", "bundled": "mitgeliefert", "catalog": "Marketplace"}
CHANNELS = ("internal", "preview", "beta", "stable")
ACTIVATIONS = ("user-selected", "on-install")
RESOURCE_KEYS = ("ram_mb", "cpu_percent", "disk_mb")
SEMVER_RE = re.compile(r"^(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})$")
PACKAGE_PATH_RE = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")
MAX_CONTRIBUTIONS = 32
MAX_PACKAGE_FILES = 64
# Skill-Aktion -> (eingebauter Intent, nötiges Recht, Anzeige). Nur lesende Dienste, keine Windows-Aktionen.
SKILL_ACTIONS = {
    "research": ("research", "service.research", "Recherche"),
    "weather": ("weather", "service.weather", "Wetter"),
}
SKILL_QUERY_MAX_CHARS = 300
# Security-Review 2026-11-07: Orchestrator.handle_research entscheidet am Text über echten Browser (Freigabe-Phrase),
# URL-Navigation und Video-Auswertung. Die Vorlage ist der Teil, den die Erweiterung bestimmt — sie darf nichts davon
# enthalten; so kommen Freigabe, URL und Video nur aus dem eigenen Text des Nutzers.
_UNSAFE_QUERY_RE = re.compile(r"https?://|\bwww\.|\.(?:de|com|org|net|io|eu|info|tv)\b|browser|video|youtube",
                              re.IGNORECASE)
ORIGINS = {"self": "selbst erstellt", "marketplace": "Marketplace"}
THEME_VARS = ("--bg", "--surface", "--surface-2", "--border", "--text", "--text-muted", "--accent", "--active")
# Layout (D.6 Stufe 2): nur diese Schlüssel und Werte — das HUD setzt daraus feste CSS-Klassen, nie freies CSS
LAYOUT_OPTIONS = {"right_width": ("schmal", "normal", "breit"), "density": ("normal", "kompakt"),
                  "font": ("geist", "system")}
LAYOUT_SECTIONS = ("relevant", "activity", "memory", "models")

ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,47}$")
VERSION_RE = re.compile(r"^\d{1,4}(?:\.\d{1,4}){0,2}$")
HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
MAX_FILE_BYTES = 20_000
PROFILE_MAX_CHARS = 600
SKILL_MAX_KEYWORDS = 10
SKILL_ANSWER_MAX_CHARS = 500
SKILL_PROMPT_MAX_CHARS = 800
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

SKILL_SYSTEM_PROMPT = ("Du bist Trinity. Antworte kurz, direkt und auf Deutsch in der Du-Form, außer die Nachricht ist "
                       "englisch. Erfinde nichts; wenn du etwas nicht weißt, sag das.")
SKILL_UNAVAILABLE = "Die Erweiterung „{name}“ konnte gerade nicht antworten — das lokale Modell ist nicht erreichbar."


def prompt_label(ext) -> str:
    """Name für den Systemprompt: eine Zeile, höchstens 60 Zeichen, ohne Anweisungen — sonst die ID.
    Der Name ist freier Text aus dem Manifest (v1 erlaubt Zeilenumbrüche)."""
    name = " ".join(_CONTROL_RE.sub("", ext.name).split())[:60].strip(" „“\"[]")
    return name if name and not prompt_guard.asks_for_system_prompt(name) else ext.id


@dataclass
class Extension:
    id: str
    path: Path
    manifest: dict = field(default_factory=dict)
    content: object = None            # theme: dict der Variablen, behavior: str, skill: dict (v1 und Skill-Treffer)
    errors: list[str] = field(default_factory=list)
    fingerprint: str = ""
    source: str = "local"             # local | bundled | catalog — vom Ort bestimmt, nie vom Manifest
    contributions: list = field(default_factory=list)   # extension_points.Contribution
    trust: str = ""                   # gebündelt: signed | unsigned (Entwicklung) — setzt nur scan_bundled()
    activation_setting: str = ""      # ADR 0009 §2: gebündeltes Funktionsmodul -> settings-Schalter

    @property
    def manifest_version(self) -> int:
        return 2 if self.manifest.get("manifestVersion") == 2 else 1

    @property
    def type(self) -> str:
        if self.manifest_version == 1:
            return str(self.manifest.get("type", ""))
        for c in self.contributions:
            if c.point_name in points.POINT_TYPES:
                return points.POINT_TYPES[c.point_name]
        return "module"

    @property
    def name(self) -> str:
        return str(self.manifest.get("name") or self.id)

    @property
    def version(self) -> str:
        return str(self.manifest.get("version") or "0.0.0")

    @property
    def publisher(self) -> str:
        return str(self.manifest.get("publisher") or "local") if self.manifest_version == 2 else "local"

    @property
    def requires(self) -> list[tuple[str, str]]:
        """Abhängigkeiten als (ID, Versionsbereich) — v1 kennt keinen Bereich."""
        if self.manifest_version == 1:
            deps = self.manifest.get("depends")
            return [(d, "*") for d in deps if isinstance(d, str)] if isinstance(deps, list) else []
        reqs = self.manifest.get("requires")
        return [(r["id"], r["range"]) for r in reqs if isinstance(r, dict) and isinstance(r.get("id"), str)
                and isinstance(r.get("range"), str)] if isinstance(reqs, list) else []

    @property
    def conflicts(self) -> list[str]:
        value = self.manifest.get("conflictsWith") if self.manifest_version == 2 else None
        return [c for c in value if isinstance(c, str)] if isinstance(value, list) else []

    @property
    def valid(self) -> bool:
        return not self.errors


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _str_list(value, label: str, errors: list[str]) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        errors.append(f"„{label}“ muss eine Liste von Texten sein")
        return []
    return value


def valid_id(value) -> bool:
    """v1-ID ohne Punkt oder v2-ID mit Namespace (ADR 0005 §2)."""
    return isinstance(value, str) and bool(ID_RE.match(value) or (
        points.MODULE_ID_RE.match(value) and len(value) <= points.MODULE_ID_MAX))


def needed_permissions(ext_type: str, content) -> set[str]:
    if ext_type == "theme":
        return {"ui.theme"}
    if ext_type == "behavior":
        return {"prompt.profile"}
    if ext_type == "layout":
        return {"ui.layout"}
    if ext_type == "skill":
        needed = {"intent.keywords"}
        if isinstance(content, dict) and "prompt" in content:
            needed.add("model.local")
        if isinstance(content, dict) and content.get("action") in SKILL_ACTIONS:
            needed.add(SKILL_ACTIONS[content["action"]][1])
        return needed
    return set()


_needed_permissions = needed_permissions   # alter Name, self_optimize nutzt ihn


def _check_theme(raw: bytes, errors: list[str]):
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        errors.append("theme.json ist kein gültiges JSON")
        return None
    variables = data.get("vars") if isinstance(data, dict) else None
    if not isinstance(variables, dict) or not variables:
        errors.append("theme.json braucht „vars“ mit mindestens einer Farbe")
        return None
    for name, value in variables.items():
        if name not in THEME_VARS:
            errors.append(f"Farbvariable {name} ist nicht erlaubt (erlaubt: {', '.join(THEME_VARS)})")
        elif not isinstance(value, str) or not HEX_COLOR_RE.match(value):
            errors.append(f"{name}: nur Hex-Farben wie #00d4ff sind erlaubt")
    return dict(variables)


def _check_layout(raw: bytes, errors: list[str]):
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        errors.append("layout.json ist kein gültiges JSON")
        return None
    return check_layout_data(data, errors)


def check_layout_data(data, errors: list[str]):
    """Layout-Regeln für v1 (layout.json) und v2 (ui.layout.template@1) — nur feste Schlüssel und Werte."""
    if not isinstance(data, dict) or not data:
        errors.append("layout.json braucht mindestens eine Einstellung")
        return None
    clean: dict = {}
    for key, value in data.items():
        if key == "right_column":
            if not isinstance(value, bool):
                errors.append("right_column: nur true oder false")
            clean[key] = value
        elif key == "hide_sections":
            if not isinstance(value, list) or any(v not in LAYOUT_SECTIONS for v in value):
                errors.append(f"hide_sections: nur {', '.join(LAYOUT_SECTIONS)}")
            else:
                clean[key] = sorted(set(value))
        elif key in LAYOUT_OPTIONS:
            if value not in LAYOUT_OPTIONS[key]:
                errors.append(f"{key}: nur {', '.join(LAYOUT_OPTIONS[key])}")
            clean[key] = value
        else:
            errors.append(f"Layout-Einstellung {key} gibt es nicht (erlaubt: right_column, right_width, hide_sections, "
                          "density, font)")
    return clean


def _check_profile(raw: bytes, errors: list[str]):
    try:
        text = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        errors.append("profile.md ist kein UTF-8-Text")
        return None
    text = _CONTROL_RE.sub("", text)
    if not text:
        errors.append("profile.md ist leer")
    elif len(text) > PROFILE_MAX_CHARS:
        errors.append(f"profile.md ist zu lang ({len(text)} Zeichen, höchstens {PROFILE_MAX_CHARS})")
    elif prompt_guard.asks_for_system_prompt(text):
        # ein Profil darf identity.md und die Sicherheitsregeln nicht aufheben (Zieldatei 5.4, 8.3)
        errors.append("profile.md versucht, Regeln aufzuheben oder den Systemprompt herauszugeben")
    return text


def _check_skill(raw: bytes, errors: list[str]):
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        errors.append("skill.json ist kein gültiges JSON")
        return None
    return check_skill_data(data, errors)


def check_skill_data(data, errors: list[str]):
    """Skill-Regeln für v1 (skill.json) und v2 (chat.skill@1)."""
    if not isinstance(data, dict):
        errors.append("skill.json muss ein Objekt sein")
        return None
    keywords = data.get("keywords")
    if (not isinstance(keywords, list) or not 1 <= len(keywords) <= SKILL_MAX_KEYWORDS
            or not all(isinstance(k, str) and 2 <= len(k.strip()) <= 60 for k in keywords)):
        errors.append(f"skill.json braucht 1 bis {SKILL_MAX_KEYWORDS} Stichwörter (je 2 bis 60 Zeichen)")
        return None
    kinds = [k for k in ("answer", "prompt", "action") if k in data]
    if len(kinds) != 1:
        errors.append("skill.json braucht genau eins von „answer“ (feste Antwort), „prompt“ (Vorlage) "
                      "oder „action“ (vorhandener Dienst)")
        return None
    skill = {"keywords": [k.strip().lower() for k in keywords]}
    if kinds == ["action"]:
        action, query = data["action"], data.get("query", "{text}")
        if action not in SKILL_ACTIONS:
            errors.append(f"„action“ muss eins von {', '.join(SKILL_ACTIONS)} sein (nur lesende Dienste)")
            return None
        # Security-Review 2026-11-07: geprüft wird genau der Wert, der gespeichert wird — Steuerzeichen („brow\x01ser“)
        # hätten die Prüfung unten umgangen und wären erst danach entfernt worden
        if isinstance(query, str) and _CONTROL_RE.search(query):
            errors.append("„query“ darf keine Steuerzeichen enthalten")
            return None
        query = query.strip() if isinstance(query, str) else query
        if not isinstance(query, str) or "{text}" not in query or len(query) > SKILL_QUERY_MAX_CHARS:
            errors.append(f"„query“ muss {{text}} enthalten und höchstens {SKILL_QUERY_MAX_CHARS} Zeichen haben")
            return None
        if _UNSAFE_QUERY_RE.search(query.replace("{text}", "")):
            errors.append("„query“ darf keine Adresse und keine Wörter wie Browser, Video oder YouTube enthalten — "
                          "das entscheidet nur deine eigene Nachricht")
            return None
        skill.update(action=action, query=query)
        return skill
    has_answer = kinds == ["answer"]
    has_prompt = not has_answer
    value = data["answer"] if has_answer else data["prompt"]
    limit = SKILL_ANSWER_MAX_CHARS if has_answer else SKILL_PROMPT_MAX_CHARS
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        errors.append(f"„{'answer' if has_answer else 'prompt'}“ muss Text mit höchstens {limit} Zeichen sein")
        return None
    if has_prompt and "{text}" not in value:
        errors.append("„prompt“ muss {text} enthalten (dort steht die Nachricht des Nutzers)")
        return None
    skill["answer" if has_answer else "prompt"] = _CONTROL_RE.sub("", value.strip())
    return skill


_CONTENT_CHECKS = {"theme": _check_theme, "behavior": _check_profile, "skill": _check_skill, "layout": _check_layout}


def load_extension(folder: Path, source: str = "local") -> Extension:
    """Liest und prüft eine Erweiterung. Fehler landen in `errors` — nie eine Exception (Regel 4)."""
    ext = Extension(id=folder.name, path=folder, source=source)
    errors = ext.errors
    manifest_path = folder / "manifest.json"
    try:
        if folder.is_symlink() or manifest_path.is_symlink():
            errors.append("Verknüpfungen (Symlinks) sind nicht erlaubt")
            return ext
        manifest_raw = manifest_path.read_bytes()
    except OSError:
        errors.append("manifest.json fehlt oder ist nicht lesbar")
        return ext
    if len(manifest_raw) > MAX_FILE_BYTES:
        errors.append("manifest.json ist zu groß")
        return ext
    try:
        manifest = json.loads(manifest_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        errors.append("manifest.json ist kein gültiges JSON")
        return ext
    if not isinstance(manifest, dict):
        errors.append("manifest.json muss ein Objekt sein")
        return ext
    ext.manifest = manifest
    if "manifestVersion" in manifest:
        if manifest["manifestVersion"] != 2:
            errors.append("„manifestVersion“ muss 2 sein (ohne das Feld gilt das alte Format)")
            return ext
        return _load_v2(ext, folder, manifest)

    ext_id = manifest.get("id")
    if not isinstance(ext_id, str) or not ID_RE.match(ext_id):
        errors.append("„id“ fehlt oder ist ungültig (nur a-z, 0-9 und -, 2 bis 48 Zeichen)")
    elif ext_id != folder.name:
        errors.append(f"„id“ ({ext_id}) muss gleich dem Ordnernamen ({folder.name}) sein")
    for key in ("name", "description"):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip() or len(manifest[key]) > 300:
            errors.append(f"„{key}“ fehlt oder ist zu lang")
    if not isinstance(manifest.get("version"), str) or not VERSION_RE.match(manifest["version"]):
        errors.append("„version“ fehlt oder ist ungültig (z. B. 1.0.0)")
    if manifest.get("origin") not in ORIGINS:
        errors.append("„origin“ muss self oder marketplace sein")
    ext_type = manifest.get("type")
    if ext_type not in CONTENT_FILES:
        errors.append("„type“ muss theme, behavior oder skill sein (Code-Erweiterungen gibt es vor 1.0 nicht)")
        return ext

    permissions = _str_list(manifest.get("permissions"), "permissions", errors)
    for key in ("data_access", "network"):
        if _str_list(manifest.get(key), key, errors):
            errors.append(f"„{key}“ wird nicht unterstützt und muss leer sein (Zieldatei 5.4)")
    for dep in _str_list(manifest.get("depends"), "depends", errors):
        if not ID_RE.match(dep) or dep == ext_id:
            errors.append(f"Abhängigkeit „{dep}“ ist ungültig")

    content_name = CONTENT_FILES[ext_type]
    content_path = folder / content_name
    try:
        if content_path.is_symlink():
            errors.append("Verknüpfungen (Symlinks) sind nicht erlaubt")
            return ext
        raw = content_path.read_bytes()
    except OSError:
        errors.append(f"{content_name} fehlt oder ist nicht lesbar")
        return ext
    if len(raw) > MAX_FILE_BYTES:
        errors.append(f"{content_name} ist zu groß")
        return ext
    files = manifest.get("files")
    if files is not None:
        if not isinstance(files, dict) or not all(isinstance(v, str) and SHA256_RE.match(v) for v in files.values()):
            errors.append("„files“ muss Dateinamen auf SHA-256-Prüfsummen abbilden")
        elif content_name in files and files[content_name] != _sha256(raw):
            errors.append(f"Prüfsumme von {content_name} passt nicht zum Manifest — Datei wurde verändert")
    ext.content = _CONTENT_CHECKS[ext_type](raw, errors)

    needed = needed_permissions(ext_type, ext.content)
    unknown = sorted(set(permissions) - V1_PERMISSIONS)
    if unknown:
        errors.append(f"unbekannte Berechtigungen: {', '.join(unknown)}")
    elif ext.content is not None and set(permissions) != needed:
        missing, extra = sorted(needed - set(permissions)), sorted(set(permissions) - needed)
        if missing:
            errors.append(f"fehlende Berechtigungen: {', '.join(missing)}")
        if extra:
            errors.append(f"nicht benötigte Berechtigungen (Least Privilege): {', '.join(extra)}")
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ext.fingerprint = _sha256(canonical + b"\0" + raw)
    if ext.valid:
        ext.contributions = [points.v1_contribution(ext.id, ext_type, ext.content)]
    return ext


def _is_link(path: Path) -> bool:
    """Symlink oder Junction/Reparse-Punkt (Windows) — beides kann aus dem Paket hinauszeigen."""
    try:
        if path.is_symlink():
            return True
        attrs = getattr(os.lstat(path), "st_file_attributes", 0)
        return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    except OSError:
        return True


def _package_files(folder: Path, errors: list[str]) -> dict[str, Path] | None:
    """Alle Dateien im Paket (außer manifest.json) als Paketpfad -> Pfad. Verknüpfungen brechen ab."""
    found: dict[str, Path] = {}
    stack = [folder]
    while stack:
        current = stack.pop()
        try:
            children = sorted(current.iterdir())
        except OSError:
            errors.append("Paket ist nicht lesbar")
            return None
        for child in children:
            rel = child.relative_to(folder).as_posix()
            if _is_link(child):
                errors.append(f"Verknüpfungen (Symlinks/Junctions) sind nicht erlaubt: {rel}")
                return None
            if child.is_dir():
                stack.append(child)
            elif rel != "manifest.json":
                found[rel] = child
            if len(found) > MAX_PACKAGE_FILES:
                errors.append(f"Paket hat mehr als {MAX_PACKAGE_FILES} Dateien")
                return None
    return found


def _text_field(manifest: dict, key: str, errors: list[str], required: bool) -> None:
    value = manifest.get(key)
    if value is None and not required:
        return
    if not isinstance(value, str) or not value.strip() or len(value) > 300 or _CONTROL_RE.search(value):
        errors.append(f"„{key}“ fehlt oder ist ungültig (Text, höchstens 300 Zeichen)")


def _dep_list(value, key: str, own_id: str, errors: list[str]) -> None:
    if value is None:
        return
    if not isinstance(value, list) or not all(isinstance(r, dict) and set(r) == {"id", "range"} for r in value):
        errors.append(f"„{key}“ muss eine Liste von {{id, range}} sein")
        return
    for r in value:
        if not valid_id(r["id"]) or r["id"] == own_id:
            errors.append(f"{key}: „{r['id']}“ ist keine gültige fremde Modul-ID")
        elif not isinstance(r["range"], str) or not module_resolver.valid_range(r["range"]):
            errors.append(f"{key}: Versionsbereich „{r['range']}“ für {r['id']} ist ungültig")


_LOOKALIKE = str.maketrans({"1": "i", "l": "i", "7": "t", "-": None})


def _imitates_trinity(publisher: str) -> bool:
    """Sieht der Publisher nach Ersetzen verwechselbarer Zeichen (1/l→i, 7→t, Bindestrich weg) wie trinity aus?
    Nicht-ASCII-Zeichen (Homoglyphen) lehnt schon MODULE_ID_RE ab."""
    return "trinity" in publisher.translate(_LOOKALIKE)


def _load_v2(ext: Extension, folder: Path, manifest: dict) -> Extension:
    """Manifest v2 (ADR 0005 §3). Jede Datei steht mit Prüfsumme im Manifest. Code-Module (kind functional) nur aus dem
    signierten Katalog, mit genau einer Python-Datei als „entry“ und mindestens einer Fähigkeit; sie laufen nur im
    Extension Host (backend/module_host/), nie im Backend-Prozess."""
    errors = ext.errors
    unknown = sorted(set(manifest) - set(V2_REQUIRED) - set(V2_OPTIONAL))
    if unknown:
        errors.append(f"unbekannte Felder im Manifest: {', '.join(unknown)}")
    missing = [k for k in V2_REQUIRED if k not in manifest]
    if missing:
        errors.append(f"Pflichtfelder fehlen: {', '.join(missing)}")
        return ext

    # Identität: ID = Ordner, erstes Segment = Publisher; trinity/local sind reserviert
    ext_id, publisher = manifest["id"], manifest["publisher"]
    if not isinstance(ext_id, str) or not points.MODULE_ID_RE.match(ext_id) or len(ext_id) > points.MODULE_ID_MAX:
        errors.append("„id“ muss publisher.name sein (je a-z, 0-9 und -, höchstens 96 Zeichen)")
        return ext
    if ext_id != folder.name:
        errors.append(f"„id“ ({ext_id}) muss gleich dem Ordnernamen ({folder.name}) sein")
    if not isinstance(publisher, str) or publisher != ext_id.split(".", 1)[0]:
        errors.append("„publisher“ muss das erste Segment der ID sein")
    elif publisher == "local":
        errors.append("Publisher „local“ ist für selbst erstellte Erweiterungen im alten Format reserviert")
    elif publisher == "trinity" and ext.source not in ("bundled", "catalog"):
        # ADR 0005 §2, ADR 0008 §3: außerhalb von modules/ gilt ein trinity-Paket nur, wenn genau dieser Stand
        # über den signierten Katalog kam (Delegation trinity) — das Präfix der ID allein beweist nichts
        errors.append("Publisher „trinity“ ist nur für mitgelieferte, signierte Module erlaubt "
                      "(mit dem Setup oder über den geprüften Katalog)")
    elif publisher != "trinity" and _imitates_trinity(publisher):
        # Marketplace §11.3 (Publisher-Imitation): tr1nity, trlnity, trinity-labs sehen aus wie First-Party
        errors.append(f"Publisher „{publisher}“ ähnelt „trinity“ (Imitation) und ist nicht erlaubt")
    if "source" in manifest and manifest["source"] != ext.source:
        errors.append(f"„source“ ({manifest['source']}) passt nicht zum Ort des Moduls ({ext.source})")
    if not isinstance(manifest["version"], str) or not SEMVER_RE.match(manifest["version"]):
        errors.append("„version“ muss SemVer sein (z. B. 1.0.0)")
    for key in ("name", "description"):
        _text_field(manifest, key, errors, True)
    for key in V2_TEXT_FIELDS:
        _text_field(manifest, key, errors, ext.source == "catalog" and key in CATALOG_REQUIRED)
    kind = manifest["kind"]
    if kind == "functional":
        # ADR 0005 §6, Marketplace §3.3, ADR 0009 §1: Katalog-Code-Module laufen nur im Extension Host;
        # gebündelte Funktionsmodule (source == "bundled", ohne entry) beschreiben bestehende Backend-Gruppen.
        if ext.source == "bundled":
            if "entry" in manifest:
                errors.append("Gebündelte Funktionsmodule haben kein „entry“ (ADR 0009)")
        elif ext.source != "catalog":
            errors.append("Code-Module (kind functional) kommen nur aus dem signierten Katalog und laufen im "
                          "Extension Host")
    elif kind != "declarative":
        errors.append("„kind“ muss declarative oder functional sein")
    elif "entry" in manifest:
        errors.append("„entry“ gibt es nur bei Code-Modulen")
    api = manifest["extensionApi"]
    if not isinstance(api, str) or not module_resolver.valid_range(api):
        errors.append("„extensionApi“ muss ein Versionsbereich sein (z. B. 1.x)")
    elif not module_resolver.satisfies(EXTENSION_API, api):
        errors.append(f"braucht Extension API {api}, dieser Core hat {EXTENSION_API}")
    if "channel" in manifest and manifest["channel"] not in CHANNELS:
        errors.append(f"„channel“ muss eins von {', '.join(CHANNELS)} sein")
    platforms = manifest.get("platforms", ["windows"])
    if not isinstance(platforms, list) or not all(isinstance(p, str) for p in platforms) or "windows" not in platforms:
        errors.append("„platforms“ muss windows enthalten")
    if manifest.get("network") not in (None, [], {}):
        errors.append("„network“ wird noch nicht unterstützt und muss leer sein")
    for key in ("migrations", "uninstall"):
        if manifest.get(key) not in (None, [], {}):
            errors.append(f"„{key}“ wird noch nicht unterstützt und muss leer sein")
    _dep_list(manifest.get("requires"), "requires", ext_id, errors)
    _dep_list(manifest.get("optional"), "optional", ext_id, errors)
    conflicts = manifest.get("conflictsWith")
    if conflicts is not None and (not isinstance(conflicts, list)
                                  or not all(valid_id(c) and c != ext_id for c in conflicts)):
        errors.append("„conflictsWith“ muss eine Liste fremder Modul-IDs sein")
    resources = manifest.get("resources")
    if resources is not None and (not isinstance(resources, dict) or set(resources) - set(RESOURCE_KEYS) or not all(
            isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in resources.values())):
        errors.append(f"„resources“ nur {', '.join(RESOURCE_KEYS)} als Zahlen ab 0")

    # Dateien: jede Datei mit Prüfsumme, keine fehlende, keine zusätzliche, keine Verknüpfung
    files = manifest["files"]
    if not isinstance(files, dict) or not all(
            isinstance(k, str) and PACKAGE_PATH_RE.match(k) and ".." not in k.split("/") and isinstance(v, str)
            and SHA256_RE.match(v) for k, v in files.items()):
        errors.append("„files“ muss Paketpfade auf SHA-256-Prüfsummen abbilden")
        return ext
    found = _package_files(folder, errors)
    if found is None:
        return ext
    extra = sorted(set(found) - set(files))
    absent = sorted(set(files) - set(found))
    if extra:
        errors.append(f"Dateien ohne Eintrag in „files“: {', '.join(extra)}")
    if absent:
        errors.append(f"Dateien aus „files“ fehlen: {', '.join(absent)}")
    checked: dict[str, bytes] = {}
    for rel, path in found.items():
        if rel not in files:
            continue
        try:
            data = path.read_bytes()
        except OSError:
            errors.append(f"{rel} ist nicht lesbar")
            continue
        if len(data) > MAX_FILE_BYTES:
            errors.append(f"{rel} ist zu groß")
        elif _sha256(data) != files[rel]:
            errors.append(f"Prüfsumme von {rel} passt nicht zum Manifest — Datei wurde verändert")
        else:
            checked[rel] = data
    if kind == "functional" and ext.source != "bundled":
        entry = manifest.get("entry")
        if not isinstance(entry, str) or "/" in entry or not entry.endswith(".py") or entry not in files:
            errors.append("„entry“ muss die .py-Datei auf oberster Ebene sein, mit der der Extension Host das Modul "
                          "startet, und in „files“ stehen")
        elif sorted(k for k in files if k.lower().endswith((".py", ".pyc", ".pyd", ".pyw"))) != [entry]:
            # shortcut: genau eine Python-Datei je Code-Modul (der Host lädt nur den entry); mehrere Dateien erst,
            # wenn ein Modul sie braucht
            errors.append("ein Code-Modul hat genau eine Python-Datei (den „entry“)")

    def read_payload(rel: str):
        if rel not in checked:
            errors.append(f"Payload {rel} fehlt, ist nicht geprüft oder hat keinen Eintrag in „files“")
            return None
        return checked[rel]

    # Beiträge und Berechtigungen: deklariert wird genau, was die Beiträge brauchen (Least Privilege)
    contributes = manifest["contributes"]
    if not isinstance(contributes, list) or not 1 <= len(contributes) <= MAX_CONTRIBUTIONS:
        errors.append(f"„contributes“ braucht 1 bis {MAX_CONTRIBUTIONS} Beiträge")
        contributes = []
    needed: set = set()
    for entry in contributes:
        result = points.check_contribution(ext_id, entry, read_payload, errors)
        if result is not None:
            ext.contributions.append(result[0])
            needed |= result[1]
    ids = [c.id for c in ext.contributions]
    if len(ids) != len(set(ids)):
        errors.append("Beitrags-IDs müssen eindeutig sein")
    if kind == "functional" and not any(c.point_name == "capability.register" for c in ext.contributions):
        errors.append("ein Code-Modul braucht mindestens eine Fähigkeit (capability.register)")
    capability_perms = {p for c in ext.contributions if c.point_name == "capability.register"
                        for p in c.data["permissions"]}
    declared: set = set()
    perms = manifest["permissions"]
    if not isinstance(perms, list):
        errors.append("„permissions“ muss eine Liste sein")
        perms = []
    for perm in perms:
        if not isinstance(perm, dict) or set(perm) - {"id", "scope", "purpose"} or "id" not in perm:
            errors.append("jede Berechtigung braucht {id, purpose} und optional scope")
            continue
        pid, scope, purpose = perm["id"], perm.get("scope"), perm.get("purpose")
        if pid in points.NEVER_PERMISSIONS:
            errors.append(f"Berechtigung {pid} wird im Marketplace nie vergeben")
            continue
        if pid not in PERMISSIONS:
            errors.append(f"unbekannte Berechtigung: {pid}")
            continue
        if not isinstance(purpose, str) or not purpose.strip() or len(purpose) > 300 or _CONTROL_RE.search(purpose):
            errors.append(f"{pid}: „purpose“ fehlt (wofür das Modul die Berechtigung braucht, höchstens 300 Zeichen)")
        if scope is not None and (pid not in points.SCOPED_PERMISSIONS or not isinstance(scope, str)
                                  or not scope.strip() or len(scope) > points.SCOPE_MAX):
            errors.append(f"{pid}: „scope“ ist ungültig oder bei dieser Berechtigung nicht erlaubt")
            continue
        if (pid, scope) in declared:
            errors.append(f"Berechtigung {pid} ist doppelt")
        declared.add((pid, scope))
    # eine Fähigkeit mit Datenzugriff nennt ihren Ordner/Bereich erst in der Berechtigung
    needed |= {d for d in declared if d[0] in points.SCOPED_PERMISSIONS and d[0] in capability_perms}
    if ext.valid and declared != needed:
        def label(items):
            return ", ".join(sorted(p if s is None else f"{p} ({s})" for p, s in items))
        if needed - declared:
            errors.append(f"fehlende Berechtigungen: {label(needed - declared)}")
        if declared - needed:
            errors.append(f"nicht benötigte Berechtigungen (Least Privilege): {label(declared - needed)}")

    activation = manifest["activation"]
    if (isinstance(activation, dict) and set(activation) == {"setting"}
            and ext.source == "bundled" and kind == "functional"):
        setting_key = activation["setting"]
        if not isinstance(setting_key, str) or not re.fullmatch(
                r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*){1,3}", setting_key):
            errors.append("„activation.setting“ muss ein gültiger Einstellungsschlüssel sein (z. B. capture.enabled)")
        else:
            ext.activation_setting = setting_key
    elif activation not in ACTIVATIONS:
        errors.append(f"„activation“ muss {' oder '.join(ACTIVATIONS)} sein")
    elif activation == "on-install" and (declared or any(
            points.POINTS[c.point].mode != points.ADDITIVE for c in ext.contributions)):
        errors.append("„on-install“ nur für rein additive Beiträge ohne Berechtigungen")

    ext.fingerprint = _sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    if not ext.valid:
        ext.contributions = []
    return ext


def _layout_lines(content: dict) -> list[str]:
    return [f"{key}: {', '.join(value) if isinstance(value, list) else value}" for key, value in content.items()]


def _skill_lines(content: dict) -> list[str]:
    lines = [f"Stichwörter: {', '.join(content['keywords'])}"]
    if "answer" in content:
        lines.append(f"Feste Antwort: {content['answer']}")
    elif "action" in content:
        lines.append(f"Dienst: {SKILL_ACTIONS[content['action']][2]} — Anfrage: {content['query']}")
    else:
        lines.append(f"Vorlage fürs lokale Modell: {content['prompt']}")
    return lines


def _contribution_lines(c) -> list[str]:
    name, data = c.point_name, c.data
    if name == "ui.theme.global":
        return [f"{key}: {value}" for key, value in points.theme_vars(data).items()]
    if name == "ui.layout.template":
        return _layout_lines(data)
    if name == "chat.skill":
        return _skill_lines(data)
    if name == "personality.expression.profile":
        lines = ["Profil: " + ", ".join(f"{key} {data[key]}" for key in points.PROFILE_OPTIONS)
                 + ("" if "humor" not in data else f", humor {'ja' if data['humor'] else 'nein'}")]
        if "name" in data:
            lines.append(f"Name: {data['name']}")
        return lines + [f"Stil: {line}" for line in data.get("style_lines", [])]
    if name == "personality.expression.overlay":
        return [f"Stil: {line}" for line in data["style_lines"]]
    text = json.dumps(data, ensure_ascii=False)
    return [f"{points.POINTS[c.point].label}: {text if len(text) <= 300 else text[:299] + '…'}"]


def content_preview(ext: Extension) -> list[str]:
    """Der wirksame Inhalt in Klartext — der Nutzer sieht vor dem Aktivieren, WAS die Erweiterung tut, nicht nur
    ihre Rechte (Security-Review 2026-11-07: ein Profil wirkt im Systemprompt)."""
    if not ext.valid:
        return []
    if ext.manifest_version == 2:
        return [line for c in ext.contributions for line in _contribution_lines(c)]
    content = ext.content
    if content is None:
        return []
    if ext.type == "theme":
        return [f"{name}: {value}" for name, value in content.items()]
    if ext.type == "behavior":
        return [f"Profiltext: {content}"]
    if ext.type == "layout":
        return _layout_lines(content)
    return _skill_lines(content)


# ---------------------------------------------------------------- Pakete (ADR 0008 §6, Schritt 4b)
def _safe(text: str) -> str:
    """Pfad aus einem fremden Archiv für eine Meldung: ohne Steuerzeichen, kurz."""
    return _ANY_CONTROL_RE.sub("?", text)[:80]


def _zip_name_error(name: str) -> str | None:
    """Prüft den Rohnamen (orig_filename) eines Zip-Eintrags — zipfile schreibt \\ unter Windows sonst still um."""
    if not name or len(name) > 255:
        return "leerer oder zu langer Pfad"
    if "\\" in name or ":" in name or name.startswith("/") or _ANY_CONTROL_RE.search(name):
        return "Pfad mit \\, :, / am Anfang oder Steuerzeichen"
    path = name[:-1] if name.endswith("/") else name
    for part in path.split("/"):
        if part in ("", ".", ".."):
            return "Pfad mit leerem Teil, . oder .."
        if part[-1] in ". ":
            return "Pfadteil endet auf Punkt oder Leerzeichen"
        if part.split(".", 1)[0].lower() in _RESERVED_NAMES:
            return "reservierter Windows-Name"
    if not PACKAGE_PATH_RE.match(path):
        return "Pfad mit unerlaubten Zeichen"
    return None


def read_package(zip_path: Path, errors: list[str]) -> tuple[dict, dict[str, bytes]] | None:
    """Prüft ein Paket `<id>-<version>.zip` vollständig im Speicher, bevor etwas auf die Platte kommt:
    Pfade, Dateiarten, Größen, Verhältnis, Doppelte, Manifest v2 und SBOM. (Manifest, {Pfad: Inhalt}) oder None."""
    try:
        if _is_link(zip_path) or not zip_path.is_file():
            errors.append("Paket ist keine normale Datei")
            return None
        if zip_path.stat().st_size > MAX_ZIP_BYTES:
            errors.append(f"Paket ist größer als {MAX_ZIP_BYTES // 1_000_000} MB")
            return None
        data: dict[str, bytes] = {}
        with zipfile.ZipFile(zip_path) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                errors.append(f"Paket hat mehr als {MAX_ZIP_ENTRIES} Einträge")
                return None
            seen: dict[str, bool] = {}            # casefold-Pfad -> ist Ordner
            total = 0
            for info in infos:
                name = info.orig_filename
                problem = _zip_name_error(name)
                if problem:
                    errors.append(f"„{_safe(name)}“: {problem}")
                    return None
                is_dir = name.endswith("/")
                mode = (info.external_attr >> 16) & 0o170000
                if mode not in (0, stat.S_IFDIR if is_dir else stat.S_IFREG) or info.external_attr & 0x400:
                    errors.append(f"„{_safe(name)}“ ist keine normale Datei (Verknüpfung oder Gerät)")
                    return None
                if info.flag_bits & 0x1:
                    errors.append(f"„{_safe(name)}“ ist verschlüsselt")
                    return None
                if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    errors.append(f"„{_safe(name)}“ nutzt ein unbekanntes Packverfahren")
                    return None
                key = (name[:-1] if is_dir else name).casefold()
                if key in seen:
                    errors.append(f"„{_safe(name)}“ ist doppelt (Groß-/Kleinschreibung zählt nicht)")
                    return None
                seen[key] = is_dir
                if is_dir:
                    continue
                total += info.file_size
                if info.file_size > MAX_FILE_BYTES or total > MAX_UNPACKED_BYTES:
                    errors.append(f"„{_safe(name)}“ oder das ganze Paket ist zu groß")
                    return None
                if info.file_size > MAX_RATIO * max(info.compress_size, 1):
                    errors.append(f"„{_safe(name)}“ ist verdächtig stark gepackt (mehr als {MAX_RATIO}:1)")
                    return None
            for key in seen:
                parts = key.split("/")
                if any(seen.get("/".join(parts[:i])) is False for i in range(1, len(parts))):
                    errors.append(f"„{_safe(key)}“ liegt unter einer Datei gleichen Namens")
                    return None
            for info in infos:
                if info.orig_filename.endswith("/"):
                    continue
                with zf.open(info) as handle:
                    blob = handle.read(info.file_size + 1)
                if len(blob) != info.file_size:
                    errors.append(f"„{_safe(info.orig_filename)}“: Größe passt nicht zum Verzeichnis")
                    return None
                data[info.orig_filename] = blob
    except (zipfile.BadZipFile, zlib.error, RuntimeError, NotImplementedError, EOFError, ValueError, OSError):
        errors.append("Paket ist kein gültiges Zip-Archiv")
        return None

    try:
        manifest = json.loads(data["manifest.json"].decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        errors.append("manifest.json fehlt im Paket oder ist kein JSON")
        return None
    if not isinstance(manifest, dict) or manifest.get("manifestVersion") != 2:
        errors.append("Pakete brauchen Manifest v2")
        return None
    ext_id, version = manifest.get("id"), manifest.get("version")
    if not (isinstance(ext_id, str) and points.MODULE_ID_RE.match(ext_id) and len(ext_id) <= points.MODULE_ID_MAX
            and isinstance(version, str) and SEMVER_RE.match(version)):
        errors.append("„id“ oder „version“ im Manifest ist ungültig")
        return None
    if zip_path.name != f"{ext_id}-{version}.zip":
        errors.append(f"Paket muss {ext_id}-{version}.zip heißen")
        return None
    try:
        sbom = json.loads(data["sbom.json"].decode("utf-8"))
    except (KeyError, UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        sbom = None
    if not isinstance(sbom, dict) or sbom.get("bomFormat") != "CycloneDX":
        errors.append("sbom.json (CycloneDX) fehlt im Paket")
        return None
    return manifest, data


def _write_tree(target: Path, data: dict[str, bytes]) -> None:
    """Schreibt geprüfte Paketdateien; jede Datei neu (x), jede bleibt unter `target`."""
    root = target.resolve()
    for rel, blob in data.items():
        path = target.joinpath(*rel.split("/"))
        if not path.resolve().is_relative_to(root):
            raise ValueError(rel)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "xb") as handle:
            handle.write(blob)


def _stamped(base: Path, prefix: str) -> Path:
    """Freier Pfad base/<prefix>-JJJJMMTT-HHMMSS[-n]; base wird angelegt."""
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path, n = base / f"{prefix}-{stamp}", 1
    while path.exists():
        n += 1
        path = base / f"{prefix}-{stamp}-{n}"
    return path


def _remove_tree(path: Path) -> None:
    if path.exists() and not _is_link(path):
        shutil.rmtree(path, ignore_errors=True)


def _clean_stale(base: Path, max_age: float = QUARANTINE_TTL_SECONDS) -> None:
    """Abgelaufene Quarantäne/Staging-Reste entfernen (ein Angebot gilt 120 s, ein Rest 10 min)."""
    try:
        children = list(base.iterdir())
    except OSError:
        return
    now = time.time()
    for child in children:
        try:
            if _TOKEN_RE.match(child.name) and now - child.stat().st_mtime > max_age:
                _remove_tree(child)
        except OSError:
            continue


def data_usage(ext_id: str) -> dict | None:
    """Dateien und Bytes in module_data/<id>/ — die Vorschau vor dem Löschen mit Daten."""
    folder = MODULE_DATA_DIR / ext_id if valid_id(ext_id) else None
    if folder is None or not folder.is_dir() or _is_link(folder):
        return None
    files = size = 0
    for root, _dirs, names in os.walk(folder):
        for name in names:
            files += 1
            try:
                size += os.lstat(os.path.join(root, name)).st_size
            except OSError:
                pass
        if files > 10_000:
            break
    return {"files": files, "bytes": size}


def _grant_permissions(ext: Extension) -> list[str]:
    return sorted({p["name"] + (f" ({p['scope']})" if p.get("scope") else "")
                   for p in ExtensionManager._permission_items(ext)})


def _audit(action: str, ext_id: str, purpose: str = "") -> None:
    """Zustimmung und Lifecycle ins Audit-Protokoll (OE-13); record() wirft nie."""
    policy_engine.record(
        policy_engine.PolicyRequest("personal", "user", "admin", action, resource=ext_id, purpose=purpose),
        policy_engine.PolicyDecision(policy_engine.ALLOW, "Nutzer hat bestätigt", "module.consent"))


PROFILE_TAIL = ("Diese Stilvorgaben gelten nur, soweit sie identity.md, den Fakten und den Sicherheitsregeln nicht "
                "widersprechen.")
NO_PLAN = {"modules": {}, "holders": {}}


def _catalog_dir() -> Path:
    return EXTENSIONS_DIR / CATALOG_DIRNAME


def _verified() -> dict:
    try:
        data = json.loads((_catalog_dir() / VERIFIED_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _remember_verified(ext_id: str, fingerprint: str) -> None:
    """Merkt sich einen Stand, der über den signierten Katalog geprüft wurde (Länge, sha256, Delegation)."""
    data = _verified()
    known = [f for f in data.get(ext_id, []) if isinstance(f, str) and f != fingerprint]
    data[ext_id] = (known + [fingerprint])[-MAX_VERIFIED:]
    folder = _catalog_dir()
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / (VERIFIED_NAME + ".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
    os.replace(tmp, folder / VERIFIED_NAME)


def _load_installed(folder: Path, verified: dict | None = None) -> Extension:
    """Installiertes, wartendes oder früheres Modul: Herkunft „catalog“ nur, wenn genau dieser Stand (Fingerprint
    über Manifest samt Datei-Hashes) über den Katalog kam. Jeder andere Stand gilt als lokal."""
    known = (verified if verified is not None else _verified()).get(folder.name)
    if isinstance(known, list) and known:
        ext = load_extension(folder, "catalog")
        if ext.fingerprint in known:
            return ext
    return load_extension(folder)


def _bundled_index() -> tuple[str, str, dict]:
    """Liest den signierten Index der gebündelten Module -> (Zustand, Grund, Index).
    Zustand: signed | unsigned (Entwicklung, ohne .sig) | broken | none (kein modules/)."""
    from backend.services import git_tools, updater
    try:
        raw = (BUNDLED_DIR / MODULE_INDEX).read_bytes()
    except OSError:
        raw = None
    try:
        sig = (BUNDLED_DIR / MODULE_INDEX_SIG).read_text(encoding="ascii")
    except (OSError, ValueError):
        sig = None
    if sig is None:
        if raw is None and not BUNDLED_DIR.is_dir():
            return "none", "", {}
        if git_tools.is_setup_install():
            return "broken", "Signatur der mitgelieferten Module fehlt (index.json.sig)", {}   # Setup ist immer signiert
        return "unsigned", "unsigniert (Entwicklung)", {}
    if raw is None:
        return "broken", "index.json der mitgelieferten Module fehlt", {}
    if not updater.verify_bytes(raw, sig, updater.PUBLIC_KEY):
        return "broken", "Signatur der mitgelieferten Module ist ungültig", {}
    try:
        index = json.loads(raw.decode("utf-8"))
    except ValueError:
        index = None
    if not isinstance(index, dict) or not all(
            valid_id(k) and isinstance(v, dict) and isinstance(v.get("version"), str)
            and isinstance(v.get("manifest_sha256"), str) and SHA256_RE.match(v["manifest_sha256"])
            for k, v in index.items()):
        return "broken", "index.json der mitgelieferten Module ist ungültig", {}
    return "signed", "", index


def scan_bundled() -> tuple[list[Extension], str, str]:
    """Gebündelte Module aus `modules/` (ADR 0005 §9) -> (Module, Zustand, Grund). Passt etwas nicht zum signierten
    Index, bekommt das Modul einen Fehler und der Resolver führt es als „broken“: nie geladen, Start läuft weiter."""
    try:
        folders = sorted(p for p in BUNDLED_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        folders = []
    mods = [load_extension(folder, "bundled") for folder in folders]
    state, reason, index = _bundled_index()
    for m in mods:
        if m.valid and m.manifest_version != 2:
            m.errors.append("Mitgelieferte Module brauchen Manifest v2")
        elif m.valid and m.publisher != "trinity":
            m.errors.append("Mitgelieferte Module kommen nur vom Publisher „trinity“")
        if state == "broken":
            m.errors.append(reason)
        elif state == "unsigned":
            m.trust = "unsigned"
        elif state == "signed":
            entry = index.get(m.id)
            try:
                digest = _sha256((m.path / "manifest.json").read_bytes())
            except OSError:
                digest = ""
            if entry is None:
                m.errors.append("steht nicht im signierten Index")
            elif entry["version"] != m.manifest.get("version"):
                m.errors.append(f"Version passt nicht zum signierten Index ({entry['version']})")
            elif digest != entry["manifest_sha256"]:
                m.errors.append("Prüfsumme passt nicht zum signierten Index")
            else:
                m.trust = "signed"
    if state == "signed":
        present = {m.id for m in mods}
        mods += [Extension(id=mid, path=BUNDLED_DIR / mid, source="bundled",
                           errors=["Modulordner fehlt (steht im signierten Index)"])
                 for mid in sorted(set(index) - present)]
    return mods, state, reason


class ExtensionManager:
    """Liest `EXTENSIONS_DIR` bei jedem Aufruf neu; Freigaben stehen in settings.json (`extensions.active`), die
    Wahl bei belegten Plätzen in `extensions.slots` ({schlüssel: modul-id}). Wer wirkt, entscheidet der Resolver
    (ADR 0005 §6): nichts wird still abgeschaltet."""

    def __init__(self, settings: dict):
        self.settings = settings
        self.enabled = bool(config.get(settings, "extensions.enabled", True))   # Settings-Panel schaltet live um

    # ------------------------------------------------------------- Zustand
    def _approved(self) -> dict[str, str]:
        entries = config.get(self.settings, "extensions.active", []) or []
        return {e["id"]: e["fingerprint"] for e in entries
                if isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("fingerprint"), str)}

    def _slots(self) -> dict[str, str]:
        slots = config.get(self.settings, "extensions.slots", {})
        if not isinstance(slots, dict):
            return {}
        return {k: v for k, v in slots.items() if isinstance(k, str) and isinstance(v, str)}

    def _bundled_off(self, extensions=None) -> frozenset[str]:
        """`extensions.bundled_off` plus gebündelte Funktionsmodule mit `activation.setting != True` (ADR 0009 §2)."""
        off = config.get(self.settings, "extensions.bundled_off", [])
        result = {x for x in off if isinstance(x, str)} if isinstance(off, list) else set()
        if extensions is not None:
            for ext in extensions:
                if ext.source == "bundled" and ext.activation_setting:
                    if config.get(self.settings, ext.activation_setting, False) is not True:
                        result.add(ext.id)
        return frozenset(result)

    def _sync_activation_setting(self, ext: Extension, enabled: bool) -> None:
        """Schreibt den zugehörigen settings.json-Schalter für ein gebündeltes Funktionsmodul (ADR 0009 §2)."""
        if not ext.activation_setting:
            return
        parts = ext.activation_setting.split(".")
        patch: dict = {parts[-1]: bool(enabled)}
        for key in reversed(parts[:-1]):
            patch = {key: patch}
        config.update_settings(patch)

    def scan(self) -> list[Extension]:
        try:
            folders = sorted(p for p in EXTENSIONS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            folders = []
        verified = _verified()
        return [_load_installed(folder, verified) for folder in folders] + scan_bundled()[0]

    def bundled_report(self) -> dict:
        """Prüfstand der gebündelten Module für Health: state signed | unsigned | broken | none."""
        mods, state, reason = scan_bundled()
        broken = [m for m in mods if not m.valid]
        reason = reason or "; ".join(sorted({e for m in broken for e in m.errors}))
        return {"state": "broken" if broken else state, "reason": reason,
                "broken": sorted(m.name for m in broken), "count": len(mods)}

    def _preset(self) -> str:
        preset = config.get(self.settings, "appearance.preset")
        return preset if preset in BUNDLED_THEMES else DEFAULT_PRESET

    def plan(self, extensions=None, approved=None, slots=None, bundled_off=None) -> dict:
        """Mitgelieferte Themes: das von `appearance.preset` gewählte (oder per Platz gewählte) wirkt, die anderen
        ruhen („off“) — nie „braucht Entscheidung“. Ruhend heißt hier nicht abgeschaltet: `bundled_off` bleibt."""
        extensions = self.scan() if extensions is None else extensions
        slots = dict(self._slots() if slots is None else slots)
        off = frozenset(self._bundled_off(extensions) if bundled_off is None else bundled_off)
        themes = {e.id for e in extensions if e.source == "bundled" and e.valid and e.id in _THEME_IDS}
        choice = slots.get(THEME_KEY)
        if choice not in themes:
            choice = BUNDLED_THEMES[self._preset()]
            if not isinstance(slots.get(THEME_KEY), str) and choice in themes:
                slots[THEME_KEY] = choice
        resting = themes - {choice} - off
        plan = module_resolver.resolve(extensions, self._approved() if approved is None else approved,
                                       slots, off | resting)
        for mid in resting:
            plan["modules"][mid]["reason"] = "Ein anderes Aussehen ist gewählt"
        return plan

    @staticmethod
    def _live_ids(plan: dict) -> set[str]:
        return {mid for mid, e in plan["modules"].items() if e["status"] in module_resolver.LIVE}

    def _state(self) -> tuple[list[Extension], dict]:
        if not self.enabled:
            return [], NO_PLAN
        extensions = self.scan()
        plan = self.plan(extensions)
        live = self._live_ids(plan)
        return [e for e in extensions if e.id in live], plan

    def active(self) -> list[Extension]:
        """Wirksame Module: aktiv oder (Altbestand mit Doppelbelegung) „braucht Entscheidung“."""
        return self._state()[0]

    @staticmethod
    def _held(state, key: str):
        """(Modul, Beitrag), das den exklusiven Platz `key` hält — Platz und Punkt heißen hier gleich."""
        live, plan = state
        holder = plan["holders"].get(key)
        for ext in live:
            if ext.id == holder:
                return next(((ext, c) for c in ext.contributions if c.point_name == key), None)
        return None

    # --------------------------------------------------------------- Hooks
    def theme_vars(self, state=None) -> dict[str, str]:
        held = self._held(state or self._state(), THEME_KEY)
        if held is None or held[0].source == "bundled":   # mitgelieferte Themes wirken über appearance.theme
            return {}
        ext, c = held
        return dict(c.data) if ext.manifest_version == 1 else points.theme_vars(c.data)

    def theme_snapshot(self) -> dict:
        """Das aufgelöste Theme für `appearance.theme`: tokens (Schema v2 ohne label) oder None für das neutrale
        Rückfall-Theme, dazu `vars` eines v1-Themes (immer alle THEME_VARS, None = nicht gesetzt — so ersetzt
        das Zusammenführen in update_settings alte Werte statt sie zu behalten)."""
        preset = self._preset()
        snap = {"for": preset, "tokens": None, "vars": None}
        if not self.enabled:
            return snap
        extensions = self.scan()
        plan = self.plan(extensions)
        held = self._held(([e for e in extensions if e.id in self._live_ids(plan)], plan), THEME_KEY)
        if held is None:
            return snap
        ext, c = held
        data = c.data
        if ext.manifest_version == 1:
            snap["vars"] = {name: c.data.get(name) for name in THEME_VARS}
            base = next((e for e in extensions if e.id == BUNDLED_THEMES[preset] and e.source == "bundled"
                         and e.valid and e.id not in self._bundled_off()), None)
            data = next((x.data for x in base.contributions if x.point_name == THEME_KEY), None) if base else None
        if data:
            snap["tokens"] = {k: v for k, v in data.items() if k != "label"}
        return snap

    def sync_theme(self) -> bool:
        """Schreibt `appearance.theme` nur, wenn es sich geändert hat. True = geschrieben.
        shortcut: liest die Platte nicht neu — ändert der Assistent appearance.preset, während das Backend läuft,
        sieht es das erst nach einem Neustart; Electron nutzt bis dahin die eigenen Werte (`for` passt nicht)."""
        snap = self.theme_snapshot()
        if config.get(self.settings, "appearance.theme") == snap:
            return False
        if not config.update_settings({"appearance": {"theme": snap}}):
            logger.warning("Aufgelöstes Theme konnte nicht nach settings.json geschrieben werden")
            return False
        if not isinstance(self.settings.get("appearance"), dict):
            self.settings["appearance"] = {}
        self.settings["appearance"]["theme"] = snap
        return True

    def select_theme(self) -> None:
        """Panel „Aussehen“ hat `appearance.preset` geändert: das passende mitgelieferte Modul übernimmt."""
        mod_id = BUNDLED_THEMES[self._preset()]
        ext = next((e for e in self.scan() if e.id == mod_id and e.source == "bundled" and e.valid), None)
        if ext is not None and self.activate(mod_id, ext.fingerprint, choose=True)[0]:
            return
        if self._slots().get(THEME_KEY):          # Modul fehlt oder ist defekt: Platzwahl lösen, Rückfall zeigen
            self._save_active(self._approved(), {THEME_KEY: None})
        self.sync_theme()

    def startup_theme(self) -> bool:
        """Beim Start: falls noch das entfernte Preset „nocturne“ eingetragen ist, einmalig auf Titanium Copper
        umstellen. Dann `appearance.theme` abgleichen; das schreibt nur bei Änderung (erster Start, Update eines
        mitgelieferten Themes). True = settings.json geschrieben."""
        wrote = False
        if config.get(self.settings, "appearance.preset") == "nocturne":
            wrote = bool(config.update_settings({"appearance": {"preset": DEFAULT_PRESET}}))
            if wrote:
                if not isinstance(self.settings.get("appearance"), dict):
                    self.settings["appearance"] = {}
                self.settings["appearance"]["preset"] = DEFAULT_PRESET
        return self.sync_theme() or wrote

    def layout(self, state=None) -> dict:
        held = self._held(state or self._state(), "ui.layout.template")
        return dict(held[1].data) if held else {}

    def expression(self, state=None) -> dict | None:
        """Das wirksame Ausdrucksprofil (Schritt 5b) -> {module, params, from_user, text} oder None, wenn kein
        Hauptprofil wirkt (Erweiterungen aus, Standardprofil abgeschaltet). params: Anrede, Ton, Länge und Humor des
        Hauptprofils; eine gültige Wahl aus der Einrichtung geht vor (Nutzerkonfiguration vor Profil, ADR 0005 §6).
        Nie der Name aus der Einrichtung (Regel 11: der Auftrag an Groq trägt diese Sätze). text: die festen Sätze
        dazu, beim Standardprofil ohne Wahl leer — seine Werte (du, locker, kurz) stehen schon in identity.md und
        STYLE_REMINDER, so bleibt der Prompt ohne Einrichtung wie vor 5b."""
        held = self._held(state or self._state(), PROFILE_KEY)
        if held is None:
            return None
        ext, c = held
        choices = config.get(self.settings, "setup.behavior")
        from_user = points.profile_choices_valid(choices)
        source = choices if from_user else c.data
        params = {key: source[key] for key in (*points.PROFILE_OPTIONS, "humor") if key in source}
        text = points.profile_text(params) if from_user or ext.id != STANDARD_PROFILE else ""
        return {"module": ext.id, "params": params, "from_user": from_user, "text": text}

    def capabilities(self, state=None) -> list[dict]:
        """Fähigkeiten der wirksamen Module (`capability.register`) für Trinitys Eigenwissen (v7.2 §4.2)."""
        live, _plan = state or self._state()
        return [{"id": c.id, "label": c.data["label"], "description": c.data["description"]}
                for ext in live for c in ext.contributions if c.point_name == "capability.register"]

    def profile_block(self) -> str:
        """Hauptprofil (exklusiv) zuerst, dann Stil-Ergänzungen in ID-Reihenfolge; der Schlusssatz nur einmal.
        Die festen Sätze aus `expression()` zählen nicht zum Stil-Budget des Resolvers (kein Freitext)."""
        state = self._state()
        live, plan = state
        holders = plan["holders"]
        parts = []

        def part(ext: Extension, text: str) -> None:
            who = "mitgeliefert" if ext.source == "bundled" else "vom Nutzer aktiviert"
            parts.append(f"[PROFIL — Erweiterung „{prompt_label(ext)}“, {who}]\n{text}")

        main = self._held(state, PROFILE_KEY)
        if main:
            lines = [t for t in (self.expression(state)["text"],) if t] + main[1].data.get("style_lines", [])
            if lines:
                part(main[0], "\n".join(lines))
        for ext in live:
            for c in ext.contributions:
                if c.point_name != "personality.expression.overlay" or any(holders.get(k) != ext.id for k in c.keys):
                    continue   # v1-Verhalten wirkt nur als Halter von legacy.behavior
                part(ext, c.data if isinstance(c.data, str) else "\n".join(c.data["style_lines"]))
        return "\n".join(parts) + "\n" + PROFILE_TAIL if parts else ""

    def match_skill(self, text: str, keyword_hit) -> Extension | None:
        """Erste wirksame Skill-Erweiterung, deren Stichwort trifft (`keyword_hit` aus dem Orchestrator: UND-Gruppen
        „a+b“, ue/ü gleich). Ein doppelt belegtes Stichwort zählt nur beim Halter."""
        lowered = str(text or "").lower()
        live, plan = self._state()
        holders = plan["holders"]
        for ext in live:
            for c in ext.contributions:
                if c.point_name == "chat.skill" and any(
                        holders.get(f"chat.skill.keyword:{k}") == ext.id and keyword_hit(k, lowered)
                        for k in c.data["keywords"]):
                    return dataclasses.replace(ext, content=c.data)
        return None

    @staticmethod
    def skill_route(ext: Extension, text: str) -> tuple[str, str] | None:
        """Skill mit Dienst-Aktion -> (eingebauter Intent, Text für dessen Handler); sonst None. Der Handler läuft
        wie ein normaler Befehl, also auch durch die Datenschleuse."""
        action = ext.content.get("action") if isinstance(ext.content, dict) else None
        if action not in SKILL_ACTIONS:
            return None
        return SKILL_ACTIONS[action][0], ext.content["query"].replace("{text}", str(text))

    @staticmethod
    def skill_reply(ext: Extension, text: str, router) -> dict:
        """Antwort einer Skill-Erweiterung: feste Antwort ohne Modell oder Vorlage nur ans lokale Modell."""
        if "answer" in ext.content:
            return {"text": ext.content["answer"], "source": f"extension-{ext.id}"}
        prompt = ext.content["prompt"].replace("{text}", str(text))
        try:
            result = router.ask(SKILL_SYSTEM_PROMPT, [{"role": "user", "content": prompt}],
                                task_type="chat", local_only=True)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Skill-Erweiterung %s: Modellaufruf fehlgeschlagen: %s", ext.id, exc)
            result = {}
        answer = str((result or {}).get("text") or "").strip()
        if not answer or (result or {}).get("source") == "fallback":
            return {"text": SKILL_UNAVAILABLE.format(name=ext.name), "source": "fallback"}
        return {"text": answer, "source": f"extension-{ext.id}"}

    # ------------------------------------------------------------- Aktionen
    def _grants(self) -> dict[str, dict]:
        """`extensions.grants`: je Modul Version und Rechte der letzten Zustimmung (Rechte-Diff beim Update)."""
        grants = config.get(self.settings, "extensions.grants", {})
        return {k: v for k, v in grants.items() if isinstance(v, dict)} if isinstance(grants, dict) else {}

    def _save_active(self, approved: dict[str, str], slots: dict | None = None, grants: dict | None = None,
                     bundled_off=None, appearance: dict | None = None) -> bool:
        """Freigaben, Platzwahl, Rechte und abgeschaltete gebündelte Module in EINEM Schreibvorgang; None im
        Platz/Recht löscht den Eintrag, `bundled_off=None` lässt die Liste stehen. `appearance`: mitgeschriebene
        Werte unter `appearance` (Theme-Wahl)."""
        entries = [{"id": k, "fingerprint": v} for k, v in sorted(approved.items())]
        patch = {"active": entries, **({"slots": slots} if slots else {}), **({"grants": grants} if grants else {})}
        if bundled_off is not None:
            patch["bundled_off"] = sorted(bundled_off)
        if not config.update_settings({"extensions": patch, **({"appearance": appearance} if appearance else {})}):
            return False
        if appearance:
            if not isinstance(self.settings.get("appearance"), dict):
                self.settings["appearance"] = {}
            self.settings["appearance"].update(appearance)
        ext_settings = self.settings.setdefault("extensions", {})
        ext_settings["active"] = entries
        if bundled_off is not None:
            ext_settings["bundled_off"] = patch["bundled_off"]
        for key, value in (("slots", slots), ("grants", grants)):
            if value:
                if not isinstance(ext_settings.get(key), dict):
                    ext_settings[key] = {}
                ext_settings[key].update(value)
        return True

    def displaced_by(self, ext: Extension, extensions=None) -> list[str]:
        """Vorschau: Namen der wirksamen Module, die ruhen würden, wenn `ext` (auch noch nicht installiert) mit
        „Stattdessen verwenden“ aktiviert wird."""
        given = self.scan() if extensions is None else extensions
        extensions = [e for e in given if e.id != ext.id] + [ext]
        approved, slots, off = self._approved(), self._slots(), self._bundled_off(extensions)
        before = self._live_ids(self.plan(given, approved, slots, off))   # wie es jetzt ist, mit dem alten Stand
        approved[ext.id] = ext.fingerprint       # gebündelt zählt statt der Freigabe nur bundled_off
        off = off - {ext.id}
        chosen = {key: ext.id for key in self.plan(extensions, approved, slots, off)["modules"][ext.id]["collisions"]}
        after = self._live_ids(self.plan(extensions, approved, {**slots, **chosen}, off))
        names = {e.id: e.name for e in extensions}
        return sorted(names[mid] for mid in before - after - {ext.id})

    def _dependents(self, extensions, approved: dict, ext_id: str) -> list[str]:
        off = self._bundled_off()
        return [e.name for e in extensions if (e.id not in off if e.source == "bundled" else e.id in approved)
                and any(d == ext_id for d, _ in e.requires)]

    def activate(self, ext_id: str, fingerprint: str, choose: bool = False,
                 expect_paused: list[str] | None = None) -> tuple[bool, str]:
        """`choose=True` heißt: der Nutzer hat „Stattdessen verwenden“ gewählt — das Modul übernimmt die belegten
        Plätze, die bisherigen Halter ruhen (bleiben freigegeben). Ohne Wahl wird nichts verdrängt.
        `expect_paused`: die IDs, die das bestätigte Angebot als ruhend genannt hat — sonst neu bestätigen."""
        error, plan = self._activation_plan(ext_id, fingerprint, choose)
        if error:
            return False, error
        ext, paused = plan["ext"], plan["paused"]
        if expect_paused is not None and sorted(expect_paused) != [mid for mid, _ in paused]:
            return False, "Die Lage hat sich geändert — bitte noch einmal aktivieren."
        grant = {"version": ext.version, "permissions": _grant_permissions(ext),
                 "granted_at": datetime.now().isoformat(timespec="seconds")}
        preset = plan["preset"]                  # mitgeliefertes Theme: gewählt wird über appearance.preset
        swapped = None
        old_grant = self._grants().get(ext.id) or {}
        was_approved = plan["replaced"] is not None and self._approved().get(ext.id) == plan["replaced"].fingerprint
        if plan["replaced"] is not None:
            swapped = self._apply_pending(ext.id)
            if swapped is None:
                return False, "Konnte das Update nicht übernehmen — der bisherige Stand bleibt."
        if not self._save_active(plan["approved"], {**plan["chosen"], THEME_KEY: None} if preset
                                 else (plan["chosen"] or None),
                                 {ext.id: grant}, plan["bundled_off"] if ext.source == "bundled" else None,
                                 {"preset": preset} if preset else None):
            if swapped is not None:
                self._undo_pending(ext.id, swapped[0])
            return False, "Konnte die Freigabe nicht speichern (settings.json)."
        if swapped is not None:
            if was_approved:                     # ein Rollback holt diese Freigabe zurück
                try:
                    (swapped[0] / APPROVAL_MARK).write_text(json.dumps(
                        {"fingerprint": plan["replaced"].fingerprint,
                         "granted_at": str(old_grant.get("granted_at") or "")}), encoding="utf-8")
                except OSError as exc:
                    logger.warning("Update %s: Freigabe der Vorversion nicht notiert: %s", ext.id, exc)
            self._prune_previous(ext.id)
            _audit("module.update", ext.id, f"{plan['replaced'].version} -> {ext.version}")
        _audit("module.activate", ext.id, f"{ext.version}; Rechte: {', '.join(grant['permissions']) or 'keine'}")
        self._sync_activation_setting(ext, True)
        message = f"„{ext.name}“ ist aktiv."
        if swapped is not None:
            message += f" Version {plan['replaced'].version} liegt als Vorversion bereit."
        if paused:
            message += (f" Es ruhen: {', '.join(n for _, n in paused)} — sie bleiben freigegeben und lassen sich "
                        "zurückholen.")
        self.sync_theme()
        return True, message

    def activation_offer(self, ext_id: str, fingerprint: str, choose: bool = False) -> str | tuple[str, dict]:
        """Text für die Zustimmung zu den Berechtigungen (Marketplace §7), getrennt von der Installation.
        (Text, {"paused": [...]}) oder ein Fehlertext."""
        error, plan = self._activation_plan(ext_id, fingerprint, choose)
        if error:
            return error
        ext, paused = plan["ext"], plan["paused"]
        if plan["was_live"] and not plan["chosen"] and (ext.source == "bundled"
                                                        or self._approved().get(ext.id) == ext.fingerprint):
            return f"„{ext.name}“ ist schon aktiv."
        rights = "; ".join(p["name"] + (f" ({p['scope']})" if p.get("scope") else "")
                           + (f": {p['purpose']}" if p.get("purpose") else "")
                           for p in self._permission_items(ext)) or "keine"
        text = (f"„{ext.name}“ {ext.version} aktivieren? Rechte: {rights}." if plan["replaced"] is None else
                f"Update von „{ext.name}“ auf {ext.version} übernehmen (bisher {plan['replaced'].version})? "
                f"Rechte: {rights}.")
        grant = self._grants().get(ext.id)
        if grant and isinstance(grant.get("permissions"), list):
            new = sorted(set(_grant_permissions(ext)) - set(grant["permissions"]))
            if new:
                text += f" Neu gegenüber der letzten Freigabe ({grant.get('version', '?')}): {', '.join(new)}."
        if paused:
            text += f" Dann ruhen: {', '.join(n for _, n in paused)} — sie bleiben freigegeben."
        extra = {"paused": [mid for mid, _ in paused]}
        if ext.manifest.get("kind") == "functional" or any(
                p["name"] not in points.DISPLAY_PERMISSIONS for p in self._permission_items(ext)):
            extra["tier"] = "B"         # Rechte erteilen oder erweitern: Gegenzeichnung (ADR 0006 Punkt 3.3)
        return text, extra

    def _activation_plan(self, ext_id: str, fingerprint: str, choose: bool) -> tuple[str | None, dict]:
        """Gemeinsame Prüfung für Angebot und Ausführung: (Fehlertext, {}) oder (None, Plan)."""
        if not self.enabled:
            return "Erweiterungen sind abgeschaltet (extensions.enabled).", {}
        extensions = self.scan()
        names = {e.id: e.name for e in extensions}
        ext = next((e for e in extensions if e.id == ext_id), None)
        if ext is None:
            return "Diese Erweiterung gibt es nicht.", {}
        update = self._pending(ext.id) if ext.source != "bundled" else None
        replaced = None
        target_ext = update if update is not None and fingerprint == update.fingerprint else ext
        revoked = self._revocation(target_ext)
        if revoked:
            return f"„{ext.name}“ {target_ext.version} ist gesperrt ({revoked}). Es lässt sich erst wieder " \
                   "einschalten, wenn die Sperre aufgehoben ist.", {}
        if update is not None and fingerprint == update.fingerprint and fingerprint != ext.fingerprint:
            # wartendes Update: geplant wird mit der neuen Version, die alte läuft bis zur Ausführung weiter
            replaced, ext = ext, update
        elif not ext.valid:
            return f"„{ext.name}“ ist ungültig: {'; '.join(ext.errors)}", {}
        elif fingerprint != ext.fingerprint:
            # freigegeben wird genau der Stand, den der Nutzer gesehen hat
            return f"„{ext.name}“ hat sich seit der Anzeige geändert — bitte die Details neu ansehen.", {}
        approved, slots, off = self._approved(), self._slots(), self._bundled_off(extensions)
        before = self._live_ids(self.plan(extensions, approved, slots, off))
        if replaced is not None:
            extensions = [ext if e.id == ext.id else e for e in extensions]
        preset = next((k for k, v in BUNDLED_THEMES.items() if v == ext.id), None) if ext.source == "bundled" else None
        if ext.source == "bundled":
            off = off - {ext.id}                 # gebündelt: wirkt, solange es nicht abgeschaltet ist
        else:
            approved[ext.id] = ext.fingerprint
        was_live = ext.id in before
        if preset:                               # Theme-Wechsel: die anderen Themes ruhen, das ist kein Verdrängen
            slots = {**slots, THEME_KEY: ext.id}
            before -= _THEME_IDS
        plan = self.plan(extensions, approved, slots, off)
        entry = plan["modules"][ext.id]
        if entry["status"] == "missing_dependency":
            dep = entry.get("dependency", "")
            rng = next((r for d, r in ext.requires if d == dep), "*")
            return (f"„{ext.name}“ braucht zuerst die aktive Erweiterung „{dep}“"
                    + ("" if rng == "*" else f" in Version {rng}") + "."), {}
        chosen = {}
        if entry["collisions"]:
            if not choose:
                return f"„{ext.name}“: {entry['reason']}. Mit „Stattdessen verwenden“ übernimmt sie den Platz.", {}
            chosen = {key: ext.id for key in entry["collisions"]}
            plan = self.plan(extensions, approved, {**slots, **chosen}, off)
            entry = plan["modules"][ext.id]
        if entry["status"] != "active":
            return f"„{ext.name}“ kann nicht wirken: {entry['reason'] or entry['status']}.", {}
        paused = sorted(((mid, names.get(mid, mid)) for mid in before - self._live_ids(plan) - {ext.id}),
                        key=lambda p: p[0])
        if paused and not choose:
            return (f"„{ext.name}“ würde {', '.join(n for _, n in paused)} pausieren. Mit „Stattdessen verwenden“ "
                    "bestätigen."), {}
        return None, {"ext": ext, "approved": approved, "chosen": chosen, "paused": paused,
                      "was_live": was_live, "bundled_off": off, "preset": preset, "replaced": replaced}

    def deactivate(self, ext_id: str) -> tuple[bool, str]:
        extensions = self.scan()
        ext_obj = next((e for e in extensions if e.id == ext_id), None)
        bundled = bool(ext_obj and ext_obj.source == "bundled")
        approved, off = self._approved(), self._bundled_off(extensions)
        if (ext_id in off) if bundled else (ext_id not in approved):
            return True, "Die Erweiterung war schon aus."
        slots = self._slots()
        before = self._live_ids(self.plan(extensions, approved, slots, off))
        dependents = self._dependents(extensions, approved, ext_id)
        if bundled:
            off = off | {ext_id}                 # gebündelt: abschalten statt Freigabe entziehen
        else:
            approved.pop(ext_id)
        cleared = {k: None for k, v in slots.items() if v == ext_id}
        if not self._save_active(approved, cleared or None, {ext_id: None},   # Rechte widerrufen
                                 off if bundled else None):
            return False, "Konnte die Änderung nicht speichern (settings.json)."
        _audit("module.deactivate", ext_id)
        if ext_obj is not None:
            self._sync_activation_setting(ext_obj, False)
        note = f" Ohne sie ruhen auch: {', '.join(dependents)}." if dependents else ""
        back = sorted(e.name for e in extensions
                      if e.id in self._live_ids(self.plan(extensions)) - before - {ext_id})
        if back:
            note += f" Wieder aktiv: {', '.join(back)}."
        self.sync_theme()
        return True, "Erweiterung ausgeschaltet." + note

    def delete(self, ext_id: str, with_data: bool = False) -> tuple[bool, str]:
        """Deinstallieren (Marketplace §7): Freigabe und Rechte widerrufen, Modul und Vorversionen in den Papierkorb,
        `module_data/<id>/` nur mit `with_data` (das Panel zeigt vorher Dateien und Größe)."""
        if not valid_id(ext_id):
            return False, "Diese Erweiterung gibt es nicht."
        folder = EXTENSIONS_DIR / ext_id
        if not folder.is_dir() and (BUNDLED_DIR / ext_id).is_dir():
            return False, "Mitgelieferte Module lassen sich nur abschalten."
        if not folder.is_dir() or _is_link(folder):
            return False, "Diese Erweiterung gibt es nicht."
        approved = self._approved()
        dependents = self._dependents(self.scan(), approved, ext_id)
        if dependents:
            return False, f"Wird noch gebraucht von: {', '.join(dependents)}. Diese zuerst ausschalten."
        cleared = {k: None for k, v in self._slots().items() if v == ext_id}
        granted = ext_id in self._grants()
        if ext_id in approved or cleared or granted:
            approved.pop(ext_id, None)
            if not self._save_active(approved, cleared or None, {ext_id: None} if granted else None):
                return False, "Konnte die Änderung nicht speichern (settings.json)."
        trash_dir = EXTENSIONS_DIR / TRASH_DIRNAME
        trash = _stamped(trash_dir, ext_id)
        try:
            shutil.move(str(folder), str(trash))
        except OSError as exc:
            logger.warning("Erweiterung %s konnte nicht in den Papierkorb: %s", ext_id, exc)
            return False, "Konnte die Erweiterung nicht in den Papierkorb verschieben."
        for old in self._previous_versions(ext_id):
            try:
                shutil.move(str(old), str(_stamped(trash_dir, f"{ext_id}-vorversion")))
            except OSError as exc:
                logger.warning("Vorversion %s konnte nicht in den Papierkorb: %s", old.name, exc)
        self._discard_pending(ext_id)
        message = f"In den Papierkorb verschoben ({TRASH_DIRNAME}/{trash.name})."
        moved = False
        if with_data and data_usage(ext_id):
            data_trash = _stamped(trash_dir, f"{ext_id}-daten")
            try:
                shutil.move(str(MODULE_DATA_DIR / ext_id), str(data_trash))
                moved = True
                message += f" Die Daten liegen in {TRASH_DIRNAME}/{data_trash.name}."
            except OSError as exc:
                logger.warning("Daten von %s konnten nicht in den Papierkorb: %s", ext_id, exc)
                message += " Die Daten konnten nicht verschoben werden, sie liegen noch in module_data."
        _audit("module.uninstall", ext_id, "mit Daten" if moved else "")
        self.sync_theme()
        return True, message

    # -------------------------------------------- Installation und Rollback (Marketplace §7)
    def packages(self) -> list[str]:
        """Pakete `<id>-<version>.zip` im Eingang `extensions/.inbox/` — die Quelle bis zum Katalog (Schritte 8/10)."""
        inbox = EXTENSIONS_DIR / INBOX_DIRNAME
        try:
            if _is_link(inbox):
                return []
            names = sorted(p.name for p in inbox.iterdir()
                           if p.suffix.lower() == ".zip" and not _is_link(p) and p.is_file())
        except OSError:
            return []
        return names[:50]

    def check_package(self, file_name: str) -> str | tuple[str, dict]:
        """Installation, Teil 1: Paket prüfen, in die Quarantäne entpacken, Plan nennen. Installiert wird erst nach
        der Bestätigung (install_package). (Text, {"token", "fingerprint"}) oder ein Fehlertext."""
        if not self.enabled:
            return "Erweiterungen sind abgeschaltet (extensions.enabled)."
        if not isinstance(file_name, str) or file_name not in self.packages():
            return "Dieses Paket liegt nicht im Eingang."
        return self._check_file(EXTENSIONS_DIR / INBOX_DIRNAME / file_name, file_name)

    def _check_file(self, path: Path, file_name: str, entry: dict | None = None) -> str | tuple[str, dict]:
        """Gemeinsamer Teil für Eingang und Katalog. `entry`: der geprüfte Katalogeintrag (Länge und sha256 hat
        `catalog.fetch` schon geprüft) — dann müssen ID, Version und Publisher genau dazu passen."""
        quarantine = EXTENSIONS_DIR / QUARANTINE_DIRNAME
        _clean_stale(quarantine)
        _clean_stale(EXTENSIONS_DIR / STAGING_DIRNAME)
        errors: list[str] = []
        package = read_package(path, errors)
        if package is None:
            return f"Paket abgelehnt: {'; '.join(errors)}"
        manifest, data = package
        if entry is not None and (manifest.get("id"), manifest.get("version"), manifest.get("publisher")) != \
                (entry.get("id"), entry.get("version"), entry.get("publisher")):
            return "Paket abgelehnt: Inhalt passt nicht zum signierten Katalogeintrag."
        token = secrets.token_hex(16)
        holder = quarantine / token
        try:
            _write_tree(holder / manifest["id"], data)
        except (OSError, ValueError) as exc:
            _remove_tree(holder)
            logger.warning("Paket %s: Quarantäne fehlgeschlagen: %s", _safe(file_name), exc)
            return "Das Paket konnte nicht in die Quarantäne entpackt werden."
        ext = (load_extension(holder / manifest["id"], "catalog") if entry is not None
               else _load_installed(holder / manifest["id"]))
        if not ext.valid:
            _remove_tree(holder)
            return f"Paket abgelehnt: {'; '.join(ext.errors)}"
        revoked = self._revocation(ext)
        if revoked:
            _remove_tree(holder)
            return f"Paket abgelehnt: {revoked}."
        extensions = self.scan()
        current = next((e for e in extensions if e.id == ext.id), None)
        if (entry is not None and current is not None
                and module_resolver.parse_version(ext.version) < module_resolver.parse_version(current.version)):
            # Rollback-Schutz: ältere Katalogversionen nur über „Vorversion wiederherstellen“
            _remove_tree(holder)
            return (f"Version {ext.version} ist älter als die installierte {current.version}. Ein Downgrade über "
                    "den Katalog ist gesperrt — nutze „Vorversion wiederherstellen“.")
        if current is not None and current.fingerprint == ext.fingerprint:
            _remove_tree(holder)
            return "Genau dieser Stand ist schon installiert."
        pending = self._pending(ext.id)
        if pending is not None and pending.fingerprint == ext.fingerprint:
            _remove_tree(holder)
            return "Genau dieser Stand wartet schon auf deine Zustimmung."
        waits = current is not None and self._approved().get(current.id) == current.fingerprint
        text = f"„{ext.name}“ {ext.version} von {ext.publisher} installieren?"
        if current is not None:
            older = module_resolver.parse_version(ext.version) < module_resolver.parse_version(current.version)
            text += (f" Ersetzt Version {current.version}" + (" (Downgrade)" if older else "")
                     + ", die als Vorversion erhalten bleibt.")
            if waits:
                text += f" Version {current.version} läuft weiter, bis du die neue Version aktivierst."
        installed = {e.id: e.version for e in extensions}
        missing = [d + ("" if rng == "*" else f" {rng}") for d, rng in ext.requires
                   if d not in installed or not module_resolver.satisfies(installed[d], rng)]
        if missing:
            text += f" Braucht noch: {', '.join(missing)}."
        displaced = self.displaced_by(ext, extensions)
        if displaced:
            text += f" Belegt einen Platz von {', '.join(displaced)} — beim Aktivieren entscheidest du."
        text += (" Die Rechte bestätigst du beim Aktivieren einzeln." if waits
                 else " Es bleibt aus, bis du es aktivierst; die Rechte bestätigst du dann einzeln.")
        if entry is not None:
            _remember_verified(ext.id, ext.fingerprint)
        return text, {"token": token, "fingerprint": ext.fingerprint}

    # ---- Katalog (ADR 0008)
    def catalog(self) -> catalog_client.Catalog:
        """Quellen aus `marketplace.sources` (lokale Ordner, Spiegel der Reihe nach). Stand liegt in `.catalog/`."""
        raw = self.settings.get("marketplace") if isinstance(self.settings.get("marketplace"), dict) else {}
        sources = [s for s in raw.get("sources", []) if isinstance(s, str) and s.strip()] \
            if isinstance(raw.get("sources"), list) else []
        return catalog_client.Catalog(_catalog_dir(), sources[:catalog_client.MAX_SOURCES])

    def channel(self) -> str:
        raw = self.settings.get("marketplace") if isinstance(self.settings.get("marketplace"), dict) else {}
        return raw.get("channel") if raw.get("channel") in CHANNELS else "stable"

    def _revocation(self, ext: Extension) -> str:
        """Sperre aus dem zuletzt geprüften Katalog. Mitgelieferte Module kommen mit dem Setup (eigene Signatur)."""
        if ext.source == "bundled":
            return ""
        return catalog_client.revocation(self.catalog().state(), ext.id, ext.version, ext.publisher)

    def catalog_refresh(self, now: datetime | None = None) -> dict:
        """Katalog neu prüfen und gesperrte installierte Module sofort anhalten (Marketplace §7, ADR 0008 §5)."""
        if not self.enabled:
            return {"status": "off", "text": "Erweiterungen sind abgeschaltet (extensions.enabled)."}
        result = self.catalog().refresh(now)
        if result["status"] == "ok":
            stopped = self._apply_revocations()
            if stopped:
                result["stopped"] = stopped
                result["text"] += (f" Gesperrt und angehalten: {', '.join(stopped)}. Ihre Daten bleiben erhalten; "
                                   "einschalten geht erst wieder, wenn die Sperre aufgehoben ist.")
        return result

    def _apply_revocations(self) -> list[str]:
        approved = self._approved()
        stopped = []
        for ext in self.scan():
            reason = self._revocation(ext) if ext.id in approved else ""
            if reason and self.deactivate(ext.id)[0]:
                _audit("module.revoked", ext.id, f"{ext.version} {reason}"[:200])
                stopped.append(ext.name)
        return stopped

    def catalog_entries(self) -> list[dict]:
        """Pakete des geprüften Stands für den eingestellten Kanal (ohne gesperrte)."""
        return self.catalog().entries(self.channel()) if self.enabled else []

    def catalog_check(self, name: str, now: datetime | None = None) -> str | tuple[str, dict]:
        """Installation aus dem Katalog, Teil 1: Paket laden (fortsetzbar, sha256), dann wie aus dem Eingang prüfen.
        Teil 2 ist dasselbe install_package wie beim Eingang."""
        if not self.enabled:
            return "Erweiterungen sind abgeschaltet (extensions.enabled)."
        client = self.catalog()
        entry = next((e for e in client.entries(self.channel()) if e.get("name") == name), None)
        if entry is None:
            return "Dieses Paket steht nicht im geprüften Katalog (oder nicht in deinem Kanal)."
        try:
            path = client.fetch(entry, now)
        except catalog_client.CatalogError as exc:
            return exc.text
        return self._check_file(path, name, entry)

    def install_package(self, token: str, fingerprint: str) -> tuple[bool, str]:
        """Installation, Teil 2 (bestätigt): Staging, Smoke-Test, Registrierung. Die bisherige Version wird
        Vorversion (Rollback). Das Modul bleibt aus — die Freigabe der Rechte ist eine eigene Zustimmung."""
        if not self.enabled:
            return False, "Erweiterungen sind abgeschaltet (extensions.enabled)."
        expired = "Die Prüfung ist abgelaufen — bitte das Paket noch einmal prüfen."
        if not isinstance(token, str) or not _TOKEN_RE.match(token):
            return False, expired
        holder = EXTENSIONS_DIR / QUARANTINE_DIRNAME / token
        try:
            inner = list(holder.iterdir())
        except OSError:
            return False, expired
        if len(inner) != 1 or _is_link(inner[0]) or not inner[0].is_dir() or not valid_id(inner[0].name):
            _remove_tree(holder)
            return False, expired
        ext = _load_installed(inner[0])
        if not ext.valid or ext.fingerprint != fingerprint:
            _remove_tree(holder)
            return False, "Das Paket hat sich seit der Prüfung geändert — bitte noch einmal prüfen."
        if self._revocation(ext):
            _remove_tree(holder)
            return False, f"Paket abgelehnt: {self._revocation(ext)}."
        staging = EXTENSIONS_DIR / STAGING_DIRNAME / token
        staged = staging / ext.id
        try:
            staging.mkdir(parents=True)
            os.replace(inner[0], staged)
        except OSError as exc:
            logger.warning("Modul %s: Staging fehlgeschlagen: %s", ext.id, exc)
            _remove_tree(holder)
            _remove_tree(staging)
            return False, "Konnte das Paket nicht bereitstellen."
        _remove_tree(holder)
        # Smoke-Test: am neuen Ort gleicher Stand, und der Resolver kann das Modul neben den anderen einordnen
        check = _load_installed(staged)
        others = [e for e in self.scan() if e.id != ext.id]
        status = self.plan(others + [check])["modules"].get(check.id, {}).get("status")
        if not check.valid or check.fingerprint != fingerprint or status in (None, "invalid"):
            _remove_tree(staging)
            return False, "Smoke-Test fehlgeschlagen — nichts wurde installiert."
        target = EXTENSIONS_DIR / ext.id
        # _is_link meldet einen fehlenden Pfad als Verknüpfung (fail closed) — darum erst nach lexists fragen
        if os.path.lexists(target) and (_is_link(target) or not target.is_dir()):
            _remove_tree(staging)
            return False, "Am Zielort liegt keine normale Erweiterung — nichts wurde installiert."
        old = _load_installed(target) if target.exists() else None
        if old is not None and self._approved().get(old.id) == old.fingerprint:
            # freigegeben: die alte Version läuft weiter, die neue wartet auf die Zustimmung (Marketplace §11.1)
            self._discard_pending(ext.id)
            try:
                (EXTENSIONS_DIR / PENDING_DIRNAME).mkdir(parents=True, exist_ok=True)
                os.replace(staged, EXTENSIONS_DIR / PENDING_DIRNAME / ext.id)
            except OSError as exc:
                logger.warning("Modul %s: Update nicht bereitgestellt: %s", ext.id, exc)
                _remove_tree(staging)
                return False, "Konnte das Update nicht bereitstellen — der bisherige Stand bleibt."
            _remove_tree(staging)
            _audit("module.install", ext.id, f"{ext.version} {fingerprint[:12]} wartet")
            return True, (f"„{ext.name}“ {ext.version} liegt bereit. Version {old.version} läuft weiter, bis du "
                          "die neue Version aktivierst und ihre Rechte bestätigst.")
        previous = None
        try:
            if old is not None:
                previous = _stamped(EXTENSIONS_DIR / PREVIOUS_DIRNAME, ext.id)
                previous.mkdir()
                os.replace(target, previous / ext.id)
            os.replace(staged, target)
        except OSError as exc:
            logger.warning("Modul %s: Registrierung fehlgeschlagen: %s", ext.id, exc)
            if previous is not None and (previous / ext.id).is_dir() and not target.exists():
                try:
                    os.replace(previous / ext.id, target)
                    previous.rmdir()
                except OSError as exc2:
                    logger.error("Modul %s: alter Stand liegt in %s: %s", ext.id, previous, exc2)
            _remove_tree(staging)
            return False, "Konnte das Modul nicht registrieren — der bisherige Stand bleibt."
        _remove_tree(staging)
        self._prune_previous(ext.id)
        self._discard_pending(ext.id)            # ein älteres wartendes Update gilt nicht mehr
        _audit("module.install", ext.id, f"{ext.version} {fingerprint[:12]}")
        message = f"„{ext.name}“ {ext.version} ist installiert und aus. Zum Einschalten aktivieren und die Rechte bestätigen."
        if old is not None:
            message += f" Version {old.version} liegt als Vorversion bereit."
        self.sync_theme()                        # ein Update eines aktiven Themes wirkt sofort
        return True, message

    @staticmethod
    def _previous_versions(ext_id: str) -> list[Path]:
        """Vorversionen `.previous/<id>-<zeit>/<id>/`, neueste zuerst."""
        base = EXTENSIONS_DIR / PREVIOUS_DIRNAME
        try:
            children = list(base.iterdir()) if valid_id(ext_id) and not _is_link(base) else []
        except OSError:
            return []
        found = []
        for path in children:
            stamp = path.name[len(ext_id) + 1:] if path.name.startswith(ext_id + "-") else ""
            if _STAMP_RE.match(stamp) and not _is_link(path) and (path / ext_id).is_dir() \
                    and not _is_link(path / ext_id):
                found.append((stamp[:15], int(stamp[16:] or 1), path))
        return [path for *_, path in sorted(found, reverse=True)]

    def _previous_version(self, ext_id: str) -> str:
        """Version der neuesten gültigen Vorversion oder "" — das Panel bietet dann den Rollback an."""
        versions = self._previous_versions(ext_id)
        prev = _load_installed(versions[0] / ext_id) if versions else None
        return prev.version if prev is not None and prev.valid else ""

    def _prune_previous(self, ext_id: str) -> None:
        for old in self._previous_versions(ext_id)[PREVIOUS_KEEP:]:
            try:
                shutil.move(str(old), str(_stamped(EXTENSIONS_DIR / TRASH_DIRNAME, f"{ext_id}-vorversion")))
            except OSError as exc:
                logger.warning("Alte Vorversion %s bleibt liegen: %s", old.name, exc)

    @staticmethod
    def _pending(ext_id: str) -> Extension | None:
        """Wartendes Update `.pending/<id>/` oder None — nur ein gültiges zählt."""
        base = EXTENSIONS_DIR / PENDING_DIRNAME
        folder = base / ext_id
        if not valid_id(ext_id) or not folder.is_dir() or _is_link(base) or _is_link(folder):
            return None
        ext = _load_installed(folder)
        return ext if ext.valid else None

    @staticmethod
    def _discard_pending(ext_id: str) -> None:
        folder = EXTENSIONS_DIR / PENDING_DIRNAME / ext_id
        if valid_id(ext_id) and os.path.lexists(folder):
            try:
                shutil.move(str(folder), str(_stamped(EXTENSIONS_DIR / TRASH_DIRNAME, f"{ext_id}-update")))
            except OSError as exc:
                logger.warning("Wartendes Update %s bleibt liegen: %s", ext_id, exc)

    def _apply_pending(self, ext_id: str) -> tuple[Path, Path] | None:
        """Wartendes Update übernehmen: live wird Vorversion, das Update wird live. (Vorversion, Ziel) oder None."""
        target, pending = EXTENSIONS_DIR / ext_id, EXTENSIONS_DIR / PENDING_DIRNAME / ext_id
        if not target.is_dir() or _is_link(target):
            return None
        previous = _stamped(EXTENSIONS_DIR / PREVIOUS_DIRNAME, ext_id)
        try:
            previous.mkdir()
            os.replace(target, previous / ext_id)
        except OSError as exc:
            logger.warning("Update %s: alte Version bleibt: %s", ext_id, exc)
            return None
        try:
            os.replace(pending, target)
        except OSError as exc:
            logger.warning("Update %s: nicht übernommen: %s", ext_id, exc)
            self._undo_pending(ext_id, previous)
            return None
        return previous, target

    @staticmethod
    def _undo_pending(ext_id: str, previous: Path) -> None:
        """Gegenstück zu _apply_pending: Update zurück nach .pending, die alte Version zurück an den Platz."""
        target, pending = EXTENSIONS_DIR / ext_id, EXTENSIONS_DIR / PENDING_DIRNAME / ext_id
        try:
            if target.is_dir() and not os.path.lexists(pending):
                os.replace(target, pending)
            os.replace(previous / ext_id, target)
            previous.rmdir()
        except OSError as exc:
            logger.error("Update %s: alter Stand liegt in %s: %s", ext_id, previous, exc)

    def rollback_offer(self, ext_id: str) -> str | tuple[str, dict]:
        """Rollback auf die neueste Vorversion: (Text, {"previous", "fingerprint"}) oder ein Fehlertext."""
        if not self.enabled:
            return "Erweiterungen sind abgeschaltet (extensions.enabled)."
        current = next((e for e in self.scan() if e.id == ext_id), None) if valid_id(ext_id) else None
        if current is None:
            return "Diese Erweiterung gibt es nicht."
        versions = self._previous_versions(ext_id)
        if not versions:
            return f"„{current.name}“ hat keine Vorversion."
        prev = _load_installed(versions[0] / ext_id)
        if not prev.valid:
            return f"Die Vorversion von „{current.name}“ ist ungültig: {'; '.join(prev.errors)}"
        revoked = self._revocation(prev)
        if revoked:
            return f"Die Vorversion von „{current.name}“ ist gesperrt: {revoked}."
        text = (f"„{current.name}“ auf Version {prev.version} zurücksetzen? Version {current.version} kommt in den "
                "Papierkorb.")
        text += (" Die Vorversion war freigegeben und ist dann wieder freigegeben."
                 if self._approved().get(ext_id) == prev.fingerprint or self._earlier_grant(versions[0], current, prev)
                 else " Sie bleibt aus, bis du sie aktivierst.")
        return text, {"previous": versions[0].name, "fingerprint": prev.fingerprint}

    def rollback(self, ext_id: str, previous_name: str, fingerprint: str) -> tuple[bool, str]:
        if not self.enabled:
            return False, "Erweiterungen sind abgeschaltet (extensions.enabled)."
        changed = "Die Vorversion hat sich geändert — bitte noch einmal auslösen."
        versions = self._previous_versions(ext_id)
        if not versions or versions[0].name != previous_name:
            return False, changed
        holder = versions[0]
        prev = _load_installed(holder / ext_id)
        if not prev.valid or prev.fingerprint != fingerprint:
            return False, changed
        revoked = self._revocation(prev)
        if revoked:
            return False, f"Die Vorversion ist gesperrt: {revoked}."
        target = EXTENSIONS_DIR / ext_id
        if _is_link(target) or not target.is_dir():
            return False, "Diese Erweiterung gibt es nicht."
        current = _load_installed(target)
        current_version = current.version
        earlier = self._earlier_grant(holder, current, prev)
        trash = _stamped(EXTENSIONS_DIR / TRASH_DIRNAME, ext_id)
        try:
            os.replace(target, trash)
        except OSError as exc:
            logger.warning("Rollback %s: aktuelle Version bleibt: %s", ext_id, exc)
            return False, "Konnte die aktuelle Version nicht in den Papierkorb verschieben."
        try:
            os.replace(holder / ext_id, target)
        except OSError as exc:
            logger.warning("Rollback %s: Vorversion nicht zurückgeholt: %s", ext_id, exc)
            try:
                os.replace(trash, target)
            except OSError as exc2:
                logger.error("Rollback %s: aktuelle Version liegt in %s: %s", ext_id, trash, exc2)
            return False, "Konnte die Vorversion nicht zurückholen — der bisherige Stand bleibt."
        try:
            (holder / APPROVAL_MARK).unlink(missing_ok=True)
            holder.rmdir()
        except OSError:
            pass
        note = ""
        if earlier and not self._save_active({**self._approved(), ext_id: prev.fingerprint}, None,
                                             {ext_id: earlier}):
            note = " Die alte Freigabe konnte nicht zurückgeholt werden (settings.json) — bitte neu aktivieren."
        _audit("module.rollback", ext_id, f"{current_version} -> {prev.version}")
        self.sync_theme()
        return True, (f"„{prev.name}“ ist zurück auf Version {prev.version}. Version {current_version} liegt im "
                      f"Papierkorb ({TRASH_DIRNAME}/{trash.name}).{note}")

    def _earlier_grant(self, holder: Path, current: Extension, prev: Extension) -> dict | None:
        """Freigabe, die ein Rollback zurückholt: nur wenn die Vorversion beim Update freigegeben war und das Modul
        es jetzt ist. Die Rechte kommen aus dem Manifest der Vorversion, nie aus der Markierung."""
        if self._approved().get(current.id) != current.fingerprint:
            return None
        try:
            mark = json.loads((holder / APPROVAL_MARK).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(mark, dict) or mark.get("fingerprint") != prev.fingerprint:
            return None
        return {"version": prev.version, "permissions": _grant_permissions(prev),
                "granted_at": str(mark.get("granted_at") or "")}

    def module_permissions(self, ext_id: str) -> list[dict] | None:
        """Rechte eines wirksamen Moduls für den Tool Broker (Schritt 7): nur wenn genau dieser Stand freigegeben ist
        (gebündelt zählt als freigegeben), sonst None. Bei jedem Aufruf neu von der Platte gelesen."""
        approved = self._approved()
        for ext in self.active():
            if ext.id == ext_id and (ext.source == "bundled" or approved.get(ext.id) == ext.fingerprint):
                return self._permission_items(ext)
        return None

    def runnable(self, ext_id: str) -> Extension | str:
        """Schritt 9b: das Code-Modul, das der Extension Host starten darf — wirksam, aus dem Katalog und genau dieser
        Stand freigegeben. Sonst der Grund für den Nutzer."""
        if self.channel() != "internal":
            # shortcut: Low liest ungeschützte Dateien (Schlüssel, Token, Vault) und das Netz ist offen. Erst wenn
            # Restricted Token und No-Read-Up im Setup belegt sind (Schritt 9c/12), auch andere Kanäle (ADR 0007).
            return "Code-Module laufen bis zum Nachweis der Isolation nur im Kanal Internal (ADR 0007)."
        found = next((e for e in self.active() if e.id == ext_id), None) if valid_id(ext_id) else None
        if found is None:
            return "Dieses Modul ist nicht eingeschaltet."
        if found.manifest.get("kind") != "functional":
            return "Das ist kein Code-Modul."
        if found.source != "catalog" or self._approved().get(found.id) != found.fingerprint:
            return "Dieser Stand des Moduls ist nicht freigegeben."
        return found

    # --------------------------------------------------------------- Anzeige
    @staticmethod
    def _permission_items(ext: Extension) -> list[dict]:
        perms = ext.manifest.get("permissions")
        perms = perms if isinstance(perms, list) else []
        if ext.manifest_version == 1:
            return [{"name": p, "text": PERMISSIONS.get(p, "unbekannt")} for p in perms if isinstance(p, str)]
        return [{"name": p["id"], "text": PERMISSIONS.get(p["id"], "unbekannt"), "scope": str(p.get("scope") or ""),
                 "purpose": str(p.get("purpose") or "")}
                for p in perms if isinstance(p, dict) and isinstance(p.get("id"), str)]

    def info(self) -> dict:
        """Alles, was das HUD-Panel zeigt — vor dem Aktivieren Manifest, Herkunft, Rechte, Datenzugriffe (Regel ④),
        dazu der Plan des Resolvers: Status, Grund, belegte Plätze, beteiligte Module."""
        extensions = self.scan() if self.enabled else []
        plan = self.plan(extensions) if self.enabled else NO_PLAN
        live = self._live_ids(plan)
        state = ([e for e in extensions if e.id in live], plan)
        names = {e.id: e.name for e in extensions}
        items = []
        for ext in extensions:
            m = ext.manifest
            entry = plan["modules"].get(ext.id, {})
            pending = self._pending(ext.id) if ext.source != "bundled" else None
            origin = (ORIGINS.get(m.get("origin"), str(m.get("origin") or "?")) if ext.manifest_version == 1
                      else SOURCES.get(ext.source, ext.source))
            items.append({
                "id": ext.id, "name": ext.name, "version": str(m.get("version") or ""),
                "kind": str(m.get("kind") or ("declarative" if ext.manifest_version == 2 else "v1")),
                "type": ext.type, "type_label": TYPE_LABELS.get(ext.type, ext.type or "?"),
                "origin": origin, "source": ext.source, "publisher": ext.publisher,
                "license": str(m.get("license") or ""),
                "manifest_version": ext.manifest_version,
                "bundled": ext.source == "bundled", "unsigned": ext.trust == "unsigned",
                "runnable": bool(config.get(self.settings, "extensions.code_modules", False) is True
                                 and not isinstance(self.runnable(ext.id), str)),
                "description": str(m.get("description") or ""),
                "permissions": self._permission_items(ext),
                "data_access": [], "network": [],
                "depends": [d for d, _ in ext.requires],
                "status": entry.get("status", "invalid"), "reason": entry.get("reason", ""),
                "collisions": [points.slot_label(k) for k in entry.get("collisions", [])],
                "others": [names.get(o, o) for o in entry.get("others", [])],
                "errors": list(ext.errors),
                # wer ruhen müsste, wenn der Nutzer dieses Modul wählt — das Panel zeigt es vor der Zustimmung
                "displaces": (self.displaced_by(ext, extensions)
                              if ext.valid and entry.get("status") != "active" else []),
                "fingerprint": ext.fingerprint, "content": content_preview(ext),
                "previous": self._previous_version(ext.id),
                # wartendes Update (Marketplace §11.1): die alte Version läuft, bis der Nutzer es übernimmt
                "update": None if pending is None else {
                    "version": pending.version, "fingerprint": pending.fingerprint,
                    "permissions": self._permission_items(pending),
                    "displaces": self.displaced_by(pending, extensions)},
                "data": data_usage(ext.id),   # Vorschau für „Löschen mit Daten“
            })
        return {"type": "extensions_info", "enabled": self.enabled, "items": items,
                "packages": self.packages() if self.enabled else [],
                "theme_vars": self.theme_vars(state) if self.enabled else {},
                "layout": self.layout(state) if self.enabled else {}, "folder": str(EXTENSIONS_DIR)}

    def catalog_info(self, refresh_result: dict | None = None) -> dict:
        """Marketplace Schritt 10: Katalogstand für das UI — Status (off/none/empty/offline/blocked/ok),
        geprüfte Einträge für den aktiven Kanal und Abgleich mit bereits installierten Modulen."""
        channel = self.channel()
        code_modules = bool(config.get(self.settings, "extensions.code_modules", False) is True)
        if not self.enabled:
            return {"enabled": False, "channel": channel, "code_modules_enabled": code_modules,
                    "sources_configured": False, "status": "off",
                    "message": "Erweiterungen sind abgeschaltet (Settings → Erweiterungen).",
                    "verified_at": None, "notices": [], "entries": []}
        client = self.catalog()
        sources_configured = len(client.sources) > 0
        state = client.state()
        blocked = state.get("blocked") if isinstance(state.get("blocked"), dict) else None
        verified_at = state.get("verified_at")
        if isinstance(refresh_result, dict) and refresh_result.get("status"):
            status = str(refresh_result["status"])
            message = str(refresh_result.get("text") or "")
        elif not sources_configured:
            status = "none"
            message = "Kein Katalog eingerichtet (marketplace.sources)."
        elif blocked:
            status = "blocked"
            message = str(blocked.get("text") or "Katalog gesperrt.")
        elif verified_at:
            status = "ok"
            message = ""
        else:
            status = "empty"
            message = "Katalog noch nicht abgerufen — auf „Aktualisieren“ klicken."

        installed_map = {e["id"]: e for e in self.info()["items"]}
        entries = []
        for raw in (self.catalog_entries() if sources_configured else []):
            eid = str(raw.get("id") or "")
            ver = str(raw.get("version") or "")
            inst = installed_map.get(eid)
            inst_ver = inst["version"] if inst else None
            update_avail = bool(inst_ver and ver and module_resolver.parse_version(ver) > module_resolver.parse_version(inst_ver))
            same_ver = bool(inst_ver and ver and inst_ver == ver)
            entries.append({
                "id": eid,
                "name": str(raw.get("name") or eid),
                "version": ver,
                "publisher": str(raw.get("publisher") or ""),
                "channel": str(raw.get("channel") or channel),
                "length": int(raw.get("length") or 0),
                "sha256": str(raw.get("sha256") or ""),
                "kind": str(raw.get("kind") or ""),
                "description": str(raw.get("description") or ""),
                "license": str(raw.get("license") or ""),
                "installed_version": inst_ver,
                "installed_status": inst["status"] if inst else None,
                "update_available": update_avail,
                "can_install": status not in ("blocked", "offline", "off", "none") and not same_ver,
            })
        return {
            "enabled": True,
            "channel": channel,
            "code_modules_enabled": code_modules,
            "sources_configured": sources_configured,
            "status": status,
            "message": message,
            "verified_at": verified_at,
            "notices": list(state.get("notices") or []),
            "entries": entries,
        }

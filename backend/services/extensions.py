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
steht in `extensions.slots`. Nur deklarative Module — Code-Module kommen erst mit dem Extension Host (Schritt 7).
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import os
import re
import shutil
import stat
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backend.services import config, module_resolver, prompt_guard
from backend.services import extension_points as points

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS_DIR = PROJECT_ROOT / "extensions"
TRASH_DIRNAME = ".trash"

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
    except (UnicodeDecodeError, json.JSONDecodeError):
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
    except (UnicodeDecodeError, json.JSONDecodeError):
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
    except (UnicodeDecodeError, json.JSONDecodeError):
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
    except (UnicodeDecodeError, json.JSONDecodeError):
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


def _load_v2(ext: Extension, folder: Path, manifest: dict) -> Extension:
    """Manifest v2 (ADR 0005 §3). Nur deklarative Module; jede Datei steht mit Prüfsumme im Manifest."""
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
    elif publisher == "trinity" and ext.source != "bundled":
        # ADR 0005 §2: ein trinity-Paket außerhalb von modules/ gilt erst mit geprüfter Signatur (ADR 0008)
        errors.append("Publisher „trinity“ ist nur für mitgelieferte, signierte Module erlaubt")
    if "source" in manifest and manifest["source"] != ext.source:
        errors.append(f"„source“ ({manifest['source']}) passt nicht zum Ort des Moduls ({ext.source})")
    if not isinstance(manifest["version"], str) or not SEMVER_RE.match(manifest["version"]):
        errors.append("„version“ muss SemVer sein (z. B. 1.0.0)")
    for key in ("name", "description"):
        _text_field(manifest, key, errors, True)
    for key in V2_TEXT_FIELDS:
        _text_field(manifest, key, errors, ext.source == "catalog" and key in CATALOG_REQUIRED)
    if manifest["kind"] == "functional":
        errors.append("Code-Module (kind functional) laufen erst im Extension Host (Schritt 7)")
    elif manifest["kind"] != "declarative":
        errors.append("„kind“ muss declarative oder functional sein")
    if "entry" in manifest:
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
    if activation not in ACTIVATIONS:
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
        lines = ["Profil: " + ", ".join(f"{key} {data[key]}" for key in points.PROFILE_OPTIONS)]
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


PROFILE_TAIL = ("Diese Stilvorgaben gelten nur, soweit sie identity.md, den Fakten und den Sicherheitsregeln nicht "
                "widersprechen.")
NO_PLAN = {"modules": {}, "holders": {}}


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

    def scan(self) -> list[Extension]:
        try:
            folders = sorted(p for p in EXTENSIONS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            return []
        return [load_extension(folder) for folder in folders]

    def plan(self, extensions=None, approved=None, slots=None) -> dict:
        return module_resolver.resolve(self.scan() if extensions is None else extensions,
                                       self._approved() if approved is None else approved,
                                       self._slots() if slots is None else slots)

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
        held = self._held(state or self._state(), "ui.theme.global")
        if held is None:
            return {}
        ext, c = held
        return dict(c.data) if ext.manifest_version == 1 else points.theme_vars(c.data)

    def layout(self, state=None) -> dict:
        held = self._held(state or self._state(), "ui.layout.template")
        return dict(held[1].data) if held else {}

    def profile_block(self) -> str:
        """Hauptprofil (exklusiv) zuerst, dann Stil-Ergänzungen in ID-Reihenfolge; der Schlusssatz nur einmal."""
        state = self._state()
        live, plan = state
        holders = plan["holders"]
        parts = []

        def part(ext: Extension, text: str) -> None:
            who = "mitgeliefert" if ext.source == "bundled" else "vom Nutzer aktiviert"
            parts.append(f"[PROFIL — Erweiterung „{prompt_label(ext)}“, {who}]\n{text}")

        main = self._held(state, "personality.expression.profile")
        if main and main[1].data.get("style_lines"):
            part(main[0], "\n".join(main[1].data["style_lines"]))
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
    def _save_active(self, approved: dict[str, str], slots: dict | None = None) -> bool:
        """Freigaben und Platzwahl in EINEM Schreibvorgang; None im Platz löscht die Wahl."""
        entries = [{"id": k, "fingerprint": v} for k, v in sorted(approved.items())]
        patch = {"active": entries, **({"slots": slots} if slots else {})}
        if not config.update_settings({"extensions": patch}):
            return False
        ext_settings = self.settings.setdefault("extensions", {})
        ext_settings["active"] = entries
        if slots:
            if not isinstance(ext_settings.get("slots"), dict):
                ext_settings["slots"] = {}
            ext_settings["slots"].update(slots)
        return True

    def displaced_by(self, ext: Extension, extensions=None) -> list[str]:
        """Vorschau: Namen der wirksamen Module, die ruhen würden, wenn `ext` (auch noch nicht installiert) mit
        „Stattdessen verwenden“ aktiviert wird."""
        extensions = [e for e in (self.scan() if extensions is None else extensions) if e.id != ext.id] + [ext]
        approved, slots = self._approved(), self._slots()
        before = self._live_ids(self.plan(extensions, approved, slots))
        approved[ext.id] = ext.fingerprint
        chosen = {key: ext.id for key in self.plan(extensions, approved, slots)["modules"][ext.id]["collisions"]}
        after = self._live_ids(self.plan(extensions, approved, {**slots, **chosen}))
        names = {e.id: e.name for e in extensions}
        return sorted(names[mid] for mid in before - after - {ext.id})

    def _dependents(self, extensions, approved: dict, ext_id: str) -> list[str]:
        return [e.name for e in extensions if e.id in approved and any(d == ext_id for d, _ in e.requires)]

    def activate(self, ext_id: str, fingerprint: str, choose: bool = False) -> tuple[bool, str]:
        """`choose=True` heißt: der Nutzer hat „Stattdessen verwenden“ gewählt — das Modul übernimmt die belegten
        Plätze, die bisherigen Halter ruhen (bleiben freigegeben). Ohne Wahl wird nichts verdrängt."""
        if not self.enabled:
            return False, "Erweiterungen sind abgeschaltet (extensions.enabled)."
        extensions = self.scan()
        names = {e.id: e.name for e in extensions}
        ext = next((e for e in extensions if e.id == ext_id), None)
        if ext is None:
            return False, "Diese Erweiterung gibt es nicht."
        if not ext.valid:
            return False, f"„{ext.name}“ ist ungültig: {'; '.join(ext.errors)}"
        if fingerprint != ext.fingerprint:
            # Regel ④: freigegeben wird genau der Stand, den der Nutzer gesehen hat
            return False, f"„{ext.name}“ hat sich seit der Anzeige geändert — bitte die Details neu ansehen."
        approved, slots = self._approved(), self._slots()
        before = self._live_ids(self.plan(extensions, approved, slots))
        approved[ext.id] = ext.fingerprint
        plan = self.plan(extensions, approved, slots)
        entry = plan["modules"][ext.id]
        if entry["status"] == "missing_dependency":
            dep = entry.get("dependency", "")
            rng = next((r for d, r in ext.requires if d == dep), "*")
            return False, (f"„{ext.name}“ braucht zuerst die aktive Erweiterung „{dep}“"
                           + ("" if rng == "*" else f" in Version {rng}") + ".")
        chosen = {}
        if entry["collisions"]:
            if not choose:
                return False, f"„{ext.name}“: {entry['reason']}. Mit „Stattdessen verwenden“ übernimmt sie den Platz."
            chosen = {key: ext.id for key in entry["collisions"]}
            plan = self.plan(extensions, approved, {**slots, **chosen})
            entry = plan["modules"][ext.id]
        if entry["status"] != "active":
            return False, f"„{ext.name}“ kann nicht wirken: {entry['reason'] or entry['status']}."
        paused = sorted(names.get(mid, mid) for mid in before - self._live_ids(plan) - {ext.id})
        if paused and not choose:
            return False, (f"„{ext.name}“ würde {', '.join(paused)} pausieren. Mit „Stattdessen verwenden“ "
                           "bestätigen.")
        if not self._save_active(approved, chosen or None):
            return False, "Konnte die Freigabe nicht speichern (settings.json)."
        message = f"„{ext.name}“ ist aktiv."
        if paused:
            message += f" Es ruhen: {', '.join(paused)} — sie bleiben freigegeben und lassen sich zurückholen."
        return True, message

    def deactivate(self, ext_id: str) -> tuple[bool, str]:
        approved = self._approved()
        if ext_id not in approved:
            return True, "Die Erweiterung war schon aus."
        extensions = self.scan()
        slots = self._slots()
        before = self._live_ids(self.plan(extensions, approved, slots))
        dependents = self._dependents(extensions, approved, ext_id)
        approved.pop(ext_id)
        cleared = {k: None for k, v in slots.items() if v == ext_id}
        if not self._save_active(approved, cleared or None):
            return False, "Konnte die Änderung nicht speichern (settings.json)."
        note = f" Ohne sie ruhen auch: {', '.join(dependents)}." if dependents else ""
        back = sorted(e.name for e in extensions
                      if e.id in self._live_ids(self.plan(extensions)) - before - {ext_id})
        if back:
            note += f" Wieder aktiv: {', '.join(back)}."
        return True, "Erweiterung ausgeschaltet." + note

    def delete(self, ext_id: str) -> tuple[bool, str]:
        if not valid_id(ext_id):
            return False, "Diese Erweiterung gibt es nicht."
        folder = EXTENSIONS_DIR / ext_id
        if not folder.is_dir() or _is_link(folder):
            return False, "Diese Erweiterung gibt es nicht."
        approved = self._approved()
        dependents = self._dependents(self.scan(), approved, ext_id)
        if dependents:
            return False, f"Wird noch gebraucht von: {', '.join(dependents)}. Diese zuerst ausschalten."
        cleared = {k: None for k, v in self._slots().items() if v == ext_id}
        if ext_id in approved or cleared:
            approved.pop(ext_id, None)
            if not self._save_active(approved, cleared or None):
                return False, "Konnte die Änderung nicht speichern (settings.json)."
        trash = EXTENSIONS_DIR / TRASH_DIRNAME / f"{ext_id}-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        try:
            trash.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(folder), str(trash))
        except OSError as exc:
            logger.warning("Erweiterung %s konnte nicht in den Papierkorb: %s", ext_id, exc)
            return False, "Konnte die Erweiterung nicht in den Papierkorb verschieben."
        return True, f"In den Papierkorb verschoben ({TRASH_DIRNAME}/{trash.name})."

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
            origin = (ORIGINS.get(m.get("origin"), str(m.get("origin") or "?")) if ext.manifest_version == 1
                      else SOURCES.get(ext.source, ext.source))
            items.append({
                "id": ext.id, "name": ext.name, "version": str(m.get("version") or ""),
                "type": ext.type, "type_label": TYPE_LABELS.get(ext.type, ext.type or "?"),
                "origin": origin, "source": ext.source, "publisher": ext.publisher,
                "manifest_version": ext.manifest_version,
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
            })
        return {"type": "extensions_info", "enabled": self.enabled, "items": items,
                "theme_vars": self.theme_vars(state) if self.enabled else {},
                "layout": self.layout(state) if self.enabled else {}, "folder": str(EXTENSIONS_DIR)}

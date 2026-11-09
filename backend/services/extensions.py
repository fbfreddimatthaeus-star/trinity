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
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from backend.services import config, prompt_guard

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS_DIR = PROJECT_ROOT / "extensions"
TRASH_DIRNAME = ".trash"

CONTENT_FILES = {"theme": "theme.json", "behavior": "profile.md", "skill": "skill.json", "layout": "layout.json"}
TYPE_LABELS = {"theme": "Aussehen", "behavior": "Verhalten", "skill": "Skill", "layout": "Layout"}
EXCLUSIVE_TYPES = frozenset({"theme", "behavior", "layout"})   # je nur eine aktiv — Aktivieren schaltet die andere ab
PERMISSIONS = {
    "ui.theme": "ändert die Farben der Oberfläche",
    "ui.layout": "ordnet die Oberfläche an festen Stellen an (Spalten, Abschnitte, Dichte, Schrift)",
    "prompt.profile": "fügt lokalen Antworten eine Stilvorgabe hinzu",
    "intent.keywords": "reagiert auf bestimmte Stichwörter im Chat",
    "model.local": "lässt das lokale Modell mit einer Vorlage antworten (nichts verlässt den PC)",
    # 2026-11-07 (Nutzer-Freigabe: nur lesende Dienste) — der Skill ruft Trinitys vorhandenen Befehl auf
    "service.research": "nutzt Trinitys Web-Recherche (nur die Suchfrage geht hinaus, durch die Datenschleuse)",
    "service.weather": "nutzt Trinitys Wetterdienst (nur der Ort geht hinaus)",
}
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


@dataclass
class Extension:
    id: str
    path: Path
    manifest: dict = field(default_factory=dict)
    content: object = None            # theme: dict der Variablen, behavior: str, skill: dict
    errors: list[str] = field(default_factory=list)
    fingerprint: str = ""

    @property
    def type(self) -> str:
        return str(self.manifest.get("type", ""))

    @property
    def name(self) -> str:
        return str(self.manifest.get("name") or self.id)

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


def _needed_permissions(ext_type: str, content) -> set[str]:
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


def load_extension(folder: Path) -> Extension:
    """Liest und prüft eine Erweiterung. Fehler landen in `errors` — nie eine Exception (Regel 4)."""
    ext = Extension(id=folder.name, path=folder)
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

    needed = _needed_permissions(ext_type, ext.content)
    unknown = sorted(set(permissions) - set(PERMISSIONS))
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
    return ext


def content_preview(ext: Extension) -> list[str]:
    """Der wirksame Inhalt in Klartext — der Nutzer sieht vor dem Aktivieren, WAS die Erweiterung tut, nicht nur
    ihre Rechte (Security-Review 2026-11-07: ein Profil wirkt im Systemprompt)."""
    content = ext.content
    if not ext.valid or content is None:
        return []
    if ext.type == "theme":
        return [f"{name}: {value}" for name, value in content.items()]
    if ext.type == "behavior":
        return [f"Profiltext: {content}"]
    if ext.type == "layout":
        return [f"{key}: {', '.join(value) if isinstance(value, list) else value}" for key, value in content.items()]
    lines = [f"Stichwörter: {', '.join(content['keywords'])}"]
    if "answer" in content:
        lines.append(f"Feste Antwort: {content['answer']}")
    elif "action" in content:
        lines.append(f"Dienst: {SKILL_ACTIONS[content['action']][2]} — Anfrage: {content['query']}")
    else:
        lines.append(f"Vorlage fürs lokale Modell: {content['prompt']}")
    return lines


class ExtensionManager:
    """Liest `EXTENSIONS_DIR` bei jedem Aufruf neu; Freigaben stehen in settings.json (`extensions.active`)."""

    def __init__(self, settings: dict):
        self.settings = settings
        self.enabled = bool(config.get(settings, "extensions.enabled", True))   # Settings-Panel schaltet live um

    # ------------------------------------------------------------- Zustand
    def _approved(self) -> dict[str, str]:
        entries = config.get(self.settings, "extensions.active", []) or []
        return {e["id"]: e["fingerprint"] for e in entries
                if isinstance(e, dict) and isinstance(e.get("id"), str) and isinstance(e.get("fingerprint"), str)}

    def scan(self) -> list[Extension]:
        try:
            folders = sorted(p for p in EXTENSIONS_DIR.iterdir() if p.is_dir() and not p.name.startswith("."))
        except OSError:
            return []
        return [load_extension(folder) for folder in folders]

    def _status(self, ext: Extension, approved: dict[str, str], by_id: dict[str, Extension]) -> str:
        if not ext.valid:
            return "invalid"
        if ext.id not in approved:
            return "off"
        if approved[ext.id] != ext.fingerprint:
            return "changed"
        for dep in ext.manifest.get("depends") or []:
            other = by_id.get(dep)
            if other is None or not other.valid or approved.get(dep) != other.fingerprint:
                return "missing_dependency"
        return "active"

    def active(self) -> list[Extension]:
        if not self.enabled:
            return []
        extensions = self.scan()
        approved, by_id = self._approved(), {e.id: e for e in extensions}
        return [e for e in extensions if self._status(e, approved, by_id) == "active"]

    # --------------------------------------------------------------- Hooks
    def theme_vars(self) -> dict[str, str]:
        theme = next((e for e in self.active() if e.type == "theme"), None)
        return dict(theme.content) if theme else {}

    def layout(self) -> dict:
        found = next((e for e in self.active() if e.type == "layout"), None)
        return dict(found.content) if found else {}

    def profile_block(self) -> str:
        profile = next((e for e in self.active() if e.type == "behavior"), None)
        if profile is None:
            return ""
        return (f"[PROFIL — Erweiterung „{profile.name}“, vom Nutzer aktiviert]\n{profile.content}\n"
                "Diese Stilvorgaben gelten nur, soweit sie identity.md, den Fakten und den Sicherheitsregeln nicht "
                "widersprechen.")

    def match_skill(self, text: str, keyword_hit) -> Extension | None:
        """Erste aktive Skill-Erweiterung, deren Stichwort trifft (`keyword_hit` aus dem Orchestrator: UND-Gruppen
        „a+b“, ue/ü gleich)."""
        lowered = str(text or "").lower()
        for ext in self.active():
            if ext.type == "skill" and any(keyword_hit(k, lowered) for k in ext.content["keywords"]):
                return ext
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
    def _save_active(self, approved: dict[str, str]) -> bool:
        entries = [{"id": k, "fingerprint": v} for k, v in sorted(approved.items())]
        if not config.update_settings({"extensions": {"active": entries}}):
            return False
        self.settings.setdefault("extensions", {})["active"] = entries
        return True

    def activate(self, ext_id: str, fingerprint: str) -> tuple[bool, str]:
        if not self.enabled:
            return False, "Erweiterungen sind abgeschaltet (extensions.enabled)."
        extensions = self.scan()
        by_id = {e.id: e for e in extensions}
        ext = by_id.get(ext_id)
        if ext is None:
            return False, "Diese Erweiterung gibt es nicht."
        if not ext.valid:
            return False, f"„{ext.name}“ ist ungültig: {'; '.join(ext.errors)}"
        if fingerprint != ext.fingerprint:
            # Regel ④: freigegeben wird genau der Stand, den der Nutzer gesehen hat
            return False, f"„{ext.name}“ hat sich seit der Anzeige geändert — bitte die Details neu ansehen."
        approved = self._approved()
        for dep in ext.manifest.get("depends") or []:
            other = by_id.get(dep)
            if other is None or approved.get(dep) != other.fingerprint:
                return False, f"„{ext.name}“ braucht zuerst die aktive Erweiterung „{dep}“."
        switched = []
        if ext.type in EXCLUSIVE_TYPES:
            for other in extensions:
                if other.id != ext.id and other.type == ext.type and other.id in approved:
                    approved.pop(other.id)
                    switched.append(other.name)
        approved[ext.id] = ext.fingerprint
        if not self._save_active(approved):
            return False, "Konnte die Freigabe nicht speichern (settings.json)."
        message = f"„{ext.name}“ ist aktiv."
        if switched:
            message += f" Dafür ausgeschaltet: {', '.join(switched)} (nur eine {TYPE_LABELS[ext.type]}-Erweiterung)."
        return True, message

    def deactivate(self, ext_id: str) -> tuple[bool, str]:
        approved = self._approved()
        if ext_id not in approved:
            return True, "Die Erweiterung war schon aus."
        dependents = [e.name for e in self.scan() if e.id in approved and ext_id in (e.manifest.get("depends") or [])]
        approved.pop(ext_id)
        if not self._save_active(approved):
            return False, "Konnte die Änderung nicht speichern (settings.json)."
        note = f" Ohne sie ruhen auch: {', '.join(dependents)}." if dependents else ""
        return True, "Erweiterung ausgeschaltet." + note

    def delete(self, ext_id: str) -> tuple[bool, str]:
        if not isinstance(ext_id, str) or not ID_RE.match(ext_id):
            return False, "Diese Erweiterung gibt es nicht."
        folder = EXTENSIONS_DIR / ext_id
        if not folder.is_dir() or folder.is_symlink():
            return False, "Diese Erweiterung gibt es nicht."
        approved = self._approved()
        dependents = [e.name for e in self.scan() if e.id in approved and ext_id in (e.manifest.get("depends") or [])]
        if dependents:
            return False, f"Wird noch gebraucht von: {', '.join(dependents)}. Diese zuerst ausschalten."
        if ext_id in approved:
            approved.pop(ext_id)
            if not self._save_active(approved):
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
    def info(self) -> dict:
        """Alles, was das HUD-Panel zeigt — vor dem Aktivieren Manifest, Herkunft, Rechte, Datenzugriffe (Regel ④)."""
        extensions = self.scan() if self.enabled else []
        approved, by_id = self._approved(), {e.id: e for e in extensions}
        items = []
        for ext in extensions:
            m = ext.manifest
            items.append({
                "id": ext.id, "name": ext.name, "version": str(m.get("version") or ""),
                "type": ext.type, "type_label": TYPE_LABELS.get(ext.type, ext.type or "?"),
                "origin": ORIGINS.get(m.get("origin"), str(m.get("origin") or "?")),
                "description": str(m.get("description") or ""),
                "permissions": [{"name": p, "text": PERMISSIONS.get(p, "unbekannt")}
                                for p in m.get("permissions") or [] if isinstance(p, str)],
                "data_access": [], "network": [],
                "depends": [d for d in m.get("depends") or [] if isinstance(d, str)],
                "status": self._status(ext, approved, by_id), "errors": list(ext.errors),
                "fingerprint": ext.fingerprint, "content": content_preview(ext),
            })
        return {"type": "extensions_info", "enabled": self.enabled, "items": items,
                "theme_vars": self.theme_vars() if self.enabled else {},
                "layout": self.layout() if self.enabled else {}, "folder": str(EXTENSIONS_DIR)}

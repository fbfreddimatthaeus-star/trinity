"""Extension Points (ADR 0005 §4, Marketplace Schritt 4a) — die einzigen Stellen, an denen Module beitragen.

Ein Modul ändert nie Core-Dateien. Es liefert Beiträge `{id, point, mode, payload, replaces?}`; jeder Punkt hat eine
ID mit Version, genau einen Modus und ein Payload-Schema. Payloads sind nur Daten: kein CSS, kein HTML, keine URL,
kein Prompt-Text außerhalb der vorgesehenen Felder.

Modi:
    exclusive   ein Platz, ein Modul (z. B. das globale Theme). Wer den Platz hält, entscheidet der Nutzer
                (`extensions.slots`), nie die Reihenfolge.
    composable  mehrere Module, fester Merge-Vertrag (Stil-Overlays, scoped Tokens)
    additive    mehrere Module nebeneinander (Navigation, Skills, Fähigkeiten); einzelne Ressourcen wie ein Hotkey
                bleiben exklusiv

Jeder Validator gibt `(geprüfter Payload, nötige Berechtigungen, exklusive Schlüssel)` zurück oder None mit Fehlern.
Nötige Berechtigungen sind Paare `(id, scope)`; der Loader prüft sie gegen das Manifest (Least Privilege).
Exklusive Schlüssel wertet `module_resolver` aus: zwei Module mit demselben Schlüssel kollidieren.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable

from backend.services import prompt_guard

EXCLUSIVE, COMPOSABLE, ADDITIVE = "exclusive", "composable", "additive"

SEGMENT = r"[a-z0-9][a-z0-9-]{0,47}"
MODULE_ID_RE = re.compile(rf"^{SEGMENT}(?:\.{SEGMENT}){{1,2}}$")          # publisher.name oder publisher.gruppe.name
CONTRIB_ID_RE = re.compile(rf"^{SEGMENT}(?:\.{SEGMENT}){{1,4}}$")
MODULE_ID_MAX = 96
HEX6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MARKUP_RE = re.compile(r"<[A-Za-z/!?]|https?://|\bwww\.|javascript:", re.IGNORECASE)

# Token-Schema 2 = Form von PRESETS in electron/renderer/appearance.js
THEME_TOKENS = ("bg", "surface", "surface2", "elevated", "border", "line", "lineCard", "accent")
TEXT_TOKENS = ("text", "muted", "meta", "faint")
CORE_TEXT = {   # neutrale Textstufen des Core (appearance.js TEXT), gelten, wenn ein Theme keine eigenen hat
    "normal": {"text": "#ECE8E1", "muted": "#A49D93", "meta": "#8E887F", "faint": "#716D66"},
    "high": {"text": "#F6F3EE", "muted": "#C9C2B8", "meta": "#B3ACA2", "faint": "#948E86"},
}
MIN_CONTRAST = {"normal": 4.5, "high": 7.0}

NAV_AREAS = ("home", "assistant", "workspace", "knowledge", "agents", "marketplace", "system")   # v7.2 §7
VOICE_ENGINES = ("piper", "kokoro", "xtts", "pyttsx3")
VOICE_LANGUAGES = ("de", "en")
PROFILE_OPTIONS = {"address": ("du", "sie"), "tone": ("locker", "sachlich"), "length": ("kurz", "ausfuehrlich")}
PROFILE_NAME_RE = re.compile(r"^[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ' .-]{0,39}$")
# Feste Sätze eines Ausdrucksprofils (Zieldatei Anhang D.5, seit Marketplace 5b hier statt in setup_profile):
# keine Modellausgabe, kein Freitext des Nutzers.
PROFILE_TEXT = {
    ("address", "du"): "Sprich den Nutzer mit „du“ an.",
    ("address", "sie"): "Sprich den Nutzer mit „Sie“ an und bleib dabei, auch wenn er dich duzt.",
    ("tone", "locker"): "Ton: locker und freundlich, wie ein guter Bekannter.",
    ("tone", "sachlich"): "Ton: sachlich und ruhig, ohne Floskeln.",
    ("length", "kurz"): "Antworte kurz: meist ein bis drei Sätze, außer der Nutzer will mehr.",
    ("length", "ausfuehrlich"): "Antworte ausführlicher, in kurzen Absätzen, wenn es der Sache dient.",
    ("humor", True): "Ein trockener, kurzer Witz ist erlaubt, wenn er passt.",
    ("humor", False): "Keine Witze.",
}
STYLE_MAX_LINES = 6
STYLE_MAX_CHARS = 600
TRIGGER_KINDS = ("manual", "keyword", "schedule")
TEMPLATE_MAX_STEPS = 20
HOTKEY_RE = re.compile(r"^[A-Za-z0-9]+(?:\+[A-Za-z0-9]+){0,3}$")
WAKEWORD_RE = re.compile(r"^[a-zäöüß][a-zäöüß ]{1,39}$")
SCOPE_MAX = 260

# Berechtigungen nach ADR 0005 §7. Standard ist Deny; jede hat einen Zweck, den der Nutzer sieht.
PERMISSIONS = {
    "ui.theme": "ändert die Farben der Oberfläche",
    "ui.layout": "ordnet die Oberfläche an festen Stellen an (Spalten, Abschnitte, Dichte, Schrift)",
    "ui.navigation": "fügt der Navigation einen Eintrag hinzu",
    "ui.view": "zeigt eine eigene Ansicht mit festem Text",
    "prompt.profile": "fügt lokalen Antworten eine Stilvorgabe hinzu",
    "intent.keywords": "reagiert auf bestimmte Stichwörter im Chat",
    "model.local": "lässt das lokale Modell mit einer Vorlage antworten (nichts verlässt den PC)",
    "service.research": "nutzt Trinitys Web-Recherche (nur die Suchfrage geht hinaus, durch die Datenschleuse)",
    "service.weather": "nutzt Trinitys Wetterdienst (nur der Ort geht hinaus)",
    "fs.read": "liest Dateien in einem freigegebenen Ordner",
    "fs.write": "schreibt Dateien in einem freigegebenen Ordner",
    "memory.read": "liest einen Bereich des Gedächtnisses",
    "memory.write": "schreibt in einen Bereich des Gedächtnisses",
    "knowledge.read": "liest eine Wissensquelle",
    "net.fetch": "ruft Adressen aus seiner Host-Liste ab (durch die Datenschleuse)",
    "hardware.microphone": "nutzt das Mikrofon",
    "hardware.camera": "nutzt die Kamera",
    "notify.user": "zeigt dir Hinweise",
}
SCOPED_PERMISSIONS = frozenset({"fs.read", "fs.write", "memory.read", "memory.write", "knowledge.read"})
# Deklarativ, ohne Policy-Abfrage (ADR 0005 §7): ihre Freigabe ist Stufe A. Jedes andere Recht braucht Stufe B
# (ADR 0006 Punkt 3.3), auch ein unbekanntes.
DISPLAY_PERMISSIONS = frozenset({"ui.theme", "ui.layout", "ui.navigation", "ui.view", "prompt.profile",
                                 "intent.keywords"})
NEVER_PERMISSIONS = frozenset({"process.spawn", "provider.paid"})   # im ersten Marketplace immer abgelehnt


@dataclass(frozen=True)
class Point:
    id: str            # mit Version, z. B. "ui.theme.global@1"
    mode: str
    label: str
    validate: Callable


@dataclass(frozen=True)
class Contribution:
    id: str
    point: str
    data: object
    keys: tuple[str, ...] = ()
    replaces: str = ""

    @property
    def point_name(self) -> str:
        return self.point.split("@", 1)[0]


# ------------------------------------------------------------------ Hilfen
def _fields(data, where: str, required: tuple, optional: tuple, errors: list[str]) -> bool:
    if not isinstance(data, dict):
        errors.append(f"{where}: Payload muss ein Objekt sein")
        return False
    missing = [k for k in required if k not in data]
    extra = sorted(set(data) - set(required) - set(optional) - {"id"})
    if missing:
        errors.append(f"{where}: es fehlt {', '.join(missing)}")
    if extra:
        errors.append(f"{where}: unbekannte Felder {', '.join(extra)}")
    return not missing and not extra


def _text(value, where: str, label: str, errors: list[str], max_len: int, min_len: int = 1) -> str | None:
    if not isinstance(value, str) or _CONTROL_RE.search(value) or not min_len <= len(value.strip()) <= max_len:
        errors.append(f"{where}: „{label}“ muss Text mit {min_len} bis {max_len} Zeichen sein")
        return None
    if _MARKUP_RE.search(value):
        errors.append(f"{where}: „{label}“ darf kein HTML und keine Adresse enthalten")
        return None
    return value.strip()


def _hex(value, where: str, label: str, errors: list[str]) -> str | None:
    if not isinstance(value, str) or not HEX6_RE.match(value):
        errors.append(f"{where}: {label} muss eine Farbe wie #1a2b3c sein")
        return None
    return value.upper()


def _scope(value, where: str, errors: list[str]) -> str | None:
    if (not isinstance(value, str) or not value.strip() or len(value) > SCOPE_MAX or _CONTROL_RE.search(value)
            or ".." in re.split(r"[\\/]", value)):
        errors.append(f"{where}: „scope“ muss ein Pfad ohne „..“ sein (höchstens {SCOPE_MAX} Zeichen)")
        return None
    return value.strip()


def _luminance(color: str) -> float:
    def channel(v: int) -> float:
        c = v / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    """WCAG-Kontrastverhältnis zweier #rrggbb-Farben."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def style_lines(data, where: str, errors: list[str]) -> list[str] | None:
    if (not isinstance(data, list) or not 1 <= len(data) <= STYLE_MAX_LINES
            or not all(isinstance(line, str) and line.strip() for line in data)):
        errors.append(f"{where}: „style_lines“ braucht 1 bis {STYLE_MAX_LINES} Zeilen Text")
        return None
    lines = [_CONTROL_RE.sub("", line).strip() for line in data]
    if sum(len(line) for line in lines) > STYLE_MAX_CHARS:
        errors.append(f"{where}: „style_lines“ hat zusammen mehr als {STYLE_MAX_CHARS} Zeichen")
        return None
    if prompt_guard.asks_for_system_prompt("\n".join(lines)):
        errors.append(f"{where}: „style_lines“ versucht, Regeln aufzuheben oder den Systemprompt herauszugeben")
        return None
    return lines


# --------------------------------------------------------------- Validatoren
def _theme_global(data, where, errors):
    if not _fields(data, where, ("label",) + THEME_TOKENS, ("text",), errors):
        return None
    clean = {"label": _text(data["label"], where, "label", errors, 40)}
    for token in THEME_TOKENS:
        clean[token] = _hex(data[token], where, token, errors)
    text = data.get("text", CORE_TEXT)
    if not isinstance(text, dict) or set(text) != set(CORE_TEXT):
        errors.append(f"{where}: „text“ braucht genau normal und high")
        return None
    clean["text"] = {}
    for level in CORE_TEXT:
        stage = text[level]
        if not isinstance(stage, dict) or set(stage) != set(TEXT_TOKENS):
            errors.append(f"{where}: text.{level} braucht genau {', '.join(TEXT_TOKENS)}")
            return None
        clean["text"][level] = {k: _hex(stage[k], where, f"text.{level}.{k}", errors) for k in TEXT_TOKENS}
    if any(v is None for k, v in clean.items() if k != "text") or any(
            v is None for stage in clean["text"].values() for v in stage.values()):
        return None
    for level, minimum in MIN_CONTRAST.items():
        ratio = contrast(clean["text"][level]["text"], clean["bg"])
        if ratio < minimum:
            errors.append(f"{where}: Text auf Grund hat bei {level} nur {ratio:.1f}:1 Kontrast (nötig {minimum}:1)")
            return None
    return clean, {("ui.theme", None)}, ("ui.theme.global",)


def _theme_tokens(data, where, errors):
    if not _fields(data, where, ("scope", "tokens"), (), errors):
        return None
    scope, tokens = data["scope"], data["tokens"]
    if not isinstance(scope, str) or not re.match(rf"^view:{SEGMENT}(?:\.{SEGMENT}){{0,4}}$", scope):
        errors.append(f"{where}: „scope“ muss view:<ansicht> sein")
        return None
    allowed = THEME_TOKENS + TEXT_TOKENS
    if not isinstance(tokens, dict) or not tokens or any(k not in allowed for k in tokens):
        errors.append(f"{where}: „tokens“ nur aus {', '.join(allowed)}")
        return None
    clean = {k: _hex(v, where, k, errors) for k, v in sorted(tokens.items())}
    if None in clean.values():
        return None
    return {"scope": scope, "tokens": clean}, {("ui.theme", None)}, tuple(
        f"ui.theme.tokens:{scope}:{k}" for k in clean)


def _layout_template(data, where, errors):
    from backend.services import extensions   # spät: extensions lädt dieses Modul
    before = len(errors)
    clean = extensions.check_layout_data(data, errors)
    if clean is None or len(errors) > before:
        return None
    return clean, {("ui.layout", None)}, ("ui.layout.template",)


def _navigation(data, where, errors):
    if not _fields(data, where, ("area", "label", "view"), ("order",), errors):
        return None
    if data["area"] not in NAV_AREAS:
        errors.append(f"{where}: „area“ muss eins von {', '.join(NAV_AREAS)} sein")
        return None
    label = _text(data["label"], where, "label", errors, 40)
    view = data["view"]
    if not isinstance(view, str) or not CONTRIB_ID_RE.match(view):
        errors.append(f"{where}: „view“ muss die ID einer Ansicht sein")
        return None
    order = data.get("order", 500)
    if not isinstance(order, int) or isinstance(order, bool) or not 0 <= order <= 999:
        errors.append(f"{where}: „order“ muss eine Zahl von 0 bis 999 sein")
        return None
    if label is None:
        return None
    return {"area": data["area"], "label": label, "view": view, "order": order}, {("ui.navigation", None)}, ()


def _view(data, where, errors):
    if not _fields(data, where, ("slot", "title", "content"), (), errors):
        return None
    slot = data["slot"]
    if not isinstance(slot, str) or not (slot == "home.hero" or re.match(rf"^panel:{SEGMENT}$", slot)):
        errors.append(f"{where}: „slot“ muss home.hero oder panel:<name> sein")
        return None
    title = _text(data["title"], where, "title", errors, 60)
    content = _text(data["content"], where, "content", errors, 2000)
    if title is None or content is None:
        return None
    keys = ("ui.view:home.hero",) if slot == "home.hero" else ()
    return {"slot": slot, "title": title, "content": content}, {("ui.view", None)}, keys


def profile_choices_valid(choices) -> bool:
    """Eine vollständige Wahl wie aus der Einrichtung (`setup.behavior`): alle drei Optionen und Humor ja/nein."""
    return (isinstance(choices, dict) and all(choices.get(k) in v for k, v in PROFILE_OPTIONS.items())
            and isinstance(choices.get("humor"), bool))


def profile_text(params: dict) -> str:
    """Die festen Sätze zu Anrede, Ton, Länge und (falls angegeben) Humor."""
    return " ".join(PROFILE_TEXT[(key, params[key])] for key in (*PROFILE_OPTIONS, "humor") if key in params)


def _profile(data, where, errors):
    if not _fields(data, where, tuple(PROFILE_OPTIONS), ("name", "style_lines", "humor"), errors):
        return None
    clean = {}
    for key, choices in PROFILE_OPTIONS.items():
        if data[key] not in choices:
            errors.append(f"{where}: „{key}“ muss {' oder '.join(choices)} sein")
            return None
        clean[key] = data[key]
    if "humor" in data:
        if not isinstance(data["humor"], bool):
            errors.append(f"{where}: „humor“ muss true oder false sein")
            return None
        clean["humor"] = data["humor"]
    if "name" in data:
        if not isinstance(data["name"], str) or not PROFILE_NAME_RE.match(data["name"]):
            errors.append(f"{where}: „name“ ist ungültig")
            return None
        clean["name"] = data["name"]
    if "style_lines" in data:
        lines = style_lines(data["style_lines"], where, errors)
        if lines is None:
            return None
        clean["style_lines"] = lines
    return clean, {("prompt.profile", None)}, ("personality.expression.profile",)


def _overlay(data, where, errors):
    if not _fields(data, where, ("style_lines",), (), errors):
        return None
    lines = style_lines(data["style_lines"], where, errors)
    return None if lines is None else ({"style_lines": lines}, {("prompt.profile", None)}, ())


def _capability(data, where, errors):
    if not _fields(data, where, ("label", "description", "permissions"), ("intents",), errors):
        return None
    label = _text(data["label"], where, "label", errors, 60)
    description = _text(data["description"], where, "description", errors, 300)
    perms, intents = data["permissions"], data.get("intents", [])
    if not isinstance(perms, list) or any(p not in PERMISSIONS for p in perms):
        errors.append(f"{where}: „permissions“ nur aus dem Berechtigungskatalog")
        return None
    if (not isinstance(intents, list) or len(intents) > 10
            or not all(isinstance(i, str) and re.match(r"^[a-z][a-z_]{1,31}$", i) for i in intents)):
        errors.append(f"{where}: „intents“ höchstens 10 Namen aus a-z und _")
        return None
    if label is None or description is None:
        return None
    clean = {"label": label, "description": description, "permissions": sorted(set(perms)), "intents": intents}
    return clean, {(p, None) for p in perms if p not in SCOPED_PERMISSIONS}, ()


def _input_provider(data, where, errors):
    if not _fields(data, where, ("kind", "resource"), (), errors):
        return None
    kind, resource = data["kind"], data["resource"]
    pattern = {"hotkey": HOTKEY_RE, "wakeword": WAKEWORD_RE}.get(kind)
    value = resource[len(kind) + 1:] if isinstance(resource, str) and resource.startswith(f"{kind}:") else None
    if pattern is None or value is None or not pattern.match(value):
        errors.append(f"{where}: „resource“ muss hotkey:<Tasten> oder wakeword:<Wort> passend zu „kind“ sein")
        return None
    needed = {("hardware.microphone", None)} if kind == "wakeword" else set()
    return {"kind": kind, "resource": resource}, needed, (f"{kind}:{value.lower()}",)


def _voice_provider(data, where, errors):
    if not _fields(data, where, ("engine", "language", "voice"), ("format",), errors):
        return None
    if data["engine"] not in VOICE_ENGINES or data["language"] not in VOICE_LANGUAGES:
        errors.append(f"{where}: „engine“ aus {', '.join(VOICE_ENGINES)}, „language“ aus de, en")
        return None
    voice, fmt = data["voice"], data.get("format", "")
    if not isinstance(voice, str) or not re.match(r"^[A-Za-z0-9_.-]{1,64}$", voice) or (
            fmt and (not isinstance(fmt, str) or not re.match(r"^[a-z0-9-]{1,20}$", fmt))):
        errors.append(f"{where}: „voice“ oder „format“ ist ungültig")
        return None
    return {"engine": data["engine"], "language": data["language"], "voice": voice, "format": fmt}, set(), ()


def _template(data, where, errors):
    if not _fields(data, where, ("trigger", "steps"), ("label",), errors):
        return None
    trigger, steps = data["trigger"], data["steps"]
    if not isinstance(trigger, dict) or trigger.get("kind") not in TRIGGER_KINDS or set(trigger) - {"kind", "value"}:
        errors.append(f"{where}: „trigger“ braucht kind aus {', '.join(TRIGGER_KINDS)}")
        return None
    keys = ()
    if trigger["kind"] != "manual":
        value = _text(trigger.get("value"), where, "trigger.value", errors, 80)
        if value is None:
            return None
        trigger = {"kind": trigger["kind"], "value": value}
        keys = (f"trigger:{trigger['kind']}:{value.lower()}",)
    else:
        trigger = {"kind": "manual"}
    if (not isinstance(steps, list) or not 1 <= len(steps) <= TEMPLATE_MAX_STEPS
            or not all(isinstance(s, str) and CONTRIB_ID_RE.match(s) for s in steps)):
        errors.append(f"{where}: „steps“ braucht 1 bis {TEMPLATE_MAX_STEPS} Fähigkeits-IDs")
        return None
    clean = {"trigger": trigger, "steps": list(steps)}
    if "label" in data:
        label = _text(data["label"], where, "label", errors, 60)
        if label is None:
            return None
        clean["label"] = label
    return clean, set(), keys


def _knowledge(data, where, errors):
    if not _fields(data, where, ("kind", "scope"), (), errors):
        return None
    if data["kind"] != "folder":
        errors.append(f"{where}: „kind“ kann nur folder sein")
        return None
    scope = _scope(data["scope"], where, errors)
    return None if scope is None else ({"kind": "folder", "scope": scope}, {("fs.read", scope)}, ())


def _skill(data, where, errors):
    from backend.services import extensions   # spät: extensions lädt dieses Modul
    before = len(errors)
    clean = extensions.check_skill_data(data, errors)
    if clean is None or len(errors) > before:
        return None
    needed = {(p, None) for p in extensions.needed_permissions("skill", clean)}
    return clean, needed, tuple(f"chat.skill.keyword:{k}" for k in clean["keywords"])


def _command(data, where, errors):
    if not _fields(data, where, ("command", "label"), ("description",), errors):
        return None
    cmd = data["command"]
    if not isinstance(cmd, str) or not CONTRIB_ID_RE.match(cmd):
        errors.append(f"{where}: „command“ muss eine gültige ID sein")
        return None
    label = _text(data["label"], where, "label", errors, 80)
    if label is None:
        return None
    clean = {"command": cmd, "label": label}
    if "description" in data:
        desc = _text(data["description"], where, "description", errors, 200)
        if desc is None:
            return None
        clean["description"] = desc
    return clean, set(), (f"command:{cmd}",)


def _event(data, where, errors):
    if not _fields(data, where, ("event",), ("description",), errors):
        return None
    ev = data["event"]
    if not isinstance(ev, str) or not CONTRIB_ID_RE.match(ev):
        errors.append(f"{where}: „event“ muss eine gültige ID sein")
        return None
    clean = {"event": ev}
    if "description" in data:
        desc = _text(data["description"], where, "description", errors, 200)
        if desc is None:
            return None
        clean["description"] = desc
    return clean, set(), (f"event:{ev}",)


_POINTS = (
    Point("ui.theme.global@1", EXCLUSIVE, "Farben", _theme_global),
    Point("ui.theme.tokens@1", COMPOSABLE, "Farben einer Ansicht", _theme_tokens),
    Point("ui.layout.template@1", EXCLUSIVE, "Layout", _layout_template),
    Point("ui.navigation.contribute@1", ADDITIVE, "Navigation", _navigation),
    Point("ui.view.contribute@1", ADDITIVE, "Ansicht", _view),
    Point("personality.expression.profile@1", EXCLUSIVE, "Hauptprofil", _profile),
    Point("personality.expression.overlay@1", COMPOSABLE, "Stil-Ergänzung", _overlay),
    Point("capability.register@1", ADDITIVE, "Fähigkeit", _capability),
    Point("interaction.input.provider@1", ADDITIVE, "Eingabe", _input_provider),
    Point("interaction.voice.provider@1", ADDITIVE, "Stimme", _voice_provider),
    Point("agent.template@1", ADDITIVE, "Agent-Vorlage", _template),
    Point("workflow.template@1", ADDITIVE, "Workflow-Vorlage", _template),
    Point("knowledge.source@1", ADDITIVE, "Wissensquelle", _knowledge),
    Point("chat.skill@1", ADDITIVE, "Skill", _skill),
    Point("command.register@1", ADDITIVE, "Befehl", _command),
    Point("event.subscribe@1", ADDITIVE, "Ereignis", _event),
)
POINTS = {p.id: p for p in _POINTS}

# v1-Typ -> Punkt (ADR 0005 §3); v1-Inhalte prüft weiter extensions.py mit den alten Regeln
V1_POINTS = {"theme": "ui.theme.global@1", "layout": "ui.layout.template@1",
             "behavior": "personality.expression.overlay@1", "skill": "chat.skill@1"}
# Punkt -> Typ für Anzeige und Hooks bei v2-Modulen (erster passender Beitrag)
POINT_TYPES = {"ui.theme.global": "theme", "ui.layout.template": "layout", "personality.expression.profile": "behavior",
               "personality.expression.overlay": "behavior", "chat.skill": "skill"}
SLOT_LABELS = {"ui.theme.global": "Farben", "ui.layout.template": "Layout",
               "personality.expression.profile": "Hauptprofil", "legacy.behavior": "Verhalten",
               "ui.view:home.hero": "Startbereich"}


def slot_label(key: str) -> str:
    """Lesbarer Name eines exklusiven Schlüssels für Meldungen („Hotkey Super+J“, „Stichwort kaffee“)."""
    if key in SLOT_LABELS:
        return SLOT_LABELS[key]
    kind, _, value = key.partition(":")
    names = {"hotkey": "Hotkey", "wakeword": "Wake-Word", "trigger": "Auslöser", "chat.skill.keyword": "Stichwort",
             "ui.theme.tokens": "Farb-Token", "command": "Befehl", "event": "Ereignis", "id": "Beitrag",
             "conflict": "Konflikt"}
    return f"{names.get(kind, kind)} {value}".strip()


def v1_contribution(ext_id: str, ext_type: str, content) -> Contribution:
    """Abbildung eines gültigen v1-Inhalts auf seinen Punkt — nur im Speicher, der Fingerprint bleibt alt."""
    keys: tuple[str, ...] = ()
    if ext_type == "theme":
        keys = ("ui.theme.global",)
    elif ext_type == "layout":
        keys = ("ui.layout.template",)
    elif ext_type == "behavior":
        keys = ("legacy.behavior",)   # so bleibt es bei einem aktiven v1-Verhalten
    elif ext_type == "skill":
        keys = tuple(f"chat.skill.keyword:{k}" for k in content["keywords"])
    return Contribution(id=f"{ext_id}.{ext_type}", point=V1_POINTS[ext_type], data=content, keys=keys)


def check_contribution(module_id: str, entry, read_payload: Callable, errors: list[str]):
    """Prüft einen Beitrag aus `contributes`. `read_payload(pfad)` liefert die geprüften Bytes oder None (Fehler
    meldet der Aufrufer). Ergebnis: (Contribution, nötige Berechtigungen) oder None."""
    if not isinstance(entry, dict) or set(entry) - {"id", "point", "mode", "payload", "replaces"}:
        errors.append("ein Eintrag in „contributes“ hat unbekannte Felder")
        return None
    cid, point_id, mode, payload, replaces = (entry.get(k) for k in ("id", "point", "mode", "payload", "replaces"))
    if not isinstance(cid, str) or not CONTRIB_ID_RE.match(cid) or not cid.startswith(f"{module_id}.") \
            or cid == module_id:
        errors.append(f"Beitrag „{cid}“: ID muss <modul-id>.<name> sein")
        return None
    point = POINTS.get(point_id)
    if point is None:
        errors.append(f"{cid}: Punkt „{point_id}“ gibt es nicht")
        return None
    if mode != point.mode:
        errors.append(f"{cid}: {point_id} erlaubt nur den Modus {point.mode}")
        return None
    if replaces is not None and (not isinstance(replaces, str) or not CONTRIB_ID_RE.match(replaces)
                                 or replaces.startswith("trinity.core.") or replaces.startswith(f"{module_id}.")):
        errors.append(f"{cid}: „replaces“ muss die ID eines fremden Beitrags sein (trinity.core.* nie)")
        return None
    if not isinstance(payload, str) or not re.match(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$", payload) or \
            any(part in ("", ".", "..") for part in payload.split("/")):
        errors.append(f"{cid}: „payload“ muss ein Pfad im Paket sein (nur /, kein ..)")
        return None
    raw = read_payload(payload)
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        errors.append(f"{cid}: {payload} ist kein gültiges JSON")
        return None
    if isinstance(data, dict) and "id" in data and data["id"] != cid:
        errors.append(f"{cid}: „id“ im Payload muss die Beitrags-ID sein")
        return None
    if cid.startswith("trinity.core.") and point_id == "capability.register@1" and not module_id.startswith(
            "trinity.core"):
        errors.append(f"{cid}: trinity.core.* ist reserviert")
        return None
    if isinstance(data, dict):   # „id“ ist oben geprüft; die Validatoren kennen nur ihre Felder
        data = {k: v for k, v in data.items() if k != "id"}
    result = point.validate(data, cid, errors)
    if result is None:
        return None
    clean, needed, keys = result
    return Contribution(id=cid, point=point_id, data=clean, keys=tuple(keys), replaces=replaces or ""), needed


def theme_vars(data: dict) -> dict[str, str]:
    """Token-Schema 2 -> die acht CSS-Variablen, die das HUD heute aus Erweiterungen liest (THEME_VARS)."""
    text = data["text"]["normal"]
    return {"--bg": data["bg"], "--surface": data["surface"], "--surface-2": data["surface2"],
            "--border": data["border"], "--text": text["text"], "--text-muted": text["muted"],
            "--accent": data["accent"], "--active": data["accent"]}

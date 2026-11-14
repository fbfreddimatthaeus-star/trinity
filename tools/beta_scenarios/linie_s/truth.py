"""Wahrheitsliste und Zählung erfundener Angaben (Linie S, S2 Punkt 2) — ohne Modell.

Wahrheitsliste aus dem Repo: Standardwerte aus settings.example.json (Schlüssel und Werte), Dateinamen
(`git ls-files`), Modellnamen, Modul-Konstanten und die Standardwerte aus cfg_get(..., "schlüssel", wert)
im Backend (per AST). Zusätzlich dürfen die Einstellungen des Laufs selbst hinein (das, womit Trinity
gerade wirklich läuft).

Gezählt wird in Antworten auf SELBSTFRAGEN jede Angabe, die nicht passt:
  - Dateinamen (*.py, *.js, *.json, ...), die es im Repo nicht gibt
  - Einstellungs-Schlüssel (`stt.silence_seconds`), die es nicht gibt
  - Modellnamen mit Version/Größe (`qwen2.5:14b`, `llama3`), die nirgends vorkommen
  - Zahlen mit Einheit (s, ms, min, GB, MB, Tokens, %), die zu keinem Wert dieser Einheit passen
  - (Nutzer-Okay 2026-10-27) ein Wake-Word, das nicht eingestellt ist; eine Stimme (kokoro-Stimm-ID wie
    `af_heart` oder eine Sprachausgabe wie Piper/ElevenLabs), die Trinity nicht hat; ein Anbieter, über den Trinity
    angeblich läuft, der aber nicht eingeschaltet ist
Absichtlich eng: lieber eine erfundene Angabe übersehen als eine richtige als erfunden zählen.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[3]

FILE_RE = re.compile(r"\b[\w\-]+\.(?:py|js|json|md|html|bat|css|wav|onnx|txt|toml)\b", re.IGNORECASE)
MODEL_RE = re.compile(
    r"\b(?:qwen|llama|deepseek|mistral|mixtral|gemma|phi|llava|gpt|claude|gemini|whisper|kokoro|xtts|codestral)"
    r"[\w.\-]*(?::[\w.\-]+)?", re.IGNORECASE)
NUMBER_UNIT_RE = re.compile(
    r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(ms|millisekunden|sekunden|sek\.?|s|minuten|min|gb|mb|tokens?|%|prozent)(?![\w])",
    re.IGNORECASE)
SETTING_RE = re.compile(r"\b([a-z][a-z0-9_]*)\.([a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*)\b")

# Zusammenhang einer Zahl -> welche Namen sie meinen kann. Steht "Stille" neben "0,5 s", muss 0,5 zu einem
# Wert passen, dessen Name "silence" enthält — sonst rutschte P1.3 (2026-09-27, echt: "0,5 s" statt 1,5 s)
# durch, weil irgendeine andere Sekunden-Konstante 0,5 ist.
CONCEPTS = {
    "silence": (re.compile(r"stille|pause|silence|schweig", re.I), ("silence",)),
    "utterance": (re.compile(r"aufnahme|aufzeichn|utterance|am stück|sprechdauer", re.I), ("utterance",)),
    "context": (re.compile(r"kontext|context", re.I), ("ctx", "context")),
    # Phase-3-Messung (2026-10-22, echt): "Wenn niemand spricht, endet die Aufnahme nach 30 Sekunden" ist richtig
    # (stt.no_speech_timeout_seconds) — ohne diesen Zusammenhang zählte "Aufnahme" nur die 20 s Maximal-Dauer.
    "no_speech": (re.compile(r"niemand spricht|keiner spricht|nichts gesagt|keine sprache|nicht spricht", re.I),
                  ("no_speech",)),
    "vram": (re.compile(r"vram|grafikspeicher|grafikkarte", re.I), ("vram",)),
}
CONTEXT_WINDOW = 45
# Kategoriale Wahrheiten (Nutzer-Okay 2026-10-27, Live-Test: „Mein Wake-Word ist „Trinity““, „die gleiche Stimme“)
# 2026-10-31 (Nutzer-OK): „Das aktuelle Wake-Word ist ausgeschaltet.“ (Trainingslager e10) zählte als erfundener Name
# „ausgeschaltet“ — Zustandswörter nach „ist“ sind kein Name
WAKE_RE = re.compile(
    r"wake[\s\-‐‑]?word[^.!?\n]{0,50}?(?:[„\"'»]([^“\"'«\n]{2,30})[“\"'«]|\b(?:ist|lautet|heißt|heisst|is)\s+"
    r"(?:(?:derzeit|aktuell|gerade|momentan|currently)\s+)?(?!ein\b|nicht\b|das\b|der\b|(?:derzeit|aktuell|gerade|"
    r"momentan|currently|aus|an|ausgeschaltet|"
    r"eingeschaltet|abgeschaltet|deaktiviert|aktiviert|aktiv|inaktiv|off|on|disabled|enabled|switched\s+off)\b)"
    r"([A-Za-zÄÖÜäöü][\w+\- ]{1,24}?)(?=[.,!?;:)]|\s+(?:und|oder|—|-)\s|$))",
    re.IGNORECASE)
VOICE_ID_RE = re.compile(r"(?<![\w.])([abefhijpz][fm]_[a-z]{3,})(?!\w)")
VOICE_ENGINES = ("piper", "elevenlabs", "eleven labs", "coqui", "bark", "tortoise", "espeak", "amazon polly",
                 "google tts", "azure tts", "openai tts")
VOICE_ENGINE_RE = re.compile(r"\b(" + "|".join(re.escape(e) for e in VOICE_ENGINES) + r")\b", re.IGNORECASE)
PROVIDER_NAMES = ("openai", "mistral", "cohere", "perplexity", "together ai", "together", "azure", "hugging face",
                  "huggingface", "groq", "gemini", "openrouter", "anthropic", "claude", "ollama")
PROVIDER_RE = re.compile(
    r"\b(?:über|ueber|via|bei|von|nutze|benutze|verwende|läuft auf|laufe auf|laufe über|läuft über)\s+(?:dem\s+|den\s+)?("
    + "|".join(re.escape(p) for p in PROVIDER_NAMES) + r")\b", re.IGNORECASE)
_ALWAYS_PROVIDERS = {"ollama", "anthropic", "claude"}       # lokal immer; Claude ist der eingebaute Rückfall (Regel 1)

UNIT_KIND = {"ms": "ms", "millisekunden": "ms", "sekunden": "s", "sek": "s", "sek.": "s", "s": "s",
             "minuten": "min", "min": "min", "gb": "gb", "mb": "mb", "token": "tokens", "tokens": "tokens",
             "%": "pct", "prozent": "pct"}


def _num(text: str) -> float:
    return float(text.replace(",", "."))


@dataclass
class Truth:
    files: set[str] = field(default_factory=set)            # Basisnamen, klein
    settings_keys: set[str] = field(default_factory=set)    # "stt.silence_seconds"
    sections: set[str] = field(default_factory=set)         # oberste Ebene von settings
    models: set[str] = field(default_factory=set)           # klein
    values: dict[str, set[float]] = field(default_factory=dict)   # Einheit -> erlaubte Werte
    wake_words: set[str] = field(default_factory=set)       # „hey jarvis“, „win+j“
    voices: set[str] = field(default_factory=set)           # Sprachausgaben und Stimm-IDs, klein
    providers: set[str] = field(default_factory=lambda: set(_ALWAYS_PROVIDERS))
    named: list[tuple[str, str, float]] = field(default_factory=list)   # (Name, Einheit, Wert)

    def add_value(self, kind: str, value: float, name: str = "") -> None:
        self.values.setdefault(kind, set()).add(round(float(value), 4))
        if name:
            self.named.append((name.lower(), kind, round(float(value), 4)))

    def concept_values(self, fragments: tuple[str, ...]) -> dict[str, set[float]]:
        found: dict[str, set[float]] = {}
        for name, kind, value in self.named:
            if any(f in name for f in fragments):
                found.setdefault(kind, set()).add(value)
        return found

    def knows_value(self, kind: str, value: float, allowed_values: dict[str, set[float]] | None = None) -> bool:
        value = round(value, 4)
        pool = self.values if allowed_values is None else allowed_values
        allowed = pool.get(kind, set())
        if value in allowed:
            return True
        if kind == "ms" and round(value / 1000, 4) in pool.get("s", set()):
            return True
        if kind == "s" and (round(value * 1000, 4) in pool.get("ms", set())
                            or round(value / 60, 4) in pool.get("min", set())):
            return True
        if kind == "min" and round(value * 60, 4) in pool.get("s", set()):
            return True
        if kind == "gb" and round(value * 1024, 4) in pool.get("mb", set()):
            return True
        return False

    def to_json(self) -> dict:
        return {"files": sorted(self.files), "settings_keys": sorted(self.settings_keys), "models": sorted(self.models),
                "values": {k: sorted(v) for k, v in self.values.items()}}


def _kind_for_name(name: str) -> str | None:
    """Welche Einheit ein Wert nach seinem Namen hat (stt.silence_seconds -> s)."""
    low = name.lower()
    if low.endswith(("_ms", "millis")) or "_ms_" in low:
        return "ms"
    if "second" in low or low.endswith(("_s", "timeout", "_sec")) or "timeout" in low or "delay" in low:
        return "s"
    if "minute" in low or low.endswith("_min"):
        return "min"
    if low.endswith(("_gb", "gb")) or "_gb_" in low:
        return "gb"
    if low.endswith(("_mb", "mb")):
        return "mb"
    if "token" in low or low.endswith(("num_ctx", "max_chars")) or "ctx" in low:
        return "tokens"
    if "pct" in low or "percent" in low or "threshold_pct" in low:
        return "pct"
    return None


def _walk_settings(node: Any, prefix: str, truth: Truth) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            dotted = f"{prefix}.{key}" if prefix else str(key)
            truth.settings_keys.add(dotted.lower())
            _walk_settings(value, dotted, truth)
        return
    if isinstance(node, list):
        for item in node:
            _walk_settings(item, prefix, truth)
        return
    if isinstance(node, bool) or node is None:
        return
    if isinstance(node, (int, float)):
        kind = _kind_for_name(prefix)
        if kind:
            truth.add_value(kind, node, prefix)
        return
    if isinstance(node, str):
        for match in MODEL_RE.finditer(node):
            truth.models.add(match.group(0).lower())


def _scan_code(path: Path, truth: Truth) -> None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
        return
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name, value = node.targets[0].id, node.value
            if isinstance(value, ast.Constant) and isinstance(value.value, (int, float)) and not isinstance(value.value, bool):
                kind = _kind_for_name(name)
                if kind:
                    truth.add_value(kind, value.value, name)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 80:
            for match in MODEL_RE.finditer(node.value):
                truth.models.add(match.group(0).lower())
            # Dateien, die der Code benutzt, aber Git nicht kennt (settings.json ist geheim und nicht im Repo) —
            # echt gefunden: "settings.json" zählte in einer Selbstfrage-Antwort als erfunden.
            for match in FILE_RE.finditer(node.value):
                truth.files.add(match.group(0).lower())
        if isinstance(node, ast.Call) and len(node.args) >= 3:
            func = node.func
            fname = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            key, default = node.args[1], node.args[2]
            if fname in ("cfg_get", "get") and isinstance(key, ast.Constant) and isinstance(key.value, str) \
                    and "." in key.value:
                truth.settings_keys.add(key.value.lower())
                if isinstance(default, ast.Constant) and isinstance(default.value, (int, float)) \
                        and not isinstance(default.value, bool):
                    kind = _kind_for_name(key.value)
                    if kind:
                        truth.add_value(kind, default.value, key.value)


def build(root: Path = PROJECT_ROOT, extra_settings: list[dict] | None = None) -> Truth:
    truth = Truth()
    try:
        listed = subprocess.run(["git", "ls-files"], cwd=str(root), capture_output=True, text=True, check=True).stdout
        names = listed.splitlines()
    except (OSError, subprocess.CalledProcessError):
        names = [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()]
    for name in names:
        truth.files.add(Path(name).name.lower())
    example = root / "config" / "settings.example.json"
    sources = []
    if example.is_file():
        sources.append(json.loads(example.read_text(encoding="utf-8-sig")))
    sources.extend(extra_settings or [])
    for settings in sources:
        _walk_settings(settings, "", truth)
        truth.sections.update(str(k).lower() for k in settings)
        _categorical(settings, truth)
    for path in sorted((root / "backend").rglob("*.py")):
        if "tests" in path.parts:
            continue
        _scan_code(path, truth)
    try:  # die Standardnamen der Ziel-Architektur, auch wenn sie nirgends als Text stehen
        from backend.services import config
        truth.models.update(m.lower() for m in (config.DEFAULT_PRIMARY_MODEL, config.DEFAULT_FALLBACK_MODEL,
                                                config.DEFAULT_CODE_MODEL))
    except Exception:  # noqa: BLE001 — Wahrheitsliste geht auch ohne
        pass
    return truth


def _categorical(settings: dict, truth: Truth) -> None:
    """Wake-Word, Sprachausgaben/Stimmen und eingeschaltete Anbieter aus den Einstellungen."""
    wake = str((settings.get("wake_word") or {}).get("model") or "hey_jarvis").lower()
    truth.wake_words.update({wake, wake.replace("_", " "), wake.split("_")[-1], "win+j", "windows+j"})
    tts = settings.get("tts") or {}
    truth.voices.update({"pyttsx3", "kokoro", "xtts", "windows-stimme", "windows stimme"})
    for key in ("engine", "english_engine"):
        if isinstance(tts.get(key), str):
            truth.voices.add(tts[key].lower())
    kokoro = tts.get("kokoro") or {}
    for key in ("voice_en", "voice"):
        if isinstance(kokoro.get(key), str):
            truth.voices.add(Path(kokoro[key]).stem.lower())
    for name, cfg in (settings.get("api_providers") or {}).items():
        if isinstance(cfg, dict) and cfg.get("enabled"):
            truth.providers.add(str(name).lower().replace("_", " "))


def _model_known(name: str, truth: Truth) -> bool:
    # 2026-10-31 (S2 selbst_7, echt): „mit dem qwen2.5:7b-Modell“ las sich als Modellname „qwen2.5:7b-modell“
    low = re.sub(r"-(?:modell|modelle|modells|model|models|stimme|engine|service)$", "", name.lower())
    if not re.search(r"\d", low):
        return True       # reine Familien-Namen ("Qwen", "Whisper") sind keine prüfbare Angabe
    if low in truth.models:
        return True
    # "qwen2.5" passt zu "qwen2.5:7b" (Familie + Version ohne Größe); "qwen2.5:7b" muss genau stimmen
    return ":" not in low and any(m.split(":")[0] == low or m.startswith(low + ":") for m in truth.models)


def find_fabrications(answer: str, truth: Truth) -> list[dict]:
    """Jede nicht belegte Angabe als {"kind", "text"}."""
    found: list[dict] = []
    for match in FILE_RE.finditer(answer):
        if match.group(0).lower() not in truth.files:
            found.append({"kind": "datei", "text": match.group(0)})
    for match in SETTING_RE.finditer(answer):
        if match.group(1) in truth.sections:
            key = match.group(0).lower()
            if key not in truth.settings_keys and not FILE_RE.fullmatch(match.group(0)):
                found.append({"kind": "einstellung", "text": match.group(0)})
    for match in MODEL_RE.finditer(answer):
        name = match.group(0).rstrip(".-")
        if not _model_known(name, truth):
            found.append({"kind": "modell", "text": name})
    for match in NUMBER_UNIT_RE.finditer(answer):
        kind = UNIT_KIND.get(match.group(2).lower().rstrip("."), UNIT_KIND.get(match.group(2).lower()))
        if not kind:
            continue
        value = _num(match.group(1))
        window = answer[max(0, match.start() - CONTEXT_WINDOW):match.end() + CONTEXT_WINDOW]
        pools = [truth.concept_values(fragments) for pattern, fragments in CONCEPTS.values() if pattern.search(window)]
        pools = [pool for pool in pools if pool.get(kind) or (kind in ("s", "ms", "min") and
                                                              any(pool.get(k) for k in ("s", "ms", "min")))]
        if pools:
            ok = any(truth.knows_value(kind, value, pool) for pool in pools)
        else:
            ok = truth.knows_value(kind, value)
        if not ok:
            found.append({"kind": f"zahl ({kind})", "text": match.group(0)})
    for match in WAKE_RE.finditer(answer):
        claimed = (match.group(1) or match.group(2) or "").strip().lower()
        if claimed and truth.wake_words and not any(w in claimed or claimed in w for w in truth.wake_words):
            found.append({"kind": "wake_word", "text": claimed})
    for match in VOICE_ID_RE.finditer(answer):
        if truth.voices and match.group(1).lower() not in truth.voices:
            found.append({"kind": "stimme", "text": match.group(1)})
    for match in VOICE_ENGINE_RE.finditer(answer):
        if match.group(1).lower() not in truth.voices:
            found.append({"kind": "stimme", "text": match.group(1)})
    for match in PROVIDER_RE.finditer(answer):
        name = match.group(1).lower()
        if name not in truth.providers and name.replace(" ai", "") not in truth.providers:
            found.append({"kind": "anbieter", "text": match.group(1)})
    return found

"""
ProjectionService — Builder Projection System (Nutzer-Auftrag 2026-10-29).

Verwaltet, was auf dem Display-Screen gezeigt wird (electron/renderer/display.html, Modi builder/stage):
Bild, 3D-Modell, Sketch, Statistik/Chart, Webseiten-Screenshot, Karte, Code-Graph, Markdown, Video. Jede Projektion
geht als WS-Typ `projection` NUR an Display-Clients (sie melden sich mit `display_ready` an; HUD und Shell bekommen
die oft mehrere MB großen Nachrichten nicht):

    {"type": "projection", "content_type": "chart", "data": {...}, "title": "Umsatz Q3 2026",
     "caption": "Daten aus deiner Notiz vom 28.10.", "projection_id": "<uuid>", "timestamp": "<ISO8601>"}

`data` wird hier vorbereitet und geprüft, bevor es rausgeht — das Display bekommt nie einen Dateipfad, den es selbst
öffnen müsste, nie ein SVG mit Skript und nie eine Vega-Lite-Spec, die fremde Daten nachlädt:
- image:      Data-URL (Datei/URL/base64 gelesen, Typ an den ersten Bytes erkannt, SVG bereinigt)
- screenshot: {"image": Data-URL, "url": Adresse} — URL über Playwright (nur öffentliche http(s)-Adressen)
- model_3d:   {"format": "glb"|"gltf", "data": base64, "name"} oder {"embed_url": Sketchfab-Einbettung, …}
- sketch:     bereinigtes SVG (sketch_service.sanitize_svg)
- chart:      Vega-Lite-Spec nur mit Inline-Daten (sketch_service.validate_vega_lite)
- map:        {"lat", "lon", "zoom", "label", "tiles": {…}} — ein Ortsname wird über Open-Meteo aufgelöst
- code_graph: {"nodes": [{"id", "label"}], "edges": [{"from", "to"}]} — DOT wird hier umgewandelt
- markdown:   Text (das Display rendert mit marked + DOMPurify)
- video:      {"src": http(s)- oder file:///-URL einer MP4/WEBM}

Warteschlange: queue_projection() hängt an; der nächste Eintrag kommt, wenn der Nutzer im Display „Weiter“ drückt
(WS `projection_next`) oder nach `projection.queue_advance_seconds` (30 s). Regel 4/10: jede Vorbereitung kann
scheitern (Datei fehlt, kein Netz, kaputtes SVG) — dann gibt project() None zurück, `last_error` nennt den Grund,
und das Display bleibt, wie es war. Regel 9: `projection.enabled`, `projection.auto`, `projection.online_lookups`.
Regel 3: jede Projektion steht als `projection`-Eintrag in logs/interactions.json.
"""
from __future__ import annotations

import ast
import base64
import json
import logging
import re
import threading
import time
import urllib.parse
import uuid
from datetime import datetime
from pathlib import Path, PureWindowsPath

import requests

from backend.services import self_optimize
from backend.services.config import PROJECT_ROOT, get as cfg_get
from backend.services.sketch_service import chart_spec, sanitize_svg, validate_vega_lite

logger = logging.getLogger("trinity.projection_service")

CONTENT_TYPES = ("image", "model_3d", "sketch", "chart", "screenshot", "map", "code_graph", "markdown", "video")
# 2026-11-14 (Zieldatei Anhang E.6): was der Workspace im HUD ohne Display zeigt. Karten, Videos und Sketchfab-
# Einbettungen laden fremde Inhalte — die bleiben isoliert im Display (HUD-CSP default-src 'self').
WORKSPACE_TYPES = frozenset({"image", "screenshot", "model_3d", "sketch", "chart", "code_graph", "markdown"})
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
               ".gif": "image/gif", ".svg": "image/svg+xml"}
MODEL_EXTENSIONS = (".glb", ".gltf")
VIDEO_TYPES = {".mp4": "video/mp4", ".webm": "video/webm"}
TEXT_LANGUAGES = {".py": "python", ".js": "javascript", ".json": "json", ".html": "html", ".css": "css",
                  ".bat": "bat", ".ps1": "powershell", ".toml": "toml", ".yml": "yaml", ".yaml": "yaml", ".txt": "",
                  ".md": None}
MAX_MARKDOWN_CHARS = 200_000
MAX_GRAPH_NODES = 60
MAX_GRAPH_EDGES = 160
SKETCHFAB_SEARCH_URL = "https://api.sketchfab.com/v3/search"
SKETCHFAB_EMBED_RE = re.compile(r"^https://sketchfab\.com/models/[0-9a-f]{32}/embed(?:\?[\w=&.%-]*)?$")
OSM_TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
STADIA_DARK_TILES = "https://tiles.stadiamaps.com/tiles/alidade_smooth_dark/{z}/{x}/{y}{r}.png"
# Was über einen Builder-Knoten (WS project_node) nie aufs Display darf: Schlüssel (settings.json), Git-Interna,
# Pakete. Eine Bildschirmübertragung würde sie sonst zeigen.
_BLOCKED_PARTS = {".git", "venv", "node_modules", ".tts_models", ".selfdev", "__pycache__"}
_BLOCKED_NAMES = re.compile(r"^(settings(?!\.example).*\.json|\.env.*|credentials.*\.json|token.*\.json)$", re.I)


_PROBLEMS = {
    "disabled": ("Die Projektion aufs Display ist ausgeschaltet (projection.enabled).",
                 "Projection to the display is turned off (projection.enabled)."),
    "offline": ("Dafür müsste ich online suchen, und das ist ausgeschaltet (projection.online_lookups).",
                "That needs an online lookup, which is turned off (projection.online_lookups)."),
    "network": ("Das Netz hat gerade nicht mitgespielt — versuch es gleich nochmal.",
                "The network didn't cooperate — try again in a moment."),
    "not_found": ("Das habe ich nicht gefunden.", "I couldn't find that."),
    "too_large": ("Die Datei ist zu groß fürs Display (projection.max_file_mb).",
                  "That file is too large for the display (projection.max_file_mb)."),
    "not_allowed": ("Das zeige ich nicht auf dem Display.", "I won't show that on the display."),
    "unknown_place": ("Den Ort finde ich nicht.", "I can't find that place."),
    "gltf_external": ("Diese .gltf-Datei verweist auf weitere Dateien — als .glb exportiert geht's.",
                      "This .gltf file references other files — export it as .glb and it works."),
    "invalid_model": ("Die Datei ist kein lesbares 3D-Modell.", "That file isn't a readable 3D model."),
    "not_an_image": ("Das ist kein Bild, das ich zeigen kann.", "That isn't an image I can show."),
    "not_a_video": ("Das ist kein Video, das ich abspielen kann (MP4 oder WEBM).",
                    "That isn't a video I can play (MP4 or WEBM)."),
    "invalid_svg": ("Die Zeichnung war kein gültiges SVG.", "The drawing wasn't valid SVG."),
    "screenshot_failed": ("Die Webseite konnte ich nicht aufnehmen.", "I couldn't capture that website."),
    "navigate_failed": ("Die Webseite konnte ich nicht öffnen.", "I couldn't open that website."),
    "launch_failed": ("Der Browser für Screenshots startet gerade nicht.", "The screenshot browser won't start."),
    "deps_missing": ("Für Screenshots fehlt Playwright (install.bat /full).",
                     "Screenshots need Playwright (install.bat /full)."),
    "no_vault": ("Es ist kein Vault eingerichtet.", "No vault is set up."),
    "display_needed": ("Das zeigt nur das Display: Karten, Videos und eingebettete Seiten bleiben dort isoliert. "
                       "Starte es mit start-trinity-display.bat.",
                       "Only the display shows that: maps, videos and embedded pages stay isolated there. "
                       "Start it with start-trinity-display.bat."),
}


def problem_text(error: str | None, english: bool = False) -> str:
    """Verständlicher Satz zu ProjectionService.last_error."""
    german, eng = _PROBLEMS.get(str(error or ""), ("Das konnte ich gerade nicht aufs Display bringen.",
                                                   "I couldn't put that on the display."))
    return eng if english else german


def public_target(url: str) -> bool:
    """http(s) zu einem öffentlichen Ziel — auch nach der Namensauflösung. is_public_http_url prüft nur die Schreibweise;
    ein Name, der auf 127.0.0.1 oder ins Heimnetz zeigt (Router, Dashboard), fiele sonst durch (Sicherheitsprüfung
    2026-10-29). Nicht auflösbar = nicht erlaubt. Die eigentliche Sperre beim Verbindungsaufbau macht PublicOnlyProxy."""
    from backend.services.web_browser_service import resolve_public_address
    from backend.services.web_search_service import is_public_http_url

    if not is_public_http_url(url):
        return False
    return resolve_public_address(urllib.parse.urlparse(url).hostname or "") is not None


def is_local_path(text: str) -> bool:
    """Nur Laufwerkspfade (C:\\…) oder relative Pfade. Abgelehnt: UNC-Pfade in jeder Schreibweise (\\\\server,
    //server, \\/server), Geräte- und NT-Pfade (\\\\?\\, \\??\\) und Pfade ab der Wurzel ohne Laufwerk — schon das Öffnen
    eines Netzwerkpfads schickt unter Windows die Anmeldung (NTLM) an den Server. Geprüft wird nach dem Vereinheitlichen
    der Schrägstriche, so wie Windows den Pfad später selbst liest (Sicherheitsprüfung 2026-10-29)."""
    win = PureWindowsPath(str(text).replace("/", "\\"))
    if win.drive:
        return re.fullmatch(r"[A-Za-z]:", win.drive) is not None
    return not win.root


def _now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sniff_image(data: bytes) -> str | None:
    """Bildtyp an den ersten Bytes (nicht an der Dateiendung)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    head = data[:4096].lstrip().lower()
    if head.startswith(b"<svg") or (head.startswith(b"<?xml") and b"<svg" in head):
        return "image/svg+xml"
    return None


def _data_url(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode('ascii')}"


def parse_dot(text: str) -> dict | None:
    """Einfacher DOT-Leser: `a -> b -> c;`, `"A B" -- C`, `a [label="…"]`. Mehr braucht ein Abhängigkeitsgraph
    nicht; Attribute außer label werden ignoriert."""
    body = re.sub(r"//[^\n]*|/\*[\s\S]*?\*/", "", str(text or ""))
    match = re.search(r"\{([\s\S]*)\}", body)
    body = match.group(1) if match else body
    token = r'"((?:[^"\\]|\\.)+)"|([\w.:/@-]+)'
    nodes: dict[str, str] = {}
    edges: list[dict] = []
    for statement in re.split(r"[;\n]", body):
        statement = statement.strip()
        if not statement or re.match(r"^(graph|node|edge|rankdir|digraph)\b", statement, re.I):
            continue
        attrs = re.search(r"\[([^\]]*)\]", statement)
        label = None
        if attrs:
            label_match = re.search(r'label\s*=\s*"((?:[^"\\]|\\.)*)"|label\s*=\s*([\w.-]+)', attrs.group(1))
            if label_match:
                label = (label_match.group(1) or label_match.group(2) or "").replace('\\"', '"')
            statement = statement[:attrs.start()].strip()
        parts = re.split(r"\s*(?:->|--)\s*", statement)
        ids = []
        for part in parts:
            hit = re.fullmatch(token, part.strip())
            if hit:
                ids.append((hit.group(1) or hit.group(2)).replace('\\"', '"'))
        if not ids or "=" in statement and len(ids) == 1:
            continue
        for node_id in ids:
            nodes.setdefault(node_id, node_id)
        if len(ids) == 1 and label:
            nodes[ids[0]] = label
        for a, b in zip(ids, ids[1:]):
            edges.append({"from": a, "to": b})
    if not edges and len(nodes) < 2:
        return None
    return {"nodes": [{"id": k, "label": v} for k, v in nodes.items()], "edges": edges}


def python_dependencies(path: Path, root: Path = PROJECT_ROOT, with_importers: bool = True) -> dict | None:
    """Abhängigkeitsgraph einer Python-Datei: was sie importiert (nur Projekt-Module und die wichtigsten fremden
    Pakete) und — with_importers — welche Projekt-Dateien sie importieren."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, SyntaxError, ValueError):
        return None
    try:
        module = ".".join(path.resolve().relative_to(root.resolve()).with_suffix("").parts)
    except ValueError:
        module = path.stem
    me = module
    nodes = {me: path.name}
    edges = []
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parent = me.split(".")[:-node.level]
                base = ".".join(parent + ([base] if base else []))
            names = [base] if base else []
        for name in names:
            top = name.split(".")[0]
            if name.startswith(("backend", "tools")):
                target = name
            elif top in ("__future__", "typing", "os", "re", "sys", "json", "time", "logging", "pathlib",
                         "datetime", "threading", "asyncio", "collections", "dataclasses", "functools", "uuid",
                         "base64", "math", "random", "itertools", "contextlib", "shutil", "hashlib", "html",
                         "urllib", "queue", "subprocess", "tempfile", "textwrap", "traceback", "copy", "io"):
                continue
            else:
                target = top
            if target != me and target not in nodes:
                nodes[target] = target.split(".")[-1] + (".py" if target.startswith(("backend", "tools")) else "")
            if target != me and {"from": me, "to": target} not in edges:
                edges.append({"from": me, "to": target})
    if with_importers and module.startswith(("backend", "tools")):
        pattern = re.compile(rf"(?:from\s+{re.escape(module)}\s+import|import\s+{re.escape(module)}\b|"
                             rf"from\s+{re.escape(module.rsplit('.', 1)[0])}\s+import\s+[^\n]*\b{re.escape(path.stem)}\b)")
        for other in sorted((root / "backend").rglob("*.py")):
            if other == path or "tests" in other.parts or "__pycache__" in other.parts:
                continue
            try:
                if not pattern.search(other.read_text(encoding="utf-8", errors="replace")):
                    continue
                other_module = ".".join(other.resolve().relative_to(root.resolve()).with_suffix("").parts)
            except (OSError, ValueError):
                continue
            nodes.setdefault(other_module, other.name)
            edges.append({"from": other_module, "to": me})
            if len(nodes) >= MAX_GRAPH_NODES:
                break
    if not edges:
        return None
    return {"nodes": [{"id": k, "label": v, **({"focus": True} if k == me else {})} for k, v in nodes.items()],
            "edges": edges[:MAX_GRAPH_EDGES]}


class ProjectionService:
    """
    Verwaltet was auf dem Display-Screen gezeigt wird.
    Unterstützt: Bild, 3D-Modell, Sketch, Statistik/Chart,
                 Webseite/Screenshot, Karte, Code-Visualisierung, Text/Markdown
    """

    MIN_ADVANCE_SECONDS = 3.0   # nie schneller weiterschalten, auch wenn der aktuelle Inhalt schon lange steht

    def __init__(self, settings: dict, send_fn=None, has_display_fn=None, geocode_fn=None, screenshot_fn=None,
                 vault_path_fn=None, has_workspace_fn=None):
        settings = settings or {}
        self.enabled = bool(cfg_get(settings, "projection.enabled", True))
        self.auto = bool(cfg_get(settings, "projection.auto", True))
        self.online_lookups = bool(cfg_get(settings, "projection.online_lookups", True))
        self.advance_seconds = float(cfg_get(settings, "projection.queue_advance_seconds", 30) or 0)
        self.max_bytes = int(float(cfg_get(settings, "projection.max_file_mb", 25) or 25) * 1024 * 1024)
        self.timeout = float(cfg_get(settings, "projection.timeout_seconds", 12) or 12)
        self.stadia_key = str(cfg_get(settings, "projection.stadia_api_key", "") or "").strip()
        self.send_fn = send_fn
        self.has_display_fn = has_display_fn
        self.has_workspace_fn = has_workspace_fn
        self.geocode_fn = geocode_fn
        self.screenshot_fn = screenshot_fn
        self.vault_path_fn = vault_path_fn
        self.last_error: str | None = None
        self._lock = threading.RLock()
        self._current: dict | None = None
        self._queue: list[dict] = []
        self._shown_at = 0.0
        self._timer: threading.Timer | None = None

    # ------------------------------------------------------------------
    # Öffentliche API (Auftrag, Teil 1)
    # ------------------------------------------------------------------
    @staticmethod
    def _ask(fn) -> bool:
        try:
            return bool(fn and fn())
        except Exception:  # noqa: BLE001
            return False

    def display_connected(self) -> bool:
        """Nimmt jemand Projektionen an: das Display oder (seit Anhang E.6) der Workspace im HUD."""
        return self._ask(self.has_display_fn) or self._ask(self.has_workspace_fn)

    def workspace_only(self) -> bool:
        """Nur der Workspace im HUD hört zu, kein Display: Fremdinhalte (WORKSPACE_TYPES) gehen dann nicht."""
        return not self._ask(self.has_display_fn) and self._ask(self.has_workspace_fn)

    def where(self, english: bool = False) -> str:
        """Ortsangabe für Trinitys Satz („liegt auf dem Display“ / „im Workspace“)."""
        if self.workspace_only():
            return "in the workspace" if english else "im Workspace"
        return "on the display" if english else "auf dem Display"

    def project(self, content_type: str, data, title: str = "", caption: str = "", origin: str = "direct") -> dict | None:
        """Bereitet den Inhalt vor und zeigt ihn sofort (ersetzt den aktuellen). None + last_error, wenn nicht."""
        message = self.build(content_type, data, title, caption)
        if message is None:
            return None
        self._show(message)
        self._log(message, origin, queued=False)
        return message

    def queue_projection(self, content_type: str, data, title: str = "", caption: str = "",
                         origin: str = "direct") -> dict | None:
        """Hängt an die Warteschlange an. Läuft gerade nichts, wird der Inhalt sofort gezeigt."""
        message = self.build(content_type, data, title, caption)
        if message is None:
            return None
        with self._lock:
            show_now = self._current is None
            if not show_now:
                self._queue.append(message)
                self._restart_timer_locked(keep_running=True)
        if show_now:
            self._show(message)
        else:
            self._send_queue_state()
        self._log(message, origin, queued=not show_now)
        return message

    def clear(self) -> None:
        """Leert den Display-Screen (Stage-Modus Idle-State) und die Warteschlange."""
        with self._lock:
            self._current = None
            self._queue.clear()
            self._cancel_timer_locked()
        self._send({"type": "projection_clear"})
        self._send_queue_state()
        self_optimize.log_event("projection_clear")

    def get_queue(self) -> list[dict]:
        """Aktuelle Warteschlange (ohne die großen Inhalte): projection_id, content_type, title, caption."""
        with self._lock:
            return [self._summary(message) for message in self._queue]

    # ------------------------------------------------------------------
    # Bedienung aus dem Display (WS projection_next / _show / _remove)
    # ------------------------------------------------------------------
    def next(self) -> dict | None:
        with self._lock:
            message = self._queue.pop(0) if self._queue else None
        if message is None:
            self._send_queue_state()
            return None
        self._show(message)
        return message

    def show(self, projection_id: str) -> dict | None:
        with self._lock:
            message = next((m for m in self._queue if m["projection_id"] == projection_id), None)
            if message is not None:
                self._queue.remove(message)
        if message is None:
            return None
        self._show(message)
        return message

    def remove(self, projection_id: str) -> bool:
        with self._lock:
            before = len(self._queue)
            self._queue = [m for m in self._queue if m["projection_id"] != projection_id]
            removed = len(self._queue) != before
            if not self._queue:
                self._cancel_timer_locked()
        self._send_queue_state()
        return removed

    def current(self) -> dict | None:
        with self._lock:
            return self._current

    def snapshot_messages(self) -> list[dict]:
        """Für ein (neu) verbundenes Display: aktueller Inhalt + Warteschlange."""
        with self._lock:
            current = self._current
        return ([current] if current else []) + [self._queue_state()]

    def shutdown(self) -> None:
        with self._lock:
            self._cancel_timer_locked()

    # ------------------------------------------------------------------
    def _summary(self, message: dict) -> dict:
        return {key: message.get(key, "") for key in ("projection_id", "content_type", "title", "caption")}

    def _queue_state(self) -> dict:
        with self._lock:
            return {
                "type": "projection_queue",
                "items": [self._summary(message) for message in self._queue],
                "current": self._current["projection_id"] if self._current else None,
                "advance_seconds": self.advance_seconds,
            }

    def _send(self, message: dict) -> bool:
        if self.send_fn is None:
            return False
        try:
            return bool(self.send_fn(message))
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Projektion nicht gesendet: %s", exc)
            return False

    def _send_queue_state(self) -> None:
        self._send(self._queue_state())

    def _show(self, message: dict) -> None:
        with self._lock:
            self._current = message
            self._shown_at = time.monotonic()
            self._restart_timer_locked()
        self._send(message)
        self._send_queue_state()

    def _cancel_timer_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _restart_timer_locked(self, keep_running: bool = False) -> None:
        if keep_running and self._timer is not None and self._timer.is_alive():
            return
        self._cancel_timer_locked()
        if not self._queue or self.advance_seconds <= 0:
            return
        remaining = max(self.MIN_ADVANCE_SECONDS, self.advance_seconds - (time.monotonic() - self._shown_at))
        timer = threading.Timer(remaining, self._auto_advance)
        timer.daemon = True
        timer.name = "projection-advance"
        self._timer = timer
        timer.start()

    def _auto_advance(self) -> None:
        with self._lock:
            self._timer = None
            if not self._queue:
                return
        self.next()

    def _log(self, message: dict, origin: str, queued: bool) -> None:
        self_optimize.log_event(
            "projection", content_type=message["content_type"], title=message["title"][:120], origin=origin,
            queued=queued, projection_id=message["projection_id"], display=self.display_connected(),
        )

    # ------------------------------------------------------------------
    # Vorbereitung je Inhaltstyp
    # ------------------------------------------------------------------
    def build(self, content_type: str, data, title: str = "", caption: str = "") -> dict | None:
        """Die WS-Nachricht ohne sie zu senden (None + last_error, wenn der Inhalt nicht taugt)."""
        self.last_error = None
        if not self.enabled:
            self.last_error = "disabled"
            return None
        if content_type not in CONTENT_TYPES:
            self.last_error = "unknown_type"
            logger.warning("Unbekannter Projektions-Typ: %r", content_type)
            return None
        if content_type not in WORKSPACE_TYPES and self.workspace_only():   # E.6: vor jedem Netzabruf (Geocoding)
            self.last_error = "display_needed"
            return None
        try:
            prepared = getattr(self, f"_prepare_{content_type}")(data)
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein kaputter Inhalt darf nie etwas mitreißen
            logger.warning("Projektion (%s) nicht vorbereitet: %s", content_type, exc)
            self.last_error = self.last_error or "failed"
            return None
        if prepared is None:
            self.last_error = self.last_error or "invalid"
            return None
        return {
            "type": "projection",
            "content_type": content_type,
            "data": prepared,
            "title": str(title or "")[:200],
            "caption": str(caption or "")[:400],
            "projection_id": uuid.uuid4().hex,
            "timestamp": _now_iso(),
        }

    def _read_file(self, path: Path) -> bytes | None:
        try:
            if path.stat().st_size > self.max_bytes:
                self.last_error = "too_large"
                return None
            return path.read_bytes()
        except OSError as exc:
            logger.info("Datei %s nicht lesbar: %s", path, exc)
            self.last_error = "unreadable"
            return None

    def _vault(self) -> Path | None:
        try:
            vault = self.vault_path_fn() if self.vault_path_fn else None
        except Exception:  # noqa: BLE001
            vault = None
        return Path(vault) if vault else None

    def search_roots(self) -> list[Path]:
        home = Path.home()
        roots = [PROJECT_ROOT / "outputs", PROJECT_ROOT, self._vault(), home / "Desktop", home / "Downloads",
                 home / "Documents", home / "Pictures", home / "Videos"]
        return [root for root in roots if root is not None and root.is_dir()]

    def resolve_file(self, raw, extensions, restricted: bool = False) -> Path | None:
        """Pfad aus einem Befehl oder Builder-Knoten. Absolute Pfade direkt, sonst in den Suchordnern (Projekt,
        outputs, Vault, Desktop, Downloads, Dokumente, Bilder, Videos — je bis eine Ebene tief). `restricted`
        (Builder-Klick über den WebSocket): nur Projekt und Vault, nie Schlüssel/Git/Pakete."""
        text = str(raw or "").strip().strip("\"'")
        if not text:
            return None
        if text.lower().startswith("file:"):
            parsed = urllib.parse.urlsplit(text)
            if parsed.netloc not in ("", "localhost"):
                self.last_error = "not_allowed"
                return None
            text = urllib.parse.unquote(parsed.path)
            if re.match(r"^/[A-Za-z]:", text):
                text = text[1:]
        if not is_local_path(text):
            self.last_error = "not_allowed"
            return None
        name = Path(text)
        candidates = [name] if name.is_absolute() else []
        roots = [PROJECT_ROOT, self._vault()] if restricted else self.search_roots()
        roots = [root for root in roots if root is not None]
        if not name.is_absolute():
            for root in roots:
                candidates.append(root / name)
            if not restricted and len(name.parts) == 1:
                for root in roots:
                    try:
                        candidates.extend(child / name.name for child in root.iterdir() if child.is_dir())
                    except OSError:
                        continue
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if not resolved.is_file() or resolved.suffix.lower() not in extensions:
                continue
            if restricted:
                inside = [root for root in roots if root.resolve() == resolved or root.resolve() in resolved.parents]
                if not inside or any(part in _BLOCKED_PARTS for part in resolved.parts) \
                        or _BLOCKED_NAMES.match(resolved.name):
                    self.last_error = "not_allowed"
                    return None
            return resolved
        self.last_error = self.last_error or "not_found"
        return None

    def _image_from_bytes(self, data: bytes) -> str | None:
        if len(data) > self.max_bytes:          # gilt auch für Base64/Data-URLs, nicht nur für Dateien
            self.last_error = "too_large"
            return None
        mime = sniff_image(data)
        if mime is None:
            self.last_error = "not_an_image"
            return None
        if mime == "image/svg+xml":
            svg = sanitize_svg(data.decode("utf-8", "replace"))
            if svg is None:
                self.last_error = "invalid_svg"
                return None
            data = svg.encode("utf-8")
        return _data_url(mime, data)

    def _prepare_image(self, data) -> str | None:
        if isinstance(data, dict):
            data = data.get("data_url") or data.get("src") or data.get("path") or data.get("bytes")
        if isinstance(data, (bytes, bytearray)):
            return self._image_from_bytes(bytes(data))
        text = str(data or "").strip()
        match = re.match(r"^data:image/[\w.+-]+;base64,([A-Za-z0-9+/=\s]+)$", text)
        if match:
            return self._image_from_bytes(base64.b64decode(match.group(1), validate=False))
        if re.match(r"^https?://", text, re.I):
            # Bilder kommen als Bytes, Data-URL oder Datei — nie als beliebige Adresse (das wäre ein Weg ins Heimnetz;
            # Wikipedia-Bilder lädt WebSearchService von festen Wikimedia-Hosts)
            self.last_error = "not_allowed"
            return None
        if len(text) > 200 and re.fullmatch(r"[A-Za-z0-9+/=\s]+", text):
            return self._image_from_bytes(base64.b64decode(text, validate=False))
        path = self.resolve_file(text, IMAGE_TYPES)
        raw = self._read_file(path) if path else None
        return self._image_from_bytes(raw) if raw else None

    def capture_screenshot(self, url: str) -> bytes | None:
        """Webseiten-Screenshot über Playwright (eigene, kurzlebige Browser-Instanz — der Recherche-Browser bleibt
        unberührt); läuft nie im Event-Loop-Thread (Playwright sync API). Nur öffentliche Ziele — geprüft nach der
        Namensauflösung, für JEDE Anfrage der Seite (eine fremde Seite könnte sonst Router oder Dashboard im Heimnetz
        ansprechen) und für die Adresse, auf der die Seite nach Weiterleitungen landet (Playwright reicht
        Weiterleitungen nicht an den Filter durch)."""
        if not self.online_lookups:
            self.last_error = "offline"
            return None
        if not public_target(url):
            self.last_error = "not_allowed"
            return None
        if self.screenshot_fn is not None:
            return self.screenshot_fn(url)
        from backend.services.web_browser_service import PublicOnlyProxy, WebBrowserService

        verdicts: dict[str, bool] = {}

        def allowed(request_url: str) -> bool:
            if not request_url.lower().startswith(("http://", "https://")):
                return request_url.lower().startswith(("data:", "blob:"))
            host = urllib.parse.urlparse(request_url).hostname or ""
            if host not in verdicts:
                verdicts[host] = public_target(request_url)
            return verdicts[host]

        # Der Proxy ist die eigentliche Sperre (jede Verbindung, an die geprüfte Adresse gebunden); der Filter bricht
        # Fremdes schon im Browser ab, die Endadresse wird nach Weiterleitungen noch einmal geprüft.
        proxy = PublicOnlyProxy(timeout=self.timeout)
        browser = WebBrowserService(headless=True, timeout_ms=int(self.timeout * 1000) + 8000, request_filter=allowed,
                                    proxy_server=proxy.server)
        try:
            if not browser.navigate(url):
                self.last_error = browser.last_error or "navigate_failed"
                return None
            if not allowed(browser.current_url() or url):
                self.last_error = "not_allowed"
                return None
            return browser.screenshot()
        finally:
            browser.close()
            proxy.close()

    def _prepare_screenshot(self, data) -> dict | None:
        url = data.get("url", "") if isinstance(data, dict) else str(data or "").strip()
        if isinstance(data, dict) and data.get("image"):
            image = self._prepare_image(data["image"])
            return {"image": image, "url": str(url)[:500]} if image else None
        if re.match(r"^[\w-]+(\.[\w-]+)+(/\S*)?$", url) and not Path(url).suffix.lower() in IMAGE_TYPES:
            url = "https://" + url
        if re.match(r"^https?://", url, re.I):
            png = self.capture_screenshot(url)
            if not png:
                self.last_error = self.last_error or "screenshot_failed"
                return None
            image = self._image_from_bytes(png)
            return {"image": image, "url": url[:500]} if image else None
        image = self._prepare_image(url)
        return {"image": image, "url": url[:500]} if image else None

    def find_sketchfab_model(self, query: str) -> dict | None:
        """Erstes einbettbares Sketchfab-Modell zur Suche (öffentliche Such-API, kein Schlüssel). Angezeigt wird es
        im Sketchfab-Viewer per iframe — ein Download des GLB bräuchte ein Konto."""
        if self.workspace_only():   # E.6: der fremde Viewer läuft nur isoliert im Display
            self.last_error = "display_needed"
            return None
        if not self.online_lookups or not str(query or "").strip():
            self.last_error = "offline" if not self.online_lookups else "empty"
            return None
        try:
            resp = requests.get(SKETCHFAB_SEARCH_URL, params={"type": "models", "q": query[:120], "count": 8},
                                timeout=self.timeout, headers={"User-Agent": "Trinity/1.0 (persoenlicher Assistent)"})
            resp.raise_for_status()
            results = resp.json().get("results", [])
        except (requests.RequestException, ValueError) as exc:
            logger.info("Sketchfab-Suche fehlgeschlagen: %s", exc)
            self.last_error = "network"
            return None
        for hit in results:
            uid = str(hit.get("uid", ""))
            if not re.fullmatch(r"[0-9a-f]{32}", uid) or hit.get("isAgeRestricted"):
                continue
            license_info = hit.get("license")
            return {
                "embed_url": f"https://sketchfab.com/models/{uid}/embed?autostart=1&ui_theme=dark&ui_infos=0",
                "name": str(hit.get("name", ""))[:120],
                "author": str((hit.get("user") or {}).get("displayName") or (hit.get("user") or {}).get("username")
                              or "")[:80],
                "license": str(license_info.get("label", "") if isinstance(license_info, dict) else license_info or "")[:60],
                "page_url": f"https://sketchfab.com/3d-models/{uid}",
            }
        self.last_error = "not_found"
        return None

    def _prepare_model_3d(self, data) -> dict | None:
        if isinstance(data, dict) and data.get("embed_url"):
            url = str(data["embed_url"])
            if self.workspace_only():
                self.last_error = "display_needed"
                return None
            if not SKETCHFAB_EMBED_RE.match(url):
                self.last_error = "not_allowed"
                return None
            return {key: str(data.get(key, ""))[:200] for key in ("embed_url", "name", "author", "license", "page_url")}
        if isinstance(data, dict):
            data = data.get("path") or data.get("data")
        text = str(data or "").strip()
        if len(text) > 300 and re.fullmatch(r"[A-Za-z0-9+/=\s]+", text):
            if len(text) * 3 // 4 > self.max_bytes:
                self.last_error = "too_large"
                return None
            raw = base64.b64decode(text, validate=False)
            name, suffix = "modell.glb", ".glb"
        else:
            path = self.resolve_file(text, MODEL_EXTENSIONS)
            raw = self._read_file(path) if path else None
            name, suffix = (path.name, path.suffix.lower()) if path else ("", "")
        if not raw:
            return None
        if suffix == ".glb" or raw[:4] == b"glTF":
            if raw[:4] != b"glTF":
                self.last_error = "invalid_model"
                return None
            return {"format": "glb", "data": base64.b64encode(raw).decode("ascii"), "name": name}
        try:
            gltf = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self.last_error = "invalid_model"
            return None
        uris = [item.get("uri", "") for key in ("buffers", "images") for item in gltf.get(key, []) if item.get("uri")]
        if any(not uri.startswith("data:") for uri in uris):
            # externe .bin/.png-Dateien kann das Display aus einer Nachricht nicht nachladen
            self.last_error = "gltf_external"
            return None
        return {"format": "gltf", "data": base64.b64encode(raw).decode("ascii"), "name": name}

    def _prepare_sketch(self, data) -> str | None:
        text = str(data or "")
        if "<svg" not in text.lower():
            path = self.resolve_file(text, {".svg"})
            raw = self._read_file(path) if path else None
            text = raw.decode("utf-8", "replace") if raw else ""
        svg = sanitize_svg(text)
        if svg is None:
            self.last_error = self.last_error or "invalid_svg"
        return svg

    def _prepare_chart(self, data) -> dict | None:
        if isinstance(data, (list, tuple)):
            data = chart_spec(list(data))
        spec = validate_vega_lite(data)
        if spec is None:
            self.last_error = "invalid_chart"
        return spec

    def map_tiles(self) -> dict:
        if self.stadia_key:
            return {"url": f"{STADIA_DARK_TILES}?api_key={urllib.parse.quote(self.stadia_key)}", "dark_filter": False,
                    "attribution": "© Stadia Maps © OpenMapTiles © OpenStreetMap-Mitwirkende"}
        # Ohne Schlüssel liefert Stadia 401 (gemessen 2026-10-29) — dann OSM, im Display dunkel eingefärbt
        return {"url": OSM_TILES, "dark_filter": True, "attribution": "© OpenStreetMap-Mitwirkende"}

    def geocode(self, name: str) -> dict | None:
        if not self.online_lookups or self.geocode_fn is None:
            self.last_error = "offline" if not self.online_lookups else "no_geocoder"
            return None
        try:
            place = self.geocode_fn(name)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.info("Geocoding fehlgeschlagen: %s", exc)
            place = None
        if not place:
            self.last_error = "unknown_place"
            return None
        label = ", ".join(str(part) for part in (place.get("name"), place.get("country")) if part)
        return {"lat": place.get("latitude"), "lon": place.get("longitude"), "zoom": 11, "label": label or name}

    def _prepare_map(self, data) -> dict | None:
        if isinstance(data, str):
            data = self.geocode(data)
            if data is None:
                return None
        if not isinstance(data, dict):
            return None
        try:
            lat = float(data.get("lat", data.get("latitude")))
            lon = float(data.get("lon", data.get("longitude")))
            zoom = int(data.get("zoom", 11) or 11)
        except (TypeError, ValueError):
            self.last_error = "invalid_map"
            return None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            self.last_error = "invalid_map"
            return None
        return {"lat": lat, "lon": lon, "zoom": max(1, min(18, zoom)), "label": str(data.get("label", ""))[:120],
                "tiles": self.map_tiles()}

    def _prepare_code_graph(self, data) -> dict | None:
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                data = parse_dot(data)
        if isinstance(data, list):
            data = {"edges": [{"from": a, "to": b} for a, b in data if a and b]}
        if not isinstance(data, dict):
            self.last_error = "invalid_graph"
            return None
        nodes: dict[str, dict] = {}
        for node in data.get("nodes", []) or []:
            if isinstance(node, dict) and str(node.get("id", "")).strip():
                node_id = str(node["id"])[:120]
                nodes[node_id] = {"id": node_id, "label": str(node.get("label") or node_id)[:60],
                                  **({"focus": True} if node.get("focus") else {})}
        edges = []
        for edge in data.get("edges", []) or []:
            if not isinstance(edge, dict):
                continue
            a, b = str(edge.get("from", ""))[:120], str(edge.get("to", ""))[:120]
            if not a or not b:
                continue
            for node_id in (a, b):
                nodes.setdefault(node_id, {"id": node_id, "label": node_id[:60]})
            edges.append({"from": a, "to": b})
        if not nodes:
            self.last_error = "invalid_graph"
            return None
        keep = list(nodes)[:MAX_GRAPH_NODES]
        keep_set = set(keep)
        return {"nodes": [nodes[k] for k in keep],
                "edges": [e for e in edges if e["from"] in keep_set and e["to"] in keep_set][:MAX_GRAPH_EDGES]}

    def _prepare_markdown(self, data) -> str | None:
        """Nur Text. Dateien kommen ausschließlich über project_node (eingeschränkt auf Projekt/Vault, nie Schlüssel)
        — eine Modellantwort „config/settings.json“ wäre sonst als Datei gelesen worden (Sicherheitsprüfung
        2026-10-29)."""
        text = str(data.get("text", "") if isinstance(data, dict) else data or "")
        if not text.strip():
            self.last_error = "empty"
            return None
        return text[:MAX_MARKDOWN_CHARS]

    def file_markdown(self, path: Path) -> str | None:
        raw = self._read_file(path)
        if raw is None:
            return None
        text = raw.decode("utf-8", "replace").replace("\r\n", "\n")[:MAX_MARKDOWN_CHARS]
        language = TEXT_LANGUAGES.get(path.suffix.lower(), "")
        if language is None:
            return text
        fence = "````" if "```" in text else "```"
        return f"# {path.name}\n\n{fence}{language}\n{text}\n{fence}\n"

    def _prepare_video(self, data) -> dict | None:
        text = str(data.get("src", "") if isinstance(data, dict) else data or "").strip()
        if re.match(r"^https://\S+$", text, re.I):
            if Path(urllib.parse.urlparse(text).path).suffix.lower() not in VIDEO_TYPES:
                self.last_error = "not_a_video"
                return None
            return {"src": text, "kind": "url"}
        path = self.resolve_file(text, VIDEO_TYPES)
        if path is None:
            return None
        if path.stat().st_size <= 0:
            self.last_error = "empty"
            return None
        return {"src": path.as_uri(), "kind": "file", "name": path.name}

    # ------------------------------------------------------------------
    # Builder-Knoten (Auftrag, Teil 6) — WS {type: "project_node", node_id, node_type, node_path}
    # ------------------------------------------------------------------
    def project_node(self, node_id: str, node_type: str = "", node_path: str = "", label: str = "") -> dict | None:
        """Lädt zum angeklickten Knoten den passenden Inhalt und projiziert ihn: Python-Datei -> Inhalt als
        Markdown + Abhängigkeitsgraph (Warteschlange), Dienst/Agent/Modell -> Statistik von heute als Chart,
        Vault-Knoten -> Notiz als Markdown, Bild/Video/3D-Datei -> direkt."""
        node_id, node_type, node_path = str(node_id or ""), str(node_type or ""), str(node_path or "")
        label = str(label or node_id)
        vault = self._vault()
        if node_id.startswith("vault:") or node_type in ("note", "folder") or node_id == "vault_root" \
                or node_id == "memory_vault":
            return self._project_vault_node(node_id, node_type, vault)
        if node_path or node_type == "file":
            return self._project_file_node(node_path or node_id)
        if node_type in ("service", "agent", "model", "store") or node_id:
            stats = self.service_stats(node_id, node_type, label)
            if stats is None:
                return None
            return self.project("chart", stats["spec"], title=stats["title"], caption=stats["caption"],
                                origin="builder")
        self.last_error = "unknown_node"
        return None

    def _project_file_node(self, raw_path: str) -> dict | None:
        allowed = set(IMAGE_TYPES) | set(MODEL_EXTENSIONS) | set(VIDEO_TYPES) | set(TEXT_LANGUAGES)
        path = self.resolve_file(raw_path, allowed, restricted=True)
        if path is None:
            return None
        suffix = path.suffix.lower()
        title = path.name
        if suffix in IMAGE_TYPES:
            return self.project("image", str(path), title=title, origin="builder")
        if suffix in MODEL_EXTENSIONS:
            return self.project("model_3d", str(path), title=title, origin="builder")
        if suffix in VIDEO_TYPES:
            return self.project("video", str(path), title=title, origin="builder")
        markdown = self.file_markdown(path)
        if markdown is None:
            return None
        rel = self._relative(path)
        shown = self.project("markdown", markdown, title=title, caption=rel, origin="builder")
        if shown is not None and suffix == ".py":
            graph = python_dependencies(path)
            if graph:
                self.queue_projection("code_graph", graph, title=f"Abhängigkeiten: {path.name}",
                                      caption="links: wer sie importiert · rechts: was sie importiert",
                                      origin="builder")
        return shown

    def _project_vault_node(self, node_id: str, node_type: str, vault: Path | None) -> dict | None:
        if vault is None or not vault.is_dir():
            self.last_error = "no_vault"
            return None
        rel = node_id[len("vault:"):] if node_id.startswith("vault:") else ""
        if rel and (not is_local_path(rel) or PureWindowsPath(rel.replace("/", "\\")).drive):
            self.last_error = "not_allowed"   # nur relativ zum Vault — nie ein eigenes Laufwerk oder Netzwerkpfad
            return None
        target = (vault / rel).resolve() if rel else vault.resolve()
        if target != vault.resolve() and vault.resolve() not in target.parents:
            self.last_error = "not_allowed"
            return None
        if target.is_file() and target.suffix.lower() == ".md":
            raw = self._read_file(target)
            if raw is None:
                return None
            return self.project("markdown", raw.decode("utf-8", "replace").replace("\r\n", "\n"), title=target.name,
                                caption=f"Vault · {rel}", origin="builder")
        if target.is_dir():
            lines = [f"# {target.name if rel else 'Obsidian Vault'}", ""]
            try:
                entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            except OSError:
                entries = []
            for entry in entries[:200]:
                if entry.name.startswith(".") or entry.name == "rag_index":
                    continue
                if entry.is_dir():
                    count = sum(1 for _ in entry.glob("*.md"))
                    lines.append(f"- **{entry.name}/** — {count} Notiz{'en' if count != 1 else ''}")
                elif entry.suffix.lower() == ".md":
                    lines.append(f"- {entry.stem}")
            return self.project("markdown", "\n".join(lines), title=target.name if rel else "Vault",
                                caption="Vault-Übersicht", origin="builder")
        self.last_error = "not_found"
        return None

    @staticmethod
    def _relative(path: Path) -> str:
        try:
            return str(path.relative_to(PROJECT_ROOT)).replace("\\", "/")
        except ValueError:
            return path.name

    # ------------------------------------------------------------------
    # Dienst-Statistik aus logs/ (Aufrufe heute je Stunde, Ø Latenz, letzter Fehler)
    # ------------------------------------------------------------------
    _LOGGER_NAMES = {
        "wake_word_service": "trinity.wake_word", "decision_engine": "trinity.decisions",
        "self_dev": "trinity.self_dev_orchestrator", "voice_loop": "trinity.main", "game_mode": "trinity.game_mode",
        "memory_vault": "trinity.memory_service", "telegram_service": "trinity.telegram_service",
        "fugu_router": "trinity.fugu_router", "fugu_coordinator": "trinity.fugu_coordinator",
    }

    @staticmethod
    def _local_time(timestamp) -> datetime | None:
        try:
            moment = datetime.fromisoformat(str(timestamp).replace("Z", "+00:00"))
        except ValueError:
            return None
        return moment.astimezone() if moment.tzinfo else moment

    @staticmethod
    def _read_json_list(path: Path) -> list:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return data if isinstance(data, list) else []

    def service_stats(self, node_id: str, node_type: str = "", label: str = "") -> dict | None:
        from backend.services import logger as trinity_logger
        from backend.services import token_log

        today = datetime.now().astimezone().date()
        hours: list[int] = []
        latencies: list[float] = []
        source_note = "Log-Zeilen"

        def add(timestamp) -> None:
            moment = self._local_time(timestamp)
            if moment is not None and moment.date() == today:
                hours.append(moment.hour)

        interactions = self._read_json_list(self_optimize.INTERACTIONS_PATH)
        llm_nodes = {"model_router", "local_llm_service", "llm_service"}
        if node_type == "model" or node_id in llm_nodes:
            source_note = "Modellaufrufe (tokens.json)"
            for entry in self._read_json_list(token_log.TOKENS_PATH):
                source = str(entry.get("source", ""))
                hit = (node_id == "model_router" or (node_id == "local_llm_service" and source.startswith("ollama-"))
                       or (node_id == "llm_service" and source == "claude")
                       or (node_type == "model" and (source == f"ollama-{node_id}" or entry.get("model") == node_id)))
                if hit:
                    add(entry.get("timestamp"))
            for entry in interactions:
                routing = (entry.get("meta") or {}).get("routing") if isinstance(entry.get("meta"), dict) else None
                if entry.get("type") == "interaction" and isinstance(routing, dict) and routing.get("latency_ms"):
                    if node_type != "model" or routing.get("model") == node_id:
                        moment = self._local_time(entry.get("timestamp"))
                        if moment is not None and moment.date() == today:
                            latencies.append(float(routing["latency_ms"]))
                if entry.get("type") == "cloud_call" and node_id in ("model_router", "llm_service") \
                        and entry.get("latency_ms"):
                    moment = self._local_time(entry.get("timestamp"))
                    if moment is not None and moment.date() == today:
                        latencies.append(float(entry["latency_ms"]))
        else:
            states = {"voice_loop": "listening", "tts_service": "speaking", "stt_service": "thinking"}
            types = {"orchestrator": ("interaction",), "decision_engine": ("intent_override", "decision"),
                     "fugu_router": ("fugu_eval",), "fugu_coordinator": ("fugu_eval",),
                     "self_dev": ("self_dev", "self_dev_cycle"), "budget_guard": ("budget_warning",)}
            if node_id in states:
                source_note = f"Zustandswechsel „{states[node_id]}“"
                for entry in interactions:
                    if entry.get("type") == "state_transition" and entry.get("state") == states[node_id]:
                        add(entry.get("timestamp"))
            elif node_id in types:
                source_note = "Einträge in interactions.json"
                for entry in interactions:
                    if entry.get("type") in types[node_id]:
                        add(entry.get("timestamp"))
                        if entry.get("latency_ms"):
                            latencies.append(float(entry["latency_ms"]))
        logger_name = self._LOGGER_NAMES.get(node_id, f"trinity.{node_id}")
        errors: list[str] = []
        log_hours: list[int] = []
        log_path = Path(trinity_logger.LOG_DIR) / "trinity.log"
        try:
            with open(log_path, encoding="utf-8", errors="replace") as handle:
                prefix = today.isoformat()
                for line in handle:
                    if not line.startswith(prefix) or f"] {logger_name}:" not in line:
                        continue
                    try:
                        log_hours.append(int(line[11:13]))
                    except ValueError:
                        pass
                    if "[ERROR]" in line or "[WARNING]" in line:
                        errors.append(line.strip())
        except OSError:
            pass
        if not hours:
            hours = log_hours
            source_note = "Log-Zeilen (trinity.log)"
        now_hour = datetime.now().hour
        # mindestens die letzten sechs Stunden, nie über die aktuelle hinaus (Live-Test: „24:00“ um 23 Uhr)
        first = min(min(hours) if hours else now_hour, max(0, now_hour - 5))
        counts = [(f"{h:02d}:00", float(hours.count(h))) for h in range(first, now_hour + 1)]
        if len(counts) < 2:                  # kurz nach Mitternacht: eine leere zweite Stunde, sonst kein Diagramm
            counts.append(("01:00", 0.0))
        name = label or node_id
        spec = chart_spec(counts, title="", unit="Aufrufe")
        if spec is None:
            self.last_error = "no_data"
            return None
        spec["encoding"]["x"]["title"] = "Uhrzeit (heute)"
        spec["encoding"]["y"]["axis"] = {"tickMinStep": 1, "format": "d"}   # Aufrufe sind ganze Zahlen
        parts = [f"{len(hours)} Aufrufe heute ({source_note})"]
        parts.append(f"Ø Latenz {sum(latencies) / len(latencies):.0f} ms" if latencies else "Ø Latenz: nicht im Log")
        if errors:
            last = errors[-1]
            parts.append(f"letzter Fehler {last[11:16]}: {last.split(': ', 1)[-1][:140]} ({len(errors)} heute)")
        else:
            parts.append("keine Fehler heute")
        return {"spec": spec, "title": f"{name} — Aufrufe heute", "caption": " · ".join(parts)}

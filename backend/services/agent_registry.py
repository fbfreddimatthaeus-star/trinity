"""Agentenverwaltung (Zieldatei 27.3, 28.1, PE-2).

Jeder Agent hat einen Vertrag: Zweck, Fähigkeiten, erlaubte Modelle, Werkzeuge, Gedächtnisbereiche, Stufen,
Grenzen, Wiederholungen, nötige Freigaben, Ein- und Ausgabeformat, Abnahmekriterien. Was ein Agent wirklich
darf, entscheidet die Policy Engine (`policy_engine.decide` mit dem Vertrag) — nicht der Agent, nicht ein Modell.

- Eigene Agenten liegen in settings.json unter `agents.custom` (Konfiguration, kein Gedächtnis-Inhalt).
- Eingebaute Agenten werden aus Code und Einstellungen abgeleitet und sind nur lesbar.
- Ändern, Duplizieren, Importieren und Wiederherstellen darf nur der Nutzer (Stufe Verwalten): ein Agent kann
  seine eigenen Berechtigungen nie erweitern (28.1).
- Eigene Agenten laufen auf Knopfdruck oder nach ihrem Zeitplan (`agent_runner`, Schritt 20). Ihr Vertrag gilt
  für jede Anfrage, die als dieser Agent an die Policy Engine geht; "Testen" zeigt, was sie erlaubt.
- Feste Abnahme (`checks`, Schritt 23, 28.4): Regeln zu Länge, Wörtern und JSON, die Trinity nach jedem Lauf selbst
  prüft (`accept`). Sie prüfen die Form einer Antwort, nicht ob sie stimmt.
"""
from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable
from datetime import datetime, timezone

from backend.services import policy_engine as pe
from backend.services.config import get as cfg_get

STATUSES = ("active", "paused", "disabled")
STATUS_LABELS = {"active": "aktiv", "paused": "pausiert", "disabled": "abgeschaltet"}
AGENT_LEVELS = tuple(level for level in pe.LEVELS if level not in pe.USER_ONLY_LEVELS)
TOOLS = {
    "web_search": "Websuche", "web_fetch": "Webseite lesen", "vault_search": "Gedächtnis durchsuchen",
    "file_read": "Dateien lesen (Settings → Dateizugriff)", "file_write": "Dateien ändern (mit Rückfrage)",
    "telegram_send": "Telegram-Nachricht senden", "browser": "Browser steuern", "windows": "Programme öffnen",
}
LOCAL_MODELS = ("ollama/qwen2.5:7b", "ollama/llama3.1:8b")
MEMORY_MODES = ("read", "write")
MAX_HISTORY = 10
_MODEL = re.compile(r"^[a-z0-9_-]{2,30}/[A-Za-z0-9_.:/-]{1,80}$")
DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_TEXT_LIMIT = 300

# Eingebaute Agenten — Beschreibung des Ist-Stands, nur lesbar. Status aus dem Feature-Schalter (Regel 9).
# "cloud": der Agent darf jeden Cloud-Anbieter rufen, aber nur durch die Datenschleuse — sie entscheidet weiter,
# was wohin darf (S1.6). Der Vertrag macht den Agenten sichtbar und sperrt ihn, wenn er aus ist (Schritt 19).
_BUILTIN = (
    {"id": "trinity", "name": "Trinity", "role": "Orchestrator", "flag": None,
     "goal": "Gespräch führen, Absicht erkennen, Aufgaben an die passenden Agenten geben.",
     "capabilities": ["Gespräch", "Absicht erkennen", "Gedächtnis nutzen"], "models": list(LOCAL_MODELS),
     "tools": ["vault_search", "windows", "browser"], "levels": ["read", "task_write", "delegate", "tool_run"],
     "memory_areas": {"Fakten": "read", "Sessions": "write", "Projekte": "read", "Entscheidungen": "read",
                      "FAQs": "read"}},
    {"id": "research", "name": "Recherche", "role": "Web-Recherche", "flag": "web_research.enabled",
     "goal": "Fragen im Netz recherchieren und mit Quellen berichten.", "capabilities": ["Websuche", "Bericht"],
     "models": list(LOCAL_MODELS), "tools": ["web_search", "web_fetch"], "levels": ["read", "task_write", "external"],
     "memory_areas": {"research": "write"}, "cloud": True, "contexts": ["personal", "work"]},  # Work-Workflows
    {"id": "learn", "name": "Lernen", "role": "Lern-Modus", "flag": "learn.enabled",
     "goal": "Ein Thema lernen und als Notiz ablegen.", "capabilities": ["Lernen", "Zusammenfassen"],
     "models": list(LOCAL_MODELS), "tools": ["web_search", "web_fetch"], "levels": ["read", "task_write", "external"],
     "memory_areas": {"research": "write", "Skills": "write"}, "cloud": True},
    {"id": "goals", "name": "Ziele", "role": "Ziel-Verfolgung", "flag": "goal_engine.enabled",
     "goal": "Ziele in Schritte zerlegen und verfolgen.", "capabilities": ["Planen", "Erinnern"],
     "models": list(LOCAL_MODELS), "tools": ["vault_search"], "levels": ["read", "task_write", "delegate", "external"],
     "memory_areas": {"Ziele": "write", "Projekte": "read"}, "cloud": True},
    {"id": "code", "name": "Coding-Agent", "role": "Code in freigegebenen Ordnern", "flag": "code_agent.enabled",
     "goal": "Code lesen und mit Rückfrage ändern.", "capabilities": ["Code lesen", "Code ändern", "Tests"],
     "models": list(LOCAL_MODELS), "tools": ["file_read", "file_write"],
     "levels": ["read", "tool_run", "data_change", "external"], "memory_areas": {}, "approvals": ["data_change"],
     "cloud": True},
    {"id": "self_dev", "name": "Selbstentwicklung", "role": "Trinity verbessert sich (Sandkasten)",
     "flag": "self_dev.enabled", "goal": "Vorschläge im Sandkasten bauen, prüfen und zur Genehmigung vorlegen.",
     "capabilities": ["Code-Vorschlag", "Tests"], "models": list(LOCAL_MODELS), "tools": ["file_read"],
     "levels": ["read", "task_write", "tool_run", "data_change", "external"], "memory_areas": {},
     # Die Freigabe für außen ist der Befehl „Selbstentwicklung“ selbst (Vorschlag, Sandkasten, Genehmigung)
     "approvals": ["data_change"], "cloud": True},
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _text(value, limit: int = _TEXT_LIMIT) -> str:
    return " ".join(str(value or "").split())[:limit]


def _slug(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
                  .replace("ß", "ss")).strip("-")
    return slug[:40] or "agent"


def enabled(settings: dict | None) -> bool:
    return bool(cfg_get(settings or {}, "agents.enabled", True))


def memory_area_names() -> list[str]:
    from backend.services import memory_explorer as mx

    names = set(mx.KIND) | set(mx.ORIGIN) | set(mx.FUNCTION_FOLDERS) | set(mx.DELETABLE)
    return sorted(names - {mx.ROOT})


def builtin_agents(settings: dict | None) -> list[dict]:
    out = []
    for spec in _BUILTIN:
        agent = {k: copy.deepcopy(v) for k, v in spec.items() if k not in ("flag", "cloud")}
        if spec.get("cloud"):
            agent["models"] += _cloud_models()
        on = spec["flag"] is None or bool(cfg_get(settings or {}, spec["flag"], True))
        agent.update(status="active" if on else "disabled", builtin=True, origin="eingebaut", owner="Trinity",
                     version=1, contexts=list(spec.get("contexts", ["personal"])),
                     approvals=spec.get("approvals", []), retries=0,
                     limits={"cost_eur_per_day": 0, "runtime_min": 0}, input_format="", output_format="",
                     acceptance="", history=[])
        out.append(agent)
    # Spezialisten der Ziel-Architektur: je eingeschaltete Rolle ein Agent, der nur sein Modell nach außen ruft
    roles = cfg_get(settings or {}, "specialists.roles", {}) or {}
    master = bool(cfg_get(settings or {}, "specialists.enabled", False))
    from backend.services.cloud_llm_service import current_model
    from backend.services.specialists import ROLES

    for role_id, role in ROLES.items():
        conf = roles.get(role_id) if isinstance(roles.get(role_id), dict) else {}
        provider = str(conf.get("provider") or role["provider"])
        model = str(conf.get("model") or "").strip()
        out.append({
            "id": f"specialist-{role_id}", "name": f"Spezialist {role_id}", "role": role["label"],
            "goal": role["label"], "capabilities": [role["label"]], "builtin": True, "origin": "eingebaut",
            "owner": "Trinity", "version": 1, "status": "active" if master and conf.get("enabled") else "disabled",
            # ohne festes Modell wählt die Rolle aus der Liste des Anbieters: dann jedes Modell dieses Anbieters
            "models": [f"{provider}/{current_model(provider, model)}"] if model else [f"{provider}/*"], "tools": [],
            "levels": ["read", "external"],
            "memory_areas": {}, "contexts": ["personal"], "approvals": [], "retries": 0,
            "limits": {"cost_eur_per_day": 0, "runtime_min": 0}, "input_format": "", "output_format": "",
            "acceptance": "", "history": [],
        })
    return out


def _cloud_models() -> list[str]:
    from backend.services.cloud_llm_service import PROVIDERS

    return [f"{provider}/*" for provider in PROVIDERS]


def custom_agents(settings: dict | None) -> list[dict]:
    raw = cfg_get(settings or {}, "agents.custom", []) or []
    return [copy.deepcopy(a) for a in raw if isinstance(a, dict) and isinstance(a.get("id"), str)]


def all_agents(settings: dict | None) -> list[dict]:
    return builtin_agents(settings) + custom_agents(settings)


def find(settings: dict | None, agent_id: str) -> dict | None:
    return next((a for a in all_agents(settings) if a.get("id") == agent_id), None)


# Quelle der aktuellen Einstellungen für Verträge zur Laufzeit. Nur main_async setzt sie (load_settings), damit ein
# Schalter ohne Neustart gilt. Tests setzen sie nie und lesen so nie die echte settings.json.
_settings_source: Callable[[], dict] | None = None


def set_settings_source(fn: Callable[[], dict] | None) -> None:
    global _settings_source
    _settings_source = fn


def contract(settings: dict | None, agent_id: str) -> dict | None:
    """Vertrag für die Policy Engine: aus den aktuellen Einstellungen, sonst aus `settings` (Momentaufnahme)."""
    current = settings
    if _settings_source is not None:
        try:
            fresh = _settings_source()
            current = fresh if isinstance(fresh, dict) else settings
        except Exception:  # noqa: BLE001 — unlesbare Einstellungen: die Momentaufnahme gilt
            current = settings
    return find(current, agent_id)


def catalog(settings: dict | None) -> dict:
    models = list(LOCAL_MODELS)
    for agent in builtin_agents(settings):
        models += [m for m in agent["models"] if m not in models and not m.endswith("/*")]
    return {"levels": [{"id": lv, "label": pe.LEVEL_LABELS[lv]} for lv in AGENT_LEVELS],
            "tools": [{"id": k, "label": v} for k, v in TOOLS.items()], "memory_areas": memory_area_names(),
            "models": models, "contexts": list(pe.CONTEXTS), "statuses": list(STATUSES)}


def validate(data) -> tuple[dict | None, str]:
    """Vertrag aus der Eingabe des Nutzers (Vertrauensgrenze): nur bekannte Werte, alles andere fällt weg."""
    if not isinstance(data, dict):
        return None, "Kein gültiger Agent."
    name = _text(data.get("name"), 60)
    if not name:
        return None, "Der Agent braucht einen Namen."
    areas = set(memory_area_names())
    memory = {k: v for k, v in (data.get("memory_areas") or {}).items()
              if k in areas and v in MEMORY_MODES} if isinstance(data.get("memory_areas"), dict) else {}
    levels = [lv for lv in AGENT_LEVELS if lv in (data.get("levels") or [])]
    limits = data.get("limits") if isinstance(data.get("limits"), dict) else {}

    def number(value, low, high, default):
        try:
            return max(low, min(high, float(value)))
        except (TypeError, ValueError):
            return default

    contract = {
        "name": name, "role": _text(data.get("role"), 80), "goal": _text(data.get("goal")),
        "capabilities": [_text(c, 80) for c in (data.get("capabilities") or []) if _text(c, 80)][:12],
        "models": [m for m in dict.fromkeys(str(m).strip() for m in (data.get("models") or []))
                   if _MODEL.match(m) and (not m.startswith("ollama/") or m in LOCAL_MODELS)][:10],
        "tools": [t for t in TOOLS if t in (data.get("tools") or [])],
        "memory_areas": memory, "levels": levels,
        "contexts": [c for c in pe.CONTEXTS if c in (data.get("contexts") or ["personal"])] or ["personal"],
        "approvals": [lv for lv in levels if lv in (data.get("approvals") or [])],
        "limits": {"cost_eur_per_day": round(number(limits.get("cost_eur_per_day"), 0, 100, 0), 2),
                   "runtime_min": int(number(limits.get("runtime_min"), 1, 240, 30))},
        "retries": int(number(data.get("retries"), 0, 5, 1)),
        "input_format": _text(data.get("input_format")), "output_format": _text(data.get("output_format")),
        "acceptance": _text(data.get("acceptance")),
        "checks": _checks(data.get("checks")),
        "schedule": _schedule(data.get("schedule")),
    }
    checks = contract["checks"] or {}
    if checks.get("min_chars", 0) > checks.get("max_chars", MAX_CHARS):
        return None, "Die Mindestlänge liegt über der Höchstlänge."
    if "file_write" in contract["tools"] and "data_change" not in levels:
        return None, "Dateien ändern braucht die Stufe „Daten ändern“."
    return contract, ""


def _schedule(value) -> dict | None:
    """Zeitplan (Schritt 20): {"time": "HH:MM", "days": [...]}, sonst None. Kein Tag gewählt heißt jeden Tag."""
    if not isinstance(value, dict) or not _TIME.match(str(value.get("time") or "").strip()):
        return None
    days = value.get("days") if isinstance(value.get("days"), list) else []
    return {"time": str(value["time"]).strip(), "days": [d for d in DAYS if d in days] or list(DAYS)}


MAX_CHARS = 100000
_FENCE = re.compile(r"^```(?:json)?\s*\n(.*)\n```$", re.S)     # JSON darf in genau einem Code-Block stehen


def _checks(value) -> dict | None:
    """Feste Abnahme (Schritt 23, 28.4): nur bekannte Regeln mit gültigen Werten. Keine Regel heißt None."""
    if not isinstance(value, dict):
        return None
    checks: dict = {}
    for key in ("min_chars", "max_chars"):
        try:
            number = int(float(value.get(key)))
        except (TypeError, ValueError, OverflowError):
            continue
        if number > 0:
            checks[key] = min(number, MAX_CHARS)
    for key in ("must_contain", "must_not_contain"):
        raw = value.get(key)
        words = [w for w in dict.fromkeys(_text(w, 80) for w in raw) if w][:10] if isinstance(raw, list) else []
        if words:
            checks[key] = words
    if value.get("json") is True:
        checks["json"] = True
    return checks or None


def accept(checks: dict | None, text: str) -> dict:
    """Prüft eine Antwort gegen die feste Abnahme → {"result": "none" | "passed" | "failed", "failures": [...]}.
    Wörter ohne Groß-/Kleinschreibung und mit zusammengefasstem Leerraum. Nur die Form, nicht die Wahrheit."""
    if not checks:
        return {"result": "none", "failures": []}
    text = str(text or "").strip()
    flat = " ".join(text.split()).casefold()
    failures = []
    if checks.get("min_chars") and len(text) < checks["min_chars"]:
        failures.append(f"kürzer als {checks['min_chars']} Zeichen")
    if checks.get("max_chars") and len(text) > checks["max_chars"]:
        failures.append(f"länger als {checks['max_chars']} Zeichen")
    failures += [f"„{w}“ fehlt" for w in checks.get("must_contain") or [] if w.casefold() not in flat]
    failures += [f"enthält „{w}“" for w in checks.get("must_not_contain") or [] if w.casefold() in flat]
    if checks.get("json"):
        fenced = _FENCE.match(text)
        try:
            json.loads(fenced.group(1) if fenced else text)
        except (ValueError, RecursionError):
            failures.append("kein gültiges JSON")
    return {"result": "failed" if failures else "passed", "failures": failures}


def describe_checks(checks: dict | None) -> str:
    """Die feste Abnahme in einem Satz, für den Systemprompt des Agenten."""
    checks = checks or {}
    parts = []
    if checks.get("min_chars"):
        parts.append(f"mindestens {checks['min_chars']} Zeichen")
    if checks.get("max_chars"):
        parts.append(f"höchstens {checks['max_chars']} Zeichen")
    if checks.get("must_contain"):
        parts.append("muss enthalten: " + ", ".join(f"„{w}“" for w in checks["must_contain"]))
    if checks.get("must_not_contain"):
        parts.append("darf nicht enthalten: " + ", ".join(f"„{w}“" for w in checks["must_not_contain"]))
    if checks.get("json"):
        parts.append("nur gültiges JSON")
    return "; ".join(parts)


def _admin(actor: str, action: str, agent_id: str):
    """Verwalten ist Stufe admin: nur der Nutzer — die Policy Engine sagt es, nicht dieses Modul."""
    return pe.decide(pe.PolicyRequest("personal", actor, "admin", action, f"agent:{agent_id}", purpose="agents"))


def _patch(agents: list[dict]) -> dict:
    return {"agents": {"custom": agents}}


def save(settings: dict | None, data, actor: str = "user") -> tuple[dict | None, str]:
    """Neuer oder geänderter Agent → (settings-Patch, Meldung). Jede Änderung bekommt eine neue Version."""
    contract, message = validate(data)
    if contract is None:
        return None, message
    agents = custom_agents(settings)
    agent_id = str((data or {}).get("id") or "")
    current = next((a for a in agents if a["id"] == agent_id), None)
    if agent_id and current is None:
        return None, "Eingebaute Agenten lassen sich nicht ändern — dupliziere ihn." if find(settings, agent_id) \
            else "Diesen Agenten gibt es nicht."
    if current is None:
        taken = {a["id"] for a in all_agents(settings)}
        base = _slug(contract["name"])
        agent_id = next(c for c in [base] + [f"{base}-{n}" for n in range(2, 100)] if c not in taken)
    decision = _admin(actor, "agent.save", agent_id)
    if not decision.allowed:
        return None, decision.reason
    if current is None:
        agent = {"id": agent_id, **contract, "status": "paused", "origin": "eigen", "owner": "Nutzer",
                 "created_at": _now(), "version": 1, "history": []}
        agents.append(agent)
        return _patch(agents), f"Agent „{contract['name']}“ angelegt (pausiert, bis du ihn aktivierst)."
    old = {k: current.get(k) for k in contract}
    if old == contract:
        return None, "Nichts geändert."
    current["history"] = ([{"version": current.get("version", 1), "at": _now(), "contract": old}]
                          + list(current.get("history") or []))[:MAX_HISTORY]
    current.update(contract, version=int(current.get("version", 1)) + 1, changed_at=_now())
    changed = ", ".join(k for k in contract if old.get(k) != contract[k])
    return _patch(agents), f"„{contract['name']}“ gespeichert (Version {current['version']}: {changed})."


def set_status(settings: dict | None, agent_id: str, status: str, actor: str = "user") -> tuple[dict | None, str]:
    if status not in STATUSES:
        return None, "Unbekannter Status."
    agents = custom_agents(settings)
    agent = next((a for a in agents if a["id"] == agent_id), None)
    if agent is None:
        return None, ("Eingebaute Agenten schaltest du über ihre Einstellung." if find(settings, agent_id)
                      else "Diesen Agenten gibt es nicht.")
    decision = _admin(actor, "agent.status", agent_id)
    if not decision.allowed:
        return None, decision.reason
    agent["status"] = status
    return _patch(agents), f"„{agent['name']}“ ist jetzt {STATUS_LABELS[status]}."


def duplicate(settings: dict | None, agent_id: str, actor: str = "user") -> tuple[dict | None, str]:
    source = find(settings, agent_id)
    if source is None:
        return None, "Diesen Agenten gibt es nicht."
    patch, message = save(settings, {**source, "id": "", "name": f"{source['name']} (Kopie)"[:60]}, actor)
    if patch is not None:
        patch["agents"]["custom"][-1]["origin"] = f"Kopie von {agent_id}"
    return patch, message


def export(settings: dict | None, agent_id: str) -> str | None:
    agent = find(settings, agent_id)
    if agent is None:
        return None
    contract, _ = validate(agent)
    return json.dumps({"trinity_agent": 1, "id": agent_id, **(contract or {})}, ensure_ascii=False, indent=2)


def import_agent(settings: dict | None, raw: str, actor: str = "user") -> tuple[dict | None, str]:
    try:
        data = json.loads(str(raw or ""))
    except ValueError:
        return None, "Das ist kein gültiges JSON."
    if not isinstance(data, dict) or data.get("trinity_agent") != 1:
        return None, "Das ist kein exportierter Trinity-Agent."
    patch, message = save(settings, {**data, "id": ""}, actor)
    if patch is not None:
        patch["agents"]["custom"][-1]["origin"] = "importiert"
    return patch, message


def restore(settings: dict | None, agent_id: str, version, actor: str = "user") -> tuple[dict | None, str]:
    agent = next((a for a in custom_agents(settings) if a["id"] == agent_id), None)
    if agent is None:
        return None, "Diesen Agenten gibt es nicht."
    old = next((h for h in agent.get("history") or [] if str(h.get("version")) == str(version)), None)
    if old is None:
        return None, "Diese Version gibt es nicht mehr."
    patch, message = save(settings, {**old["contract"], "id": agent_id}, actor)
    return patch, (message.replace("gespeichert", f"auf Version {version} zurückgesetzt") if patch else message)


def test(settings: dict | None, agent_id: str) -> list[dict]:
    """Probe: was die Policy Engine diesem Agenten tatsächlich erlaubt (ohne Audit, ohne Ausführung). Ein eigener
    Agent wird mit demselben bereinigten Vertrag geprüft, mit dem er läuft (`agent_runner`)."""
    agent = find(settings, agent_id)
    if agent is None:
        return []
    if not agent.get("builtin"):
        agent = {**agent, **(validate(agent)[0] or {})}
    actor = f"agent:{agent_id}"
    probes = [("Stufe " + pe.LEVEL_LABELS[lv], dict(level=lv, action="probe")) for lv in pe.LEVELS]
    probes += [(f"Modell {m}", model_probe(m)) for m in agent.get("models") or []]
    probes += [(f"Werkzeug {TOOLS.get(t, t)}", dict(level="tool_run", action="tool.run", resource=t))
               for t in agent.get("tools") or []]
    for area in memory_area_names():
        probes.append((f"Gedächtnis {area} lesen", dict(level="read", action="memory.read", resource=area)))
        probes.append((f"Gedächtnis {area} schreiben", dict(level="data_change", action="memory.write",
                                                             resource=area)))
    rows = []
    for label, fields in probes:
        fields = {"resource": agent_id, **fields}
        decision = pe.decide(pe.PolicyRequest("personal", actor, **fields), agent=agent, audit=False)
        rows.append({"what": label, "decision": decision.action, "reason": decision.reason})
    return rows


def model_probe(model: str) -> dict:
    """Lokal (Ollama) ist Stufe Lesen: nichts verlässt das Gerät. Alles andere ist ein Modellaufruf nach außen."""
    if model.startswith("ollama/"):
        return {"level": "read", "action": "model.local", "resource": model}
    return {"level": "external", "action": "model.call", "resource": model, "provider": model.split("/", 1)[0]}


def public(settings: dict | None) -> dict:
    return {"enabled": enabled(settings), "agents": all_agents(settings), "catalog": catalog(settings)}


def area_access(settings: dict | None) -> dict[str, list[dict]]:
    """PE-5 (27.2): welcher Agent laut Vertrag welchen Gedächtnisbereich lesen oder schreiben darf."""
    access: dict[str, list[dict]] = {}
    for agent in all_agents(settings):
        for area, mode in (agent.get("memory_areas") or {}).items():
            access.setdefault(area, []).append(
                {"id": agent["id"], "name": agent["name"], "mode": mode, "status": agent["status"]})
    return access

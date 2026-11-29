"""Module Resolver (ADR 0005 §6, Marketplace Schritt 4a): welche Module wirken. Rein, deterministisch und unabhängig
von der Reihenfolge der Eingabe.

Eingabe: geladene Module (`extensions.Extension`), Freigaben `{id: fingerprint}`, Plätze `{schlüssel: id | None}`
(`extensions.slots`), abgeschaltete gebündelte Module, Fähigkeiten des Core. Ausgabe je Modul ein Zustand mit Grund:

    active              wirkt
    needs_decision      wirkt, teilt aber einen exklusiven Schlüssel mit einem anderen wirkenden Modul, ohne dass der
                        Nutzer gewählt hat. Nur Altbestand: `activate()` lässt keine neue Kollision ohne Wahl zu.
    blocked             freigegeben, wirkt aber nicht (Platz belegt, Zyklus, Stil-Budget, fehlende Fähigkeit,
                        Widerspruch)
    missing_dependency  braucht ein Modul, das nicht wirkt oder die falsche Version hat
    off / changed       nicht freigegeben / seit der Freigabe verändert
    invalid             Prüfung beim Laden fehlgeschlagen oder doppelte ID
    broken              gebündeltes Modul: Datei fehlt, Prüfsumme oder Signatur falsch, Schema ungültig — wird nie
                        geladen, der Start läuft weiter (ADR 0005 §9)

Rangfolge (ADR 0005 §6): Core > Nutzerkonfiguration > Basis-Theme/Hauptprofil > additiv/composable. Einen exklusiven
Schlüssel hält das Modul, das der Nutzer in `extensions.slots` gewählt hat. Hat er nicht gewählt, kollidieren alle
Anwärter (needs_decision) — nie gewinnt still die Reihenfolge.

Der Zustand eines Moduls hängt von anderen ab (Abhängigkeit auf ein blockiertes Modul, Platzhalter, der selbst
ausfällt). Darum rechnet jeder Durchlauf alles neu aus den Überlebenden des vorigen, bis sich nichts mehr ändert.
Schwingt das Ergebnis (A braucht B, A blockiert B), werden die schwingenden Module als widersprüchlich blockiert.
"""
from __future__ import annotations

import re
from collections import Counter

from backend.services import extension_points as points

LIVE = ("active", "needs_decision")
STYLE_BUDGET = points.STYLE_MAX_CHARS          # alle Stil-Vorgaben zusammen, wie früher ein einzelnes profile.md
TEMPLATE_POINTS = ("agent.template", "workflow.template")

_VERSION_RE = re.compile(r"^(\d{1,6})(?:\.(\d{1,6}))?(?:\.(\d{1,6}))?$")
_WILD_RE = re.compile(r"^(\d{1,6})\.x$|^(\d{1,6})\.(\d{1,6})\.x$")
_OP_RE = re.compile(r"^(>=|<=|>|<|=|\^|~)?(.+)$")


# ------------------------------------------------------------------ SemVer
def parse_version(text) -> tuple[int, int, int] | None:
    """„1“, „1.2“, „1.2.3“ -> (1, 2, 3); fehlende Stellen sind 0 (v1-Versionen wie „1.0“)."""
    match = _VERSION_RE.match(text) if isinstance(text, str) else None
    return tuple(int(g or 0) for g in match.groups()) if match else None


def _interval(rng):
    """Bereich -> (untere Grenze, inklusiv, obere Grenze, inklusiv); None-Grenze = offen. Ungültig -> None.
    Erlaubt: *, 1.x, 1.2.x, ^1.2.3, ~1.2.3, >=, >, <=, <, =, genaue Version; mehrere Teile mit Leerzeichen = UND."""
    if not isinstance(rng, str) or not rng.strip() or len(rng) > 64:
        return None
    bounds = {"lo": None, "lo_inc": True, "hi": None, "hi_inc": True}

    def lower(v, inc):
        if bounds["lo"] is None or v > bounds["lo"] or (v == bounds["lo"] and not inc):
            bounds["lo"], bounds["lo_inc"] = v, inc

    def upper(v, inc):
        if bounds["hi"] is None or v < bounds["hi"] or (v == bounds["hi"] and not inc):
            bounds["hi"], bounds["hi_inc"] = v, inc

    for part in rng.split():
        if part == "*":
            continue
        op, rest = _OP_RE.match(part).groups()
        wild = _WILD_RE.match(rest)
        if wild and op is None:
            if wild.group(1) is not None:
                major = int(wild.group(1))
                lower((major, 0, 0), True)
                upper((major + 1, 0, 0), False)
            else:
                major, minor = int(wild.group(2)), int(wild.group(3))
                lower((major, minor, 0), True)
                upper((major, minor + 1, 0), False)
            continue
        v = parse_version(rest)
        if v is None:
            return None
        if op in (None, "="):
            lower(v, True)
            upper(v, True)
        elif op == ">=":
            lower(v, True)
        elif op == ">":
            lower(v, False)
        elif op == "<=":
            upper(v, True)
        elif op == "<":
            upper(v, False)
        elif op == "^":
            lower(v, True)
            upper((v[0] + 1, 0, 0) if v[0] else (0, v[1] + 1, 0) if v[1] else (0, 0, v[2] + 1), False)
        else:   # ~
            lower(v, True)
            upper((v[0], v[1] + 1, 0), False)
    return bounds["lo"], bounds["lo_inc"], bounds["hi"], bounds["hi_inc"]


def valid_range(rng) -> bool:
    return _interval(rng) is not None


def contradictory(rng) -> bool:
    """Gültige Syntax, aber keine Version kann passen (z. B. „>=2.0.0 <1.0.0“)."""
    found = _interval(rng)
    if found is None:
        return False
    lo, lo_inc, hi, hi_inc = found
    return lo is not None and hi is not None and (lo > hi or (lo == hi and not (lo_inc and hi_inc)))


def satisfies(version, rng) -> bool:
    v, found = parse_version(version), _interval(rng)
    if v is None or found is None:
        return False
    lo, lo_inc, hi, hi_inc = found
    if lo is not None and (v < lo or (v == lo and not lo_inc)):
        return False
    return hi is None or v < hi or (v == hi and hi_inc)


# ---------------------------------------------------------------- Resolver
def _entry(status: str, reason: str = "", **extra) -> dict:
    return {"status": status, "reason": reason, "collisions": [], "others": [], **extra}


def _in_cycle(by_id: dict) -> set[str]:
    graph = {mid: [d for d, _ in m.requires if d in by_id] for mid, m in by_id.items()}
    found = set()
    for start in sorted(graph):
        stack, seen = list(graph[start]), set()
        while stack:
            node = stack.pop()
            if node == start:
                found.add(start)
                break
            if node not in seen:
                seen.add(node)
                stack.extend(graph[node])
    return found


def _claims(by_id: dict) -> dict[str, set[str]]:
    """Exklusive Schlüssel je Modul: aus den Beiträgen, `replaces` (id:<ziel>), `conflictsWith` (conflict:a|b)."""
    targets = {c.replaces for m in by_id.values() for c in m.contributions if c.replaces}
    claims = {}
    for mid, m in by_id.items():
        keys = set()
        for c in m.contributions:
            keys.update(c.keys)
            if c.id in targets:
                keys.add(f"id:{c.id}")
            if c.replaces:
                keys.add(f"id:{c.replaces}")
        claims[mid] = keys
    for mid, m in by_id.items():
        for other in m.conflicts:
            if other in by_id and other != mid:
                key = f"conflict:{min(mid, other)}|{max(mid, other)}"
                claims[mid].add(key)
                claims[other].add(key)
    return claims


def _holders(live, claims: dict, slots: dict) -> dict[str, str]:
    by_key: dict[str, list[str]] = {}
    for mid in sorted(live):
        for key in claims[mid]:
            by_key.setdefault(key, []).append(mid)
    return {key: slots.get(key) if slots.get(key) in ids else ids[0] for key, ids in by_key.items()}


def _style_cost(m, holders: dict) -> int:
    """Zeichen, die das Modul in den Systemprompt bringt (Hauptprofil nur als Halter, v1-Verhalten nur als Halter)."""
    cost = 0
    for c in m.contributions:
        if c.point_name == "personality.expression.profile":
            if holders.get("personality.expression.profile") == m.id:
                cost += sum(len(line) for line in c.data.get("style_lines", []))
        elif c.point_name == "personality.expression.overlay":
            if any(holders.get(k) != m.id for k in c.keys):
                continue
            cost += len(c.data) if isinstance(c.data, str) else sum(len(line) for line in c.data["style_lines"])
    return cost


def _pass(live_prev: frozenset, pool: set, by_id: dict, claims: dict, slots: dict, core_capabilities) -> dict:
    """Ein Durchlauf: jeder Anwärter gegen die Überlebenden des vorigen Durchlaufs."""
    name = lambda mid: by_id[mid].name   # noqa: E731
    out = {}
    for mid in sorted(pool):
        m = by_id[mid]
        failed = next(((d, r) for d, r in m.requires
                       if d not in live_prev or not satisfies(by_id[d].version, r)), None)
        if failed:
            dep, rng = failed
            text = f"braucht die aktive Erweiterung „{dep}“" + ("" if rng == "*" else f" in Version {rng}")
            out[mid] = _entry("missing_dependency", text, dependency=dep)
            continue
        blocked, open_ = [], []
        for key in sorted(claims[mid]):
            rivals = sorted(o for o in live_prev if o != mid and key in claims[o])
            holder = slots.get(key)
            if not rivals or holder == mid:
                continue
            if holder in rivals:
                blocked.append((key, [holder]))
            else:
                open_.append((key, rivals))
        if blocked:
            reason = "; ".join(f"{points.slot_label(k)} hält „{name(ids[0])}“" for k, ids in blocked)
            out[mid] = _entry("blocked", reason, collisions=[k for k, _ in blocked],
                              others=sorted({i for _, ids in blocked for i in ids}))
        elif open_:
            reason = "; ".join(f"{points.slot_label(k)} beansprucht auch „{'“, „'.join(name(i) for i in ids)}“"
                               for k, ids in open_)
            out[mid] = _entry("needs_decision", reason + " — bitte eins wählen", collisions=[k for k, _ in open_],
                              others=sorted({i for _, ids in open_ for i in ids}))
        else:
            out[mid] = _entry("active")

    live = [mid for mid in sorted(out) if out[mid]["status"] in LIVE]
    holders = _holders(live, claims, slots)
    first = holders.get("personality.expression.profile")
    budget = STYLE_BUDGET
    for mid in ([first] if first else []) + [x for x in live if x != first]:
        cost = _style_cost(by_id[mid], holders)
        if cost > budget:
            out[mid] = _entry("blocked", f"Stil-Vorgaben zusammen über {STYLE_BUDGET} Zeichen")
        else:
            budget -= cost
    capabilities = set(core_capabilities) | {c.id for o in live_prev for c in by_id[o].contributions
                                             if c.point_name == "capability.register"}
    for mid in live:
        if out[mid]["status"] not in LIVE:
            continue
        missing = [s for c in by_id[mid].contributions if c.point_name in TEMPLATE_POINTS
                   for s in c.data["steps"] if s not in capabilities]
        if missing:
            out[mid] = _entry("blocked", f"Vorlage braucht die Fähigkeit „{missing[0]}“, die nicht aktiv ist")
    return out


def resolve(modules, approved: dict, slots: dict, bundled_off=frozenset(), core_capabilities=frozenset()) -> dict:
    """-> {"modules": {id: {status, reason, keys, collisions, others, ...}}, "holders": {schlüssel: id}}."""
    approved = approved if isinstance(approved, dict) else {}
    slots = {k: v for k, v in (slots if isinstance(slots, dict) else {}).items() if isinstance(v, str)}
    modules = sorted(modules, key=lambda m: m.id)
    counts = Counter(m.id for m in modules)
    result, by_id = {}, {}
    for m in modules:
        if counts[m.id] > 1:
            result[m.id] = _entry("invalid", "doppelte ID — zwei Module heißen gleich")
        elif not m.valid:
            result[m.id] = _entry("broken" if m.source == "bundled" else "invalid", "; ".join(m.errors))
        else:
            by_id[m.id] = m

    candidates = set()
    for mid, m in by_id.items():
        if m.source == "bundled":
            if mid in bundled_off:
                result[mid] = _entry("off")
            else:
                candidates.add(mid)
        elif mid not in approved:
            result[mid] = _entry("off")
        elif approved[mid] != m.fingerprint:
            result[mid] = _entry("changed", "seit der Freigabe verändert")
        else:
            candidates.add(mid)

    dead = {mid: _entry("blocked", "Abhängigkeitszyklus") for mid in _in_cycle(by_id) & candidates}
    point_of = {c.id: c.point for m in by_id.values() for c in m.contributions}
    for mid in sorted(candidates - set(dead)):
        m = by_id[mid]
        bad = next((d for d, r in m.requires if contradictory(r)), None)
        wrong = next((c.replaces for c in m.contributions if c.replaces in point_of
                      and point_of[c.replaces] != c.point), None)
        if bad:
            dead[mid] = _entry("blocked", f"widersprüchliche Versionsangabe für „{bad}“")
        elif wrong:
            dead[mid] = _entry("blocked", f"ersetzt „{wrong}“, ist dafür aber nicht kompatibel (anderer Punkt)")

    claims = _claims(by_id)
    history = [frozenset(candidates - set(dead))]
    while True:
        pool = candidates - set(dead)
        statuses = _pass(history[-1], pool, by_id, claims, slots, core_capabilities)
        live = frozenset(mid for mid, e in statuses.items() if e["status"] in LIVE)
        if live == history[-1]:
            break
        if live in history:
            loop = history[history.index(live):]
            for mid in set().union(*loop) - frozenset.intersection(*loop):
                dead[mid] = _entry("blocked", "widersprüchlich: Abhängigkeiten und belegte Plätze schließen sich aus")
            history = [frozenset(candidates - set(dead))]
            continue
        history.append(live)

    result.update(statuses)
    result.update(dead)
    for mid in result:
        result[mid]["keys"] = sorted(claims.get(mid, ()))
    return {"modules": result, "holders": _holders(live, claims, slots)}

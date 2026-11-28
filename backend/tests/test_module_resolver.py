"""Module Resolver (ADR 0005 §6, Marketplace Schritt 4a): deterministisch, unabhängig von der Reihenfolge, blockiert
statt still abzuschalten."""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import pytest

from backend.services import module_resolver as resolver
from backend.services.extension_points import Contribution


@dataclass
class Mod:
    id: str
    contributions: list = field(default_factory=list)
    requires: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)
    version: str = "1.0.0"
    source: str = "local"
    errors: list = field(default_factory=list)
    fingerprint: str = ""

    def __post_init__(self):
        self.fingerprint = self.fingerprint or f"fp-{self.id}"

    @property
    def name(self):
        return self.id.upper()

    @property
    def valid(self):
        return not self.errors


def theme(mid):
    return Mod(mid, [Contribution(f"{mid}.farben", "ui.theme.global@1", {}, ("ui.theme.global",))])


def approve(*mods):
    return {m.id: m.fingerprint for m in mods}


def statuses(plan):
    return {mid: e["status"] for mid, e in plan["modules"].items()}


def test_single_module_is_active():
    a = theme("a")
    plan = resolver.resolve([a], approve(a), {})
    assert statuses(plan) == {"a": "active"}
    assert plan["holders"] == {"ui.theme.global": "a"}


def test_off_and_changed():
    a, b = theme("a"), theme("b")
    plan = resolver.resolve([a, b], {"b": "alt"}, {})
    assert statuses(plan) == {"a": "off", "b": "changed"}


def test_collision_without_choice_needs_decision():
    a, b = theme("a"), theme("b")
    plan = resolver.resolve([a, b], approve(a, b), {})
    assert statuses(plan) == {"a": "needs_decision", "b": "needs_decision"}
    assert "Farben" in plan["modules"]["a"]["reason"] and plan["modules"]["a"]["others"] == ["b"]
    assert plan["holders"]["ui.theme.global"] == "a"   # Anzeige deterministisch: kleinste ID


def test_slot_choice_blocks_the_other_with_reason():
    a, b = theme("a"), theme("b")
    plan = resolver.resolve([a, b], approve(a, b), {"ui.theme.global": "b"})
    assert statuses(plan) == {"a": "blocked", "b": "active"}
    assert plan["modules"]["a"]["reason"] == "Farben hält „B“"
    assert plan["modules"]["a"]["collisions"] == ["ui.theme.global"]
    assert plan["holders"] == {"ui.theme.global": "b"}


def test_stale_slot_is_ignored():
    a, b, c = theme("a"), theme("b"), theme("c")
    plan = resolver.resolve([a, b], approve(a), {"ui.theme.global": "c"})
    assert statuses(plan) == {"a": "active", "b": "off"}
    plan = resolver.resolve([a, b, c], approve(a, b), {"ui.theme.global": "c"})
    assert statuses(plan)["a"] == statuses(plan)["b"] == "needs_decision"


def test_holder_changed_lets_other_become_active():
    a, b = theme("a"), theme("b")
    plan = resolver.resolve([a, b], {"a": "alt", "b": b.fingerprint}, {"ui.theme.global": "a"})
    assert statuses(plan) == {"a": "changed", "b": "active"}


def test_holder_with_missing_dependency_lets_other_become_active():
    a, b = theme("a"), theme("b")
    a.requires = [("x", "*")]
    plan = resolver.resolve([a, b], approve(a, b), {"ui.theme.global": "a"})
    assert statuses(plan) == {"a": "missing_dependency", "b": "active"}
    assert plan["modules"]["a"]["reason"] == "braucht die aktive Erweiterung „x“"


def test_dependency_on_blocked_module_is_missing():
    a, b = theme("a"), theme("b")
    c = Mod("c", requires=[("b", "^1.0.0")])
    plan = resolver.resolve([a, b, c], approve(a, b, c), {"ui.theme.global": "a"})
    assert statuses(plan) == {"a": "active", "b": "blocked", "c": "missing_dependency"}


def test_semver_ranges():
    assert resolver.satisfies("1.4.2", "^1.2.0") and not resolver.satisfies("2.0.0", "^1.2.0")
    assert resolver.satisfies("0.2.9", "^0.2.1") and not resolver.satisfies("0.3.0", "^0.2.1")
    assert resolver.satisfies("1.2.9", "~1.2.3") and not resolver.satisfies("1.3.0", "~1.2.3")
    assert resolver.satisfies("1.9.0", "1.x") and not resolver.satisfies("2.0.0", "1.x")
    assert resolver.satisfies("1.2.7", "1.2.x") and not resolver.satisfies("1.3.0", "1.2.x")
    assert resolver.satisfies("1.5.0", ">=1.0.0 <2.0.0") and not resolver.satisfies("2.0.0", ">=1.0.0 <2.0.0")
    assert resolver.satisfies("1.0", "1.0.0") and resolver.satisfies("3.1.4", "*")
    assert not resolver.valid_range("~>1") and not resolver.valid_range("") and not resolver.valid_range("1.2.3.4")
    assert resolver.contradictory(">=2.0.0 <1.0.0") and resolver.contradictory(">1.0.0 <=1.0.0")
    assert not resolver.contradictory("^1.0.0")


def test_version_out_of_range_and_contradiction():
    base = Mod("base", version="2.1.0")
    old = Mod("old", requires=[("base", "^1.0.0")])
    odd = Mod("odd", requires=[("base", ">=3.0.0 <2.0.0")])
    plan = resolver.resolve([base, old, odd], approve(base, old, odd), {})
    assert statuses(plan) == {"base": "active", "old": "missing_dependency", "odd": "blocked"}
    assert "Version ^1.0.0" in plan["modules"]["old"]["reason"]
    assert "widersprüchliche" in plan["modules"]["odd"]["reason"]


def test_cycle_is_blocked():
    a, b, c = Mod("a", requires=[("b", "*")]), Mod("b", requires=[("a", "*")]), Mod("c", requires=[("a", "*")])
    plan = resolver.resolve([a, b, c], approve(a, b, c), {})
    assert statuses(plan) == {"a": "blocked", "b": "blocked", "c": "missing_dependency"}
    assert plan["modules"]["a"]["reason"] == "Abhängigkeitszyklus"


def test_dependency_and_slot_that_exclude_each_other_are_blocked():
    a, b = theme("a"), theme("b")
    a.requires = [("b", "*")]
    plan = resolver.resolve([a, b], approve(a, b), {"ui.theme.global": "a"})
    assert statuses(plan) == {"a": "blocked", "b": "blocked"}
    assert "widersprüchlich" in plan["modules"]["a"]["reason"]


def test_duplicate_and_invalid():
    a1, a2, bad = theme("a"), theme("a"), Mod("bad", errors=["kaputt"])
    plan = resolver.resolve([a1, a2, bad], approve(a1, bad), {})
    assert statuses(plan) == {"a": "invalid", "bad": "invalid"}
    assert "doppelte ID" in plan["modules"]["a"]["reason"] and plan["modules"]["bad"]["reason"] == "kaputt"


def test_conflicts_with_and_replaces_need_a_choice():
    a, b = Mod("a"), Mod("b", conflicts=["a"])
    plan = resolver.resolve([a, b], approve(a, b), {})
    assert statuses(plan) == {"a": "needs_decision", "b": "needs_decision"}
    plan = resolver.resolve([a, b], approve(a, b), {"conflict:a|b": "a"})
    assert statuses(plan) == {"a": "active", "b": "blocked"}

    nav = Mod("p.nav", [Contribution("p.nav.menu", "ui.navigation.contribute@1", {})])
    alt = Mod("q.nav", [Contribution("q.nav.menu", "ui.navigation.contribute@1", {}, replaces="p.nav.menu")])
    plan = resolver.resolve([nav, alt], approve(nav, alt), {"id:p.nav.menu": "q.nav"})
    assert statuses(plan) == {"p.nav": "blocked", "q.nav": "active"}
    wrong = Mod("r.nav", [Contribution("r.nav.view", "ui.view.contribute@1", {}, replaces="p.nav.menu")])
    plan = resolver.resolve([nav, wrong], approve(nav, wrong), {})
    assert statuses(plan)["r.nav"] == "blocked" and "nicht kompatibel" in plan["modules"]["r.nav"]["reason"]


def test_style_budget_in_id_order():
    def overlay(mid, chars):
        return Mod(mid, [Contribution(f"{mid}.stil", "personality.expression.overlay@1",
                                      {"style_lines": ["x" * chars]})])
    a, b, c = overlay("a", 300), overlay("b", 250), overlay("c", 100)
    plan = resolver.resolve([c, b, a], approve(a, b, c), {})
    assert statuses(plan) == {"a": "active", "b": "active", "c": "blocked"}
    assert "600 Zeichen" in plan["modules"]["c"]["reason"]


def test_v1_behavior_counts_only_as_holder():
    def behavior(mid, chars):
        return Mod(mid, [Contribution(f"{mid}.behavior", "personality.expression.overlay@1", "x" * chars,
                                      ("legacy.behavior",))])
    a, b = behavior("a", 600), behavior("b", 600)
    plan = resolver.resolve([a, b], approve(a, b), {})   # Altbestand: beide wirken, Hinweis auf Entscheidung
    assert statuses(plan) == {"a": "needs_decision", "b": "needs_decision"}


def test_template_needs_capability():
    tpl = Mod("t", [Contribution("t.ablauf", "workflow.template@1", {"steps": ["cap.suche"]})])
    cap = Mod("cap", [Contribution("cap.suche", "capability.register@1", {})])
    plan = resolver.resolve([tpl], approve(tpl), {})
    assert statuses(plan) == {"t": "blocked"} and "cap.suche" in plan["modules"]["t"]["reason"]
    plan = resolver.resolve([tpl, cap], approve(tpl, cap), {})
    assert statuses(plan) == {"t": "active", "cap": "active"}
    plan = resolver.resolve([tpl], approve(tpl), {}, core_capabilities={"cap.suche"})
    assert statuses(plan) == {"t": "active"}


def test_bundled_needs_no_approval_but_can_be_switched_off():
    a = theme("trinity.theme.a")
    a.source = "bundled"
    assert statuses(resolver.resolve([a], {}, {})) == {"trinity.theme.a": "active"}
    assert statuses(resolver.resolve([a], {}, {}, bundled_off={"trinity.theme.a"})) == {"trinity.theme.a": "off"}


def _scenario():
    a, b, c = theme("a"), theme("b"), theme("c")
    d = Mod("d", requires=[("b", "*")])
    e = Mod("e", requires=[("f", "*")])
    f = Mod("f", requires=[("e", "*")])
    g = Mod("g", conflicts=["d"])
    mods = [a, b, c, d, e, f, g]
    return mods, approve(*mods), {"ui.theme.global": "b", "conflict:d|g": "g"}


@pytest.mark.parametrize("order", list(itertools.islice(itertools.permutations(range(7)), 0, 5040, 97)))
def test_result_does_not_depend_on_input_order(order):
    mods, approved, slots = _scenario()
    expected = resolver.resolve(mods, approved, slots)
    shuffled = [mods[i] for i in order]
    assert resolver.resolve(shuffled, dict(reversed(list(approved.items()))), slots) == expected
    assert statuses(expected) == {"a": "blocked", "b": "active", "c": "blocked", "d": "blocked",
                                  "e": "blocked", "f": "blocked", "g": "active"}

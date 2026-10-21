"""
FuguRouter — gelerntes Routing statt handcodierter Regeln (TRINITY_Zieldatei.md
"Fugu-Stil Multi-Modell Orchestrierung"; Nutzer-Auftrag 2026-09-25).

    "Trinity Goal: eigener Trinity Router — kleines trainiertes Routing-Modell
     das lernt welches Modell für welche Aufgabe am besten ist."

Das Modell
----------
Pro Sprachmodell ("Arm": qwen2.5:14b, deepseek-r1:14b, qwen2.5-coder:14b, …)
eine bayessche Ridge-Regression, die aus Merkmalen der Nutzer-Nachricht die
erwartete Antwortqualität (0..1) vorhersagt. Merkmale: gehashte Wörter und
Wortpaare (deterministisch über crc32, kein Modell-Download, Mikrosekunden),
der task_type aus classify_task_type(), Länge, Code-Zeichen, Fragezeichen.
Das Modell ist absichtlich klein: es trainiert in Millisekunden neu aus
logs/interactions.json und braucht nur numpy.

Woher die Belohnung kommt (collect_samples)
-------------------------------------------
- jede Antwort startet bei 0.6; hat das geplante Modell versagt (Fallback auf
  ein anderes), bekommt es 0.05, "fallback" ohne Antwort zählt nicht
- sehr lange Antwortzeiten kosten bis zu 0.25
- korrigiert der Nutzer direkt danach ("nein", "falsch", "stimmt nicht", …)
  -> 0.15; fragt er fast dasselbe nochmal -> 0.25; lobt er ("danke", "super")
  -> 0.85
- 👍/👎 im Chat (WS `feedback`) -> 1.0 / 0.0, überschreibt alles andere
- QualityScore-Noten des Fugu-Verifiers (Ensemble und Hintergrund-Vergleiche)
  -> (Note - 1) / 4, das ist die einzige Quelle, die auch Modelle bewertet,
  die im Alltag nie gefragt werden

Entscheiden (decide)
--------------------
Vorhersage je Kandidat minus Wechselkosten: auf dieser Hardware passt nur EIN
14B-Modell in den VRAM (STATUS.md Phase 9), ein Wechsel kostet real ~20 s
(gemessen 2026-09-25: warm_up qwen2.5:14b 20,1 s) — ein nicht geladenes Modell
bekommt deshalb `switch_penalty` abgezogen. `confidence` ist die Wahrscheinlich-
keit, dass das beste Modell wirklich besser ist als das aus llm_routing
(Normalverteilung der beiden Vorhersagen). Gehandelt wird nur im Modus
"active", mit genug Daten (min_samples_per_arm, min_total_samples) und ab
`confidence_threshold`. Im Modus "shadow" (Standard) wird die gelernte Wahl
nur protokolliert (RoutingDecision.learned_choice) — so sammelt Trinity den
Beleg, bevor der Router wirklich entscheiden darf.
"""
from __future__ import annotations

import json
import logging
import math
import re
import threading
import time
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from backend.services.config import DEFAULT_CODE_MODEL, DEFAULT_FALLBACK_MODEL, DEFAULT_PRIMARY_MODEL
from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.fugu_router")

PROJECT_ROOT = Path(__file__).resolve().parents[2]
STATE_PATH = PROJECT_ROOT / "memory" / "fugu_router.json"

FEATURE_DIM = 512
ROUTER_MODES = ("off", "shadow", "active")
DEFAULT_TASK_TYPES = ["default", "reasoning", "decision", "complex", "research"]
# task_types, die im Interaktions-Log als "Chat mit Modell-Antwort" gelten
# (intent-Feld: bei Chat-Turns steht dort der task_type, alte Einträge "chat").
CHAT_TASK_TYPES = {"chat", "default", "reasoning", "decision", "complex", "research", "code", "quick", "deep"}

BASE_REWARD = 0.6
FAILED_REWARD = 0.05
CORRECTION_REWARD = 0.15
REASK_REWARD = 0.25
PRAISE_REWARD = 0.85
FOLLOWUP_WINDOW = timedelta(seconds=180)
PRIOR_STRENGTH = 5.0          # so viele "virtuelle" Beobachtungen mit BASE_REWARD je Arm
RIDGE_LAMBDA = 1.0

_TOKEN_RE = re.compile(r"[a-zäöüß0-9+#]+")
_CODE_CHARS = set("{}();=<>[]_") | {"```"}
_CORRECTION_RE = re.compile(
    r"^\s*(?:nein\b|falsch\b|stimmt\s+nicht|das\s+stimmt\s+nicht|quatsch|unsinn|nicht\s+richtig|das\s+ist\s+falsch|"
    r"du\s+hast\s+(?:mich\s+)?(?:das\s+)?falsch\s+verstanden|das\s+meinte\s+ich\s+nicht|so\s+war\s+das\s+nicht\s+gemeint|"
    r"versuch\s+es\s+(?:noch\s*mal|nochmal)|das\s+war\s+(?:falsch|nicht\s+richtig|nicht\s+hilfreich))",
    re.IGNORECASE,
)
_PRAISE_RE = re.compile(
    r"^\s*(?:danke|dankeschön|super\b|perfekt|genau\b|richtig\b|stimmt\b|top\b|klasse|sehr\s+gut|gute\s+antwort|passt\b)",
    re.IGNORECASE,
)


# ----------------------------------------------------------------------
# Merkmale
# ----------------------------------------------------------------------
def _bucket(token: str) -> tuple[int, float]:
    digest = zlib.crc32(token.encode("utf-8"))
    return 1 + digest % (FEATURE_DIM - 1), (1.0 if (digest >> 31) & 1 else -1.0)


def featurize(text: str, task_type: str = "default") -> np.ndarray:
    """Deterministischer Merkmalsvektor (Länge FEATURE_DIM, Index 0 = Bias)."""
    vec = np.zeros(FEATURE_DIM, dtype=np.float64)
    lowered = (text or "").lower()
    words = [w for w in _TOKEN_RE.findall(lowered) if len(w) > 1]
    features: list[tuple[str, float]] = [(f"w:{w}", 1.0) for w in words]
    features += [(f"b:{a}_{b}", 0.7) for a, b in zip(words, words[1:])]
    features.append((f"tt:{task_type or 'default'}", 3.0))
    count = len(words)
    length = "xs" if count < 6 else "s" if count < 15 else "m" if count < 40 else "l"
    features.append((f"len:{length}", 1.5))
    if any(ch in lowered for ch in _CODE_CHARS):
        features.append(("has:code", 1.5))
    if "?" in lowered:
        features.append(("has:question", 1.0))
    if any(ch.isdigit() for ch in lowered):
        features.append(("has:digits", 0.5))
    for name, weight in features:
        index, sign = _bucket(name)
        vec[index] += sign * weight
    norm = np.linalg.norm(vec[1:])
    if norm > 0:
        vec[1:] /= norm
    vec[0] = 1.0
    return vec


def arm_from_source(source: str) -> str | None:
    """'ollama-qwen2.5:14b' -> 'qwen2.5:14b', 'claude' -> 'claude',
    'cloud-groq' -> 'cloud:groq', 'colibri-glm-5.2' -> 'colibri'. None für
    Antworten ohne Modell (fallback, orchestrator, quick)."""
    source = str(source or "")
    if source.startswith("ollama-"):
        return source[len("ollama-"):] or None
    if source == "claude":
        return "claude"
    if source.startswith("cloud-"):
        return "cloud:" + source[len("cloud-"):]
    if source.startswith("colibri"):
        return "colibri"
    return None


def _parse_ts(value) -> datetime | None:
    try:
        ts = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return ts if ts.tzinfo else ts.replace(tzinfo=timezone.utc)


def _word_set(text: str) -> set[str]:
    return {w for w in _TOKEN_RE.findall((text or "").lower()) if len(w) > 2}


@dataclass
class Sample:
    text: str
    task_type: str
    arm: str
    reward: float
    timestamp: str = ""
    kind: str = "implicit"        # implicit | feedback | verifier | failure


def collect_samples(entries: list[dict]) -> list[Sample]:
    """Trainingsbeispiele aus logs/interactions.json (siehe Moduldoc)."""
    interactions = [e for e in entries if isinstance(e, dict) and e.get("type") == "interaction"]
    feedback: dict[str, float] = {}
    samples: list[Sample] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "feedback" and (entry.get("turn_id") or entry.get("interaction_ts")):
            rating = entry.get("rating")
            if rating in ("up", "down"):
                key = str(entry.get("turn_id") or entry.get("interaction_ts"))
                feedback[key] = 1.0 if rating == "up" else 0.0
        elif entry.get("type") == "quality_score":
            arm = entry.get("arm")
            text = entry.get("question")
            try:
                score = float(entry.get("score"))
            except (TypeError, ValueError):
                continue
            if isinstance(arm, str) and arm and isinstance(text, str) and text.strip():
                samples.append(Sample(
                    text=text, task_type=str(entry.get("task_type") or "default"), arm=arm,
                    reward=max(0.0, min(1.0, (score - 1.0) / 4.0)), timestamp=str(entry.get("timestamp", "")),
                    kind="verifier",
                ))

    for index, entry in enumerate(interactions):
        task_type = str(entry.get("intent") or "default")
        if task_type not in CHAT_TASK_TYPES or task_type == "quick":
            continue
        text = entry.get("user_text")
        if not isinstance(text, str) or not text.strip():
            continue
        task = "default" if task_type == "chat" else task_type
        routing = (entry.get("meta") or {}).get("routing") if isinstance(entry.get("meta"), dict) else None
        arm = arm_from_source(entry.get("source"))
        if isinstance(routing, dict):
            planned = str(routing.get("model") or "")
            if planned and arm and planned != arm and planned not in ("claude",):
                # Das geplante Modell hat nicht geantwortet (Timeout/Fehler) — ein
                # klares Negativbeispiel für genau diese Wahl.
                samples.append(Sample(text, task, planned, FAILED_REWARD, str(entry.get("timestamp", "")), "failure"))
        if arm is None:
            continue
        reward = BASE_REWARD
        kind = "implicit"
        latency = routing.get("latency_ms") if isinstance(routing, dict) else None
        if isinstance(latency, (int, float)) and latency > 8000:
            reward -= min(0.25, (latency - 8000) / 80000 * 0.25 * 2)
        ts = _parse_ts(entry.get("timestamp"))
        nxt = interactions[index + 1] if index + 1 < len(interactions) else None
        if nxt is not None and ts is not None:
            nxt_ts = _parse_ts(nxt.get("timestamp"))
            follow = str(nxt.get("user_text") or "")
            if nxt_ts is not None and timedelta(0) <= nxt_ts - ts <= FOLLOWUP_WINDOW:
                if _CORRECTION_RE.search(follow):
                    reward = CORRECTION_REWARD
                elif _PRAISE_RE.search(follow):
                    reward = PRAISE_REWARD
                else:
                    a, b = _word_set(text), _word_set(follow)
                    if a and b and len(a & b) / len(a | b) >= 0.6:
                        reward = REASK_REWARD
        turn_id = (entry.get("meta") or {}).get("turn_id") if isinstance(entry.get("meta"), dict) else None
        explicit = feedback.get(str(turn_id)) if turn_id else None
        if explicit is None:
            explicit = feedback.get(str(entry.get("timestamp", "")))
        if explicit is not None:
            reward, kind = explicit, "feedback"
        samples.append(Sample(text, task, arm, max(0.0, min(1.0, reward)), str(entry.get("timestamp", "")), kind))
    return samples


# ----------------------------------------------------------------------
# Modell
# ----------------------------------------------------------------------
@dataclass
class ArmModel:
    arm: str
    n: int = 0
    mean_reward: float = BASE_REWARD
    weights: np.ndarray | None = None
    cov: np.ndarray | None = None      # A^-1
    noise: float = 0.05

    def predict(self, x: np.ndarray) -> tuple[float, float]:
        """(erwartete Belohnung, Varianz der Vorhersage)."""
        if self.weights is None or self.cov is None:
            return BASE_REWARD, 0.25
        mean = float(x @ self.weights) + BASE_REWARD
        var = float(self.noise * (x @ self.cov @ x))
        return max(0.0, min(1.0, mean)), max(var, 1e-6)


def fit_arm(arm: str, xs: np.ndarray, rewards: np.ndarray) -> ArmModel:
    """Bayessche Ridge-Regression um BASE_REWARD herum. Der Bias (Merkmal 0)
    ist mit PRIOR_STRENGTH virtuellen Beobachtungen zu BASE_REWARD hin
    regularisiert — ein Arm mit wenigen Daten sagt fast BASE_REWARD voraus."""
    dim = xs.shape[1]
    reg = np.full(dim, RIDGE_LAMBDA)
    reg[0] = PRIOR_STRENGTH
    a = np.diag(reg) + xs.T @ xs
    b = xs.T @ (rewards - BASE_REWARD)
    cov = np.linalg.inv(a)
    weights = cov @ b
    residuals = rewards - BASE_REWARD - xs @ weights
    noise = float(max(0.02, np.mean(residuals ** 2))) if len(rewards) > 1 else 0.05
    return ArmModel(arm=arm, n=int(len(rewards)), mean_reward=float(np.mean(rewards)), weights=weights, cov=cov, noise=noise)


@dataclass
class LearnedRoute:
    model: str
    confidence: float
    act: bool
    scores: dict[str, float] = field(default_factory=dict)
    reason: str = ""


def _phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


class FuguRouter:
    def __init__(self, settings: dict, local_llm_service=None):
        self.mode = self._normalize_mode(cfg_get(settings, "fugu.router_mode", "shadow"))
        primary = cfg_get(settings, "local_llm.primary_model", DEFAULT_PRIMARY_MODEL)
        fallback = cfg_get(settings, "local_llm.fallback_model", DEFAULT_FALLBACK_MODEL)
        code = cfg_get(settings, "local_llm.code_model", DEFAULT_CODE_MODEL)
        configured = cfg_get(settings, "fugu.candidates", []) or []
        self.candidates = [str(c) for c in configured] if isinstance(configured, list) and configured else \
            [m for m in dict.fromkeys([primary, fallback, code]) if m]
        task_types = cfg_get(settings, "fugu.task_types", DEFAULT_TASK_TYPES)
        self.task_types = [str(t) for t in task_types] if isinstance(task_types, list) else list(DEFAULT_TASK_TYPES)
        self.min_samples_per_arm = int(cfg_get(settings, "fugu.min_samples_per_arm", 15) or 15)
        self.min_total_samples = int(cfg_get(settings, "fugu.min_total_samples", 40) or 40)
        self.confidence_threshold = float(cfg_get(settings, "fugu.confidence_threshold", 0.8) or 0.8)
        self.switch_penalty = float(cfg_get(settings, "fugu.switch_penalty", 0.1) or 0.0)
        self.retrain_interval = float(cfg_get(settings, "fugu.retrain_interval_minutes", 60) or 60) * 60
        self.local = local_llm_service
        self._lock = threading.Lock()
        self.arms: dict[str, ArmModel] = {}
        self.trained_at: float | None = None
        self.sample_count = 0
        self.sample_kinds: dict[str, int] = {}
        self.evaluation: dict = {}
        self._loaded_cache: tuple[float, list[str]] = (0.0, [])
        self.decisions = {"shadow_agree": 0, "shadow_disagree": 0, "acted": 0}

    @staticmethod
    def _normalize_mode(value) -> str:
        mode = str(value or "shadow").strip().lower()
        return mode if mode in ROUTER_MODES else "shadow"

    def set_mode(self, mode: str) -> str:
        self.mode = self._normalize_mode(mode)
        return self.mode

    @property
    def enabled(self) -> bool:
        return self.mode != "off"

    # ------------------------------------------------------------------
    # Training
    # ------------------------------------------------------------------
    def due(self) -> bool:
        return self.trained_at is None or time.time() - self.trained_at >= self.retrain_interval

    def train(self, entries: list[dict] | None = None) -> dict:
        """Trainiert alle Arme neu aus dem Interaktions-Log. Nie eine Exception."""
        started = time.monotonic()
        try:
            if entries is None:
                from backend.services import self_optimize

                entries = self_optimize._read_interactions()
            samples = collect_samples(entries)
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Fugu-Trainingsdaten nicht lesbar: %s", exc)
            samples = []
        by_arm: dict[str, list[Sample]] = {}
        for sample in samples:
            by_arm.setdefault(sample.arm, []).append(sample)
        arms: dict[str, ArmModel] = {}
        for arm, arm_samples in by_arm.items():
            xs = np.vstack([featurize(s.text, s.task_type) for s in arm_samples])
            rewards = np.array([s.reward for s in arm_samples], dtype=np.float64)
            arms[arm] = fit_arm(arm, xs, rewards)
        evaluation = self._evaluate(samples)
        kinds: dict[str, int] = {}
        for sample in samples:
            kinds[sample.kind] = kinds.get(sample.kind, 0) + 1
        with self._lock:
            self.arms = arms
            self.trained_at = time.time()
            self.sample_count = len(samples)
            self.sample_kinds = kinds
            self.evaluation = evaluation
        summary = self.stats()
        summary["train_ms"] = int((time.monotonic() - started) * 1000)
        self._persist(summary)
        logger.info("Fugu-Router trainiert: %d Beispiele, %d Modelle (%d ms)", len(samples), len(arms), summary["train_ms"])
        return summary

    @staticmethod
    def _evaluate(samples: list[Sample]) -> dict:
        """Ehrliche Kontrolle: zeitlich geteilt (erste 80 % trainieren, letzte
        20 % vorhersagen). Vergleich des mittleren absoluten Fehlers mit der
        naiven Vorhersage "Durchschnitt des Modells". Unter 20 Test-Beispielen
        gibt es bewusst keine Zahl."""
        ordered = sorted(samples, key=lambda s: s.timestamp)
        cut = int(len(ordered) * 0.8)
        train, test = ordered[:cut], ordered[cut:]
        if len(test) < 20:
            return {"test_samples": len(test), "note": "zu wenig Daten für eine Auswertung"}
        by_arm: dict[str, list[Sample]] = {}
        for sample in train:
            by_arm.setdefault(sample.arm, []).append(sample)
        models = {
            arm: fit_arm(arm, np.vstack([featurize(s.text, s.task_type) for s in items]),
                         np.array([s.reward for s in items]))
            for arm, items in by_arm.items()
        }
        errors, baseline = [], []
        for sample in test:
            model = models.get(sample.arm)
            if model is None:
                continue
            pred, _ = model.predict(featurize(sample.text, sample.task_type))
            errors.append(abs(pred - sample.reward))
            baseline.append(abs(model.mean_reward - sample.reward))
        if not errors:
            return {"test_samples": 0, "note": "keine Test-Beispiele für bekannte Modelle"}
        return {
            "test_samples": len(errors),
            "mae": round(float(np.mean(errors)), 4),
            "baseline_mae": round(float(np.mean(baseline)), 4),
        }

    def _persist(self, summary: dict) -> None:
        try:
            STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
            STATE_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            logger.debug("Fugu-Router-Status nicht speicherbar: %s", exc)

    # ------------------------------------------------------------------
    # Entscheiden
    # ------------------------------------------------------------------
    def _loaded_models(self) -> list[str]:
        cached_at, names = self._loaded_cache
        if time.monotonic() - cached_at < 5.0:
            return names
        names = []
        loaded_fn = getattr(self.local, "loaded_models", None)
        if callable(loaded_fn):
            try:
                names = list(loaded_fn())
            except Exception:  # noqa: BLE001 — ohne Info keine Wechselkosten
                names = []
        self._loaded_cache = (time.monotonic(), names)
        return names

    def decide(self, text: str, task_type: str, rule_model: str = "") -> LearnedRoute | None:
        """None = der gelernte Router hat hier nichts zu sagen (aus, anderer
        task_type, noch nie trainiert, kein Kandidat)."""
        if not self.enabled or task_type not in self.task_types:
            return None
        with self._lock:
            arms = dict(self.arms)
            total = self.sample_count
        if not arms:
            return None
        x = featurize(text, task_type)
        loaded = self._loaded_models()
        predictions: dict[str, tuple[float, float]] = {}
        for candidate in self.candidates:
            model = arms.get(candidate) or ArmModel(candidate)
            mean, var = model.predict(x)
            if loaded and candidate not in loaded:
                mean -= self.switch_penalty
            predictions[candidate] = (mean, var)
        if not predictions:
            return None
        scores = {arm: pred[0] for arm, pred in predictions.items()}
        eligible = [arm for arm in predictions if arm == rule_model or (arms.get(arm) and arms[arm].n >= self.min_samples_per_arm)]
        if not eligible:
            return None
        best = max(eligible, key=lambda arm: scores[arm])
        baseline = rule_model if rule_model in predictions else best
        if best == baseline:
            others = [arm for arm in eligible if arm != best]
            runner = max(others, key=lambda arm: scores[arm]) if others else None
            if runner is None:
                confidence = 0.5
            else:
                spread = math.sqrt(predictions[best][1] + predictions[runner][1])
                confidence = _phi((scores[best] - scores[runner]) / spread)
            self.decisions["shadow_agree"] += 1
            return LearnedRoute(best, confidence, act=False, scores=scores, reason="gelernt: wie llm_routing")
        spread = math.sqrt(predictions[best][1] + predictions[baseline][1])
        confidence = _phi((scores[best] - scores[baseline]) / spread)
        enough = total >= self.min_total_samples and arms.get(best) is not None and arms[best].n >= self.min_samples_per_arm
        act = self.mode == "active" and enough and confidence >= self.confidence_threshold
        if act:
            self.decisions["acted"] += 1
        else:
            self.decisions["shadow_disagree"] += 1
        reason = (f"gelernt: {best} erwartet {scores[best]:.2f} statt {scores[baseline]:.2f} "
                  f"({baseline}), Sicherheit {confidence:.0%}")
        return LearnedRoute(best, confidence, act=act, scores=scores, reason=reason)

    # ------------------------------------------------------------------
    def stats(self) -> dict:
        with self._lock:
            arms = {
                name: {"samples": model.n, "mean_reward": round(model.mean_reward, 3)}
                for name, model in sorted(self.arms.items(), key=lambda item: -item[1].n)
            }
            return {
                "mode": self.mode,
                "trained_at": datetime.fromtimestamp(self.trained_at, tz=timezone.utc).isoformat(timespec="seconds")
                if self.trained_at else None,
                "samples": self.sample_count,
                "sample_kinds": dict(self.sample_kinds),
                "arms": arms,
                "candidates": list(self.candidates),
                "task_types": list(self.task_types),
                "min_samples_per_arm": self.min_samples_per_arm,
                "min_total_samples": self.min_total_samples,
                "confidence_threshold": self.confidence_threshold,
                "evaluation": dict(self.evaluation),
                "decisions": dict(self.decisions),
                "ready": self.sample_count >= self.min_total_samples
                and sum(1 for c in self.candidates if self.arms.get(c) and self.arms[c].n >= self.min_samples_per_arm) >= 2,
            }

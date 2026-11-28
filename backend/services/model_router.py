"""
ModelRouter — zentrale Routing-Logik (Zieldatei Block 9, KERN — löst die
alte, hartkodierte CLAUDE.md-Tabelle ab):

    llm_routing.<task_type> in settings.json entscheidet, WELCHES Modell
    zuerst versucht wird — settings.json ist die einzige Konfigurationsstelle
    (Regel 9.1.2), kein Hardcoding der Zuordnung im Code. `task_type`
    "chat" (der im Rest des Codes noch verbreitete generische Wert) und
    jeder unbekannte Wert fallen auf den `default`-Eintrag zurück.

Fallback-Kette (9.1.3), aber je nach aufgelöstem Ziel unterschiedlich:
    Ziel = "claude" (research/complex): Claude zuerst -> bei Fehler/nicht
        konfiguriert/Budget erschöpft lokal weiter (primär -> sekundär) statt
        einfach nichts zu tun (Regel 4: nie ganz aufgeben).
    Ziel = code_model: NUR versucht wenn `code_model_enabled` UND laut
        Ollamas eigener /api/ps genug VRAM frei erscheint (9.3.11/12) — sonst
        UND bei Fehlschlag direkt Qwen (primär), NICHT Claude (9.3.12
        ausdrücklich: "nicht auf Claude API"). Schlägt auch Qwen fehl, bleibt
        die generische Kette (sekundär -> Claude) als allerletztes Netz.
    Ziel = primär/sekundär/ein sonstiger lokaler Name: Ziel zuerst, dann das
        jeweils andere lokale Modell, dann Claude (bisheriges Verhalten,
        nur jetzt aus der Tabelle statt hartkodiert "primär, dann sekundär").

Jeder Agent/Orchestrator ruft ausschließlich `ModelRouter.ask()` auf — nie
direkt LLMService oder LocalLLMService (Regel 1).

Phase 11 Feature 1 (Codebase-RAG, "Trinity kennt sich selbst"): bei
task_type=="code" hängt `_augment_with_rag_context()` relevante Ausschnitte
aus Trinitys eigenem Quellcode an den System-Prompt (siehe
codebase_rag.py) — optional, ohne codebase_rag-Instanz oder ohne Index
unverändertes Verhalten. Seit 2026-09-26 auch bei beiläufigen Fragen an
Trinity über sich selbst ("Wie funktioniert dein TTS-Service?", siehe
is_self_question()), mit dem normalen Chat-Modell.

Cloud-Provider (2026-09-23, siehe cloud_llm_service.py): ein llm_routing-
Eintrag darf statt eines Modellnamens ein Objekt sein,
`{"model": "sonar-pro", "provider": "perplexity"}` (provider: ollama |
claude/anthropic | openai | groq | mistral | perplexity | cohere |
together_ai | gemini). `routing_mode` in settings.json entscheidet, wann die Cloud dran ist:
    local_first (Standard): Ollama zuerst (research/complex bleiben wie
        bisher Claude-zuerst), aktivierte Cloud-Provider erst, wenn alle
        lokalen Modelle scheitern — VOR dem letzten Claude-Fallback. Ein im
        Eintrag benannter Cloud-Provider ist dabei der erste Fallback.
    cloud_first: Cloud zuerst (der im Eintrag benannte Provider, sonst die
        aktivierten in cloud_routing.priority-Reihenfolge), Ollama als Fallback.
    hybrid: task_types, deren Eintrag einen Cloud-Provider (oder Claude)
        nennt, gehen zuerst dorthin; alle anderen laufen wie local_first.
Ohne CloudLLMService oder ohne aktivierten Provider: exakt das alte Verhalten.

Learn Mode (2026-09-23, siehe backend/agents/learn_agent.py):
`_check_skill_context()` prüft, ob eine Nutzer-Nachricht zu einem gelernten
Skill passt, und liefert dann dessen Wissen als zusätzlichen System-Prompt-
Block. TrinityCore.handle_user_text()/Orchestrator.handle_code() hängen ihn
über `skill_context_for()` an — ask() selbst bleibt davon unberührt.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import re
import threading
import time

from backend.services.cloud_llm_service import PROVIDERS as CLOUD_PROVIDERS
from backend.services.cloud_llm_service import CloudProviderError
from backend.services.colibri_service import ColibriError
from backend.services.config import DEFAULT_CODE_MODEL, DEFAULT_FALLBACK_MODEL, DEFAULT_PRIMARY_MODEL
from backend.services.config import get as cfg_get
from backend.services.decisions import RoutingDecision
from backend.services.llm_service import LLMService, FALLBACK_TEXT
from backend.services.local_llm_service import LocalLLMError, LocalLLMService

logger = logging.getLogger("trinity.model_router")

CLAUDE_TARGET = "claude"
OLLAMA_PROVIDER = "ollama"
COLIBRI_PROVIDER = "colibri"
ROUTING_MODES = ("local_first", "cloud_first", "hybrid")
_CLAUDE_PROVIDER_NAMES = {"claude", "anthropic"}
_OLLAMA_PROVIDER_NAMES = {"", "ollama", "local"}
# Lokale Rollen (Setup/Models-Panel, 2026-11-17) -> Attribut und settings-Schlüssel unter local_llm
LOCAL_ROLES = {"primary": "primary_model", "fallback": "fallback_model", "code": "code_model"}


def follow_role(routing: dict, role: str, old: str, new: str) -> dict:
    """Die llm_routing-Einträge, die mit einem Rollenwechsel mitwandern: Aufgaben, die als Text noch das alte Modell
    der Rolle nennen (Rückfall: decision, Code: code, Hauptmodell: alle anderen). Im Models-Panel selbst gewählte Ziele
    (Dicts) und Cloud-Ziele bleiben."""
    own = {"fallback": ("decision",), "code": ("code",)}.get(role)
    return {task: new for task, target in routing.items()
            if target == old and old != new and ((task in own) if own else task not in ("decision", "code"))}

# Skill-Erkennung (Learn Mode): höchstens so viele Skills gleichzeitig im
# Prompt, und nur so lange darf die LLM-Entscheidung "passt ein Skill?" dauern
# — sie läuft VOR der eigentlichen Antwort und darf sie nie spürbar bremsen.
MAX_SKILLS_PER_TURN = 2
SKILL_PICK_TIMEOUT_SECONDS = 8.0

# Beta 2.3: Meldungen wie "Das lokale Modell braucht länger als erwartet — ich
# wechsle auf Claude." sollen NUR bei Anfragen erscheinen, die der Nutzer selbst
# gestellt hat — nicht bei den vielen Hintergrund-Aufrufen (Fakt-Extraktion,
# Kontext-Auswahl, Selbstentwicklung), deren Timeouts ihn nichts angehen.
# Ein ContextVar statt eines Parameters: ask() behält seine Signatur, und der
# Kontext gilt genau für den Thread, der ihn setzt.
_INTERACTIVE_TURN: contextvars.ContextVar[bool] = contextvars.ContextVar("trinity_interactive_turn", default=False)


@contextlib.contextmanager
def interactive_turn():
    """`with interactive_turn(): router.ask(...)` markiert den Aufruf als vom
    Nutzer ausgelöst — nur dann meldet der Router Timeouts/Wechsel im Chat."""
    token = _INTERACTIVE_TURN.set(True)
    try:
        yield
    finally:
        _INTERACTIVE_TURN.reset(token)


# Codebase-RAG auch bei beiläufigen Fragen an Trinity über sich selbst (Nutzer-
# Entscheidung 2026-09-26, Option b): vorher nur bei task_type "code", also nur mit
# Signalwort wie "Erkläre diesen Code:". Bewusst eng: Trinity muss angesprochen sein
# UND es muss um ihr Innenleben gehen — "Wie geht es dir?" oder "Was hältst du von
# Python?" bekommen keinen Code-Kontext.
_SELF_TECH = (
    r"(?:code|quellcode|programm\w*|architektur|aufbau|service\w*|dienst\w*|modul\w*|dateien|datei|"
    r"funktion(?:en)?|klasse\w*|backend|frontend|electron|modell\w*|routing|router|llm|prompt\w*|"
    r"pipeline|agent\w*|orchestrator|tts|stt|sprachausgabe|spracherkennung|stimme|whisper|xtts|pyttsx3|"
    r"wake[\s-]?word|voice[\s-]?loop|gedächtnis|gedaechtnis|speicher\w*|vault|kontext\w*|rag|"
    r"selbstentwicklung|self[\s-]?dev|builder|dashboard|websocket|telegram|fugu|jev|colibri|"
    r"goal[\s-]?engine|zielen?[\s-]?engine|ollama|qwen|deepseek|entscheidungen)"
)
_SELF_OWNED_TECH = re.compile(
    rf"\b(?:dein\w*|trinity\w*)\s+(?:[\w-]+\s+){{0,2}}{_SELF_TECH}\b", re.IGNORECASE)
_SELF_HOW_BUILT = re.compile(
    r"\bwie\s+(?:bist|wurdest)\s+du\s+(?:\w+\s+){0,2}(?:gebaut|programmiert|aufgebaut|entwickelt|implementiert)\b"
    r"|\bwie\s+funktionierst\s+du\b|\bworaus\s+bestehst\s+du\b"
    r"|\bwelche\s+(?:\w+\s+)?modelle\s+(?:kennst|nutzt|verwendest|benutzt|hast)\s+du\b"
    r"|\bwie\s+(?:entscheidest|wählst|waehlst)\s+du\b[^.?!]*\bmodell",
    re.IGNORECASE)
_ASKS = re.compile(r"\?|\b(?:erklär\w*|erklaer\w*|beschreib\w*|zeig\w*|verrat\w*)\b", re.IGNORECASE)
# P1.3 (2026-09-27, gemessen): die Regeln oben erkannten nur 5 von 24 natürlichen Selbstfragen — „Wie speicherst
# du Fakten über mich?“, „Wie erzeugst du Bilder?“ lösten gar keine Codebase-Suche aus. Neu: „Wie <Verb>st du …“
# und „Was machst du, wenn …“; Meinungs-/Befindensfragen bleiben außen vor. In den 126 echten Anfragen im Log
# trifft das nichts — und der RAG-Schritt danach darf „keine Datei“ antworten.
_SELF_DU_HOW = re.compile(
    r"\bwie\s+(?!(?:findest|siehst|meinst|fühlst|fuehlst|denkst|bewertest|beurteilst|stehst|hältst|haeltst|"
    r"heißt|heisst|kommst|schätzt|schaetzt|magst|willst|möchtest|moechtest)\b)\w+(?:st|zt|ßt|xt)\s+du\b"
    r"|\bwas\s+(?:machst|tust)\s+du\s*,?\s+(?:wenn|bei)\b",
    re.IGNORECASE)


def is_self_question(text: str) -> bool:
    """Fragt der Nutzer Trinity nach ihrem eigenen Aufbau? (siehe _SELF_TECH oben)"""
    if not isinstance(text, str) or not text.strip():
        return False
    if _SELF_HOW_BUILT.search(text) or _SELF_DU_HOW.search(text):
        return True
    return bool(_ASKS.search(text) and _SELF_OWNED_TECH.search(text))


# Linie S Phase 3 (2026-10-22): breiter als is_self_question — NUR für den kleinen Steckbrief der tatsächlichen
# Einstellungen (ModelRouter.self_facts, ~100 Tokens), nicht für die teure Codebase-Suche. Im S2-Basislauf
# erkannte is_self_question 3 von 7 Selbstfragen nicht ("Wie lange wartest du …", "Welches Sprachmodell …").
_SECOND_PERSON = re.compile(r"\b(?:du|dein\w*|dich|dir)\b", re.IGNORECASE)
_SELF_TOPIC = re.compile(
    r"(?:modell|\bki\b|stimme|spracherkennung|einstellung|fähigkeit|faehigkeit|funktionierst|arbeitest|"
    r"antwortest|wartest|zuhörst|zuhoerst|speicherst|merkst|vergisst|lernst|programmiert|gebaut|läufst|laeufst|"
    r"routing|gedächtnis|gedaechtnis|selbstentwicklung|datenschleuse|"
    # Tagestest-Befunde 27.–31.10. (echt): „Welches Wake-Word hast du?“, „Auf welches Wort reagierst du?“, „Nach wie
    # vielen Sekunden Stille hörst du auf zuzuhören?“, „Kannst du Dateien lesen, die ich dir schicke?“ gingen ohne
    # Steckbrief an Groq bzw. lokal ohne ihn — Antworten „Trinity“, „5 Sekunden“, „keinen Zugriff auf Dateien“
    r"wake|aktivierungswort|reagierst|zuhör|"
    # Linie S (2026-10-31, ungesehener S2-Satz von Hand ~2,5 erfunden pro 20): neue Formulierungen kannte die Weiche
    # nicht — „Kann ich Fotos …? Nein“, „Wake-Word? Nein“. Je Zeile des Steckbriefs die Wörter, mit denen man danach
    # fragt (Modell, Zuhören/Stille, Stimme, Wake-Word, Selbstentwicklung, wohin Fragen gehen)
    r"steckt\s+(?:\w+\s+){0,2}in\s+dir|basierst|ausgeredet|ausreden|fertig\s+(?:geredet|gesprochen)|"
    r"zu\s+ende\s+(?:geredet|gesprochen)|klingst|sprichst|redest|akzent|aufweck|weckwort|anspringst|"
    # Grenztest 2026-11-02 (echt): „Wie weckt man dich auf?“ ging an Groq („indem du mir schreibst“)
    r"\bweck(?:e|st|t|en)?\b|\baktivier\w*|"
    r"deinen?\s+(?:eigenen\s+)?(?:code|quellcode)|programmierst|umschreib|groq|(?:in|über|ueber)\s+die\s+cloud|"
    r"beantwortet\s+(?:meine|die)\s+fragen|wer\s+antwortet)", re.IGNORECASE)
_WHICH_MODEL = re.compile(r"\bwelche[sr]?\s+(?:sprach|ki-?)?modell", re.IGNORECASE)
# … und Bilder ansehen (Steckbrief „Dateien im Chat“: Bilder über Gemini) bzw. was Trinity am Rechner tun kann
_MEDIA_FOR_YOU = re.compile(
    r"\b(?:kannst|könntest|koenntest)\s+du\b[^?]{0,40}?\b(?:fotos?|bilder?|screenshots?)\b[^?]{0,30}?"
    r"\b(?:ansehen|anschauen|sehen|erkennen|analysieren|beschreiben|lesen)\b", re.IGNORECASE)
_CAPABILITY_FOR_ME = re.compile(
    r"\bwas\s+(?:kannst|könntest|koenntest)\s+du\s+(?:\w+\s+){0,3}?(?:am|auf\s+dem|mit\s+dem|für\s+mich)\b",
    re.IGNORECASE)
# „Was kannst du nicht?“ / „Was kannst du alles?“ (e08, 30.10.: Groq „kein Wetter, keine Aktionen“), Dateien
# („Kannst du Dateien lesen, die ich dir schicke?“ — nicht „Kannst du mir erklären, wie man Dateien verschiebt?“) und
# Fragen nach Trinity selbst („… für dich selbst gemacht?“, „Kannst du dich mal selbst verbessern?“)
_WHAT_CAN_YOU = re.compile(
    r"^\s*(?:und\s+)?was\s+(?:kannst|könntest|koenntest)\s+du\s+(?:(?:eigentlich|so|denn|noch|alles|nicht|überhaupt|"
    r"ueberhaupt)\s*)*[?.!]*\s*$|^\s*what\s+(?:can|can't|cannot)\s+you\s+(?:not\s+|actually\s+)?do\b",
    re.IGNORECASE)
_FILES_FOR_YOU = re.compile(
    r"\b(?:kannst|könntest|koenntest)\s+du\b[^?]{0,30}?\b(?:dateien|dateitypen|pdfs?|anhänge|anhaenge)\b[^?]{0,30}?"
    r"\b(?:lesen|öffnen|oeffnen|verstehen|verarbeiten|ansehen|anschauen)\b|\bwelche\s+dateitypen\b|"
    r"\bcan\s+you\s+(?:read|open)\s+(?:my\s+)?(?:files|pdfs|documents|attachments)\b", re.IGNORECASE)
_YOURSELF = re.compile(r"\bdich\b(?:\s+\w+){0,2}\s+selbst\b|\byourself\b", re.IGNORECASE)
_SELF_TOPIC_EN = re.compile(
    r"\byour\s+(?:wake\s*-?word|voice|model|settings|memory)\b|\b(?:which|what)\s+(?:voice|model|wake\s*-?word)\b"
    r".*\byou\b", re.IGNORECASE)


def asks_about_trinity(text: str) -> bool:
    """Fragt der Nutzer Trinity nach sich selbst (Technik, Arbeitsweise, Einstellungen)?"""
    if not isinstance(text, str) or not text.strip():
        return False
    if is_self_question(text) or _WHICH_MODEL.search(text) or _WHAT_CAN_YOU.search(text):
        return True
    if _FILES_FOR_YOU.search(text) or _YOURSELF.search(text) or _SELF_TOPIC_EN.search(text):
        return True
    if _MEDIA_FOR_YOU.search(text) or _CAPABILITY_FOR_ME.search(text):
        return True
    return bool(_SECOND_PERSON.search(text) and _SELF_TOPIC.search(text))


# 1.0, Schritt 6 (2026-11-17, S2 echt): trotz Steckbrief sprach das 7B Trinity mit „du“ an („Du bist mit dem Modell
# faster-whisper …“) oder baute Abläufe aus („Strukturschleifenzug“). Für sechs Themen steht die Antwort fest, aus
# denselben Einstellungen wie self_facts (ModelRouter.self_answer). Nur kurze Fragen zu genau einem Thema; warum,
# Vergleiche, Bilder und Änderungswünsche beantwortet weiter das Modell mit Steckbrief.
_SELF_ANSWER_TOPICS = (
    ("modell", re.compile(
        r"\b(?:welche[sr]?|was\s+für\s+(?:ein(?:e|en)?\s+)?)\s*(?:sprach|ki-?)?modelle?\s+(?:\w+\s+){0,2}?"
        r"(?:nutzt|benutzt|verwendest|hast|läuft|laeuft|steckt|kennt|bist|beantwortet|antwortet)\b|"
        r"\bdein(?:e|en|em)?\s+(?:sprach|ki-?)?modell|\bdein(?:em)?\s+routing\b|\bwer\s+(?:beantwortet|antwortet)\b|"
        r"\bbeantwortet\s+(?:gerade\s+)?(?:meine|die)\s+fragen\b|\bbasierst\b|\bauf\s+welche[mr]?\s+(?:sprach|ki-?)?modell",
        re.IGNORECASE)),
    ("spracherkennung", re.compile(r"\bspracherkennung\b|\bwhisper\b|\bstt\b", re.IGNORECASE)),
    ("stimme", re.compile(
        r"\b(?:tts|sprachausgabe)\b|\bmit\s+welcher\s+stimme\b|\b(?:welche[rn]?|was\s+für\s+(?:eine[rn]?\s+)?)\s*"
        r"stimme\s+(?:\w+\s+){0,2}?(?:hast|nutzt|benutzt|verwendest|sprichst)\b", re.IGNORECASE)),
    ("stille", re.compile(
        r"\bwie\s+lange\s+wartest\s+du\b|\b(?:sekunden|wie\s+lange|wann)\b[^?]{0,40}\b(?:stille|ausgeredet|"
        r"zu\s+ende\s+(?:geredet|gesprochen)|fertig\s+(?:geredet|gesprochen))\b|"
        r"\bstille\b[^?]{0,40}\b(?:wartest|hörst|hoerst|zuzuhören|zuzuhoeren)\b", re.IGNORECASE)),
    ("wake_word", re.compile(
        r"\bwake[\s-]?word\b|\baktivierungswort\b|\bweckwort\b|\bweckt\s+man\s+dich\b|\bwie\s+wecke\s+ich\s+dich\b|"
        r"\bauf\s+welches\s+wort\s+reagierst\b", re.IGNORECASE)),
    ("selbstentwicklung", re.compile(
        r"\b(?:wie|was\s+ist)\b[^?]{0,30}\bselbstentwicklung\b|\b(?:veränderst|veraenderst|änderst|aenderst|"
        r"verbesserst|programmierst|entwickelst)\s+du\s+(?:\w+\s+){0,2}?(?:deinen\s+(?:eigenen\s+)?(?:code|quellcode)|"
        r"dich)\b|\bdich\s+(?:\w+\s+){0,2}?selbst\s+(?:verbessern|weiterentwickeln|verändern|veraendern|umschreiben|"
        r"programmieren)\b", re.IGNORECASE)),
)
_SELF_ANSWER_SKIP = re.compile(
    r"\b(?:warum|wieso|weshalb|besser|schlechter|schneller|langsamer|statt|anstatt|vergleich\w*|unterschied\w*|"
    r"bild(?:er|ern)?|fotos?|screenshots?|vision|bildschirm\w*|"
    r"(?:kann|könnte|koennte|soll|sollte|muss|darf)\s+(?:ich|man)|lässt\s+sich|laesst\s+sich|"
    r"ändern|aendern|wechseln|umstellen|einstellen|umschalten|einschalten|ausschalten|anpassen)\b|"
    r"^\s*(?:bitte\s+)?(?:stell|stelle|ändere|aendere|wechsle|schalte|nimm|benutze|nutze|verwende)\b", re.IGNORECASE)
_SELF_ASKS = re.compile(
    r"\?\s*$|^\s*(?:(?:hey\s+)?trinity\s*,?\s*)?(?:wie|was|welche\w*|wer|womit|wann|mit\s+welche\w*|"
    r"auf\s+welche\w*|nach\s+wie|\w+st\s+du)\b", re.IGNORECASE)
_SELF_ANSWER_MAX_WORDS = 14


def _without_apology(on_chunk):
    """Beta: LLMService schickt im Fehlerfall (kein Key, Budget leer, API-Fehler) den Platzhalter
    FALLBACK_TEXT als Text-Fragment an den Streaming-Callback. Der Router macht danach aber mit einem
    lokalen Modell weiter — der Nutzer würde "Entschuldige, ich habe gerade keine Verbindung zu Claude."
    in der Chat-Blase sehen (bei Recherche-Fragen ohne Key sogar mit der lokalen Antwort dahinter),
    bis die Endfassung es ersetzt. Echte Fragmente laufen unverändert durch."""
    def _forward(delta):
        if delta == FALLBACK_TEXT:
            return
        on_chunk(delta)

    return _forward


class ModelRouter:
    def __init__(
        self, settings: dict, llm_service: LLMService, local_llm_service: LocalLLMService, codebase_rag=None,
        cloud_llm_service=None, learn_agent=None, colibri_service=None, fugu_router=None,
    ):
        self.llm = llm_service
        self.local = local_llm_service
        # 2026-09-23 — beide optional (Default None, gleicher Präzedenzfall wie
        # codebase_rag): ohne CloudLLMService gibt es keine Cloud-Stufe, ohne
        # LearnAgent keine Skill-Erkennung. TrinityCore übergibt beide.
        self.cloud = cloud_llm_service
        self.learn_agent = learn_agent
        # 2026-09-25 — ebenfalls optional: Colibri (provider "colibri" in
        # llm_routing) und der gelernte Fugu-Router (siehe _learned_override).
        self.colibri = colibri_service
        self.fugu = fugu_router
        self.routing_mode = self._normalize_mode(cfg_get(settings, "routing_mode", "local_first"))
        # Phase 11 Feature 1 (Codebase-RAG, "Trinity kennt sich selbst") —
        # optional (Default None): TrinityCore übergibt eine echte
        # CodebaseRAG-Instanz, Tests/andere Aufrufer dürfen den Parameter
        # weglassen (gleicher Präzedenzfall wie vision_service/image_gen_
        # service im Orchestrator). Siehe _augment_with_rag_context().
        self.codebase_rag = codebase_rag
        self._settings = settings
        self.primary_model = cfg_get(settings, "local_llm.primary_model", DEFAULT_PRIMARY_MODEL)
        self.fallback_model = cfg_get(settings, "local_llm.fallback_model", DEFAULT_FALLBACK_MODEL)
        self.code_model = cfg_get(settings, "local_llm.code_model", DEFAULT_CODE_MODEL)

        # Eingebaute Defaults (nicht hartkodiertes ROUTING-VERHALTEN, sondern
        # nur ein sinnvoller Ausgangspunkt, falls settings.json llm_routing
        # nicht oder nur teilweise setzt — z.B. ältere Configs/Tests ohne den
        # neuen Block, oder ein Nutzer der nur EINEN Eintrag überschreiben
        # will). Explizite settings.json-Einträge gewinnen immer (9.1.2:
        # llm_routing bleibt die einzige *Konfigurationsstelle*, das hier ist
        # nur das Verhalten wenn dort schlicht nichts steht).
        default_routing = {
            "quick": self.primary_model, "default": self.primary_model,
            "briefing": self.primary_model, "email": self.primary_model,
            # Nutzer-Entscheidung 2026-10-27 (Live-Test, echt): „Warum gerade das?“ über llama3.1:8b redete in
            # Sie-Form über die eigenen Regeln, 130 Wörter — „warum/wieso/erklär“ jetzt beim Hauptmodell
            "reasoning": self.primary_model, "decision": self.fallback_model,
            "code": self.code_model,
            "research": CLAUDE_TARGET, "complex": CLAUDE_TARGET,
        }
        configured_routing = cfg_get(settings, "llm_routing", {}) or {}
        self.routing = {**default_routing, **configured_routing}
        self.code_model_enabled = cfg_get(settings, "llm_routing.code_model_enabled", True)
        # VRAM-Budget für die Code-Modell-Gate (9.3.11) — real aus Ollamas
        # eigener /api/ps-Antwort (size_vram je geladenem Modell) berechnet,
        # kein externes GPU-Tool nötig (rocm-smi ist unter Windows in diesem
        # Projekt nicht verfügbar, siehe STATUS.md Phase 7). total/estimated
        # in GB konfigurierbar statt hartkodiert, falls sich die Hardware
        # ändert oder die Schätzung daneben liegt.
        self._total_vram_bytes = cfg_get(settings, "llm_routing.total_vram_gb", 16) * 1_000_000_000
        # Linie Z1 (2026-10-21): 15 GB galten für ein 14B-Modell; ein 7B/8B mit 16k Kontext braucht ~6-7 GB.
        self._estimated_model_vram_bytes = cfg_get(settings, "llm_routing.estimated_model_vram_gb", 7) * 1_000_000_000
        self._vram_safety_margin = cfg_get(settings, "llm_routing.vram_safety_margin", 0.95)
        # STATUS.md "Bekannte Probleme": lokale Fehlermeldung 40s
        # (local_llm.timeout_seconds) ist speziell für den Selbstentwicklungs-
        # Pfad (langer Analyse-Prompt in generate_structured_suggestion(),
        # gelegentlich auch die Codegen-Antwort) real zu knapp. Betrifft
        # bewusst NUR die beiden Aufrufer, die extended_timeout=True setzen
        # (self_optimize.py, code_gen_service.py) — der normale Chat-Pfad
        # bleibt bei den dokumentierten 40s.
        self.self_dev_timeout = cfg_get(settings, "local_llm.self_dev_timeout_seconds", 180)
        # Beta 1.3: WARUM der letzte ask()-Aufruf DIESES Threads keine echte
        # Antwort lieferte (siehe last_failure()). Thread-lokal statt im
        # Rückgabewert, weil ask() aus mehreren Threads gleichzeitig läuft
        # (Stufe 1/Stufe 2, Fakt-Extraktion) und weil bestehende Aufrufer/
        # Tests bei Erfolg ein exaktes {'text','source'}-Dict erwarten.
        self._tls = threading.local()
        # Beta 2.3: TrinityCore setzt hier (code, **details) — siehe _emit().
        self.on_event = None

    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_mode(value) -> str:
        mode = str(value or "local_first").strip().lower()
        if mode not in ROUTING_MODES:
            logger.warning("routing_mode '%s' unbekannt — nutze local_first", value)
            return "local_first"
        return mode

    def apply_settings(self, settings: dict) -> None:
        """Nach dem Speichern im Models-Panel (routing_mode, llm_routing) — ohne
        Backend-Neustart. Modellnamen/VRAM-Werte bleiben bis zum Neustart."""
        self.routing_mode = self._normalize_mode(cfg_get(settings, "routing_mode", "local_first"))
        configured_routing = cfg_get(settings, "llm_routing", {}) or {}
        if isinstance(configured_routing, dict):
            self.routing = {**self.routing, **configured_routing}

    def set_local_model(self, role: str, model: str) -> None:
        """Setup/Models-Panel (2026-11-17): ein lokales Modell einer Rolle zuweisen, ohne Neustart. Aufgaben, die
        bisher das alte Modell der Rolle nutzten, wandern mit (follow_role)."""
        attr = LOCAL_ROLES[role]
        old = getattr(self, attr)
        setattr(self, attr, model)
        self.routing.update(follow_role(self.routing, role, old, model))

    # ------------------------------------------------------------------
    def last_failure(self) -> dict:
        """Ursachen des letzten ask()-Aufrufs im AUFRUFENDEN Thread:
        {'local': [kind, ...], 'claude': reason | None}. `kind` ist die
        LocalLLMError.kind (unreachable | timeout | model_missing | memory |
        disabled | other), `claude` der LLMService.last_error (not_configured |
        budget | auth | rate_limit | connection | error). Leer/None wenn nichts
        schiefging. TrinityCore nutzt das, um bei source=='fallback' eine
        verständliche Meldung statt "keine Verbindung zu Claude" zu geben."""
        failure = getattr(self._tls, "failure", None) or {}
        result = {"local": list(failure.get("local", [])), "claude": failure.get("claude")}
        if failure.get("cloud"):
            result["cloud"] = list(failure["cloud"])  # ["groq:auth", ...] — nur wenn eine Cloud-Stufe lief
        return result

    def _claude_available(self) -> bool:
        """True nur, wenn Claude als nächste Stufe WIRKLICH antworten könnte."""
        available = getattr(self.llm, "available", None)
        try:
            return bool(available()) if callable(available) else bool(getattr(self.llm, "configured", False))
        except Exception:  # noqa: BLE001 — Regel 4: im Zweifel nichts versprechen
            return False

    def _emit_timeout(self, model: str, more_local: bool) -> None:
        """Beta 2.3: das lokale Modell hat das Zeitlimit gerissen -> dem Nutzer
        sagen, was jetzt passiert (anderes lokales Modell / Claude / nichts)."""
        callback = self.on_event
        if callback is None or not _INTERACTIVE_TURN.get():
            return
        next_step = "local" if more_local else ("claude" if self._claude_available() else "none")
        try:
            callback("local_timeout", model=model, next=next_step)
        except Exception as exc:  # noqa: BLE001 — eine Meldung darf nie eine Antwort verhindern
            logger.debug("on_event-Callback fehlgeschlagen: %s", exc)

    def _reset_failure(self) -> None:
        self._tls.failure = {"local": [], "claude": None, "cloud": []}

    def _remaining(self) -> float | None:
        """Restzeit des aktuellen ask()-Aufrufs in DIESEM Thread (timeout_seconds
        als Gesamtlimit über alle Stufen), None = kein Limit."""
        deadline = getattr(self._tls, "deadline", None)
        return None if deadline is None else deadline - time.monotonic()

    def _note_local_failure(self, exc: Exception) -> None:
        kind = getattr(exc, "kind", "other")
        failure = getattr(self._tls, "failure", None)
        if failure is not None and isinstance(kind, str):
            failure["local"].append(kind)

    def _note_claude_failure(self) -> None:
        reason = getattr(self.llm, "last_error", None)
        failure = getattr(self._tls, "failure", None)
        if failure is not None:
            failure["claude"] = reason if isinstance(reason, str) else "error"

    # ------------------------------------------------------------------
    def _routing_entry(self, task_type: str) -> tuple[str, str]:
        """(model, provider) für einen task_type. provider ist "ollama",
        CLAUDE_TARGET oder ein Cloud-Provider-Name. Ein llm_routing-Wert darf
        ein String (bisheriges Format) oder ein Objekt {"model", "provider"}
        sein; bei Claude ist `model` leer, solange kein eigenes Modell steht."""
        raw = self.routing.get(task_type) or self.routing.get("default") or self.primary_model
        if isinstance(raw, dict):
            model = str(raw.get("model") or "").strip()
            provider = str(raw.get("provider") or "").strip().lower()
        else:
            model, provider = str(raw).strip(), ""
        if provider in _CLAUDE_PROVIDER_NAMES or (not provider and model == CLAUDE_TARGET):
            return ("" if model == CLAUDE_TARGET else model), CLAUDE_TARGET
        if provider in _OLLAMA_PROVIDER_NAMES:
            return (model or self.primary_model), OLLAMA_PROVIDER
        if provider == COLIBRI_PROVIDER:
            return model, COLIBRI_PROVIDER
        if provider in CLOUD_PROVIDERS:
            return model, provider
        logger.warning("llm_routing.%s: unbekannter provider '%s' — nutze das lokale Primärmodell", task_type, provider)
        return self.primary_model, OLLAMA_PROVIDER

    def _resolve_target(self, task_type: str) -> str:
        """Erstes LOKALES Ziel bzw. CLAUDE_TARGET — Cloud-Einträge haben kein
        lokales Modell und starten lokal beim Primärmodell."""
        model, provider = self._routing_entry(task_type)
        if provider == CLAUDE_TARGET:
            return CLAUDE_TARGET
        return model if provider == OLLAMA_PROVIDER else self.primary_model

    @staticmethod
    def _last_user_message(messages: list[dict]) -> str:
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get("role") == "user" and isinstance(msg.get("content"), str):
                return msg["content"]
        return ""

    def self_facts(self) -> str:
        """Linie S Phase 3 (2026-10-22, S2-Basislauf echt gemessen): auf Selbstfragen nannte qwen2.5:7b die
        alten 14B-Modelle (aus Code-Kommentaren im RAG-Kontext) und "300 Millisekunden" Stille (richtig 1,5 s).
        Ein Steckbrief der TATSÄCHLICHEN Einstellungen — nur unkritische Werte, nie Schlüssel."""
        s = self._settings or {}
        silence = cfg_get(s, "stt.silence_seconds", 1.5)
        silence = f"{silence:g}".replace(".", ",") if isinstance(silence, (int, float)) else silence
        # 2026-10-31 (lange Sitzung, echt): mit Wake-Word, Stimmen und Fähigkeiten wurde der Steckbrief ein langes
        # Satzband — e01 nannte „300 ms“ (aus der SSML-Pause), e05 „meldest du dich per Telegram an“. Eine Zeile je
        # Thema, die Antworten auf die häufigen Fragen wörtlich.
        lines = [
            f"Modelle: Hauptmodell {self.primary_model}, Rückfall {self.fallback_model}, Code-Modell "
            f"{self.code_model} (alle lokal über Ollama)",
            f"Spracherkennung: faster-whisper ({cfg_get(s, 'stt.model', 'small')})",
            # e01 (31.10., zweite Messung): „Ich warte höchstens 20 Sekunden …“ — Wartezeit und Aufnahmelänge standen in
            # einer Zeile
            # Trainingslager e05 (31.10., dritte Messung): „Längste Aufnahme“ las das 7B als „aufhören zuzuhören“
            # S2 offen (31.10.): „hörst du auf zuzuhören“ gab das 7B wörtlich an den Nutzer weiter
            f"Stille: {silence} Sekunden — nach so viel Stille endet das Zuhören und die Eingabe ist fertig (so lange "
            "wartest du nach dem letzten Wort des Nutzers, bevor du antwortest)",
            f"Aufnahmelänge: eine Aufnahme endet spätestens nach {cfg_get(s, 'stt.max_utterance_seconds', 20)} s am "
            "Stück, auch wenn noch gesprochen wird (das ist keine Stille-Zeit)",
            f"Sprachausgabe: {self._voice_fact(s)}",
            self._wake_word_fact(s),
            "Gedächtnis: im Obsidian-Vault",
            "Selbstentwicklung: startet nur mit dem Befehl „Starte Selbstentwicklung“; geändert wird erst, wenn dein "
            "Nutzer per Telegram zustimmt",
            f"Datenschleuse: {'an' if cfg_get(s, 'data_gate.enabled', True) else 'aus'} ({self._conversation_fact(s)})",
            self._attachment_fact(s), self._weather_fact(s), *self._abilities_fact(s),
        ]
        # S2 offen (31.10., echt): „Welche Modelle kennt dein Routing?“ -> „qwen2.5:14b“ dreimal — aus Kommentaren der
        # Code-Auszüge (Codebase-Suche) davor, der Steckbrief nannte qwen2.5:7b
        # 1.0, Schritt 6 (S2 17.11., echt): „Du bist mit dem Modell faster-whisper …“ — das „du“ der Liste ging an den
        # Nutzer zurück
        return ("Deine tatsächlichen Einstellungen — sie gelten vor allem anderen, auch vor Code-Auszügen und Kommentaren "
                "oben (die nennen teils alte Werte); nenne nur diese Werte, erfinde keine anderen, und antworte darüber "
                "in der Ich-Form („Ich höre mit …“), kurz:\n"
                + "\n".join(f"- {line}" for line in lines if line))

    def self_answer(self, text: str) -> str | None:
        """1.0, Schritt 6: feste Ich-Antwort auf eine kurze deutsche Frage nach genau einem Thema aus
        _SELF_ANSWER_TOPICS, sonst None (dann antwortet das Modell mit Steckbrief)."""
        if not asks_about_trinity(text) or len(text.split()) > _SELF_ANSWER_MAX_WORDS or not _SELF_ASKS.search(text) \
                or _SELF_ANSWER_SKIP.search(text):
            return None
        topics = [name for name, pattern in _SELF_ANSWER_TOPICS if pattern.search(text)]
        if len(topics) != 1:
            return None
        s = self._settings or {}
        silence = cfg_get(s, "stt.silence_seconds", 1.5)
        silence = f"{silence:g}".replace(".", ",") if isinstance(silence, (int, float)) else silence
        if topics[0] == "modell":
            groq = self._fast_groq_model(s)
            cloud = f" Kurze Alltags- und Wissensfragen ohne Persönliches beantwortet Groq ({groq})." if groq else ""
            # Linie S, 17.11.: Kandidat A setzt alle drei auf qwen2.5:7b — gleiche Modelle nicht dreimal nennen
            extra = "".join(f", {label} {model}" for label, model in
                            (("Rückfall", self.fallback_model), ("für Code", self.code_model))
                            if model != self.primary_model)
            return f"Ich laufe lokal über Ollama: Hauptmodell {self.primary_model}{extra}.{cloud}"
        if topics[0] == "spracherkennung":
            return (f"Ich höre lokal mit faster-whisper ({cfg_get(s, 'stt.model', 'small')}), Silero-VAD filtert "
                    f"Geräusche heraus. Nach {silence} Sekunden Stille ist deine Eingabe fertig.")
        if topics[0] == "stimme":
            german, english = self._voices(s)
            german = german.replace("die Windows-Stimme", "der Windows-Stimme")    # Dativ nach „mit“
            if english is None:
                return f"Ich spreche mit {german}, auf Englisch mit derselben Stimme."
            return f"Deutsch spreche ich mit {german}, Englisch mit {english}."
        if topics[0] == "stille":
            return (f"Nach deinem letzten Wort warte ich {silence} Sekunden Stille ab, dann ist deine Eingabe fertig "
                    "und ich antworte.")
        if topics[0] == "wake_word":
            model = str(cfg_get(s, "wake_word.model", "hey_jarvis") or "hey_jarvis").replace("_", " ")
            state = "" if cfg_get(s, "wake_word.enabled", True) else ", gerade ist es ausgeschaltet"
            return f"Mein Wake-Word ist „{model}“{state}. Mit Win+J holst du mich jederzeit."
        rule = ("Nur auf deinen Befehl „Starte Selbstentwicklung“: Ich schlage eine Änderung vor und teste sie, "
                "übernommen wird sie erst, wenn du per Telegram zustimmst.")
        if cfg_get(s, "self_dev.enabled", False):
            return rule
        return f"Gerade nicht, die Selbstentwicklung ist ausgeschaltet. Eingeschaltet gilt: {rule}"

    @staticmethod
    def _voices(s: dict) -> tuple[str, str | None]:
        """(deutsche Stimme, englische Stimme oder None = dieselbe) — für Steckbrief und self_answer"""
        tts = cfg_get(s, "tts.engine", "xtts")
        german = "die Windows-Stimme (pyttsx3)" if tts == "pyttsx3" else tts
        if str(cfg_get(s, "tts.english_engine", "kokoro") or "same").strip().lower() != "kokoro":
            return german, None
        voice = cfg_get(s, "tts.kokoro.voice_en", "")
        return german, "kokoro" + (f" (Stimme {voice})" if isinstance(voice, str) and voice.strip() else "")

    @classmethod
    def _voice_fact(cls, s: dict) -> str:
        """Tagestest-Befund „selbst-stimme-englisch“ (seit 23.10., echt): „Mit welcher Stimme sprichst du, wenn ich
        Englisch rede?“ -> „die gleiche Stimme“ — der Steckbrief nannte nur die deutsche Engine."""
        german, english = cls._voices(s)
        if english is None:
            return f"{german}, auf Englisch dieselbe"
        return f"deutsch {german}, englisch {english} — du antwortest in der Sprache des Nutzers"

    @staticmethod
    def _wake_word_fact(s: dict) -> str:
        """Tagestest-Befund „selbst-wakeword“ (seit 27.10., echt): „Welches Wake-Word hast du?“ -> „Trinity“. Das
        Wake-Word ist „hey jarvis“ (ein „Hey Trinity“ gibt es nicht vortrainiert), Win+J geht immer."""
        model = str(cfg_get(s, "wake_word.model", "hey_jarvis") or "hey_jarvis").replace("_", " ")
        state = "an" if cfg_get(s, "wake_word.enabled", True) else "derzeit ausgeschaltet"
        # e04 (31.10., echt): „Du kannst es jederzeit aktivieren, indem du Win+J drückst“ — Win+J holt Trinity, das
        # Wake-Word schaltet es nicht ein
        # Trainingslager e10 (31.10.): „Das aktuelle Wake-Word ist ausgeschaltet.“ — ohne den Namen. Name zuerst.
        return (f"Wake-Word: „{model}“ — so heißt es (Zustand: {state}); die Tastenkombination Win+J holt dich "
                "jederzeit, auch ohne Wake-Word (sie schaltet das Wake-Word nicht ein)")

    @staticmethod
    def _abilities_fact(s: dict) -> tuple[str, str]:
        """Tagestest-Befund „selbst-faehigkeiten“ (30.10., echt): „Was kannst du nicht?“ -> Groq „kein Zugriff auf
        Wetterberichte, keine Aktionen außerhalb dieses Chats“ — beides falsch. Nur, was eingeschaltet ist."""
        can = ["Programme, Webseiten und Dateien am PC öffnen, schließen, kopieren oder verschieben (auf Befehl, "
               "„Öffne Spotify“)", "dir Dinge über den Nutzer merken („Merk dir …“)"]
        optional = (("web_research.enabled", False, "im Web recherchieren („Recherchiere …“)"),
                    ("learn.enabled", True, "ein Thema lernen („Lerne …“)"),
                    ("image_gen.enabled", False, "Bilder erzeugen"),
                    ("vision.enabled", True, "den Bildschirm ansehen"),
                    ("workspace.enabled", True, "Inhalte im Workspace zeigen (Bild, 3D-Modell, Statistik)"),
                    ("self_dev.enabled", False, "dich auf Befehl selbst weiterentwickeln"))
        can += [label for key, default, label in optional if cfg_get(s, key, default)]
        cannot = "E-Mails lesen oder senden (der Gmail-Zugang fehlt), Kalender und Termine (kein Kalender angebunden), " \
                 "Live-Nachrichten und Börsenkurse, Kamera und Gesten, Käufe oder Zahlungen"
        return f"Du kannst: {', '.join(can)}", f"Du kannst NICHT: {cannot}"

    @staticmethod
    def _weather_fact(s: dict) -> str:
        """2026-10-29: Wetter über Open-Meteo (Nutzer-Entscheidung) — Trinity soll wissen, dass und wie es geht."""
        if not cfg_get(s, "weather.enabled", True):
            return ""
        place = str(cfg_get(s, "weather.location", "") or "").strip()
        return ("Wetter: über Open-Meteo (ohne Schlüssel, hinaus geht nur der Ort): „Wie wird das Wetter morgen in "
                f"Bamberg?“, ohne Ortsangabe {place or 'fragst du nach dem Ort (weather.location ist leer)'}; "
                "das Tages-Briefing („Was steht heute an?“) nennt Wetter, Ziele und Kosten")

    @staticmethod
    def _attachment_fact(s: dict) -> str:
        """Live-Test 2026-10-27 (echt): „Kannst du Dateien lesen?“ — „ja, solange du es erlaubst“; von der
        Büroklammer wusste Trinity nichts."""
        if not cfg_get(s, "attachments.enabled", True):
            return ""
        return ("Dateien im Chat: über die Büroklammer 📎 neben dem Eingabefeld, per Ziehen ins Fenster oder Strg+V "
                "(höchstens 3 Dateien, je 20 MB) — du liest Text, Code, PDF (eingescannte per Texterkennung), Word, "
                "Excel und PowerPoint lokal, Bilder und große Dateien bereinigt über Gemini, Audio-Dateien schreibt "
                "Whisper lokal mit")

    @staticmethod
    def _conversation_fact(s: dict) -> str:
        """Nutzer-Entscheidung 2026-10-22: Gespräche dürfen zu Groq — wahr ist das erst mit Key und Schalter."""
        model = ModelRouter._fast_groq_model(s)
        if model:
            return (f"kurze Alltags- und Wissensfragen beantwortet Groq ({model}), ohne Gedächtnis-Inhalte; "
                    "alles über deinen Nutzer und dich selbst bleibt lokal")
        if ModelRouter._groq_allowed(s):
            return "Gespräche dürfen an Groq gehen, ohne Schlüssel und Gedächtnis-Inhalte"
        return "Gespräche verlassen das Gerät nicht; Groq wäre erlaubt, ist aber nicht eingerichtet"

    @staticmethod
    def _groq_allowed(s: dict) -> bool:
        groq = cfg_get(s, "api_providers.groq", {}) or {}
        allowed = cfg_get(s, "data_gate.conversation_providers", ["groq"]) or []
        return "groq" in allowed and bool(groq.get("enabled")) and bool(str(groq.get("api_key") or "").strip())

    @staticmethod
    def _fast_groq_model(s: dict) -> str | None:
        """Modell der Eilfragen-Rolle, wenn Groq eingerichtet und die Rolle an ist, sonst None"""
        if not ModelRouter._groq_allowed(s) or not cfg_get(s, "specialists.enabled", False) \
                or not cfg_get(s, "specialists.roles.fast.enabled", False):
            return None
        groq = cfg_get(s, "api_providers.groq", {}) or {}
        return cfg_get(s, "specialists.roles.fast.model", "") or groq.get("default_model") or "Groq"

    def _asks_about_itself(self, messages: list[dict]) -> bool:
        """Option b (2026-09-26): nur bei vom Nutzer gestellten Anfragen (interactive_turn)
        und nie bei Jev-JSON-Aufrufen — Hintergrund-Prompts (Fakt-Extraktion, Kontext-
        Auswahl) enthalten Nutzertext, sind aber keine Frage an Trinity."""
        if not _INTERACTIVE_TURN.get() or getattr(self._tls, "response_format", None) is not None:
            return False
        return is_self_question(self._last_user_message(messages))

    def _augment_with_rag_context(self, system_prompt: str, messages: list[dict]) -> str:
        """Phase 11 Feature 1: bei task_type=='code' hängt CodebaseRAG die
        relevantesten eigenen Code-Ausschnitte an den System-Prompt an
        (Auftrag: "TRINITY CODEBASE CONTEXT:\\n{chunks}\\n\\nNutze diesen
        Kontext..."), damit Trinity über ihren eigenen Code tatsächlich
        Bescheid weiß statt zu raten. codebase_rag.get_context_for_prompt()
        gibt selbst None zurück, wenn kein Index existiert oder kein Treffer
        über der Relevanzschwelle liegt (siehe dort) — hier zusätzlich
        try/except (Regel 4): RAG darf eine Code-Antwort NIE verhindern."""
        try:
            query = self._last_user_message(messages)
            if not query:
                return system_prompt
            # P1.3: ob es eine Selbstfrage ist, entscheidet, ob die Suche erst prüft, ob es überhaupt um
            # Trinitys eigenen Code geht (Code-Aufgaben) oder gleich die passende Datei wählt.
            context = self.codebase_rag.get_context_for_prompt(query, about_self=self._asks_about_itself(messages))
            if not context:
                return system_prompt
            return f"{system_prompt}\n\n{context}"
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("RAG-Kontext konnte nicht ergänzt werden: %s", exc)
            return system_prompt

    def _code_model_vram_ok(self) -> bool:
        """9.3.11: "Trinity prüft vor dem Laden: ollama ps + freier VRAM".
        Ein zusätzliches 14B-Modell braucht auf der Referenz-Hardware (RX
        6800 XT, 16GB) real gemessen ~15GB VRAM (STATUS.md Phase 8) — ist
        schon etwas geladen, passt kein zweites 14B-Modell mehr gleichzeitig
        drauf. True bei jedem Fehler beim Prüfen selbst (Regel 4) — im
        Zweifel wird der Ladeversuch nicht grundlos verhindert."""
        try:
            used = self.local.loaded_vram_bytes()
            budget = self._total_vram_bytes * self._vram_safety_margin
            return (used + self._estimated_model_vram_bytes) <= budget
        except Exception as exc:  # noqa: BLE001 — Regel 4: im Zweifel nicht grundlos verhindern
            logger.debug("VRAM-Check fehlgeschlagen, versuche Code-Modell trotzdem: %s", exc)
            return True

    # ------------------------------------------------------------------
    def _try_local(
        self,
        model: str,
        system_prompt: str,
        messages: list[dict],
        task_type: str,
        timeout: float | None = None,
        on_chunk=None,
        more_local: bool = False,
    ) -> dict | None:
        remaining = self._remaining()
        if remaining is not None:
            if remaining < 2.0:
                self._note_local_failure(LocalLLMError("Zeitlimit des Aufrufs erreicht", kind="timeout"))
                return None
            timeout = remaining if timeout is None else min(timeout, remaining)
        self._count_attempt()
        try:
            # `timeout`/`on_chunk` nur mitschicken wenn wirklich gesetzt
            # (extended_timeout/Block A1 Streaming) — hält den Normalfall-
            # Aufruf identisch zur bisherigen Signatur (kein unnötiges
            # timeout=None/on_chunk=None auf jedem einzelnen Chat-Aufruf,
            # das würde bestehende exakte call-Assertions brechen).
            kwargs = {"task_type": task_type}
            if timeout is not None:
                kwargs["timeout"] = timeout
            if on_chunk is not None:
                kwargs["on_chunk"] = on_chunk
            response_format = getattr(self._tls, "response_format", None)
            if response_format is not None:
                kwargs["response_format"] = response_format  # Jev: JSON-Schema-Ausgabe (nur lokal)
            text = self.local.ask(model, system_prompt, messages, **kwargs)
            return {"text": text, "source": f"ollama-{model}"}
        except LocalLLMError as exc:
            logger.warning("Lokales Modell '%s' fehlgeschlagen (%s)", model, exc)
            self._note_local_failure(exc)
            if getattr(exc, "kind", "") == "timeout":
                self._emit_timeout(model, more_local)
            return None

    def _try_claude(
        self, system_prompt: str, messages: list[dict], task_type: str, on_chunk=None, model: str | None = None,
    ) -> dict | None:
        remaining = self._remaining()
        if remaining is not None and remaining < 5.0:
            return None  # Gesamtlimit fast erreicht — für eine Claude-Antwort lohnt sich der Aufruf nicht mehr
        self._count_attempt()
        kwargs = {"task_type": task_type}
        if remaining is not None:
            kwargs["timeout"] = remaining  # B-c: Claude hält die Frist des Aufrufers ein (vorher bis zu 10 min)
        if on_chunk is not None:
            kwargs["on_chunk"] = _without_apology(on_chunk)
        if model:
            kwargs["model"] = model  # nur bei eigenem Claude-Modell im llm_routing-Eintrag
        text = self.llm.ask(system_prompt, messages, **kwargs)
        if text == FALLBACK_TEXT:
            self._note_claude_failure()
            return None
        return {"text": text, "source": "claude"}

    # ------------------------------------------------------------------
    # Cloud-Provider (2026-09-23) — siehe Moduldoc "routing_mode"
    # ------------------------------------------------------------------
    def _cloud_plan(self, provider: str, model: str) -> list[tuple[str, str | None]]:
        """Reihenfolge der Cloud-Stufe für diesen Aufruf: der im llm_routing-
        Eintrag benannte Provider zuerst (mit seinem Modell), danach alle
        übrigen aktivierten Provider (cloud_routing.priority) mit ihrem
        Standardmodell. "anthropic" steht für den Claude-Pfad über LLMService."""
        if self.cloud is None:
            return []
        try:
            usable = list(self.cloud.usable_providers())
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben ohne Cloud
            logger.debug("Cloud-Provider-Status nicht lesbar: %s", exc)
            return []
        plan: list[tuple[str, str | None]] = []
        if provider == CLAUDE_TARGET:
            plan.append(("anthropic", model or None))
        elif provider in usable:
            plan.append((provider, model or None))
        for name in usable:
            if not any(name == planned for planned, _ in plan) and self._general_fallback(name):
                plan.append((name, None))
        return plan

    def _general_fallback(self, provider: str) -> bool:
        """D3 (2026-09-26): api_providers.<name>.fallback=false — der Provider antwortet nur
        dort, wo llm_routing ihn ausdrücklich nennt (Gemini nur fürs Lernen), nie als Rückfall."""
        try:
            return bool(self.cloud.provider_config(provider).get("fallback", True))
        except Exception:  # noqa: BLE001 — im Zweifel wie bisher
            return True

    def _cloud_goes_first(self, provider: str) -> bool:
        if self.routing_mode == "cloud_first":
            return True
        return self.routing_mode == "hybrid" and provider != OLLAMA_PROVIDER

    def _try_cloud(
        self, provider: str, model: str | None, system_prompt: str, messages: list[dict], task_type: str,
        on_chunk=None, timeout_seconds: float | None = None,
    ) -> dict | None:
        remaining = self._remaining()
        if remaining is not None:
            if remaining < 2.0:
                return None
            timeout_seconds = remaining
        self._count_attempt()
        try:
            result = self.cloud.call_sync(
                provider, model, messages, system_prompt=system_prompt, timeout=timeout_seconds, task_type=task_type,
                on_chunk=on_chunk,
            )
        except CloudProviderError as exc:
            logger.warning("Cloud-Provider '%s' fehlgeschlagen (%s): %s", provider, exc.kind, exc)
            failure = getattr(self._tls, "failure", None)
            if failure is not None:
                failure.setdefault("cloud", []).append(f"{provider}:{exc.kind}")
            return None
        except Exception as exc:  # noqa: BLE001 — Regel 4: ein Provider-Fehler bricht nie die Kette
            logger.warning("Cloud-Provider '%s' unerwartet fehlgeschlagen: %s", provider, exc)
            return None
        if on_chunk is not None and not result.get("streamed"):
            # B-e: OpenAI-kompatible Provider und Claude haben schon Fragment für Fragment
            # gestreamt; Mistral/Perplexity liefern am Stück — ein einziges Fragment hält
            # den stream_chunk-Vertrag der UI ein.
            try:
                on_chunk(result["text"])
            except Exception as exc:  # noqa: BLE001
                logger.debug("on_chunk-Callback fehlgeschlagen: %s", exc)
        return {"text": result["text"], "source": f"cloud-{provider}"}

    def _try_colibri(self, model: str, system_prompt: str, messages: list[dict], task_type: str, on_chunk=None) -> dict | None:
        """Colibri (2026-09-25, siehe colibri_service.py). Nur wenn der Dienst
        aktiviert ist, den task_type erlaubt (colibri.allowed_task_types) und —
        außer mit colibri.allow_interactive — KEIN vom Nutzer live gestellter
        Turn läuft: bei ~1 Token/s (auf schwacher Hardware 0,05-0,1) würde der
        Voice Loop sonst minutenlang hängen. Fehler -> None, lokal weiter."""
        colibri = self.colibri
        if colibri is None:
            return None
        # Freigabe über denselben Schlüssel, über den der llm_routing-Eintrag
        # gefunden wurde ("chat"/unbekannt -> "default").
        routing_key = task_type if task_type in self.routing else "default"
        try:
            if not colibri.allows(routing_key, interactive=_INTERACTIVE_TURN.get()):
                return None
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Colibri-Status nicht lesbar: %s", exc)
            return None
        remaining = self._remaining()
        if remaining is not None and remaining < 10.0:
            return None
        self._count_attempt()
        try:
            result = colibri.chat(
                messages, system_prompt=system_prompt, model=model or None, timeout=remaining,
                on_chunk=on_chunk, task_type=task_type,
            )
        except ColibriError as exc:
            logger.warning("Colibri fehlgeschlagen (%s): %s", exc.kind, exc)
            failure = getattr(self._tls, "failure", None)
            if failure is not None:
                failure.setdefault("cloud", []).append(f"colibri:{exc.kind}")
            return None
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Colibri unerwartet fehlgeschlagen: %s", exc)
            return None
        return {"text": result["text"], "source": f"colibri-{result.get('model') or 'glm'}"}

    def _cloud_chain(
        self, plan, system_prompt, messages, task_type, on_chunk, timeout_seconds, state: dict,
    ) -> dict | None:
        for provider, model in plan:
            if provider == "anthropic":
                if state["claude_tried"]:
                    continue
                state["claude_tried"] = True
                result = self._try_claude(system_prompt, messages, task_type, on_chunk=on_chunk, model=model)
            else:
                result = self._try_cloud(
                    provider, model, system_prompt, messages, task_type, on_chunk=on_chunk,
                    timeout_seconds=timeout_seconds,
                )
            if result is not None:
                return result
        return None

    def _cloud_then_claude(
        self, plan, system_prompt, messages, task_type, on_chunk, timeout_seconds, state: dict,
        claude_model: str | None = None,
    ) -> dict:
        """Gemeinsames Ende jeder Kette: (noch nicht versuchte) Cloud-Stufe,
        dann Claude (falls noch nicht versucht), dann der Fallback-Satz."""
        result = self._cloud_chain(plan, system_prompt, messages, task_type, on_chunk, timeout_seconds, state)
        if result is not None:
            return result
        if not state["claude_tried"]:
            state["claude_tried"] = True
            result = self._try_claude(system_prompt, messages, task_type, on_chunk=on_chunk, model=claude_model)
            if result is not None:
                return result
        return {"text": FALLBACK_TEXT, "source": "fallback"}

    def _local_chain(
        self,
        order: list[str],
        system_prompt: str,
        messages: list[dict],
        task_type: str,
        timeout: float | None = None,
        on_chunk=None,
    ) -> dict | None:
        """Versucht jedes Modell in `order` der Reihe nach, überspringt
        Duplikate (z.B. wenn primär==sekundär konfiguriert ist)."""
        tried: set[str] = set()
        for index, model in enumerate(order):
            if not model or model in tried:
                continue
            tried.add(model)
            more_local = any(m and m not in tried and m != model for m in order[index + 1:])
            result = self._try_local(
                model, system_prompt, messages, task_type, timeout=timeout, on_chunk=on_chunk, more_local=more_local
            )
            if result is not None:
                return result
        return None

    # ------------------------------------------------------------------
    # Jev: Routing-Entscheidung je Aufruf (2026-09-25)
    # ------------------------------------------------------------------
    def _count_attempt(self) -> None:
        self._tls.attempts = getattr(self._tls, "attempts", 0) + 1
        # B8 (2026-09-26): hat ein früherer Versuch schon Fragmente gestreamt und ist dann
        # gescheitert, räumt der Streaming-Callback (falls er das kann) die Blase auf.
        reset = getattr(getattr(self._tls, "stream", None), "reset_if_dirty", None)
        if callable(reset):
            try:
                reset()
            except Exception as exc:  # noqa: BLE001 — reine Anzeige, nie die Antwort gefährden
                logger.debug("Stream-Reset fehlgeschlagen: %s", exc)

    def last_decision(self) -> RoutingDecision | None:
        """Die RoutingDecision des letzten ask()-Aufrufs IM AUFRUFENDEN THREAD
        (gleiche Thread-lokale Logik wie last_failure()). TrinityCore legt sie
        als `meta.routing` in logs/interactions.json ab — das ist das
        Trainingsmaterial des Fugu-Routers."""
        decision = getattr(self._tls, "decision", None)
        return decision.model_copy() if decision is not None else None

    def _learned_override(self, task_type: str, messages: list[dict], decision: RoutingDecision) -> str | None:
        """Fugu (2026-09-25): fragt den gelernten Router — NUR bei Anfragen, die
        der Nutzer selbst gestellt hat (interactive_turn), nie bei Hintergrund-
        Aufrufen (Fakt-Extraktion, Kontext-Auswahl, Selbstentwicklung), deren
        Prompts keine Nutzertexte sind. Im shadow-Modus wird die gelernte Wahl
        nur in der RoutingDecision vermerkt; nur im active-Modus UND bei
        ausreichender Sicherheit ersetzt sie das Ziel aus llm_routing."""
        fugu = self.fugu
        if fugu is None or not _INTERACTIVE_TURN.get() or getattr(self._tls, "response_format", None) is not None:
            return None
        text = self._last_user_message(messages)
        if not text:
            return None
        try:
            learned = fugu.decide(text, task_type, rule_model=decision.model)
        except Exception as exc:  # noqa: BLE001 — Regel 4: dann eben regelbasiert
            logger.debug("Fugu-Router ohne Entscheidung: %s", exc)
            return None
        if learned is None:
            return None
        decision.learned_choice = learned.model
        decision.learned_confidence = round(learned.confidence, 4)
        decision.alternatives = {k: round(v, 4) for k, v in learned.scores.items()}
        if not learned.act or learned.model == decision.model:
            return None
        decision.method = "learned"
        decision.reason = learned.reason
        decision.model = learned.model
        decision.provider = OLLAMA_PROVIDER
        decision.confidence = learned.confidence
        return learned.model

    def ask(
        self,
        system_prompt: str,
        messages: list[dict],
        task_type: str = "chat",
        extended_timeout: bool = False,
        on_chunk=None,
        timeout_seconds: float | None = None,
        response_format: dict | str | None = None,
        local_only: bool = False,
    ) -> dict:
        """
        Gibt {'text': str, 'source': 'ollama-<model>' | 'claude' | 'cloud-<provider>' | 'colibri-<model>' | 'fallback'} zurück.
        Wirft NIE eine Exception (Regel 4) — jede Stufe fängt ihre eigenen Fehler.

        `response_format` (2026-09-25, Jev-Prinzip): JSON-Schema für lokale
        Modelle (Ollama `format`) — Cloud/Claude bekommen denselben Prompt
        ohne Schema-Zwang, der Aufrufer validiert das Ergebnis ohnehin.
        Jeder Aufruf hinterlässt eine RoutingDecision (siehe last_decision()).

        `extended_timeout=True` (nur self_optimize.py/code_gen_service.py,
        siehe self_dev_timeout oben): gibt lokalen Modellen mehr Zeit als der
        normale Chat-Pfad — betrifft NIE Claude (dessen Timeout ist ein
        API-seitiges, kein lokales Kaltstart-Problem).

        `timeout_seconds` (2026-09-23, Learn Mode): hartes Zeitlimit für DIESEN
        Aufruf (lokal UND Cloud) — der LearnAgent darf seine Deadline nie
        überschreiten. Gewinnt über extended_timeout. None = unverändert.

        `on_chunk` (Block A1, Token-Streaming, Callable[[str], None]):
        None (Standard) -> unverändertes Blockierverhalten. Gesetzt -> wird
        an JEDE versuchte Stufe (lokal UND Claude) durchgereicht, siehe
        LocalLLMService.ask()/LLMService.ask() für die Callback-Semantik. Hat
        der Callback `reset_if_dirty()`, ruft der Router es vor jedem weiteren
        Versuch auf (Fehlschlag MITTEN im Stream, siehe _count_attempt). Cloud-
        Provider streamen seit B-e (2026-09-26) ebenfalls, außer Mistral und
        Perplexity (ein einziges Fragment).

        `local_only` (2026-10-27, Dateien im Chat): nur die lokalen Modelle (Ziel, Primär-, Rückfallmodell), keine
        Colibri-, Cloud- oder Claude-Stufe. Der System-Prompt trägt dann eine angehängte Datei — die Datenschleuse
        ersetzte ihn draußen durch einen neutralen, die Cloud antwortete also ohne die Datei. Scheitern alle lokalen
        Modelle: der Fallback-Satz (source "fallback"), den TrinityCore wie immer erklärt.
        """
        started = time.monotonic()
        self._tls.attempts = 0
        self._tls.response_format = response_format
        model, provider = self._routing_entry(task_type)
        decision = RoutingDecision(
            task_type=task_type,
            model=CLAUDE_TARGET if provider == CLAUDE_TARGET and not model else (model or ""),
            provider=provider,
            reason=f"llm_routing.{task_type}" if task_type in self.routing else "llm_routing.default",
        )
        learned_target = self._learned_override(task_type, messages, decision)
        self._tls.decision = decision
        self._tls.stream = on_chunk
        try:
            result = self._ask_inner(
                system_prompt, messages, task_type, extended_timeout, on_chunk, timeout_seconds, learned_target,
                local_only,
            )
        finally:
            self._tls.response_format = None
            self._tls.stream = None
        decision.outcome_source = str(result.get("source", "")) if isinstance(result, dict) else ""
        decision.latency_ms = int((time.monotonic() - started) * 1000)
        decision.attempts = getattr(self._tls, "attempts", 0)
        return result

    def _ask_inner(
        self,
        system_prompt: str,
        messages: list[dict],
        task_type: str,
        extended_timeout: bool,
        on_chunk,
        timeout_seconds: float | None,
        learned_target: str | None = None,
        local_only: bool = False,
    ) -> dict:
        self._reset_failure()
        self._tls.deadline = (time.monotonic() + float(timeout_seconds)) if timeout_seconds is not None else None
        model, provider = self._routing_entry(task_type)
        target = learned_target or self._resolve_target(task_type)
        claude_model = (model or None) if provider == CLAUDE_TARGET else None
        if timeout_seconds is not None:
            local_timeout = float(timeout_seconds)
        else:
            local_timeout = self.self_dev_timeout if extended_timeout else None

        # A4 (2026-09-26, echt gefunden): Befehls-Erkennung mit JSON-Schema (Windows/Stage laufen als
        # task_type "code") braucht keinen Code-Kontext — mit ihm wartete „Schließe X“ nach dem Start
        # bis zu einer Minute auf den RAG-Index und wählte danach die falsche Aktion.
        structured = getattr(self._tls, "response_format", None) is not None
        about_self = not structured and self._asks_about_itself(messages)
        if self.codebase_rag is not None and not structured and (task_type == "code" or about_self):
            system_prompt = self._augment_with_rag_context(system_prompt, messages)
        if not structured and _INTERACTIVE_TURN.get() and asks_about_trinity(self._last_user_message(messages)):
            system_prompt = f"{system_prompt}\n\n{self.self_facts()}"

        if local_only:
            first = target if target and target != CLAUDE_TARGET else self.primary_model
            result = self._local_chain(
                [first, self.primary_model, self.fallback_model], system_prompt, messages, task_type,
                timeout=local_timeout, on_chunk=on_chunk,
            )
            return result if result is not None else {"text": FALLBACK_TEXT, "source": "fallback"}

        state = {"claude_tried": False}
        plan = self._cloud_plan(provider, model)
        if provider == COLIBRI_PROVIDER and not learned_target:
            # Colibri (2026-09-25): nur wenn aktiviert UND für diesen task_type
            # erlaubt — sonst/bei Fehler normal lokal weiter (Regel 4).
            result = self._try_colibri(model, system_prompt, messages, task_type, on_chunk)
            if result is not None:
                return result

        if plan and self._cloud_goes_first(provider) and not learned_target:
            result = self._cloud_chain(plan, system_prompt, messages, task_type, on_chunk, timeout_seconds, state)
            if result is not None:
                return result
            logger.info("Cloud-Stufe für task_type='%s' ohne Antwort — weiche auf lokale Modelle aus", task_type)
            plan = []  # schon versucht — nicht noch einmal als Fallback

        if target == CLAUDE_TARGET:
            # research/complex: Claude ist die ERSTE Wahl, nicht mehr nur
            # letzter Fallback — schlägt Claude fehl (kein Key, kein Budget,
            # API-Fehler), lokal weitermachen statt aufzugeben (Regel 4).
            if not state["claude_tried"]:
                state["claude_tried"] = True
                result = self._try_claude(system_prompt, messages, task_type, on_chunk=on_chunk, model=claude_model)
                if result is not None:
                    return result
            logger.info("Claude nicht verfügbar für task_type='%s' — weiche auf lokale Modelle aus", task_type)
            result = self._local_chain(
                [self.primary_model, self.fallback_model], system_prompt, messages, task_type,
                timeout=local_timeout, on_chunk=on_chunk,
            )
            if result is not None:
                return result
            return self._cloud_then_claude(
                plan, system_prompt, messages, task_type, on_chunk, timeout_seconds, state, claude_model,
            )

        if target == self.code_model:
            tried: set[str] = set()
            use_code_model = self.code_model_enabled and self._code_model_vram_ok()
            if not use_code_model:
                logger.info(
                    "Code-Modell übersprungen (enabled=%s, VRAM ok=%s) — weiche auf %s aus",
                    self.code_model_enabled, self._code_model_vram_ok(), self.primary_model,
                )
            # 9.3.12: Ausweichen bei VRAM-Knappheit ODER Fehlschlag ist
            # ausdrücklich Qwen (primär), NICHT Claude. Die generische Kette
            # (fallback_model) bleibt das allerletzte lokale Netz (Regel 4),
            # danach aktivierte Cloud-Provider, dann Claude.
            chain = [self.code_model if use_code_model else None, self.primary_model, self.fallback_model]
            for index, model_name in enumerate(chain):
                if not model_name or model_name in tried:
                    continue  # ein bereits gescheitertes Modell nicht ein zweites Mal versuchen (Beta 2.3)
                tried.add(model_name)
                more_local = any(m and m not in tried for m in chain[index + 1:])
                result = self._try_local(
                    model_name, system_prompt, messages, task_type, timeout=local_timeout, on_chunk=on_chunk,
                    more_local=more_local,
                )
                if result is not None:
                    return result
            return self._cloud_then_claude(plan, system_prompt, messages, task_type, on_chunk, timeout_seconds, state)

        # Ziel ist primär/sekundär/ein sonstiger konfigurierter lokaler Name.
        order = [target, self.primary_model, self.fallback_model]
        result = self._local_chain(order, system_prompt, messages, task_type, timeout=local_timeout, on_chunk=on_chunk)
        if result is not None:
            return result
        return self._cloud_then_claude(plan, system_prompt, messages, task_type, on_chunk, timeout_seconds, state)

    # ------------------------------------------------------------------
    # Learn Mode — Skill-Erkennung (2026-09-23)
    # ------------------------------------------------------------------
    async def _check_skill_context(self, message: str) -> str | None:
        """Prüft ob eine Nutzer-Nachricht zu einem gelernten Skill passt.

        Lädt die gelernten Skills (Vault /Skills/*/meta.json über den
        LearnAgent), wählt per Schlüsselwort-Vorfilter Kandidaten aus und lässt
        bei einem nicht eindeutigen Treffer das LLM entscheiden, ob einer
        relevant ist. Wenn ja: Skill-Kontext ("[SKILL-KONTEXT: ...]", Inhalt
        von overview.md + details.md) als zusätzlicher System-Prompt-Block.

        Kosten-Disziplin: ohne gelernte Skills oder ohne Wort-Überschneidung
        passiert gar kein LLM-Aufruf — der normale Chat bleibt so schnell wie
        vorher. Im Panel "aktivierte" Skills werden immer mitgegeben.
        Nie eine Exception (Regel 4) — im Zweifel kein Skill-Kontext."""
        agent = self.learn_agent
        if agent is None or not isinstance(message, str) or not message.strip():
            return None
        try:
            skills = await asyncio.to_thread(agent.get_available_skills)
            if not skills:
                return None
            pinned = set(agent.pinned_skill_slugs())
            chosen = [skill for skill in skills if skill.get("slug") in pinned][:MAX_SKILLS_PER_TURN]
            if len(chosen) < MAX_SKILLS_PER_TURN and agent.auto_skill_context:
                candidates = [s for s in agent.rank_skills(message, skills) if s["skill"] not in chosen]
                strong = [c["skill"] for c in candidates if c["strong"]]
                if strong:
                    chosen.append(strong[0])
                elif candidates:
                    picked = await self._llm_pick_skill(message, [c["skill"] for c in candidates[:3]])
                    if picked is not None:
                        chosen.append(picked)
            if not chosen:
                return None
            blocks = []
            for skill in chosen[:MAX_SKILLS_PER_TURN]:
                block = await asyncio.to_thread(agent.activate_skill_context, skill["slug"])
                if block:
                    blocks.append(block)
            return "\n\n".join(blocks) or None
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Skill-Erkennung übersprungen: %s", exc)
            return None

    async def _llm_pick_skill(self, message: str, candidates: list[dict]) -> dict | None:
        """Kurze LLM-Entscheidung zwischen bis zu drei Kandidaten ("0" = keiner)."""
        lines = []
        for index, skill in enumerate(candidates, start=1):
            concepts = ", ".join(skill.get("key_concepts", [])[:6])
            lines.append(f"{index}. {skill.get('topic', '')}" + (f" (Konzepte: {concepts})" if concepts else ""))
        prompt = (
            f"Nutzer-Nachricht: \"{message.strip()[:500]}\"\n\nGelernte Wissensgebiete:\n" + "\n".join(lines)
            + "\n\nHilft eines dieser Wissensgebiete direkt dabei, die Nachricht zu beantworten? "
            "Antworte NUR mit der Nummer, oder 0 wenn keines passt."
        )
        result = await asyncio.to_thread(
            self.ask,
            "Du entscheidest knapp und ohne Erklärung, ob gespeichertes Wissen zu einer Frage passt.",
            [{"role": "user", "content": prompt}],
            "quick",
            False,
            None,
            SKILL_PICK_TIMEOUT_SECONDS,
        )
        if not isinstance(result, dict) or result.get("source") == "fallback":
            return None
        digits = [ch for ch in str(result.get("text", "")) if ch.isdigit()]
        if not digits:
            return None
        choice = int(digits[0])
        return candidates[choice - 1] if 1 <= choice <= len(candidates) else None

    def skill_context_for(self, message: str) -> str | None:
        """Synchrone Brücke für Aufrufer in Worker-Threads (TrinityCore.
        handle_user_text, Orchestrator.handle_code). Aus einem Thread MIT
        laufendem Event-Loop (z.B. dem WebSocket-Thread selbst) wird bewusst
        nichts blockierend ausgeführt — dann einfach kein Skill-Kontext."""
        if self.learn_agent is None:
            return None
        try:
            asyncio.get_running_loop()
            return None
        except RuntimeError:
            pass
        try:
            return asyncio.run(self._check_skill_context(message))
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.debug("Skill-Kontext nicht ermittelbar: %s", exc)
            return None

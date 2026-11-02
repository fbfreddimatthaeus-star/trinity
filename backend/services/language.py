"""
Sprache eines Textes: Deutsch oder Englisch (Ziel-Architektur: Spracherkennung Deutsch/Englisch).
Nutzer 2026-10-22: "ich rede auf Englisch" — Trinity antwortet in der Sprache, in der gesprochen/geschrieben
wird, und spricht Englisch mit einer englischen kokoro-Stimme.

Bewusst vorsichtig: Deutsch bleibt Standard, Englisch nur bei eindeutig englischem Text — ein deutscher Satz
mit englischen Wörtern ("Öffne YouTube", "Lade das Update") bleibt Deutsch. Für gesprochene Eingaben ist die
Erkennung von faster-whisper verlässlicher (STTService.last_language); diese hier gilt für getippten Text und
für Antworten (welche Stimme?).
"""
from __future__ import annotations

import re

GERMAN, ENGLISH = "de", "en"

# Nur eindeutige Funktionswörter — "was", "in", "an", "so", "also", "will", "die", "hat", "man" gibt es in beiden
_EN_WORDS = frozenset(
    "the a is are am be been being you your yours i me my mine we our they their he she his her it its "
    "this that these those what how why where when who which can could would should do does did don't "
    "doesn't isn't aren't i'm it's you're there's please tell open start show about with for from of to "
    "and or but not just very really thanks thank yes no time today tomorrow yesterday weather "
    # Live-Test 2026-10-22: kurze englische Antworten ("A spider has eight legs.", "It's 09:47 on Thursday")
    # hatten zu wenige Treffer — weitere Wörter, die es im Deutschen nicht gibt
    "has have had were would on at by as if then than into out up some any more many much because let "
    "let's that's what's here's can't won't i've i'll you'll we're they're".split())
_DE_WORDS = frozenset(
    "der das den dem des ein eine einen einem einer und oder aber nicht ist sind bin bist du ich wir ihr sie "
    "er mein meine dein deine wie warum wo wann wer welche welcher kannst kann könntest bitte mir mich dir "
    "dich uns zu mit für über von vom zum zur auf ist's gibt heute morgen gestern uhr wetter danke ja nein "
    "öffne starte zeig mach erzähl sag noch schon auch nur sehr "
    # 2026-10-29 (echt): „Was steht heute an?“ nach einem englischen Zug blieb englisch — „was“ und „an“ gibt es
    # auch im Englischen, „steht“ fehlte. Eindeutig deutsche Verben und Füllwörter:
    "steht geht kommt macht heißt weiß wird werden habe hast haben soll muss gerade jetzt mal denn doch hier "
    "wieso weshalb worüber eigentlich gut viel hallo geht's gibt's "
    # Grenztest 2026-11-02 (echt): „Welches Datum ist in 100 Tagen?“ nach einem englischen Gespräch bekam eine englische
    # Antwort — nur „ist“ zählte. Fragewörter und Zeitwörter, die es im Englischen nicht gibt:
    "welches welchen welchem wieviel wieviele viele vielen tage tagen woche wochen monat monate jahre datum "
    "es sich nach bis".split())
# ein einzelnes „Danke!“ ist klar deutsch (zählt doppelt, wie ein Umlaut)
_STRONG_DE_WORDS = frozenset({"danke"})
_WORD_RE = re.compile(r"[a-zäöüß']+")
_UMLAUT_RE = re.compile(r"[äöüß]")


def detect(text: str | None, default: str = GERMAN) -> str:
    """"de" oder "en". Englisch, wenn mindestens zwei englische Funktionswörter vorkommen und die deutschen
    klar unterliegen; Deutsch, wenn mindestens zwei deutsche (Umlaute zählen doppelt) nicht unterliegen.
    Sonst — zu kurz, nur Namen/Zahlen — `default` (z.B. die Sprache des laufenden Gesprächs)."""
    words = _WORD_RE.findall(str(text or "").lower())
    english = sum(1 for w in words if w in _EN_WORDS)
    german = sum(1 for w in words if w in _DE_WORDS) + (2 if _UMLAUT_RE.search(str(text or "").lower()) else 0) \
        + sum(1 for w in words if w in _STRONG_DE_WORDS)
    if english >= 2 and english >= 3 * german:
        return ENGLISH
    if german >= 2 and german >= english:
        return GERMAN
    return default


ENGLISH_REPLY_INSTRUCTION = (
    " The user is speaking English right now. Answer in English — short, natural and direct, like a smart "
    "friend, no filler phrases. Do not switch to German."
)

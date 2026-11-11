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


# ----------------------------------------------------------------------------------------------------------------------
# 2026-11-12 (Nutzer-Auftrag: Stimmen und Spracherkennung für möglichst alle Sprachen): weitere Sprachen. Welche gelten,
# wählt der Nutzer in Settings → Sprachen (`stt.languages`, Standard Deutsch + Englisch). Nur zwischen den GEWÄHLTEN
# wird unterschieden — sind es nur de/en, gilt unverändert detect() oben.
# ----------------------------------------------------------------------------------------------------------------------
# Code -> (eigener Name, deutscher Name, englischer Name). Genau die Sprachen mit einer lokalen Stimme unter kommerziell
# nutzbarer Lizenz (piper_voices.VOICES) — faster-whisper versteht sie alle.
NAMES = {
    "de": ("Deutsch", "Deutsch", "German"), "en": ("English", "Englisch", "English"),
    "ca": ("Català", "Katalanisch", "Catalan"), "cs": ("Čeština", "Tschechisch", "Czech"),
    "cy": ("Cymraeg", "Walisisch", "Welsh"), "da": ("Dansk", "Dänisch", "Danish"),
    "el": ("Ελληνικά", "Griechisch", "Greek"), "es": ("Español", "Spanisch", "Spanish"),
    "eu": ("Euskara", "Baskisch", "Basque"), "fa": ("فارسی", "Persisch", "Persian"),
    "fi": ("Suomi", "Finnisch", "Finnish"), "fr": ("Français", "Französisch", "French"),
    "hu": ("Magyar", "Ungarisch", "Hungarian"), "is": ("Íslenska", "Isländisch", "Icelandic"),
    "it": ("Italiano", "Italienisch", "Italian"), "kk": ("Қазақша", "Kasachisch", "Kazakh"),
    "lv": ("Latviešu", "Lettisch", "Latvian"), "ne": ("नेपाली", "Nepali", "Nepali"),
    "nl": ("Nederlands", "Niederländisch", "Dutch"), "no": ("Norsk", "Norwegisch", "Norwegian"),
    "pl": ("Polski", "Polnisch", "Polish"), "pt": ("Português", "Portugiesisch", "Portuguese"),
    "ro": ("Română", "Rumänisch", "Romanian"), "ru": ("Русский", "Russisch", "Russian"),
    "sk": ("Slovenčina", "Slowakisch", "Slovak"), "sl": ("Slovenščina", "Slowenisch", "Slovenian"),
    "sq": ("Shqip", "Albanisch", "Albanian"), "sv": ("Svenska", "Schwedisch", "Swedish"),
    "uk": ("Українська", "Ukrainisch", "Ukrainian"), "ur": ("اردو", "Urdu", "Urdu"),
    "vi": ("Tiếng Việt", "Vietnamesisch", "Vietnamese"), "zh": ("中文", "Chinesisch", "Chinese"),
}
DEFAULT_LANGUAGES = (GERMAN, ENGLISH)

# Häufige Funktionswörter je Sprache (lateinische Schrift). Ein Wort, das mehrere gewählte Sprachen haben, zählt
# anteilig — „de“, „a“, „e“ entscheiden so nichts allein.
_STOPWORDS = {
    "fr": "le la les un une des et est je tu il elle nous vous ils sont pas que qui pour dans avec sur ce cette mais "
          "très bonjour merci oui non quel quelle comment pourquoi où quand c'est j'ai ça",
    "es": "el la los las un una y es soy eres está estoy que qué por para con como cómo pero muy hola gracias sí "
          "dónde cuándo porque también hace",
    "it": "il lo la gli le un una e è sono sei che per con come ma molto ciao grazie sì non dove quando perché "
          "anche questo questa stai",
    "pt": "o a os as um uma e é são sou que para com como mas muito olá obrigado obrigada sim não onde quando "
          "porque também você",
    "nl": "de het een en is zijn ik je jij wij niet wat hoe waarom waar wanneer met voor van op maar ook heel "
          "dank bedankt ja nee laat",
    "pl": "i w na z że nie jest są jak co to się czy ale bardzo dzień dobry dziękuję tak gdzie kiedy dlaczego jestem "
          "masz",
    "cs": "a v na se je jsou jak co to že ale velmi ahoj děkuji ano ne kde kdy proč jsem není",
    "sk": "a v na sa je sú ako čo to že ale veľmi ahoj ďakujem áno nie kde kedy prečo som",
    "sl": "in v na se je so kako kaj to da ali zelo živjo hvala ja ne kje kdaj zakaj sem",
    "sv": "och är det en ett jag du vi inte vad hur varför var när med för på men också mycket tack hej ja nej mår",
    "da": "og er det en et jeg du vi ikke hvad hvordan hvorfor hvor hvornår med for på men også meget tak hej ja nej",
    "no": "og er det en et jeg du vi ikke hva hvordan hvorfor hvor når med for på men også veldig takk hei ja nei",
    "fi": "ja on ei se minä sinä me mitä miten miksi missä milloin kanssa mutta myös hyvin kiitos hei kyllä",
    "hu": "és a az egy van nem hogy mi mit hogyan miért hol mikor de is nagyon köszönöm szia igen",
    "ro": "și este sunt un o eu tu noi nu ce cum unde când cu pentru dar foarte mulțumesc bună da",
    "ca": "el la els les un una i és són jo tu nosaltres no què com per on quan amb però molt gràcies hola sí",
    "eu": "eta da dira ni zu gu ez zer nola zergatik non noiz baina oso eskerrik kaixo bai",
    "cy": "a ac yw mae dw i ti ni ddim beth sut pam ble pryd gyda ond iawn diolch helo ie",
    "is": "og er það ég þú við ekki hvað hvernig hvar hvenær með fyrir en líka mjög takk halló já nei",
    "lv": "un ir es tu mēs nav kas kā kāpēc kur kad ar bet arī ļoti paldies sveiki jā nē",
    "sq": "dhe është jam ti ne nuk çfarë si pse ku kur me për por shumë faleminderit përshëndetje po jo",
    "vi": "và là tôi bạn chúng không gì thế nào tại sao đâu khi với nhưng cũng rất cảm ơn xin chào vâng",
}
_STOP_SETS = {code: frozenset(words.split()) for code, words in _STOPWORDS.items()}
_STOP_SETS[GERMAN] = _DE_WORDS | _STRONG_DE_WORDS
_STOP_SETS[ENGLISH] = _EN_WORDS
# Buchstaben, die nur wenige Sprachen haben
_LETTERS = {"ñ": "es", "ã": "pt", "õ": "pt", "ç": "fr pt ca sq", "ł": "pl", "ą": "pl", "ę": "pl", "ż": "pl",
            "ś": "pl", "ź": "pl", "ě": "cs", "ř": "cs", "ů": "cs", "ľ": "sk", "ĺ": "sk", "ŕ": "sk", "ô": "sk fr",
            "å": "sv da no", "æ": "da no is", "ø": "da no", "ő": "hu", "ű": "hu", "ă": "ro vi", "ș": "ro", "ț": "ro",
            "ð": "is", "þ": "is", "ā": "lv", "ē": "lv", "ī": "lv", "ū": "lv", "ķ": "lv", "ļ": "lv", "ņ": "lv",
            "ŵ": "cy", "ŷ": "cy", "ë": "sq nl", "đ": "vi", "ơ": "vi", "ư": "vi", "ä": "de sv fi sk",
            "ö": "de sv fi hu is", "ü": "de hu", "ß": "de"}
_ANY_WORD_RE = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")
_CJK_RE = re.compile("[一-鿿]")
_GREEK_RE = re.compile("[Ͱ-Ͽ]")
_DEVANAGARI_RE = re.compile("[ऀ-ॿ]")
_ARABIC_RE = re.compile("[؀-ۿ]")
_URDU_RE = re.compile("[ٹڈڑںےۓ]")
_CYRILLIC_RE = re.compile("[Ѐ-ӿ]")
_UKRAINIAN_RE = re.compile("[іїєґ]")
_KAZAKH_RE = re.compile("[әғқңөұүһ]")


def _by_script(text: str, allowed: set[str]) -> str | None:
    """Nicht-lateinische Schrift entscheidet fast allein."""
    lower = text.lower()
    if _CJK_RE.search(text) and "zh" in allowed:
        return "zh"
    if _GREEK_RE.search(text) and "el" in allowed:
        return "el"
    if _DEVANAGARI_RE.search(text) and "ne" in allowed:
        return "ne"
    if _ARABIC_RE.search(text):
        for code in (("ur", "fa") if _URDU_RE.search(text) else ("fa", "ur")):
            if code in allowed:
                return code
    if _CYRILLIC_RE.search(text):
        order = ("uk",) if _UKRAINIAN_RE.search(lower) else ()
        order += ("kk",) if _KAZAKH_RE.search(lower) else ()
        for code in order + ("ru", "uk", "kk"):
            if code in allowed:
                return code
    return None


def detect_among(text: str | None, allowed, default: str = GERMAN) -> str:
    """Sprache des Textes unter den gewählten `allowed`. Unklar (zu kurz, nur Namen) -> `default`."""
    allowed = {code for code in (allowed or DEFAULT_LANGUAGES) if code in NAMES} or set(DEFAULT_LANGUAGES)
    if allowed <= {GERMAN, ENGLISH}:
        found = detect(text, default=default)
        return found if found in allowed else default
    raw = str(text or "")
    script = _by_script(raw, allowed)
    if script:
        return script
    lower = raw.lower()
    scores = dict.fromkeys(allowed, 0.0)
    for word in _ANY_WORD_RE.findall(lower):
        owners = [code for code in allowed if word in _STOP_SETS.get(code, ())]
        for code in owners:
            scores[code] += 1.0 / len(owners)
    for letter, codes in _LETTERS.items():
        if letter in lower:
            owners = [code for code in codes.split() if code in allowed]
            for code in owners:
                scores[code] += 1.0 / len(owners)
    ranked = sorted(scores.items(), key=lambda item: -item[1])
    best, score = ranked[0]
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    if score >= 2 and score >= 1.5 * second:
        return best
    return default


def reply_instruction(lang: str | None) -> str:
    """Anweisung ans Modell, in der Sprache des Nutzers zu antworten. Deutsch: keine (Standard)."""
    if lang == ENGLISH:
        return ENGLISH_REPLY_INSTRUCTION
    if lang in NAMES and lang != GERMAN:
        native, _, english = NAMES[lang]
        return (f" The user is speaking {english} ({native}) right now. Answer in {english} — short, natural and "
                "direct, like a smart friend. Do not switch to German or English.")
    return ""


def fixed_message_language(lang: str | None) -> str:
    """Feste Meldungen gibt es auf Deutsch und Englisch — für andere Sprachen die englische Fassung."""
    return GERMAN if lang in (None, GERMAN) else ENGLISH

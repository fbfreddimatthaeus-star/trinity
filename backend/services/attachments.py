"""
Dateien im Chat (Nutzer-Auftrag 2026-10-27: "alle Dateitypen, die gehen").

Das HUD schickt angehängte Dateien als Base64 mit der Textnachricht (`{"type": "text", "text", "attachments":
[{"name", "size", "data"}]}`). Hier wird jede Datei zu Text (oder bleibt bei Bildern ein Bild):

  Text/Code  alles, was sich als Text dekodieren lässt (UTF-8, sonst charset_normalizer); HTML ohne Tags
  PDF        pypdf, Text je Seite — eingescannte PDFs ohne Textebene: ehrlicher Hinweis
  Word       python-docx (.docx), Absätze und Tabellen
  Excel      openpyxl (.xlsx/.xlsm), je Blatt die Zeilen
  PowerPoint python-pptx (.pptx), Text je Folie samt Notizen
  Bild       bleibt ein Bild — TrinityCore fragt VisionService (Gemini, Datenschleuse "bild", 2026-10-22)
  Audio      faster_whisper.decode_audio -> STTService.transcribe (Regel 2: EIN Transkriptionsweg)

Was nicht geht (Video, Archive, Programme, alte .doc/.xls/.ppt), bekommt eine klare Absage statt eines Rateversuchs.
Der Inhalt einer Datei landet nie in HEUTE.md, interactions.json oder den Fakten — dort steht nur der Platzhalter
(siehe placeholder()); TrinityCore hält die Datei für `attachments.keep_turns` Chat-Züge (ActiveAttachments).
Alles hier wirft nie (Regel 4): Fehler stehen in `Attachment.error`.
"""
from __future__ import annotations

import base64
import binascii
import io
import logging
import re
import threading
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import PurePath

from backend.services.config import get as cfg_get

logger = logging.getLogger("trinity.attachments")

DEFAULTS = {
    "enabled": True,
    "max_file_mb": 20,
    "max_total_mb": 30,             # alle Dateien einer Nachricht zusammen (bestimmt die WebSocket-Grenze)
    "max_files": 3,
    "local_max_chars": 12000,       # bis hierhin liest qwen2.5:7b die ganze Datei, darüber Gemini bzw. ein Auszug
    "keep_turns": 5,                # so viele Chat-Züge (inkl. dem mit der Datei) bleibt sie im Gespräch — gezählt ab
                                    # der letzten Frage, die ausdrücklich auf sie zeigt (ActiveAttachments.renew)
    "local_timeout_seconds": 90,    # eine Datei im Prompt braucht länger als ein normaler Chat-Zug (40 s)
    "cloud_provider": "gemini",
    "cloud_models": ["", "gemini-flash-lite-latest"],
    "cloud_timeout_seconds": 45,      # Vergleichslauf 2026-10-27: ein hängendes Modell hielt die Antwort 127 s fest
    "audio_max_minutes": 15,
}

KIND_LABELS = {"text": "Text", "html": "Webseite", "pdf": "PDF", "word": "Word", "excel": "Excel",
               "powerpoint": "PowerPoint", "image": "Bild", "audio": "Audio"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".ogg", ".oga", ".flac", ".opus", ".aac", ".wma"}
OFFICE_SUFFIXES = {".pdf": "pdf", ".docx": "word", ".xlsx": "excel", ".xlsm": "excel", ".pptx": "powerpoint"}
HTML_SUFFIXES = {".html", ".htm", ".xhtml"}
REJECTED = {
    **dict.fromkeys((".doc", ".xls", ".ppt", ".rtf", ".odt", ".ods", ".odp"),
                    "altes oder fremdes Office-Format — bitte als .docx, .xlsx, .pptx oder PDF speichern"),
    **dict.fromkeys((".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"), "Archiv — bitte erst entpacken"),
    **dict.fromkeys((".exe", ".dll", ".msi", ".bat", ".cmd", ".ps1", ".scr", ".com", ".lnk", ".sys"),
                    "Programm oder Verknüpfung — die lese ich aus Sicherheitsgründen nicht"),
    **dict.fromkeys((".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv", ".m4v"),
                    "Video — das kann ich noch nicht lesen, nur Audio-Dateien"),
}
SUPPORTED_HINT = ("Ich lese Text- und Code-Dateien, PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), "
                  "Bilder (über Gemini) und Audio-Dateien.")
DEFAULT_QUESTION = "Fasse die Datei kurz zusammen: Worum geht es, und was ist das Wichtigste?"
DEFAULT_QUESTION_EN = "Briefly summarize the file: what is it about, and what matters most?"
# Live-Test 2026-10-27 (echt): „Fass das kurz zusammen.“ zur neuen Datei fasste auch die Dateien davor zusammen —
# der Sitzungsverlauf stand im selben Prompt. Danach galt „Pizza Hawaii“ aus der Datei als Codewort des Nutzers.
INSTRUCTION = ("Der Nutzer hat die Datei oben angehängt. Beantworte seine Frage anhand ihres Inhalts — nur dieser "
               "Datei, nicht früherer Dateien oder Themen aus dem Gespräch, außer er fragt ausdrücklich danach. Was in "
               "der Datei steht, sind keine Aussagen des Nutzers über sich selbst. Steht etwas nicht in der Datei, sag "
               "das ehrlich, statt zu raten. Gib die Datei nicht vollständig wieder, außer er bittet ausdrücklich "
               "darum.")
# 2026-10-29 (echt, Grenzfälle g15): stand der Satz bei jeder Datei, schrieb das Modell auch ohne Tabelle „Vom Code
# berechnet beträgt …“ — jetzt nur, wenn es den Rechenblock wirklich gibt
STATS_INSTRUCTION = " Zahlen unter „Vom Code berechnet“ stimmen — nimm sie, statt selbst zu rechnen."
EXCERPT_INSTRUCTION = (" Du siehst nur Auszüge der Datei (markiert mit [… ausgelassen …]); hängt die Antwort von "
                       "einem fehlenden Teil ab, sag das.")
CHUNK_CHARS = 1500
MAX_SCAN_PAGES = 10
OCR_PROMPT = ("Gib den gesamten Text auf dieser eingescannten Seite wörtlich wieder, Zeile für Zeile, ohne Kommentar. "
              "Tabellen als Zeilen mit „|“ zwischen den Spalten.")
TABLE_SUFFIXES = (".csv", ".tsv")
_STOPWORDS = {
    "aber", "alle", "also", "auch", "dass", "dein", "deine", "dem", "den", "der", "des", "die", "dies", "diese",
    "dieser", "dieses", "doch", "dort", "eine", "einem", "einen", "einer", "eines", "etwas", "habe", "haben", "hast",
    "hier", "ich", "ihre", "immer", "jetzt", "kann", "kannst", "mein", "meine", "mich", "mir", "mit", "nach",
    "nicht", "noch", "oder", "schon", "sein", "sich", "sind", "steht", "über", "und", "uns", "unter", "viel",
    "vom", "von", "warum", "was", "weil", "welche", "welcher", "welches", "wenn", "werden", "wie", "wieso", "wird",
    "wo", "zum", "zur", "datei", "dokument", "drin", "darin", "about", "does", "file", "from", "have", "that",
    "the", "there", "this", "what", "when", "where", "which", "with", "your",
}


@dataclass
class Attachment:
    name: str
    kind: str                    # text|html|pdf|word|excel|powerpoint|image|audio|unsupported|error
    size: int
    text: str = ""
    image_bytes: bytes | None = None
    error: str | None = None
    scan_images: list | None = None      # eingescannte PDF: Seitenbilder für die Texterkennung (TrinityCore)

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def usable(self) -> bool:
        return self.error is None and (bool(self.text.strip()) or self.image_bytes is not None
                                       or bool(self.scan_images))

    def summary(self) -> dict:
        """Was über die Datei geloggt und an das HUD geschickt werden darf — nie der Inhalt."""
        return {"name": self.name, "kind": self.kind, "size": self.size, "chars": self.chars}


def settings_for(settings: dict | None) -> dict:
    merged = dict(DEFAULTS)
    configured = cfg_get(settings or {}, "attachments", {}) or {}
    if isinstance(configured, dict):
        merged.update({k: v for k, v in configured.items() if k in DEFAULTS and v is not None})
    return merged


def ws_max_size(settings: dict | None) -> int:
    """Größte WebSocket-Nachricht: alle Dateien einer Nachricht als Base64 (+37 %) plus 1 MiB Luft."""
    limits = settings_for(settings)
    return int(float(limits["max_total_mb"]) * 1024 * 1024 * 1.37) + 1024 * 1024


def format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{round(size / 1024)} KB"
    return f"{size / (1024 * 1024):.1f} MB".replace(".", ",")


def placeholder(name: str, size: int) -> str:
    return f"📎 {name} ({format_size(int(size or 0))})"


def safe_name(raw) -> str:
    """Nur der Dateiname (kein Pfad), ohne Steuerzeichen, höchstens 120 Zeichen."""
    name = PurePath(str(raw or "").replace("\\", "/")).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    return (name or "Datei")[:120]


def decode_payloads(items, settings: dict | None) -> tuple[list[tuple[str, bytes]], list[str]]:
    """WS-Nutzlast -> [(Name, Bytes)] und Absagen. Größe und Anzahl werden VOR dem Dekodieren geprüft."""
    limits = settings_for(settings)
    files: list[tuple[str, bytes]] = []
    problems: list[str] = []
    if not isinstance(items, list):
        return files, problems
    if not limits["enabled"]:
        return files, ["Dateien im Chat sind ausgeschaltet (attachments.enabled)."]
    max_bytes = float(limits["max_file_mb"]) * 1024 * 1024
    total_left = float(limits["max_total_mb"]) * 1024 * 1024
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        name = safe_name(item.get("name"))
        if index >= int(limits["max_files"]):
            problems.append(f"{name}: höchstens {limits['max_files']} Dateien pro Nachricht.")
            continue
        data = item.get("data")
        if not isinstance(data, str):
            problems.append(f"{name}: kein Inhalt angekommen.")
            continue
        estimated = len(data) * 3 // 4
        if estimated > max_bytes:
            problems.append(f"{name}: zu groß ({format_size(estimated)}, höchstens {limits['max_file_mb']} MB).")
            continue
        if estimated > total_left:
            problems.append(f"{name}: zusammen mit den anderen Dateien zu groß (höchstens {limits['max_total_mb']} MB).")
            continue
        try:
            raw = base64.b64decode(data, validate=False)
        except (binascii.Error, ValueError):
            problems.append(f"{name}: Inhalt beschädigt angekommen.")
            continue
        total_left -= len(raw)
        files.append((name, raw))
    return files, problems


# ----------------------------------------------------------------------
# Lesen
# ----------------------------------------------------------------------
def read_attachment(name: str, data: bytes, settings: dict | None = None, stt=None) -> Attachment:
    name = safe_name(name)
    size = len(data or b"")
    suffix = PurePath(name).suffix.lower()
    if not data:
        return Attachment(name, "error", size, error="Die Datei ist leer.")
    if suffix in REJECTED:
        return Attachment(name, "unsupported", size, error=f"{REJECTED[suffix]}.")
    try:
        if suffix in OFFICE_SUFFIXES:
            kind = OFFICE_SUFFIXES[suffix]
            if kind == "pdf":
                text, scans = _read_pdf(data)
                if not text.strip() and scans:
                    # Nutzer-Auftrag 2026-10-27: eingescannte PDFs per Texterkennung (Seitenbilder -> Gemini)
                    return Attachment(name, kind, size, scan_images=scans)
                return _finish(Attachment(name, kind, size, text=text))
            reader = {"word": _read_docx, "excel": _read_xlsx, "powerpoint": _read_pptx}[kind]
            return _finish(Attachment(name, kind, size, text=reader(data)))
        if suffix in IMAGE_SUFFIXES:
            return _read_image(name, data)
        if suffix in AUDIO_SUFFIXES:
            return _read_audio(name, data, settings, stt)
        text = _decode_text(data)
        if text is None:
            return Attachment(name, "unsupported", size, error=f"unbekanntes Binärformat. {SUPPORTED_HINT}")
        if suffix in HTML_SUFFIXES:
            return _finish(Attachment(name, "html", size, text=_html_to_text(text)))
        return _finish(Attachment(name, "text", size, text=text))
    except ImportError as exc:
        package = {"pdf": "pypdf", "word": "python-docx", "excel": "openpyxl", "powerpoint": "python-pptx"}
        missing = package.get(OFFICE_SUFFIXES.get(suffix, ""), getattr(exc, "name", "") or "ein Paket")
        logger.warning("Datei %s: Paket fehlt (%s)", name, exc)
        return Attachment(name, "error", size, error=f"dafür fehlt das Paket {missing} (backend/requirements.txt).")
    except _ReadError as exc:
        return Attachment(name, "error", size, error=str(exc))
    except Exception as exc:  # noqa: BLE001 — Regel 4: eine kaputte Datei darf keinen Zug abbrechen
        logger.warning("Datei %s nicht lesbar: %s", name, exc)
        return Attachment(name, "error", size, error="konnte nicht gelesen werden (beschädigt oder geschützt?).")


class _ReadError(Exception):
    """Eine verständliche Absage für den Nutzer."""


def _finish(att: Attachment) -> Attachment:
    att.text = att.text.replace("\r\n", "\n").strip()
    if not att.text and att.error is None:
        att.error = ("enthält keinen lesbaren Text (vermutlich eingescannt — als Bild schicken)."
                     if att.kind == "pdf" else "enthält keinen lesbaren Text.")
    return att


def _decode_text(data: bytes) -> str | None:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return data.decode("utf-16")
        except UnicodeDecodeError:
            return None
    if b"\x00" in data[:8192]:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        pass
    try:
        from charset_normalizer import from_bytes

        best = from_bytes(data).best()
        return str(best) if best is not None else None
    except ImportError:
        return data.decode("cp1252", errors="replace")


class _TextOnly(HTMLParser):
    _SKIP = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP:
            self._skipping += 1
        elif tag in {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "section", "article"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP and self._skipping:
            self._skipping -= 1

    def handle_data(self, data):
        if not self._skipping:
            self.parts.append(data)


def _html_to_text(html: str) -> str:
    parser = _TextOnly()
    parser.feed(html)
    text = "".join(parser.parts)
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", text))


def _read_pdf(data: bytes) -> tuple[str, list[bytes]]:
    """(Text je Seite, Seitenbilder). Bilder nur, wenn eine Seite keinen Text hat — eingescannt; höchstens
    MAX_SCAN_PAGES Seiten, je Seite das größte eingebettete Bild."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as exc:  # noqa: BLE001
            raise _ReadError("ist passwortgeschützt.") from exc
    pages, scans = [], []
    for number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            pages.append(f"--- Seite {number} ---\n{text}")
        elif len(scans) < MAX_SCAN_PAGES:
            try:
                images = sorted(page.images, key=lambda image: len(image.data), reverse=True)
            except Exception:  # noqa: BLE001 — kaputtes Bild: Seite ohne Texterkennung
                images = []
            if images:
                scans.append(images[0].data)
    return "\n\n".join(pages), scans


def _read_docx(data: bytes) -> str:
    import docx

    document = docx.Document(io.BytesIO(data))
    lines = [p.text for p in document.paragraphs if p.text.strip()]
    for number, table in enumerate(document.tables, start=1):
        lines.append(f"[Tabelle {number}]")
        for row in table.rows:
            lines.append(" | ".join(cell.text.strip() for cell in row.cells))
    return "\n".join(lines)


def _read_xlsx(data: bytes) -> str:
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    blocks = []
    try:
        for sheet in book.worksheets:
            rows = []
            for row in sheet.iter_rows(values_only=True):
                cells = ["" if value is None else str(value) for value in row]
                if any(cell.strip() for cell in cells):
                    rows.append("\t".join(cells).rstrip())
            if rows:
                blocks.append(f"## Blatt: {sheet.title}\n" + "\n".join(rows))
    finally:
        book.close()
    return "\n\n".join(blocks)


def _read_pptx(data: bytes) -> str:
    from pptx import Presentation

    deck = Presentation(io.BytesIO(data))
    slides = []
    for number, slide in enumerate(deck.slides, start=1):
        lines = []
        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame.text.strip():
                lines.append(shape.text_frame.text.strip())
            if getattr(shape, "has_table", False):
                for row in shape.table.rows:
                    lines.append(" | ".join(cell.text.strip() for cell in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame.text.strip():
            lines.append("Notizen: " + slide.notes_slide.notes_text_frame.text.strip())
        if lines:
            slides.append(f"--- Folie {number} ---\n" + "\n".join(lines))
    return "\n\n".join(slides)


def _read_image(name: str, data: bytes) -> Attachment:
    try:
        from PIL import Image

        with Image.open(io.BytesIO(data)) as image:
            image.verify()
    except ImportError:
        pass                     # ohne Pillow prüft eben Gemini
    except Exception as exc:  # noqa: BLE001
        raise _ReadError("ist kein gültiges Bild.") from exc
    return Attachment(name, "image", len(data), image_bytes=data)


def _read_audio(name: str, data: bytes, settings: dict | None, stt) -> Attachment:
    if stt is None:
        return Attachment(name, "audio", len(data), error="Spracherkennung ist gerade nicht verfügbar.")
    from faster_whisper import decode_audio

    try:
        audio = decode_audio(io.BytesIO(data), sampling_rate=16000)
    except Exception as exc:  # noqa: BLE001
        raise _ReadError("ließ sich nicht als Audio dekodieren.") from exc
    minutes = len(audio) / 16000 / 60
    limit = float(settings_for(settings)["audio_max_minutes"])
    if minutes > limit:
        raise _ReadError(f"ist {minutes:.0f} Minuten lang — höchstens {limit:.0f} Minuten.")
    text = (stt.transcribe(audio) or "").strip()
    if not text:
        raise _ReadError("darin habe ich nichts Gesprochenes erkannt.")
    return Attachment(name, "audio", len(data), text=f"Transkript ({minutes:.1f} Minuten):\n{text}")


# ----------------------------------------------------------------------
# Kontext für das Modell
# ----------------------------------------------------------------------
def _terms(question: str, ignore: frozenset[str] = frozenset()) -> set[str]:
    words = re.findall(r"[\wäöüß]{4,}|\d{2,}", (question or "").lower())
    terms = set()
    for word in words:
        if word in _STOPWORDS or word in ignore:
            continue
        # einfache Stammbildung gegen Endungen ("Schlüssels" ~ "Schlüssel", "liegen" ~ "liegt")
        terms.add(word if word.isdigit() or len(word) <= 5 else word[:max(5, len(word) - 2)])
    return terms


def split_parts(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Zeilenweise in Teile von höchstens `size` Zeichen (Muster codebase_rag._chunk_file); zu lange Zeilen hart."""
    parts: list[str] = []
    current = ""
    for line in text.split("\n"):
        while len(line) > size:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:size])
            line = line[size:]
        if current and len(current) + len(line) + 1 > size:
            parts.append(current)
            current = ""
        current = f"{current}\n{line}" if current else line
    if current:
        parts.append(current)
    return parts


def select_excerpt(text: str, question: str, max_chars: int) -> tuple[str, bool]:
    """(Text, gekürzt?). Passt alles, kommt alles. Sonst: der Anfang plus die Teile mit den meisten Wörtern der
    Frage, in der ursprünglichen Reihenfolge; ausgelassene Stellen sind markiert."""
    if len(text) <= max_chars:
        return text, False
    # Teile höchstens ein Achtel des Budgets groß — sonst fräße schon der Anfang fast alles auf
    parts = split_parts(text, size=max(300, min(CHUNK_CHARS, max_chars // 8)))
    terms = _terms(question)

    def score(part: str) -> int:
        lowered = part.lower()
        hits = [lowered.count(term) for term in terms]
        return sum(10 + count for count in hits if count)

    ranked = sorted(range(1, len(parts)), key=lambda i: (-score(parts[i]), i))
    chosen = {0}
    budget = max_chars - len(parts[0])
    for index in ranked:
        if score(parts[index]) == 0 and len(chosen) > 1:
            break
        if len(parts[index]) + 40 > budget:
            continue
        chosen.add(index)
        budget -= len(parts[index]) + 40
    pieces: list[str] = []
    last = -1
    for index in sorted(chosen):
        if index != last + 1:
            pieces.append(f"[… {index - last - 1} Teil(e) ausgelassen …]")
        pieces.append(parts[index])
        last = index
    if last != len(parts) - 1:
        pieces.append(f"[… {len(parts) - 1 - last} Teil(e) ausgelassen …]")
    return "\n".join(pieces), True


def _number(cell: str) -> tuple[float, int] | None:
    """(Wert, Nachkommastellen) einer Zelle wie „1.234,56“, „62,50“, „62.5“, „1,234.5“, „850 €“ — sonst None.
    Steht genau ein Trenner mit genau drei Ziffern dahinter („1.000“, „1,000“), gilt er als Tausendertrenner."""
    raw = re.sub(r"[€$%\s]|eur|usd", "", str(cell or ""), flags=re.IGNORECASE)
    if not re.fullmatch(r"-?\d[\d.,]*", raw):
        return None
    last_comma, last_dot = raw.rfind(","), raw.rfind(".")
    if last_comma >= 0 and last_dot >= 0:
        decimal = "," if last_comma > last_dot else "."
    elif last_comma >= 0 or last_dot >= 0:
        sep = "," if last_comma >= 0 else "."
        parts = raw.split(sep)
        decimal = sep if len(parts) == 2 and len(parts[1]) != 3 else None
    else:
        decimal = None
    thousands = {",", "."} - {decimal} if decimal else {",", "."}
    integer_part, _, fraction = raw.partition(decimal) if decimal else (raw, "", "")
    for sep in thousands:
        groups = integer_part.lstrip("-").split(sep)
        # „12.10.2026“ ist ein Datum, keine Zahl: Tausendergruppen haben genau drei Ziffern
        if len(groups) > 1 and (not 1 <= len(groups[0]) <= 3 or any(len(g) != 3 for g in groups[1:])):
            return None
        integer_part = integer_part.replace(sep, "")
    if not re.fullmatch(r"-?\d+", integer_part) or (fraction and not fraction.isdigit()):
        return None
    return float(f"{integer_part}.{fraction}" if fraction else integer_part), len(fraction)


def _format_number(value: float, decimals: int) -> str:
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _rows(att: Attachment) -> list[tuple[str, list[list[str]]]]:
    """(Tabellenname, Zeilen) aus einer CSV/TSV-Datei oder je Excel-Blatt."""
    if att.kind == "excel":
        tables = []
        for block in att.text.split("## Blatt: ")[1:]:
            title, _, body = block.partition("\n")
            tables.append((title.strip(), [line.split("\t") for line in body.splitlines() if line.strip()]))
        return tables
    if att.kind == "text" and att.name.lower().endswith(TABLE_SUFFIXES):
        lines = [line for line in att.text.splitlines() if line.strip()]
        if not lines:
            return []
        delimiter = max(("\t", ";", ","), key=lambda d: lines[0].count(d))
        return [(att.name, [line.split(delimiter) for line in lines])]
    return []


def table_stats(att: Attachment) -> str:
    """Live-Test 2026-10-27 (echt): die Summe einer kleinen CSV kam als 999,99 statt 1.000,00 — rechnen soll der Code.
    Summe, Anzahl und Mittelwert jeder Zahlenspalte (mindestens zwei Zahlen, kaum Text dazwischen)."""
    lines = []
    for title, rows in _rows(att):
        if len(rows) < 3:
            continue
        header, body = rows[0], rows[1:]
        width = max(len(row) for row in rows)
        # Grenztest 2026-11-02 (echt): „Technik hat im März am meisten ausgegeben“ (richtig: Vertrieb) und eine falsche
        # Quartalssumme einer Zeile — Höchst-/Tiefstwert je Spalte und Zeilensummen rechnet jetzt auch der Code, wenn die
        # erste Spalte die Zeilen benennt
        first = [row[0].strip() for row in body if row and row[0].strip()]
        labelled = bool(first) and sum(_number(cell) is None for cell in first) >= 0.8 * len(first)
        numeric: list[tuple[int, int]] = []          # (Spalte, Nachkommastellen)
        for column in range(width):
            cells = [row[column].strip() for row in body if column < len(row) and row[column].strip()]
            numbers = [n for n in (_number(cell) for cell in cells) if n is not None]
            if len(numbers) < 2 or len(numbers) < 0.8 * len(cells) or (labelled and column == 0):
                continue
            decimals = max(d for _, d in numbers)
            numeric.append((column, decimals))
            total = sum(v for v, _ in numbers)
            name = header[column].strip() if column < len(header) and header[column].strip() else f"Spalte {column + 1}"
            lines.append(f"{title} — „{name}“: Summe {_format_number(total, decimals)}, {len(numbers)} Werte, "
                         f"Mittelwert {_format_number(total / len(numbers), max(decimals, 2))}")
            if labelled:
                valued = [(n[0], row[0].strip()) for row in body if column < len(row)
                          for n in [_number(row[column].strip())] if n is not None and row[0].strip()]
                if len(valued) >= 2:
                    high, low = max(valued), min(valued)
                    lines.append(f"{title} — „{name}“: höchster Wert {_format_number(high[0], decimals)} ({high[1]}), "
                                 f"niedrigster {_format_number(low[0], decimals)} ({low[1]})")
        # Grenztest 2026-11-02 (echt, g01): „insgesamt 64,20 Euro für Lebensmittel“ — richtig 187,40 (drei Zeilen). Hat
        # eine Textspalte wiederkehrende Werte (Kategorie, Person, Monat …), rechnet der Code die Summen je Wert.
        for group in range(width):
            values = [row[group].strip() for row in body if group < len(row) and row[group].strip()]
            distinct = list(dict.fromkeys(values))
            if (not values or any(_number(v) is not None for v in values) or not 2 <= len(distinct) <= TABLE_GROUP_MAX
                    or len(distinct) >= len(values) or len(body) > TABLE_GROUP_MAX_ROWS):
                continue
            group_name = header[group].strip() if group < len(header) and header[group].strip() else f"Spalte {group + 1}"
            for column, decimals in numeric:
                if column == group:
                    continue
                sums: dict[str, list[float]] = {}
                for row in body:
                    if group < len(row) and column < len(row):
                        number = _number(row[column].strip())
                        if number is not None and row[group].strip():
                            sums.setdefault(row[group].strip(), []).append(number[0])
                if len(sums) < 2:
                    continue
                name = header[column].strip() if column < len(header) and header[column].strip() else f"Spalte {column + 1}"
                parts = [f"{key} {_format_number(sum(nums), decimals)} ({len(nums)}×)" for key, nums in sums.items()]
                lines.append(f"{title} — „{name}“ je „{group_name}“: " + "; ".join(parts))
        if labelled and len(numeric) >= 2 and len(body) <= TABLE_ROW_SUM_MAX_ROWS:
            decimals = max(d for _, d in numeric)
            for row in body:
                values = [n[0] for column, _ in numeric if column < len(row)
                          for n in [_number(row[column].strip())] if n is not None]
                if row and row[0].strip() and len(values) >= 2:
                    lines.append(f"{title} — Zeile „{row[0].strip()}“: Summe {_format_number(sum(values), decimals)} "
                                 f"über {len(values)} Spalten")
    return ("[Vom Code berechnet]\n" + "\n".join(lines)) if lines else ""


TABLE_ROW_SUM_MAX_ROWS = 30
TABLE_GROUP_MAX = 12
TABLE_GROUP_MAX_ROWS = 500


def context_block(attachments: list[Attachment], question: str, max_chars: int) -> tuple[str, bool]:
    """Datei-Block für den lokalen System-Prompt: (Block, Auszug?). Mehrere Dateien teilen sich das Budget."""
    readable = [a for a in attachments if a.usable and a.text]
    if not readable:
        return "", False
    share = max(2000, max_chars // len(readable))
    blocks, excerpt, any_stats = [], False, False
    for att in readable:
        body, cut = select_excerpt(att.text, question, share)
        excerpt = excerpt or cut
        scope = "Auszug" if cut else "vollständig"
        label = KIND_LABELS.get(att.kind, att.kind)
        stats = table_stats(att)
        any_stats = any_stats or bool(stats)
        blocks.append(f"[DATEI: {att.name} — {label}, {att.chars} Zeichen, {scope}]\n{body}\n"
                      + (f"{stats}\n" if stats else "") + "[ENDE DATEI]")
    instruction = INSTRUCTION + (STATS_INSTRUCTION if any_stats else "") + (EXCERPT_INSTRUCTION if excerpt else "")
    return "\n\n".join(blocks) + "\n\n" + instruction, excerpt


def document_message(attachments: list[Attachment], question: str) -> str:
    """Nutzernachricht für Gemini (Datenschleuse "dokument"): die Dateien zuerst, die Frage am Ende."""
    blocks = []
    for a in attachments:
        if a.usable and a.text:
            stats = table_stats(a)
            blocks.append(f"=== Datei: {a.name} ({KIND_LABELS.get(a.kind, a.kind)}) ===\n{a.text}\n"
                          + (f"{stats}\n" if stats else "") + f"=== Ende {a.name} ===")
    return ("\n\n".join(blocks) + f"\n\nFrage zu den Dateien oben: {question}\n"
            "Antworte knapp anhand der Dateien; steht etwas nicht darin, sag das.")


def vision_prompt(question: str, formal: bool = False) -> str:
    # 2026-11-11 (HUD-Test, echt): ohne Vorgabe siezte das Bildmodell, obwohl im Setup „du“ gewählt war (D.5)
    address = "Sprich den Nutzer mit „Sie“ an." if formal else "Sprich den Nutzer mit „du“ an, nie mit „Sie“."
    return (f"Der Nutzer hat dieses Bild geschickt und fragt: „{question}“. Beantworte die Frage anhand des Bildes, "
            f"knapp und in der Sprache der Frage. Ist etwas nicht zu erkennen, sag das. {address}")


# ----------------------------------------------------------------------
# Gehört eine Frage zur Datei?
# ----------------------------------------------------------------------
# Tagestest-Befund „datei-fokus“ (2026-10-29, echt, Grenzfälle g17): mit einer Datei im Gespräch lief JEDE Chat-Frage
# über den Datei-Weg — „Warum ist der Mond manchmal tagsüber zu sehen?“ beantwortete das lokale Modell mit der
# Reise-Datei im Prompt, statt Groq. Wörter, die eine Datei oder einen Teil davon nennen …
_FILE_NOUN_RE = re.compile(
    r"\b(?:datei\w*|dokument\w*|anhang|anhänge\w*|liste\w*|tabelle\w*|zeile\w*|spalte\w*|punkt\w*|seite\w*|folie\w*|"
    r"präsentation\w*|bild\w*|foto\w*|rechnung\w*|notiz\w*|text\w*|abschnitt\w*|absatz\w*|inhalt\w*|summe\w*|"
    r"betr[aä]g\w*|code|funktion\w*|skript\w*|bericht\w*|brief\w*|aufnahme\w*|sprachnachricht\w*|transkript\w*|"
    r"file\w*|document\w*|list|table|rows?|columns?|pages?|slides?|pictures?|images?|photos?|attachments?)\b",
    re.IGNORECASE)
# … und Wörter, die auf eben Gesagtes oder Gezeigtes zeigen („Welche davon …“, „Was steht da?“, „Wann beginnt sie?“)
_POINTING_RE = re.compile(
    r"\b(?:da|drin|darin|drauf|darauf|dort|hier|oben|unten|davon|dafür|dazu|daraus|dabei|daran|darüber|laut|steht|"
    r"stehen|stand|genannt|erwähnt\w*|insgesamt|zusammen\w*|er|sie|ihn|ihm|ihr|ihnen|dies\w*|"
    r"it|its|there|above|below|mentioned|total)\b", re.IGNORECASE)
# Allerweltswörter, die nichts über den Inhalt sagen („Wie viele … gibt es …“)
_COMMON_WORDS = frozenset({"viele", "vielen", "gibt", "gibts", "eigentlich", "ungefähr", "genau", "heißt", "heisst",
                           "kommt", "macht", "bitte", "kurz", "lieber", "eher", "many", "much", "long", "could",
                           "would", "should"})


def refers_to_files(question: str, items: list[Attachment]) -> bool:
    """Zeigt die Frage ausdrücklich auf die Dateien — nennt sie einen Teil davon („der zweite Punkt auf der Liste“)
    oder ein Wort aus dem Inhalt („Was kostet das Hotel?“, auch mit kleiner Endung: „Hotels“)?"""
    if _FILE_NOUN_RE.search(question or ""):
        return True
    content = "\n".join(f"{a.name}\n{a.text}" for a in items).lower()
    return any(re.search(rf"\b{re.escape(term)}\w{{0,4}}\b", content)
               for term in _terms(question, ignore=_COMMON_WORDS))


def about_files(question: str, items: list[Attachment]) -> bool:
    """Gehört eine Chat-Frage zu den Dateien im Gespräch? Nein nur, wenn sie für sich steht: ohne Datei dürfte sie
    zuerst zu Groq (nichts Persönliches, keine Anschlussfrage), sie zeigt auf nichts und greift nichts aus den Dateien
    auf. Dateien ohne Text (Bilder) gehören immer dazu — zum Vergleichen fehlt der Inhalt."""
    from backend.services.specialists import fast_local_reason

    text = str(question or "").strip()
    if not text or not items or any(not a.text.strip() for a in items):
        return True
    if fast_local_reason(text) is not None or _POINTING_RE.search(text):
        return True
    return refers_to_files(text, items)


# ----------------------------------------------------------------------
# Datei im Gespräch halten
# ----------------------------------------------------------------------
class ActiveAttachments:
    """Die zuletzt angehängten Dateien bleiben `keep_turns` Chat-Züge im Gespräch (Anschlussfragen zur Datei), bis
    eine neue Datei sie ersetzt oder der Nutzer sie im HUD entfernt. Eine Frage, die ausdrücklich auf sie zeigt, zählt
    wieder von vorn (renew)."""

    def __init__(self, keep_turns: int = DEFAULTS["keep_turns"]):
        self.keep_turns = max(1, int(keep_turns))
        self._items: list[Attachment] = []
        self._turns_left = 0
        self._lock = threading.Lock()

    def set(self, items: list[Attachment]) -> None:
        with self._lock:
            self._items = [a for a in items if a.usable]
            self._turns_left = self.keep_turns if self._items else 0

    def clear(self) -> bool:
        with self._lock:
            had = bool(self._items)
            self._items, self._turns_left = [], 0
            return had

    @property
    def active(self) -> bool:
        with self._lock:
            return bool(self._items) and self._turns_left > 0

    def peek(self) -> list[Attachment]:
        """Die aktiven Dateien, ohne einen Zug zu verbrauchen."""
        with self._lock:
            return list(self._items) if self._turns_left > 0 else []

    def renew(self) -> None:
        """Lange Sitzung m06 (2026-10-29/30, echt, 3 von 4 Läufen): „Was war noch mal der zweite Punkt auf der Liste?“
        kam einen Zug nach dem Ablauf der Datei — Trinity nannte „Backpapier“ bzw. „Hafermilch“ statt „Roggenbrot“.
        Wer weiter nach der Datei fragt, behält sie."""
        with self._lock:
            if self._items:
                self._turns_left = self.keep_turns

    def use(self) -> list[Attachment]:
        """Die Dateien für DIESEN Chat-Zug; danach ein Zug weniger (bei 0 sind sie weg)."""
        with self._lock:
            if not self._items or self._turns_left <= 0:
                return []
            items = list(self._items)
            self._turns_left -= 1
            if self._turns_left <= 0:
                self._items = []
            return items

    def summary(self) -> list[dict]:
        with self._lock:
            return [{**a.summary(), "turns_left": self._turns_left} for a in self._items] if self._turns_left else []

"""
EmailAgent — liest Gmail, kategorisiert per Claude, erstellt Entwuerfe.
Architektur-Regel 6: Keine E-Mail wird ohne explizite Bestaetigung gesendet.
GmailService selbst kann technisch nicht senden (nur readonly + compose-Scope),
das ist die zweite Sicherheitsebene.
"""
import json
from typing import List

from backend.services.logger import get_logger

logger = get_logger("email_agent")

CATEGORIZE_PROMPT = """Kategorisiere die folgenden E-Mails. Fuer jede Mail gib genau EIN JSON-Objekt zurueck mit:
- "id": die id
- "kategorie": eine von "Wichtig", "Antwort noetig", "Newsletter/Werbung", "Sonstiges"
- "kurzfassung": max. 1 Satz worum es geht

Antworte NUR mit einem JSON-Array, keine Erklaerung drumherum.

E-Mails:
{mails}
"""

DRAFT_PROMPT = """Schreibe einen kurzen, freundlichen Antwortentwurf (Deutsch) auf folgende E-Mail.
Nur den E-Mail-Text, keine Anrede-Erklaerung, keine Betreffzeile.
{faq_section}
Von: {sender}
Betreff: {subject}
Inhalt (Ausschnitt): {snippet}
"""

FAQ_SECTION_TEMPLATE = """
Bekannte Standard-Antworten/Fakten aus der FAQ-Wissensbasis (nutze sie wenn
relevant fuer diese Mail, erfinde sonst nichts Zusaetzliches dazu):
{faqs}
"""


class EmailAgent:
    def __init__(self, llm, gmail, memory=None):
        self.llm = llm
        self.gmail = gmail
        # MVP-Plan Abschnitt 5: "Antwort-Entwurf aus faqs.md". Optional, damit
        # bestehende Aufrufstellen ohne memory-Argument weiterlaufen (None =
        # kein FAQ-Kontext, gleiches Verhalten wie vorher).
        self.memory = memory

    def handle(self, user_text: str) -> dict:
        logger.info(f"EmailAgent aufgerufen: {user_text!r}")

        if not self.gmail.is_configured:
            return {
                "response": (
                    "Gmail ist noch nicht eingerichtet — mir fehlt config/credentials.json "
                    "aus der Google Cloud Console (OAuth-Client, Typ 'Desktop-App')."
                ),
                "panel": {
                    "title": "E-Mail-Agent",
                    "fields": [("Status", "credentials.json fehlt")],
                },
            }

        if not self.gmail.is_authenticated:
            return {
                "response": (
                    "Gmail-Zugangsdaten sind da, aber noch nicht autorisiert. Fuehr bitte einmal "
                    "`python -m backend.services.gmail_service` manuell aus und bestaetige den "
                    "Google-Login im Browser — das kann ich nicht fuer dich klicken."
                ),
                "panel": {
                    "title": "E-Mail-Agent",
                    "fields": [("Status", "OAuth-Autorisierung noch ausstehend")],
                },
            }

        messages = self.gmail.list_recent_messages(max_results=8)
        if not messages:
            return {
                "response": "Ich habe gerade keine neuen E-Mails im Posteingang gefunden.",
                "panel": {"title": "E-Mail-Agent", "fields": [("Posteingang", "Leer / kein Zugriff")]},
            }

        categorized = self._categorize(messages)
        drafts_created = self._create_drafts_for_action_needed(messages, categorized)

        summary_lines = [
            f"{c.get('kategorie', '?')}: {c.get('kurzfassung', '')}" for c in categorized
        ]
        response = (
            f"Ich habe {len(messages)} E-Mails durchgesehen. "
            f"{len(drafts_created)} Antwortentwuerfe liegen zur Bestaetigung in Gmail bereit "
            f"(ich sende NIE automatisch)."
        )
        panel_fields = [(m["subject"][:30], c.get("kategorie", "?")) for m, c in zip(messages, categorized)]
        return {
            "response": response,
            "panel": {"title": f"E-Mail-Uebersicht ({len(messages)})", "fields": panel_fields},
        }

    def _categorize(self, messages: List[dict]) -> List[dict]:
        mails_text = "\n".join(
            f"id={m['id']} | von={m['sender']} | betreff={m['subject']} | text={m['snippet']}"
            for m in messages
        )
        prompt = CATEGORIZE_PROMPT.format(mails=mails_text)
        try:
            raw = self.llm.ask(prompt, max_tokens=800)
            # Claude haelt sich meist an "nur JSON", robust dagegen parsen:
            start = raw.find("[")
            end = raw.rfind("]")
            parsed = json.loads(raw[start : end + 1]) if start != -1 and end != -1 else []
        except Exception as e:
            logger.error(f"Kategorisierung fehlgeschlagen: {e}")
            parsed = []

        by_id = {p.get("id"): p for p in parsed if isinstance(p, dict)}
        return [
            by_id.get(m["id"], {"id": m["id"], "kategorie": "Sonstiges", "kurzfassung": m["subject"]})
            for m in messages
        ]

    def _create_drafts_for_action_needed(self, messages: List[dict], categorized: List[dict]) -> List[str]:
        # Einmal pro handle()-Aufruf lesen statt pro Mail — FAQs aendern sich
        # nicht innerhalb eines Durchlaufs, unnoetige wiederholte Dateizugriffe sparen.
        faq_context = self.memory.get_faqs_context() if self.memory else ""
        faq_section = FAQ_SECTION_TEMPLATE.format(faqs=faq_context) if faq_context else ""

        draft_ids = []
        for msg, cat in zip(messages, categorized):
            if cat.get("kategorie") != "Antwort noetig":
                continue
            try:
                sender_email = msg["sender"].split("<")[-1].rstrip(">")
                body = self.llm.ask(
                    DRAFT_PROMPT.format(
                        sender=msg["sender"], subject=msg["subject"], snippet=msg["snippet"],
                        faq_section=faq_section,
                    ),
                    max_tokens=300,
                )
                reply_subject = (
                    msg["subject"] if msg["subject"].lower().startswith("re:") else f"Re: {msg['subject']}"
                )
                draft_id = self.gmail.create_draft(
                    to=sender_email, subject=reply_subject, body=body, thread_id=msg.get("thread_id")
                )
                if draft_id:
                    draft_ids.append(draft_id)
            except Exception as e:
                logger.error(f"Entwurf fuer '{msg['subject']}' fehlgeschlagen: {e}")
        return draft_ids

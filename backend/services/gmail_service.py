"""
GmailService — einziger Zugangspunkt zu Gmail.
Architektur-Regel 5: Keine Keys hardcoden — credentials.json/token.json kommen
aus den in config/settings.json hinterlegten Pfaden.
Architektur-Regel 6: Keine E-Mail wird ohne explizite Bestaetigung gesendet —
dieser Service kann NUR lesen und Entwuerfe (Drafts) anlegen, niemals senden.

OAuth-Ablauf (einmalig, muss vom Nutzer selbst bestaetigt werden):
  1. Google Cloud Console -> OAuth-Client (Typ "Desktop-App") anlegen,
     credentials.json nach config/credentials.json legen.
  2. `python -m backend.services.gmail_service` ausfuehren -> oeffnet einen
     Browser mit Googles Consent-Screen. Der Nutzer muss dort selbst auf
     "Zulassen" klicken (das kann/darf Trinity nicht automatisieren).
  3. Danach liegt config/token.json und wird automatisch erneuert.
"""
import base64
from email.mime.text import MIMEText
from pathlib import Path
from typing import List, Optional

from .config import load_settings, get_root_dir
from .logger import get_logger
from .graph_state_service import log_event

logger = get_logger("gmail_service")

SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",  # Entwuerfe anlegen, NICHT senden
]


class GmailService:
    def __init__(self):
        settings = load_settings()
        cfg = settings.get("gmail", {})
        root = get_root_dir()
        self._credentials_path = root / cfg.get("credentials_path", "config/credentials.json")
        self._token_path = root / cfg.get("token_path", "config/token.json")
        self._service = None

    @property
    def is_configured(self) -> bool:
        return self._credentials_path.exists()

    @property
    def is_authenticated(self) -> bool:
        return self._token_path.exists()

    def _get_credentials(self):
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow

        creds = None
        if self._token_path.exists():
            creds = Credentials.from_authorized_user_file(str(self._token_path), SCOPES)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self._credentials_path.exists():
                    raise FileNotFoundError(
                        f"Gmail credentials.json fehlt unter {self._credentials_path}. "
                        "Aus Google Cloud Console herunterladen (OAuth-Client, Typ Desktop-App)."
                    )
                logger.info(
                    "Kein gueltiges Gmail-Token vorhanden — oeffne Browser fuer OAuth-Consent. "
                    "Bitte im Browser-Fenster selbst bestaetigen."
                )
                flow = InstalledAppFlow.from_client_secrets_file(
                    str(self._credentials_path), SCOPES
                )
                creds = flow.run_local_server(port=0)
            self._token_path.write_text(creds.to_json(), encoding="utf-8")
        return creds

    def _ensure_service(self):
        if self._service is not None:
            return
        from googleapiclient.discovery import build

        creds = self._get_credentials()
        self._service = build("gmail", "v1", credentials=creds)

    def list_recent_messages(self, max_results: int = 10, query: str = "in:inbox") -> List[dict]:
        """Liest die juengsten Nachrichten (nur Lesen, Regel 6). Gibt vereinfachte
        Dicts zurueck: {id, sender, subject, snippet}."""
        try:
            self._ensure_service()
            resp = (
                self._service.users()
                .messages()
                .list(userId="me", q=query, maxResults=max_results)
                .execute()
            )
            messages = []
            for item in resp.get("messages", []):
                msg = (
                    self._service.users()
                    .messages()
                    .get(userId="me", id=item["id"], format="metadata",
                         metadataHeaders=["From", "Subject"])
                    .execute()
                )
                headers = {h["name"]: h["value"] for h in msg.get("payload", {}).get("headers", [])}
                messages.append(
                    {
                        "id": msg["id"],
                        "thread_id": msg.get("threadId"),
                        "sender": headers.get("From", "?"),
                        "subject": headers.get("Subject", "(kein Betreff)"),
                        "snippet": msg.get("snippet", ""),
                    }
                )
            return messages
        except Exception as e:
            logger.error(f"Konnte Nachrichten nicht lesen: {e}")
            log_event("gmail_service", f"Fehler beim Lesen: {e}")
            return []

    def create_draft(self, to: str, subject: str, body: str, thread_id: Optional[str] = None) -> Optional[str]:
        """Legt einen Entwurf an (sendet NIEMALS). Gibt die Draft-ID zurueck oder None."""
        try:
            self._ensure_service()
            message = MIMEText(body)
            message["to"] = to
            message["subject"] = subject
            raw = base64.urlsafe_b64encode(message.as_bytes()).decode()
            body_payload = {"message": {"raw": raw}}
            if thread_id:
                body_payload["message"]["threadId"] = thread_id

            draft = (
                self._service.users()
                .drafts()
                .create(userId="me", body=body_payload)
                .execute()
            )
            logger.info(f"Entwurf angelegt (id={draft.get('id')}), NICHT gesendet.")
            return draft.get("id")
        except Exception as e:
            logger.error(f"Konnte Entwurf nicht anlegen: {e}")
            return None


if __name__ == "__main__":
    # Direkter Test: python -m backend.services.gmail_service
    # Fuehrt bei Bedarf den OAuth-Flow aus (oeffnet Browser, Nutzer muss bestaetigen)
    # und listet die 5 juengsten Inbox-Nachrichten.
    svc = GmailService()
    if not svc.is_configured:
        print(
            f"config/credentials.json fehlt. Aus Google Cloud Console herunterladen "
            f"(OAuth-Client, Typ 'Desktop-App') und dort ablegen."
        )
    else:
        msgs = svc.list_recent_messages(max_results=5)
        print(f"{len(msgs)} Nachrichten gefunden:")
        for m in msgs:
            print(f" - [{m['sender']}] {m['subject']} — {m['snippet'][:60]}")

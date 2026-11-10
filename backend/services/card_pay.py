"""Stufe Karte des Wallets (Zieldatei 4.6, Plan-Schritt 6, Nutzer-Entscheidung 2026-11-10).

Für Privatkunden in Deutschland gibt es keine Karten-API mit programmierbarem Limit (Recherche 2026-11-10). Deshalb:
die eigene virtuelle Karte des Nutzers aus seiner Bank-App, mit dort gesetztem Limit — das Limit der Bank ist die harte
Grenze, Trinitys Grenzen gelten zusätzlich.

  - Die Kartendaten liegen nur im Schlüsselspeicher (`wallet.card`, Klasse „Geheim“), nach außen nur die letzten 4 Ziffern.
  - Bezahlt wird nur auf einem freigegebenen Shop (Freigabeliste) und nur nach Freigabe (payments.py). Fester Code füllt
    die Felder (`autocomplete="cc-*"`, auch in den iframes der Zahlungsanbieter), kein Modell, kein Bildschirmfoto.
  - Die Seite geht über PublicOnlyProxy (nie ins Heimnetz); landet der Browser auf einem anderen Shop, wird nichts gefüllt.
  - Die Bestätigung der Bank (SCA) macht der Nutzer in seiner Bank-App. Ob es durchging, weiß Trinity nicht sicher —
    die Buchung bleibt „wird gesendet“ und zählt als ausgegeben.
  - Shop nicht freigegeben, keine Karte oder Kartenzahlung aus: nur ein vorbereiteter Kauf (Link, Betrag, Zweck).

shortcut: ein Checkout über mehrere Seiten (Warenkorb → Adresse → Zahlung) ist nicht abgedeckt — die Adresse muss
direkt die Zahlungsseite sein; erweitern, wenn ein konkreter Shop das braucht.
Diese Datei ändert die Selbstentwicklung nie (SELF_DEV_PROTECTED_PATHS).
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
from datetime import date
from decimal import Decimal, InvalidOperation

from backend.services import keystore, wallet_policy
from backend.services.config import get as cfg_get
from backend.services.data_gate import register_runtime_secret

logger = logging.getLogger("trinity.card_pay")

CARD_NAME = "wallet.card"
SELECTORS = {
    "number": ['input[autocomplete="cc-number"]', 'input[name="cardnumber"]', 'input[name="cardNumber"]'],
    "exp": ['input[autocomplete="cc-exp"]', 'input[name="exp-date"]'],
    "exp_month": ['input[autocomplete="cc-exp-month"]', 'select[autocomplete="cc-exp-month"]'],
    "exp_year": ['input[autocomplete="cc-exp-year"]', 'select[autocomplete="cc-exp-year"]'],
    "cvc": ['input[autocomplete="cc-csc"]', 'input[name="cvc"]', 'input[name="cvv"]'],
    "name": ['input[autocomplete="cc-name"]'],
}
SUBMIT = 'button[type="submit"], input[type="submit"]'
# Sicherheitsprüfung 2026-11-10: Kartendaten nur in Frames des freigegebenen Shops oder dieser Zahlungsanbieter (auch
# Subdomains); ergänzbar über wallet.card_frame_hosts. Ein eingebettetes fremdes iframe bekommt nie eine Kartennummer.
PAYMENT_FRAME_HOSTS = ("stripe.com", "adyen.com", "braintreegateway.com", "paypal.com", "mollie.com", "checkout.com",
                       "paymill.com", "unzer.com", "payone.com", "computop.com")
_BUY_RE = re.compile(
    r"^\s*(?:bitte\s+)?(?:kaufe|bestelle|bezahle)\s+(?:mit\s+karte\s+)?(https?://\S+)\s+(?:für|fuer|zu)\s+"
    r"(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:€|euro\b)(?:\s*[,:;–-]?\s*(?:zweck:?\s*|für\s+|fuer\s+)?(.{3,200}?))?\s*[.!]?\s*$",
    re.IGNORECASE)


def _luhn(number: str) -> bool:
    digits = [int(d) for d in number][::-1]
    total = sum(d if i % 2 == 0 else (d * 2 - 9 if d * 2 > 9 else d * 2) for i, d in enumerate(digits))
    return total % 10 == 0


def validate(number, exp_month, exp_year, cvc, name="", today: date | None = None) -> tuple[dict | None, str]:
    digits = re.sub(r"[\s-]", "", str(number or ""))
    if not digits.isdigit() or not 12 <= len(digits) <= 19 or not _luhn(digits):
        return None, "Die Kartennummer stimmt nicht (Prüfziffer)."
    try:
        month, year = int(exp_month), int(exp_year)
    except (TypeError, ValueError):
        return None, "Ablaufdatum fehlt."
    year = year + 2000 if year < 100 else year
    today = today or date.today()
    if not 1 <= month <= 12 or (year, month) < (today.year, today.month):
        return None, "Die Karte ist abgelaufen oder das Datum stimmt nicht."
    code = str(cvc or "").strip()
    if not re.fullmatch(r"\d{3,4}", code):
        return None, "Die Prüfnummer (CVC) hat 3 oder 4 Ziffern."
    return {"number": digits, "exp_month": month, "exp_year": year, "cvc": code,
            "name": re.sub(r"[^\w .'-]", "", str(name or ""))[:60]}, "ok"


def store(card: dict) -> bool:
    return keystore.secret_set(CARD_NAME, json.dumps(card))


def load() -> dict | None:
    raw = keystore.secret_get(CARD_NAME)
    if not raw:
        return None
    try:
        card = json.loads(raw)
    except ValueError:
        return None
    register_runtime_secret(card.get("number", ""))
    register_runtime_secret(raw)
    return card


def summary() -> dict | None:
    card = load()
    if not card:
        return None
    return {"last4": card["number"][-4:], "exp": f"{card['exp_month']:02d}/{card['exp_year'] % 100:02d}"}


def remove() -> bool:
    return keystore.secret_delete(CARD_NAME)


def parse_buy_command(text: str) -> dict | None:
    if not isinstance(text, str) or len(text) > 500:
        return None
    match = _BUY_RE.match(text)
    if not match:
        return None
    return {"action": "buy", "url": match.group(1).rstrip(".,;"), "eur": match.group(2).replace(",", "."),
            "purpose": (match.group(3) or "").strip()}


def card_usable(settings: dict, host: str) -> str | None:
    """None = Karte darf hier eingesetzt werden; sonst der Grund für einen vorbereiteten Kauf."""
    if "card" not in (cfg_get(settings, "wallet.kinds", list(wallet_policy.DEFAULT_KINDS)) or []):
        return "Kartenzahlung ist aus (Panel Wallet)"
    if keystore.secret_get(CARD_NAME) is None:
        return "keine Karte hinterlegt"
    if not wallet_policy.allowlisted(settings, host):
        return f"der Shop {host} steht nicht auf der Freigabeliste"
    return None


# --- Checkout ---------------------------------------------------------------------------------------------------
def _find(frames, keys):
    for frame in frames:
        for selector in keys:
            try:
                element = frame.query_selector(selector)
            except Exception:  # noqa: BLE001 — abgetrennter Frame
                element = None
            if element is not None:
                return frame, element
    return None, None


def _frame_allowed(frame, shop_host: str, extra_hosts=()) -> bool:
    host = _host(str(getattr(frame, "url", "") or ""))
    if not host:
        return False                                   # about:blank/srcdoc: Herkunft nicht prüfbar — nicht füllen
    if host == shop_host:
        return True
    return any(host == p or host.endswith("." + p) for p in (*PAYMENT_FRAME_HOSTS, *extra_hosts))


def fill_and_submit(page, card: dict, shop_host: str, extra_hosts=(), progress: dict | None = None) -> str | None:
    """Felder füllen und absenden. None = abgesendet; sonst warum nicht (dann ist NICHTS abgesendet).
    `progress` hält fest, ob schon gefüllt bzw. geklickt wurde — ein Fehler danach zählt nicht als „nichts passiert“."""
    progress = progress if progress is not None else {}
    frames = [f for f in list(getattr(page, "frames", None) or [page]) if _frame_allowed(f, shop_host, extra_hosts)]
    number_frame, number = _find(frames, SELECTORS["number"])
    _, cvc = _find(frames, SELECTORS["cvc"])
    _, exp = _find(frames, SELECTORS["exp"])
    _, month = _find(frames, SELECTORS["exp_month"])
    _, year = _find(frames, SELECTORS["exp_year"])
    if number is None or cvc is None or (exp is None and (month is None or year is None)):
        return "Kartenfelder nicht gefunden"
    # Sicherheitsprüfung 2026-11-10: Knopf VOR dem Füllen suchen — fehlt er, kommt keine Kartennummer in die Seite
    _, button = _find([number_frame, *[f for f in frames if f is not number_frame]], [SUBMIT])
    if button is None:
        return "Absende-Knopf nicht gefunden"
    progress["filled"] = True
    number.fill(card["number"])
    cvc.fill(card["cvc"])
    if exp is not None:
        exp.fill(f"{card['exp_month']:02d}/{card['exp_year'] % 100:02d}")
    else:
        for element, value in ((month, f"{card['exp_month']:02d}"), (year, str(card["exp_year"]))):
            if element.evaluate("e => e.tagName") == "SELECT":
                element.select_option(value)
            else:
                element.fill(value)
    _, name = _find(frames, SELECTORS["name"])
    if name is not None and card.get("name"):
        name.fill(card["name"])
    progress["clicked"] = True
    button.click()
    return None


def _host(url: str) -> str:
    return (urllib.parse.urlparse(url).hostname or "").lower()


def card_executor(settings: dict, browser_factory=None, wait_s: float = 60.0):
    """Weg „card“ für payments.Payments. `browser_factory()` -> Objekt mit navigate(url), _page, close()."""
    def default_factory():
        from backend.services.web_browser_service import PublicOnlyProxy, WebBrowserService

        proxy = PublicOnlyProxy(timeout=30)
        browser = WebBrowserService(headless=True, proxy_server=proxy.server)
        browser._proxy = proxy
        return browser

    def run(entry: dict, details: dict) -> dict:
        url = str(details.get("checkout_url") or "")
        host = _host(url)
        if not url.startswith("https://") or not host or host != str(entry.get("recipient", "")).lower():
            return {"ok": False, "error": "Shop-Adresse fehlt oder passt nicht zur Freigabe"}
        if not wallet_policy.allowlisted(settings, host):
            return {"ok": False, "error": "Shop steht nicht auf der Freigabeliste"}
        card = load()
        if not card:
            return {"ok": False, "error": "keine Karte hinterlegt"}
        browser = (browser_factory or default_factory)()
        progress: dict = {}
        extra = [h for h in (cfg_get(settings, "wallet.card_frame_hosts", []) or []) if isinstance(h, str) and h.strip()]
        try:
            if not browser.navigate(url):
                return {"ok": False, "error": "Shop nicht erreichbar"}
            page = browser._page
            if _host(page.url) != host:                   # weitergeleitet auf einen anderen Shop: nichts füllen
                return {"ok": False, "error": f"Shop leitete auf {_host(page.url)} um — abgebrochen"}
            problem = fill_and_submit(page, card, host, extra, progress)
            if problem and progress.get("filled"):        # Daten standen schon in der Seite: zählt weiter
                return {"ok": False, "pending": True,
                        "error": f"{problem} nach dem Füllen — ob etwas abgeschickt wurde, zeigt deine Bank-App"}
            if problem:
                return {"ok": False, "error": f"{problem} — bitte selbst bezahlen: {url}"}
            deadline = time.monotonic() + wait_s
            while time.monotonic() < deadline and _host(page.url) == host and page.url == url:
                time.sleep(1)
            return {"ok": False, "pending": True,
                    "error": "abgeschickt — bitte in deiner Bank-App bestätigen; ob es durchging, zeigen Shop und Bank-App"}
        except Exception as exc:  # noqa: BLE001 — Regel 4
            logger.warning("Kartenzahlung abgebrochen: %s", type(exc).__name__)
            if progress.get("filled"):
                # Sicherheitsprüfung 2026-11-10: nach dem Füllen kann schon etwas abgeschickt sein — zählt weiter als
                # ausgegeben („sending“), nie als „nichts passiert“
                return {"ok": False, "pending": True,
                        "error": "Kartenzahlung unterbrochen — ob etwas abgeschickt wurde, zeigt deine Bank-App"}
            return {"ok": False, "error": "Kartenzahlung abgebrochen"}
        finally:
            try:
                browser.close()
            finally:
                proxy = getattr(browser, "_proxy", None)
                if proxy is not None:
                    proxy.close()
    return run


def eur(value) -> Decimal | None:
    try:
        amount = Decimal(str(value).replace(",", "."))
    except InvalidOperation:
        return None
    return amount if amount > 0 else None

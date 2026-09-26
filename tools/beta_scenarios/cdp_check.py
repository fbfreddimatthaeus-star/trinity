"""Oberflächen-Check im ECHTEN Electron über das Chrome-DevTools-Protokoll (CDP).

    python tools/beta_scenarios/cdp_check.py [--port 9333] [--chat "Hallo Trinity"] [--shots C:/tmp/shots]

Voraussetzung: Electron läuft mit --remote-debugging-port (sandbox.py electron). Prüft:
verbunden, jedes Panel der linken Leiste öffnet mit Inhalt und ohne "null"-/"undefined"-
Textknoten, optional eine Chat-Antwort mit 👍/👎, und keine Konsolen- oder Seitenfehler.
Braucht Playwright (im venv vorhanden). Exit-Code 1 bei Fehlern.

Lehren aus den Live-Checks: Panels blenden ein (erst nach ~2 s fotografieren), direkt nach
einem Chat-Turn beantwortet das Backend Panel-Anfragen verspätet; die Build-Leiste ist ein
Tab (zurück über #mode-core-btn), kein Umschalter.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

def wait_until(page, expression: str, timeout: float) -> bool:
    """Pollt per evaluate (CDP) — page.wait_for_function mit Text-Ausdruck braucht eval,
    und das verbietet Trinitys Content-Security-Policy (zu Recht)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if page.evaluate(expression):
            return True
        time.sleep(0.25)
    return False


NULL_TEXT_JS = """(root) => {
  const walker = document.createTreeWalker(root || document.body, NodeFilter.SHOW_TEXT);
  let n, hits = []; while ((n = walker.nextNode())) { const t = n.textContent.trim(); if (t === 'null' || t === 'undefined') hits.push(t); }
  return hits.length; }"""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=9333)
    parser.add_argument("--chat")
    parser.add_argument("--shots", type=Path)
    args = parser.parse_args()
    sys.stdout.reconfigure(errors="replace")
    from playwright.sync_api import sync_playwright

    results: list[tuple[str, bool, str]] = []

    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))
        print("OK  " if ok else "FAIL", name, f"— {detail}" if detail else "", flush=True)

    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp(f"http://127.0.0.1:{args.port}")
        page = next(p for c in browser.contexts for p in c.pages if p.url.endswith("index.html"))
        errors: list[str] = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.bring_to_front()
        check("mit dem Backend verbunden", wait_until(page, "document.body.textContent.includes('VERBUNDEN')", 20))
        if args.shots:
            args.shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.shots / "0_start.png"))
        panels = page.evaluate("[...document.querySelectorAll('.rail-btn[data-panel]')].map(b => b.dataset.panel)")
        for name in panels:
            page.click(f'.rail-btn[data-panel="{name}"]')
            page.wait_for_timeout(2000)
            text = page.evaluate("document.getElementById('side-panel')?.textContent || ''")
            nulls = page.evaluate(NULL_TEXT_JS, page.query_selector("#side-panel"))
            check(f"Panel {name}", len(text.strip()) > 40 and nulls == 0, f"{len(text)} Zeichen, {nulls} null/undefined")
            if args.shots:
                page.screenshot(path=str(args.shots / f"panel_{name}.png"))
            page.click(f'.rail-btn[data-panel="{name}"]')
            page.wait_for_timeout(500)
        if args.chat:
            before = page.evaluate("document.querySelectorAll('.msg-feedback').length")
            page.fill("#text-input", args.chat)
            page.press("#text-input", "Enter")
            started = time.monotonic()
            answered = wait_until(page, f"document.querySelectorAll('.msg-feedback').length > {int(before)}", 180)
            check("Chat-Antwort mit 👍/👎", answered, f"nach {time.monotonic() - started:.0f} s")
        check("keine Konsolen-/Seitenfehler", not errors, " | ".join(errors[:5]))
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} bestanden")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

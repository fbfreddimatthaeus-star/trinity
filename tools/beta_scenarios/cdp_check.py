"""Oberflächen-Check im ECHTEN Electron über das Chrome-DevTools-Protokoll (CDP).

    python tools/beta_scenarios/cdp_check.py [--port 9333] [--chat "Hallo Trinity"] [--shots C:/tmp/shots]
                                             [--attach C:/tmp/notizen.md] [--skip-panels]

Voraussetzung: Electron läuft mit --remote-debugging-port (sandbox.py electron). Prüft:
verbunden, jedes Panel der linken Leiste öffnet mit Inhalt und ohne "null"-/"undefined"-
Textknoten, optional eine Chat-Antwort mit 👍/👎, und keine Konsolen- oder Seitenfehler.
`--attach` (2026-10-27, Dateien im Chat): Datei über den 📎-Knopf, per Drag & Drop und per Strg+V anhängen,
Chip prüfen, mit Frage senden, Antwort abwarten, „im Gespräch“-Chip mit ✕ entfernen; das Fenster darf beim
Ablegen nicht wegnavigieren.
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


DROP_JS = """([name, text, kind]) => {
  const dt = new DataTransfer();
  dt.items.add(new File([text], name, {type: 'text/plain'}));
  if (kind === 'paste') {
    const input = document.getElementById('text-input');
    input.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
    return true;
  }
  const over = new DragEvent('dragover', {dataTransfer: dt, bubbles: true, cancelable: true});
  document.body.dispatchEvent(over);
  const drop = new DragEvent('drop', {dataTransfer: dt, bubbles: true, cancelable: true});
  document.body.dispatchEvent(drop);
  return over.defaultPrevented && drop.defaultPrevented;
}"""
CHIPS_JS = "[...document.querySelectorAll('#attach-bar .attach-chip')].map(c => c.textContent)"


def check_attach(page, path: Path, check, shots: Path | None) -> None:
    """Dateien im Chat im echten HUD: Knopf, Drag & Drop, Strg+V, Senden, aktive Datei, ✕."""
    url = page.url
    for kind in ("drop", "paste"):
        prevented = page.evaluate(DROP_JS, [f"{kind}.txt", "Probe", kind])
        chips = page.evaluate(CHIPS_JS)
        check(f"Datei per {'Drag & Drop' if kind == 'drop' else 'Strg+V'} angehängt",
              any(f"{kind}.txt" in c for c in chips) and (prevented or kind == "paste"), " | ".join(chips))
        page.click("#attach-bar .attach-chip button")              # wieder entfernen, nicht senden
        page.wait_for_timeout(300)
    check("Fenster bleibt beim Ablegen auf dem HUD", page.url == url, page.url)
    page.set_input_files("#attach-input", str(path))
    check("Datei über den 📎-Knopf angehängt", wait_until(page, f"({CHIPS_JS}).some(t => t.includes({path.name!r}))", 5),
          " | ".join(page.evaluate(CHIPS_JS)))
    if shots:
        page.screenshot(path=str(shots / "attach_1_chip.png"))
    before = page.evaluate("document.querySelectorAll('.msg.trinity').length")
    page.fill("#text-input", "Was steht da drin?")
    page.press("#text-input", "Enter")
    started = time.monotonic()
    shown = wait_until(page, f"[...document.querySelectorAll('.msg.user')].some(m => m.textContent.includes('📎 {path.name}'))", 20)
    check("Nutzerblase zeigt die Datei (nur den Namen)", shown)
    answered = wait_until(page, f"document.querySelectorAll('.msg.trinity').length > {int(before)} && "
                                "document.querySelectorAll('.msg-feedback').length > 0", 240)
    check("Antwort zur Datei", answered, f"nach {time.monotonic() - started:.0f} s")
    active = wait_until(page, "!!document.querySelector('#attach-bar .attach-chip.active')", 10)
    check("aktive Datei als „im Gespräch“-Chip", active, " | ".join(page.evaluate(CHIPS_JS)))
    if shots:
        page.screenshot(path=str(shots / "attach_2_antwort.png"))
    if active:
        page.click("#attach-bar .attach-chip.active button")
        check("✕ nimmt die Datei aus dem Gespräch", wait_until(page, "document.getElementById('attach-bar').hidden", 10))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--port", type=int, default=9333)
    parser.add_argument("--chat")
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--attach", type=Path, help="Datei, die im HUD angehängt und gesendet wird")
    parser.add_argument("--skip-panels", action="store_true")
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
        panels = [] if args.skip_panels else page.evaluate(
            "[...document.querySelectorAll('.rail-btn[data-panel]:not([hidden])')].map(b => b.dataset.panel)")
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
        if args.attach:
            check_attach(page, args.attach, check, args.shots)
        check("keine Konsolen-/Seitenfehler", not errors, " | ".join(errors[:5]))
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} bestanden")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

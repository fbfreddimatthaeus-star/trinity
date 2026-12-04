# Trinity v1.0 — Externe Blocker & Ausblick

Diese Checkliste fasst alle Punkte aus der Gesamt-Checkliste zusammen, die **externe Infrastruktur, Drittanbieter-Credentials, rechtliche/externe Prüfungen oder separate Produktphasen** erfordern und daher getrennt vom v1.0-Core-Code-Durchlauf geführt werden.

## 1. Externe Infrastruktur & Release-Betrieb (für v1.0 nötig)
- **Code-Signing (`Trinity-Setup.exe`):** Beschaffung eines Code-Signing-Zertifikats und Einbindung in `tools/make_setup.py` / Inno Setup, um Windows-SmartScreen-Warnungen zu beseitigen.
- **Update- & Installer-Hosting:** Betrieb eines eigenen HTTPS-Endpunkts für signierte `latest.json`, `latest-beta.json`, `previous.json` sowie die Setup-Artefakte inkl. Rollback-Test.
- **Installer-Größe / Split-Dateien:** Entscheidung und Hosting für schlanken Web-Installer oder eigenes CDN statt 3 Split-Dateien (`.exe`, `-1.bin`, `-2.bin`) auf GitHub Releases.
- **Fremd-PC-Abnahme:** Vollständiger Durchlauf von `BETA_TESTPLAN.md` auf einem sauberen Windows-Rechner ohne Entwickler-Umgebung (inkl. Setup-Installer, Onboarding, Updates und Diagnose-Paket).
- **Repository-Metadaten:** GitHub-Beschreibung, Website-Feld und Topics im Remote-Repository pflegen.

## 2. Rechtliche & Fachliche Abnahmen
- **Datenschutz & Junior-Modus:** Juristische Prüfung von `DATENSCHUTZ.md` sowie Abnahme des Junior-Modus (derzeit Alters-Selbstauskunft + PIN).
- **Wallet-Funktionen:** Praxis- und Sicherheitsprüfung von Grenzen, Freigaben und Zahlungsabläufen (x402/Base USDC, virtuelle Karte) vor breitem Rollout.
- **Lizenzsaubere Zusatzpakete:** Auswahl kommerziell frei nutzbarer Alternativen für lokale Bild-Generierung und hochwertige Stimmen; Klärung XTTS (GPU) vs. Piper/Kokoro.

## 3. Einrichtung & Hardware-Benchmarks
- **E-Mail (Gmail) & Tagesbriefing:** Produktive Einrichtung der Gmail-Credentials / OAuth auf dem Zielsystem.
- **Deep Local & SSD-Streaming:** Reales Benchmarking von SSD-Offloading an einem übergroßen Modell auf Zielhardware.
- **Lokale OCR & Dateiformate:** Lokale Texterkennung für gescannte PDFs sowie `.zip`, `.doc`, `.xls` und Video-Analyse lokal ergänzen.
- **Plattform- & Python-Support:** Test von Python 3.14 (`install.bat`-Fallback) und Langzeitentscheidung zu macOS/Linux.

## 4. Erweiterungen & Separater Ausblick
- **Marketplace-Produktivbetrieb:** Öffentlicher Katalog-Upload, geschlossene Beta und externes Security-Review (`docs/marketplace/`).
- **External AI Runtime:** Produktverortung, ToS-Prüfung je Anbieter (Claude Code, Antigravity) und Multi-Subscription-Orchestrierung.
- **Mobiles Dashboard (extern):** Fernzugriff/Passkey-Komfort außerhalb von `localhost` über sicheres Tunnel-/Pairing-Konzept.
- **Trinity Workspace (Phase 0):** Start der separaten Organisationsplattform in Antigravity (Repo-Analyse, Core vs. Module, ADRs, Designsystem *Titanium Copper*, 4 Referenzansichten).
- **Automaton:** Spätere Evaluation zur Übernahme geeigneter Agenten- und Automatisierungskonzepte.

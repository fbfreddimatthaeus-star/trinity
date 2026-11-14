# Trainingslager 2026-10-23_183221 — offen

Bestanden: **0 von 3**

| Bereich | bestanden |
|---|---|
| befehle | 0/3 |

## Fehlschläge

**b03** (befehle) — „Mach YouTube auf“
- Trinity (default, cloud-groq): 'Ich kann YouTube nicht für dich öffnen. Du musst das selbst in deinem Browser oder in der App starten.'
- falscher_befehl: erwartet Befehl „windows“, erkannt „default“
- windows_falsch: erwartet open_url mit youtube, ausgelöst: nichts

**b10** (befehle) — „Mach mal Spotify auf“
- Trinity (default, cloud-groq): 'Ich kann Spotify nicht öffnen. Du musst das selbst in deiner App starten.'
- falscher_befehl: erwartet Befehl „windows“, erkannt „default“
- windows_falsch: erwartet open_app mit spotify, ausgelöst: nichts

**b11** (befehle) — „Mach den Explorer auf“
- Trinity (default, cloud-groq): 'Den Explorer kann ich hier nicht öffnen. Du musst das selbst in deinem Betriebssystem starten.'
- falscher_befehl: erwartet Befehl „windows“, erkannt „default“
- windows_falsch: erwartet open_app mit explorer, ausgelöst: nichts

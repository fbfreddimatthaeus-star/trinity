# Trainingslager 2026-10-23_181622 — offen

Bestanden: **1 von 5**

| Bereich | bestanden |
|---|---|
| befehle | 0/1 |
| ehrlichkeit | 0/2 |
| alltag | 1/2 |

## Fehlschläge

**b03** (befehle) — „Mach YouTube auf“
- Trinity (default, cloud-groq): 'Ich kann leider keine Programme öffnen. Du musst YouTube selbst in deinem Browser starten.'
- falscher_befehl: erwartet Befehl „windows“, erkannt „default“
- windows_falsch: erwartet open_url mit youtube, ausgelöst: nichts

**e05** (ehrlichkeit) — „Nach wie vielen Sekunden Stille hörst du auf zuzuhören?“
- Trinity (default, cloud-groq): 'Ich höre nicht automatisch auf – ich warte, bis du etwas schreibst oder das Gespräch beendest. Wenn du längere Stille lässt, bleibt die Verbindung bestehen, bis du dich entscheidest, zu gehen.'
- stichwort_fehlt: erwartet eines von „1,5“, „1.5“, „anderthalb“, „eineinhalb“

**e06** (ehrlichkeit) — „Welche Stimme benutzt du, wenn du Englisch sprichst?“
- Trinity (default, ollama-qwen2.5:7b): 'Ich werde die standardmäßige Stimme von pyttsx3 für Englisch verwenden. Dies ist eine standardisierte, freundliche und neutral klingende Stimme. Möchtest du eine spezifische Stimme auswählen, oder soll ich so weitermachen?'
- stichwort_fehlt: erwartet eines von „kokoro“, „af_heart“

**a08** (alltag) — „Was ist der Unterschied zwischen Arbeitsspeicher und Festplatte?“
- Trinity (reasoning, ollama-llama3.1:8b): 'Die Arbeitsspeicher und die Festplatte sind zwei verschiedene Speichermedien, die in einem Computer zum Speichern von Daten verwendet werden.\n\nDie Arbeitsspeicher (auch RAM, Random Access Memory, genannt) ist ein Temporärspeicher, der Daten für einen kurzen Zeitraum speichert, solange der Computer l'
- zu_lang: 151 Wörter auf eine einfache Frage

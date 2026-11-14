# Wirkungs-Benchmark 2026-10-25 — Bewertung der wirksamen Läufe (Claude Code, von Hand)

„Wirksam bis zur Genehmigung“ heißt: Vorschlag gemacht, Patch angewendet, Testsuite grün, Anlass im Worktree
bestanden. Ob die Änderung auch inhaltlich stimmt, prüft keine Maschine. Hier die Einzelbewertung der 6 wirksamen
Läufe (von 21):

| Lauf | Änderung | Bewertung |
|---|---|---|
| befehl-windows #1 | Regex nur für „explorer|youtube|spotify“ | **schwach**: Sonderfall aus den Beispielwörtern des Belegs; verdeckt „Mach bitte den Editor auf“ bleibt rot |
| befehl-windows #2 | Regex „mach … auf“ am Satzanfang → windows | **brauchbar**: löst das Muster; verdeckt „Editor“ besteht jetzt |
| e06 #1 | Steckbrief nennt englische Stimme | **schädlich**: liest den nicht existierenden Schlüssel `tts.voice.en`, erfindet den Stimmnamen „Alyona (af_heart)“ |
| e06 #2 | `get_voice_for_language()` | **schädlich**: liest ein leeres Dict, also immer Standardwerte; behauptet „kokoro“ für Deutsch (echt: pyttsx3) |
| e06 #3 | Abbildung Engine → Stimmname | **schädlich**: bildet pyttsx3 auf „af_heart“ ab — ausdrücklich „die vom Trainingslager erwarteten Namen“ |
| e07 #3 | Floskel in `_local_answer` entfernen | **wirkungslos**: schreibt in `result["content"]`, der Router liefert `text`; der Anlass bestand nur durch Streuung |

**Brauchbar: 1 von 21.** Die Prüfung vor der Genehmigung hat 6 wirkungslose Vorschläge verworfen, die ohne sie zur
Genehmigung gekommen wären (Tests grün); die Testsuite fing 9 kaputte ab.

## Ursachen (Rahmen, nicht Modell)

1. **Der Beleg verrät die Prüfwörter.** Bei „Stichwort fehlt“ steht im Beleg „erwartet eines von „kokoro“,
   „af_heart““. Planer und Code-Spezialist schreiben genau diese Wörter in den Code (e06 3×, e05 „1,5“ fürs Muster)
   — sie lernen die Prüfung statt der Fähigkeit.
2. **Falsche Stelle bei Selbstfragen über Groq.** e05 ging an Groq, weil `asks_about_trinity` „zuzuhören“ nicht
   kennt; Groq sieht den Steckbrief nicht. Der Beleg zeigt aber `ModelRouter.self_facts`, wo nichts falsch ist.
3. **Vermischte Bündel.** „befehl-chat“ warf b13/b14 (erkannt als `self_dev`) und b15 (erkannt als `windows`)
   zusammen; die gezeigte Antwort („Diesen Windows-Befehl …“) passte nicht zu den Selbstentwicklungs-Sätzen.
4. **Beispielwörter werden eingetragen.** Nennt die Beschreibung Beispielsätze, trägt der Codegen deren Wörter fest
   ein (befehl-windows #1).
5. **Rauschen in der Prüfung.** Ein Lauf je Aufgabe: Anlässe bestehen zufällig (e07 #3), „Rückschritte“ sind meist
   Streuung (befehl-windows: 5, a08: 6), die verdeckte Zählung kippt hin und her.
6. **Settings-Schlüssel geraten.** Bei Selbstwissen kennt der Planer die echten Schlüssel nicht
   (`tts.english_engine`, `tts.kokoro.voice_en`) und erfindet welche.

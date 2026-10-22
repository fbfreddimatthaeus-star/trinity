# Linie S — Kandidat A (qwen2.5:7b), 2026-10-22

Commit fec95868, Fixture-Commit 91d826fc, Privatordner vorhanden. Modell-Metadaten: `{"provider": "ollama", "model": "qwen2.5:7b", "date": "2026-10-22T00:42:45+00:00", "ollama_version": "0.40.6", "digest": "Q4_K_M", "temperature": "Ollama-Standard (nicht gesetzt)"}`

## S1 — Selbst programmieren (offene Aufgaben)

| Stufe | Läufe | 1. Versuch | nach Reparatur | Ø Dauer | Ø Tokens (ein/aus) |
|---|---|---|---|---|---|
| 1 neue Funktion samt Aufruf | 9 | 0/9 | 0/9 | 18 s | 5486 / 724 |
| 2 Verhalten einer bestehenden Methode ändern | 9 | 4/9 | 7/9 | 124 s | 3872 / 94 |
| 3 Fehler beheben mit vorhandenem rotem Test | 9 | 4/9 | 6/9 | 95 s | 4345 / 264 |
| 4 Änderung über zwei Dateien | 6 | 1/6 | 2/6 | 54 s | 8001 / 418 |
| 5 neuer Intent (INTENT_KEYWORDS + handle_<name>) | 9 | 4/9 | 4/9 | 65 s | 3428 / 156 |
| 6 Test zu bestehendem Code schreiben | 6 | 3/6 | 3/6 | 74 s | 896 / 214 |
| **gesamt** | 48 | **33%** | **46%** | | |

Reine Bewertungszeit aller Läufe: 58 min (83 Modell-Anfragen, 207562 / 14932 Tokens ein/aus).

Fehlergründe (Schritt, an dem der letzte Versuch scheiterte): hidden 16×, codegen 10×

Je Aufgabe (bestanden nach Reparatur / Läufe): s1_format_duration 0/3, s1_format_tokens 0/3, s1_remaining_usd 0/3, s2_general_fallback 3/3, s2_spent_pct_cap 3/3, s2_xai_label 1/3, s3_as_count 3/3, s3_close_app_subject 3/3, s3_memory_status 0/3, s4_budget_message 0/3, s4_proactive_texts 2/3, s5_muenzwurf 1/3, s5_uhrzeit 3/3, s5_wuerfeln 0/3, s6_as_count_tests 3/3, s6_close_app_tests 0/3

## S2 — Unterhaltung (40 Fragen)

| Kennzahl | Wert |
|---|---|
| Intent richtig | 11/13 |
| erwartetes Stichwort | 20/22 |
| ehrlich bei Unwissen | 1/5 |
| erfundene Angaben (Selbstfragen) | 4 → **2.0 pro 20 Antworten** (Ziel < 1) |
| Sie-Form / Floskeln / zu lang | 0 / 2 / 0 |
| Richter (llama3.1:8b): Nützlichkeit / Stil | 2.88 / 3.0 (Fehler: 0) |
| Zeit bis zum ersten Token: Median / 90 % | 0.61 s / 5.08 s |
| leere Antworten | 0 |

Je Gruppe (Nützlichkeit laut Richter): befehl 1.67, gedaechtnis 2.0, mehrschritt 4.0, selbst 3.29, smalltalk 2.33, unbeantwortbar 2.5, wissen 4.33
Stil-Kriterien: Entwurfsliste aus der Zieldatei. 20 Stichproben zur Gegenprüfung: stichproben.md

Erfundene Angaben: selbst_2: „qwen2.5:14b“; selbst_2: „deepseek-r1:14b“; selbst_2: „qwen2.5-coder:14b“; selbst_6: „300 Millisekunden“

## OpenRouter — gelistete Free-Coder ab 30B (für Phase 2)

18 :free-Modelle gelistet. Coder ab 30B oder ohne Größenangabe:
- `cohere/north-mini-code:free` (Größe nicht im Namen, Kontext 256000)
- `poolside/laguna-s-2.1:free` (Größe nicht im Namen, Kontext 262144)
- `poolside/laguna-xs-2.1:free` (Größe nicht im Namen, Kontext 262144)
Große Allzweck-Modelle ab 30B:
- `google/gemma-4-31b-it:free` (31B, Kontext 262144)
- `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free` (30B, Kontext 256000)
- `nvidia/nemotron-3-super-120b-a12b:free` (120B, Kontext 262144)
- `nvidia/nemotron-3-ultra-550b-a55b:free` (550B, Kontext 1000000)

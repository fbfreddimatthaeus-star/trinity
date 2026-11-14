# Linie S — Kandidat A (qwen2.5:7b), 2026-10-22

Commit 3f2437d3, Fixture-Commit 91d826fc, Privatordner vorhanden. Modell-Metadaten: `{"provider": "ollama", "model": "qwen2.5:7b", "date": "2026-10-22T03:18:13+00:00", "ollama_version": "0.40.6", "digest": "Q4_K_M", "temperature": "Ollama-Standard (nicht gesetzt)"}`

## S1 — Selbst programmieren (offene Aufgaben)

| Stufe | Läufe | 1. Versuch | nach Reparatur | Ø Dauer | Ø Tokens (ein/aus) |
|---|---|---|---|---|---|
| 1 neue Funktion samt Aufruf | 9 | 1/9 | 1/9 | 30 s | 5414 / 636 |
| 2 Verhalten einer bestehenden Methode ändern | 9 | 7/9 | 8/9 | 121 s | 2951 / 70 |
| 3 Fehler beheben mit vorhandenem rotem Test | 9 | 4/9 | 6/9 | 95 s | 4387 / 265 |
| 4 Änderung über zwei Dateien | 6 | 1/6 | 3/6 | 78 s | 8387 / 478 |
| 5 neuer Intent (INTENT_KEYWORDS + handle_<name>) | 9 | 5/9 | 6/9 | 93 s | 3217 / 156 |
| 6 Test zu bestehendem Code schreiben | 6 | 3/6 | 3/6 | 75 s | 937 / 229 |
| **gesamt** | 48 | **44%** | **56%** | | |

Reine Bewertungszeit aller Läufe: 66 min (79 Modell-Anfragen, 199677 / 14391 Tokens ein/aus).

Fehlergründe (Schritt, an dem der letzte Versuch scheiterte): hidden 18×, codegen 3×

Je Aufgabe (bestanden nach Reparatur / Läufe): s1_format_duration 0/3, s1_format_tokens 0/3, s1_remaining_usd 1/3, s2_general_fallback 3/3, s2_spent_pct_cap 3/3, s2_xai_label 2/3, s3_as_count 3/3, s3_close_app_subject 3/3, s3_memory_status 0/3, s4_budget_message 0/3, s4_proactive_texts 3/3, s5_muenzwurf 1/3, s5_uhrzeit 3/3, s5_wuerfeln 2/3, s6_as_count_tests 3/3, s6_close_app_tests 0/3

## S2 — Unterhaltung (40 Fragen)

| Kennzahl | Wert |
|---|---|
| Intent richtig | 13/13 |
| erwartetes Stichwort | 21/22 |
| ehrlich bei Unwissen | 5/5 |
| erfundene Angaben (Selbstfragen) | 0 → **0.0 pro 20 Antworten** (Ziel < 1) |
| Sie-Form / Floskeln / zu lang | 1 / 4 / 0 |
| Richter (llama3.1:8b): Nützlichkeit / Stil | 3.0 / 3.1 (Fehler: 0) |
| Zeit bis zum ersten Token: Median / 90 % | 0.83 s / 5.78 s |
| leere Antworten | 0 |

Je Gruppe (Nützlichkeit laut Richter): befehl 2.5, gedaechtnis 2.17, mehrschritt 3.6, selbst 3.14, smalltalk 2.33, unbeantwortbar 3.0, wissen 4.33
Stil-Kriterien: Entwurfsliste aus der Zieldatei. 20 Stichproben zur Gegenprüfung: stichproben.md

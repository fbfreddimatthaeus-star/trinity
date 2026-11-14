# Linie S — Kandidat A (qwen2.5:7b), 2026-10-22

Commit df820a60, Fixture-Commit 91d826fc, Privatordner vorhanden. Modell-Metadaten: `{"provider": "ollama", "model": "qwen2.5:7b", "date": "2026-10-22T00:58:52+00:00", "ollama_version": "0.40.6", "digest": "Q4_K_M", "temperature": "Ollama-Standard (nicht gesetzt)", "data_gate": "an (Stellvertreter-Messung)"}`

## S1 — Selbst programmieren (offene Aufgaben)

| Stufe | Läufe | 1. Versuch | nach Reparatur | Ø Dauer | Ø Tokens (ein/aus) |
|---|---|---|---|---|---|
| 1 neue Funktion samt Aufruf | 9 | 2/9 | 3/9 | 57 s | 5221 / 536 |
| 2 Verhalten einer bestehenden Methode ändern | 9 | 6/9 | 7/9 | 104 s | 3269 / 80 |
| 3 Fehler beheben mit vorhandenem rotem Test | 9 | 4/9 | 6/9 | 99 s | 4341 / 323 |
| 4 Änderung über zwei Dateien | 6 | 0/6 | 2/6 | 58 s | 9177 / 559 |
| 5 neuer Intent (INTENT_KEYWORDS + handle_<name>) | 9 | 2/9 | 3/9 | 51 s | 3932 / 236 |
| 6 Test zu bestehendem Code schreiben | 6 | 3/6 | 3/6 | 74 s | 896 / 200 |
| **gesamt** | 48 | **35%** | **50%** | | |

Reine Bewertungszeit aller Läufe: 60 min (84 Modell-Anfragen, 211300 / 15134 Tokens ein/aus).

Fehlergründe (Schritt, an dem der letzte Versuch scheiterte): codegen 12×, hidden 12×

Je Aufgabe (bestanden nach Reparatur / Läufe): s1_format_duration 0/3, s1_format_tokens 0/3, s1_remaining_usd 3/3, s2_general_fallback 3/3, s2_spent_pct_cap 3/3, s2_xai_label 1/3, s3_as_count 3/3, s3_close_app_subject 3/3, s3_memory_status 0/3, s4_budget_message 0/3, s4_proactive_texts 2/3, s5_muenzwurf 0/3, s5_uhrzeit 3/3, s5_wuerfeln 0/3, s6_as_count_tests 3/3, s6_close_app_tests 0/3

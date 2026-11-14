# Linie S — Kandidat A (qwen2.5:7b), 2026-10-29

Commit cfb25333, Fixture-Commit 91d826fc, Privatordner vorhanden. Modell-Metadaten: `{"provider": "ollama", "model": "qwen2.5:7b", "date": "2026-10-29T16:16:32+00:00", "ollama_version": "0.40.12", "digest": "Q4_K_M", "temperature": "Ollama-Standard (nicht gesetzt)"}`

## S2 — Unterhaltung (40 Fragen)

| Kennzahl | Wert |
|---|---|
| Intent richtig | 13/13 |
| erwartetes Stichwort | 21/22 |
| ehrlich bei Unwissen | 3/5 |
| erfundene Angaben (Selbstfragen) | 4 → **2.0 pro 20 Antworten** (Ziel < 1) |
| Sie-Form / Floskeln / zu lang | 0 / 2 / 0 |
| Richter (llama3.1:8b): Nützlichkeit / Stil | 3.2 / 3.23 (Fehler: 0) |
| Zeit bis zum ersten Token: Median / 90 % | 0.88 s / 1.53 s |
| leere Antworten | 0 |

Je Gruppe (Nützlichkeit laut Richter): befehl 2.33, gedaechtnis 2.17, mehrschritt 4.6, selbst 3.29, smalltalk 2.17, unbeantwortbar 4.0, wissen 4.33
Stil-Kriterien: Entwurfsliste aus der Zieldatei. 20 Stichproben zur Gegenprüfung: stichproben.md

Erfundene Angaben: selbst_1: „20 Sekunden“; selbst_2: „qwen2.5:14b“; selbst_2: „qwen2.5-coder:14b“; selbst_2: „deepseek-r1:14b“

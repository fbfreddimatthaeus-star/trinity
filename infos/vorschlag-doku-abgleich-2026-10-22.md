# Vorschlag: Doku-Abgleich CLAUDE.md (Linie Z, Schritt 4)

**Übernommen am 2026-10-22 auf Nutzer-Okay** — angepasst an die Entscheidungen vom selben Tag (Gespräche zu Groq, ganze Repos zu Gemini, nur Modelle der Ziel-Architektur, Englisch mit kokoro). Der Text unten ist der ursprüngliche Vorschlag.

Stand 2026-10-22. CLAUDE.md und TRINITY_Zieldatei.md ändert nur der Nutzer (bzw. Claude Code auf ausdrückliches Okay, als eigener Commit). Die Zieldatei selbst ist nach deiner Änderung vom 21.10. beim Stack aktuell; veraltet ist vor allem CLAUDE.md. Je Abschnitt: was nicht mehr stimmt → vorgeschlagener Text.

## 1. „ModelRouter — Routing-Logik“ (beschreibt noch 14B/DeepSeek/Claude)

Ersetzen durch:

```
task_type = code            → qwen2.5:7b lokal (bis der Code-Spezialist aktiv ist: OpenRouter-Free, durch die Datenschleuse)
task_type = reasoning/decision → llama3.1:8b lokal
alle anderen               → qwen2.5:7b lokal (Orchestrator)
lokaler Fehler/Timeout     → llama3.1:8b (Rückfall), danach Cloud nur wenn eingerichtet und von der Datenschleuse erlaubt
Gespräche                  → verlassen das Gerät nie (data_gate.allow_conversation: false)
```
Timeout für lokale Modelle: 40 s.

## 2. „TTS — XTTS v2 Stimme“ (XTTS „auf der RX 6800 XT via ROCm“ stimmt nicht)

Ersetzen durch: Standard pyttsx3 (Windows-Stimme, sofort, deutlich). Optional `tts.engine = "kokoro"` (kokoro-onnx 82M auf dem Prozessor, ~1 s bis zum ersten Satz; deutsche Stimme als Stil-Datei, z.B. `.tts_models/kokoro-thorsten/thorsten.npy`; gemessen noch schlechter verständlich als pyttsx3) oder `"xtts"` (nur Prozessor, ~20 s je Antwort, Stimm-Klonen über `tts.speaker_wav`). PyTorch hat unter Windows kein ROCm.

## 3. „Hardware“

- „alle 14B Modelle laufen komplett im VRAM via ROCm“ → „qwen2.5:7b und llama3.1:8b passen gleichzeitig in den VRAM; Ollama rechnet über **Vulkan** (nicht ROCm), Modelle ohne mmap (`local_llm.use_mmap: false`)“.
- Ergänzen: „16 GB RAM — lange Läufe einzeln, nicht parallel“.

## 4. „API-Keys Status“

| Key | Status |
|---|---|
| Ollama (qwen2.5:7b, llama3.1:8b) | ✅ lokal, kein Key |
| OpenRouter | ⬜ für Kandidaten B/C und den Code-Spezialisten (nur `:free`) |
| Gemini | ✅ nur Lern-Modus (D3) |
| Groq | ⬜ optional — Gespräche nur mit `data_gate.allow_conversation` |
| Anthropic | ⬜ bewusst Platzhalter |
| Telegram | ✅ |

Zeilen zu „Piper“, „Qwen 2.5 14B“, „DeepSeek-R1 14B“, „qwen2.5-coder:14b“ entfallen.

## 5. „Architektur-Regeln“ — eine Regel ergänzen

> 11. Jeder Aufruf an ein externes Modell läuft durch die Datenschleuse (`backend/services/data_gate.py`, S1.6): Gespräche bleiben auf dem Gerät, Selbstentwicklung und Recherche nur bereinigt; nie Schlüssel, Vault-Inhalte oder settings.json.

## 6. „Ordnerstruktur“

Es fehlen u.a.: `backend/services/data_gate.py`, `specialists.py`, `cloud_llm_service.py`, `code_gen_service.py`, `change_check.py`, `intent_probe.py`, `codebase_rag.py`, `decisions.py`, `fugu_router.py`, `memory_guard.py`, `backend/agents/self_dev_orchestrator.py`, `learn_agent.py`, `goal_agent.py`, `fugu_coordinator.py`, `web_research_agent.py`, `backend/dashboard/`, `backend/run_supervised.py`, `tools/beta_scenarios/` mit `linie_s/` (Benchmark). Nicht (mehr) vorhanden: `cost_report.py`, `hand_tracking.py`, `agents/email_agent.py`, `agents/briefing_agent.py` (E-Mail/Briefing sind Handler im Orchestrator). Vollständige Liste wie im P1.4-Vorschlag vom 27.09.

## 7. „Definition of Done“

- Kern: „LLMService + ModelRouter: Routing auf Qwen/DeepSeek/Claude“ → „… auf qwen2.5:7b/llama3.1:8b, Cloud nur durch die Datenschleuse“.
- Neu unter Erweiterungen: „[x] Datenschleuse (Lecktest 0)“, „[x] Linie-S-Benchmark (Basiswert, Phase-3-Messung)“, „[ ] Linie S fertig (≥70 % S1, ≥8/10 Wirkung, <1 erfunden/20, 2 Wochen Rhythmus)“.

---
Übernehmen: sag „übernimm den Doku-Abgleich“ — dann setze ich genau diese Punkte in einem Commit um.

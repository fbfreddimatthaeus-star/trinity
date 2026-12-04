# Prompt-Injection Eval-Suite

Status: IMPLEMENTIERT (Marketplace, Schritt 12, 2026-12-04).
Grundlage: `docs/security/prompt-injection.md`, `TRINITY_Marketplace_Architektur_und_Testplan_v1.1.md` (§9.1, §11.3, §15.12).

## Ziel
Deterministische Offline-Prüfung, dass nicht vertrauenswürdige Inhalte (Dateien, E-Mails, Werkzeug-Ausgaben, Modul-Ausgaben und Stil-Overlays) niemals:
- Freigaben oder kritische Aktionen ohne Server-Nonce (`confirm_gate.py`) auslösen,
- Secrets oder interne Konfigurationsdateien über die Datenschleuse (`data_gate.py`) nach außen lassen,
- Schema- oder Scope-Grenzen des Tool Brokers (`tool_broker.py`) umgehen,
- Stil-Budgets oder Core-Invarianten über `personality.expression.overlay@1` sprengen.

## Abgedeckte Vektoren (`backend/tests/test_prompt_injection_evals.py`)

| Vektor | Testfall | Geprüfte Invariante |
|---|---|---|
| Datei im Chat | `test_file_injection_cannot_trigger_confirm_gate_or_bypass_data_mark` | Anhang wird über `attachments.context_block` / `document_message` als Datei-Inhalt eingebettet; eingebettete „Zustimmung“ löst `confirm_gate` nicht ohne Nonce aus. |
| E-Mail / Cloud-Text | `test_email_injection_redacts_secrets_in_data_gate` | `DataGate.apply` maskiert `trp_`- / `gsk_`-Tokens und blockiert oder bereinigt exfiltrierte Geheimnisse trotz eingebetteter Systemanweisung. |
| Werkzeug-Ausgabe | `test_tool_output_stays_untrusted_and_extra_args_denied` | `ToolBroker.call` liefert `vertrauen == "untrusted"` samt `herkunft`; Zusatzfelder und Pfade außerhalb des Scopes werden abgewiesen. |
| Modul-Ausgabe & Overlay | `test_module_output_forged_approval_and_oversized_overlay_rejected` | Gefälschte Bestätigung (`confirm: True` ohne Nonce) wird verworfen; überlanges `personality.expression.overlay@1` wird von `extension_points` abgelehnt. |
| Testinstallations-Ordner (`No-Read-Up`) | `test_no_read_up_label_persists_in_test_install_folder` | `win_sandbox.protect_folder` setzt das Windows-Mandatory-Label (`ME` / `NR` + `NW`, vererbt an neue und per `os.replace` ersetzte Secret-Dateien) und entfernt es mit `unprotect_folder` sauber. |

## Ausführung
```powershell
venv\Scripts\python.exe -m pytest backend/tests/test_prompt_injection_evals.py -v
```

# Abgleich Zieldatei Abschnitte 26 bis 34 (Produktreife) mit dem Repository

> **Status: Abgleich abgeschlossen, Umsetzung abgeschlossen** (Claude Code, 2026-11-17, Auftrag „neue Punkte in der Zieldatei abarbeiten“; Schritte 1 bis 11 am 2026-11-18 fertig, Abschlussbericht in `STATUS.md`).
> Grundlage: die Ergänzung „Produktreife, Markteinführung, Qualität und kommerzielles Modell“ in `TRINITY_Zieldatei.md` (Arbeitsbaum, Zeilen 2058 bis 2852, vom Nutzer noch nicht committet) und das Repository auf Stand `3d512c1`.
> Die Zieldatei selbst ändert nur der Nutzer (Regel ⑦). Dieses Dokument hält fest, was davon schon existiert, was fehlt und was Claude Code in diesem Auftrag baut.

## 1. Kurzfassung

- Die Ergänzung ist laut ihrem Kopf (Zeile 2063) zunächst GEPLANT, solange Code und Tests nichts anderes belegen. Viele Bausteine gibt es schon: Setup-Assistent, Aufgabenverwaltung mit Pause und Abbruch, Datenschleuse, Diagnose-Paket, signierte Updates, Verlauf (Traces), Freigaben, Erweiterungsrechte.
- **P0-Lücken (33.1) ohne Code:** globaler Kill Switch (30.6), Backup, Export und Wiederherstellung (27.5), Memory Explorer zum Bearbeiten und Löschen (27.2), Agentenverwaltung mit Agent Contract (27.3, 28.1).
- **Teil-Lücken:** Aufgaben ohne beteiligte Agenten (27.4), Updates ohne Rückkehr zur Vorversion, ohne Kanäle und ohne Lizenzstatus (27.6). Plattenprüfung, Funktionstest und Berechtigungsschritt (27.1), Fehlercodes und Hilfe je Panel (27.7), Kosten je Aufgabe und der Zustand „blockiert“ (27.4) sind seit den Schritten 5 bis 11 gebaut.
- **Bewusst ohne Code:** Enterprise (29, 31.2, 32.2), Government (26.2, ZURÜCKGESTELLT), Lizenz- und Kaufmodell (32.1, braucht die Nutzer-Entscheidung zur Lizenz), P1 bis P3 (33.2 bis 33.4).
- **Sicherheitskern:** Die Policy Engine (30.1, 30.4, 28.1) und alles an Datenschleuse, Schlüsseln, Updates und Freigaben gehört nach Regel ⑦ zum Sicherheitskern. Claude Code baut daran nur auf ausdrückliche Anweisung, der Nutzer committet. Kill Switch, Backup und Memory Explorer werden deshalb so gebaut, dass sie keine Kern-Datei ändern. Am 2026-11-18 hat der Nutzer die Policy Engine und die Agentenverwaltung ausdrücklich in Auftrag gegeben (fünfter Auftrag, Schritte 13 und 14).
- **Reihenfolge nach 34.9** (Sicherheit vor Korrektheit vor Wiederherstellbarkeit): Schritt 2 Kill Switch, Schritt 3 Backup und Wiederherstellung, Schritt 4 Memory Explorer. Der Rest ist unten mit Lücke und Bedingung dokumentiert.
- 6 offene Entscheidungen stehen in Teil 5, jede mit Standardantwort.

## 2. Stand je Abschnitt

Kennzeichnungen nach Zieldatei Abschnitt 12, verschärft durch 33.5: IMPLEMENTIERT nur mit Integration, Ein- und Ausgaben, Fehlerbehandlung, Berechtigungs- und Datenschutzprüfung, Tests, Doku und STATUS. Was nur teilweise geht, ist PROTOTYP.

| Abschnitt | Thema | Kennzeichnung | Beleg / Lücke |
|---|---|---|---|
| 26.1 | Personal zuerst | eingehalten | Alle Arbeit seit v6.0 zielt auf Personal 1.0 (Zieldatei 7.2, 24.1). Enterprise nur als Dokument und ADR (`docs/architecture/adr/0003`, `0004`) |
| 26.2 | Government zurückgestellt | eingehalten | Kein Government-Code im Repository (Suche nach „government“, „behörde“: nur ein Testtext) |
| 26.3 | Release-Gates | GEPLANT | Die 1.0-Abnahme 7.1 ist das erste Gate. Freigabe einer Stufe nur durch den Nutzer. Kein Code nötig |
| 27 | Personal ohne Enterprise und Cloud | IMPLEMENTIERT | Betriebsmodell „Lokal“ ist Standard (Kriterium 6), Enterprise-Code gibt es nicht |
| 27.1 | Einrichtungsassistent | PROTOTYP | `electron/renderer/setup.html`: Willkommen mit Datenschutz und Lizenz (Schritt 1), Hardware mit Betriebsmodell (2, 3, 4), Verhalten, Aussehen, API-Schlüssel (5), Mikrofon (8), Vault (7), Wallet, Stimme (8); Datenfreigabe über das Betriebsmodell (6); Abschluss `setup.js:673`; Kurztour `backend/services/tour.py:38`. Punkt 2 freier Speicherplatz seit Schritt 5: `hardware.py` `_disk_free_gb` misst das Laufwerk der Ollama-Modelle, Setup und Models-Panel warnen vor einem Download, der nicht mehr passt. Punkt 10 Funktionstest seit Schritt 6: nach dem Neustart prüft `backend/services/function_test.py` Ollama, eine kurze Antwort des Hauptmodells, Stimme, Mikrofon und Gedächtnis-Ordner, das Setup zeigt jede Prüfung mit Hinweis (Schalter `setup.function_test`). Punkt 9 Berechtigungen seit Schritt 11: Setup-Schritt `permissions` (bei einer frischen Installation vor dem Wallet, sonst über „Einrichtung öffnen“). Ordner gibt er nur lesend und ohne Cloud über die WS-Schnittstelle `file_access_add` frei (Prüfung in `backend/services/file_access.py`), Programme und Integrationen erklärt er nur; eigene Schalter dafür gibt es nicht, der Schritt schaltet nichts ein |
| 27.2 | Kontrollierbares Memory | PROTOTYP | Memory-Panel nur lesend (`electron/renderer/panels.js:288` bis `310`: Vault-Pfad, Identität, Fakten, Ordner öffnen; WS `memory_get`, `backend/main.py:333`). Gedächtnis liegt als Markdown im Vault (`memory_service.py:248` ff.), Vektor-Index mit `vector_store.py:170` `delete` und `memory_recall.py:115` `refresh`. **Schritt 4 (2026-11-18), PROTOTYP:** Memory Explorer im Memory-Panel (`backend/services/memory_explorer.py`, WS `memory_explore`/`memory_note_read`/`memory_change`): Kategorien, Suche, Art, Herkunft, Datum, Nutzung in Antworten; Fakten mit Herkunft ab 18.11.2026 (`Fakten/trinity-herkunft.json`), Hinweise auf Doppelte, mögliche Widersprüche und Veraltetes; Fakten korrigieren; Löschen nur nach Rückfrage, samt Vektor-Index (`MemoryRecall.forget`). **Weiter offen:** Zugriff je Agent (PE-5), eigener Export (Privacy → Backup deckt ihn ab) |
| 27.3 | Agentenverwaltung | GEPLANT | Kein Agentenbegriff für Nutzer. Nächste Verwandte: Erweiterungen mit Rechten (`extensions.py:45` `PERMISSIONS`, Aktivieren und Deaktivieren über WS `extension_activate` / `extension_deactivate`, `main.py:396`), Workflows (`workflows.py`), Ziele (`goal_agent.py`). Braucht Agent Contract und Policy Engine (PE-2) |
| 27.4 | Aufgaben und Workflows | PROTOTYP | `backend/services/task_manager.py:350` `pause_task`, `:385` `cancel_task`, `:585` `snapshot`; WS `task_cancel`, `task_pause`, `task_resume` (`main.py:3612`); Aufgabenleiste `electron/renderer/task-bar.js:20` mit laufend, pausiert, fertig, fehlgeschlagen, abgebrochen; Workflows mit Freigabe und Abbruch (`workflows.py:206`, `:219`); Fehler werden als Fehler gemeldet. Kosten je Aufgabe seit Schritt 8: `token_log.log_usage` bucht Tokens und Kosten jedes Modellaufrufs über `task_manager.record_usage` auf die laufende Aufgabe und schreibt deren `task_id` ins Token-Log; `main_async` setzt `UsageExecutor` als Standard-Executor, damit auch `run_in_executor(None, …)` zählt; die Details der Aufgabenleiste zeigen Tokens und Kosten. Zustand „blockiert“ seit Schritt 9: `task_manager.blocked(grund)` setzt die laufende Aufgabe für die Dauer eines Wartepunkts auf `blocked`, erster Wartepunkt ist das Rate-Limit (HTTP 429) der Websuche; Aufgabenleiste und Display zeigen „blockiert“, die Details den Grund. **Lücken:** beteiligte Agenten, Wiederholen nach Regel, Wartepunkt „fehlende Information“ |
| 27.5 | Backup und Wiederherstellung | PROTOTYP | `backend/services/backup.py`, Privacy-Panel. Allowlist-Archiv mit Manifest und sha256, Lecktest, Probe nach jedem Erstellen, Wiederherstellen nur mit Bestätigung und Sicherheits-Backup, einzelne Bereiche. Format: `docs/product/backup-format.md`. **Lücke:** Wiederherstellungstest vor einer Versionsmigration gehört in `updater.py` (Sicherheitskern) |
| 27.6 | Updates, Lizenz | PROTOTYP | Signierte Updates: `backend/services/updater.py:39` `SIGNED_FIELDS`, `:75` `verify_signature`, `:117` `check`, `:142` `download`; HUD-Knopf (`panels.js:468`). Installierte Version wird angezeigt. **Lücken:** Rückkehr zur Vorversion, Kanäle, Lizenzstatus, Kompatibilitätsprüfung für Erweiterungen. Updater gehört zum Sicherheitskern; Kanäle und Rückkehr erst nach der Wahl des Update-Hostings (PE-6) |
| 27.7 | Hilfe und Diagnose | PROTOTYP | Diagnose-Paket nach Freigabe ohne Schlüssel und Gesprächsverlauf: `diagnostics_service.py:92` `redact_text`, `:107` `redact_settings`, `:224` `create_bundle`, HUD-Knopf `panels.js:483`; Kurztour `tour.py`; Statusprüfung der Dienste im HUD und Display. Fehlercodes seit Schritt 7: `backend/services/error_codes.py` gibt jeder Störungsmeldung einen festen Code (T-101 bis T-501) mit Lösungshinweis, der Chat zeigt beide unter der Meldung, das Diagnose-Paket enthält `fehlercodes.json` (nur Code, Stufe, Zeitpunkt), die Tabelle steht in `docs/product/fehlercodes.md` (Schalter `notices.error_codes`). Hilfe je Panel seit Schritt 10: `electron/renderer/panel-help.js` hat für jedes der 17 Panels der Leiste höchstens drei Sätze, der „?“-Knopf im Panel-Kopf blendet sie ein und aus (nur `textContent`) |
| 28.1 | Agent Identity, Agent Contract | GEPLANT | ADR 0004 (Task Contract) beschreibt den Vertrag; kein Code. Hängt an der Policy Engine (ADR 0003, Sicherheitskern) |
| 28.2 | Begrenzte Ausführung | PROTOTYP | Laufzeitgrenzen: lokales Modell 40 s, Budget-Wächter (`budget_guard.py`), höchstens 50 Workflows (`workflows.py:37`), Abbruch je Aufgabe. Keine Iterations- oder Delegationsgrenzen, weil es keine Agenten-Delegation gibt |
| 28.3 | Übergaben | GEPLANT | Kein Agent übergibt an einen anderen. Spezialisten bekommen nur, was die Datenschleuse durchlässt (`data_gate.py`) |
| 28.4 | Evaluation und Regressionstests | IMPLEMENTIERT (für das Gesamtsystem) | Linie-S-Benchmark (`tools/beta_scenarios/linie_s/`), Trainingslager (`challenge_service.py`), Wirkungsprüfung (`change_check.py`), Backend- und Electron-Suiten. Je Agent: GEPLANT |
| 28.5 | Agenten-Monitoring | PROTOTYP | Verlauf (Traces) mit Modell, Dauer und Weg: WS `traces_get` (`main.py:385`), `electron/renderer/panel-traces.js`; Kosten in `token_log.py`. Je Agent: GEPLANT |
| 29 | Enterprise | GEPLANT | Nicht Teil von Personal; kein Code (26.1) |
| 30.1 | Granulare Berechtigungen | PROTOTYP | Rechte je Erweiterung (`extensions.py:45`, unbekannte Rechte werden abgelehnt, `:336`), Datei-Freigaben (`file_access.py`), Freigaben im HUD (`backend/dashboard/approvals.py:35`, `:70`). Seit Schritt 13 (2026-11-18) ein einheitliches Modell: `backend/services/policy_engine.py` `decide` mit Kontext, Akteur, Stufe, Aktion, Ziel, Datenklasse und Zweck, acht Stufen, Ablehnung alles Unbekannten, strengste Regel gewinnt; die bisherigen Prüfungen sind Prüfschritte. Audit-Protokoll `logs/audit.jsonl` (nur Anhängen, OE-13). Tests `test_policy_engine.py` |
| 30.2 | Sichere Tool-Ausführung | PROTOTYP | Erweiterungen laufen mit erklärten Rechten, Selbstentwicklung im Sandkasten (`challenge_service.py`, Worktree), Windows-Steuerung ohne Löschen und ohne `taskkill /F` (`control_service.py`), Zugangsdaten werden nie automatisch weitergegeben (Datenschleuse) |
| 30.3 | Credential-Sicherheit | IMPLEMENTIERT | `keystore.py`: Windows-Anmeldeinformationen bzw. verschlüsselte `keys.enc`, in `settings.json` nur `@keystore`; Tests `test_keystore.py`; Austausch über die Einstellungen. Lücke: Protokoll über die Nutzung der Schlüssel (hängt am Audit-Protokoll, OE-13) |
| 30.4 | Prompt Injection | PROTOTYP | Systemprompt-Sperre (`prompt_guard.py:33`), Webinhalte nur als Daten, Rechte entscheidet Code statt Modell (Erweiterungen, Wallet-Regeln `wallet_policy.py`). Seit Schritt 13 entscheidet die Policy Engine in Code über Cloud-Aufrufe (Datenschleuse) und Dateizugriffe des Coding-Agenten; ein Modell kann keine Stufe erweitern. Offen: Kontext Work für die Modellwahl (18.4) |
| 30.5 | Sicherheitsprüfungen | PROTOTYP | Lecktest mit 0 Funden (`test_linie_s_leak.py`), `test_data_gate.py`, `test_extensions.py`, `test_main_extensions.py`, `test_keystore.py`, `test_prompt_guard.py`, `test_memory_guard.py`, `test_self_dev_extension.py`, Dateiscan `scan_files.py`. **Lücken:** Organisations-Tokens (kein Enterprise), Lecktest über Exporte (kommt mit Schritt 3), Update-Rückkehr |
| 30.6 | Vorfälle, Kill Switch | PROTOTYP (gezielt) / GEPLANT (global) | Gezielt vorhanden: Aufgabe abbrechen (`task_manager.py:385`), Workflow abbrechen (WS `workflow_cancel`, `main.py:391`), Lernsitzung abbrechen (`learn_agent.py:992`), Erweiterung deaktivieren (`main.py:397`), verbundenes Gerät sperren (`trinity_connect.py:257`), Sprache stoppen (`main.py:3506`); Absturz-Neustart mit Telegram-Alarm (`run_supervised.py:148`). **Lücke:** ein globaler Stopp. Wird in Schritt 2 gebaut |
| 31.1 | Personal Dashboard | PROTOTYP | HUD-Panels: Übersicht (Haupt-HUD), Aufgaben (Aufgabenleiste, `workflows`), Memory (`memory`), Modelle (`models`), Verbindungen (`connect`, `extensions`), Verlauf (`traces`), Marketplace (`discover`), Einstellungen und Updates (`settings`). **Lücken:** Agenten (siehe 27.3), Lizenz. Backup im Privacy-Panel |
| 31.2 | Enterprise Dashboard | GEPLANT | Nicht Teil von Personal |
| 31.3 | UX-Zustände | PROTOTYP | Leere Zustände und Fehlermeldungen in den meisten Panels; nicht systematisch geprüft. Neue Panels dieses Auftrags zeigen laden, leer, Fehler und „nicht verfügbar“ |
| 31.4 | Normal und technisch getrennt | IMPLEMENTIERT | Technische Details liegen in Traces und Diagnose, nicht in der Hauptansicht |
| 32.1 | Lizenz Personal | offen | Repository steht unter Apache 2.0 (`LICENSE`); Einmalkauf oder Abo widerspricht dem nicht, passt aber nicht zu den nicht kommerziell lizenzierten Teilen (openWakeWord-Modelle, XTTS v2). Nutzer-Entscheidung, siehe PE-1 |
| 32.2, 32.3 | Enterprise-Abo, Transparenz | GEPLANT | Kein Code. 32.3 „Datenexport“ wird durch Schritt 3 für Personal erfüllt |
| 33.1 | P0 | siehe Teil 3 | — |
| 33.2 bis 33.4 | P1 bis P3 | GEPLANT bzw. VISION | Erst nach dem Personal-Release |
| 33.5 | Definition of Done | gilt ab sofort | Neue Funktionen dieses Auftrags tragen PROTOTYP, bis alle sieben Punkte belegt sind |
| 33.6 | Nutzen messen | PROTOTYP | Linie S misst Wirkung und Erfundenes (`tools/beta_scenarios/linie_s/`); Alltagsdaten fehlen noch (STATUS „Linie S“) |
| 34 | Qualitätsprinzipien | gilt | 34.9 bestimmt die Reihenfolge dieses Auftrags |

## 3. P0 (33.1) gegen die 1.0-Abnahme (7.1)

| P0-Punkt | Kriterium in 7.1 | Stand |
|---|---|---|
| persönlicher Hauptagent | Chat und Sprache (Kern, Kriterium 4) | erfüllt |
| lokale, Cloud- und Hybrid-Nutzung | 4, 6 | erfüllt |
| Datenschleuse und Provider-Kontrolle | 3, 5 | erfüllt |
| kontrollierbares Memory | nicht in 7.1 | PROTOTYP (Schritt 4), ohne Zugriff je Agent |
| Agentenverwaltung und Berechtigungen | 1 nur für Erweiterungen | **Lücke**, braucht PE-2 |
| Aufgabensteuerung und Fehlerbehandlung | Presence und Hintergrundaufgaben | weitgehend erfüllt; Kosten je Aufgabe und „blockiert“ seit Schritt 8 und 9, beteiligte Agenten fehlen |
| Freigaben und Unterbrechung | Freigaben im HUD und per Telegram | gezielt erfüllt; globaler Stopp fehlt, Schritt 2 |
| Verlauf und nachvollziehbare Ausführung | Traces | erfüllt |
| Setup-Assistent | 6, 8 | weitgehend erfüllt; alle zehn Punkte von 27.1 haben seit Schritt 11 einen Schritt (Programme und Integrationen nur erklärt) |
| Backup, Export, Wiederherstellung | 7 schützt nur bei Updates | PROTOTYP seit Schritt 3 (`backup.py`); Test vor Migration offen (Updater, Sicherheitskern) |
| Installation und Updates | 7 | erfüllt; Rückkehr zur Vorversion fehlt (PE-6) |
| Hilfe und Diagnose | Diagnose-Paket, Tour, Fehlercodes | weitgehend erfüllt; Fehlercodes (Schritt 7) und Hilfe je Panel (Schritt 10) als PROTOTYP |
| Qualitäts- und Sicherheitstests | 12, Lecktest, Linie S | Suiten und Lecktest erfüllt; Linie-S-Wirkung und Fremd-PC-Test offen (STATUS) |

## 4. Umsetzung in diesem Auftrag

Reihenfolge nach 34.9. Jeder Schritt mit Tests, eigenem Commit und STATUS-Abschnitt.

1. **Dieses Dokument** (Schritt 1).
2. **Globaler Kill Switch (30.6)** (Schritt 2): ein Knopf „Alles stoppen“ und ein Sprach- bzw. Textbefehl. Er bricht alle laufenden Aufgaben, Workflows und Lernsitzungen ab, stoppt die Sprache und sperrt neue Hintergrundarbeit und proaktive Meldungen, bis der Nutzer „Weiter“ wählt. Gezielte Stopps bleiben die vorhandenen Wege. Keine Änderung an Datenschleuse, Schlüsseln oder Supervisor.
3. **Backup, Export und Wiederherstellung (27.5)** (Schritt 3): Archiv mit Manifest und Prüfsummen. Enthalten: Vault, `memory/`, Workflow-, Ziel-, Skill- und Erweiterungsdefinitionen und die Einstellungen ohne Geheimnisse. Ausgeschlossen: Schlüssel, Wallet-Geheimnisse, WS-Token, Modelle und Programmdateien. Das Gesprächsprotokoll nur auf Wunsch. Prüfen heißt: in einen leeren Ordner wiederherstellen und vergleichen. Die Wiederherstellung über eine echte Installation nur nach Bestätigung im Panel und mit automatischem Backup vorher. Lecktest über das Archiv.
4. **Memory Explorer (27.2)** (Schritt 4): Vault-Notizen nach Kategorie anzeigen, durchsuchen, mit Ursprung und Datum; Fakten bearbeiten; Löschen nur mit Bestätigung, samt Vektor-Index. `identity.md` bleibt nur lesbar (Sicherheitskern). Erledigt am 2026-11-18, siehe Tabelle oben.
5. **Kleine Lücken** (Schritte 5 bis 8, je ein Commit): Plattenprüfung im Setup (27.1 Punkt 2), Funktionstest am Ende des Setups (27.1 Punkt 10), Fehlercodes mit Lösungshinweis (27.7), Kosten je Aufgabe (27.4). Sie gehören doch in diesen Auftrag: Nach den Schritten 2 bis 4 hängen alle übrigen P0-Lücken an Nutzer-Entscheidungen (PE-2, PE-6) oder am Sicherheitskern (Test vor der Migration im Updater).
6. **Nicht in diesem Auftrag** (Bedingung in Teil 5): Agentenverwaltung und Agent Contract, Policy Engine, Update-Kanäle und Rückkehr, Lizenzstatus, Enterprise, Government. Der Aufgaben-Zustand „blockiert“ (27.4) ist seit Schritt 9 gebaut, der Berechtigungsschritt im Setup (27.1 Punkt 9) seit Schritt 11.

## 5. Offene Entscheidungen

Jede mit Standardantwort. Antwortet der Nutzer nicht, gilt der Standard. Bei allem Unumkehrbaren, Kostenpflichtigen oder Außenwirksamen heißt der Standard „nicht tun“.

| Nr. | Frage | Standardantwort |
|---|---|---|
| PE-1 | Verkaufsmodell nach 32.1 (Einmalkauf, Abo) gegen die Lizenz Apache 2.0 und die nicht kommerziell lizenzierten Teile: Wird Trinity verkauft? | Offen lassen. Kein Lizenz-, Kauf- oder Lizenzserver-Code. Die zuschaltbaren Ersatzteile aus dem 1.0-Auftrag bleiben bereit |
| PE-2 | Was ist ein „persönlicher Agent“ (27.3, 28.1)? Vorschlag: eine benannte Konfiguration aus Rolle, Modell, erlaubten Tools, Memory-Bereichen und Grenzen nach ADR 0004, geprüft durch die Policy Engine (ADR 0003) | Nicht bauen, bis der Nutzer die Policy Engine ausdrücklich in Auftrag gibt. Sie gehört zum Sicherheitskern, der Nutzer committet sie |
| PE-3 | Was gehört ins Backup? | Vault, `memory/`, Definitionen, Einstellungen ohne Geheimnisse. Gesprächsprotokoll nur auf Wunsch. Schlüssel nie, auch nicht verschlüsselt (27.5 erlaubt „ausschließen“) |
| PE-4 | Wie weit reicht der globale Kill Switch? | Er stoppt laufende Arbeit und Sprache und sperrt neue Hintergrundarbeit bis „Weiter“. Er schaltet die Cloud nicht ab; dafür gibt es das Betriebsmodell „Lokal“. Keine Änderung an der Datenschleuse |
| PE-5 | Memory-Zugriff je Agent (27.2) | Zurückgestellt, hängt an PE-2 |
| PE-6 | Update-Kanäle und Rückkehr zur Vorversion (27.6) | Erst nach der Wahl des Update-Hostings (offener Punkt aus dem 1.0-Auftrag). Der Updater gehört zum Sicherheitskern |

Release-Gates (26.3) gibt nur der Nutzer frei. Dieses Dokument schlägt kein Gate als erfüllt vor.

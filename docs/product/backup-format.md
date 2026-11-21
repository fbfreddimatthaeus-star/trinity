# Backup-Format (Zieldatei 27.5) — PROTOTYP 2026-11-17

Trinity sichert deine Daten in eine ZIP-Datei unter `outputs/backups/`. Du erstellst, prüfst und spielst Backups im HUD zurück: **Privacy → Backup und Wiederherstellung**. Code: `backend/services/backup.py`, Tests: `backend/tests/test_backup.py`.

## Dateiname

`trinity-backup-JJJJMMTT-HHMMSS[-bezeichnung][-N].zip`

Das Sicherheits-Backup vor einer Wiederherstellung heißt `…-vor-wiederherstellung.zip`.

## Aufbau

Die ZIP-Datei enthält genau einen Ordner je Bereich und die Datei `manifest.json` im Stamm.

| Bereich | Inhalt im Archiv | Quelle | Wird zurückgespielt |
|---|---|---|---|
| `vault/` | der ganze Obsidian-Vault (Gedächtnis, Fakten, Sitzungen, Ziele, Skills, Workflow-Ergebnisse) | `memory.vault_path` | ja |
| `memory/` | `audio_mute.json`, `builder_graph.json`, `day_cycle.json`, `fugu_router.json`, `notices.json` | `memory/` | ja |
| `settings/` | `settings.json` ohne Geheimnisse | `config/settings.json` | nur die Panel-Schalter mit gültigem Wert (siehe unten) |
| `extensions/` | alle Erweiterungen mit Definition | `extensions/` | ja |
| `config/` | `apps.json`, `pronunciation_map.json` | `config/` | nur `pronunciation_map.json`; `apps.json` (Programmpfade) nur Export |
| `interactions/` | `interactions.json` (Gesprächsprotokoll) | `logs/` | nein, nur Export und nur auf Wunsch |

Ausgelassen werden in allen Bereichen die Ordner `.obsidian`, `.trash`, `.git`, `__pycache__`, alle anderen versteckten Ordner und Dateien (Name beginnt mit `.`) außer `.archiv` (Ziele-Archiv), Dateien mit der Endung `.tmp`, `.part` oder `.pyc`, Verknüpfungen (Symlinks, Junctions) und Dateien über 50 MB. Übersprungene Dateien stehen mit Grund im Manifest unter `skipped`.

**Abgeleitete Daten** (Zieldatei 44.4, seit 2026-11-21): der Suchindex des Gedächtnisses (`vault/rag_index/`) wird aus dem Vault neu erzeugt. Er wird standardmäßig nicht gesichert und steht dann als ein Eintrag `{"path": "vault/rag_index", "reason": "abgeleitet (Suchindex), wird neu erzeugt", "files": N}` unter `skipped`. Mit dem Häkchen „Abgeleitete Daten mitsichern“ (WS `backup_create` mit `derived: true`) kommt er ins Archiv, jede seiner Dateien trägt dann im Manifest `"derived": true`.

## manifest.json

```json
{
  "format": "trinity-backup",
  "format_version": 1,
  "created": "2026-11-17T10:00:00+00:00",
  "areas": ["vault", "memory", "settings", "extensions", "config"],
  "files": [{"path": "vault/identity.md", "sha256": "…", "size": 1234},
            {"path": "vault/rag_index/own/chroma.sqlite3", "sha256": "…", "size": 4096, "derived": true}],
  "skipped": [{"path": "vault/video.mp4", "reason": "zu groß"}]
}
```

`files` listet jede Datei im Archiv mit ihrer SHA-256-Prüfsumme und Größe. Pfade sind relativ, mit `/` getrennt, und beginnen immer mit einem der Bereiche. `derived` ist ein zusätzliches Feld; ältere Trinity-Versionen lesen das Manifest weiter (das Format bleibt Version 1).

## Was nie im Backup landet

- API-Keys, Bot-Token, Connect-Token, Passphrasen (auch nicht verschlüsselt; 27.5 erlaubt „ausschließen“).
- Dashboard-PIN, PIN-Salz und WebAuthn-Anmeldedaten (`dashboard.auth`).
- Der WS-Token, die Keystore-Verweise (`keystore.secret_paths`), Wallet-Geheimnisse.
- Modelle, Programmdateien, Arbeitsdaten des Work-Kontexts (`trinity-work`, Kontext-Trennung), Selbstentwicklungs-Zustand (`optimize_queue.json`, `versions/`).

Die Einstellungen werden vor dem Packen bereinigt: jeder Schlüssel, der wie ein Geheimnis heißt (`api_key`, `token`, `secret`, `password`, `passphrase`, `pin_hash`, `pin_salt`, `credentials` …), fällt heraus. Danach durchsucht ein **Lecktest** das ganze Archiv nach den echten Geheimniswerten dieser Installation und nach typischen Key-Mustern (`sk-…`, `gsk_…`, `AIza…`, Telegram-Bot-Token). Gibt es einen Treffer, wird das Archiv verworfen. Gemeldet wird nur der Pfad, nie der Wert.

## Prüfen

Jedes neue Backup wird sofort probeweise geprüft. **Prüfen** im Panel macht dasselbe für ein vorhandenes Backup:

1. Format und Version stimmen, das Manifest ist vollständig.
2. Jeder Pfad ist sicher: kein `..`, kein absoluter Pfad, kein Laufwerk, kein Backslash, keine Verknüpfung, nur bekannte Bereiche, kein versteckter Ordner außer `.archiv` (Groß- und Kleinschreibung egal), kein Windows-Kurzname (`~` plus Ziffer, z. B. `OBSIDI~1`), keine der ausgelassenen Endungen. Beim Schreiben wird der Zielpfad zusätzlich aufgelöst und noch einmal auf versteckte Ordner geprüft. So kommt kein Obsidian-Plugin und kein Git-Hook aus einem fremden Archiv auf den Rechner.
3. Jede Datei im Archiv steht im Manifest und umgekehrt, ohne Doppelte.
4. Alles wird in einen leeren Ordner entpackt, und jede Prüfsumme wird nachgerechnet.

Schlägt das bei einem neuen Backup fehl, wird es gelöscht.

## Wiederherstellen

- Nur nach Rückfrage im Panel (`confirm: true`). Ohne Bestätigung passiert nichts.
- Vorher wird geprüft (wie oben). Ein beschädigtes oder manipuliertes Backup ändert nichts.
- Danach legt Trinity automatisch ein Sicherheits-Backup des jetzigen Stands an. Klappt das nicht, bricht die Wiederherstellung ab.
- Dateien werden überschrieben oder neu angelegt, aber **nie gelöscht**. Was es nur in der Installation gibt, bleibt.
- Einstellungen: zurückgespielt werden nur die Schalter, die auch das Settings-Panel setzen darf (`PANEL_SETTINGS` in `backend/main.py`), und nur mit gültigem Wert, also dieselbe Prüfung wie bei `settings_update`. Ungültige Werte (z. B. ein Programmpfad als Browser) bleiben, wie sie sind, und stehen in der Antwort unter `settings_rejected`. Alles andere bleibt unverändert: Datenschleuse, Freigaben, Anbieter, Keys, Wallet, Dashboard, freie Pfade wie `shell.quick_access` oder Modellpfade.
- Schalter, die etwas einschalten (Mikrofon, Web-Recherche, Cloud, Fernzugriff, Erweiterungen …), kommen nur als „aus“ zurück. Steht ein Schalter im Archiv auf „an“, bleibt er unverändert und steht unter `settings_rejected`: einschalten machst du im Panel selbst. Ausnahme sind reine Darstellungs-Schalter (`layout.*`, `ui.*`, `appearance.*`, Zwei-Stufen-Antwort, Streaming). Die Update-Adresse (`update.url`) kommt nie aus einem Archiv.
- Das Gesprächsprotokoll wird nie zurückgespielt.
- Abgeleitete Daten (`vault/rag_index/…`) werden nie zurückgespielt, auch nicht aus älteren Backups ohne Markierung: der Pfad entscheidet. Die Antwort nennt ihre Anzahl unter `derived_skipped`. Der Index entsteht danach neu aus dem Vault; so kommen keine gelöschten Fakten über einen alten Index zurück.
- **Nachprüfung** (`check_after`): danach rechnet Trinity für jede zurückgespielte Datei die Prüfsumme nach und vergleicht sie mit dem Manifest. Fehlt eine Datei oder weicht sie ab, steht sie unter `check_after.problems`.
- Nach dem Wiederherstellen Trinity neu starten, dann im Privacy-Panel **Funktion prüfen** (derselbe Funktionstest wie am Ende des Setups).

## Auf eine andere Installation umziehen

1. Auf dem alten Rechner ein Backup erstellen.
2. Die ZIP-Datei auf dem neuen Rechner in `outputs/backups/` im Trinity-Ordner kopieren.
3. Privacy-Panel öffnen: das Backup steht in der Liste. **Prüfen**, dann **Vor Migration prüfen**, dann **Wiederherstellen**.
4. Keys und Dashboard-PIN auf dem neuen Rechner neu eintragen.
5. Trinity neu starten und **Funktion prüfen**.

**Vor Migration prüfen** (WS `backup_plan`, ändert nichts) zeigt:

- je Bereich die Anzahl der Dateien, wie viele davon abgeleitet sind und ob er zurückkommt,
- was nie mitkommt (Keys und Tokens, PIN, Freigaben, Programmpfade, Pfade in den Einstellungen, abgeleitete Daten, Gesprächsprotokoll),
- wie viele Einstellungen zurückkommen und wie viele wie auf diesem Rechner bleiben,
- welche Einstellungen einen absoluten Pfad enthalten und ob er hier existiert. Gezeigt wird nur der Name der Einstellung, nie der Pfad selbst. Netzpfade (`\server\…`) werden nicht geprüft, damit ein fremdes Backup den Rechner nicht dazu bringt, sich bei einem fremden Server anzumelden.
- ob Ollama läuft, ob die Modelle aus dem Backup (`local_llm.*_model`) hier installiert sind, und ob der Gedächtnis-Ordner da ist.

Programmpfade kommen nie aus einem Archiv zurück: `apps.json` wird nur exportiert (die Antwort nennt es unter `not_restored`), und aus den Einstellungen kommen keine freien Pfade. Trag eigene Apps auf dem neuen Rechner neu ein.

## Grenzen (PROTOTYP)

- Kein Zeitplan: Trinity löscht keine alten Backups und erstellt keine von selbst. Bewahre eine Kopie an einem zweiten Ort auf (USB-Stick, anderes Laufwerk).
- Der Wiederherstellungstest vor einer Versionsmigration (27.5) gehört in den Updater. Der ist Sicherheitskern (Regel ⑦) und noch nicht angebunden.
- Abschalten: `backup.enabled: false` in `settings.json`.

# ADR 0005: Modulformat, Extension Points und Resolver

- **Status:** GEPLANT, entschieden 2026-11-28 (Marketplace, Schritt 2). Der Bau folgt in Schritt 4 (Module Manager) und Schritt 5 (Theme- und Personality-Engine). Weicht der Bau ab, wird dieses ADR im selben Commit nachgezogen.
- **Zieldatei:** v7.2 §2.1, §3.4, §4.1, §4.2, §6, §9. Marketplace-Plan v1.1 §3.4, §4, §5, §6, §7.
- **Entscheidungen:** Nutzer-Entscheidungen vom 2026-11-28 (STATUS.md, dreizehnter Auftrag), Abgleich `docs/architecture/v7-abgleich.md`.

## Kontext

Der Personal Core bleibt schlank. Themes, das Ausdrucksprofil, Stimmen, Ansichten und Fähigkeiten kommen als Module dazu. Ein Modul überschreibt keine Datei. Es meldet Beiträge an versionierte Extension Points (Marketplace §6.1). Konflikte werden vor der Aktivierung erkannt und erklärt. Nichts wird nach Reihenfolge entschieden, und kein Modul wird ohne Entscheidung des Nutzers abgeschaltet (§6.2, §6.4).

## Ist-Stand im Code

| Stelle | Heute | Problem für v7.2 |
|---|---|---|
| `backend/services/extensions.py` | Manifest v1 mit `id` = Ordnername (`ID_RE` `^[a-z0-9][a-z0-9-]{1,47}$`), `type` aus theme, behavior, skill, layout, genau eine Inhaltsdatei (`CONTENT_FILES`), `files {name: sha256}`, `MAX_FILE_BYTES` 20 000 | keine Namespaces, keine Extension Points, keine Versionen von Abhängigkeiten |
| `extensions.py:491` `activate()` | `EXCLUSIVE_TYPES` (theme, behavior, layout): Aktivieren schaltet das bisher aktive Modul desselben Typs still ab | verstößt gegen §6.4 („blockieren und erklären“) |
| `extensions.py:345` Fingerprint | `sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False) + b"\0" + raw)` | muss für bestehende v1-Module byte-gleich bleiben, sonst kippt `C:\Trinity` auf „geändert“ |
| `settings.extensions.active` | Liste `{id, fingerprint}` | bleibt, wird ergänzt |
| `PERMISSIONS` | ui.theme, ui.layout, prompt.profile, intent.keywords, model.local, service.research, service.weather | keine Scopes, keine Zwecke |
| `electron/renderer/appearance.js` PRESETS | nocturne, titanium, graphit, nacht, glut als feste Werte, `DEFAULTS.preset = "nocturne"` | Themes sind Code, nicht Module |
| `backend/services/setup_profile.py`, `layout_profile.py` | erzeugen die exklusiven Erweiterungen `einrichtung-verhalten` und `einstellung-layout` | Konfiguration als Modul getarnt |

## Entscheidung

### 1. Orte und Herkunft

| Ort | Inhalt | Vertrauen |
|---|---|---|
| `modules/<id>/` | gebündelte First-Party-Module (`publisher: "trinity"`), im Repository | Hashliste in `modules/index.json`, signiert beim Setup-Bau (siehe Punkt 9) |
| `extensions/<id>/` | installierte Module: selbst gebaute (v1, `publisher: "local"`) und später aus dem Katalog | Fingerprint-Freigabe wie heute, Katalogmodule zusätzlich Signatur nach ADR 0008 |
| `extensions/.staging/`, `extensions/.quarantine/`, `extensions/.trash/` | Lifecycle-Zwischenstände | nie geladen |
| `module_data/<id>/` | Daten eines Moduls, nur sein eigener Bereich | vom Backup erfasst (Schritt 4 prüft `backup.py`) |
| `tools/module_src/<id>/` | Quellen der First-Party-Code-Module für den Katalog (seit Schritt 9c), nie geladen | Bytes eingefroren (`-text` in `.gitattributes`), gehen nur über `tools/make_modules.py` in ein signiertes Paket |

Die Selbstentwicklung (`self_dev_orchestrator.py`) schreibt nie nach `modules/`. Sie baut weiter nur in `extensions/` und braucht dort die Freigabe des Nutzers.

### 2. IDs und Publisher

- **v2-ID:** `publisher.name` oder `publisher.gruppe.name`. Jedes Segment passt auf `[a-z0-9][a-z0-9-]{0,47}`, insgesamt höchstens 96 Zeichen. Das erste Segment ist der Publisher.
- **Beitrags-IDs** liegen im Namespace des Moduls: `<modul-id>.<name>`.
- **Reservierte Publisher:** `trinity` (gebündelt und First-Party-Katalog) und `local` (selbst gebaut, nie im Katalog). Ein Paket aus `extensions/` mit Publisher `trinity` gilt nur, wenn ADR 0008 die Signatur der Delegation `trinity` bestätigt. Sonst wird es abgelehnt (Lab-Fall „Publisher-Imitation“).
- **Publisher-Identität:** Sie hängt am Signaturschlüssel der Delegation (ADR 0008), nicht am Präfix der ID. Das Präfix muss zum delegierten Namespace passen.
- **v1-IDs** ohne Punkt bleiben unverändert. Im Speicher gelten sie als `publisher: "local"`.

### 3. Manifest v2

Datei `manifest.json` im Modulordner. Pflichtfelder sind fett.

| Feld | Inhalt |
|---|---|
| **`manifestVersion`** | `2` |
| **`id`**, **`publisher`**, **`name`**, **`description`**, **`version`** | Version nach SemVer `MAJOR.MINOR.PATCH` |
| **`kind`** | `declarative` (nur Daten nach Schema) oder `functional` (Code, nur im Extension Host oder gebündelt nach ADR 0009) |
| **`extensionApi`** | Bereich, z. B. `"1.x"` |
| `category`, `channel`, `platforms` | Anzeige, Kanal nach ADR 0008, Plattformliste (Standard `["windows"]`) |
| **`contributes`** | Liste `{id, point, mode, payload, replaces?}`. `point` mit Version, z. B. `ui.theme.global@1`. `payload` ist ein Pfad im Paket. |
| `requires`, `optional` | Liste `{id, range}` (SemVer-Bereich) |
| `conflictsWith` | Liste von Modul-IDs |
| **`permissions`** | Liste `{id, scope?, purpose}` aus dem Katalog in Punkt 7, `purpose` ist Pflicht |
| `network` | Liste erlaubter Hosts. Nur wirksam mit Berechtigung `net.fetch`. |
| `resources` | Budgets: `ram_mb`, `cpu_percent`, `disk_mb` |
| **`activation`** | `user-selected` (Standard) oder `on-install` (nur additive Beiträge ohne Berechtigung) |
| `entry` | nur bei `functional`: Einstiegspunkt für den Extension Host. Seit Schritt 9a genau eine `.py`-Datei auf oberster Ebene, in `files`, und die einzige Python-Datei des Pakets. Ein Code-Modul kommt nur aus dem signierten Katalog und braucht mindestens eine Fähigkeit |
| `source` | `bundled` oder `catalog` oder `local`. Wird vom Module Manager aus dem Ort gesetzt. Ein Katalogpaket mit `bundled` wird abgelehnt. |
| `license`, `homepage`, `support`, `security_contact` | Pflicht für Katalogpakete |
| `migrations`, `uninstall` | Datenmigration je Version, Umgang mit `module_data` bei Deinstallation |
| **`files`** | `{pfad: sha256}` für jede Datei außer `manifest.json`. Eine Datei, die fehlt oder nicht gelistet ist, führt zur Ablehnung. |

**Fingerprint v2:** `sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode("utf-8"))`. Die Dateihashes stehen im Manifest, also deckt der Fingerprint alle Dateien ab.

**v1 bleibt gültig.** Ein v1-Manifest wird unverändert gelesen. Der Fingerprint wird mit der alten Formel (Zeile 345) berechnet. Die Abbildung auf v2 passiert nur im Speicher:

| v1 `type` | v2-Beitrag |
|---|---|
| `theme` | `ui.theme.global@1`, exclusive |
| `layout` | `ui.layout.template@1`, exclusive |
| `behavior` | `personality.expression.overlay@1`, composable, mit exklusiver Ressource `legacy.behavior`. So bleibt es bei einem aktiven v1-Verhalten. Ein zweites wird blockiert statt still getauscht. |
| `skill` | `chat.skill@1`, additive |

Ein Fixture-Test sichert ab, dass jeder v1-Fingerprint byte-gleich bleibt.

### 4. Extension Points

Jeder Punkt hat eine ID mit Version, erlaubte Modi, ein Payload-Schema und eine Konfliktregel. Die Registry liegt in `backend/services/extension_points.py`. Payloads sind nur Daten. Es gibt kein CSS, kein HTML, keine URL, keine Schrift aus dem Netz und keinen Prompt-Text außerhalb der dafür vorgesehenen Felder.

| Punkt | Modi | Payload | Konfliktregel |
|---|---|---|---|
| `ui.theme.global@1` | exclusive | Token-Schema 2 in der Form von `PRESETS` (`appearance.js:11`): Pflicht sind `label, bg, surface, surface2, elevated, border, line, lineCard, accent`. Optional `text.normal` / `text.high` mit je `text, muted, meta, faint`, sonst gelten die neutralen Textstufen des Core (`TEXT`). Nur `#rrggbb`. Kontrast Text auf Grund ≥ 4.5:1, bei `high` ≥ 7:1. | ein Basis-Theme. Die Wahl steht in `extensions.slots`. |
| `ui.theme.tokens@1` | composable | Token-Teilmenge mit Scope `view:<view-id>` | gleiches Token im gleichen Scope aus zwei Modulen ergibt einen Konflikt. Es gibt keinen Merge-Operator. |
| `ui.layout.template@1` | exclusive | Werte aus `LAYOUT_OPTIONS` (right_width, density, font) und `LAYOUT_SECTIONS` | ein Layout |
| `ui.navigation.contribute@1` | additive | `{id, area, label, view, order}`, `area` aus den sieben Bereichen nach v7.2 §7 | doppelte ID wird abgelehnt. Die Reihenfolge ergibt sich aus `(area, order, id)`. |
| `ui.view.contribute@1` | additive, exclusive je Slot | `{id, slot, title, content}`. Slots `panel:*` erlauben viele Beiträge, `home.hero` nur einen. | belegter exklusiver Slot ergibt einen Konflikt |
| `personality.expression.profile@1` | exclusive | Hauptprofil: `address` (du, sie), `tone` (locker, sachlich), `length` (kurz, ausfuehrlich), `name`, `style_lines` (höchstens 6 Zeilen, zusammen höchstens 600 Zeichen) | ein Hauptprofil |
| `personality.expression.overlay@1` | composable | nur `style_lines` | Zeilen werden nach Modul-ID sortiert angehängt. Die Obergrenze gilt für die Summe. Überschreitung blockiert das neue Overlay. |
| `capability.register@1` | additive | `{id, label, description, intents?, permissions}` | doppelte ID wird abgelehnt. `trinity.core.*` ist reserviert. |
| `interaction.input.provider@1` | additive mit exklusiven Ressourcen | `{id, kind, resource}`, Ressourcen `hotkey:<accelerator>`, `wakeword:<phrase>` | belegte Ressource ergibt einen Konflikt |
| `interaction.voice.provider@1` | additive | `{id, engine, language, voice, format}`. `engine` nur aus den Engines, die der Core kennt (piper, kokoro, xtts, pyttsx3). | doppelte ID wird abgelehnt. Die Wahl je Sprache steht in der Nutzerkonfiguration. |
| `agent.template@1`, `workflow.template@1` | additive | `{id, trigger, steps}`. `steps` verweisen auf registrierte Capability-IDs. | unbekannte Capability, doppelter Trigger (Ressource `trigger:<art>:<wert>`) oder Zyklus blockiert |
| `knowledge.source@1` | additive | `{id, kind: "folder", scope}` | `scope` muss in einer Berechtigung `fs.read` stehen |
| `chat.skill@1` | additive | v1-Skill: `{action, keywords}` | gleiches Stichwort bei zwei aktiven Skills ergibt „braucht Entscheidung“ |

**Abweichung im Marketplace-Plan:** §3.4 nennt `ui.theme.tokens`, das Beispielmanifest in §4 nutzt `ui.theme.global`. Annahme: Beide gibt es. `ui.theme.global` ist das exklusive Basis-Theme, `ui.theme.tokens` sind scoped Ergänzungen. Die Overlays des Ausdrucksprofils bekommen einen eigenen Punkt (`personality.expression.overlay`), damit jeder Punkt nur einen Modus hat.

### 5. Resolver

`backend/services/module_resolver.py` ist eine reine Funktion. Eingabe: gelesene Module, Nutzerkonfiguration (`extensions.active`, `extensions.slots`, `extensions.bundled_off`, `extensions.grants`) und die Core-Invarianten. Ausgabe: ein Plan mit Zustand je Modul.

| Zustand | Bedeutung |
|---|---|
| `active` | alle Beiträge registriert |
| `inactive` | installiert, nicht eingeschaltet |
| `blocked` | mit Grund, z. B. „beide Module beanspruchen das globale Theme“ oder „Hotkey Super+J ist belegt durch …“ |
| `needs_decision` | mit Optionen, z. B. ein Modul abschalten, ein anderes wählen, ein erlaubter scoped Merge |
| `broken` | Datei fehlt, Hash falsch, Schema ungültig. Wird nie geladen. Der Start von Trinity läuft weiter. |

**Rangfolge (fest, Marketplace §6.2):**
1. Core-Invarianten: Sicherheit, Identitätskern, Datenschutz, Policy, Update und Integrität. Kein Beitrag kann sie berühren.
2. Nutzerkonfiguration: was der Nutzer eingeschaltet oder gewählt hat. Dazu gehören `appearance.accent`, `appearance.font_scale` und `appearance.contrast`. Sie stehen über jedem Theme.
3. Gewähltes Basis-Theme und Hauptprofil.
4. Additive und composable Beiträge nach ihrem Merge-Vertrag.

**Regeln:**
- Der Resolver sortiert alle Eingaben nach ID. Ein Test prüft alle Permutationen der Eingabe auf denselben Plan.
- Ein schon aktives Modul bleibt aktiv, weil das Nutzerkonfiguration ist. Ein neues Modul, das mit ihm kollidiert, wird `blocked` oder `needs_decision`.
- **Die ausdrückliche Wahl eines exklusiven Slots ist die Nutzerentscheidung.** Wählt der Nutzer im Panel „Aussehen“ ein anderes Theme, wechselt der Slot. Das ist kein Konflikt. Das vorherige Theme bleibt installiert.
- `replace` braucht `replaces`, eine Kompatibilitätsprüfung und eine Nutzerentscheidung. Das ersetzte Modul wird nicht gelöscht, sondern als ersetzt markiert. Core-Beiträge (`trinity.core.*`) sind nie ersetzbar.
- **Übergang für den Altbestand:** Gibt es beim ersten Start mit v2 schon zwei aktive Module mit Konflikt (z. B. zwei v1-Skills mit gleichem Stichwort), bleiben beide aktiv. Der Plan meldet „braucht Entscheidung“, und das Panel zeigt den Hinweis.
- Abhängigkeiten: SemVer-Bereiche werden vor der Aktivierung aufgelöst. Fehlende Abhängigkeit, Zyklus oder widersprüchlicher Bereich blockiert.

### 6. Lifecycle

Die Schritte folgen Marketplace §7. Die Zustände eines Pakets: `quarantined` → `verified` (Hash, Signatur, Struktur) → `planned` (Resolver-Plan) → `consented` (Installation) → `granted` (Berechtigungen, getrennte Zustimmung) → `staged` → `smoke_ok` → `registered` → `active`.

- Jeder Fehler führt zurück auf den letzten guten Zustand. Vor einer Aktivierung wird ein Snapshot über `backup.py` angelegt.
- Zustimmungen laufen über Server-Nonces mit Gegenzeichnung nach ADR 0006. Jede Zustimmung wird über `policy_engine.record` auditiert.
- Ein Update mit neuen Berechtigungen braucht eine neue Zustimmung.
- Deinstallation: Prozesse stoppen, Rechte widerrufen, Registrierung entfernen. `module_data/<id>/` wird nur nach Vorschau und Bestätigung gelöscht, sonst bleibt es liegen.
- Not-Aus: `stop_all` hält auch Modulprozesse an.
- Ein defektes Modul verhindert nie den Start. Es steht als `broken` in Health und im Panel.

### 7. Berechtigungen

Standard ist Deny. Jede Berechtigung hat einen Zweck, der dem Nutzer angezeigt wird. Installation und Freigabe sind getrennt. Freigaben stehen in `extensions.grants` als `{modul-id: {version, permissions, granted_at}}` und sind widerrufbar.

| Berechtigung | Scope | Prüfung im Tool Broker (ADR 0006) |
|---|---|---|
| `ui.theme`, `ui.layout`, `ui.navigation`, `ui.view` | keiner | deklarativ, keine Policy-Abfrage |
| `prompt.profile` | keiner | nur über `personality.*`, Core-Invarianten bleiben dominant |
| `intent.keywords` | keiner | nur über `chat.skill@1` |
| `model.local` | keiner | `model.local` (Stufe read) |
| `service.research`, `service.weather` | keiner | `model.call` (external), immer durch die Datenschleuse |
| `fs.read`, `fs.write` | Ordner unterhalb einer Freigabe in `file_access` | `file.open` (read), `file.write` (data_change) |
| `memory.read`, `memory.write` | ein Bereich, nie das ganze Gedächtnis | `memory.read` (read), `memory.write` (data_change) |
| `knowledge.read` | eine Quelle | `memory.read` (read) |
| `net.fetch` | Hosts aus `network` | neue Aktion `net.fetch` (external), durch die Datenschleuse |
| `hardware.microphone`, `hardware.camera` | keiner | neue Aktion `hardware.use` (tool_run) |
| `notify.user` | keiner | neue Aktion `notify.user` (task_write) |
| `process.spawn` | — | im ersten Marketplace immer abgelehnt |
| `provider.paid` | — | im ersten Marketplace immer abgelehnt |
| Zugriff auf Schlüssel, `settings.json`, fremde Module | — | nie vergebbar |

Seit Schritt 7 (Policy-Version `2026-11-29.1`) stehen die neuen Aktionen in `ACTION_LEVELS` der Policy Engine: `net.fetch` (external), `hardware.use` (tool_run), `notify.user` (task_write). Der Akteur eines Moduls heißt dort `module:<id>`. Fragt ein Modul eine unbekannte Aktion an, lehnt die Policy Engine ab (Regel `module.unknown_action`).

### 8. Nutzerkonfiguration (Regel 9)

Alles steht weiter unter `extensions.*` in `settings.json`:

| Schlüssel | Inhalt |
|---|---|
| `extensions.active` | unverändert `[{id, fingerprint}]` für Module aus `extensions/` |
| `extensions.bundled_off` | gebündelte Module, die der Nutzer abgeschaltet hat |
| `extensions.slots` | Wahl je exklusivem Slot, z. B. `{"ui.theme.global": "trinity.theme.titanium-copper"}` |
| `extensions.grants` | Freigaben nach Punkt 7 |
| `extensions.code_modules` | Schritt 9b: `true` erlaubt, freigegebene Code-Module über `module_run` zu starten. Standard `false`: kein Modulcode läuft. Installieren und Aktivieren gehen trotzdem |

**Theme-Brücke:** Shell und Display lesen ihr Theme über `appearance-main.js` aus `settings.appearance`. Der Module Manager schreibt die Tokens des gewählten Themes nach `settings.appearance`, und `sanitize()` prüft sie dort erneut. Geschrieben wird nur bei einer ausdrücklichen Wahl des Nutzers und einmal bei der Migration. Das ist idempotent. Beim Scan, beim Start und beim Auflösen wird nie geschrieben.

**Migration:** Eine bestehende Installation behält ihr wirksames Theme. Die Migration setzt `extensions.slots["ui.theme.global"]` auf das Modul zu `appearance.preset`. Neuinstallationen starten mit `trinity.theme.titanium-copper`. Die Einrichtungsparameter aus `einrichtung-verhalten` werden Parameter von `trinity.personality.standard`. Die Werte aus `einstellung-layout` werden Parameter von `trinity.layout.standard`. Die alten Erweiterungen bleiben in `.trash`, bis die Migration geprüft ist.

### 9. Vertrauen in `modules/`

Ein Hash im Manifest des Moduls selbst schützt nicht. Wer das Modul ändert, ändert auch das Manifest. Deshalb:

- `tools/make_setup.py` schreibt beim Bau `modules/index.json` mit `{modul-id: {version, manifest_sha256}}` und signiert die Datei mit dem vorhandenen Update-Schlüssel (`modules/index.json.sig`: Ed25519 über die rohen Bytes, base64; geprüft mit `updater.verify_bytes`). Ein Modul, das die Prüfung beim Laden nicht besteht, bricht den Bau ab.
- Beim Start prüft der Module Manager Signatur, Index und jedes Manifest. Das Manifest schützt über `files` die Nutzdaten. Eine Abweichung setzt das Modul auf `broken` und meldet es in Health. Ein Modul im Index ohne Ordner und ein Ordner ohne Indexeintrag sind ebenfalls `broken`.
- Gebündelte Module brauchen Manifest v2 und den Publisher `trinity`. Sie wirken ohne Freigabe. Der Nutzer kann sie abschalten (`extensions.bundled_off`), aber nicht löschen.
- In einem Entwickler-Checkout ohne `index.json.sig` laden gebündelte Module mit dem Hinweis „unsigniert (Entwicklung)“. Ein Setup ohne Signatur gibt es nicht: Fehlt die Signatur in einer Setup-Installation, sind alle gebündelten Module `broken`.
- `.gitattributes` setzt `modules/** -text`, damit git die geprüften Bytes nie umschreibt.
- Grenze: Ein Angreifer mit Schreibrechten als derselbe Windows-Nutzer kann auch den Code ändern. Die Prüfung schützt gegen Fehler, Selbstentwicklung und beschädigte Dateien, nicht gegen einen Angreifer mit vollen Nutzerrechten.

## Folgen

- `test_extensions.py` erwartet heute das stille Abschalten. Der Test wird in Schritt 4 auf „blockiert mit Grund“ umgestellt.
- `self_dev_orchestrator.py` (~270–410), `self_optimize.py:1890`, `updater.incompatible_here`, `main.py` (`extensions_get`, `extension_info`, `extension_activate`, `_extension_profile`) und `panel-extensions.js` lesen künftig den Resolver-Plan.
- Abgelehnt wurde eine freie Modul-Priorität: Sie würde „last write wins“ durch die Hintertür erlauben (§6.2).

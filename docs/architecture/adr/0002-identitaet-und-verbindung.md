# ADR 0002: Identität und Organisationsverbindung

- **Status:** Angenommen als Richtung (2026-11-17, Zieldatei v6.0 freigegeben, Entscheidungen unten). Gebaut wird nur mit eigenem Auftrag.
- **Zieldatei:** v6.0 16.1 bis 16.5, 24.1 Schritt 2, 24.2
- **Entscheidungen:** OE-10, OE-14 (entschieden 2026-11-17), siehe `docs/architecture/v6-abgleich.md`

## Kontext

Eine persönliche Instanz kann mit keiner, einer oder mehreren Organisationen verbunden sein. Jede Verbindung ist ein eigenes **Organization Connection Record** (16.1) mit Mitgliedschaft, Scopes, Datenklassen, Modell- und Tool-Endpunkten, Gültigkeit, Widerrufsstatus und Richtlinienversion. Ein Login oder eine Einladung allein gibt keinen Zugriff (16.1). Das Onboarding hat acht Schritte (16.2). Beim Trennen dürfen keine gültigen Organisations-Credentials in der persönlichen Instanz bleiben (16.5, 24.2).

## Ist-Stand im Code

- **Geräte-Kopplung** (`backend/services/trinity_connect.py`, Port 8766): eigene Geräte registrieren sich mit dem Master-Token. Geräte-Tokens liegen nur gehasht vor (`_hash_token`, Zeile 103), dazu Ratenbegrenzung (`RateLimiter`, Zeile 107). Das ist Vertrauen „Nutzer zu eigenem Gerät“, nicht „Nutzer zu Organisation“.
- **Dashboard-Anmeldung** (`backend/dashboard/auth.py`): PIN und WebAuthn für den Nutzer selbst.
- **Schlüssel** (`backend/services/keystore.py`): Windows-Anmeldeinformationen unter `Trinity/…` (Zeile 27), in `settings.json` steht nur `@keystore` (Zeile 26). Portable nutzt eine Passphrase (`PassphraseStore`, Zeile 90). Ein Eintrag fasst höchstens 2560 Byte (`_MAX_BLOB`, Zeile 29).
- Es gibt keine Organisation, keine Mitgliedschaft, keinen Identitätsanbieter und keinen Connection Record.

## Entscheidung (Vorschlag)

1. **Connection Record als Datei ohne Geheimnisse.** Die Datei heißt `connections/<connection_id>.json` und enthält alle Felder aus 16.1. Tokens stehen nie darin. Sie liegen im `keystore` unter `Trinity/org/<connection_id>/…`.

2. **Identität über den Identitätsanbieter der Organisation.** Die Anmeldung läuft über OpenID Connect (Authorization Code mit PKCE) im System-Browser. Trinity speichert nur das Refresh-Token im `keystore` und hat kein eigenes Passwort für Organisationen. Ist ein Token größer als 2560 Byte, wird es aufgeteilt oder nur verschlüsselt im Instanz-Ordner abgelegt (zu verifizieren beim ersten echten Anbieter).

3. **Signierter Record.** Die Organisation signiert Scopes, Datenklassen und Richtlinienversion. Trinity zeigt beim Koppeln den Fingerabdruck des Schlüssels und prüft danach jede neue Version dagegen. Eine erweiterte Version wird nicht still übernommen. Der Nutzer sieht den Unterschied und stimmt zu oder lehnt ab (16.2, letzter Absatz).

4. **Zustände** nach 16.5 und ein Vor-Zustand:

   | Zustand | Bedeutung |
   |---|---|
   | `pending` | Einladung angenommen, Prüfung nach 16.2 Schritt 1 bis 6 läuft, Work Endpoint aus |
   | `active` | aktiv |
   | `restricted` | eingeschränkt, z. B. weil eine neue Richtlinienversion auf Zustimmung wartet |
   | `paused` | pausiert durch Nutzer oder Organisation |
   | `revoked` | widerrufen |
   | `expired` | abgelaufen |

   Der Work Endpoint ist nur in `active` und `restricted` offen. In `restricted` gelten nur die Scopes der zuletzt zugestimmten Version.

5. **Mehrere Organisationen.** Jeder Record hat einen eigenen Work Context (ADR 0001). Eine Verbindung sieht nie die Daten einer anderen.

6. **Trennen und Offboarding** (16.5), in dieser Reihenfolge:
   1. Work Endpoint schließen. Neue Tasks werden abgewiesen.
   2. Laufende Tasks nach Regel pausieren und als Übergabe sichtbar machen.
   3. Alle `keystore`-Einträge unter `Trinity/org/<connection_id>/` löschen.
   4. Den Work Context Cache löschen.
   5. Den Record auf `revoked` setzen. Der Record bleibt als Nachweis ohne Tokens erhalten.

   Ein Test belegt 24.2: Nach dem Trennen gibt es keinen `keystore`-Eintrag dieser Verbindung mehr.

7. **Trinity Connect bleibt für eigene Geräte.** Organisationen bekommen einen eigenen Weg, weil das Vertrauensmodell ein anderes ist.

## Alternativen

- **Trinity Connect für Organisationen wiederverwenden:** Das prüft keine Identität. Das Master-Token zeigt außerdem in die falsche Richtung, denn Trinity gibt Zugang, statt ihn zu bekommen.
- **API-Schlüssel je Organisation, vom Nutzer eingefügt:** Das ist einfach, aber die Organisation kann nicht widerrufen, und die Identität ist nicht geprüft.
- **Client-Zertifikate (mTLS):** Das ist sicher, aber für private Nutzer zu schwer einzurichten. Es ist eine mögliche Ergänzung für Enterprise.
- **Gewählt:** OIDC beim Anbieter der Organisation, signierter Record, Tokens im `keystore`.

## Folgen

- OIDC braucht eine Client-Bibliothek. Das ist eine neue Abhängigkeit, die Stand und Lizenz prüfen muss (Zieldatei 5.6 Eigenbau vor Fremddienst, falls wieder aufgenommen).
- Es braucht eine Gegenstelle bei der Organisation (Organization Skeleton, 24.1 Schritt 6). Bis dahin kann nur ein Test-Anbieter mit `example.org` gegen die Abläufe laufen.
- `DATENSCHUTZ.md` braucht einen eigenen Teil zu Work, bevor eine echte Verbindung entsteht (1.0-Kriterium 11).

## Offene Punkte

- OE-10, entschieden 2026-11-17: OIDC über den Identitätsanbieter der Organisation, signierter Connection Record, Tokens im `keystore`. Gebaut wird erst mit einer Gegenstelle der Organisation.
- OE-14, entschieden 2026-11-17: Keine Interaktionspräferenz ist vorausgewählt.
- Wer laufende Tasks beim Offboarding übernimmt, legt die Organisation fest. Trinity zeigt nur an.

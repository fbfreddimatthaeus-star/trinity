# Dashboard per HTTPS erreichbar machen — Tailscale (Block B2)

**Status auf dieser Maschine (geprüft am 2026-09-12):** Tailscale ist NICHT installiert (`tailscale status` → `command not found`). Diese Anleitung ist für dich zum Selbst-Ausführen — Claude Code installiert nichts automatisch ohne deine Bestätigung.

## Warum überhaupt

WebAuthn (Fingerabdruck/Face ID) UND die echte Service-Worker-Offline-PWA brauchen einen "secure context" — HTTPS oder wörtlich `localhost`. Vom Handy aus über `http://trinity.local:8090`/die LAN-IP ist das NICHT gegeben (siehe STATUS.md Phase 10) — nur der PIN-Fallback funktioniert dort. Tailscale löst das, ohne dass Trinity selbst ein TLS-Zertifikat verwalten muss: Tailscale terminiert HTTPS selbst und reicht die Anfrage lokal an Trinity weiter.

## 1. Tailscale installieren

1. [tailscale.com/download](https://tailscale.com/download/windows) → Windows-Installer herunterladen und ausführen.
2. Nach der Installation: Tailscale-Icon im System Tray → Anmelden (Google/Microsoft/GitHub-Account, kostenloser "Personal"-Plan reicht).
3. Prüfen: `tailscale status` in einem Terminal — sollte deinen Gerätenamen und eine `100.x.x.x`-IP zeigen.
4. Dasselbe Tailscale-Konto auf deinem Handy einrichten (Tailscale-App aus dem jeweiligen App Store, gleicher Account) — das Handy muss im selben "Tailnet" sein, um Trinity zu erreichen.

## 2. HTTPS aktivieren (Tailscale Serve)

Trinity selbst ändert sich dafür NICHT — Tailscale proxied HTTPS→dein lokales `http://localhost:8090` von außen. Einmalig einrichten:

```powershell
tailscale serve https / http://localhost:8090
```

(Port `8090` durch deinen tatsächlichen `dashboard.port` aus `config/settings.json` ersetzen, falls abweichend.) Danach zeigt `tailscale serve status` die HTTPS-Adresse, etwa:

```
https://dein-pc-name.dein-tailnet.ts.net/
```

Das ist EXAKT die URL, die in `config/settings.json` unter `dashboard.tailscale_url` eingetragen werden muss (siehe Schritt 3) — nur `tailnet-name` kann sich zwischen Accounts unterscheiden.

**Nur im eigenen Tailnet erreichbar (empfohlen):** `tailscale serve` macht die Seite nur für Geräte in DEINEM Tailnet sichtbar (dein PC + dein Handy), nicht öffentlich im Internet. Für echte Öffentlichkeit gäbe es `tailscale funnel` — für ein persönliches Dashboard wie dieses hier nicht empfohlen und bewusst nicht dokumentiert.

## 3. Trinity konfigurieren

In `config/settings.json`:

```json
"dashboard": {
  "https_enabled": true,
  "tailscale_url": "https://dein-pc-name.dein-tailnet.ts.net"
}
```

Backend neu starten. `backend/dashboard/auth.py` erkennt das automatisch: WebAuthn nutzt dann diesen Hostnamen statt `localhost` als `rp_id`, und akzeptiert den echten HTTPS-Origin zusätzlich zu den bisherigen `http://localhost`-Origins — kein weiterer Code-Change nötig.

## 4. Testen

1. Am PC selbst: `https://dein-pc-name.dein-tailnet.ts.net` im Browser öffnen — sollte identisch zum bisherigen `http://localhost:8090` aussehen, jetzt aber mit gültigem HTTPS-Schloss-Symbol.
2. Vom Handy (Tailscale-App installiert + angemeldet, gleicher Account): dieselbe URL im Handy-Browser öffnen.
3. WebAuthn-Einrichtung durchklicken — der Fingerabdruck-Button sollte jetzt auch auf dem Handy erscheinen (vorher nur PIN).
4. PWA-Installation vom Handy-Browser-Menü — sollte jetzt der "echte" Install-Dialog mit funktionierendem Offline-Service-Worker sein, nicht nur eine einfache Verknüpfung.

## Bei Problemen

| Problem | Ursache |
|---|---|
| `tailscale serve` meldet Fehler | Tailscale-Client läuft nicht/nicht angemeldet — Tray-Icon prüfen |
| Handy erreicht die URL nicht | Handy nicht im selben Tailnet angemeldet, oder Tailscale-App im Hintergrund pausiert |
| WebAuthn-Button erscheint immer noch nicht | `dashboard.https_enabled` nicht auf `true`, oder `tailscale_url` weicht von der tatsächlichen `tailscale serve status`-Ausgabe ab (exakte Schreibweise inkl. `https://`) |
| Dashboard über `localhost` funktioniert nicht mehr | Sollte nicht passieren — `https_enabled` ergänzt nur zusätzliche Origins, ersetzt keine. Falls doch: `https_enabled` zurück auf `false` setzen, Backend neu starten |

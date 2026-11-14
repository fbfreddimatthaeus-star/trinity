"""
Trinity Connect — Beispiel-Client
=================================

Zeigt, wie sich ein Gerät oder eine App bei Trinity anmeldet, eine Nachricht
schickt und die Antwort empfängt. Läuft mit dem Python aus Trinitys venv:

    venv\\Scripts\\python.exe connect_example.py
    venv\\Scripts\\python.exe connect_example.py --text "Wie spät ist es?"
    venv\\Scripts\\python.exe connect_example.py --remove        # Gerät am Ende wieder abmelden

Voraussetzungen:
  1. Trinitys Backend läuft (start-trinity-backend.bat) — Trinity Connect
     startet automatisch auf Port 8766 (settings.json: trinity_connect.*).
  2. Der Master-Token. Auf DEMSELBEN PC liest das Skript ihn selbst aus
     config/settings.json. Von einem anderen Gerät aus: im HUD links auf
     "Connections" klicken -> "Master-Token" -> Kopieren, dann
         connect_example.py --host <IP-des-PCs> --master <TOKEN>
     (dafür muss trinity_connect.host in settings.json "0.0.0.0" sein —
     Standard ist "127.0.0.1", also nur dieser PC).

Ablauf:
  1. POST /connect/register  (mit Master-Token)  -> eigenes Geräte-Token
  2. WebSocket ws://.../connect/ws?token=...      -> "welcome"
  3. Nachricht über den WebSocket senden          -> {"type": "reply", ...}
  4. Dieselbe Frage einmal per REST: POST /connect/message
  5. Optional (--remove): DELETE /connect/devices/<id>

Das Geräte-Token gibt es genau EINMAL (Trinity speichert nur einen Hash).
Eine echte App würde es sicher ablegen und bei jedem Start wiederverwenden,
statt sich jedes Mal neu zu registrieren.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import requests
from websockets.sync.client import connect as ws_connect

PROJECT_ROOT = Path(__file__).resolve().parent


def find_master_token(cli_value: str | None) -> str:
    """Reihenfolge: --master, Umgebungsvariable TRINITY_MASTER_TOKEN, dann
    config/settings.json auf diesem PC (Feld trinity_connect_master_token)."""
    if cli_value:
        return cli_value
    if os.environ.get("TRINITY_MASTER_TOKEN"):
        return os.environ["TRINITY_MASTER_TOKEN"]
    settings_file = PROJECT_ROOT / "config" / "settings.json"
    try:
        token = json.loads(settings_file.read_text(encoding="utf-8-sig")).get("trinity_connect_master_token", "")
    except (OSError, json.JSONDecodeError):
        token = ""
    if token == "@keystore":
        # Seit 2026-11-07 liegt der Token geschützt (Windows-Anmeldeinformationsverwaltung bzw. keys.enc), in der Datei
        # steht nur der Verweis — vorher wurde "@keystore" selbst als Token geschickt und das Koppeln scheiterte
        sys.path.insert(0, str(PROJECT_ROOT))
        try:
            from backend.services import keystore

            token = keystore.resolve({"trinity_connect_master_token": token})["trinity_connect_master_token"]
        except Exception:  # noqa: BLE001 — ohne Speicher bleibt nur --master
            token = ""
    if not token:
        sys.exit("Kein Master-Token gefunden. Im HUD unter 'Connections' kopieren und mit --master übergeben.")
    return token


def main() -> None:
    # Windows-Konsolen (cp1252) können nicht jedes Zeichen einer Antwort darstellen —
    # lieber ein Ersatzzeichen als ein Absturz mitten in der Ausgabe.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="Trinity-Connect-Beispiel: verbinden, Nachricht senden, Antwort empfangen")
    parser.add_argument("--host", default="localhost", help="Rechner, auf dem Trinity läuft (Standard: localhost)")
    parser.add_argument("--port", type=int, default=8766, help="Trinity-Connect-Port (Standard: 8766)")
    parser.add_argument("--master", help="Master-Token (sonst aus config/settings.json)")
    parser.add_argument("--name", default="Beispiel-Gerät", help="Anzeigename im HUD")
    parser.add_argument("--text", default="Hallo Trinity, hier ist ein Test von Trinity Connect. Antworte bitte mit einem Satz.")
    parser.add_argument("--remove", action="store_true", help="Gerät am Ende wieder abmelden")
    args = parser.parse_args()

    base = f"http://{args.host}:{args.port}/connect"
    master = find_master_token(args.master)

    # 0) Läuft Trinity Connect überhaupt? (kein Token nötig)
    try:
        health = requests.get(f"{base}/health", timeout=5).json()
    except requests.RequestException as exc:
        sys.exit(f"Trinity Connect ist nicht erreichbar ({exc}). Läuft das Backend?")
    print(f"[OK] Trinity Connect läuft — {health.get('devices_online', 0)} Gerät(e) online")

    # 1) Registrieren — nur mit dem Master-Token möglich.
    r = requests.post(
        f"{base}/register",
        json={"name": args.name, "type": "script", "capabilities": ["chat", "notifications"]},
        headers={"Authorization": f"Bearer {master}"},
        timeout=10,
    )
    if r.status_code != 200:
        sys.exit(f"Registrierung fehlgeschlagen: {r.status_code} {r.text}")
    device = r.json()
    token = device["token"]  # nur jetzt sichtbar — eine echte App speichert es sicher
    print(f"[OK] Registriert als '{device['name']}' (device_id {device['device_id']})")

    # 2) + 3) WebSocket: verbinden, begrüßt werden, Frage stellen, Antwort lesen.
    # Trinity beantwortet die Nachricht über denselben Weg wie den Chat im HUD
    # (lokales Modell — das kann ein paar Sekunden dauern, beim Kaltstart länger).
    with ws_connect(f"ws://{args.host}:{args.port}/connect/ws?token={token}", open_timeout=10) as ws:
        welcome = json.loads(ws.recv(timeout=10))
        print(f"[OK] WebSocket verbunden: {welcome}")
        ws.send(json.dumps({"type": "message", "id": "frage-1", "text": args.text}))
        print(f"-> gesendet: {args.text}")
        while True:
            message = json.loads(ws.recv(timeout=180))
            if message.get("type") == "reply" and message.get("id") == "frage-1":
                print(f"<- Trinity: {message['text']}")
                break
            # Alles andere (z.B. Push-Nachrichten, die Trinity an alle Geräte schickt)
            print(f"  (Push) {message}")

    # 4) Dieselbe Schnittstelle per REST — praktisch für einfache Skripte/Webhooks.
    r = requests.post(
        f"{base}/message",
        json={"text": "Danke! Das war der REST-Weg."},
        headers={"Authorization": f"Bearer {token}"},
        timeout=180,
    )
    print(f"<- Trinity (REST): {r.json().get('reply')}")

    # 5) Optional wieder abmelden (sonst bleibt das Gerät im HUD sichtbar).
    if args.remove:
        r = requests.delete(f"{base}/devices/{device['device_id']}", headers={"Authorization": f"Bearer {master}"}, timeout=10)
        print("[OK] Gerät wieder abgemeldet" if r.ok else f"Abmelden fehlgeschlagen: {r.status_code}")
    else:
        print("Tipp: Das Gerät steht jetzt im HUD unter 'Connections' — dort kannst du es entfernen.")


if __name__ == "__main__":
    main()

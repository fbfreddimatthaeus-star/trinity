"""
mDNS-Registrierung für `http://trinity.local:8080` (Zieldatei 10.1.2).

Ehrlich (siehe STATUS.md): dieser Code registriert den Hostnamen serverseitig
über python-zeroconf und ist real gegen einen eigenen mDNS-Client auf
DERSELBEN Maschine verifiziert — ob ein ECHTES fremdes Gerät (Handy) im
selben Netz `trinity.local` tatsächlich auflöst, hängt zusätzlich von dessen
eigener mDNS-Unterstützung ab (bei iOS/macOS eingebaut, bei Android/Windows
je nach Gerät/Netzwerk unterschiedlich zuverlässig) und wurde nicht mit
einem zweiten physischen Gerät getestet. `http://localhost:8080` und
`http://<echte-LAN-IP>:8080` funktionieren davon unabhängig immer.

Kein Absturz falls Registrierung fehlschlägt (Regel 4/10, z.B. kein
Netzwerk, Port von einer Firewall blockiert) — das Dashboard bleibt über
localhost/IP trotzdem erreichbar.
"""
from __future__ import annotations

import logging
import socket

logger = logging.getLogger("trinity.dashboard.mdns")

HOSTNAME = "trinity.local."
SERVICE_TYPE = "_http._tcp.local."
SERVICE_NAME = f"Trinity.{SERVICE_TYPE}"


def _local_ip() -> str | None:
    """Ermittelt die tatsächliche LAN-IP dieser Maschine (nicht 127.0.0.1) —
    Standard-Trick: ein UDP-"Verbindung" zu einer öffentlichen Adresse
    öffnen (sendet nie wirklich ein Paket, siehe connect() bei UDP), dann
    die dafür vom Betriebssystem gewählte lokale Adresse auslesen."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError as exc:
        logger.warning("Lokale IP für mDNS konnte nicht ermittelt werden: %s", exc)
        return None


def register(port: int):
    """Gibt die Zeroconf-Instanz zurück (muss am Leben gehalten werden,
    sonst verschwindet die Registrierung) oder None bei jedem Fehler."""
    ip = _local_ip()
    if ip is None:
        return None
    try:
        from zeroconf import ServiceInfo, Zeroconf

        zc = Zeroconf()
        info = ServiceInfo(
            SERVICE_TYPE,
            SERVICE_NAME,
            port=port,
            server=HOSTNAME,
            parsed_addresses=[ip],
        )
        zc.register_service(info)
        logger.info("mDNS registriert: %s -> %s:%s (Service %s)", HOSTNAME, ip, port, SERVICE_NAME)
        return zc
    except Exception as exc:  # noqa: BLE001 — Regel 4/10: Dashboard bleibt über IP/localhost erreichbar
        logger.warning("mDNS-Registrierung fehlgeschlagen (%s) — trinity.local evtl. nicht erreichbar, "
                        "http://localhost:%s und die echte LAN-IP funktionieren trotzdem", exc, port)
        return None


def unregister(zc) -> None:
    if zc is None:
        return
    try:
        zc.close()
    except Exception as exc:  # noqa: BLE001
        logger.debug("mDNS-Deregistrierung übersprungen: %s", exc)

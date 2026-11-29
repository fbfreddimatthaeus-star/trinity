"""Ordner-Zähler: zählt Dateien und Unterordner im freigegebenen Ordner und meldet das Ergebnis.

Erstes First-Party-Code-Modul (Marketplace Schritt 9c). Läuft nur im Extension Host. Jeder Zugriff geht über den
Tool Broker (`api.call`), der Scope und Policy bei jedem Aufruf neu prüft. Das Modul liest keine Dateiinhalte.
"""


def run(api):
    if not api.scopes:
        return {"fehler": "Kein Ordner freigegeben."}
    listed = api.call("fs.list", {"path": api.scopes[0]})
    if not listed or not listed.get("ok"):
        return {"fehler": str((listed or {}).get("error") or "Ordner nicht lesbar.")[:200]}
    entries = listed["data"]["entries"]
    folders = sum(1 for entry in entries if entry["dir"])
    result = {"dateien": len(entries) - folders, "ordner": folders, "gekuerzt": bool(listed["data"]["truncated"])}
    api.call("notify.user", {"text": f"{result['dateien']} Dateien, {result['ordner']} Ordner"})
    return result

# Marketplace Lab

Status: IMPLEMENTIERT (Marketplace, Schritt 6, 2026-11-29). Grundlage:
Marketplace-Plan v1.1 §10, §11, §14.

Das Lab prüft Module so, wie ein Publisher sie liefert: als Zip im Eingang.
Die Pakete laufen durch den echten Module Manager, also durch Eingang,
Quarantäne, Prüfung, Rückfrage und Resolver.

## Dateien

| Datei | Inhalt |
| --- | --- |
| `katalog.py` | Startkatalog §14 Punkte 1 bis 6 und die bösartigen Pakete (Punkt 8), als reproduzierbare Bytes |
| `matrix.json` | Testmatrix §11.1 bis §11.4: je Zeile die Tests oder der Schritt, der sie prüft |
| `__main__.py` | Lauf über alle Tests der Matrix, schreibt `bericht.json` |
| `bericht.json` | Ergebnis des letzten Laufs: Datum, Zeilen, Testergebnisse, Prüfsummen der Pakete |

Die Tests stehen in `backend/tests/test_marketplace_lab.py`.

## Ausführen

```
venv\Scripts\python.exe -m tools.beta_scenarios.marketplace_lab
```

Der Lauf startet pytest. Die conftest leitet Settings, Module, Moduldaten und
das Audit in Wegwerf-Ordner um. Echte Settings, Gedächtnis, Vault und Schlüssel
bleiben unberührt. Es gibt kein Netz und kein Modell.

## Grenzen

- Punkt 7 (das erste Code-Modul) kommt in Schritt 9.
- Tool Broker und Extension Host (Schritt 7) sind PROTOTYP. Ihre Belege stehen in
  `backend/tests/test_tool_broker.py` und `backend/tests/test_module_host.py`, die
  Matrix verweist darauf. Netzwerksperre, Lesesperre für gewöhnliche Dateien und
  Trennung der Module fehlen noch (ADR 0007).
- Signatur-, Katalog- und Rollback-Fälle (§11.4) kommen mit der Pipeline in
  Schritt 8.
- Eine frische Windows-VM gibt es nicht. Ein Test auf einem Fremdgerät
  braucht den Nutzer.

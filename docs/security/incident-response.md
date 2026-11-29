# Vorfälle bei Modulen

Status: GEPLANT (Marketplace, Schritt 2, 2026-11-28). Grundlage:
Marketplace-Plan v1.1 §7 (Notfall), §8, §11.4.

## Was es schon gibt

| Mittel | Wo |
|---|---|
| Not-Aus für Agenten, Selbstentwicklung, Läufe und Code-Module | `main.py` `stop_all`, `resume_all` |
| Audit aller Policy-Entscheidungen | `logs/audit.jsonl` (`policy_engine.record`) |
| Health mit Zuständen und Gründen | `backend/services/health.py` |
| Backup vor riskanten Schritten | `backend/services/backup.py` |
| Signierte Updates mit Vorversion | `backend/services/updater.py` |

## Ablauf bei einem schlechten Modul

1. **Erkennen.** Quellen: Lab-Test, Health (`broken`), Meldung des Nutzers,
   Audit-Auffälligkeit.
2. **Lokal stoppen.** Der Nutzer schaltet das Modul im Panel aus, oder
   `stop_all` hält auch Modulprozesse an (ADR 0005 Punkt 6). Daten in
   `module_data/<id>/` bleiben.
3. **Sperren.** Der Bauende trägt die Version oder den Publisher in die
   Sperrliste in `targets` ein und signiert `snapshot` und `timestamp` neu
   (ADR 0008 Punkt 5). Clients halten die Version sofort an, informieren den
   Nutzer und blockieren neue Installationen.
4. **Sichere Version empfehlen.** `recommended` in `targets`. Das Panel bietet
   sie an. Sie wird nicht still installiert.
5. **Zurück zum letzten guten Stand.** Der Module Manager stellt den Snapshot
   vor der Aktivierung wieder her (ADR 0005 Punkt 6).
6. **Nachbereiten.** Befund mit Datum, Version, Ursache und Fix in STATUS.md.
   Fehlt ein Test für den Fall, kommt er ins Lab
   (`tools/beta_scenarios/marketplace_lab/`).

## Schlüssel kompromittiert

- **Online-Rolle (`targets`, `snapshot`, `timestamp`):** neuen Schlüssel
  erzeugen, neue `root.json` mit altem und neuem Root-Schlüssel signieren,
  alle Metadaten neu signieren. Der alte Schlüssel gilt ab der neuen
  Root-Version nicht mehr.
- **Root:** neue `root.json` kann nur mit dem alten Root signiert werden.
  Ist er verloren oder kompromittiert, kommt die neue `root.json` mit einem
  signierten Trinity-Update (Update-Schlüssel). Das ist der Grund, warum der
  Update-Schlüssel getrennt bleibt (ADR 0008 Punkt 1).
- **Update-Schlüssel:** liegt außerhalb dieses Dokuments. Er wird nie neu
  erzeugt, ohne dass der Nutzer es anweist.

## Meldeweg

Zum Start gibt es nur interne Publisher. Sicherheitsmeldungen gehen an den
Bauenden. Ein öffentlicher Meldeweg (`security_contact` im Manifest) ist
Voraussetzung für die Öffnung nach außen und braucht die Freigabe des Nutzers.

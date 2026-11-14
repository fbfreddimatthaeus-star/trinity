# Richtet die Windows-Aufgabe "Trinity Tagestest" ein (Nutzer-Auftrag 2026-10-27): taeglich 08:55, weckt den PC aus
# Standby/Ruhezustand (Wecktimer), startet run_tagestest.ps1 (wartet bis 09:00). Verpasst (PC aus) -> beim naechsten
# Start nachholen. Laeuft als angemeldeter Benutzer (nur wenn angemeldet: kein Passwort wird gespeichert).
# Entfernen: Unregister-ScheduledTask -TaskName "Trinity Tagestest" -Confirm:$false
# Bewusst nur ASCII (Windows PowerShell 5.1).
$script = Join-Path $PSScriptRoot "run_tagestest.ps1"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path
$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$script`"" -WorkingDirectory $repo
$trigger = New-ScheduledTaskTrigger -Daily -At "08:55"
$settings = New-ScheduledTaskSettingsSet -WakeToRun -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 6) -MultipleInstances IgnoreNew
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "Trinity Tagestest" -Action $action -Trigger $trigger -Settings $settings `
    -Principal $principal -Force `
    -Description "Claude Code testet Trinity taeglich, bewertet und setzt um (tools/beta_scenarios/linie_s/tagestest)." |
    Select-Object TaskName, State

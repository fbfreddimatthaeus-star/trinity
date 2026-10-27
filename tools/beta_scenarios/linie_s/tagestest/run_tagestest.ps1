# Tagestest (Nutzer-Auftrag 2026-10-27): die Windows-Aufgabe "Trinity Tagestest" weckt den PC um 08:55 und ruft dieses
# Skript auf; es wartet bis 09:00 und startet dann Claude Code ohne Fenster mit auftrag.md. Hoechstens einmal pro Tag
# (Sperrdatei im Privatordner). -Probe: nur pruefen, ob Claude im Kontext der Aufgabe startet (ein Satz, kein Test).
# Bewusst nur ASCII: Windows PowerShell 5.1 liest Skripte ohne BOM als ANSI.
param([switch]$Probe)

$ErrorActionPreference = "Continue"
$repo = (Resolve-Path (Join-Path $PSScriptRoot "..\..\..\..")).Path
$py = Join-Path $repo "venv\Scripts\python.exe"
$claude = Join-Path $env:USERPROFILE ".local\bin\claude.exe"
$today = Get-Date -Format "yyyy-MM-dd"
$private = Join-Path $env:USERPROFILE "trinity-benchmark-private\tagestest\$today"
New-Item -ItemType Directory -Force $private | Out-Null
$log = Join-Path $private $(if ($Probe) { "probe.log" } else { "lauf.log" })
function Write-Log($text) { "$(Get-Date -Format 'HH:mm:ss') $text" | Out-File -Append -Encoding utf8 $log }

# Waehrend des Laufs nicht wieder einschlafen (ein Wecktimer haelt den PC sonst nur ~2 Minuten wach)
Add-Type -Namespace TrinityTagestest -Name Power -MemberDefinition @'
[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint esFlags);
'@
[TrinityTagestest.Power]::SetThreadExecutionState([uint32]2147483649) | Out-Null   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED

if (-not $Probe) {
    $lock = Join-Path $private "gestartet.lock"
    if (Test-Path $lock) { Write-Log "heute schon gestartet - Ende"; exit 0 }
    New-Item -ItemType File $lock | Out-Null
    $start = (Get-Date).Date.AddHours(9)
    if ((Get-Date) -lt $start) {
        Write-Log "geweckt, warte bis 09:00"
        Start-Sleep -Seconds ([int][Math]::Ceiling(($start - (Get-Date)).TotalSeconds))
    }
}

Set-Location $repo
$env:PYTHONIOENCODING = "utf-8"
$wait = if ($Probe) { 0 } else { 120 }
$state = & $py -m tools.beta_scenarios.linie_s.tagestest.vorpruefung --warten $wait
$code = $LASTEXITCODE
Write-Log "Vorpruefung (Exit $code): $state"
if ($code -eq 1 -and -not $Probe) {
    & $py -m tools.beta_scenarios.linie_s.tagestest.melden --text "Tagestest $today ausgelassen: ein Spiel lief oder es war zu wenig Speicher frei (2 Stunden gewartet)." | Out-Null
    exit 1
}

if ($Probe) {
    $prompt = "Antworte nur mit dem Satz: Tagestest-Probe ok."
} else {
    $prompt = "Heute ist $today. Lies tools/beta_scenarios/linie_s/tagestest/auftrag.md und fuehre den Tagestest fuer heute genau danach aus. Ergebnis der Vorpruefung: $state"
}
# Keine freie Shell (Sicherheitspruefung 2026-10-27: der Lauf liest ungepruefte Modell-Antworten): nur die Befehle,
# die auftrag.md braucht - schwere Laeufe, Aufraeumen und Pruefsummen ueber laeufe.py, dazu git und Lesebefehle.
$allowed = @(
    "Read", "Edit", "Write", "Glob", "Grep", "TodoWrite",
    "Bash(./venv/Scripts/python.exe -m tools.beta_scenarios*)", "Bash(venv/Scripts/python.exe -m tools.beta_scenarios*)",
    "Bash(./venv/Scripts/python.exe -m pytest*)", "Bash(venv/Scripts/python.exe -m pytest*)",
    "Bash(./venv/Scripts/python.exe tools/beta_scenarios/scan_files.py*)",
    "Bash(venv/Scripts/python.exe tools/beta_scenarios/scan_files.py*)",
    "Bash(git status*)", "Bash(git diff*)", "Bash(git add *)", "Bash(git commit *)", "Bash(git log*)",
    "Bash(git grep *)", "Bash(git show *)", "Bash(git worktree list*)", "Bash(git branch --list*)",
    "Bash(git rev-parse *)", "Bash(git ls-files*)",
    "Bash(ls*)", "Bash(cat *)", "Bash(head *)", "Bash(tail *)", "Bash(wc *)", "Bash(date*)"
)
$denied = @(
    "Bash(git push --force*)", "Bash(git push -f*)", "Bash(git merge*)", "Bash(git reset --hard*)",
    "Bash(git branch -D*)", "Bash(git checkout main*)", "Bash(git rebase*)", "Bash(shutdown*)",
    "PowerShell(git push --force*)", "PowerShell(git push -f*)", "PowerShell(git merge*)",
    "PowerShell(git reset --hard*)", "PowerShell(git branch -D*)", "PowerShell(git checkout main*)",
    "PowerShell(git rebase*)", "PowerShell(Stop-Computer*)", "PowerShell(Restart-Computer*)",
    "Bash(./venv/Scripts/python.exe -m pip*)", "Bash(venv/Scripts/python.exe -m pip*)"
)
Write-Log "Claude startet"
& $claude -p $prompt --permission-mode acceptEdits --output-format text --allowedTools @allowed --disallowedTools @denied 2>&1 |
    Out-File -Append -Encoding utf8 $log
$code = $LASTEXITCODE
Write-Log "Claude beendet (Exit $code)"
if ($code -ne 0 -and -not $Probe) {
    & $py -m tools.beta_scenarios.linie_s.tagestest.melden --text "Tagestest ${today}: der Claude-Lauf endete mit einem Fehler (Exit $code). Das Log liegt im Privatordner unter tagestest\$today." | Out-Null
}
exit $code

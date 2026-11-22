; Trinity-Setup (Zieldatei 7.1 Kriterium 7). Nicht direkt kompilieren: tools\make_setup.py baut den Programmordner
; und ruft ISCC mit StageDir, OutputDir, OutputName, AppVersion und VersionInfo auf.
;
; Installation ohne Admin-Rechte nach %LOCALAPPDATA%\Programs\Trinity, Startmenü- und Desktop-Verknüpfung auf den
; Starter ohne Konsolenfenster (backend\launcher.py). settings.json, Logs, Gedächtnis und Schlüssel legt Trinity erst
; beim Start an; ein Update über dasselbe Setup lässt sie stehen. Die Deinstallation fragt, ob sie mit weg sollen;
; den Gedächtnis-Ordner (Vault) löscht sie nie.

#ifndef StageDir
  #error StageDir fehlt - bitte mit tools\make_setup.py bauen
#endif

[Setup]
AppId={{6E2B9C1E-5A7D-4B0F-9C3A-2D8E7F1A4B60}
AppName=Trinity
AppVersion={#AppVersion}
AppVerName=Trinity {#AppVersion}
AppPublisher=Trinity
VersionInfoVersion={#VersionInfo}
VersionInfoDescription=Trinity Setup
DefaultDirName={autopf}\Trinity
DefaultGroupName=Trinity
DisableProgramGroupPage=yes
DisableDirPage=auto
; Inno 6 blendet die Willkommensseite sonst aus — und mit ihr den Ollama-Hinweis aus WelcomeLabel2
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
SetupIconFile={#StageDir}\trinity.ico
UninstallDisplayIcon={app}\trinity.ico
UninstallDisplayName=Trinity
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
#ifdef Span
; GitHub-Release (make_setup.py --github): je Datei unter 2 GiB (2.147.483.648 Bytes). Fest gesetzt, weil "max" in
; Inno 6.7 keine Grenze unter 2 GiB mehr ist (Bau 16.11.: ein Teil mit 2,44 GB). Die Setup-Datei braucht die Teile
; Trinity-Setup-<Datum>-1.bin, -2.bin, ... im selben Ordner.
DiskSpanning=yes
DiskSliceSize=2000000000
#endif
ShowLanguageDialog=no
CloseApplications=no
ChangesEnvironment=yes

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Messages]
de.WelcomeLabel2=Dieses Programm installiert Trinity, deinen persönlichen KI-Assistenten, auf deinem Computer.%n%nTrinity läuft standardmäßig komplett auf deinem PC. Für das lokale KI-Modell braucht Trinity Ollama; der Einrichtungsassistent installiert es nach dem ersten Start auf Knopfdruck.%n%nAdmin-Rechte sind nicht nötig.

[Tasks]
Name: "desktopicon"; Description: "Symbol auf dem Desktop anlegen"; GroupDescription: "Zusätzliche Symbole:"
Name: "addtopath"; Description: "Befehl „trinity“ in jedem Terminal (Coding im Projektordner)"; GroupDescription: "Terminal:"
; 2026-11-11 (Nutzer-Entscheidung): optionale Pakete, nur kommerziell nutzbare Lizenzen — geladen während der Installation
Name: "opt_kokoro"; Description: "Englische kokoro-Stimme — natürlicher als die Standardstimme (ca. 350 MB, Apache-2.0)"; GroupDescription: "Optionale Pakete (werden während der Installation aus dem Internet geladen):"; Flags: unchecked
Name: "opt_video"; Description: "Video-Analyse über Einzelbilder (OpenCV, ca. 100 MB, Apache-2.0)"; GroupDescription: "Optionale Pakete (werden während der Installation aus dem Internet geladen):"; Flags: unchecked

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Trinity"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m backend.launcher"; WorkingDir: "{app}"; IconFilename: "{app}\trinity.ico"; Comment: "Trinity starten"
Name: "{autodesktop}\Trinity"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m backend.launcher"; WorkingDir: "{app}"; IconFilename: "{app}\trinity.ico"; Comment: "Trinity starten"; Tasks: desktopicon

[Registry]
; Benutzer-PATH: nur anhängen, wenn der Programmordner noch fehlt; die Deinstallation nimmt ihn wieder heraus
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Check: NeedsAddPath(ExpandConstant('{app}')); Tasks: addtopath

[Run]
; Befund A (2026-11-22, Nutzer-Freigabe): Programmdateien, die nur die vorige Version hatte, erst nach dem vollständigen
; Kopieren wegräumen — bricht das Setup vorher ab, bleibt die alte Version lauffähig (backend/services/setup_prune.py)
Filename: "{app}\python\python.exe"; Parameters: "-E -s -m backend.services.setup_prune"; WorkingDir: "{app}"; StatusMsg: "Räume alte Programmdateien auf …"; Flags: runhidden waituntilterminated
; -E -s: keine PYTHON*-Variablen und keine Benutzer-Pakete des PCs; scheitert der Download, läuft Trinity ohne das Paket
Filename: "{app}\python\python.exe"; Parameters: "-E -s -m backend.services.optional_packages install kokoro"; WorkingDir: "{app}"; StatusMsg: "Lade die englische kokoro-Stimme (ca. 350 MB) …"; Flags: runhidden waituntilterminated; Tasks: opt_kokoro
Filename: "{app}\python\python.exe"; Parameters: "-E -s -m backend.services.optional_packages install video"; WorkingDir: "{app}"; StatusMsg: "Lade die Video-Analyse (ca. 100 MB) …"; Flags: runhidden waituntilterminated; Tasks: opt_video
Filename: "{app}\python\pythonw.exe"; Parameters: "-m backend.launcher"; WorkingDir: "{app}"; Description: "Trinity jetzt starten"; Flags: postinstall nowait skipifsilent

[Code]
var
  DeleteData: Boolean;

function NeedsAddPath(Dir: String): Boolean;
var
  Current: String;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Current) then
    Result := True
  else
    Result := Pos(';' + Uppercase(Dir) + ';', ';' + Uppercase(Current) + ';') = 0;
end;

procedure RemoveFromPath(Dir: String);
var
  Current: String;
  At: Integer;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Current) then
    exit;
  Current := ';' + Current + ';';
  At := Pos(';' + Uppercase(Dir) + ';', Uppercase(Current));
  if At = 0 then
    exit;
  Delete(Current, At, Length(Dir) + 1);
  Current := Copy(Current, 2, Length(Current) - 2);
  RegWriteExpandStringValue(HKEY_CURRENT_USER, 'Environment', 'Path', Current);
end;

{ Alle Prozesse aus dem Programmordner beenden (Backend, Supervisor, Oberfläche), damit Dateien frei werden. }
procedure StopTrinity(AppDir: String);
var
  Dir, Cmd: String;
  Code: Integer;
begin
  Dir := AddBackslash(AppDir);
  StringChangeEx(Dir, '''', '''''', True);
  Cmd := '-NoProfile -NonInteractive -Command "$r=''' + Dir + '''; Get-CimInstance Win32_Process | ' +
         'Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($r, [StringComparison]::OrdinalIgnoreCase) ' +
         '-and $_.Name -notlike ''unins*'' } | ' +   { nie den Deinstaller selbst: er meldete sonst Exit-Code -1 }
         'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"';
  Exec('powershell.exe', Cmd, '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  { Merkzettel von git_tools.mark_own_changes: eigene Kern-Änderungen aus dem Entwicklermodus. Still gilt Ja —
    der Updater in Trinity hat dann schon gewarnt. }
  if FileExists(ExpandConstant('{app}\config\own_core_changes.txt')) and
     (SuppressibleMsgBox('Diese Installation enthält eigene Änderungen aus dem Entwicklermodus. Das Update ' +
        'überschreibt sie (im lokalen Git-Verlauf bleiben sie erhalten).' + #13#10#13#10 + 'Trotzdem fortfahren?',
        mbConfirmation, MB_YESNO, IDYES) = IDNO) then
  begin
    Result := 'Update abgebrochen. Deine eigenen Änderungen sind unverändert.';
    exit;
  end;
  StopTrinity(ExpandConstant('{app}'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Code: Integer;
  AppDir: String;
begin
  AppDir := ExpandConstant('{app}');
  if CurUninstallStep = usUninstall then
  begin
    StopTrinity(AppDir);
    { /DELETEDATA=1 beantwortet die Frage für die stille Deinstallation mit Ja (sonst gilt still: Nein) }
    DeleteData := (ExpandConstant('{param:DELETEDATA|0}') = '1') or (SuppressibleMsgBox('Auch die Einstellungen, die geschützten Schlüssel, die Erweiterungen und die Logs ' +
      'dieser Installation löschen?' + #13#10#13#10 + 'Nein behält sie für eine spätere Installation. ' +
      'Dein Gedächtnis-Ordner (Vault) bleibt in jedem Fall erhalten.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES);
    if DeleteData then
      { nur die Einträge dieser Installation (keystore._PerInstallation), nie die Wallet-Wörter }
      Exec(AppDir + '\python\python.exe', '-m backend.services.keystore purge', AppDir, SW_HIDE,
           ewWaitUntilTerminated, Code);
  end;
  if CurUninstallStep = usPostUninstall then
  begin
    RemoveFromPath(AppDir);
    { was Trinity beim Laufen im Programm angelegt hat (__pycache__, Modelle, Browser) }
    DelTree(AppDir + '\backend', True, True, True);
    DelTree(AppDir + '\python', True, True, True);
    DelTree(AppDir + '\electron', True, True, True);
    DelTree(AppDir + '\tools', True, True, True);
    DelTree(AppDir + '\.tts_models', True, True, True);
    DelTree(AppDir + '\.hf_cache', True, True, True);
    DelTree(AppDir + '\ms-playwright', True, True, True);
    DelTree(AppDir + '\git', True, True, True);         { auf Knopfdruck geladenes MinGit (git_tools.py) }
    if DeleteData then
    begin
      { Git markiert seine Objekte schreibgeschützt — ohne attrib bliebe .git der Selbstentwicklung liegen }
      Exec(ExpandConstant('{sys}\attrib.exe'), '-r "' + AppDir + '\*" /s /d', '', SW_HIDE, ewWaitUntilTerminated, Code);
      DelTree(AppDir, True, True, True);
    end;
  end;
  { Probe 12.11.: nach „Nutzerdaten löschen“ blieb der leere Programmordner stehen }
  if (CurUninstallStep = usDone) and DeleteData then
    RemoveDir(AppDir);
end;

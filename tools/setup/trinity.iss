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
ShowLanguageDialog=no
CloseApplications=no

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Messages]
de.WelcomeLabel2=Dieses Programm installiert Trinity, deinen persönlichen KI-Assistenten, auf deinem Computer.%n%nTrinity läuft standardmäßig komplett auf deinem PC. Für das lokale KI-Modell braucht Trinity Ollama; der Einrichtungsassistent installiert es nach dem ersten Start auf Knopfdruck.%n%nAdmin-Rechte sind nicht nötig.

[Tasks]
Name: "desktopicon"; Description: "Symbol auf dem Desktop anlegen"; GroupDescription: "Zusätzliche Symbole:"

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Trinity"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m backend.launcher"; WorkingDir: "{app}"; IconFilename: "{app}\trinity.ico"; Comment: "Trinity starten"
Name: "{autodesktop}\Trinity"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m backend.launcher"; WorkingDir: "{app}"; IconFilename: "{app}\trinity.ico"; Comment: "Trinity starten"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m backend.launcher"; WorkingDir: "{app}"; Description: "Trinity jetzt starten"; Flags: postinstall nowait skipifsilent

[Code]
var
  DeleteData: Boolean;

{ Alle Prozesse aus dem Programmordner beenden (Backend, Supervisor, Oberfläche), damit Dateien frei werden. }
procedure StopTrinity(AppDir: String);
var
  Dir, Cmd: String;
  Code: Integer;
begin
  Dir := AddBackslash(AppDir);
  StringChangeEx(Dir, '''', '''''', True);
  Cmd := '-NoProfile -NonInteractive -Command "$r=''' + Dir + '''; Get-CimInstance Win32_Process | ' +
         'Where-Object { $_.ExecutablePath -and $_.ExecutablePath.StartsWith($r, [StringComparison]::OrdinalIgnoreCase) } | ' +
         'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"';
  Exec('powershell.exe', Cmd, '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopTrinity(ExpandConstant('{app}'));
  Result := '';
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
    DeleteData := SuppressibleMsgBox('Auch die Einstellungen, die geschützten Schlüssel, die Erweiterungen und die Logs ' +
      'dieser Installation löschen?' + #13#10#13#10 + 'Nein behält sie für eine spätere Installation. ' +
      'Dein Gedächtnis-Ordner (Vault) bleibt in jedem Fall erhalten.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
    if DeleteData then
      { nur die Einträge dieser Installation (keystore._PerInstallation), nie die Wallet-Wörter }
      Exec(AppDir + '\python\python.exe', '-m backend.services.keystore purge', AppDir, SW_HIDE,
           ewWaitUntilTerminated, Code);
  end;
  if CurUninstallStep = usPostUninstall then
  begin
    { was Trinity beim Laufen im Programm angelegt hat (__pycache__, Modelle, Browser) }
    DelTree(AppDir + '\backend', True, True, True);
    DelTree(AppDir + '\python', True, True, True);
    DelTree(AppDir + '\electron', True, True, True);
    DelTree(AppDir + '\tools', True, True, True);
    DelTree(AppDir + '\.tts_models', True, True, True);
    DelTree(AppDir + '\.hf_cache', True, True, True);
    DelTree(AppDir + '\ms-playwright', True, True, True);
    if DeleteData then
      DelTree(AppDir, True, True, True);
  end;
end;

; Inno Setup: iscc /DVersion=1.0.0 packaging\windows.iss
; /DName=... builds a copy that does not touch the real one, to try install and uninstall
#ifndef Name
  #define Name "Jarvis"
#endif
#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
AppId={#Name}AI
AppName={#Name}
AppVersion={#Version}
DefaultDirName={autopf}\{#Name}
DefaultGroupName={#Name}
DisableProgramGroupPage=no
AllowNoIcons=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Jarvis-{#Version}-windows-setup
SetupIconFile=..\build\jarvis.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked
Name: "startup"; Description: "{cm:AutoStartProgram,Jarvis}"

[Files]
Source: "..\dist\Jarvis\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\{#Name}"; Filename: "{app}\Jarvis.exe"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\Jarvis.exe"; Tasks: desktopicon
Name: "{userstartup}\{#Name}"; Filename: "{app}\Jarvis.exe"; Tasks: startup

[Run]
; after an update applied from the app, which runs this setup silently
Filename: "{app}\Jarvis.exe"; Flags: nowait; Check: Relaunch
Filename: "{app}\Jarvis.exe"; Description: "{cm:LaunchProgram,Jarvis}"; Flags: nowait postinstall skipifsilent

[Code]
function Relaunch: Boolean;
begin
  Result := Pos('/RELAUNCH', Uppercase(GetCmdTail)) > 0;
end;

[UninstallRun]
; a running Jarvis would keep its files locked
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM Jarvis.exe"; Flags: runhidden; RunOnceId: "stop"
; logs, chats and Windows records that belong to Jarvis but are outside its folders (jarvis/remove.py)
Filename: "{app}\Jarvis.exe"; Parameters: "--remove-traces"; Flags: runhidden; RunOnceId: "traces"
; the API key, if one was saved in Windows Credential Manager
Filename: "{sys}\cmdkey.exe"; Parameters: "/delete:{#Name}"; Flags: runhidden; RunOnceId: "key"

[UninstallDelete]
; everything downloaded or saved: models, voices, private Claude Code, settings, caches
Type: filesandordirs; Name: "{userappdata}\{#Name}"
Type: files; Name: "{%TEMP}\jarvis-voice.wav"

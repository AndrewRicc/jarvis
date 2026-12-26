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

[CustomMessages]
en.RevokeSignIn=Jarvis has signed out of Claude and its data has been deleted.%n%nTo make sure that sign-in no longer works, also revoke it on claude.ai: Settings > Account, or Settings > Claude Code. It may look like any other Claude Code: check the date.
it.RevokeSignIn=Jarvis si è disconnesso da Claude e i suoi dati sono stati eliminati.%n%nPer essere certi che quell'accesso non funzioni più, va revocato anche su claude.ai: Settings > Account, oppure Settings > Claude Code. Può comparire come un normale Claude Code: controllare la data.
es.RevokeSignIn=Jarvis ha cerrado la sesión de Claude y se han borrado sus datos.%n%nPara asegurarse de que esa sesión ya no funcione, revóquela también en claude.ai: Settings > Account, o Settings > Claude Code. Puede aparecer como cualquier otro Claude Code: compruebe la fecha.
fr.RevokeSignIn=Jarvis s'est déconnecté de Claude et ses données ont été supprimées.%n%nPour être sûr que cette connexion ne fonctionne plus, révoquez-la aussi sur claude.ai : Settings > Account, ou Settings > Claude Code. Elle peut apparaître comme un Claude Code ordinaire : vérifiez la date.
de.RevokeSignIn=Jarvis hat sich von Claude abgemeldet und seine Daten wurden gelöscht.%n%nDamit diese Anmeldung sicher nicht mehr funktioniert, widerrufen Sie sie auch auf claude.ai: Settings > Account oder Settings > Claude Code. Sie kann wie jedes andere Claude Code aussehen: Achten Sie auf das Datum.
pt.RevokeSignIn=O Jarvis saiu do Claude e os seus dados foram excluídos.%n%nPara garantir que esse login não funcione mais, revogue-o também em claude.ai: Settings > Account ou Settings > Claude Code. Ele pode aparecer como qualquer outro Claude Code: confira a data.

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

var
  HadClaude: Boolean;
  Folder: String;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    HadClaude := DirExists(ExpandConstant('{userappdata}\{#Name}\claude-home'));
    Folder := ExpandConstant('{app}');
  end
  else if (CurUninstallStep = usPostUninstall) and HadClaude and not UninstallSilent then
    MsgBox(CustomMessage('RevokeSignIn'), mbInformation, MB_OK);
end;

procedure DeinitializeUninstall();
begin
  { Windows notes Jarvis once more just after it has closed, too late for --remove-traces }
  if Folder <> '' then
    RegDeleteValue(HKEY_CURRENT_USER, 'Software\Microsoft\Windows\CurrentVersion\Search\JumplistData', Folder + '\Jarvis.exe');
end;

[UninstallRun]
; a running Jarvis would keep its files locked
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM Jarvis.exe"; Flags: runhidden; RunOnceId: "stop"
; signs Jarvis out of Claude, then clears its logs and Windows records outside its folders (jarvis/remove.py)
Filename: "{app}\Jarvis.exe"; Parameters: "--remove-traces"; Flags: runhidden; RunOnceId: "traces"
; the API key, if one was saved in Windows Credential Manager
Filename: "{sys}\cmdkey.exe"; Parameters: "/delete:{#Name}"; Flags: runhidden; RunOnceId: "key"

[UninstallDelete]
; everything downloaded or saved: models, voices, private Claude Code, settings, caches
Type: filesandordirs; Name: "{userappdata}\{#Name}"
Type: files; Name: "{%TEMP}\jarvis-voice.wav"

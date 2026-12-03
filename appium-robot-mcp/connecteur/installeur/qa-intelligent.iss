; Installeur QA Intelligent (connecteur + atelier) pour un poste Windows.
; Compilé par « python connecteur/paquet.py ... --exe » (ISCC /DVersion=... /DSource=dist\QA-Intelligent-<version>).
;
; - Sans droits administrateur : tout va dans le compte de l'utilisateur.
;     programme : %LOCALAPPDATA%\QA Intelligent (python\, programme\, lanceurs ; remplacés à chaque mise à jour)
;     travail   : Workspace-QA, choisi dans l'assistant (défaut %USERPROFILE%\Workspace-QA, hors de Documents / OneDrive)
; - À la fin : Workspace-QA préparé (CLAUDE.md, .mcp.json) puis, si la case reste cochée, l'assistant « Préparer le poste ».
; - Silencieux : QA-Intelligent-Setup.exe /VERYSILENT /WORKSPACE="D:\Workspace-QA" /TASKS=""
; - Désinstaller retire le programme ; Workspace-QA (le travail) et les réglages du poste sont gardés.

#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef Source
  #define Source "..\..\dist\QA-Intelligent-" + Version
#endif

[Setup]
AppId={{6F1C3A52-8E4B-4C1D-9B7A-2F5E0C9D4A11}
AppName=QA Intelligent
AppVersion={#Version}
AppVerName=QA Intelligent {#Version}
AppPublisher=QA Intelligent
DefaultDirName={localappdata}\QA Intelligent
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\..\dist
OutputBaseFilename=QA-Intelligent-Setup-{#Version}
SetupIconFile=qa-intelligent.ico
UninstallDisplayIcon={app}\qa-intelligent.ico
UninstallDisplayName=QA Intelligent
WizardStyle=modern
WizardSmallImageFile=assistant-petit.bmp
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "bureau"; Description: "Raccourcis sur le Bureau"; GroupDescription: "Raccourcis :"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "qa-intelligent.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\QA Intelligent\Démarrer le connecteur"; Filename: "{app}\Demarrer-connecteur.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\qa-intelligent.ico"
Name: "{userprograms}\QA Intelligent\Appairer le poste"; Filename: "{app}\Appairer.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\qa-intelligent.ico"
Name: "{userprograms}\QA Intelligent\Préparer le poste"; Filename: "{app}\Preparer-le-poste.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\qa-intelligent.ico"
Name: "{userprograms}\QA Intelligent\Claude dans Workspace-QA"; Filename: "{app}\Claude-Workspace-QA.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\qa-intelligent.ico"
Name: "{userprograms}\QA Intelligent\Workspace-QA"; Filename: "{code:Workspace}"
Name: "{userprograms}\QA Intelligent\Désinstaller QA Intelligent"; Filename: "{uninstallexe}"
Name: "{userdesktop}\QA Intelligent - connecteur"; Filename: "{app}\Demarrer-connecteur.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\qa-intelligent.ico"; Tasks: bureau
Name: "{userdesktop}\Claude dans Workspace-QA"; Filename: "{app}\Claude-Workspace-QA.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\qa-intelligent.ico"; Tasks: bureau

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-m connecteur preparer --workspace ""{code:Workspace}"""; WorkingDir: "{app}"; Flags: runhidden; StatusMsg: "Préparation de Workspace-QA…"
Filename: "{app}\Preparer-le-poste.cmd"; WorkingDir: "{app}"; Description: "Ouvrir l'assistant « Préparer le poste » (Node, Appium, Java, Claude Code…)"; Flags: postinstall nowait skipifsilent shellexec

[UninstallDelete]
; caches Python écrits pendant l'utilisation (le travail, dans Workspace-QA, n'est jamais touché)
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\programme"

[Code]
var
  PageWorkspace: TInputDirWizardPage;

procedure InitializeWizard;
begin
  PageWorkspace := CreateInputDirPage(wpSelectTasks,
    'Dossier de travail (Workspace-QA)',
    'Où ranger les projets de test ?',
    'Workspace-QA contient le travail : les projets, leur dossier Automatisation (tests, resources, data) et les ' +
    'règles pour Claude. Claude Code sera ouvert dans ce dossier.' + #13#10#13#10 +
    'Conseil : éviter un dossier synchronisé par OneDrive (Documents, Bureau) : le patrimoine Xray et les données de ' +
    'test restent sur ce poste.',
    False, '');
  PageWorkspace.Add('');
  // mise à jour : le dossier choisi la première fois est repris
  // /WORKSPACE=<dossier> en ligne de commande (installation silencieuse par le service informatique)
  PageWorkspace.Values[0] := ExpandConstant('{param:WORKSPACE|' +
    GetPreviousData('Workspace', ExpandConstant('{%USERPROFILE}\Workspace-QA')) + '}');
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'Workspace', PageWorkspace.Values[0]);
end;

function Workspace(Param: String): String;
begin
  Result := PageWorkspace.Values[0];
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = PageWorkspace.ID) and (Trim(PageWorkspace.Values[0]) = '') then
  begin
    MsgBox('Choisir un dossier pour Workspace-QA.', mbError, MB_OK);
    Result := False;
  end;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := 'Programme :' + NewLine + Space + ExpandConstant('{app}') + NewLine + NewLine +
            'Workspace-QA (le travail) :' + NewLine + Space + PageWorkspace.Values[0] + NewLine;
  if MemoTasksInfo <> '' then
    Result := Result + NewLine + MemoTasksInfo;
end;

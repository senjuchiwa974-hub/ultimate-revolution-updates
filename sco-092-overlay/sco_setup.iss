; Compile with /DPayload=<verified portable folder> /DDestination=<output folder>.
[Setup]
AppId={{E59AC129-9D8F-4F62-B6EF-F342EF582AF7}
AppName=SCO KOTO EDITION
AppVersion=0.9.3
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
DefaultDirName={localappdata}\Programs\SCO KOTO EDITION
DefaultGroupName=SCO KOTO EDITION
DisableProgramGroupPage=yes
OutputDir={#Destination}
OutputBaseFilename=SCO-KOTO-EDITION-0.9.3-Setup
SetupIconFile=assets\sco.ico
UninstallDisplayIcon={app}\SCO KOTO EDITION.exe
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; Flags: unchecked

[Files]
Source: "assets\fonts\ReggaeOne-Regular.ttf"; Flags: dontcopy
Source: "{#Payload}\SCO KOTO EDITION.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Payload}\versions\*"; DestDir: "{app}\versions"; Flags: ignoreversion recursesubdirs
Source: "{#Payload}\*.txt"; DestDir: "{app}"; Flags: ignoreversion

Source: "{#Payload}\active.json"; DestDir: "{app}"; Flags: ignoreversion; Check: ActivateBundled

[Icons]
Name: "{group}\SCO KOTO EDITION"; Filename: "{app}\SCO KOTO EDITION.exe"; WorkingDir: "{app}"
Name: "{userdesktop}\SCO KOTO EDITION"; Filename: "{app}\SCO KOTO EDITION.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Code]
var
  GamePage: TInputFileWizardPage;

function AddFontResourceEx(lpFileName: String; fl: DWORD; pdv: Integer): Integer;
  external 'AddFontResourceExW@gdi32.dll stdcall';

procedure InitializeWizard;
var
  Dir: String;
begin
  ExtractTemporaryFile('ReggaeOne-Regular.ttf');
  if AddFontResourceEx(ExpandConstant('{tmp}\ReggaeOne-Regular.ttf'), 16, 0) > 0 then WizardForm.Font.Name := 'Reggae One';
  GamePage := CreateInputFilePage(wpWelcome, 'Storm Connections', 'Sélectionne le fichier original du jeu.', 'Choisis NSUNSC.exe dans le dossier du jeu installé par Steam.');
  GamePage.Add('Exécutable du jeu', 'Storm Connections|NSUNSC.exe', '.exe');
  if not RegQueryStringValue(HKLM32, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 1020790', 'InstallLocation', Dir) then
    RegQueryStringValue(HKLM64, 'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 1020790', 'InstallLocation', Dir);
  GamePage.Values[0] := ExpandConstant('{param:GAMEEXE|' + AddBackslash(Dir) + 'NSUNSC.exe}');
end;

function ValidateGame: String;
var
  FileName: String;
begin
  Result := 'Sélectionne le fichier NSUNSC.exe original de Storm Connections.';
  FileName := GamePage.Values[0];
  if (CompareText(ExtractFileName(FileName), 'NSUNSC.exe') <> 0) or not FileExists(FileName) then Exit;
  Result := 'Cette version du jeu ne correspond pas à la version Steam prise en charge.';
  if CompareText(GetSHA256OfFile(FileName), 'cecf0405b5ac00b9b9c95e8ff594bde5f8543413b6308f74991c701218b20d1e') = 0 then Result := '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Problem: String;
begin
  Result := True;
  if CurPageID = GamePage.ID then begin
    Problem := ValidateGame();
    Result := Problem = '';
    if not Result then MsgBox(Problem, mbError, MB_OK);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := ValidateGame();
end;

function ActivateBundled: Boolean;
var
  Path: String;
  Data: AnsiString;
begin
  Path := ExpandConstant('{app}\active.json');
  Result := not FileExists(Path);
  if not Result and LoadStringFromFile(Path, Data) then
    Result := (Pos('"highest_sequence":1,', String(Data)) > 0) or
              (Pos('"highest_sequence":2,', String(Data)) > 0) or
              (Pos('"highest_sequence":3,', String(Data)) > 0) or
              (Pos('"highest_sequence":4,', String(Data)) > 0) or
              (Pos('"highest_sequence":5,', String(Data)) > 0) or
              (Pos('"highest_sequence":6,', String(Data)) > 0) or
              (Pos('"highest_sequence":7,', String(Data)) > 0) or
              (Pos('"highest_sequence":8,', String(Data)) > 0);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Lines: TArrayOfString;
  Dir: String;
begin
  if CurStep = ssPostInstall then begin
    Dir := ExpandConstant('{app}\user');
    ForceDirectories(Dir);
    SetArrayLength(Lines, 1);
    Lines[0] := GamePage.Values[0];
    if not SaveStringsToUTF8File(AddBackslash(Dir) + 'game-path.txt', Lines, False) then
      RaiseException('Impossible de conserver le chemin du jeu.');
  end;
end;


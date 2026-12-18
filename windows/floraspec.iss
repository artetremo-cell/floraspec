; FloraSpec – Windows-Installer (Inno Setup 6)
; Gebaut von windows/bauen.ps1 (lokal oder automatisch auf GitHub, siehe .github/workflows/windows.yml):
;   ISCC.exe /DVersion=1.0.0 /DQuelle=<build\app> /O<Ausgabeordner> windows\floraspec.iss
; build\app enthält floraspec.py & Co. und unter python\ ein eingebettetes Python mit Pillow, cryptography, esptool.
; Die Daten (Einstellungen, Fotos, Messwerte) liegen nicht im Programmordner, sondern in
; %LOCALAPPDATA%\FloraSpec – Updates und Deinstallation lassen sie in Ruhe (außer man will es).

#ifndef Version
  #define Version "0.0.0"
#endif
#ifndef VersionNum
  #define VersionNum "0.0.0"
#endif
#ifndef Quelle
  #define Quelle "..\build\app"
#endif

[Setup]
AppId={{8992C611-752B-49A1-8044-D670EC438AD0}
AppName=FloraSpec
AppVersion={#Version}
AppVerName=FloraSpec {#Version}
AppPublisher=yingasamo
AppPublisherURL=https://github.com/artetremo-cell/floraspec
AppSupportURL=https://github.com/artetremo-cell/floraspec/issues
AppUpdatesURL=https://github.com/artetremo-cell/floraspec/releases
; Ohne Admin-Rechte für den eigenen Benutzer (AppData\Local\Programs) – auf Wunsch für alle (Programme)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\FloraSpec
DefaultGroupName=FloraSpec
UsePreviousGroup=no
DisableDirPage=no
DisableProgramGroupPage=yes
ShowLanguageDialog=yes
UsePreviousLanguage=no
LicenseFile=..\LICENSE.md
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\icon.ico
UninstallDisplayName=FloraSpec
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
OutputBaseFilename=FloraSpec-Setup-{#Version}
VersionInfoVersion={#VersionNum}
VersionInfoProductName=FloraSpec

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
de.AufgabeDesktop=Verknüpfung auf dem Desktop
de.AufgabeAutostart=FloraSpec bei der Anmeldung automatisch starten (empfohlen – sonst macht FloraSpec keine Fotos)
de.Zusaetzlich=Zusätzlich:
de.Beenden=FloraSpec beenden
de.Datenordner=FloraSpec-Datenordner
de.AufgabeZertifikat=FloraSpec-Zertifikat eintragen (keine Browser-Warnung; Windows fragt einmal nach)
de.Zertifikat=FloraSpec – Zertifikat eintragen (keine Browser-Warnung)
de.Zuruecksetzen=FloraSpec – Zugang zurücksetzen (Passwort vergessen)
de.Starten=FloraSpec jetzt starten
de.DatenLoeschen=Sollen auch alle Daten von FloraSpec gelöscht werden?%n%nEinstellungen, Zugang, Messwerte, Messbilder, Durchgänge und Tagebuch in:%n%1%n%nDie Tagesfotos im Bilder-Ordner bleiben in jedem Fall erhalten.%n%nNein = Daten behalten (z. B. für eine spätere Neuinstallation).
en.AufgabeDesktop=Desktop shortcut
en.AufgabeAutostart=Start FloraSpec automatically when you sign in (recommended – otherwise FloraSpec takes no photos)
en.Zusaetzlich=Additional:
en.Beenden=Stop FloraSpec
en.Datenordner=FloraSpec data folder
en.AufgabeZertifikat=Install FloraSpec's certificate (no browser warning; Windows asks once)
en.Zertifikat=FloraSpec – install certificate (no browser warning)
en.Zuruecksetzen=FloraSpec – reset login (forgot password)
en.Starten=Start FloraSpec now
en.DatenLoeschen=Also delete all FloraSpec data?%n%nSettings, login, measurements, working photos, cycles and diary in:%n%1%n%nThe daily photos in your Pictures folder are kept in any case.%n%nNo = keep the data (e.g. for a later reinstall).

[Tasks]
Name: "desktop"; Description: "{cm:AufgabeDesktop}"; GroupDescription: "{cm:Zusaetzlich}"
Name: "autostart"; Description: "{cm:AufgabeAutostart}"; GroupDescription: "{cm:Zusaetzlich}"
Name: "zertifikat"; Description: "{cm:AufgabeZertifikat}"; GroupDescription: "{cm:Zusaetzlich}"

; Kein [Dirs]-Eintrag für den Datenordner: FloraSpec legt ihn selbst an. Installationen von vor der Umbenennung
; behalten so ihren alten Ordner %LOCALAPPDATA%\Planty healthcare (siehe bausteine/grundlagen.py, alt_oder_neu).

[Files]
Source: "{#Quelle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; alte Programmdateien eines Updates (die Daten liegen woanders und bleiben)
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\bausteine"
Type: filesandordirs; Name: "{app}\floraspec_kern"
Type: filesandordirs; Name: "{app}\module"
; Übergang vom alten Namen (Planty healthcare): alte Verknüpfungen und Programmteile
Type: filesandordirs; Name: "{app}\planty_kern"
Type: filesandordirs; Name: "{autoprograms}\Planty healthcare"
Type: files; Name: "{autodesktop}\Planty healthcare.lnk"
Type: files; Name: "{userstartup}\Planty healthcare.lnk"

[Icons]
Name: "{group}\FloraSpec"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"" --oeffnen"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:Beenden}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"" --beenden"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:Zertifikat}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"" --zertifikat-eintragen"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:Datenordner}"; Filename: "{code:DatenOrdner}"
Name: "{group}\{cm:Zuruecksetzen}"; Filename: "{cmd}"; Parameters: "/c """"{app}\python\python.exe"" ""{app}\floraspec.py"" --zugang-zuruecksetzen & pause"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:UninstallProgram,FloraSpec}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\FloraSpec"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"" --oeffnen"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktop
Name: "{userstartup}\FloraSpec"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: autostart

[Run]
; FloraSpecs Zertifizierungsstelle eintragen (Windows zeigt dazu selbst eine Sicherheitsabfrage) – nicht bei Updates aus FloraSpec
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"" --zertifikat-eintragen"; WorkingDir: "{app}"; Flags: waituntilterminated runasoriginaluser; Tasks: zertifikat; Check: not FloraSpecNeustart
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"" --oeffnen"; WorkingDir: "{app}"; Description: "{cm:Starten}"; Flags: postinstall nowait skipifsilent
; Update aus FloraSpec heraus (Knopf „Update“, /SILENT /FLORASPECNEUSTART=1): danach FloraSpec wieder starten
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\floraspec.py"""; WorkingDir: "{app}"; Flags: nowait runasoriginaluser; Check: FloraSpecNeustart

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: """{app}\floraspec.py"" --beenden"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; RunOnceId: "FloraSpecBeenden"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\bausteine"
Type: filesandordirs; Name: "{app}\floraspec_kern"
Type: filesandordirs; Name: "{app}\module"
; Übergang vom alten Namen (Planty healthcare): alte Verknüpfungen und Programmteile
Type: filesandordirs; Name: "{app}\planty_kern"
Type: filesandordirs; Name: "{autoprograms}\Planty healthcare"
Type: files; Name: "{autodesktop}\Planty healthcare.lnk"
Type: files; Name: "{userstartup}\Planty healthcare.lnk"
Type: files; Name: "{app}\installiert.json"
Type: dirifempty; Name: "{app}"

[Code]
procedure FloraSpecBeenden();
var
  Ergebnis: Integer;
  Skript: String;
begin
  { läuft eine ältere Version, erst anhalten – sonst sind ihre Dateien gesperrt }
  Skript := ExpandConstant('{app}\floraspec.py');
  if not FileExists(Skript) then
    Skript := ExpandConstant('{app}\planty.py');  { ALT_PLANTY: Installation von vor der Umbenennung }
  if FileExists(ExpandConstant('{app}\python\python.exe')) and FileExists(Skript) then
    Exec(ExpandConstant('{app}\python\python.exe'), '"' + Skript + '" --beenden',
         ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Ergebnis);
end;

{ Datenordner von FloraSpec – Installationen von vor der Umbenennung behalten %LOCALAPPDATA%\Planty healthcare }
function DatenOrdner(Param: String): String;
begin
  Result := ExpandConstant('{localappdata}\FloraSpec');
  if (not FileExists(Result + '\config.json')) and DirExists(ExpandConstant('{localappdata}\Planty healthcare')) then
    Result := ExpandConstant('{localappdata}\Planty healthcare');  { ALT_PLANTY }
end;

function FloraSpecNeustart(): Boolean;
begin
  Result := (ExpandConstant('{param:FLORASPECNEUSTART|0}') = '1') or (ExpandConstant('{param:PLANTYNEUSTART|0}') = '1');  { ALT_PLANTY: Update aus einer Version vor der Umbenennung }
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  FloraSpecBeenden();
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    { Sprache aus dem Installer: FloraSpec nimmt sie, solange in FloraSpec selbst keine andere gewählt ist }
    SaveStringToFile(ExpandConstant('{app}\installiert.json'),
      '{"sprache": "' + ActiveLanguage() + '", "version": "{#Version}"}', False);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Daten: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Daten := DatenOrdner('');
    if DirExists(Daten) and not UninstallSilent() then
      if MsgBox(FmtMessage(CustomMessage('DatenLoeschen'), [Daten]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Daten, True, True, True);
  end;
end;

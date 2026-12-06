; Planty healthcare – Windows-Installer (Inno Setup 6)
; Gebaut von windows/bauen.ps1 (lokal oder automatisch auf GitHub, siehe .github/workflows/windows.yml):
;   ISCC.exe /DVersion=1.0.0 /DQuelle=<build\app> /O<Ausgabeordner> windows\planty.iss
; build\app enthält planty.py & Co. und unter python\ ein eingebettetes Python mit Pillow, cryptography, esptool.
; Die Daten (Einstellungen, Fotos, Messwerte) liegen nicht im Programmordner, sondern in
; %LOCALAPPDATA%\Planty healthcare – Updates und Deinstallation lassen sie in Ruhe (außer man will es).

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
AppName=Planty healthcare
AppVersion={#Version}
AppVerName=Planty healthcare {#Version}
AppPublisher=yingasamo
AppPublisherURL=https://github.com/artetremo-cell/planty-healthcare
AppSupportURL=https://github.com/artetremo-cell/planty-healthcare/issues
AppUpdatesURL=https://github.com/artetremo-cell/planty-healthcare/releases
; Ohne Admin-Rechte für den eigenen Benutzer (AppData\Local\Programs) – auf Wunsch für alle (Programme)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
DefaultDirName={autopf}\Planty healthcare
DefaultGroupName=Planty healthcare
DisableDirPage=no
DisableProgramGroupPage=yes
ShowLanguageDialog=yes
UsePreviousLanguage=no
LicenseFile=..\LICENSE.md
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\icon.ico
UninstallDisplayName=Planty healthcare
WizardStyle=modern
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
OutputBaseFilename=Planty-healthcare-Setup-{#Version}
VersionInfoVersion={#VersionNum}
VersionInfoProductName=Planty healthcare

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
de.AufgabeDesktop=Verknüpfung auf dem Desktop
de.AufgabeAutostart=Planty bei der Anmeldung automatisch starten (empfohlen – sonst macht Planty keine Fotos)
de.Zusaetzlich=Zusätzlich:
de.Beenden=Planty beenden
de.Datenordner=Planty-Datenordner
de.AufgabeZertifikat=Planty-Zertifikat eintragen (keine Browser-Warnung; Windows fragt einmal nach)
de.Zertifikat=Planty – Zertifikat eintragen (keine Browser-Warnung)
de.Zuruecksetzen=Planty – Zugang zurücksetzen (Passwort vergessen)
de.Starten=Planty jetzt starten
de.DatenLoeschen=Sollen auch alle Daten von Planty gelöscht werden?%n%nEinstellungen, Zugang, Messwerte, Messbilder, Durchgänge und Tagebuch in:%n%1%n%nDie Tagesfotos im Bilder-Ordner bleiben in jedem Fall erhalten.%n%nNein = Daten behalten (z. B. für eine spätere Neuinstallation).
en.AufgabeDesktop=Desktop shortcut
en.AufgabeAutostart=Start Planty automatically when you sign in (recommended – otherwise Planty takes no photos)
en.Zusaetzlich=Additional:
en.Beenden=Stop Planty
en.Datenordner=Planty data folder
en.AufgabeZertifikat=Install Planty's certificate (no browser warning; Windows asks once)
en.Zertifikat=Planty – install certificate (no browser warning)
en.Zuruecksetzen=Planty – reset login (forgot password)
en.Starten=Start Planty now
en.DatenLoeschen=Also delete all Planty data?%n%nSettings, login, measurements, working photos, cycles and diary in:%n%1%n%nThe daily photos in your Pictures folder are kept in any case.%n%nNo = keep the data (e.g. for a later reinstall).

[Tasks]
Name: "desktop"; Description: "{cm:AufgabeDesktop}"; GroupDescription: "{cm:Zusaetzlich}"
Name: "autostart"; Description: "{cm:AufgabeAutostart}"; GroupDescription: "{cm:Zusaetzlich}"
Name: "zertifikat"; Description: "{cm:AufgabeZertifikat}"; GroupDescription: "{cm:Zusaetzlich}"

[Dirs]
Name: "{localappdata}\Planty healthcare"; Flags: uninsneveruninstall

[Files]
Source: "{#Quelle}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; alte Programmdateien eines Updates (die Daten liegen woanders und bleiben)
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\bausteine"
Type: filesandordirs; Name: "{app}\planty_kern"

[Icons]
Name: "{group}\Planty healthcare"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"" --oeffnen"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:Beenden}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"" --beenden"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:Zertifikat}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"" --zertifikat-eintragen"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:Datenordner}"; Filename: "{localappdata}\Planty healthcare"
Name: "{group}\{cm:Zuruecksetzen}"; Filename: "{cmd}"; Parameters: "/c """"{app}\python\python.exe"" ""{app}\planty.py"" --zugang-zuruecksetzen & pause"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{group}\{cm:UninstallProgram,Planty healthcare}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Planty healthcare"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"" --oeffnen"; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktop
Name: "{userstartup}\Planty healthcare"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: autostart

[Run]
; Plantys Zertifizierungsstelle eintragen (Windows zeigt dazu selbst eine Sicherheitsabfrage) – nicht bei Updates aus Planty
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"" --zertifikat-eintragen"; WorkingDir: "{app}"; Flags: waituntilterminated runasoriginaluser; Tasks: zertifikat; Check: not PlantyNeustart
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"" --oeffnen"; WorkingDir: "{app}"; Description: "{cm:Starten}"; Flags: postinstall nowait skipifsilent
; Update aus Planty heraus (Knopf „Update“, /SILENT /PLANTYNEUSTART=1): danach Planty wieder starten
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\planty.py"""; WorkingDir: "{app}"; Flags: nowait runasoriginaluser; Check: PlantyNeustart

[UninstallRun]
Filename: "{app}\python\python.exe"; Parameters: """{app}\planty.py"" --beenden"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; RunOnceId: "PlantyBeenden"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\__pycache__"
Type: filesandordirs; Name: "{app}\bausteine"
Type: filesandordirs; Name: "{app}\planty_kern"
Type: files; Name: "{app}\installiert.json"
Type: dirifempty; Name: "{app}"

[Code]
procedure PlantyBeenden();
var
  Ergebnis: Integer;
begin
  { läuft eine ältere Version, erst anhalten – sonst sind ihre Dateien gesperrt }
  if FileExists(ExpandConstant('{app}\python\python.exe')) and FileExists(ExpandConstant('{app}\planty.py')) then
    Exec(ExpandConstant('{app}\python\python.exe'), '"' + ExpandConstant('{app}\planty.py') + '" --beenden',
         ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Ergebnis);
end;

function PlantyNeustart(): Boolean;
begin
  Result := ExpandConstant('{param:PLANTYNEUSTART|0}') = '1';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  PlantyBeenden();
  Result := '';
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    { Sprache aus dem Installer: Planty nimmt sie, solange in Planty selbst keine andere gewählt ist }
    SaveStringToFile(ExpandConstant('{app}\installiert.json'),
      '{"sprache": "' + ActiveLanguage() + '", "version": "{#Version}"}', False);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Daten: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Daten := ExpandConstant('{localappdata}\Planty healthcare');
    if DirExists(Daten) and not UninstallSilent() then
      if MsgBox(FmtMessage(CustomMessage('DatenLoeschen'), [Daten]), mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(Daten, True, True, True);
  end;
end;

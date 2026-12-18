; Quittly - Installer-Skript fuer Inno Setup 6
; Wird von build.bat automatisch verwendet (dist\Quittly muss schon gebaut sein).
; Enthaelt NUR das Programm - keine Rechnungen, Belege, Logos oder Einstellungen.

#ifndef MyAppVersion
  #define MyAppVersion "0.5"
#endif
#define MyAppName "Quittly"
#define MyAppExe  "Quittly.exe"

[Setup]
; Feste ID - NIE aendern, sonst erkennt Windows Updates nicht als dasselbe Programm
AppId={{0DCBB352-8A42-4113-B87B-593A1F42FB1B}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher=Quittly
; Installation nur fuer den aktuellen Benutzer -> keine Administratorrechte noetig
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=dist
OutputBaseFilename=Quittly-Setup
SetupIconFile=app\assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExe}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; Laufendes Quittly vor einem Update schliessen
CloseApplications=yes

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "Symbol auf dem Desktop anlegen"; GroupDescription: "Zusaetzliche Symbole:"

[Files]
Source: "dist\Quittly\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; alte Programmdateien bei einem Update entfernen (Daten liegen woanders und bleiben)
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"
Name: "{group}\{#MyAppName} deinstallieren"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExe}"; Description: "Quittly jetzt starten"; Flags: nowait postinstall skipifsilent
; nach einem Update aus Quittly heraus (stille Installation) automatisch wieder starten
Filename: "{app}\{#MyAppExe}"; Flags: nowait; Check: WizardSilent

[Messages]
de.FinishedLabel=Quittly wurde installiert.%n%nDeine Daten (Rechnungen, Belege, Sicherungen) liegen getrennt vom Programm im Dokumente-Ordner und bleiben bei Updates und beim Deinstallieren erhalten.

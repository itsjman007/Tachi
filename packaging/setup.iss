; Inno Setup. Called by tools/build.py, which passes AppName, AppId, AppVersion, Publisher and AppGuid. It installs for the current user only
; (no administrator) and never touches the player's files in %LOCALAPPDATA%\Tachi. A new version replaces the old one because AppGuid stays the same.
[Setup]
AppId={#AppGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#Publisher}
VersionInfoCompany={#Publisher}
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\installer
OutputBaseFilename={#AppId}-Setup-{#AppVersion}
SetupIconFile=..\crow\assets\icon.ico
UninstallDisplayIcon={app}\{#AppName}.exe
WizardStyle=modern
WizardImageFile=..\build\wizard.bmp
WizardSmallImageFile=..\build\wizard_small.bmp
Compression=lzma2
SolidCompression=yes
CloseApplications=yes

[Messages]
WelcomeLabel1=Install {#AppName}
WelcomeLabel2=Tick what you want, press Run, and your dailies are played for you.%n%nMade by {#Publisher}.%n%nBots may be against the rules of the game, and an account that uses one can be blocked. Use it at your own risk.

[Tasks]
Name: desktopicon; Description: "Put an icon on the desktop"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppName}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppName}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppName}.exe"; Description: "Open {#AppName}"; Flags: nowait postinstall skipifsilent
; after an update from inside the app: open it again
Filename: "{app}\{#AppName}.exe"; Flags: nowait; Check: WizardSilent

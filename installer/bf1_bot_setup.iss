#ifndef ClientVersion
  #define ClientVersion "1.0.3"
#endif

[Setup]
AppId={{91DC93D4-2521-4F93-8E92-6B0F274639F9}
AppName=BF1-BOT
AppVersion={#ClientVersion}
AppPublisher=NKBaa
AppPublisherURL=https://github.com/NKBaa/BF1-BOT
DefaultDirName={localappdata}\BF1-BOT
DefaultGroupName=BF1-BOT
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\webui\app.ico
UninstallDisplayIcon={app}\BF1-BOT.exe
OutputDir=..\release
OutputBaseFilename=BF1-BOT-Setup-v{#ClientVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: checkedonce

[Files]
Source: "..\dist\BF1-BOT\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\BF1-BOT"; Filename: "{app}\BF1-BOT.exe"; WorkingDir: "{app}"
Name: "{autodesktop}\BF1-BOT"; Filename: "{app}\BF1-BOT.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\BF1-BOT.exe"; Description: "Launch BF1-BOT"; Flags: nowait postinstall skipifsilent

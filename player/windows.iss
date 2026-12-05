#ifndef ArcadeVersion
  #define ArcadeVersion "0.1.0"
#endif
#ifndef Payload
  #define Payload "..\dist\player"
#endif

[Setup]
AppId=AI Arcade Player
AppName=AI Arcade
AppVersion={#ArcadeVersion}
DefaultDirName={localappdata}\Programs\AI Arcade
DefaultGroupName=AI Arcade
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=AI-Arcade-Setup-Windows-x64
WizardStyle=modern

[Files]
Source: "{#Payload}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AI Arcade"; Filename: "{app}\runtime\python.exe"; Parameters: "-B ""{app}\launcher.py"""; WorkingDir: "{app}"
Name: "{group}\AI Arcade Settings"; Filename: "{app}\runtime\python.exe"; Parameters: "-B ""{app}\launcher.py"" --setup"; WorkingDir: "{app}"

[Run]
Filename: "{app}\runtime\python.exe"; Parameters: "-B ""{app}\launcher.py"""; WorkingDir: "{app}"; Description: "Open AI Arcade"; Flags: nowait postinstall skipifsilent


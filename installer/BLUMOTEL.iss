; Optional: compile with Inno Setup 6 (https://jrsoftware.org/isinfo.php) to get a single BLUMOTEL-Setup.exe.
; Run build_windows.bat first so dist\BLUMOTEL.exe exists. Put your credentials file next to this script as ".env"
; (or "_env") BEFORE compiling if you want it installed automatically. Not tested on Windows.
#define AppName "BLUMOTEL"

[Setup]
AppName={#AppName}
AppVersion=3.0.0
DefaultDirName={localappdata}\Programs\BLUMOTEL
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=BLUMOTEL-Setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\BLUMOTEL.exe
Compression=lzma2
SolidCompression=yes

[Files]
Source: "..\dist\BLUMOTEL.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\assets\*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs
Source: "..\.env"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\_env"; DestDir: "{app}"; DestName: ".env"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
Name: "{autodesktop}\BLUMOTEL"; Filename: "{app}\BLUMOTEL.exe"; IconFilename: "{app}\assets\icon.ico"
Name: "{group}\BLUMOTEL"; Filename: "{app}\BLUMOTEL.exe"; IconFilename: "{app}\assets\icon.ico"

[Run]
; Python and FFmpeg via winget (skipped quietly if winget is missing or they are already installed)
Filename: "powershell.exe"; Parameters: "-NoProfile -Command ""if (-not (Get-Command py -ErrorAction SilentlyContinue)) {{ winget install --id Python.Python.3.12 -e --scope user --silent --accept-source-agreements --accept-package-agreements }}"""; StatusMsg: "Checking Python..."; Flags: runhidden waituntilterminated
Filename: "powershell.exe"; Parameters: "-NoProfile -Command ""if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {{ winget install --id Gyan.FFmpeg -e --silent --accept-source-agreements --accept-package-agreements }}"""; StatusMsg: "Installing FFmpeg..."; Flags: runhidden waituntilterminated
Filename: "{app}\BLUMOTEL.exe"; Description: "Launch BLUMOTEL"; Flags: nowait postinstall skipifsilent

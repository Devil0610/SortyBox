; Inno Setup – optionaler Windows-Installer. Aufruf: iscc packaging\sortybox.iss (nach pyinstaller)
[Setup]
AppName=SortyBox
AppVersion=1.1.0
AppPublisher=SortyBox contributors
DefaultDirName={autopf}\SortyBox
DefaultGroupName=SortyBox
OutputDir=..\dist
OutputBaseFilename=SortyBox-Setup-1.1.0
SetupIconFile=..\assets\sortybox.ico
Compression=lzma
SolidCompression=yes
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\SortyBox.exe
[Files]
Source: "..\dist\SortyBox.exe"; DestDir: "{app}"; Flags: ignoreversion
[Icons]
Name: "{group}\SortyBox"; Filename: "{app}\SortyBox.exe"
Name: "{autodesktop}\SortyBox"; Filename: "{app}\SortyBox.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Desktop-Symbol"; Flags: unchecked

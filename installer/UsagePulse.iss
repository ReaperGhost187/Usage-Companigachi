; Unsigned private QA installer. Sign the app and installer before release.
[Setup]
AppId={{2A663DF5-A427-4BD5-8880-56F258B6B53C}
AppName=Usage Companigachi Companion
AppVersion=0.1.0
DefaultDirName={localappdata}\Programs\Usage Pulse
DefaultGroupName=Usage Pulse
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Usage-Pulse-windows-x64-Setup
SetupIconFile=..\build\companion\pulse.ico
UninstallDisplayIcon={app}\Usage Pulse.exe
Compression=lzma2
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
WizardStyle=modern

[Files]
Source: "..\dist\Usage Pulse\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Usage Pulse"; Filename: "{app}\Usage Pulse.exe"

[Run]
Filename: "{app}\Usage Pulse.exe"; Description: "Open Usage Companigachi Companion"; Flags: postinstall nowait skipifsilent unchecked

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Existing, Expected: String;
begin
  if CurUninstallStep = usUninstall then
  begin
    { Remove only the login entry owned by this installed copy. }
    Expected := '"' + ExpandConstant('{app}\Usage Pulse.exe') + '" --background';
    if RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run',
      'Usage Pulse Companion', Existing) then
      if Existing = Expected then
        RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run',
          'Usage Pulse Companion');
  end;
end;

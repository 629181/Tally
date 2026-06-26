#define MyAppName "OS Follow-Up Suite"
#define MyAppVersion "0.1.31"
#define MyAppPublisher "Nextgen Engineering"
#define MyMainExeName "OS Follow-Up.exe"
#define MyAdminExeName "OS Follow-Up Admin.exe"

[Setup]
AppId={{5D4C0B6F-8A37-4F58-8D8F-9A35D5E9D2A1}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL=https://nextgeneng.co.in
DefaultDirName={autopf}\OS Follow-Up Suite
DefaultGroupName=OS Follow-Up Suite
DisableProgramGroupPage=yes
OutputDir=..\build\installer
OutputBaseFilename=Tally-Setup-{#MyAppVersion}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
UninstallDisplayIcon={app}\OS Follow-Up\{#MyMainExeName}
SetupIconFile=..\Icons\OS FollowUp.ico
VersionInfoVersion={#MyAppVersion}
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=OS Follow-Up Suite installer

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon_main"; Description: "Create desktop icon for OS Follow-Up"; GroupDescription: "Additional icons:"; Flags: unchecked
Name: "desktopicon_admin"; Description: "Create desktop icon for OS Follow-Up Admin"; GroupDescription: "Additional icons:"; Flags: unchecked

[Files]
Source: "..\dist\OS Follow-Up\*"; DestDir: "{app}\OS Follow-Up"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\dist\OS Follow-Up Admin\*"; DestDir: "{app}\OS Follow-Up Admin"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\config\runtime_config.example.json"; DestDir: "{app}\config"; DestName: "runtime_config.json"; Flags: ignoreversion onlyifdoesntexist
Source: "..\deploy\update-manifest.example.json"; DestDir: "{app}\deploy"; DestName: "update-manifest.json"; Flags: ignoreversion onlyifdoesntexist

[Icons]
Name: "{autoprograms}\OS Follow-Up\OS Follow-Up"; Filename: "{app}\OS Follow-Up\{#MyMainExeName}"
Name: "{autoprograms}\OS Follow-Up\OS Follow-Up Admin"; Filename: "{app}\OS Follow-Up Admin\{#MyAdminExeName}"
Name: "{autodesktop}\OS Follow-Up"; Filename: "{app}\OS Follow-Up\{#MyMainExeName}"; Tasks: desktopicon_main
Name: "{autodesktop}\OS Follow-Up Admin"; Filename: "{app}\OS Follow-Up Admin\{#MyAdminExeName}"; Tasks: desktopicon_admin

[Run]
Filename: "{app}\OS Follow-Up\{#MyMainExeName}"; Description: "Launch OS Follow-Up"; Flags: nowait postinstall skipifsilent

[Code]
procedure InitializeWizard;
begin
	WizardForm.WelcomeLabel2.Caption := 'Install the main app and admin suite together from one package.';
end;













#define MyAppName "时间管理"
#define MyAppVersion "1.0"
#define MyAppPublisher "TimeManager"
#define MyAppExeName "时间管理.exe"

[Setup]
AppId={{A7E3D5B1-9C24-4F08-B6E1-3D5A7C9E2F64}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
OutputDir=D:\mine\AI\时间管理\TimeManager\_installer_build
OutputBaseFilename=时间管理_安装包
SetupIconFile=D:\mine\AI\时间管理\TimeManager\app.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
DisableProgramGroupPage=no

[Languages]
Name: "chinesesimplified"; MessagesFile: "D:\mine\AI\时间管理\TimeManager\_installer_build\ChineseSimplified.isl"

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "快捷方式选项:"; Flags: unchecked
Name: "startmenu"; Description: "创建开始菜单快捷方式"; GroupDescription: "快捷方式选项:"; Flags: unchecked

[Files]
Source: "D:\mine\AI\时间管理\TimeManager\_installer_build\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: startmenu
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"; Tasks: startmenu

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即运行 {#MyAppName}"; Flags: nowait postinstall skipifsilent

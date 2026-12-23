; Windows 安装程序。由 tools/build_app.py 调用：ISCC /DVersion=1.0.0 /DStage=...\build\stage windows.iss
#define App "English Study"
#define ZhIsl CompilerPath + "Languages\ChineseSimplified.isl"

[Setup]
AppId={{6F0B7C52-8E3D-4B7A-9C41-2D5A7E0F13B8}
AppName={#App}
AppVersion={#Version}
AppPublisher=RoboticsAinz
AppPublisherURL=https://englishstudy.roboticsainz.com
DefaultDirName={autopf}\EnglishStudy
DisableProgramGroupPage=yes
DisableDirPage=auto
; 装在用户自己的目录里，不需要管理员权限
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
Compression=lzma2/max
SolidCompression=yes
LZMANumBlockThreads=4
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\icon.ico
UninstallDisplayName={#App}
WizardStyle=modern
CloseApplications=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
#if FileExists(ZhIsl)
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"
#endif

[CustomMessages]
en.DesktopIcon=Create a desktop shortcut
en.Launch=Open English Study
en.StillRunning=English Study is still running. Close it (Quit, top right of its page) and try again.
#if FileExists(ZhIsl)
zh.DesktopIcon=在桌面创建快捷方式
zh.Launch=打开英语学习助手
zh.StillRunning=英语学习助手还在运行。请在它的网页右上角点「退出」，然后重试。
#endif

[Tasks]
Name: "desktop"; Description: "{cm:DesktopIcon}"

[InstallDelete]
; 升级时先清掉旧文件，免得新旧混在一起
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "icon.ico"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#App}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-I -B -X utf8 ""{app}\app\desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"
Name: "{autodesktop}\{#App}"; Filename: "{app}\runtime\pythonw.exe"; Parameters: "-I -B -X utf8 ""{app}\app\desktop.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; Tasks: desktop

[Run]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-I -B -X utf8 ""{app}\app\desktop.py"""; Description: "{cm:Launch}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\runtime\pythonw.exe"; Parameters: "-I -B -X utf8 ""{app}\app\desktop.py"" --quit"; Flags: runhidden waituntilterminated; RunOnceId: "Quit"

[UninstallDelete]
Type: filesandordirs; Name: "{app}\runtime"
Type: filesandordirs; Name: "{app}\app"
; 删掉可以重新下载的大文件；笔记（outputs 文件夹）留着
Type: filesandordirs; Name: "{localappdata}\EnglishStudy\models"
Type: filesandordirs; Name: "{localappdata}\EnglishStudy\components"
Type: filesandordirs; Name: "{localappdata}\EnglishStudy\logs"

[Code]
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Old: String;
begin
  Result := '';
  Old := ExpandConstant('{app}\runtime\pythonw.exe');
  if FileExists(Old) then
    if Exec(Old, '-I -B -X utf8 "' + ExpandConstant('{app}\app\desktop.py') + '" --quit', '', SW_HIDE, ewWaitUntilTerminated, Code) then
      if Code <> 0 then
        Result := CustomMessage('StillRunning');
end;

; *** Inno Setup 6.x Chinese Simplified (minimal) ***

[LangOptions]
LanguageName=<7B80><4F53><4E2D><6587>
LanguageID=$0804
LanguageCodePage=65001

[Messages]
SetupAppTitle=安装程序
SetupWindowTitle=%1 安装程序
UninstallAppTitle=卸载程序
UninstallAppFullTitle=%1 卸载程序
InformationTitle=信息
ConfirmTitle=确认
ErrorTitle=错误
SetupLdrStartupMessage=即将安装 %1，是否继续？
LdrCannotCreateTemp=无法创建临时文件，安装中止。
LdrCannotExecTemp=无法执行临时文件夹中的文件，安装中止。

; *** Setup wizard
WelcomeLabel1=欢迎使用 %1 安装向导
WelcomeLabel2=该向导将引导你完成 %1 的安装。%n%n建议在安装其他程序前先关闭所有正在运行的程序。
SetupHeadingCaption=时间管理 - 安装向导
NextButton=下一步(&N)
BackButton=上一步(&B)
InstallButton=安装(&I)
FinishButton=完成(&F)
CancelButton=取消(&C)
HelpButton=帮助(&H)
NoButton=否(&N)
YesButton=是(&Y)
OKButton=确定(&O)
ExitSetupTitle=退出安装程序
ExitSetupMessage=安装尚未完成。若现在退出，程序将不会被安装。%n%n确定要退出吗？

; *** Selecting destination
SelectDirLabel3=向导将把 %1 安装到以下文件夹。
SelectDirBrowseLabel=若要选择其他文件夹，请点击“浏览”。
SelectDirBrowseButton=浏览(&R)
DirExistsTitle=文件夹已存在
DirExists=文件夹：%n%n%1%n%n已经存在。是否仍要安装到此文件夹？
DirDoesntExistTitle=文件夹不存在
DirDoesntExist=文件夹：%n%n%1%n%n不存在。是否创建它？

; *** Components / Tasks
SelectComponentsLabel2=选择要安装的类型，然后点击“下一步”。
SelectTasksLabel2=选择 installation 时要执行的附加任务，然后点击“下一步”。
WizardSelectTasks=选择附加任务
WizardSelectComponents=选择组件

; *** Ready / Installing
ReadyMemoDir=目标文件夹
ReadyMemoSpace=所需空间
ReadyMemoTasks=附加任务
ReadyLabel2a=点击“安装”开始安装。
ReadyLabel2b=点击“安装”开始安装。
InstallingLabel=正在安装 %1，请稍候……
FinishedHeadingLabel=%1 安装完成
FinishedLabelNoIcons=安装完成。%n%n点击“完成”退出安装程序。
FinishedLabel=安装完成。%n%n可以通过开始菜单或快捷方式启动 %1。%n%n点击“完成”退出安装程序。

; *** Progress
ProgressLabel=正在复制文件……
ProgressPercent=%1%

; *** Uninstall
UninstallTitle=卸载
UninstallHeadingLabel=%1 卸载程序
UninstallReadyLabel=点击“卸载”从电脑中移除 %1。
UninstallButton=卸载(&U)
UninstallFinishLabel=卸载完成。%n%n点击“完成”退出卸载程序。
UninstallingLabel=正在卸载 %1，请稍候……
UninstallRemoveFileFailed=无法删除文件 %1。

; *** Errors
SetupFailed=安装失败。
FileExtractError=无法写入文件 %1。
CryptoError=初始化加密库失败。
CreateDirFailed=无法创建文件夹 %1。
DeleteFileFailed=无法删除文件 %1。

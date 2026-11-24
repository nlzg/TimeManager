@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo 正在打包时间管理软件...
pyinstaller --noconfirm --onedir --windowed ^
  --name "时间管理" ^
  --icon "app.ico" ^
  --distpath "dist" ^
  --workpath "build" ^
  --add-data "app.ico;." ^
  --add-data "app.png;." ^
  --add-data "TaskLibrary;TaskLibrary" ^
  --add-data "DailyTasks;DailyTasks" ^
  MainWindow.py

echo.
echo 打包完成！
echo 程序位置：dist\时间管理\时间管理.exe
echo 请把 dist\时间管理 整个文件夹复制到任意位置使用。
echo 注意：重新打包会覆盖软件内的数据，请先备份 CSV。
pause

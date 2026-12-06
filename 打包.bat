@echo off
chcp 65001 >nul
cd /d "%~dp0"

set PACK_OK=1

echo 正在备份 dist 中的真实数据...
if exist "_pack_backup" (
  powershell -NoProfile -Command "$ErrorActionPreference='Stop'; try { Remove-Item -LiteralPath '_pack_backup' -Recurse -Force } catch { Write-Host ('清理旧备份失败: ' + $_.Exception.Message); exit 1 }"
  if errorlevel 1 (
    echo 无法清理旧备份 _pack_backup，已中止打包。
    pause
    exit /b 1
  )
)
powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $src='dist\时间管理\_internal'; $dst='_pack_backup'; if(-not (Test-Path -LiteralPath $src)){Write-Host '首次打包，无历史数据需要备份'; exit 0}; $files=@('TaskLibrary\TaskList.csv','DailyTasks\TodayTasks.csv','DailyTasks\FixedTasks.csv','WishList\WishList.csv','DoneOnceTasks.csv','done_minutes.txt','last_clear.txt','timer_config.json'); $n=0; foreach($f in $files){$s=Join-Path $src $f; if(Test-Path -LiteralPath $s){$d=Join-Path $dst $f; New-Item -ItemType Directory -Force -Path (Split-Path $d) | Out-Null; Copy-Item -LiteralPath $s -Destination $d -Force; $n++}}; if($n -eq 0){Write-Host '数据目录存在但未找到数据文件，已中止'; exit 1}; Write-Host ('已备份 '+$n+' 个数据文件')"
if %ERRORLEVEL% NEQ 0 (
  echo 备份失败，已中止打包。请检查数据目录权限。
  pause
  exit /b 1
)

echo 正在打包时间管理软件...
"D:\Program Files\Python313\python.exe" -m PyInstaller --noconfirm --onedir --windowed ^
  --name "时间管理" ^
  --icon "app.ico" ^
  --distpath "dist" ^
  --workpath "build" ^
  --add-data "app.ico;." ^
  --add-data "app.png;." ^
  --add-data "warm_light.json;." ^
  --add-data "ui_theme.py;." ^
  --add-data "paths.py;." ^
  --add-data "TaskLibrary;TaskLibrary" ^
  --add-data "DailyTasks;DailyTasks" ^
  --add-data "WishList;WishList" ^
  --add-data "DoneOnceTasks.csv;." ^
  --add-data "timer_config.json;." ^
  --add-data "last_clear.txt;." ^
  --add-data "done_minutes.txt;." ^
  MainWindow.py
if %ERRORLEVEL% NEQ 0 set PACK_OK=0

:restore
echo 正在还原真实数据...
if exist "_pack_backup" (
  powershell -NoProfile -Command "$ErrorActionPreference='Stop'; try { $src='_pack_backup'; $dst='dist\时间管理\_internal'; $files=@('TaskLibrary\TaskList.csv','DailyTasks\TodayTasks.csv','DailyTasks\FixedTasks.csv','WishList\WishList.csv','DoneOnceTasks.csv','done_minutes.txt','last_clear.txt','timer_config.json'); foreach($f in $files){$s=Join-Path $src $f; if(Test-Path -LiteralPath $s){$d=Join-Path $dst $f; New-Item -ItemType Directory -Force -Path (Split-Path $d) | Out-Null; Copy-Item -LiteralPath $s -Destination $d -Force}}; Remove-Item -LiteralPath $src -Recurse -Force } catch { Write-Host ('还原失败: ' + $_.Exception.Message); exit 1 }"
  if errorlevel 1 (
    echo 还原失败！_pack_backup 已保留，请手工还原数据。
    pause
    exit /b 1
  )
)

if "%PACK_OK%"=="0" (
  echo 打包失败，数据已还原。请检查上面的错误信息。
  pause
  exit /b 1
)

echo.
echo 打包完成！
echo 程序位置：dist\时间管理\时间管理.exe
echo 请把 dist\时间管理 整个文件夹复制到任意位置使用。
pause
exit /b 0

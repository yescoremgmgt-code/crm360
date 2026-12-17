@echo off
rem ===========================================================================
rem  Yes Print CRM 360 - install the Windows desktop alerts (call timer popups)
rem  Double-click this file. If Windows says "Windows protected your PC",
rem  click "More info" and then "Run anyway".
rem  It puts the program in %LOCALAPPDATA%\CRM360Alerts and starts it with Windows.
rem  Running it again updates the program to the newest version.
rem ===========================================================================
setlocal
set "SERVER=https://yescore.dpdns.org"
set "DIR=%LOCALAPPDATA%\CRM360Alerts"
if not exist "%DIR%" mkdir "%DIR%"

echo Downloading the CRM 360 desktop alerts program...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "[Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing '%SERVER%/desktop/CRM360-Alerts.ps1' -OutFile '%DIR%\CRM360-Alerts.ps1'"
if errorlevel 1 (
  echo.
  echo Download failed. Check the internet and that %SERVER% opens in the browser.
  pause
  exit /b 1
)

echo Stopping an older copy if it is running...
powershell -NoProfile -Command ^
  "Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'powershell.exe' -and $_.ProcessId -ne $PID -and $_.CommandLine -like '*-File*CRM360-Alerts.ps1*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"

echo Adding it to Windows startup...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = (New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Startup') + '\CRM 360 Desktop alerts.lnk');" ^
  "$s.TargetPath = 'powershell.exe';" ^
  "$s.Arguments = '-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File \"%DIR%\CRM360-Alerts.ps1\"';" ^
  "$s.WorkingDirectory = '%DIR%'; $s.WindowStyle = 7; $s.Description = 'Yes Print CRM 360 desktop alerts'; $s.Save()"

echo Starting it now...
start "" powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "%DIR%\CRM360-Alerts.ps1"

echo.
echo Done. The first time, a small window asks for the link code:
echo   CRM -^> My Profile (Boss: Settings) -^> Desktop alerts -^> Make link code.
echo The alerts box appears at the bottom right of the screen when there is a call to make.
echo.
pause

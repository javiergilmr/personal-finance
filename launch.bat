@echo off
rem Opens Personal Finance as an app: starts the server (if needed),
rem opens its own window without an address bar and, when closed, stops the server.
setlocal
cd /d "%~dp0"
if not defined PORT set PORT=8501
set LOGDIR=%LOCALAPPDATA%\PersonalFinance
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set URL=http://localhost:%PORT%
set STARTED=0

curl -s -o nul -m 2 %URL%/_stcore/health && goto open

rem Hidden server (no console window); its log goes to %LOGDIR%\server.log
powershell -NoProfile -Command "Start-Process python -ArgumentList '-m streamlit run app.py --server.headless true --server.port %PORT% --browser.gatherUsageStats false' -WindowStyle Hidden -RedirectStandardError '%LOGDIR%\server.log'"
set STARTED=1

set /a attempts=0
:wait
curl -s -o nul -m 2 %URL%/_stcore/health && goto open
set /a attempts+=1
if %attempts% GEQ 40 (
  powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('The app could not start. Check %LOGDIR%\server.log','Personal Finance')"
  exit /b 1
)
timeout /t 1 /nobreak >nul
goto wait

:open
rem Edge ships with Windows; fall back to Chrome if it is missing.
set BROWSER=msedge
reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe" >nul 2>&1 || set BROWSER=chrome
rem Dedicated profile: the window is its own process, so /wait blocks until you close it.
start /wait "" %BROWSER% --app=%URL% --user-data-dir="%LOGDIR%\profile" --no-first-run --no-default-browser-check

rem Only stop the server if we started it.
if "%STARTED%"=="1" (
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":%PORT% " ^| findstr LISTENING') do taskkill /PID %%p /T /F >nul 2>&1
)
endlocal

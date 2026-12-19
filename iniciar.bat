@echo off
rem Abre Finanzas Personales como una app: arranca el servidor (si hace falta),
rem abre una ventana propia sin barra de direcciones y, al cerrarla, apaga el servidor.
setlocal
cd /d "%~dp0"
if not defined PORT set PORT=8501
set LOGDIR=%LOCALAPPDATA%\FinanzasPersonales
if not exist "%LOGDIR%" mkdir "%LOGDIR%"
set URL=http://localhost:%PORT%
set INICIADO=0

curl -s -o nul -m 2 %URL%/_stcore/health && goto abrir

rem Servidor oculto (sin ventana de consola); su registro queda en %LOGDIR%\servidor.log
powershell -NoProfile -Command "Start-Process python -ArgumentList '-m streamlit run app.py --server.headless true --server.port %PORT% --browser.gatherUsageStats false' -WindowStyle Hidden -RedirectStandardError '%LOGDIR%\servidor.log'"
set INICIADO=1

set /a intentos=0
:esperar
curl -s -o nul -m 2 %URL%/_stcore/health && goto abrir
set /a intentos+=1
if %intentos% GEQ 40 (
  powershell -NoProfile -Command "Add-Type -AssemblyName PresentationFramework; [void][System.Windows.MessageBox]::Show('No se pudo iniciar la app. Revisa %LOGDIR%\servidor.log','Finanzas Personales')"
  exit /b 1
)
timeout /t 1 /nobreak >nul
goto esperar

:abrir
rem Edge viene con Windows; si no esta, Chrome.
set NAV=msedge
reg query "HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe" >nul 2>&1 || set NAV=chrome
rem Perfil propio: asi la ventana es un proceso aparte y /wait espera a que la cierres.
start /wait "" %NAV% --app=%URL% --user-data-dir="%LOCALAPPDATA%\FinanzasPersonales\perfil" --no-first-run --no-default-browser-check

rem Solo apagamos el servidor si lo arrancamos nosotros.
if "%INICIADO%"=="1" (
  for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":%PORT% " ^| findstr LISTENING') do taskkill /PID %%p /T /F >nul 2>&1
)
endlocal

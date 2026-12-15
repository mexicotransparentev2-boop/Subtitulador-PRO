@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Ejecuta INSTALAR.bat primero.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip check
".venv\Scripts\python.exe" verificar.py
if errorlevel 1 echo ERROR: Envia una captura de esta ventana.
pause

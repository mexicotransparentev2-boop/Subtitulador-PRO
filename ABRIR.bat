@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Ejecuta INSTALAR.bat primero.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0subtitulador.py"

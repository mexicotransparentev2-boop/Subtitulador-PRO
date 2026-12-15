@echo off
setlocal
cd /d "%~dp0"
title Instalar Subtitulador PRO V2.3 Completo
 echo =========================================
 echo   SUBTITULADOR PRO V2.3 - INSTALACION
 echo =========================================
if exist ".venv\Scripts\python.exe" goto packages
py -3.12 -c "import tkinter; import struct; assert struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
  py -3.12 -m venv .venv
  if errorlevel 1 goto fail
  goto packages
)
py -3.11 -c "import tkinter; import struct; assert struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
  py -3.11 -m venv .venv
  if errorlevel 1 goto fail
  goto packages
)
python -c "import tkinter, sys, struct; assert sys.version_info[:2] in [(3,11),(3,12)] and struct.calcsize('P')==8" >nul 2>&1
if not errorlevel 1 (
  python -m venv .venv
  if errorlevel 1 goto fail
  goto packages
)
echo Instala Python 3.12 de 64 bits con Tcl/Tk y Python Launcher.
echo Luego vuelve a ejecutar INSTALAR.bat.
choice /C SN /M "Abrir la pagina oficial de Python"
if errorlevel 2 goto fail
start "" "https://www.python.org/downloads/windows/"
goto fail
:packages
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" goto fail
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto fail
"%PY%" -m pip install --only-binary=:all: -r requirements.txt
if errorlevel 1 goto fail
"%PY%" -m pip check
if errorlevel 1 goto fail
"%PY%" verificar.py
if errorlevel 1 goto fail
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([IO.Path]::Combine([Environment]::GetFolderPath('Desktop'),'Subtitulador PRO.lnk')); $s.TargetPath=[IO.Path]::Combine((Get-Location).Path,'ABRIR.bat'); $s.WorkingDirectory=(Get-Location).Path; $s.Save()"
if errorlevel 1 echo No se pudo crear el acceso directo; usa ABRIR.bat.
echo.
echo INSTALACION COMPLETADA. Abre ABRIR.bat.
echo La primera transcripcion descargara el modelo de voz.
pause
exit /b 0
:fail
echo.
echo ERROR: La instalacion no termino. Envia una captura de esta ventana.
pause
exit /b 1

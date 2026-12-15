@echo off
setlocal
cd /d "%~dp0"
set "SRC=%LOCALAPPDATA%\SubtituladorPRO"
set "DST=%~dp0Mis_ajustes"
if not exist "%SRC%\config.json" if not exist "%SRC%\correcciones.json" (
  echo No se encontraron ajustes ni correcciones guardados en esta computadora.
  pause
  exit /b 1
)
if not exist "%DST%" (
  mkdir "%DST%"
  if errorlevel 1 goto fail
)
if exist "%SRC%\config.json" (
  copy /y "%SRC%\config.json" "%DST%\config.json" >nul
  if errorlevel 1 goto fail
)
if exist "%SRC%\correcciones.json" (
  copy /y "%SRC%\correcciones.json" "%DST%\correcciones.json" >nul
  if errorlevel 1 goto fail
)
echo Ajustes exportados a Mis_ajustes. Copia esa carpeta a la computadora nueva.
pause
exit /b 0
:fail
echo No se pudieron exportar todos los ajustes.
pause
exit /b 1

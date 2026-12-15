@echo off
setlocal
cd /d "%~dp0"
set "SRC=%~dp0Mis_ajustes"
set "DST=%LOCALAPPDATA%\SubtituladorPRO"
if not exist "%SRC%\config.json" if not exist "%SRC%\correcciones.json" (
  echo No hay archivos de ajustes en Mis_ajustes. Copia la carpeta desde la PC anterior.
  pause
  exit /b 1
)
echo Cierra el subtitulador antes de importar.
echo Los ajustes actuales se respaldaran antes de reemplazarlos.
choice /C SN /M "Importar ajustes y correcciones"
if errorlevel 2 exit /b 0
if not exist "%DST%" (
  mkdir "%DST%"
  if errorlevel 1 goto fail
)
if exist "%SRC%\config.json" (
  if exist "%DST%\config.json" (
    copy /y "%DST%\config.json" "%DST%\config.json.antes_de_importar.bak" >nul
    if errorlevel 1 goto fail
  )
  copy /y "%SRC%\config.json" "%DST%\config.json" >nul
  if errorlevel 1 goto fail
)
if exist "%SRC%\correcciones.json" (
  if exist "%DST%\correcciones.json" (
    copy /y "%DST%\correcciones.json" "%DST%\correcciones.json.antes_de_importar.bak" >nul
    if errorlevel 1 goto fail
  )
  copy /y "%SRC%\correcciones.json" "%DST%\correcciones.json" >nul
  if errorlevel 1 goto fail
)
echo Importacion completada. Abre ABRIR.bat.
pause
exit /b 0
:fail
echo Error al importar. Revisa los archivos y permisos.
pause
exit /b 1

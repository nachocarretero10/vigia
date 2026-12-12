@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Vigia - Policia Local CV
echo Revisando los boletines oficiales (menos de un minuto)...
echo.
python buscar.py --dias 120
if errorlevel 1 (
  echo.
  echo Algo ha fallado. Si no tienes Python, instalalo desde python.org y vuelve a probar.
  pause
  exit /b 1
)
start "" "%~dp0docs\index.html"

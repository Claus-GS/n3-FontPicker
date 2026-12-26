@echo off
rem Opens N3 Font. setup.ps1 makes the .venv folder and openn3display.txt.
cd /d "%~dp0"
if not exist openn3display.txt powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
if not exist openn3display.txt (pause & exit /b 1)
set /p OPENN3DISPLAY=<openn3display.txt
set "OPENN3DISPLAY_SRC=%OPENN3DISPLAY%\source\src"
set "OPENDJI_ROOT=%OPENN3DISPLAY%\opendji"
if "%~1"=="" (start "" ".venv\Scripts\pythonw.exe" "app\n3font_app.py") else (".venv\Scripts\python.exe" "app\n3font_app.py" %*)

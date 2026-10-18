@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set "REST=%*"
if /i "%~1"=="--no-gui" (
  set "REST="
  if not "%~2"=="" for /f "tokens=1,* delims= " %%a in ("%*") do set "REST=%%b"
)
if /i "%~1"=="--no-gui" (
  "%~dp0.venv\Scripts\python.exe" "%~dp0core\batch_analyze.py" %REST%
) else (
  "%~dp0.venv\Scripts\python.exe" "%~dp0core\batch_analyze_gui.py" %REST%
)
pause
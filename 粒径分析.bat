@echo off
chcp 65001 >nul
title SEM Particle Analysis
set "PYEXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYEXE%" (
    echo [ERROR] Virtual environment not found: .venv\Scripts\python.exe
    echo Please run: python -m venv .venv
    echo             .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" "%~1"
pause

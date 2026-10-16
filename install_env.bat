@echo off
chcp 65001 >nul
title NP-SAM Environment Setup
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
pause
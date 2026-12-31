@echo off
title Build TV Calendar.exe
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1" -Exe
echo.
pause

@echo off
cd /d "%~dp0"
powershell -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0internal\windows\Launch.ps1" -Configure
if errorlevel 1 pause

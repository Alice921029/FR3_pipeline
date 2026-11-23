@echo off
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0pipeline\windows\Run_SAM6D.ps1" %*
if errorlevel 1 pause

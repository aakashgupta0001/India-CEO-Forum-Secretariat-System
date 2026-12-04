@echo off
rem Double-click to start the application. Close this window to stop it.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
pause

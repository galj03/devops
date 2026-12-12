@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0kind.ps1" %*
exit /b %ERRORLEVEL%

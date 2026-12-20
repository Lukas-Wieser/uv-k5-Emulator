@echo off
cd /d "%~dp0"
"%~dp0python\python.exe" -m uvk5sim %*
if errorlevel 1 pause

@echo off
cd /d "%~dp0"
"%~dp0python\python.exe" -m uvk5sim --serial COM9 %*
if errorlevel 1 pause

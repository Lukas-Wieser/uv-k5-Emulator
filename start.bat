@echo off
cd /d "%~dp0"
"%~dp0python\python.exe" -m uvk5sim --uart-tcp 5039 --serial COM99 %*
if errorlevel 1 pause

@echo off
cd /d "%~dp0"
call "plugins\gitpulse\skills\gitpulse\launch.cmd"
if errorlevel 1 pause

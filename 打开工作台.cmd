@echo off
if not exist "%~dp0dist\Personal-Workbench\PersonalWorkbench.exe" goto build
"%~dp0dist\Personal-Workbench\PersonalWorkbench.exe"
exit /b %errorlevel%
:build
echo Build the source with build.ps1 or get the Windows installer:
echo https://github.com/ken0yuan/Personal-Workbench/releases/tag/v1.14.0
pause
exit /b 1

@echo off
setlocal
cd /d "%~dp0"
echo [1] Codex  [2] Claude Code  [3] Both
choice /C 123 /M "Install GitPulse to"
set "pick=%errorlevel%"
if "%pick%"=="1" goto codex
if "%pick%"=="2" goto claude
if not "%pick%"=="3" exit /b 1
:codex
call codex.cmd plugin marketplace add "%CD%"
call codex.cmd plugin add gitpulse@gitpulse-local
if errorlevel 1 goto fail
if "%pick%"=="1" goto done
:claude
call claude.cmd plugin marketplace add "%CD%"
call claude.cmd plugin install gitpulse@gitpulse-local
if errorlevel 1 goto fail
:done
echo Installed. Restart your client and open a new chat.
pause
exit /b 0
:fail
echo Installation failed. See log above.
pause
exit /b 1

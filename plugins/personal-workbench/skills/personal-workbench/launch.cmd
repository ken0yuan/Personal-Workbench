@echo off
setlocal DisableDelayedExpansion
"%~dp0..\..\PersonalWorkbench.Link.exe" window
exit /b %errorlevel%

@echo off
setlocal DisableDelayedExpansion
"%~dp0..\..\PersonalWorkbench.Link.exe" %*
exit /b %errorlevel%

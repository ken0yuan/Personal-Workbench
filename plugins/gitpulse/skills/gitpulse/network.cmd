@echo off
setlocal
for %%F in (python.exe) do set "gpPython=%%~$PATH:F"
if not defined gpPython goto conda
if /I "%gpPython%"=="%LOCALAPPDATA%\Microsoft\WindowsApps\python.exe" goto conda
"%gpPython%" -B -c "import PySide6,psutil" >nul 2>nul
if not errorlevel 1 goto start
:conda
for %%F in (conda.bat) do set "gpConda=%%~$PATH:F"
if not defined gpConda goto start
for %%F in ("%gpConda%") do set "gpRoot=%%~dpF.."
if not exist "%gpRoot%\python.exe" goto start
set "gpPython=%gpRoot%\python.exe"
set "PATH=%gpRoot%;%gpRoot%\Library\bin;%gpRoot%\Scripts;%PATH%"
:start
if not defined gpPython exit /b 1
"%gpPython%" -B "%~dp0network_api.py" %*
exit /b %errorlevel%

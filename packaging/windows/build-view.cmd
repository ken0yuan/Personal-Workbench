@echo off
setlocal DisableDelayedExpansion
if not defined GP_VCVARS goto compile
call "%GP_VCVARS%" >nul
if errorlevel 1 exit /b 1
:compile
cd /d "%GP_WORK%"
if errorlevel 1 exit /b 1
cl /nologo /EHsc /std:c++17 /utf-8 /O1 /MT /W3 /guard:cf /I sdk\build\native\include /LD "%GP_SOURCE%\view.cpp" ^
  sdk\build\native\x64\WebView2LoaderStatic.lib ole32.lib oleaut32.lib user32.lib advapi32.lib shlwapi.lib version.lib shell32.lib ^
  /link /DYNAMICBASE /NXCOMPAT /guard:cf /OPT:REF /OPT:ICF /OUT:"bundle\core\skills\personal-workbench\PersonalWorkbench.View.dll" /IMPLIB:view.lib
exit /b %errorlevel%

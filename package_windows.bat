@echo off
setlocal EnableExtensions
chcp 65001 >nul

REM Thin double-click entry for the FPI Windows package flow.
set "PROJECT_DIR=%~dp0"
for %%I in ("%PROJECT_DIR%.") do set "PROJECT_DIR=%%~fI"
cd /d "%PROJECT_DIR%" || goto :fail

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_DIR%\src\fpi\package\Package-Windows.ps1" %*
if errorlevel 1 goto :fail

echo.
if not defined NO_PAUSE pause
exit /b 0

:fail
echo.
echo [FAILED] Packaging failed. Check the log above.
if not defined NO_PAUSE pause
exit /b 1
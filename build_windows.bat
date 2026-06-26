@echo off
setlocal EnableExtensions
chcp 65001 >nul

REM One-click Windows build entry. It reuses the FPI PyInstaller build script.
set "PROJECT_DIR=%~dp0"
for %%I in ("%PROJECT_DIR%.") do set "PROJECT_DIR=%%~fI"
cd /d "%PROJECT_DIR%" || goto :fail
set "DIST_DIR=%PROJECT_DIR%\dist"

echo [INFO] Building Windows distribution...
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PROJECT_DIR%\src\fpi\package\Build-WindowsDist.ps1"
if errorlevel 1 goto :fail

set "APP_EXE="
for /f "usebackq delims=" %%I in (`powershell.exe -NoProfile -Command "$items = @(Get-ChildItem -LiteralPath $env:DIST_DIR -Filter '*.exe' -Recurse); $preferred = @($items | Where-Object { $_.BaseName -eq $_.Directory.Name }); if ($preferred.Count -gt 0) { $exe = $preferred[0].FullName } elseif ($items.Count -gt 0) { $exe = $items[0].FullName }; if ($exe) { $exe }"`) do set "APP_EXE=%%I"

if not defined APP_EXE (
    echo [WARN] Build completed, but no executable was found under dist.
    goto :done
)

echo.
echo [OK] Build completed.
echo [INFO] Executable: %APP_EXE%
if not exist "%APP_EXE%" (
    echo [FAILED] Executable path does not exist: %APP_EXE%
    goto :fail
)
echo.
set /p "RUN_CHOICE=Run it now? [y/N]: "
if /I "%RUN_CHOICE%"=="Y" (
    echo [INFO] Starting application...
    start "" "%APP_EXE%"
)

goto :done

:fail
echo.
echo [FAILED] Build failed. Check the log above.
if not defined NO_PAUSE pause
exit /b 1

:done
echo.
if not defined NO_PAUSE pause
exit /b 0
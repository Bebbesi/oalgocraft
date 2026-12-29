@echo off
setlocal
cd /d "%~dp0"

set "LAUNCHER_EXE=%~dp0launcher\bin\Release\net8.0-windows\OalgoCraft.Launcher.exe"
if exist "%LAUNCHER_EXE%" (
    dotnet --list-runtimes 2>nul | findstr /C:"Microsoft.WindowsDesktop.App 8." >nul
    if errorlevel 1 (
        echo OalgoCraft Launcher needs the .NET 8 Desktop Runtime.
        echo Install it, then run this file again.
        pause
        exit /b 1
    )
    start "" "%LAUNCHER_EXE%"
    exit /b 0
)

where dotnet >nul 2>nul
if errorlevel 1 (
    echo OalgoCraft Launcher needs the .NET 8 SDK for its first run.
    echo Install the .NET 8 SDK, then run this file again.
    pause
    exit /b 1
)

dotnet run --project "%~dp0launcher\OalgoCraft.Launcher.csproj" --configuration Release
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    pause
    exit /b %EXIT_CODE%
)

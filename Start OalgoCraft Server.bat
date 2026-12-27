@echo off
rem OalgoCraft Server: the GPUcraft-based server manager in serverlauncher\. It installs/updates the pack into a
rem server folder (default _dedicated\) through scripts\server_loader.py and runs the server with a console.
rem Headless alternative: python scripts\server_loader.py --help   (details in documentation\SERVER.md)
setlocal
cd /d "%~dp0"

set "SERVER_EXE=%~dp0serverlauncher\bin\Release\net8.0-windows\OalgoCraft.Server.exe"
if exist "%SERVER_EXE%" (
    dotnet --list-runtimes 2>nul | findstr /C:"Microsoft.WindowsDesktop.App 8." >nul
    if errorlevel 1 (
        echo OalgoCraft Server needs the .NET 8 Desktop Runtime.
        echo Install it, then run this file again.
        pause
        exit /b 1
    )
    start "" "%SERVER_EXE%"
    exit /b 0
)

where dotnet >nul 2>nul
if errorlevel 1 (
    echo OalgoCraft Server needs the .NET 8 SDK for its first run.
    echo Install the .NET 8 SDK, then run this file again.
    pause
    exit /b 1
)

dotnet run --project "%~dp0serverlauncher\NeoForgeServerManager.csproj" --configuration Release
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    pause
    exit /b %EXIT_CODE%
)

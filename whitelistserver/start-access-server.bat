@echo off
rem OalgoCraft access server: launcher whitelist and admin panel on port 6767.
cd /d "%~dp0"
python oalgo_access.py %*
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    pause
    exit /b %EXIT_CODE%
)

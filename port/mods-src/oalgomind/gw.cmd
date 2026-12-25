@echo off
rem Portable Gradle wrapper launcher for OalgoMind (MC 26.4 / NeoForge 26.4, JDK 25).
rem Set OALGO_JDK25 or JAVA_HOME if JDK 25 is not already on PATH.
setlocal
if defined OALGO_JDK25 (
  set "JAVA_HOME=%OALGO_JDK25%"
  set "PATH=%OALGO_JDK25%\bin;%PATH%"
)
call "%~dp0gradlew.bat" -p "%~dp0." --no-daemon %*
exit /b %ERRORLEVEL%

@echo off
rem Portable Gradle launcher for OalgoMind (MC 26.4 / NeoForge 26.4, JDK 25).
rem Set OALGO_JDK25 or JAVA_HOME if JDK 25 is not already on PATH.
rem Note: gradle-wrapper.jar is gitignored (*.jar) in this repository, so this
rem script automatically falls back to GRADLE_HOME or `gradle` on PATH.
setlocal
if defined OALGO_JDK25 (
  set "JAVA_HOME=%OALGO_JDK25%"
  set "PATH=%OALGO_JDK25%\bin;%PATH%"
)
if exist "%~dp0gradle\wrapper\gradle-wrapper.jar" (
  call "%~dp0gradlew.bat" -p "%~dp0." --no-daemon %*
  exit /b %ERRORLEVEL%
)
if defined GRADLE_HOME if exist "%GRADLE_HOME%\bin\gradle.bat" (
  call "%GRADLE_HOME%\bin\gradle.bat" -p "%~dp0." --no-daemon %*
  exit /b %ERRORLEVEL%
)
where gradle >NUL 2>&1
if %ERRORLEVEL% equ 0 (
  call gradle -p "%~dp0." --no-daemon %*
  exit /b %ERRORLEVEL%
)
if exist "%~dp0.gradle-dist\gradle-8.14.3\bin\gradle.bat" (
  call "%~dp0.gradle-dist\gradle-8.14.3\bin\gradle.bat" -p "%~dp0." --no-daemon %*
  exit /b %ERRORLEVEL%
)
echo [gw] Neither gradle\wrapper\gradle-wrapper.jar nor a Gradle 8.14.3 installation was found. 1>&2
echo [gw] Install Gradle 8.14.3+ (or set GRADLE_HOME) and re-run, or run `gradle wrapper --gradle-version 8.14.3`. 1>&2
exit /b 1

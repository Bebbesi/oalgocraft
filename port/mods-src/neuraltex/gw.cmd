@echo off
rem Portable Gradle launcher for Minecraft 26.4 / NeoForge 26.4 (JDK 25).
rem Set OALGO_JDK25 or JAVA_HOME if JDK 25 is not already on PATH.
rem Note: gradle-wrapper.jar is gitignored (*.jar) in this repository, so this
rem script automatically falls back to GRADLE_HOME or `gradle` on PATH.
setlocal
set "JDK25="
if defined OALGO_JDK25 set "JDK25=%OALGO_JDK25%"
if not defined JDK25 if defined JAVA_HOME set "JDK25=%JAVA_HOME%"
if defined JDK25 (
  if not exist "%JDK25%\bin\java.exe" (
    echo [gw] JDK 25 not found at "%JDK25%" - set OALGO_JDK25 or JAVA_HOME 1>&2
    exit /b 1
  )
  set "JAVA_HOME=%JDK25%"
  set "PATH=%JDK25%\bin;%PATH%"
)
if exist "%~dp0gradle\wrapper\gradle-wrapper.jar" (
  set "GRADLE_CMD=%~dp0gradlew.bat"
  goto :run
)
if defined GRADLE_HOME if exist "%GRADLE_HOME%\bin\gradle.bat" (
  set "GRADLE_CMD=%GRADLE_HOME%\bin\gradle.bat"
  goto :run
)
where gradle >NUL 2>&1
if errorlevel 1 (
  echo [gw] Neither gradle\wrapper\gradle-wrapper.jar nor a Gradle 9.4.1+ installation was found. 1>&2
  echo [gw] Install Gradle 9.4.1+ or set GRADLE_HOME and re-run. 1>&2
  exit /b 1
)
set "GRADLE_CMD=gradle"
:run
if defined JDK25 (
  call "%GRADLE_CMD%" -p "%~dp0." "-Dorg.gradle.java.home=%JDK25%" "-Porg.gradle.java.installations.paths=%JDK25%" "-Porg.gradle.java.installations.auto-download=false" %*
) else (
  call "%GRADLE_CMD%" -p "%~dp0." %*
)
exit /b %ERRORLEVEL%

# MC 26.4 Port Template

Reusable Gradle `9.9.4` + ModDevGradle `2.0.150` + NeoForge `26.4.0.32-beta` + Java `25` (`--release 25`, class major `69`) template.

## Build
```powershell
$env:JAVA_HOME = 'C:\Program Files\Eclipse Adoptium\jdk-25.0.5.10002-hotspot'
.\gradlew.bat build --no-daemon
```

## Wiring local 26.4 suites
Add `compileOnly name: '<JarBaseName>'` entries in `build.gradle`. Both flatDirs are preconfigured:
- `C:/oalgo_v3_test/game/mods` (read-only live 26.4 suites)
- `i:/Desktop/oalgo 25.12.2026/out/jars` (newly ported jars)

## Verify built JAR
```powershell
python "i:\Desktop\oalgo 25.12.2026\toolchain\verify_jar.py" build\libs\*.jar
```

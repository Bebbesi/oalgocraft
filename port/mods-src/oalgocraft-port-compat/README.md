# MC 26.4 Port Template

Reusable Gradle `9.9.4` + ModDevGradle `2.0.150` + NeoForge `26.4.0.32-beta` + Java `25` (`--release 25`, class major `69`) template.

## Build
```powershell
./gradlew build --no-daemon
```

## Wiring local 26.4 suites
Pass optional local flatDir paths via `-PoalgoBaseModsDir=<path>` / `-PoalgoOutJarsDir=<path>` (or env vars `OALGO_BASE_MODS_DIR` / `OALGO_OUT_JARS_DIR`) and add `compileOnly name: '<JarBaseName>'` entries in `build.gradle`.

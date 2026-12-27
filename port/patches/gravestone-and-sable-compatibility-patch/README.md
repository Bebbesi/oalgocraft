# Gravestone Sable Compat (`gravestone_sable_compat` 1.0.0)

- Output JAR: `gravestone_sable_compat-1.0.0-mc26.4.jar` (4312 bytes)
- SHA-256: `3a9895184b85e3a9e40e46561ef9b075dde3ef915c16f956b2dcbe5156ea6008`

## Changes
- Ported Gradle build to MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (--release 25)
- Compiled against live QoL-Bundle-26.4.jar (gravestone) and sable-companion-common-1.21.1-1.6.0.jar (compileOnly; removed duplicate jarJar)
- Verified DeathEvents#playerDeath invokes GraveUtils#getGraveStoneLocation(Level, BlockPos) in live QoL-Bundle-26.4.jar
- Updated gravestone_sable_compat.mixins.json: compatibilityLevel=JAVA_25, removed stale refmap
- Normalized pack.mcmeta and META-INF/neoforge.mods.toml

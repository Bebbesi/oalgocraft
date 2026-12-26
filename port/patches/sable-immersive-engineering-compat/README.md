# SableIEFix (`sableiefix` 1.0-SNAPSHOT)

- Output JAR: `sableiefix-1.0.0-mc26.4.jar` (4004 bytes)
- SHA-256: `5f90cdfd0d3ff7cce93b65fd2106fafad3a0b6c3d8a5797d7f5204d083bdb321`

## Changes
- Ported Gradle build to MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (--release 25)
- Compiled against live ImmersiveEngineering-Suite-26.4.jar (PostBlock)
- Verified PostBlock#hasArmFor(BlockPos, Direction, BlockGetter, Block) signature in live ImmersiveEngineering-Suite-26.4.jar
- Updated sableiefix.mixins.json: compatibilityLevel=JAVA_25
- Normalized pack.mcmeta and META-INF/neoforge.mods.toml

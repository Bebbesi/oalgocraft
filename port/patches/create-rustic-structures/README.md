# create-rustic-structures — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `create_rustic_structures-1.0.1-neoforge-1.21.1.jar`
- **Output JAR**: `create_rustic_structures-1.0.1-mc26.4.jar`
- **SHA-256**: `bbcce9af6137ec0b57a610bd8d0c966babf211dfb59f619e39ebc12fa2c5a450`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Recompiled `CreateRusticStructuresMod` with Java 25 (`--release 25`, bytecode major 69).
- Updated `create_rustic_structures.mixins.json` `compatibilityLevel` to `JAVA_25`.
- Updated `META-INF/neoforge.mods.toml` for `loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`.
- Updated `pack.mcmeta` to `min_format: [104, 0]`, `max_format: [129, 0]`.
- Length-preserving NBT patcher renamed 67 legacy `minecraft:generic.*` attribute IDs across structure `.nbt` files.

# adlods (26.4.1 -> 26.4.0.32-beta NeoForge, Java 25)

- **Mod ID**: `adlods`
- **Version**: `26.4.0.0`
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Java `25` (`--release 25`, bytecode major `69`)
- **Source**: `sources/adlods/decompiled` (from `adlods-26.4.1.0-neoforge-build.0005.jar`)
- **Output JAR**: `out/jars/adlods-26.4-26.4.0.0.jar`
- **Dependencies**: `forgeendertech >= 26.4.0.0` (`SharedLibs-Suite-26.4.jar`)
- **Self-check**: `PASS` — 95 classes, `max_major=69`, 0 errors, 0 warnings, 0 link problems (`verify_jar.py`)

## MC 26.4 Port Changes
- `Commands`: replaced 26.4.1-only `ServerOnlyCustomSuggestion` with `SuggestionProvider<CommandSourceStack>` + `SuggestionContext.suggest(...)` to match live `forgeendertech 26.4.0.0`.
- `AdLodsNeo`: added explicit event types on `LevelEvent.Load`/`Unload`, `ChunkEvent.Load`, `ChunkDataEvent.Load`; updated `ChunkDataEvent.Load` to use `event.getChunk().getPos()` (and guarded `instanceof ServerLevel`).
- Fixed Vineflower decompilation generics in `Deposit`, `Geode`, `Vein`, `Miscellaneous`, `FeatureDisabler`, `Indicator`.
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `forgeendertech [26.4.0.0,)`) and added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).

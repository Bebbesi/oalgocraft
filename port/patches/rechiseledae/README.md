# rechiseledae — MC 26.4 Port

- **Mod ID**: `rechiseledae`
- **Version**: `26.4-1.0.1`
- **Base**: Upstream `neoforge-26.3` branch (`sources/rechiseledae/repo_26_3`, commit `b55ce13`)
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major 69)
- **Dependencies**: `SuperMartijn642-Suite-26.4.jar` (`supermartijn642corelib`, `supermartijn642configlib`, `rechiseled`), `AE2-Suite-26.4.jar`, `JEI-Suite-26.4.jar`

## Changes
- `RechiseledAEBlocks` & `ChiselingPatternEncoderBlock`: `net.minecraft.world.level.block.SoundType` -> `net.minecraft.world.level.block.sounds.BlockSoundSets` (`STONE`, `METAL`).
- `RechiseledAEClient`: Removed obsolete `renderSlotContents` override (MC 26.4 `AbstractContainerScreen` uses `SlotWidget`s).
- `RechiseledAE`: Disabled call to `ChiselingPatternDataGenerators.register()` and excluded `ChiselingPatternDataGenerators.java` + `compat/rei/**` from compilation (REI is not installed; all 1614 generated asset/data files are bundled as-is).
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`) and `pack.mcmeta` (`pack_format: 104, min_format: 84, max_format: 129`).
- Verified 0 bad `minecraft:recipe_unlocked` advancements.

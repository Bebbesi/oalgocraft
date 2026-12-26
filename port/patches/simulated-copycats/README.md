# simulated-copycats (MC 26.4 Port)

- **Output JAR**: `out/jars/sim_copycats-1.3.2.jar`
- **Size**: `397,079` bytes
- **Classes**: `20` (`max_major=69`, `--release 25`)
- **SHA-256**: `E27D8C470743FAF3AAE727C378786C9BDA6C7151CE22787FEC29D0B7C7FF3E99`

## Summary of Changes
- Ported from MC 1.21.1 / NeoForge 21.1.228 to MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (major 69).
- Compiled against `Create-Suite-26.4.jar` (contains `create` + `copycats`), `Registrate-MC26.4-1.6.0+nknown.jar`, and `work/aero-deps/*.jar`.
- Added `.setId(...)` ResourceKeys to all block and item registrations in `BCBlocks` and `CopycatsCompat` (using per-block `Supplier<BlockBehaviour.Properties>`).
- Migrated `SoundType` -> `BlockSoundSets`, `FMLEnvironment.dist` -> `FMLEnvironment.getDist()`, `fallOn(..., double)` (moving bounce logic from removed `updateEntityAfterFallOn`), `BlockAndTintGetter` -> `BlockGetter`.
- Migrated `BCCopycatFullModel` to `BlockStateModel`/`BlockStateModelPart.collectParts`, `BCClientSetup` to `ModelEvent.ModifyBakingResult` `blockStateModels()` and `RegisterColorHandlersEvent.BlockTintSources`, and `BCCopycatBlockColor` to `BlockTintSource` (removed legacy `RegisterColorHandlersEvent.Item`).
- Flattened 37/37 recipes to MC 26.4 string ingredients and generated 38 `assets/sim_copycats/items/*.json` item definitions.
- Updated `META-INF/neoforge.mods.toml` and added `pack.mcmeta` (`[104,0]..[129,0]`).

## Verification
- `verify_jar.py`: 0 errors, 0 warnings (only expected `sable`/`aeronautics` link refs missing from base `check_jar_links.py` classpath).
- Zero GL/GLFW/GlStateManager calls.

# create-easy-structures — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `create_easy_structures-0.2a-neoforge-1.21.1.jar`
- **Output JAR**: `create_easy_structures-0.2a-mc26.4.jar`
- **SHA-256**: `460e365d822ade6272980fb6236d34a345ead13f897f8a7802aae7db9a835c33`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Updated `Destroyedtrack{1,2,3}Block`: constructor accepts `BlockBehaviour.Properties` (required for MC 26.4 `setId`), `SoundType.METAL` -> `BlockSoundSets.METAL`, `DirectionProperty` -> `EnumProperty<Direction>`, `propagatesSkylightDown(BlockState)`, `getLightDampening(BlockState)`, and 8-arg `updateShape(..., LevelReader, ScheduledTickAccess, ..., RandomSource)`.
- Updated `CreateEasyStructuresModBlocks` to `REGISTRY.registerBlock(...)` and `CreateEasyStructuresModItems` to `REGISTRY.registerSimpleBlockItem(...)`.
- Added MC 26.4 item model definitions `assets/create_easy_structures/items/destroyedtrack_{1,2,3}.json`.
- Removed legacy duplicate `data/minecraft/tags/blocks/` (kept `data/minecraft/tags/block/`).
- Updated `META-INF/neoforge.mods.toml` and `pack.mcmeta` (`[104,0]..[129,0]`). Recompiled with `--release 25`.

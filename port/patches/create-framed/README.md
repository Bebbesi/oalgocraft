# create-framed — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `createframed-1.21.1-1.8.2.jar`
- **Output JAR**: `createframed-1.8.2-mc26.4.jar`
- **SHA-256**: `90cb905727a7a58d7ed55a651c01254200f9fd0f64a00812c00005e229da8c5a`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Migrated all 31 Java classes from 1.21.1 to MC 26.4 / Create 6.0.11 / Catnip API (`Identifier`, `catnip.api.*`, `com.simibubi.create.foundation.render.MultiBufferSource`, `RenderTypes.*MovingBlock()`, `BlockSoundSets`, `Blocks.STAINED_GLASS.<color>()`, `Direction.getUnitVec3i()`, `level.getRandom()`, `getLightDampening`, 1-arg `propagatesSkylightDown`, `data.getBooleanOr`).
- Replaced removed `Item.getBurnTime` override on `KarpboardBlockItem` with `data/neoforge/data_maps/item/furnace_fuels.json` (4000 / 8000 ticks).
- Converted 745 recipe JSONs to MC 26.4 flat string ingredients and flat `{"id": ...}` results.
- Fixed 0 `minecraft:recipe_unlocked` advancements (`recipe` -> `recipes`).
- Generated 524 MC 26.4 item model definitions under `assets/createframed/items/*.json`.
- Updated `createframed.mixins.json` (`JAVA_25`, removed stale refmap), `pack.mcmeta` (`[104,0]..[129,0]`), and `META-INF/neoforge.mods.toml`.

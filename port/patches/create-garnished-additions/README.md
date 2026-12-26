# create-garnished-additions — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `garnished_additions-0.8.8+1.21.1-neoforged.jar`
- **Output JAR**: `garnished_additions-0.8.8-mc26.4.jar`
- **SHA-256**: `d97c1864033fdb4a6617eda819745d8b78949538ab5fd076d7882f66fad00d95`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Migrated all 157 Java classes to MC 26.4 / Create 6.0.11 / Garnished 26.4 (`Identifier`, `EntityTypes.*`, `ArmorMaterial`/`ArmorType`/`ToolMaterial`, `Item.Properties.{humanoidArmor,sword,pickaxe,axe,shovel,hoe,usingConvertsTo}`, `ItemUseAnimation`, `BlockSoundSets`, `BlockSetType.DEFAULT_WOOD`, `PushReaction.POPPED`, `noCollision()`, `isSolidRender()`, `spawnDestroyParticles(level, pos, state)`, `hand.asEquipmentSlot()`, `Feature`/`Registries.FEATURE`).
- Preserved `BlockBehaviour.Properties` (`setId`) in all block constructors.
- Updated `GarnishedAdditionsFluids` to `REGISTRATE.standardFluid(...)` (`BaseFlowingFluid`) and `GarnishedAdditionsCreativeModeTabs` to `BuiltInRegistries.ITEM.getValue(fluid.getBucket())`.
- Updated `DesolateSpreadItemMixin` target `place(Registry<Feature>, ...)` and `garnished_additions.mixins.json` (`JAVA_25`, removed stale refmap).
- Replaced removed `FurnaceFuelBurnTimeEvent` with `data/neoforge/data_maps/item/furnace_fuels.json` (9 fuel entries).
- Converted 254 recipe JSONs to MC 26.4 flat string ingredients and flat `{"id": ...}` results; fixed 0 JSON formatting issues and 0 `recipe_unlocked` advancements.
- Generated 185 MC 26.4 item model definitions under `assets/garnished_additions/items/*.json`.
- Updated `pack.mcmeta` (`[104,0]..[129,0]`) and `META-INF/neoforge.mods.toml`.

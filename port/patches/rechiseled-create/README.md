# rechiseled-create — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `rechiseledcreate-1.1.1-neoforge-mc1.21.jar`
- **Output JAR**: `rechiseledcreate-1.1.1-mc26.4.jar`
- **SHA-256**: `d35c321f8383749601c6d7f10e77c32681e81dceb81c7cdf69a59bb072e915b4`
- **Target**: MC 26.4 / NeoForge 26.4.0.32-beta / Java 25 (`--release 25`, bytecode major 69)

## Changes
- Excluded REI compat (REI not installed) and datagen-only providers (`MechanicalChiselDataGenerators`, `WoodTextureProvider`).
- Migrated `RechiseledCreate` (`new BlockEntityType<>(..., Set.of(...))`), `RechiseledCreateBlocks` (`BlockSoundSets`), `RechiseledCreateJEIPlugin` (`Identifier`, `IRecipeType` overload).
- Migrated `MechanicalChiselBlock` (`InteractionResult`, `PlacementHelpers`, `placeInLevel`, `Prediction.SERVER_ONLY`, `PushReaction.PUSH_PULL`, `stepOn`).
- Migrated `MechanicalChiselBlockEntity` (`Capabilities.Item.BLOCK`, `ItemStack.OPTIONAL_CODEC`, `getCompoundOrEmpty`/`getIntOr`, `Math.clamp`, `Direction.getApproximateNearest`, `ItemParticleOption(..., item)`).
- Migrated `MechanicalChiselRenderer` to `com.simibubi.create.foundation.render.MultiBufferSource` + `RenderTypes.solidMovingBlock()` (removed legacy `CustomRendererBakedModelWrapper` / `MechanicalChiselItemRenderer`).
- Converted 1 recipes, generated 242 `items/*.json`, fixed 0 JSONs and 1 advancements; updated `rechiseledcreate.mixins.json` (`JAVA_25`), `pack.mcmeta`, `neoforge.mods.toml`.

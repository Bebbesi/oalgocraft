# Create: Integrated Farming (`create_integrated_farming`) — MC 26.4 Port

- **Source**: `sources/create-integrated-farming/repo` (`1.4.5`, MC 1.21.1)
- **Target**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, Java `25` (`--release 25`, class major `69`), Vulkan
- **Artifact**: `out/jars/create_integrated_farming-1.4.5-mc26.4.jar` (`402,316` B, `115` classes)
- **SHA-256**: `406610F8BA72FD59AB57C607C53A43F7FA9811F24C92D7FEB5622EB6C931D1A3`
- **Verify**: `verify_jar.py` → **`PASS`** (`115 classes, max_major=69, errors=0, warnings=0`, `check_jar_links.py rc=0: 115 changed classes, 0 new problems`)

## Key Changes
1. **Metadata & Resources**:
   - `gradle.properties`, `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `create="[6.0.10,)"`, `create_dragons_plus="[1.11.9,)"`), `pack.mcmeta` (`min_format=[104,0]`, `max_format=[129,0]`).
   - Merged `src/generated/resources` into `src/main/resources`; removed obsolete `data/` datagen Java classes and `package-info.java` files using removed `FieldsAreNonnullByDefault`/`MethodsReturnNonnullByDefault`.
   - Removed BOM and datagen-only `RecipeProvider` entry from `META-INF/accesstransformer.cfg`.
   - Normalized 6 `minecraft:recipe_unlocked` advancements to `"recipes": [...]` arrays, flattened 6 legacy recipe ingredient objects, and generated 21 `assets/create_integrated_farming/items/*.json` item definitions.
   - Zero `neoforge:false` or `neoforge:item_exists` conditions.
2. **Create 6.0.11 / Catnip / Ponder / NeoForge 26.4 APIs**:
   - Remapped Catnip & Ponder packages (`net.createmod.catnip.api.*`, `net.createmod.ponder.api.client.*`, `net.createmod.ponder.impl.client.*`, `com.simibubi.create.foundation.render.*`, `com.simibubi.create.infrastructure.config.*`).
   - Migrated `VacuumHarvesterBlockEntity` and `AnimalRoostBlockEntity` from legacy `ItemStackHandler`/`IItemHandler` to `CreateItemStackHandler` + `ResourceHandler<ItemResource>` (`Capabilities.Item.BLOCK`), with `ItemHandlerWrapper` overriding both `insertItem(...)` and `insert(int, ItemResource, int, TransactionContext)`.
   - Moved `VacuumHarvesterRenderer` registration out of common `CIFBlockEntities` into client-only `CIFClient` via `RegisterEvent` on `ClientRegistries.BLOCK_ENTITY_RENDERER`.
   - Ported `RoostingCategory` to JEI 32.4 (`getWidth()`/`getHeight()`, `GuiGraphicsExtractor`, `0xFF` alpha text colors, `graphics.item(...)`).
   - Updated `ModConfig.Type.SERVER` -> `SYNCED`, `BreakBlockEvent`, `BlockSoundSets`, `EntityTypes`, `ChickenSoundVariants`, `GameRules.BLOCK_DROPS`/`MOB_DROPS`, `TagValueInput`, `ItemStackTemplate`, `IntProviders`, `FluidState#getType()`, `SuperByteBuffer#getTransforms()`, `RenderTypes.cutoutMovingBlock()`, `PlacementHelpers.register/get`, 8-arg `updateShape`, `affectNeighborsAfterRemoval`, `entityInside` 6-arg, `fallOn` double, `getAnalogOutputSignal` 4-arg.
3. **Mixins**:
   - Updated `create_integrated_farming.mixins.json` to `compatibilityLevel: "JAVA_25"`, no refmap.
   - Verified all 7 mixins against live `Create-Suite-26.4.jar` and MC 26.4 with `javap`; retargeted `SeatBlockMixin` from `updateEntityAfterFallOn` to `bounceOn(Level, BlockState, BlockPos, Entity, double)`.

## Caveats
- Optional `src/integration/<mod>` source sets were not merged (core mod + all installed-mod compat stubs in `ModIntegration` work cleanly).
- `VacuumHarvesterBlock`, `RoostBlock`, and `ChickenRoostBlock` `codec()` methods use `MapCodec.unit(...)` stubs (Create/MC 26.4 block codec registration).
- `RoostingCategory` renders the representative roost block via `GuiGraphicsExtractor#item` rather than `GuiGameElement`.
- `VacuumHarvesterRenderer.renderInContraption` uses `LightCoordsUtil.FULL_BRIGHT`.

# Create Connected: Encased — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `create_connected_encased`
- **Version**: `1.2.2-mc26.4`
- **Display Name**: `Create Connected: Encased`
- **Author**: `Rarin`
- **License**: `MIT`
- **Dependencies**: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.9,)`, `create_connected *`, `createcasing *`
- **Bytecode**: Java 25 (`--release 25`, class major `69`), 85 classes (65 java files)
- **Verification**: `verify_jar.py` PASS (`0 errors, 0 warnings, 0 new link problems`)

## Key Migration Changes
1. **Metadata (`gradle.properties`, `META-INF/neoforge.mods.toml`)**:
   - Restored real `mod_id`, `mod_version`, `mod_name`, author, MIT license, and required dependencies on `create`, `create_connected`, and `createcasing`.
2. **Catnip & Create 26.4 APIs**:
   - Updated imports to `net.createmod.catnip.api.*` (`FontHelper`, `Iterate`, `SpriteShifter`, `SuperByteBuffer`, `RegisteredObjectsHelper`).
   - Updated `CCEncased.registerCapabilities` to `Capabilities.Fluid.BLOCK` (NeoForge 26.4 `ResourceHandler<FluidResource>`).
   - Replaced removed `CatnipServices.PLATFORM` calls in `CCEncasedCreativeModeTabs` and `CCEncasedSprites` with `FMLEnvironment.getDist() == Dist.CLIENT`.
   - Updated `EncasedCreativeModeTabs.MAIN_TAB.getKey()` to `.getId()`.
   - Updated `RecaserChangeManager` to `CreateFluidTank.fill(fluid, true)` and `player.swing(InteractionHand.MAIN_HAND, SwingAnimation.DEFAULT, false)`.
   - Updated `ClientItemPredicates.make3dItemPredicate()` (removed `ItemRenderer`/`isGui3d` in MC 26.4) to safe `item -> false` fallback for creative tab ordering.
3. **MC 26.4 Block/Item/Registry APIs**:
   - Updated `CustomParallelGearboxBlock`/`CustomSixWayGearboxBlock` `getCloneItemStack` to MC 26.4 signature `(LevelReader, BlockPos, BlockState, boolean, Player)`.
   - Updated `CustomVerticalParallelGearboxItem`/`CustomVerticalSixWayGearboxItem` (`getDescriptionId()` is now `final`) to override `getName(ItemStack)` and `placeBlock(BlockPlaceContext, BlockState)` matching Create's `VerticalGearboxItem`.
   - Updated `CustomShearPinBlockEntity` `level.random` -> `level.getRandom()`.
   - Updated `SetBase` `Ingredient.of(tag)` to resolve `HolderSet<Item>` via `registries.lookupOrThrow(Registries.ITEM)`.
   - Updated `CTransmissionSets` `BuiltInRegistries.ITEM.get(...)` -> `.getOptional(...).orElse(Items.OAK_PLANKS)`.
   - Block/item registrations use `CreateRegistrate` 1.6 (automatically sets registry IDs).
4. **Mixin Audit (10/10 kept & verified against `Create-Suite-26.4.jar` and MC 26.4)**:
   - `BlockStressValuesMixin`, `BoilerDataMixin`, `FluidVesselItemMixin`, `OverstressClutchBlockEntityMixin`, `RecaserItemMixin`, `SteamEngineBlockEntityMixin` — targets & signatures verified.
   - `ChainCogWheelBlockMixin` — updated `updateShape` descriptor to `(BlockState, LevelReader, ScheduledTickAccess, BlockPos, Direction, BlockPos, BlockState, RandomSource)`.
   - `CreateCasingCommandMixin` — updated `BuiltInRegistries.BLOCK.get(k)` to `.getOptional(k).orElse(null)`.
   - `FluidVesselRendererMixin` (client) — updated `@WrapOperation` target from `net/createmod/catnip/render/CachedBuffers` to `com/simibubi/create/foundation/render/CachedBuffers` returning `net/createmod/catnip/api/client/render/SuperByteBuffer`.
   - `RotationPropagatorMixin` — updated `Direction.fromDelta` to `Direction.getNearest(..., null)`.
5. **Removed Obsolete Datagen**:
   - Removed `CCEncasedDatagen.java`, `CCEncasedBlockStateGens.java`, `CustomFluidVesselGenerator.java`, and `registries/data/` (pre-generated resources already bundled in `src/main/resources/`).
   - Stripped removed `.addLayer(...)` and datagen `.blockstate`/`.model` builder calls from `CCEncasedBlocks` and `CCEncasedItems`.

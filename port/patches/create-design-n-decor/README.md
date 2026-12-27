# create-design-n-decor (`dndecor`) — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Source JAR**: `Design-n-Decor-1.21.1-2.2b.jar`
- **Output JAR**: `dndecor-2.2b-mc26.4.jar`
- **Size**: `6,171,367` bytes
- **Classes**: `152` (bytecode major `69`, Java 25 `--release 25`)
- **Resources**: `10,467` (`.cache/` excluded; 1,107 recipes, 1,093 advs, 846 items pre-staged & verified)
- **SHA-256**: `3B0FC7A961C5C456883B3CAC901CFD9AA0BB799E14E4675B39D359BF7F313377`
- **Verification**: `toolchain/verify_jar.py` -> `PASS` (`errors=0, warnings=0, 152 changed classes, 0 new problems`)
- **Changed Java files**: `87` modified, `8` datagen-only removed

## Key Changes
- **Metadata**: Restored real mod metadata in `gradle.properties` & `META-INF/neoforge.mods.toml` (`modId="dndecor"`, `version="2.2b-mc26.4"`, `displayName="Design n' Decor"`, `authors="LopyLuna, DrMangoTea"`, `license="MIT & ARR"`), deps `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.0,)`. Cleaned `dndecor.mixins.json` (`compatibilityLevel: "JAVA_25"`, no stale refmap, 18 common + 1 client mixin).
- **Mixin Audit (19/19 checked via `javap -p -s` against `Create-Suite-26.4.jar`)**:
  - `BeltBlockEntityAccessor`: `itemHandler` updated from `IItemHandler` to `ResourceHandler<ItemResource>`.
  - `BeltBlockMixin`: `onRemove` -> `affectNeighborsAfterRemoval`, `updateEntityAfterFallOn` -> `bounceOn`, `getCloneItemStack` updated to 26.4 `(LevelReader, BlockPos, BlockState, boolean, Player)ItemStack` descriptor.
  - `CrushingWheelControllerBlockMixin`: `lambda$updateSpeed$1` -> `lambda$updateSpeed$0`.
  - Removed `@Debug(export=true)` annotations from mixins to prevent `.mixin.out/` dumps.
  - Verified `FlapDisplayBlockEntity` LVT `blockState` local slot and all remaining 15 mixins match live 26.4 signatures.
- **Catnip / Create 6.0.11 / NeoForge 26.4 / MC 26.4 APIs**:
  - Remapped moved Catnip packages (`net.createmod.catnip.api.*`), Create `CachedBuffers` (`com.simibubi.create.foundation.render.CachedBuffers`), `CreateSuperByteBuffer` rotate/transform APIs.
  - Replaced `javax.annotation.*` / `org.jetbrains.annotations.*` with `org.jspecify.annotations.*`; removed `ParametersAreNonnullByDefault` / `MethodsReturnNonnullByDefault`.
  - Migrated `BlockSoundSet` -> `ResourceKey<BlockSoundSet>` (`BlockSoundSets.*`), `SoundEvents.*` `BlockSoundCollection` accessors, `Items.WOOL.white()`, `Blocks.COPPER_BLOCK.weathering().unaffected()`, `DirectionProperty` -> `EnumProperty<Direction>`, `net.minecraft.Util` -> `net.minecraft.util.Util`, `FastColor.ARGB32` -> `ARGB`, `LightTexture` -> `LightCoordsUtil`, `Mth.clamp` -> `Math.clamp`, `level.random` -> `level.getRandom()`.
  - Migrated `DyedContainerBE` & `DyedContainerStorage` to NeoForge 26.4 Transfer API (`Capabilities.Item.BLOCK`, `ResourceHandler<ItemResource>`, `CombinedResourceHandler`, `CreateItemStackHandler`).
  - Updated `updateShape`, `neighborChanged(Orientation)`, `getOcclusionShape`, `affectNeighborsAfterRemoval`, `getCloneItemStack`, `getAnalogOutputSignal`, `fallOn(double)`, `RenderShape.INVISIBLE`, `InteractionResult.TRY_WITH_EMPTY_HAND`/`PASS`, `ItemCooldowns.addCooldown(ItemStack, int)`, `DyeColor.getColor(stack)`, `DeferredHolder.key()`, `PlacementHelpers.register` / `PlacementOffset.placeInLevel`, and `DustParticleOptions(0xFFFF0000, alpha)`.
  - Fixed copy-paste `CODEC` bug in `BreakerSwitchBlock`/`SteppedLeverBlock` (removed obsolete `CODEC`/`codec()`).
  - Removed optional `dye_depot` hard compile references (`isDyeDepotColor` returns `false`; `DYE_DEPOT = false`).
- **Rendering & Gate 3/4 Safety**:
  - Updated all 6 renderers (`BoilerRenderer`, `BreakerSwitchRenderer`, `SteppedLeverRenderer`, `MillstoneTypeRenderer`, `DnDCogwheelRenderer`, `FullBeltRenderer`, `TextPlateRenderer`) to `SafeBlockEntityRenderer` + `RenderTypes.*MovingBlock()`.
  - `TextPlateRenderer` submits real outlined text via `MultiBufferSource.getCollector().submitText(...)` with explicit `0xFF` alpha colors.
  - Removed `BlockAndTintGetter` `shouldDisplayFluidOverlay` client leak from `BoilerStructureBlock`.
  - Bytecode audit confirmed `max_major=69`, zero OpenGL/GLFW/GlStateManager refs, zero `dev/oalgocraft/port` refs.
- **Datagen-only cleanup**:
  - Stubbed `DnDecorDatagen` and stripped `.blockstate(...)` / `.recipe(...)` / `.addLayer(...)` datagen builder calls (keeping all runtime block/item/BE/CT/tag/loot/creative-tab registrations intact); removed 8 unreferenced datagen-only source files: `dev/lopyluna/dndecor/content/blocks/diagonal_girder/DiagonalGirderGenerator.java`, `dev/lopyluna/dndecor/content/blocks/full_belt/FullBeltGenerator.java`, `dev/lopyluna/dndecor/content/datagen/DatagenTags.java`, `dev/lopyluna/dndecor/content/datagen/DnDecorDatamapProvider.java`, `dev/lopyluna/dndecor/content/datagen/DnDecorRecipeProvider.java`, `dev/lopyluna/dndecor/content/datagen/recipes/DeployGen.java`, `dev/lopyluna/dndecor/content/datagen/recipes/WashingGen.java`, `dev/lopyluna/dndecor/DnDecorBlockStateGen.java`.

## Caveats
- 3 benign javac deprecation-for-removal warnings remain (`VecHelper.getCoordinate` in `DyedContainerItem`, `VecHelper.getCenterOf` in `FullBeltConnectorItem`).
- `TextPlateBlock` `spawnDestroyParticles`/`getSoundType` overrides and `BoilerStructureBlock` `ParticleEngine.crack` call were removed because those MC 1.21.1 hooks were removed in MC 26.4.
- `dye_depot` integration is disabled (`DYE_DEPOT = false`) since `dye_depot` is not in the MC 26.4 target stack.

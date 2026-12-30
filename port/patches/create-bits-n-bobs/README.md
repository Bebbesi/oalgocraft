# Create: Bits 'n' Bobs (`bits_n_bobs` `2.3.5`) — MC 26.4 Port

- **Mod ID**: `bits_n_bobs`
- **Version**: `2.3.5` (targeting MC `26.4`, NeoForge `26.4.0.32-beta`, Create `6.0.11`, Java `25`, bytecode major `69`, Vulkan)
- **Output JAR**: `out/jars/bits_n_bobs-26.4-2.3.5.jar` (`2,362,227` bytes, `378` compiled classes)
- **SHA-256**: `721B03FADE1C37274071DBBD3ADCCE543E187308D6907BF8655CAF969BB11B5A`
- **Required Runtime Dependencies**: `create` (`[6.0.11,)`), `azimuth` (`1.4.10-mc26.4`), `struts` (`1.3.1-mc26.4`)
- **Optional Compile Compat**: `CC-Suite-26.4` (CC:Tweaked), `JEI-Suite-26.4`, `sable-companion-common-1.21.1-1.6.0.jar`, `Registrate-MC26.4-1.6.0+nknown.jar`

## Verification Summary
- Gradle build: `BUILD SUCCESSFUL` (`--release 25`, 0 errors, 7 deprecation/unchecked warnings)
- `verify_jar.py`: `[PASS] bits_n_bobs-26.4-2.3.5.jar: 378 classes, max_major=69, errors=0, warnings=0`
- Strict JSON / `pack.mcmeta` (`[104, 0]..[129, 0]`) / advancement / recipe / plural-dir / `items/*.json` clean.
- Zero `org/lwjgl/opengl/`, `org/lwjgl/opengles/`, `org/lwjgl/glfw/`, `GlStateManager`, or `blaze3d/opengl/` references.
- `check_jar_links.py`: 0 missing MC/NeoForge/Create/Registrate/JEI/CC/Sable symbols (only references to `com/cake/azimuth/*` and `com/cake/struts/*` which are staged separately in `out/jars/`).

## Key Porting Changes
1. **Dependencies & Build**: Wired `CC-Suite-26.4` and `sable-companion-common-1.21.1-1.6.0.jar` as `compileOnly` alongside `Create-Suite-26.4`, `JEI-Suite-26.4`, `azimuth-1.4.10-mc26.4`, `struts-1.3.1-mc26.4`, and `Registrate-MC26.4-1.6.0+nknown.jar`.
2. **Catnip / Ponder / Create 6.0.11 Remaps**: Migrated 120+ files from legacy `net.createmod.catnip.*` / `net.createmod.ponder.*` to `api.client.*` / `impl.*` / `com.simibubi.create.foundation.networking.*` / `com.simibubi.create.foundation.render.CachedBuffers` / `CreateLang.builder()` / `PonderScene.getLevel()` / `PlacementHelpers.register()` returning `IPlacementHelper` / `PlacementOffset.placeInLevel(...)`.
3. **Weak-keyed World Cache & JSON Helper**:
   - Added `BnbWorldAttached<T>` (`WeakHashMap<LevelAccessor, T>`) replacing removed Catnip `WorldAttached` to avoid `ClientLevel` leaks.
   - Added `BnbJsonComponents` (`ComponentSerialization.CODEC` + `JsonOps.INSTANCE`) replacing removed `Component.Serializer`.
4. **MC 26.4 / NeoForge 26.4 APIs**:
   - `Identifier`, `GuiGraphicsExtractor` (`0xFF` alpha text colors, `.item(...)`, 1-arg `extractBackground`/`extractRenderState`), SDL3 1-based `MouseButtonEvent.isRightMouse()`, `DragInteractionScreen` rewritten with zero GLFW calls.
   - `LightCoordsUtil`, `ARGB`, `BlockSoundSet`/`BlockSoundSets`, `ColorCollection.pick(DyeColor)`, `DataComponents.DYE`, `Prediction.SERVER_ONLY`, `EnumProperty<Direction>`, `Permissions.COMMANDS_GAMEMASTER`, `FMLLoader.getCurrent()`, `TagValueInput.create(ProblemReporter.DISCARDING, ...)`, `MatchBlock`, `ints.ConstantValue`.
   - `Optional`-returning `CompoundTag` getters migrated to `*Or(...)` / `*OrEmpty(...)`.
   - `BlockBehaviour` overrides updated (`affectNeighborsAfterRemoval`, 8-arg `updateShape`, `Orientation` `neighborChanged`, 1-arg `propagatesSkylightDown`, 4-arg `getCloneItemStack`, 4-arg `isViewBlocking`, 1-arg `emissiveRendering`).
   - `PonderflatLevelSource` updated to 26.4 `ChunkGenerator` (`buildTerrain`, `NoiseColumn(minY, 0)`, `addDebugScreenInfo(..., SamplerContext)`).
   - `CogwheelChainWholeShape.line(...)` updated with `.setLineWidth(1.5f)` for Vulkan `RenderTypes.linesTranslucent()`.
   - `EntityType.Builder.clientTrackingRange`/`updateInterval`/`dontTrackDeltas`, `EntityRenderer<? super T, ?>`, `BnbPackets` version `"1"`.
5. **Models & Rendering**:
   - `BakedModelWrapperWithData`, `BakedModelHelper.generateModel(...)`, `BakedQuadHelper` (`extractVertices`, `getSprite`, `cloneWithCustomGeometryAndSprite`, `getQuads`), `BakedQuad` record (`direction()`, `materialInfo()`), `ModelManager.getBlockStateModelSet()`, `AtlasManager.getAtlasOrThrow(...)`, `PrimitiveTopology.QUADS`, `BlockModelBuilder`, `Materials.CUTOUT_BLOCK`, `RenderTypes.*`.
   - `GenericNixieDisplayBoardRenderer` updated to `Font.prepareText(...)` and `0xFF000000` ARGB alpha.
   - `ChainPulleyRenderer` updated to `CreateSuperByteBuffer`.
6. **Mixins & Obsolete Datagen/UI Cleanup**:
   - Moved `FluidTankRendererMixin`, `FluidValveRendererMixin`, `dyeable.simple.PipeAttachmentModelMixin`, and `compat.cogwheel_material.createcasing.CreativeCogwheelVisualMixin` into `"client"` in `bits_n_bobs.mixins.json`.
   - Removed 5 dead/incompatible mixins: `compat.createcasing.ItemChangeBlockManagerMixin` (`createcasing` refactored `ItemChangeBlockManager` -> `RecaserChangeManager`), `compat.cogwheel_material.createadditionallogistics.*` (mod not installed), `SubMenuConfigScreenMixin` + `ConfigChangeAccessor` (Catnip config UI removed), and `GuiGameElementMixin` (stale descriptor).
   - Removed unused config UI bridge classes (`BnbFeatureGroupEntry`, `BnbConfigBridge`), `CreateBitsnBobsData`, and 6 obsolete `*BlockStateGen*` files; stripped datagen-only Registrate callbacks from `BnbTags`, `BnbPaletteBlockPartial`, `BnbPaletteBlockPattern`, `BnbPalettesVariantEntry`, `BnbBuilderTransformers`, `BnbKineticBlocks`, `BnbTrinketBlocks`, `BnbDecorativeBlocks`, `BnbBracketBlocks`, and `BnbEncasedBlockLists`.
   - Added explicit `modid = CreateBitsnBobs.MOD_ID` on `@EventBusSubscriber` annotations in `CreateBitsnBobsClient` and `ClientEvents`.

## Known Caveats
- **Runtime Gate 3/4 checks recommended**:
  - `LightBlock`, `GenericNixieDisplayBlock`, `CogwheelChainCarriageBlock`, `ThrottleLeverBlock`, `GiganticCogwheelSatelliteBlock` use `MapCodec.unit(() -> { throw new UnsupportedOperationException(); })` for removed `simpleCodec(...)` (only matters if block codec serialization is invoked).
  - `GenericNixieDisplayBoardRenderer.renderUsingNormalFont` calls `fontRenderer.prepareText(...)` without visiting a `Font.GlyphVisitor` (special nixie sub-atlas glyphs render normally; vanilla fallback font glyphs won't emit vertices in world until wired through `SubmitNodeCollector.submitText`).
  - `ClientEvents.registerPresetEditors` was removed (MC/NF 26.4 dropped `RegisterPresetEditorsEvent`).
  - `DragInteractionScreen` no longer warps the cursor to screen center (SDL3/zero-GLFW port tracks raw screen Y deltas while right mouse button is held).

## Chain Pulley and Headlamp Fix (2026-12-30)
- `ChainPulleyRenderer`: creates the `PulleyRenderState` that its `extractSafe` expects and draws it in `submitSafe`. Before, the client crashed with a `ClassCastException`.
- `BnbSpriteShifts.CHAIN_ROPE`: `minecraft:block/chain` is `minecraft:block/iron_chain` in MC 26.4, so the moving chain was invisible.
- `HeadlampBlockEntity`: uses `FallbackComputerBehaviour`, because `ComputerCraftProxy.behaviour` throws for blocks that are not Create's own when CC:Tweaked is installed.
- Applied to `Create-Suite-26.4.jar` by `port/tools/patch_bnb_chain_pulley_headlamp_26_4.py`.

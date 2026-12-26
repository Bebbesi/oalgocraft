# More Propulsion (`morepropulsion`) — MC 26.4 Port

- **Mod ID**: `morepropulsion`
- **Version**: `1.8.3`
- **Target Stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` (`Create-Suite-26.4.jar`) / JEI `32.4.0.8` (`JEI-Suite-26.4.jar`) / Sable `2.0.7` / Simulated `1.3.2` / Java 25 (`--release 25`, bytecode major `69`) / Vulkan + SDL3
- **Output JAR**: `out/jars/morepropulsion-neoforge-26.4-1.8.3.jar`
- **Size**: `981,730` bytes (`473` entries, `85` classes, `292` JSON/mcmeta files)
- **SHA-256**: `D69D068E13C016B1A9537022AACFA47B33A3C1278CE079D6373227B715B2B5BA`
- **Mixins**: None
- **Unified diff**: `changes.patch.txt`

## Verification

`python toolchain/verify_jar.py out/jars/morepropulsion-neoforge-26.4-1.8.3.jar`:
- `[PASS] morepropulsion-neoforge-26.4-1.8.3.jar: 85 classes, max_major=69, errors=0, warnings=0`
- `check_jar_links.py`: 0 non-Sable errors. The single reported missing class is the expected external dependency:
  - `EngineMountBlockEntity$EngineMountPropeller.getCurrentAirPressure -> dev/ryanhcode/sable/api/block/propeller/BlockEntityPropeller` (present in `sable-neoforge-26.4-2.0.7.jar`, which is absent from `C:\oalgo_v3_test\game\mods\`).
- `0` bad JSON/mcmeta files, `0` unflattened `mechanical_crafting` recipes (`38/38`), `45/45` `assets/morepropulsion/items/*.json` item definitions generated.
- `0` OpenGL / GLES / GLFW / `GlStateManager` / `blaze3d/opengl` references; `0` static `ClientLevel` leaks.
- Compile: `BUILD SUCCESSFUL`, `0` errors, `4` benign JEI `[removal]` deprecation warnings.

## Summary of Changes

### Core & Registration (`MorePropulsion.java`, `MorePropulsionClient.java`)
- Replaced `ResourceLocation` with `Identifier`, `ModConfig.Type.SERVER` with `Type.SYNCED`, `SoundType.COPPER` with `BlockSoundSets.COPPER`, and `BlockEntityType.Builder.of(...)` with `new BlockEntityType<>(...)`.
- Added `.setId(ResourceKey)` on all block and item `Properties` (including `kerosene_bucket`).
- Removed deprecated `FluidType` / `BaseFlowingFluid.Source` / `BaseFlowingFluid.Flowing` registration; registered `KEROSENE` as a single `BaseFlowingFluid` subclass with `Fluid.Properties.of()` and `ExtendedFluidProperties` (`descriptionId`, `SoundActions.BUCKET_EMPTY`).
- Switched capability registration to `Capabilities.Fluid.BLOCK`, `Capabilities.Item.BLOCK`, and `Capabilities.Fluid.ITEM` with `BucketResourceHandler`.
- Migrated client BER and particle provider registration to NeoForge 26.4 `DependentDeferredRegister.createBlockEntityRenderers(...)` and `DependentDeferredRegister.createParticleProviders(...)` (registered on `modEventBus`).
- Migrated fluid client extension to `IClientFluidExtensions` (overlay texture). Removed legacy `DynamicFluidContainerModel.Colors` item color handler.

### Creative Tab (`MorePropulsionCreativeTab.java`, `MorePropulsionCreativeTabRenderer.java`)
- Preserved exact ARGB color constants from the original mod (with `0xFF` alpha forced on all `graphics.text(...)` calls).
- Replaced `ContainerScreenEvent.Render.Foreground` with `ScreenEvent.Render.Foreground`, `GuiGraphics` with `GuiGraphicsExtractor`, `GuiPipeline.TEXTURED` on `blitSprite`, `Matrix3x2fStack` (`pushMatrix`/`popMatrix`/2D `translate`/`scale`), `nextStratum()`, `screen.getLeftPos()`/`getTopPos()`, and `mc.mouseHandler.getScaledXPos/YPos(...)`.
- Updated `SimulatedCreativeTab` reflective lookup to `(GuiGraphicsExtractor, Component, int, int, int, int)` and `(Identifier, boolean)` matching `simulated-neoforge-26.4-1.3.2.jar`.

### Blocks, BlockEntities & Transfer API
- Migrated all `ItemInteractionResult` / `sidedSuccess` / `PASS_TO_DEFAULT_BLOCK_INTERACTION` to `InteractionResult.SUCCESS` / `TRY_WITH_EMPTY_HAND`.
- Updated `neighborChanged` to `Orientation`, `updateShape` to 8-arg signature, `getOcclusionShape(BlockState)` to 1-arg, `DirectionProperty` to `EnumProperty<Direction>`, `isClientSide` to `isClientSide()`, `Mth.clamp` to `Math.clamp`, `player.displayClientMessage` to `sendOverlayMessage`, `BlockPos.getCenter()` to `Vec3.atCenterOf`, `Direction.getNormal()` to `getUnitVec3i()`, `serverLevel.random` to `getRandom()`, and removed removed `DirectionalBlock.codec()` overrides.
- Updated `EngineMountBlockEntity` to `ValueInput`/`ValueOutput` serialization, `getUpdateTag(HolderGetter.Provider)`, `BlockEntityPropeller.super.getCurrentAirPressure()`, and `ResourceHandler<FluidResource>` backed by `SnapshotJournal<FuelSnapshot>` for transactional fuel insertion.
- Updated `CentrifugeBlockEntity` to `CreateItemStackHandler`, `CreateFluidTank`, and `ResourceHandler<FluidResource>` output wrapper, plus MC 26.4 `CompoundTag.getCompoundOrEmpty`/`getFloatOr`.
- Updated `CopycatCasingMaterial` to `CompoundTag.getCompound(TAG_KEY)` returning `Optional<CompoundTag>`.
- Updated `KeroseneIgnitionHandler` to pass `event.getHand()` to `stack.hurtAndBreak(...)` and guard nullable `face`.
- Updated `KeroseneBucketItem` (removed legacy `getBurnTime` override; see Caveats).

### Renderers & Particles
- Migrated all 7 BERs (`AfterburnerRenderer`, `EngineInletRenderer`, `EngineNozzleRenderer`, `CombustionChamberRenderer`, `CentrifugeRenderer`, `CompressorRenderer`, `TurbineRenderer`) to `com.simibubi.create.foundation.render.CachedBuffers`, `MultiBufferSource`, `CreateSuperByteBuffer`, `net.createmod.catnip.api.client.render.SuperByteBuffer`, `RenderTypes.solidMovingBlock()`/`translucentMovingBlock()`, `PoseStack.rotateDegrees(Axis, float)`, and explicit `translate(±0.5F, ±0.5F, ±0.5F)` instead of `center()`/`uncenter()`.
- Rewrote `CopycatCasingRenderer` to render casing cuboids and inlet panels via `CachedBuffers.block(material)` instead of removed `BlockRenderDispatcher` / `BakedModel` / `RenderTypeHelper` / `ModelData`.
- Updated `EngineVisualRotation` to `net.createmod.catnip.api.client.animation.AnimationTickHolder.getRenderTime()`.
- Migrated all 5 particle classes (`ContinuousExhaustParticle`, `EngineExhaustCoreParticle`, `EngineExhaustParticle`, `TurbojetExhaustParticle`, `KeroseneSmokeParticle`) to `SingleQuadParticle`, `SingleQuadParticle.Layer.TRANSLUCENT`, `RandomSource` provider param, and `getLightCoords(float)`.

### Ponder & JEI Compat
- Migrated Ponder classes to `net.createmod.ponder.api.client.*`, `net.createmod.catnip.api.math.Pointing`, `Identifier`, and `CreateFluidTank.fill(FluidStack, boolean)`.
- Migrated JEI plugin/category to `Identifier`, `GuiGraphicsExtractor`, `IRecipeType`, and added `getIdentifier(...)`.

### Resources
- Flattened all `38/38` `data/morepropulsion/recipe/mechanical_crafting/*.json` `key` entries from `{"item": "..."}` to flat strings.
- Generated `45/45` `assets/morepropulsion/items/<id>.json` item definitions (`minecraft:model`).
- Verified `pack.mcmeta` (`[104, 0]`..`[129, 0]`) and `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`).
- Kept `assets/morepropulsion/models/item/centrifuge.json` (`neoforge:composite`) and `kerosene_bucket.json` (`neoforge:fluid_container`) — both model loaders remain present in NeoForge 26.4.

## Caveats
- **Furnace fuel burn time**: `KeroseneBucketItem#getBurnTime` (60000 ticks) was removed in MC 26.4 and `NeoForgeDataMaps.FURNACE_FUELS` is absent in NeoForge `26.4.0.32-beta`, so the bucket no longer acts as a vanilla furnace fuel without a 26.4 fuel-value hook.
- **Fluid world tinting**: `FluidType` / `IClientFluidTypeExtensions` tint callbacks were removed in NeoForge 26.4; kerosene currently inherits water overlay/default rendering without custom amber tinting (`FluidTintSources` / `RegisterFluidModelsEvent` not wired).
- **Copycat inlet panel quads**: `CopycatCasingRenderer.renderEngineInletCasing` renders thin full-block cuboids via `CachedBuffers.block(material)` instead of extracting only `Direction.UP` quads from a `BakedModel`.
- **JEI warnings**: 4 benign `[removal]` deprecation warnings in `CentrifugeRecipeCategory` / `MorePropulsionJeiPlugin` (`getRegistryName`, `addFluidStack`, `addItemStack`, `addRecipeCatalysts`).
- **Sable / live boot**: Compiled and link-checked against `work/aero-deps/*` and `C:\oalgo_v3_test\game\mods\`; not yet live-booted in Gate 3/4.

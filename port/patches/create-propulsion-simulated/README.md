# Create Propulsion: Simulated — MC 26.4 Port

- **Mod ID**: `createpropulsion`
- **Target Version**: `2.1-mc26.4`
- **JAR**: `out/jars/createpropulsion-2.1-mc26.4.jar` (`2,297,389` bytes, `504` classes, `max_major=69`)
- **SHA-256**: `865B87D1D6311561FC8C6CCC86ED4F2E87A8134053974AF05CE5639E90070593`
- **Stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Sable `2.0.7` / Create-Aeronautics `1.3.2` / Simulated `1.3.2` / Veil `4.4.1` / Java `25` (`--release 25`) / Vulkan + SDL3

## Summary of Changes

1. **Dependencies & Build (`build.gradle`, `gradle.properties`)**:
   - Ported to `net.neoforged.moddev` `2.0.150`, Java 25 (`--release 25`), `org.gradle.daemon=false`, `-Xmx3G`.
   - Wired `compileOnly` against `work/aero-deps/{sable,veil,aeronautics,offroad,simulated}`, `Create-Suite-26.4.jar`, `Mekanism-Suite-26.4.jar`, `ImmersiveEngineering-Suite-26.4.jar`, `CC-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, `KubeJS-Suite-26.4.jar`, `out/jars/{createbigcannons,tfmg}`, and `toolchain/nested_libs/{Registrate,sable-companion,mixinextras,conditional-mixin}`.
2. **Vulkan / OpenGL Removal & Rendering**:
   - Replaced custom GL/ShaderInstance/FBO passes (`PlumeShaders`, `PlumeRenderType`, `PlumeLightPass`, `PlumeRenderer`, `GForceScreenPass`, `WorldEffectPass`, `VectorCoreFlashRenderType`, `FlywheelProgramPrewarm`, `AerodynamicsDebugRenderer`, `DebugRenderer`, `LidarDebugRenderer`, `ToolgunLaserHandler`, `PropulsionRenderTypes`, `SonicBoomEffects`) with Vulkan-safe stubs or vanilla `RenderTypes`.
   - Removed GL11C/GL15C reflection hack in `PlumeGlow` (kept Veil `PointLightData` path).
   - Ported `PropulsionIcons`, `PropulsionCreativeTabRenderer`, `LidarScreen`, `ActivationLinkScreen`, `GForceEffects` to `GuiGraphicsExtractor` (`Matrix3x2fStack`, `GuiPipeline.TEXTURED`, `0xFF` alpha text).
   - Wired `ModClientEvents` via `RegisterEvent` against MC 26.4 `ClientRegistries.{BLOCK_ENTITY_RENDERER,MENU_SCREEN,PARTICLE_PROVIDER}`.
   - Remapped `MultiBufferSource` to Create's `com.simibubi.create.foundation.render.MultiBufferSource` and `CachedBuffers` to `com.simibubi.create.foundation.render.CachedBuffers`.
   - Ported `PoseStack.mulPose(Quaternionf)` -> `rotate(...)`, `Direction.getNormal()` -> `getUnitVec3i()`, `AnimationTickHolder.getRenderTime(level)` -> `getRenderTime()`, `Mth.clamp` -> `Math.clamp`.
3. **MC 26.4 / NeoForge 26.4 APIs**:
   - `ResourceLocation` -> `Identifier`, `DirectionProperty` -> `EnumProperty<Direction>`, `ItemInteractionResult`/`InteractionResultHolder` -> `InteractionResult`.
   - `level.isClientSide` -> `level.isClientSide()`, `level.random` -> `level.getRandom()`, `ResourceKey.location()` -> `identifier()`, `ModConfig.Type.{COMMON,SERVER}` -> `{LOCAL,SYNCED}`.
   - `BlockEntityType.Builder.of(...)` -> `new BlockEntityType<>(factory, Set.of(...))`.
   - `SoundType` -> `BlockSoundSets`, `Blocks.COPPER_BLOCK` -> `Blocks.IRON_BLOCK` (for `ofFullCopy`).
   - Added `.setId(...)` to all block, block item, item, and liquid block registrations (`PropulsionBlocks`, `PropulsionItems`, `PropulsionFluids`, `assemblerstick/item/ModItems`).
   - Unified `PropulsionFluids` / `ProtectedFlowingFluid` onto NeoForge 26.4 `BaseFlowingFluid(Fluid.Properties, Supplier<LiquidBlock>)` (dropped `FluidType` / `IClientFluidTypeExtensions`).
   - Ported capabilities/handlers across thrusters, platinum, hydropump, cable, heat, tooltips, burners, and `ModCapabilityEvents` to NeoForge 26.4 `ResourceHandler<{Fluid,Item}Resource>` / `EnergyHandler` / `CombinedResourceHandler` / Create `CreateFluidTank` / `CreateItemStackHandler` / `TransferHelper`.
   - Ported CC peripherals (`ThrusterPeripheral`, `LiquidVectorThrusterPeripheral`, `RcsThrusterPeripheral`, `SolidFuelThrusterPeripheral`) to `ResourceHandler` + `TransferHelper`.
   - Ported `CopycatWingBlock` / `SymCopycatWingBlock` / `CopycatWingModel` / `CopycatWingModelSwapper` / `PlatinumFluidTankModel` / `PlatinumFluidVesselModel` / `PlatinumPipeModel` to `BlockStateModel` and `ModelSwapper.swapBlockModels`.
   - Ported particle classes (`IonParticle*`, `PlasmaParticle*`, `PlumeParticle*`, `ThrusterSmokeParticle*`) to `ICustomParticleData`, `SingleQuadParticle.Layer.TRANSLUCENT`, `RandomSource` provider param, and `AtlasIds.PARTICLES`.
   - Ported `SimpleJsonResourceReloadListener` subclasses (`CoralGeneratorFuelManager`, `ThrusterFuelManager`, `SolidThrusterFuelManager`) to `ExtraCodecs.JSON` + `FileToIdConverter.json(...)`.
   - Fixed `ActivationLinkMenu` to use `IMenuProviderExtension#writeClientSideData` instead of removed 2-arg `ServerPlayer.openMenu`.
   - Fixed `SyncThrusterFuelsPacket` / `SyncSolidThrusterFuelsPacket` / `LidarDebugPacket` / `ShockConePacket` / `SonicBoomPacket` / `LidarDebugViewPacket`.
   - Fixed `Catnip` (`catnip.api.*`) and `Ponder` (`ponder.api.client.*`) package moves.
4. **Mixins (`createpropulsion.mixins.json`)**:
   - Set `compatibilityLevel` to `JAVA_25` and removed stale `refmap`.
   - Retargeted `FluidNetworkMixin` `@WrapOperation` to `TransferHelper;fill(ResourceHandler, FluidStack, Z)I`.
   - Retargeted `CreativeModeInventoryScreenMixin` from `render` to `extractRenderState`.
   - Retargeted `ReloadableServerResourcesMixin` from `updateRegistryTags()V` to `updateComponentsAndStaticRegistryTags()V`.
   - All 16 mixin targets audited via `javap` (concrete classes, zero interface targets, client mixins under `"client"`).
5. **Resources**:
   - Updated `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `sable="[2.0.7,)"`, `simulated="[1.3.0,)"`).
   - Updated `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
   - Deleted 2 `neoforge:false` override recipes (`data/create/recipe/crushing/{platinum_ore,raw_platinum_block}.json`).
   - Migrated 4 worldgen `configured_feature/*.json` -> `feature/*.json` (flattened `config`, string BlockState IDs).
   - Flattened 63 recipe files to MC 26.4 flat string ingredients.
   - Generated 60 `assets/createpropulsion/items/*.json` item definitions.
   - Deduplicated `kubejs.plugins.txt`.
   - Stripped UTF-8 BOM from `assets/createpropulsion/blockstates/platinum_fluid_vessel.json` and `assets/createpropulsion/textures/particle/plume/average_colors.json`.

## Verification

- `verify_jar.py out/jars/createpropulsion-2.1-mc26.4.jar`:
  - `[PASS] createpropulsion-2.1-mc26.4.jar: 504 classes, max_major=69, errors=0, warnings=0`
  - `0` GL/GLES/GLFW/`GlStateManager`/`blaze3d/opengl` bytecode hits.
  - Link checker (`check_jar_links.py`) reports 317 expected misses on external/aero/optional libs (`sable`, `simulated`, `aeronautics`, `veil`, `computercraft`, `createbigcannons`) plus 2 standard OW2 `org/objectweb/asm/*` refs in `PropulsionMixinPlugin`; `0` unexpected link errors.

## Caveats

- Custom GLSL/OpenGL fullscreen/shader effects (volumetric thruster plumes, G-force screen distortion, sonic boom shock cone, debug wireframes, toolgun laser, custom `PropulsionCoreRenderer` partial model rendering) are stubbed/disabled for Vulkan compatibility.
- CC peripheral `pushFluid`/`pullFluid`/`pushItems`/`pullItems` return `0` (`tanks`/`list` work directly via `TransferHelper`).
- `SolidFuelThrusterFuelHelper` blaze burner superheated lookup returns `0`; `BurnableItem`/`BurnerFuel*` use fixed `1600` tick fallback where MC 26.4 removed `ItemStack.getBurnTime(RecipeType)`.
- `CopycatWingModel.getCroppedQuads` returns empty list (MC 26.4 `BlockStateModel.collectParts` requires `BlockGetter`/`BlockPos` not available in `getCroppedQuads`).
- `ReloadableServerResourcesMixin` no longer calls removed `RecipeManager.replaceRecipes`.
- `ForgeClientEvents` `/propulsion config` prints config file path instead of opening removed `BaseConfigScreen`.
- Fluid tinting/models for custom fluids are not yet registered via `RegisterFluidModelsEvent`.
- `TransactionContext.addCloseCallback` removed in NeoForge 26.4; `CoralGeneratorBlockEntity`/`CableHubBlockEntity` notify directly on energy change.
- Not yet live-booted in Gate 3/4.

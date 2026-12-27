# `hybrid_aquatic` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `hybrid_aquatic`
- **Version**: `1.8.0`
- **JAR**: `hybrid_aquatic-neoforge-26.4-1.8.0.jar` (`7812169` B, SHA-256 `4452C6EB59345CAFEE4CD02554AAFCB2B57DC21BE22E4D08ABC00F6D78EFFF42`)
- **Owning Suite**: `KotlinAddons-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# Hybrid Aquatic — MC 26.4 / NeoForge Port

- **Mod ID**: `hybrid_aquatic`
- **Version**: `1.8.0` (ported from `26.3-1.8` branch)
- **Target Stack**: Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25` (`--release 25`, bytecode major `69`), Kotlin `2.4.21` / KotlinForForge `6.6.0`, Native Vulkan (`0` OpenGL/GLFW/`GlStateManager` calls).
- **Dependencies** (live suites in `<QA_DIR>
  - Required: `geckolib` (`>=5.6-alpha-1`, `GeckoLib-Suite-26.4.jar`), `lithostitched` (`>=2.0.8+beta1`, `Worldgen-Suite-26.4.jar`), `hapi` (`>=1.2.1`, `KotlinAddons-Suite-26.4.jar`), `kotlinforforge` (`6.6.0`).
  - Optional: `curios` (`>=18.0.0-beta.2`, `Curios-Suite-26.4.jar`).
- **License**: All Rights Reserved (ARR) — for private LAN testing only; do not redistribute.

## Key Changes
1. **Standalone NeoForge 26.4 Build**: Replaced `dev.hybridlabs.multiloader` with a single-project `net.neoforged.moddev` `2.0.150` + `org.jetbrains.kotlin.jvm` `2.4.21` Gradle `9.9.4` build compiling `common/src/main` + `neoforge/src/main` and bundling all 4 resource roots (`common`, `neoforge`, `fabric/src/generated`, `neoforge/src/generated` — 5,367 unique resources, 0 duplicates). Excludes unused `datagen/**` and Fabric-only `hybrid_aquatic.common.mixins.json`.
2. **MC 26.4 API Migration**:
   - `Fluids.WATER.getSource(false)` -> `.getSource()` (48 sites).
   - `LiquidBlockContainer.canPlaceLiquid(..., Fluid)` -> `FluidState` (17 block classes).
   - `SoundType` -> `BlockSoundSets` (`ResourceKey<BlockSoundSet>`); `HagslimeBlock.fallOn` updated to `state.getSounds(level, pos, entity).fallSound()`.
   - `IBlockExtension`: `getFlammability` -> `getBurnOdds`, `getFireSpreadSpeed` -> `getIgniteOdds`.
   - `Mth.clamp` -> `Math.clamp` (Kotlin + `MouseHandlerMixin.java`).
   - `BlockEntity.getUpdateTag(HolderLookup.Provider)` -> `HolderGetter.Provider` (4 block entities).
   - `ParticleTypes.BUBBLE_COLUMN_UP` -> `BubbleColumnUpParticleOptions.HALF_POP` (6 sites).
   - `BlockSetType.OAK` / `HABlockSetTypes.DRIFTWOOD` -> `BlockSetType.DEFAULT_WOOD`; `HAWoodTypes.DRIFTWOOD` uses `WoodType` record constructor directly (no `WoodType.register`).
   - `mapColor(DyeColor.*)` -> `mapColor(MapColor.*)` in `HABlocks.kt`.
   - `LookControl` -> `StandardLookControl` (6 entity classes).
   - `Entity.wasTouchingWater` -> `isInWater` (2 fish entities).
   - `Slot(...)` 5-arg constructor with `Slot.Section` (`FUEL`, `CONTAINER`, `INVENTORY`, `HOTBAR`).
   - `ArgonautScreen`: `GuiPipeline.TEXTURED` + 1-arg `extractBackground(GuiGraphicsExtractor)`.
   - `ArgonautEntity`: removed `SharedConstants.IS_RUNNING_IN_IDE` / `Util.pauseInIde` and updated `chestVehicleDestroyed(source, level)`.
   - `TrenchCarver`: updated `NoiseGeneratorSettings(...)` (10-arg record without `defaultBlock()`).
   - `HAItemGroups`: inlined painting variant loop replacing private `CreativeModeTabs.generatePresetPaintings`.
   - `ForgePlatformHelper`: `Item.Properties.spawnEgg` -> `spawns`.
   - `ForgeRegistrationFactory`: `DeferredHolder.getKey()` -> `key()`.
   - Fluids (`CommonBrineFluid`, `BrineFluid`, `BrineFluidBlock`, `HAPlatformFluids`, `BrineFluidType`): removed NeoForge 26.3 `FluidType` / `FLUID_TYPES`, switched to `FlowingFluid(Fluid.Properties.of()...)`, `FluidState.isFalling`, `canBeReplacedWith(..., FluidState, Direction)`, and swapped `RegisterFluidModelsEvent.register(fluid, model)` arg order.
   - Client registries (`HybridAquaticModBusEvents`, `HABlockEntityRenderers`, `HAMenuScreens`, `ForgeClientPlatformHelper`): registered `ENTITY_RENDERER`, `BLOCK_ENTITY_RENDERER`, `MENU_SCREEN`, and `PARTICLE_PROVIDER` (via `ParticleResources.instantiateSpriteParticleRegistration`) using `RegisterEvent` + `ClientRegistries.*`.
3. **Metadata & Data Fixes**:
   - Updated `pack.mcmeta` to `min_format: 104, max_format: 129`.
   - Updated `META-INF/neoforge.mods.toml` dependency ranges for MC 26.4 / NeoForge `26.4.0-beta` / GeckoLib `5.6-alpha-1` / Lithostitched `2.0.8+beta1` / Curios `18.0.0-beta.2`.
   - Updated `hybrid_aquatic.forge.mixins.json` `compatibilityLevel` to `JAVA_25`.
   - Moved `data/lilis_lucky_lures/recipes/` -> `data/lilis_lucky_lures/recipe/` and guarded all 6 optional recipes with `neoforge:mod_loaded`.
   - Migrated `data/hybrid_aquatic/worldgen/density_function/trench/{carver,cleanup_carver}.json` from removed `minecraft:interpolated` (`cell_size_xz: 4, cell_size_y: 8`) to MC 26.4 `minecraft:upscale` (`x/z`: `interpolate_linear` `4`, `y`: `interpolate_linear` `8`).
4. **Verification**: `verify_jar.py --skip-links` PASS (`1404 classes`, `max_major=69`, `errors=0`, `warnings=0`). Static checks: `gl_hits=0`, `bad_png=0`, `non_mod4=0`, `oob_uv=0`, `bad_json=0`, `en_us_keys=1067`, `empty_en_us=0`, `adv_old_recipe=0`. Not tested in game.

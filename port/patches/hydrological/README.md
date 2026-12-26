# Hydrological — NeoForge 26.4 Port

- **Upstream:** `ConsumerOfCows/Hydrological` (`hydrol`, v1.3.2, commit `b8a677b`)
- **License:** `MIT` (verified in upstream `LICENSE`, Copyright (c) 2024 Apothicon)
- **Output jar:** `ported/hydrol-neoforge-26.4-1.3.2.jar` (`788,710` bytes; `860,668` bytes after JSON migration, `859,051` bytes immediately after build)
- **Toolchain:** NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.9.4`, Java `25`
- **Jar check (`check_jar.py`):** `OK` — `125 classes, max major 69, 1038 entries` (`mod hydrol 1.3.2 | license MIT`, `neoforge [26.4,)`, `minecraft [26.4,26.5)`; zero `org/lwjgl/opengl`, `org/lwjgl/glfw/`, `GlStateManager`, `net/fabricmc/`; valid JSONs; all declared mixins present; no unexpanded `${}`).
- **JSON check (`check_json_26_4.py`):** `json=782 | ERR=0 WARN=0 INFO=0` (down from `json=840` after removing the 58 incompatible MC 1.20.1 worldgen JSONs, and from `ERR=625 WARN=71 INFO=0` prior to JSON migration).
- **Source patch:** `changes.patch.txt` (`573,986` bytes, 94 files, UTF-8 without BOM, LF, no binary files, no local paths; generated from upstream `b8a677b`, excluding binary `gradle/wrapper/gradle-wrapper.jar` and CRLF-only `gradlew`).
- **Build status:** `BUILD SUCCESSFUL in 55s` (exit `0`).
- **Runtime status:** **Not tested in game.**

## Kept & Ported Features

1. **Custom `Feature` API (15 features + 9 configurations)**
   - Ported from `Feature<FC>` / `FeaturePlaceContext<FC>` / `FeatureConfiguration` to MC 26.4's `Feature` interface (`MapCodec<? extends Feature> codec()` + `place(WorldGenLevel, ChunkGenerator, RandomSource, BlockPos)`) registered in `Registries.FEATURE_TYPE`.
   - All 9 `*Configuration` classes converted to flat `MapCodec`s (`RecordCodecBuilder.mapCodec`), removing `FeatureConfiguration`, switching `RuleBasedBlockStateProvider` -> `RuleBasedStateProvider`, `BlockStateProvider.CODEC` -> `BlockStateProvider.DIRECT_CODEC`, `IntProvider.codec`/`CODEC` -> `IntProviders.codec`/`CODEC`, `FloatProvider.codec` -> `FloatProviders.codec`, and `getMinValue`/`getMaxValue` -> `minInclusive`/`maxInclusive`.
   - All feature codecs are **flat** (no nested `"config"` object), matching migrated `data/hydrol/worldgen/feature/**/*.json`.
   - `BlockColumnFeature` reuses MC 26.4 `net.minecraft.world.level.levelgen.feature.BlockColumnFeature.Layer`.
   - `FossilFeature` uses `getStructureTemplateManager().getOrEmpty(...)` and `new ChunkPos(x >> 4, z >> 4)`.
   - `ColumnFeature` inlines pure-math `getSpeleothemHeight` and `isCircleMostlyEmbeddedInStone` helpers (using public `SpeleothemUtils.isEmptyOrWaterOrLava(BlockState)`).
   - `FeatureHelper` updated from `getMinBuildHeight`/`getMaxBuildHeight` to `getMinY`/`getMaxY`.

2. **Tree Generators & Custom Registries**
   - `CanopyType`, `DecorationType`, `TrunkType` migrated from `DeferredRegister.makeRegistry(...)` to `new RegistryBuilder<>(key).create()` registered on `NewRegistryEvent`.
   - All 10 canopies, 7 trunks, and 5 decorations pass `WorldGenLevel` into `BlockStateProvider.getState(level, random, pos)`.

3. **Placement Modifiers (4/4 kept)**
   - `HydrolPlacementModifierTypes` registers `MapCodec<? extends PlacementModifier>` in `Registries.PLACEMENT_MODIFIER_TYPE`.
   - `HeightBasedChancePlacement` implements `PlacementFilter`.
   - `NoiseCoverPlacement`, `OffsetPlacement`, `VeinPlacement` implement `PlacementModifier` (`modify(..., Consumer<BlockPos>)` + `modifyXzDomain(...)`).
   - `NoiseCoverPlacement.HEIGHT_NOISE` replaces removed `PerlinSimplexNoise` with a two-octave `HeightSimplexNoise` backed by MC 26.4 `SimplexNoise` (matching octaves `-6` and `1`, amplitudes `128/255` and `1/255`).
   - Preserves upstream JSON field name `"multilpier"` so existing `placed_feature` JSONs continue parsing (97 occurrences preserved).

4. **Density Functions & Material Conditions**
   - `HydrolDensityFunctions` (all 12 custom records) ported to `net.minecraft.world.level.levelgen.densityfunction.DensityFunction` (`compileSampler`, `rewriteChildren`, `range`, `domainAxes`, `codec`), `NormalNoise.CODEC`, `context.createNoiseSampler(...)`, `ChunkPos.pack(...)`, and cached `temperatureSampler` helper.
   - `HydrolSurfaceRules` (all 4 custom conditions) ported to `net.minecraft.world.level.levelgen.material.condition.MaterialCondition` registered in `Registries.MATERIAL_CONDITION_TYPE`, using `MaterialRuleContext.LazyYCondition` / `LazyXZCondition` and `getNoiseSampler(noise, false)`.

5. **Blocks, Items, Particles, Events & Mixins**
   - `HydrolBlocks` / `HydrolItems`: updated to `BlockSoundSets`, `PushReaction.POPPED`, `.noCollision()`, and `.setId(ResourceKey)` + `.useBlockDescriptionPrefix()` to satisfy MC 26.4 registration requirements.
   - `CollisionlessLayerBlock`, `FragileWallBlock`, `DryGrassBlock`, `AmethystVinesBlock`, `AmethystVines`: updated to MC 26.4 `updateShape`, `Fluids.WATER.getSource()`, `InteractionResult.SUCCESS`/`SUCCESS_SERVER`, `SoundEvents.AMETHYST_BLOCK.fallSound()`, and removed obsolete `Block.codec()`.
   - All 10 particle types (`HydrolParticleTypes`) and 8 particle classes ported from `TextureSheetParticle` to `SingleQuadParticle` (`getLayer()` -> `SingleQuadParticle.Layer.OPAQUE`), registered via `DependentDeferredRegister.createParticleProviders(...)` on client dist.
   - `CommonForgeEvents` updated to `vehicle.boat.{Boat,ChestBoat}`, `EntityTypes.OAK_BOAT`/`OAK_CHEST_BOAT`, `Registries.FEATURE`, `getMinY`/`getMaxY`, and `getRespawnData().pos()`.
   - Kept 15/17 mixins in `mixins.hydrol.json`: `BiomeMixin` (`sampleTemperature`, `getMinY`/`getMaxY`), `SaplingBlockMixin` (`VegetationBlock`), `SnowLayerBlockMixin` (`entityInside` 6-arg + `GameRules.MOB_GRIEFING`), `TallGrassBlockMixin` (`VegetationBlock`, `getDefaultClockTime`), plus unchanged mixins (`BeehiveDecoratorMixin`, `BlockItemMixin`, `FoliageColorMixin`, `GrowingPlantBlockMixin`, `LeavesBlockMixin`, `LevelChunkMixin`, `ScreenEffectRendererMixin`, `ServerLevelEntityCallbacksMixin`, `SpeleothemUtilsMixin`, `UtilMixin`, `WaterFluidMixin`). Note: `DripstoneUtilsMixin` was replaced by `SpeleothemUtilsMixin`.

## Deferred / Excluded Features

- `core/events/CommonModEvents.java` — excluded in `build.gradle` before this port.
- `core/events/ClientForgeEvents.java` — excluded; optional custom overworld fog depended on removed `com.mojang.blaze3d.shaders.FogShape` and old `ViewportEvent.RenderFog` API.
- `mixin/ItemBlockRenderTypesMixin.java` — excluded & removed from `mixins.hydrol.json`; `ItemBlockRenderTypes` was removed in MC 26.4 (`HydrolBlocks.fixBlockRenderLayers()` is now a no-op).
- `mixin/NoiseBasedChunkGeneratorMixin.java` — excluded & removed from `mixins.hydrol.json`; `NoiseBasedChunkGenerator.doFill` was replaced by `buildTerrain` in MC 26.4.

## Access Transformer

Reduced from 19 stale MC 1.21 entries to 1 entry in `META-INF/accesstransformer.cfg`:
- `public-f net.minecraft.world.level.block.state.BlockBehaviour$BlockStateBase lightEmission`

## Jar-Level Resource Migration & Removed MC 1.20.1 Worldgen Files

The following resource migrations were applied directly to the packaged jar (source `src/main/resources/` retains upstream MC 1.20.1 data):
- Migrated 27 loot tables (`conditions` -> `condition`, `functions` -> `modifier`, `block_state_property` -> `match_block`, `match_tool` single list -> string, `bonus_rolls: 0.0`, float ints).
- Moved 2 tags from `data/hydrol/tags/blocks/` to `data/hydrol/tags/block/`.
- Moved and flattened 149 `data/hydrol/worldgen/configured_feature/**/*.json` to `data/hydrol/worldgen/feature/**/*.json` (matching the 15 custom `Feature` classes and 9 flat-`MapCodec` configs).
- Generated 37 `assets/hydrol/items/*.json`.
- Updated `pack.mcmeta` from `pack_format: 15` to `min_format: 104` / `max_format: 129`.
- Preserved `"multilpier"` in 97 `placed_feature/` files.

### Removed 58 Incompatible MC 1.20.1 Worldgen Files

Removed 58 JSON files using incompatible MC 1.20.1 schemas (plus 22 empty directory entries, preserving all `125` classes, `3` `META-INF` files, and `441` remaining `data/hydrol` files byte-for-byte):

- **Vanilla biomes keep MC 26.4 definitions.** No Java class references any custom biome, `dimension_type`, `noise_settings`, or `world_preset` ID (`CommonForgeEvents.java` only references `hydrol:trees/*` in `Registries.FEATURE`). All 15 custom `Feature` classes and 9 flat-`MapCodec` configs remain in the jar.
- **`data/minecraft/worldgen/biome/` (48 files removed; MC 1.20.1 `carvers` dict, `effects`, `spawners`):**
  `badlands`, `bamboo_jungle`, `beach`, `birch_forest`, `cherry_grove`, `cold_ocean`, `dark_forest`, `deep_cold_ocean`, `deep_dark`, `deep_frozen_ocean`, `deep_lukewarm_ocean`, `deep_ocean`, `desert`, `dripstone_caves`, `flower_forest`, `forest`, `frozen_ocean`, `frozen_peaks`, `frozen_river`, `grove`, `ice_spikes`, `jagged_peaks`, `jungle`, `lukewarm_ocean`, `lush_caves`, `mangrove_swamp`, `meadow`, `mushroom_fields`, `ocean`, `old_growth_birch_forest`, `old_growth_pine_taiga`, `old_growth_spruce_taiga`, `plains`, `river`, `savanna`, `savanna_plateau`, `snowy_beach`, `snowy_plains`, `snowy_taiga`, `sparse_jungle`, `stony_peaks`, `stony_shore`, `sunflower_plains`, `swamp`, `taiga`, `warm_ocean`, `windswept_savanna`, `wooded_badlands` (all `.json`).
- **`data/hydrol/worldgen/noise_settings/` (5 files removed; MC 1.20.1 `aquifers_enabled`, `default_block`, `surface_rule`, 15-key `noise_router`):**
  `floating_caves.json`, `floating_islands.json`, `floating_islands_oceanless.json`, `floating_islands_sparse.json`, `overworld.json`.
- **`data/hydrol/dimension_type/` (3 files removed; MC 1.20.1 `ultrawarm`, `natural`, `bed_works`, `effects`):**
  `caves.json`, `floating_islands.json`, `overworld.json`.
- **`data/minecraft/dimension_type/` (1 file removed; MC 1.20.1 `ultrawarm`, `natural`, `bed_works`, `effects`):**
  `overworld.json`.
- **`data/minecraft/worldgen/world_preset/` (1 file removed; vanilla override referencing `hydrol:overworld`):**
  `normal.json`.

Post-removal check: **0** remaining files under `data/minecraft/worldgen/` and **0** remaining `biome`, `noise_settings`, `dimension_type`, or `world_preset` JSONs containing legacy keys (`carvers`, `effects`, `spawners`, `aquifers_enabled`, `default_block`, `surface_rule`, `noise_router`, `bed_works`, `ultrawarm`, `natural`).

## Known Limitations / Follow-ups Before Worldgen Testing

- **Dangling preset references (5 files kept untouched):** `data/hydrol/worldgen/world_preset/{floating_caves,floating_islands,floating_islands_oceanless,floating_islands_sparse}.json` (4 files) and `data/minecraft/tags/worldgen/world_preset/normal.json` (1 file) still reference the removed `hydrol:overworld` dimension type and `hydrol:floating_*` noise settings; these must be ported to MC 26.4 schemas or removed before loading a world with those presets.
- **Legacy `density_function` syntax:** Most of the 46 `data/hydrol/worldgen/density_function/**/*.json` files still use MC 1.20.1 fields/types (`argument1`/`argument2` instead of `left`/`right`, plus `y_clamped_gradient`, `cache_2d`, `cache_once`, `interpolated`) absent from MC 26.4 `DensityFunctions`.
- **Legacy block state provider:** `data/hydrol/worldgen/feature/cover/cave_vines.json` still uses `"minecraft:randomized_int_state_provider"` (renamed to `"minecraft:randomized_int"` in MC 26.4).
- **Village biome tag overrides:** 5 files under `data/minecraft/tags/worldgen/biome/has_structure/village_*.json` use `"replace": true` (valid schema, replaces vanilla village biome sets).
- **Not tested in game.**

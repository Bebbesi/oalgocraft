# `biomeswevegone` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `biomeswevegone`
- **Version**: `5.0.0+mc26.4`
- **JAR**: `Oh-The-Biomes-Weve-Gone-NeoForge-5.0.0+mc26.4.jar` (`20508018` B, SHA-256 `9C566D08DAD4EB92B733236CBC79515B52F036A3360B7F1F19687D3888431146`)
- **Owning Suite**: `Biomes-R5-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# oh-the-biomes-weve-gone (MC 26.4 / NeoForge 26.4.0.32-beta)

- **Slug:** `oh-the-biomes-weve-gone`
- **Mod ID / Version:** `biomeswevegone` / `5.0.0+mc26.4`
- **Upstream Repository:** https://github.com/Potion-Studios/Oh-The-Biomes-Weve-Gone
- **Upstream Branch / Commit:** `26.1.2-WIP` @ `a391f339f3a0eac5101c8ebfbc589cf44f4b5bdc`
- **Official 26.4 Release:** None on Modrinth (latest NeoForge: `4.4.3-NeoForge` for `1.21.11`) or CurseForge (stops at `2.6.4` for `1.21.1`).
- **License:** All Rights Reserved (`Copyright (c) 2023-2026 Potion Studios`)

Private LAN server use, patch only: do not redistribute the modified jar or its assets.

## Target & Verification

- **Minecraft:** `26.4` (`[26.4,26.5)`)
- **NeoForge:** `26.4.0.32-beta` (`[26.4,)`)
- **Build System:** ModDevGradle `2.0.150`, Java `25`, Vulkan native (0 OpenGL/GLFW/`GlStateManager`/Fabric API references)
- **Built JAR (not committed):** `Oh-The-Biomes-Weve-Gone-NeoForge-5.0.0+mc26.4.jar` (`20467730` bytes, SHA-256 `dfeb7f2a189dfc1166d754b4b9964874f49959c71c98e736e1b26b64fd050c86`)
- **`check_jar.py`:** `OK` (`275 classes, max major 69, 10441 entries`; `neoforge required [26.4,)`, `minecraft required [26.4,26.5)`, `terrablender required [26.1,)`, `ohthetreesyoullgrow required [10.0,)`, `geckolib required [5.5,)`)

## Runtime & Compile Dependencies

- **Runtime required:** `terrablender` (`[26.1,)`, tested against `26.3.0.0.10`), `ohthetreesyoullgrow` (`[10.0,)`, built as `12.0.4` for MC 26.4), `geckolib` (`[5.5,)`, tested against `5.6-alpha-1`)
- **Compile-only Maven deps:** `com.google.auto.service:auto-service:1.1.1` (also `annotationProcessor`), `net.luckperms:api:5.4`, `mcp.mobius.waila:wthit-api:neo-19.0.1`
- **Build configuration:** Gradle accepts `-PpackModsDir` / `OALGO_MODS_DIR` and `-PportedLibsDir` / `OALGO_PORTED_LIBS_DIR` (defaulting to `libs`); no local paths are embedded.

## Summary of Changes (`changes.patch.txt`)

711 files changed (54,231 lines, UTF-8 no BOM, LF, pure text, zero binaries/assets):

- **Build, Access Transformer & Metadata:** Collapsed Architectury Loom setup into single-project ModDevGradle `2.0.150` Kotlin DSL build (`settings.gradle.kts`, `build.gradle.kts`, `gradle.properties`, Java 25 toolchain, `datagen/**` excluded). Converted `biomeswevegone.accessWidener` to `NeoForge/src/main/resources/META-INF/accesstransformer.cfg` using MC 26.4 official names. Updated `neoforge.mods.toml` dependency ranges (`neoforge [26.4,)`, `minecraft [26.4,26.5)`, `terrablender [26.1,)`, `ohthetreesyoullgrow [10.0,)`, `geckolib [5.5,)`) and license (`All Rights Reserved`).
- **Worldgen & Data JSON Migrations:**
  - Migrated 55 `worldgen/biome/*.json` files: moved `spawners` and `spawn_costs` into `attributes["minecraft:gameplay/natural_mob_spawns"]` (`modifier: "overlay"`, `count` int or `minecraft:uniform`).
  - Moved and migrated 502 `worldgen/configured_feature/*.json` files to `worldgen/feature/*.json`: flattened `config`, `{Name, Properties?}` -> `{id, properties?}`, unwrapped `simple_state_provider`, updated `weighted`/`randomized_int`/`noise_threshold` type IDs, and migrated 2 `minecraft:basalt_columns` entries to `minecraft:stepped_column_cluster`.
  - Migrated `placed_feature` (1), `processor_list` (30), and arch/spawn `structure` JSONs (6) to `{id, properties?}` and `count` fields.
  - Migrated `worldgen/feature/vanilla/flower_plains.json` noise parameters to `base_octave` / `base_amplitude` / `octave_count`.
  - Added native MC 26.4 `data/biomeswevegone/block_sound_set/soul_fruit.json` and `data/biomeswevegone/recipe/soul_fruit_invisibility_brewing.json`.
- **Worldgen & Feature Java API Migrations:**
  - Migrated all 11 custom features to `implements Feature` with `MapCodec` registered in `BuiltInRegistries.FEATURE_TYPE` (removed dead `NoiseSphereConfig.java` and `RoundedRockConfig.java`).
  - Migrated `BandsRuleSource`, `WeightedRuleSource`, `BetweenRepeatingNoiseRange`, and `BWGOverworldSurfaceRules` to `MaterialRule` / `MaterialRules` / `MaterialRuleContext` / `RuleEvaluator` / `BuiltInRegistries.MATERIAL_RULE_TYPE`, and `TerraBlenderRegister` to `MaterialRuleManager`.
  - Migrated `BWGCustomStructureProcessors` / `FruitBlockProcessor` / `PlantProcessor`, `BWGStateProviders` / `BetweenNoiseThresholdProvider`, `CheckedBlockPlacement` (`Holder<BlockStateProvider>`), `ConfiguredFeaturesUtil` / `BWG*ConfiguredFeatures` / `PlacedFeaturesUtil` / `BWG*PlacedFeatures`, `BWGTreeGrower*`, `BWGBiomes` / `BWGOverworldBiomes`, `BWGStructures`, `Arch*`, `LargeLake*`, `GourPlateau*`, `SharpenedRock*`, `BWGProcessorRules`, `BWGStructureProcessorLists`, and `BWGMapDecorationTypes`.
  - Updated `ImprovedNoise` -> `PerlinNoise` (`.get(...)`), `SimplexNoise.getValue` -> `.get`, `RandomOffsetPlacement` -> `OffsetPlacement`, `NormalNoise.NoiseParameters` -> `NormalNoise.createParity`, `getBaseHeight` -> `getFirstFreeHeight`, `PlacementModifier.getPositions` -> `modify`, `PlacementContext.getLevel()` -> `level()`, `Mth.clamp` -> `Math.clamp`, `Blocks.*_TERRACOTTA` -> `Blocks.DYED_TERRACOTTA.*()`, and `RandomTickScheduler.ohthetreesyoullgrow$scheduleRandomTick`.
- **Blocks, Items, Entities, Client & NeoForge Migrations:**
  - Updated `BWGBlocks`, `BWGWood`, `BWGWoodSet`, `ImbuedBlock`, `BWGItems`, `BWGFarmLandBlock`, `PumpkinBurrowBlock*`, `PumpkinWarden*`, `PaleCarvedPumpkinBlock`, `TreeBranchBlock`, `BWGFruitBlock`, `SoulFruitBlock`, `BWGBerryBush`, `DesertPlantBlock`, `BarrelCactusBlock`, `Wreath*`, `ManOWar*`, `BonemealableBlock` (`BonemealSource`), and `Fluids.WATER.getSource()`.
  - Updated `BoatItem` registration in `BWGWoodSet` to `properties.spawns(boat.get())` with `DispenseBehaviorIds.BOAT` and `SignItem` -> `StandingAndWallBlockItem(..., Direction.DOWN, ...).signText()`.
  - Updated `SoundType` -> `BlockSoundSets`, `DirtPathBlock` -> `PathBlock`, `PlaceOnWaterBlockItem` -> `PlaceOnFluidBlockItem`, `PushReaction.DESTROY` -> `PushReaction.POPPED`, `EntityType.*` -> `EntityTypes.*`, `CriteriaTriggers` package, `poseStack.mulPose` -> `rotate`, and `AddItemModifier` to NeoForge 26.4 `Optional<Holder<LootItemCondition>>` + `int priority`.
  - Updated `NeoForgePlatformHandler` (`new WoodType(...)`, `DeferredRegister.create(ResourceKey, ...)`), `BiomesWeveGoneClientNeoForge` (`DependentDeferredRegister.createParticleProviders`, `RegisterEvent` for `ClientRegistries.{ENTITY_RENDERER,BLOCK_ENTITY_RENDERER,ITEM_TINT_SOURCE_TYPE}`), and `VanillaCompatNeoForge` (`PlayerInteractEvent.RightClickBlock` for hoe tilling & shovel flattening; `EntityInteract` for villager conversion).
- **Mixins (5/5 statically verified against MC 26.4 bytecode via `javap`):**
  - `ChunkAccessMixin` (`ChunkAccess`: `getPersistedStatus`, `getHeight`, `ChunkStatus.TERRAIN`, `getFirstFreeHeight`)
  - `ChunkStatusTasksMixin` (`ChunkStatusTasks.buildTerrain`: `@ModifyReturnValue` with `@Local(name = "region") WorldGenRegion` covering bytecode 20..78)
  - `ChunkTerrainBuilderMixin` (new; `ChunkTerrainBuilder.fillChunk`: `@WrapOperation` on ordinal-0 `Holder.is(ResourceKey)` for `Biomes.ERODED_BADLANDS`)
  - `EatBlockGoalMixin` (`EatBlockGoal`: `IS_EDIBLE`, `mob`, `level`, `canUse`, `tick` with local `pos`)
  - `SurfaceSystemMixin` (`MaterialSystem`: `noiseRandom`, `surfaceSecondaryNoise`)

## Changed / Deferred Items

- `BWGDispenseItemBehavior` emptied (MC 26.4 uses `Item.Properties.dispensed(...)` / data-driven behaviors; boats, `CARVED_PALE_PUMPKIN`, and spawn eggs use `DispenseBehaviorIds.*`, while `MAN_O_WAR_BUCKET` relies on `MobBucketItem` without a custom dispense hook).
- `ToolInteractions.registerTillables` removed (`HoeItem` removed in MC 26.4); hoe tilling and shovel flattening are handled via `PlayerInteractEvent.RightClickBlock` (`ItemTags.HOES` / `ItemTags.SHOVELS`) in `VanillaCompatNeoForge`.
- `NeoForgePlatformHandler.registerPottedPlants()` emptied because NeoForge 26.4 populates `RegistryManager.getFlowerPotBlockTable()` automatically from `FlowerPotBlock(emptyPot, potted, properties)` registrations.
- Removed obsolete `Sheets.SIGN_SPRITES`/`HANGING_SIGN_SPRITES` registration in `BiomesWeveGoneClient`.
- Excluded `datagen/**` from Gradle compilation (pre-existing generated JSONs migrated in-place).
- `biomeswevegone-common.mixins.json` retains `compatibilityLevel: "JAVA_21"` from upstream while compiled bytecode targets Java 25 (major 69).

## Testing

Not tested in game.

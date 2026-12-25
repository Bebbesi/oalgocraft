# bygonenether (Bygone Nether) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream repo:** `https://github.com/izofar/bygone-nether`
- **Branch / Starting commit:** `26.2` @ `8feec4994c`
- **License:** MIT (code and non-art data), CC-BY-NC-4.0 (assets listed in `LICENSE-ASSETS`: textures, sounds, structure NBTs, `icon.png`) — **code/data-only PR (`changes.patch.txt` excludes `assets/`, `structure/`, and `icon.png`)**
- **Mod ID / Version:** `bygonenether` `1.4.0`
- **Dependencies:** `neoforge [26.4,)`, `minecraft [26.4,26.5)`
- **Artifact:** `bygonenether-1.4.0-26.4-neoforge.jar` (`check_jar.py`: 103 classes, max major 69, 796 entries -> `OK`)
- **Tested in game:** No (compiled and verified with `check_jar.py` only)
- **Removed or reduced features:**
  - `ModStructureUtils.addBasaltRestrictions()` is now a no-op because MC 26.4 removed `BasaltColumnsFeature` and flattened `DeltaFeature` into an immutable record without a static `CANNOT_REPLACE` field.
  - `PiglinPrisoner`'s `IS_TEMPTED` memory flag is stored on the `PiglinPrisoner` instance (`isTempted()` / `setTempted(boolean)`) instead of the removed vanilla `MemoryModuleType.IS_TEMPTED` (it is not persisted separately via brain memory codec).
  - `ModFeatures` registers `MapCodec`s in `Registries.FEATURE_TYPE` returning `MapCodec.unit(this)` so the 10 custom mob features compile against flattened MC 26.4 `Feature`; verify worldgen JSON loading at runtime.

## Changes
- Build & metadata (`settings.gradle`, `build.gradle`, `gradle.properties`, `gradle/wrapper/gradle-wrapper.properties`, `NeoForge/build.gradle`, `NeoForge/src/main/resources/META-INF/accesstransformer.cfg`):
  - Upgraded Gradle wrapper to `9.9.4`, switched `:NeoForge` from Architectury Loom to `net.neoforged.moddev` `2.0.150` targeting MC `26.4` / NeoForge `26.4.0.32-beta` / Java `25`, compiling `../Common/src/main/{java,resources}` directly.
  - Updated `neoforge.mods.toml` ranges via `gradle.properties` to `neoforge [26.4,)` and `minecraft [26.4,26.5)`.
  - Converted `bygonenether.accesswidener` to `META-INF/accesstransformer.cfg` (dropping removed `BasaltColumnsFeature`/`DeltaFeature` entries).
- MC / NeoForge 26.4 API migrations:
  - `WarpedEnderMan.java`: `EnderMan` -> `Enderman`, `Mth.clamp` -> `Math.clamp`.
  - `ModBlocks.java` & `WitherSkeletonHorse.java`: `SoundType.*` -> `BlockSoundSets.*`, `PushReaction.DESTROY` -> `PushReaction.POPPED`, `blockState.getSoundType()` -> `blockState.getSounds(this.level())` (`volume()`, `pitch()`).
  - `NetheriteBellBlock.java`, `VerticalSlabBlock.java`: removed `@Override` on removed `codec()` / replaced `simpleCodec(...)`, `Fluids.WATER.getSource(false)` -> `Fluids.WATER.getSource()`, `canPlaceLiquid(..., FluidState)`.
  - `NetheriteBellBlockEntity.java`: `Mth.clamp` -> `Math.clamp`.
  - `ModStructureUtils.java`: updated `NoiseColumn` import to `net.minecraft.world.level.levelgen.NoiseColumn`, guarded `NoiseColumn.getBlock(y)` against `NoiseColumn.SOLID` (`null`), added `findClosestMatch` helper (used by `Pixlin.java` and `PiglinPrisonerSpecificSensor.java`), disabled removed `BasaltColumnsFeature`/`DeltaFeature` static field mutation.
  - `MobFeature.java`, `MobPassengerFeature.java`, `ModFeatures.java`: migrated from `Feature<NoneFeatureConfiguration>` to flattened `Feature` interface registered via `Registries.FEATURE_TYPE`.
  - `PiglinSkeletonModel.java`, `ModCarriedBlockLayer.java`, `ModShieldRenderer.java`, `NetheriteBellRenderer.java`: `renderState.attackTime` -> `renderState.swingAnimation`, `poseStack.mulPose(q)` -> `poseStack.rotateAround(q, 0f, 0f, 0f)`, `RenderTypes.entityGlint()` -> `RenderTypes.patternedShieldGlint()`, updated `submitModel` / `submitPatterns` arity for 26.4.
  - `PiglinSkeleton.java`, `WitherSkeletonKnight.java`, `ModRegistry.java`: replaced `doFreezeConversion()` with `canFreeze() { return false; }`, added `boolean blockedByShield` to `blockUsingItem`, migrated `props.spawnEgg(...)` -> `props.spawns(...).dispensed(DispenseBehaviorIds.SPAWN_EGG)`.
  - `PiglinPrisoner.java`, `PiglinPrisonerAi.java`, `ModFollowLeader.java`: replaced removed `MemoryModuleType.IS_TEMPTED` with instance flag on `PiglinPrisoner`, updated `swing(hand)` -> `swing(hand, SwingAnimation.DEFAULT)`.
  - `BunkerStructure.java`, `CatacombStructure.java`, `CitadelStructure.java`, `PiglinManorStructure.java`, `PortletStructure.java`: updated `NoiseColumn` import and `context.chunkGenerator().getBiomeSource().getNoiseBiome(..., context.randomState().sampler())` -> `context.noiseBiomeResolver().getNoiseBiome(...)`.
  - `BygoneNetherNeoForgeClient.java`: migrated entity, block entity, and special model renderers to `RegisterEvent` over `ClientRegistries.{ENTITY_RENDERER, BLOCK_ENTITY_RENDERER, SPECIAL_MODEL_RENDERER_TYPE}`.
- Data migrations (26.4 format):
  - Migrated 39 `loot_table` JSONs (`conditions`/`functions`/`copy_name`/float counts -> `condition`+`type`/`modifier`+`type`/`copy_components`/integers).
  - Migrated 27 `recipe` JSONs (dict `{"item":...}` / `{"tag":...}` ingredients -> bare strings).
  - Flattened 11 `worldgen/configured_feature/*.json` files into `worldgen/feature/*.json`.

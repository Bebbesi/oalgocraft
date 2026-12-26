# Darker Depths (`darkerdepths`) — NeoForge 26.4 Port

> **Status: BUILT & STATICALLY VERIFIED — NOT TESTED IN GAME.**
> **License & Attribution:** `CC-BY-NC-3.0` ([Creative Commons Attribution-NonCommercial 3.0 Unported](https://creativecommons.org/licenses/by-nc/3.0/)). Original work by `futurenp` / Darker Depths contributors: https://github.com/futurenp/DarkerDepths (base commit `fa07a19194`, branch `1.21.1`). Changes made for MC 26.4 / NeoForge `26.4.0.32-beta` / Java 25 are summarized below; **non-commercial use only**. Code/text-metadata patch only (`changes.patch.txt`, `952,163` bytes, 694 files; excludes binary `gradle-wrapper.jar`, `gradlew`, `gradlew.bat`, textures, sounds, and jars).

## Built Artifact

| Field | Value |
|---|---|
| Artifact filename | `darkerdepths-neoforge-26.4-2.1.6.jar` |
| Base upstream | https://github.com/futurenp/DarkerDepths (`1.21.1` @ `fa07a19194`) |
| Size | `1,830,044` bytes (post-JSON-migration; pre-migration build was `1,855,574` bytes) |
| Mod ID / Version | `darkerdepths` `2.1.6` |
| License | `CC-BY-NC-3.0` |
| Target | Minecraft `[26.4,26.5)`, NeoForge `[26.4,)` (built against `26.4.0.32-beta`, ModDev `2.0.150`, Gradle `9.9.4`, Java 25) |
| Dependencies | `geckolib [5.0.0,)` (compiled against `GeckoLib-Suite-26.4.jar` + `gradle/geckolib-interface-injections.json`) |
| Bytecode / contents | `241` classes, max classfile major `69` (Java 25), `2,266` entries, `1,522` JSON files (`1,524` scanned incl. `.mcmeta`; `147` `assets/darkerdepths/items/*.json`, `147` `models/item/*.json`, `0` legacy plural `data/` folders) |
| `check_jar.py` | `OK` |
| Build result | `BUILD SUCCESSFUL in 13s` (0 errors, 2 deprecation warnings on `DeferredRegister.create(Registry, String)` in `DDBlockEntityTypes.java` and `DDMobEffects.java`) |
| Game test status | **Not tested in game.** |
| JSON/data migration status | Post-JSON-migration `check_json_26_4.py`: `json=1524 \| ERR=0 WARN=0 INFO=0`. |

## Re-Check Result vs Earlier Compile

Running an uncapped check (`-Xmaxerrs 2000`) showed `285` total errors across `67` files — far smaller than originally estimated:
- `50` errors were missing `BlockSoundSets` import / `ResourceKey<BlockSoundSet>` typing in `DDBlocks.java`.
- `44` errors (+ `2` in `ChunkPostProcessEventHandler.java`) were in `worldgen/` (retrogen, mineshaft pieces, processors) that had not yet been excluded.
- `7` errors were in `client/` (only `FogManager`, 3 `FogModifier` overrides, and `DDClientParticleUtils`; all GeckoLib models/renderers/particles already compiled cleanly!).
- `7` errors were in `mixin/` (`PlayerMixin` and `RotatedPillarBlockMixin`; `HuskMixin` target `checkHuskSpawnRules` no longer exists in MC 26.4).
- The remaining errors were mechanical 1.21.1 -> 26.4 signature updates (`BlockEntityType`, `EntityType.Builder.build`, `Brain.Provider` `ActivitySupplier`, GeckoLib `AnimationController<T>` explicit type arguments, `Boat` `Supplier<Item>`, `ContainerEntity`, `PushReaction.POPPED`, `noCollision()`, `ValueInput`/`ValueOutput`, `Player.drop(..., Prediction)`, `AnvilUpdateEvent.setXpCost`, `MobEffectEvent.Remove`).

## Source Exclusions (`build.gradle`)

- `**/datagen/**` and `**/data/**`
- `**/DDStructures.java`, `**/init/DDStructureTypes.java`, `**/init/DDStructureProcessorTypes.java`
- `**/DDBiolithIntegration.java`, `**/DDTerrablenderIntegration.java`, `**/terrablender/**` (TerraBlender/Biolith unavailable on NF 26.4)
- `**/surfacerules/**`
- `**/worldgen/**` (features, carvers, biomes, retrogen, mineshaft pieces, structure processors; `ChunkPostProcessEventHandler.java` also excluded)
- `**/mixin/SableCommonEventsMixin.java`
- `**/mixin/HuskMixin.java` (removed from `darkerdepths.mixins.json` because `Husk.checkHuskSpawnRules` was removed in MC 26.4)

## Kept Subsystems & Mixins

- **Client rendering & GeckoLib 5.6 (`client/**`)**: Kept and compiled cleanly (models, renderers, particles, overlays, client setup/register events).
- **`darkerdepths.mixins.json`** (`compatibilityLevel: JAVA_25`, `defaultRequire: 1`):
  - `PlayerMixin`: Migrated to `ValueOutput`/`ValueInput` (`DeathAnchorLocation` stored via `GlobalPos.CODEC`).
  - `RotatedPillarBlockMixin`: Migrated to `neighborChanged(..., Orientation, boolean)` and `BlockTags.LOGS` (see deferred note below on stripped tags).
  - `ServerGamePacketListenerImplMixin`: Kept as-is (`@ModifyVariable` on `handleMovePlayer`, `ordinal = 10` — **NOT verified at runtime**).
  - `BlockLightEngineMixin` (client): Kept as-is (`@Inject` on `private int getEmission(long, BlockState)` — verified present in MC 26.4, **NOT verified at runtime**).
- **`ScorcherEntity` `Brain.Provider`**: Migrated to MC 26.4 `Brain.provider(memories, sensors, ActivitySupplier)` returning `ActivityData.create(Activity.CORE, ...)` (obsolete `makeBrain` override removed; `customServerAiStep(ServerLevel)` drops `getProfiler()`).

## Deferred, Stubbed, and Behavioral Changes

- **Worldgen / Biomes / Structures / Retrogen**: Excluded entirely; Darker Depths biomes, caves, catacombs, mineshafts, features, and carvers will not generate from this jar. `DarkerDepths.java` comments out `DDStructureTypes` and `DDStructureProcessorTypes` registrations and logs a warning that TerraBlender/Biolith biome injection is disabled.
- **Dispenser behavior (`DDVanillaIntegration.java`)**: Void Soul Jar dispenser behavior deferred (MC 26.4 uses data-driven `dispense_behavior`).
- **Flammability (`DDVanillaIntegration.java`)**: `FireBlock.setFlammable` calls commented out because `FireBlock.setFlammable` is `private` in MC 26.4 (rope/roots/sprouts flammability deferred).
- **WoodType / sign sheets (`DDWoodType.java`)**: `WoodType.register` and `Sheets.addWoodType` were removed in MC 26.4; `DDWoodType.PETRIFIED` aliases `WoodType.DARK_OAK` and `setupWoodTypes()` is a no-op.
- **Fog modifiers (`client/fog/**`)**:
  - `FogManager.java`: `Camera.getPartialTickTime()` replaced with `0.0f`.
  - `BiomeFogModifier`, `EffectFogModifier`, `ScorcherFlashModifier`: `modifyFog` renamed to `modifyRender` (no-op stubs); `ScorcherFlashModifier.isFlashed()` returns `false` and `triggerFlash(int)` is a no-op.
- **`DDClientParticleUtils.java`**: Updated to `minecraft.gameRenderer.mainCamera()` and `camera.position()`.
- **Block sound fallbacks / `MAGMA_PAD`**: `DDBlocks.java` uses `ResourceKey<BlockSoundSet>` (`BlockSoundSets.AMETHYST_BLOCK`, and `BlockSoundSets.DEEPSLATE` for `MAGMA_PAD` instead of `DDSoundTypes.GRIMESTONE.get()`). Sound fallbacks in `AshFullBlock`, `CrystalHuskBlock`, `GlowshroomBlock`, `LivingCrystalBlock`, and `ParanoiaEffect` mapped to valid MC 26.4 `SoundEvents` (`CUSHION_PLACE`, `AMETHYST_BLOCK_CHIME`, `ARMADILLO_STEP`, `HORSE_STEP_WOOD`).
- **Block codecs / `onRemove` / heat / light checks**:
  - Removed obsolete `Block.simpleCodec` / `codec()` overrides across `11` block classes (`GeyserBlock`, `GlimmeringVinePlantBlock`, `GlimmeringVinesBlock`, `MobPlacerBlock`, `ParanoiaAltarBlock`, `PetrifiedRootBlock`, `PetrifiedRootPlantBlock`, `ScorchedRemainsBushBlock`, `SproutsBlock`, `TombBlock`, `VoidSoulJarBlock`).
  - `TombBlock.onRemove`: `@Override` removed (replaced by `affectNeighborsAfterRemoval` in MC 26.4; tomb multiblock cleanup/drop on break will need migration if tested in game).
  - `MossyGrimestoneBlock.isDarkEnough`: Simplified to `!aboveState.isSolidRender()`.
  - `GlowshroomBlock.performBonemeal`: Uses `Registries.FEATURE.get(...)` (feature won't exist while worldgen is excluded).
  - `HeatableBlock.updatedByHeat`: Parameter widened from `LevelAccessor` to `LevelReader`.
  - `DDBlocks.WALL_VOID_SOUL_TORCH`: Replaced `.lootFrom(VOID_SOUL_TORCH)` with `.overrideLootTable(Optional.of(ResourceKey.create(Registries.LOOT_TABLE, DarkerDepths.id("blocks/void_soul_torch"))))`.
  - `DDBlocks`: `.noCollission()` -> `.noCollision()`, `PushReaction.DESTROY` -> `PushReaction.POPPED`.
- **`RotatedPillarBlockMixin`**: `BlockTags.LOGS_THAT_BURN` changed to `BlockTags.LOGS`; `Tags.Blocks.STRIPPED_LOGS` / `STRIPPED_WOODS` branches removed (no longer in NeoForge 26.4 `Tags.Blocks`).
- **`HuskMixin`**: Excluded (`Husk.checkHuskSpawnRules` removed in MC 26.4).
- **`BlockItemWithHoverText.java`**: `appendHoverText` signature changed in MC 26.4 (`@Override` and `super` removed; `Screen.hasShiftDown()` replaced with `false`, so shift tooltips will not display).
- **`BodySnatcherAi.java`**: Already commented out in worktree.
- **`ScorcherEntity.java`**: `target.hasImpulse` and `this.target.invulnerableTime` removed/commented out (private/removed in MC 26.4); `brainProvider()` `@Override` removed.
- **`VoidSoulEntity.java`**: `flyingpathnavigation.setCanPassDoors(true)` removed; `getHurtSound` returns `null` (was `SoundEvents.EMPTY`); `Player.drop` uses `Prediction.SERVER_ONLY`; migrated save data to `ValueOutput`/`ValueInput`.
- **`PetrifiedBoatEntity` / `PetrifiedChestBoatEntity`**: Migrated to `Boat(EntityType, Level, Supplier<Item>)`, `ValueOutput`/`ValueInput`, `ContainerEntity` (`getContainerLootTable` / `setContainerLootTable` / seed), `interact(Player, InteractionHand, Vec3)`, `PiglinAi.angerNearbyPiglins(ServerLevel, Player, boolean)`. Note: `PetrifiedChestBoatEntity.destroy(ServerLevel, DamageSource)` calls `super.destroy(serverLevel, source)` — **verify against `VehicleEntity.destroy` signature if tested in game** (it compiled cleanly against `AbstractBoat`/`Entity` hierarchy).
- **`DDItems.STILETTO`**: Relies on `StilettoItem`'s constructor `.sword(STILETTO, 3.0F, -2.0F)` rather than the broken `Tool.Rule`/`SwordItem.createAttributes` component overrides (`StilettoItem.canPerformAction` `@Override` removed).
- **`SuperchargeHelper`**: Dropped `.withTooltip(false)` on `ItemAttributeModifiers`; fixed `originalUnit()` -> `originalUnbreakable()`.
- **`LivingEvents`**: `removeCooldown(getCooldownGroup(itemStack))`, `DDPoiTypes.DEATH_ANCHOR.getId()`, `teleportTo` 8-arg (`..., false`), `event.getEffect().value()`, `lookupOrThrow`/`getOrThrow`, `player.getItemBySlot(EquipmentSlot.HEAD)` check for `GLOWSHROOM_CAP`.
- **`DDCreativeModeTabs`**: Uses `EnchantmentHelper.createBook(...)` and `Holder.Reference.key()`.
- **`DDEnchantmentEffects`**: Uses 1-arg `ConditionalEffect.codec(EnchantmentValueEffect.CODEC)`.
- **`DDEnchantments`**: `key.location()` -> `key.identifier()`.
- **`GlowshroomMonsterEntity`**: Renamed `checkMonsterSpawnRules` -> `checkGlowshroomMonsterSpawnRules` (updated `RegisterEvents.java`) to avoid clash with `Monster.checkMonsterSpawnRules`; uses `builtInRegistryHolder().is(...)` and 2-arg `TargetingConditions.Selector`.

## Known Warnings

- **Not tested in game.** Verify mixin application (`ServerGamePacketListenerImplMixin` ordinal 10, `BlockLightEngineMixin`), GeckoLib 5.6 entity/block rendering, `TombBlock` removal behavior, `PetrifiedBoatEntity`/`PetrifiedChestBoatEntity` interactions, and `ScorcherEntity` `Brain` runtime behavior.
- **2 Gradle compile warnings:** `DeferredRegister.create(Registry<T>, String)` deprecation (`DDBlockEntityTypes.java`, `DDMobEffects.java`).
- **JSON/data audit:** `check_json_26_4.py` passed (`json=1524 | ERR=0 WARN=0 INFO=0`).

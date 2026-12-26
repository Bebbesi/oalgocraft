# more-bows-and-arrows — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Slug:** `more-bows-and-arrows`
- **Upstream repository:** `https://github.com/Cursee-Development-OLD/Alt-More-Bows-And-Arrows`
- **Branch / commit:** `1.21.1` @ `63a8d465ad8f4963ddde14c145112c674693c397`
  - Checked `Cursee-Development/More-Bows-And-Arrows` (only unpopulated `examplemod` templates) and `Mods-For-Lupin/More-Bows-And-Arrows-Mod` `26.1` (`6.0.0 DEV 1`, early modular-bow rewrite with no arrows yet). `Alt-More-Bows-And-Arrows` preserves the full classic tiered bows and arrows content.
  - No existing PR on `Bebbesi/oalgocraft`; no official NeoForge 26.4 release on Modrinth (latest NeoForge is `5.0.5` for `1.21.1` and `5.0.3` for `26.1`/`26.1.1`/`26.1.2`).
- **License:** `All Rights Reserved` (verified from upstream `LICENSE` and `gradle.properties`).
  - Private LAN server use, patch only: do not redistribute the modified jar or its assets.
- **Mod id / version:** `more_bows_and_arrows` `4.0.0`
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)` (standalone; MonoLib `Sailing.register` call removed)
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java `25`, Vulkan native (0 OpenGL/GLFW/`GlStateManager`/Fabric references)
- **Built jar:** `more_bows_and_arrows-neoforge-26.4-4.0.0.jar` (`543550` bytes, SHA-256 `555db10aa4b5c76b0dc9defe692fe49f6530fd52be2823930d38bfd0da15ca54`)
- **Patch diff:** `changes.patch.txt` (text only, UTF-8 without BOM, LF, zero binaries or local paths)

## Summary of 26.4 Changes
- **Build & Metadata:**
  - Migrated `build.gradle`, `common/build.gradle`, and `neoforge/build.gradle` from NeoGradle 7.0.145 / VanillaGradle / Forgix to `net.neoforged.moddev:2.0.150`, Java 25, Gradle `9.4.1`, and `common` + `neoforge` only (`settings.gradle`).
  - Updated `neoforge.mods.toml` (`neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, removed `monolib`), `pack.mcmeta` (`min_format: 129`, `max_format: [129, 0]`), and both `*.mixins.json` (`compatibilityLevel: "JAVA_25"`).
- **Registries & Rendering:**
  - Updated `RegistryNeoForge`, `ModBowItemsNeoForge`, `ModArrowItemsNeoForge`, and `ModEntityTypesNeoForge` to pass `ResourceKey` IDs via `Item.Properties.setId(...)` / `EntityType.Builder.build(key)` and use `Registries.ITEM` / `Registries.ENTITY_TYPE`.
  - Replaced `EntityRenderersEvent.RegisterRenderers` in `MoreBowsAndArrowsNeoForgeClient` with `DependentDeferredRegister.createEntityRenderers(Constants.MOD_ID)` registered on the mod event bus when `FMLEnvironment.getDist() == Dist.CLIENT`.
  - Updated `TieredArrowEntityRenderer` to `ArrowRenderer<TieredArrowEntity, TieredArrowRenderState>` using `Identifier`.
  - Replaced legacy `ItemProperties.register` bow pull predicates (`TieredBowUtil`) with native 26.4 `assets/more_bows_and_arrows/items/*.json` (`minecraft:condition` `minecraft:using_item` + `minecraft:range_dispatch` `minecraft:use_duration`).
- **Gameplay, Entities & Mixins:**
  - Updated `AbstractArrow` -> `world.entity.projectile.arrow.AbstractArrow`, `Chicken` -> `animal.chicken.Chicken`, `Sheep` -> `animal.sheep.Sheep`, `Zombie` -> `monster.zombie.Zombie`, `EntityType.*` -> `EntityTypes.*` with `EntitySpawnReason.TRIGGERED`, `moveTo` -> `snapTo`, `MobEffects.MOVEMENT_SLOWDOWN` -> `SLOWNESS`, `MobEffects.HEAL` -> `INSTANT_HEALTH`, `Feature.isDirt` -> `state.is(BlockTags.DIRT)`, `level().random` -> `level().getRandom()`.
  - Updated `hurt` -> `hurtServer(ServerLevel, ...)` in `CommonAbstractArrowMixin` and `ArrowHitsEntityInteractions`; updated `Sheep.shear(ServerLevel, SoundSource.PLAYERS, ItemStack.EMPTY)`; updated `TieredArrowEntity` base damage to `2.0 + tier.bonusDamage()`; updated `DragonBreathUtil` to `cloud.setCustomParticle(PowerParticleOption.create(ParticleTypes.DRAGON_BREATH, 1.0F))`.
  - Updated `TieredBowItem` and `TieredArrowItem` `appendHoverText` to `TooltipDisplay` + `Consumer<Component>`; attached `DispenseBehaviorIds.DEFAULT_PROJECTILE` via `Item.Properties.dispensed(...)` in `TieredArrowItem`.
  - Updated `ModTabsNeoForge` to `withTabsBefore(ResourceKey.create(Registries.CREATIVE_MODE_TAB, Identifier.withDefaultNamespace("spawn_eggs")))` and `NeoForgePlatformHelper` to `FMLLoader.getCurrent().isProduction()`.
- **Assets & Data Migration:**
  - Migrated all `81` recipe JSONs (`crafting_shaped` and `smithing_transform`) to 26.4 string ingredient format.
  - Generated all `82` `assets/more_bows_and_arrows/items/*.json` item definitions and stripped legacy `overrides` from bow item models.

## Removed or Degraded Features
- Removed MonoLib `Sailing.register(...)` banner call in `MoreBowsAndArrowsNeoForge` (no gameplay impact; makes the mod standalone).
- Removed dead unused private helper methods (`randomExplosions`, `randomExplosion`, `randomColors`, `randomColor`) in `FireworkUtil` that referenced removed `DyeColor.getFireworkColor()` (not called anywhere upstream).
- `ModDispenserBehaviorsNeoForge.register()` is now a no-op because MC 26.4 uses `DataComponents.DISPENSE_BEHAVIOR` via `Item.Properties.dispensed(DispenseBehaviorIds.DEFAULT_PROJECTILE)` on `TieredArrowItem`.
- `TieredBowUtil.registerItemProperties(...)` is now a no-op because MC 26.4 reads bow pull models from `assets/more_bows_and_arrows/items/*.json`.

## Build and Checks
- Built via `gradle_gate.py -- ./gradlew :neoforge:jar --no-daemon` (`BUILD SUCCESSFUL`).
- `check_jar.py`:
  ```text
  mod more_bows_and_arrows 4.0.0 | license All Rights Reserved
    dep neoforge required [26.4,)
    dep minecraft required [26.4,26.5)
  37 classes, max major 69, 690 entries
  OK
  ```
- Mixin targets verified against MC 26.4 patched source (`AbstractArrow.onHitEntity`, `AbstractArrow.onHitBlock`, `AbstractArrow.doPostHurtEffects`, `TitleScreen.init()V`).

Not tested in game.

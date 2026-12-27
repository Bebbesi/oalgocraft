# `tacztweaks` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `tacztweaks`
- **Version**: `3.0.0-alpha.13+26.4-neoforge`
- **JAR**: `tacz-tweaks-3.0.0-alpha.13+26.4-neoforge.jar` (`4354883` B, SHA-256 `89CB4B5F9CD6A197579552983A3A9EBE71A1D4049A571177088AAA2BEAFECC4D`)
- **Owning Suite**: `KotlinAddons-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# TaCZ Tweaks — MC 26.4 Port Notes

- **Slug:** `tacz-tweaks`
- **Upstream repository:** `https://github.com/MUKSC/TaCZTweaks`
- **Branch / commit:** `v3` @ `44972dfec50c237635ab044003cd445c3410e97f`
- **License:** GNU General Public License v3.0 (`GPL-3.0-only`, verified from upstream `LICENSE`)
- **Mod id / version:** `tacztweaks` `3.0.0-alpha.13+26.4-neoforge`
- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / ModDevGradle `2.0.150` / Gradle `9.8.1` / Java `25` (Kotlin `2.3.0`)
- **Built jar:** `tacz-tweaks-3.0.0-alpha.13+26.4-neoforge.jar` (4,331,527 bytes, SHA-256 `efe99688dd7f5557d96ee234e024c663c3336b694e4a627a7945f153f779f53f`)
- **Dependencies (`META-INF/neoforge.mods.toml`):**
  - `neoforge` required `[26.4,)`
  - `minecraft` required `[26.4,26.5)`
  - `kotlinforforge` required `[6.6.0,)`
  - `yet_another_config_lib_v3` required `[3.9.12+26.4-neoforge,)` (official MC 26.4 release on Modrinth/isXander Maven)
  - `tacz` required `[1.2.0,1.2.1)` (tested against ported `tacz-neoforge-26.4-1.2.0-hotfix2.jar`)
  - Nested JarJar libs: `mixinextras-neoforge-0.5.4.jar`, `mixinsquared-neoforge-0.3.7-beta.1.jar`
  - Note: Pass `-PtaczJar=<path-to-tacz-26.4-jar>` when building locally; no local paths are hardcoded in the patch.

## Summary of Changes

1. **Build & Stonecutter (`26.4-neoforge`):**
   - Added `versions/26.4-neoforge/gradle.properties` targeting MC `26.4`, NeoForge `26.4.0.32-beta`, Java `25`, KotlinForForge `6.6.0`, and YACL `3.9.12+26.4-neoforge`.
   - Bumped `net.neoforged.moddev` to `2.0.150`, `kotlin-gradle-plugin` to `2.3.0` (for JVM 25 target support), and Gradle wrapper to `9.8.1`.
   - Added `noop.gradle.kts` so Stonecutter evaluates `26.4-neoforge` while keeping `vcsVersion = "1.20.1-forge"` without configuring legacy Fabric/Forge subprojects.
   - Removed `JvmVendorSpec.JETBRAINS`, skipped `parchment` on `26.4`, set `pack_format` to `104` (MC 26.4 `RESOURCE_PACK_FORMAT_MAJOR`), and redirected `sourceSets.main` for `26.4` to Stonecutter's generated `main/{java,kotlin,resources}[-neoforge]` directories (including Java dirs for Kotlin cross-compilation).
   - Updated `neoforge.gradle.kts` to accept `-PtaczJar=...` and extract `simplebedrockmodel-*.jar` from `META-INF/jarjar/` as `compileOnly`, and marked optional compat `compileOnly` dependencies `isTransitive = false`.
   - Fixed `loaderVersion = "[${kotlin_loader_version},)"` in `META-INF/neoforge.mods.toml` and updated version ranges to `[26.4,)` (`neoforge`) and `[26.4,26.5)` (`minecraft`).

2. **NeoForge 26.4 & MC 26.4 API Migration:**
   - Migrated NeoForge APIs: `FMLEnvironment.getDist()`, `NewDatapackRegistryEvent.worldRegistry`, `AddServerReloadListenersEvent`, `AddClientReloadListenersEvent`, `BreakBlockEvent`, `LivingShieldBlockEvent.setShieldDamage(int)`, `ClientPacketDistributor.sendToServer`, `ClientPayloadContext`, and `context.player().level().server`.
   - Migrated `ResourceLocation` -> `Identifier`, `writeResourceLocation`/`readResourceLocation` -> `writeIdentifier`/`readIdentifier`, `advancements.critereon` -> `advancements.predicates` (and `entity.EntityPredicate`), `Tiers` -> `ToolMaterial`, `Boat` -> `AbstractBoat`, `EntityTypes.ENDERMAN`, `KeyMapping.Category`, 5-arg `ToggleKeyMapping`, `Permissions.COMMANDS_GAMEMASTER`, `player.nameAndId()`, `minecraft.isLocalServer`, `inventory.nonEquipmentItems`, `ChunkPos.containing`, `sendBlockUpdated`, `BlockStateParser.parseForBlock(BuiltInRegistries.BLOCK, ...)`, `Tag.asString().orElse("")`, `MobEffect.applyEffectTick(ServerLevel, ...)`, `FakePlayer.getDestroySpeed(BlockState, BlockPos)`, `SimpleJsonResourceReloadListener(ExtraCodecs.JSON, FileToIdConverter.json(directory))`, `ParticleArgument.INSTANCE.parse(reader, ParseContext.of(source))`, `LocalCoordinates.parseXYZ`, `createCommandSourceStackForNameResolution`, and `sendParticles(..., force, false, ...)`.
   - Updated `AdvancedMinMaxBounds` (`NumberRange.kt`) and `JsonCodecs.kt` from removed `NumberProvider` to MC 26.4 `ContextFloatProvider`/`ContextIntProvider` and `ValidationContext`.
   - Added `: Any` bounds for JSpecify `@NullMarked` compatibility in Kotlin 2.3.
   - Removed deprecated `EffectCure`/`fillEffectCures` override from `FlagStatusEffect.kt` (removed in NeoForge 26.4).
   - Switched `LRTacticalManager.Inner.getWeaponId` to invoke `getId(ItemStack)` reflectively so it compiles against `lr-tactical` 1.21.1 `compileOnly` while returning `Identifier` cleanly on 26.4.

3. **Mixin Updates (Verified Against MC 26.4 & TaCZ 26.4 Bytecode):**
   - `RenderCrosshairEventMixin`: `GuiGraphics` -> `GuiGraphicsExtractor`.
   - `PlayerRendererMixin`: `AvatarRenderer` / `AvatarRenderState` (`swimAmount` and `isVisuallySwimming` field accesses).
   - `GunItemRendererWrapperMixin`: `simplebedrockmodel` `MultiBufferSource`.
   - `ItemInHandLayerMixinMixin`: `tacz$submitTail`, `ItemInHandLayer.submit`, `SubmitNodeCollector`, `ArmedEntityRenderStateExtension.tacz$getEntity()`.
   - `EnderManMixin`: `Enderman.hurtServer`.
   - `endermen_evade_bullets/EntityKineticBulletMixin`: `EntityTypes.ENDERMAN` and `Holder$Reference.is(TagKey)`.
   - `ServerPlayerMixin` / `TamableAnimalMixin` (`suppressors_hide_death_messages`): `GameRules.SHOW_DEATH_MESSAGES` via `GameRules.get(GameRule)`.
   - `datapack/shield/LivingEntityMixin`: `hurt` -> `hurtServer`.
   - `datapack/shield/PlayerMixin`: migrated shield disable duration override to `BlocksAttacks.disable` (`disableBlockingForTicks`).
   - Updated TaCZ lambda targets: `ClientMessageRefitGun` (`lambda$handle$3` -> `lambda$handle$0`), `ClientMessageUnloadAttachment` (`lambda$handle$2` -> `lambda$handle$0`), `GunAnimationStateContext` (`lambda$shouldSlide$18` -> `lambda$shouldSlide$0`), `LocalPlayerReload` (`lambda$reload$2` -> `lambda$reload$0`), `SoundPlayManager` (`lambda$playMessageSound$2` -> `lambda$playMessageSound$0`), `AnimationManager` (`lambda$onFire$4` -> `lambda$onFire$0`).
   - `GunSoundInstanceMixin`: `resolve` -> `resolveAndSelectSound`, plus `ResourceLocation` -> `Identifier` across sound/bullet/GUI mixins and `SoundDataAccessor`.

## Removed or Degraded

- None of the core features were removed or stubbed.
- `FlagStatusEffect.fillEffectCures` was dropped because NeoForge 26.4 removed `EffectCure`.
- Optional compatibility mixins (`sable`, `lso`, `apothic_attributes`, `lrtactical`, `sound_physics_evaluate`, `vs`, `firstaid`, `mts`, `crawl`) remain gated behind `ModMixinPlugin` and were not individually verified against 26.4 builds of those optional mods (none are present in the current 26.4 server mod list).
- `pack.mcmeta` uses `pack_format: 104` (assets only; `0` data JSONs in the mod).

## Build and Checks

- Build: `:26.4-neoforge:jar` (`BUILD SUCCESSFUL in 37s`, Java 25, Kotlin 2.3.0)
- `check_jar.py`: `1049 classes, max major 69, 1262 entries` -> `OK` (0 OpenGL/GLFW/GlStateManager/Fabric API references, all mixin classes present, valid JSON/TOML)
- Static mixin audit (`audit_mixin_methods.py`): 0 missing target classes or method names across 131 non-compat mixins (only expected `ProtectionEnchantmentMixin` no-op on `1.21.1+` and `@Definition` expression strings).
- Repo checks: run in PR CI (`ci_checks.py`, `ci_coverage.py`, `agents.py validate`).
- Not tested in game.

## Post-PR Audit Fixes (Round 5)
- Removed stale `refmap` entries from `tacztweaks.mixins.json` and `tacztweaks-neoforge.mixins.json` (`verify_jar.py --skip-links`: `PASS, errors=0, warnings=0`).
- Retargeted `MeleeItemMixin_0_4_0` from `lambda$attack$10` to Java 25 `lambda$attack$0` (verified bytecode offsets 54-61 `? * attackInfo.getFactor()`, `MeleeItem;performAttack(...)`, and LVT slot 9 `attackInfo` against `lrtactical-neoforge-26.4-0.4.4.jar`).
- Verified all other active TaCZ `lambda$` mixin targets against live `tacz-neoforge-26.4-1.2.0-hotfix2.jar` (all OK).
- Verified `en_us.json` (247 keys, 100% coverage of registered effects/attributes/keybinds), `bad_png=0`, `oob_uv=0`, `gl_hits=0`, `bad_json=0`, 0 `data/` JSONs. The 2 `non_mod4` PNGs are standard 18x18 GUI mob effect icons (`disarm.png`, `endless_ammo.png`).
- Live QA fix (#1141/#1143): removed `feature.general.compatibility.vs.MixinExplosionMixin` from `tacztweaks.mixins.json` (MC 26.4 `net.minecraft.world.level.Explosion` is an interface; `vs.ProjectileExplosionMixin` is already an empty stub on 26.4); moved 5 client-target stubs/mixins (`ProtectionEnchantmentMixin`, `sable.BlockGetterMixinMixin`, `sable.lrtactical.CustomExplosionMixin`, `sable.lrtactical.ThrowableItemEntityMixin`, `sound_physics_evaluate.SoundEngineMixin`) from `"mixins"` to `"client"` in `tacztweaks.mixins.json`.
- Live QA fix (#1164/#1165): retargeted `feature.datapack.shield.LivingEntityMixin#tacztweaks$hurt$shield$knockback` from `hurtServer` to `applyItemBlocking` (MC 26.4 bytecode offset 391-395 `damageSource.is(DamageTypeTags.IS_PROJECTILE)`) instead of removing the mixin, because `NeoForgePlatformEvents.kt:58` performs an unchecked cast `CustomShieldEntity.of(event.entity)` on every shield block; removed empty `@Mixin(Minecraft.class)` stub `feature.general.compatibility.firstaid.EventHandlerMixin` from common `"mixins"` in `tacztweaks.mixins.json`.
- Live QA fix (#1200/#1202): removed `accessor.ExplosionAccessor` from `tacztweaks.mixins.json` (targets MC 26.4 interface `net.minecraft.world.level.Explosion`; verified `0` compiled callers in JAR bytecode).
- Live QA fix (#1234/#1235): retargeted `AttachmentPropertyManagerMixin::tacztweaks$postChangeEvent$onPropertyUpdated` from `lambda$postChangeEvent$1` to `lambda$postChangeEvent$0` (matches TaCZ 26.4 `AttachmentPropertyManager` descriptor, offset 24 `internalOnAttachmentPropertyEvent`, and slot 4 `AttachmentCacheProperty`).
- Live QA fix (#1242/#1243): retargeted all 5 references across 3 `ModernKineticGunScriptAPIMixin` classes (`feature.datapack`, `force_first_person_shooting_sound`, `bullet_sounds`) from `lambda$shootOnce$2` to `lambda$shootOnce$1` (verified TaCZ 26.4 `lambda$shootOnce$1` returns `Boolean` and contains `doBulletSpread` @394, `addFreshEntity` @401, `SILENCE_3P_SOUND` @421, `SHOOT_3P_SOUND` @427).

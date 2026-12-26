# TaCZ Tweaks — MC 26.4 Port Notes

- **Slug:** `tacz-tweaks`
- **Upstream repository:** `https://github.com/MUKSC/TaCZTweaks`
- **Branch / commit:** `v3` @ `44972dfec50c237635ab044003cd445c3410e97f`
- **License:** GNU General Public License v3.0 (`GPL-3.0-only`, verified from upstream `LICENSE`)
- **Mod id / version:** `tacztweaks` `3.0.0-alpha.13+26.4-neoforge`
- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / ModDevGradle `2.0.150` / Gradle `9.8.1` / Java `25` (Kotlin `2.3.0`)
- **Built jar:** `tacz-tweaks-3.0.0-alpha.13+26.4-neoforge.jar` (4,334,612 bytes, SHA-256 `2c06e7ab7ca55023e6a196347b877745fc740e9304299690836cf4f1fd291eb2`)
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

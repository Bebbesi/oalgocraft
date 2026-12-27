# `lrtactical` (R5 — MC 26.4 / NeoForge 26.4.0.32-beta)

- **Mod ID**: `lrtactical`
- **Version**: `0.4.4`
- **JAR**: `lrtactical-neoforge-26.4-0.4.4.jar` (`6624187` B, SHA-256 `66EED5F29900ECDBBB39F9A65F83B3A9ABA5199114AE81E69FA30F1A28C07946`)
- **Owning Suite**: `TaCZ-Suite-26.4.jar`
- **Bytecode / Renderer**: Java 25 (`--release 25`, `max_major <= 69`), Native Vulkan (`0` OpenGL/GLFW/`GlStateManager`)
- **QA Status**: Gate 1–4 PASS (verified on live Vulkan RTX 5080 B2-FULL + RTX 3070 DH 3.4.1 / SeedGen 0.9.1 / New Biomes; `0` R4/R5 item audit errors)

## Patch Notes

# lr-tactical — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Slug:** `lr-tactical`
- **Upstream repository:** `https://github.com/LesRaisins-Studios/LesRaisins-Tactical-Equipements`
- **Branch / commit:** `1.21.1` @ `cd7a39ccd681f15c5953f1b76d108458fc983e7c`
- **License:** `GPL-3.0-only` (verified from upstream `LICENSE`)
- **Mod id / version:** `lrtactical` / `0.4.4`
- **Target:** Minecraft `26.4` / NeoForge `26.4.0.32-beta` / ModDevGradle `2.0.150` / Gradle `9.4.1` / Java `25` (native Vulkan renderer)
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `tacz` `[1.2.0,1.3)`; compile-time optional compat against `playeranimator`, `cloth_config`, and `jei` (pass `-PpackModsDir=<mods_dir>` or env `OALGO_MODS_DIR`, auto-extracting nested TaCZ JiJ jars into `build/tacz-jij`).
- **Built jar:** `lrtactical-neoforge-26.4-0.4.4.jar` (`6625257` bytes, sha256 `c11de6f65135ab2efd4eccf5b48bdacae3ca95124684fd89d875a102833d0a6c`)
- **check_jar.py:** `OK` (`208 classes, max major 69, 649 entries`; 0 OpenGL / GLFW / `GlStateManager` / Fabric API references)

## Summary of Changes
1. **Build & Metadata:** Upgraded ModDevGradle to `2.0.150`, Java `25`, `neoforge.mods.toml` (`minecraft [26.4,26.5)`, `neoforge [26.4,)`, `tacz [1.2.0,1.3)`), `lrtactical.mixins.json` (`JAVA_25`), and `pack.mcmeta` (`min_format: 104`, `max_format: [129, 0]`).
2. **Rendering & Vulkan-native Migration:**
   - Removed all `RenderSystem` and `GLFW` calls (`InputConstants` used for mouse/key constants; blind/flash overlay moved from `GameRendererMixin` to `RegisterHudLayersEvent` via `ClientEventsHandler::renderBlindOverlay`).
   - Added `LrTacticalRenderers`, `LrTacticalSpecialModelRenderer`, and `ItemModelResolverMixin` matching TaCZ 26.4's `SubmitNodeMultiBufferSource` + `FirstPersonRenderHandler` pattern (replacing removed `IClientItemExtensions#getCustomRenderer`).
   - Registered entity renderers and particle providers via `DependentDeferredRegister` (`ModClientRegistries`).
   - Ported `ConsumableItemRenderer`, `MeleeItemRenderer`, `ThrowableItemRendererWrapper`, `FlashShieldItemRenderer` (implementing `ResourceManagerReloadListener`), `ThrowableEntityRenderer` (`EntityRenderState` + `ItemStackRenderState.submit`), `SmokeCloudParticle` (`SingleQuadParticle` + `LightCoordsUtil`), `UsingProgressOverlay`/`InteractKeyTextOverlay` (`HudLayer` + `GuiGraphicsExtractor` + `GuiPipeline.TEXTURED`), `CoolDownDecorations` (`extractMainDecorations`), `AbstractClientItemTooltip`, and `ClothConfigScreen` (`extractRenderState` + `Blaze3D.openUri`).
3. **Core MC 26.4 / NeoForge / TaCZ APIs:**
   - Migrated `ResourceLocation` -> `Identifier`, `GuiGraphics` -> `GuiGraphicsExtractor`, `PoseStack.mulPose(Quaternionf)` -> `rotate(...)`, `InteractionResultHolder` -> `InteractionResult`, `UseAnim` -> `ItemUseAnimation`, `ItemTransform`/`ItemTransforms` package moves, `ModConfig.Type` `COMMON`/`SERVER` -> `LOCAL`/`SYNCED`, `Item.Properties.setId(...)` / `EntityType.Builder.build(ResourceKey)` / `clientTrackingRange` / `updateInterval`, `ValueInput`/`ValueOutput` entity serialization, `CustomExplosion` extending `ServerExplosion` (`EventHooks.onExplosionDetonate(..., toBlow)`), `CompoundTag` optional getters + `UUIDUtil.CODEC`, `ClientPacketDistributor.sendToServer`, `LivingEntityMixin` (`applyItemBlocking` handling flash shield bullet blocking and axe disable + `isBlocking` + `breakItem`; removed obsolete `PlayerMixin.disableShield`), `AnvilMenuMixin` (`createResultInternal`), `PlayerModelMixin` (`AvatarRenderState`), `GunSmithTableScreenMixin` (`Matrix3x2fStack`), `CreativePackFiltersMixin`, `PlayerAnimatorAssetManagerMixin`, `AdjustmentYRotModifier` (`PartKey`), `LrSubType` (JEI `ISubtypeInterpreter`), `SoundHandler` (`getIdentifier`/`resolveAndSelectSound`/`getSoundEvent` + reflection on `SoundEngine#instanceToChannel`), `BurnedEffect` (`applyEffectTick(ServerLevel, ...)`), `MeleeItem` (`canPerformAction(ItemInstance, ItemAbility)`), `ConsumableItem`/`ThrowableItem`/`MeleeItem` (`getName` + `ICustomComponentSync`), and `ParticleOptionsDeserializer`.
4. **Data & Assets:**
   - Generated all 5 MC 26.4 `assets/lrtactical/items/*.json` definitions (`consumable`, `detonator`, `flash_shield`, `melee`, `throwable`).
   - Migrated all 20 recipes (`19` `tacz:gun_smith_table_crafting` + `1` `minecraft:crafting_shaped`) to MC 26.4 string ingredient format and renamed `#c:leather` -> `#c:leathers` (9/9 `c:` tags verified against NeoForge 26.4).
   - Stripped JSONC `//` comments and trailing commas from 16 JSON files (`recipe_filters/default.json` + 15 display/index/gunpack JSONs) so all `.json`/`.mcmeta` entries parse strictly.

## Removed or Degraded
- `BurnedEffect#fillEffectCures` removed (`EffectCure` was removed in NeoForge 26.4).
- `FoodProperties.Builder#effect(...)` omitted in `ConsumableIndex` (all consumable effects remain applied in `ConsumableItem#applyEffects`).
- `ThrowableItemEntity#getStepSound` returns `null` (skips step sound) only when a block's `BlockSoundSet` has no `stepSound` (`SoundEvents.STONE_STEP` removed).
- `PlayerMixin#disableShield` removed and replaced by axe-disable handling inside `LivingEntityMixin#lrt$applyFlashShieldBlocking`.

## Checks
- `git apply --reverse --check` passed on upstream `cd7a39ccd681f15c5953f1b76d108458fc983e7c`.
- All 8 mixin targets verified via `javap` against MC 26.4 / TaCZ 26.4 bytecode.
- `check_jar.py`: `OK`.
- **Not tested in game.**

## Live QA Fix (#1370/#1371)
- Extracted client-handling bodies of all 6 S2C messages (`SCustomCoolDownMessage`, `SCustomSound`, `SResetMeleeSyncMessage`, `SShieldDisable`, `SShieldShake`, `SSplashParticle`) into dedicated client-only helper `me.xjqsh.lrtactical.client.LRTacticalClientPackets`, guarded by `if (context.flow().isClientbound() && FMLEnvironment.getDist() == Dist.CLIENT)` (eliminates `NoClassDefFoundError: LocalPlayer` during JVM bytecode verification on dedicated server; verified 0 `net/minecraft/client/` refs in all `/network/message/*.class`).
- Recompiled the 7 `.java` files remotely on `qa-host-a` with JDK 25 (`--release 25`, `max_major=69`) and spliced the 9 resulting `.class` files into the JAR (removed stale `SCustomSound$1.class` if present).
- Updated JAR: `6625257` B, SHA-256 `c11de6f65135ab2efd4eccf5b48bdacae3ca95124684fd89d875a102833d0a6c` (`verify_jar.py --skip-links`: `PASS, 210 classes, max_major=69, errors=0, warnings=0`).

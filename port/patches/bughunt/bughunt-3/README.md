# TaCZ-Suite Bug Hunt, Fixes & Java 25 Optimizations (`bughunt-3`)

Target suite: `out/suites/TaCZ-Suite-26.4.jar` (MC 26.4 / NeoForge `26.4.0.32-beta` / Java 25 `--release 25` `major=69` / native Vulkan `RenderPearl`, `0` GL/GLFW).

Staged manifest: [patch_manifest.json](patch_manifest.json) — **6 target JARs**, **71 `.class` files replaced**, **0 entries deleted**, exact 1:1 inner-class correspondence. (`lradd-neoforge-26.4-0.3.0.jar` audited: 1 class + 1,449 asset/gun-pack entries, `0` errors, `0` bad JSONs — clean, no patch required.)

## Summary by JAR

### 1. `out/jars_r5/tacz_tactical_breaching-neoforge-26.4-1.0.7.jar` (38 classes)
- **`#1726` `ModConfigSpec.isLoaded()` guards:** Added `BallisticBlockConfig.SPEC.isLoaded()` guards across `BallisticBlockHitHandler`, `BallisticDamageStore`, `ArmorHitEffectHandler`, `GasMaskHandler`, `NightstickFlashlightLightHandler`, `ClientCameraShakeHandler`, `ClientMuzzleSmokeRenderer`, `ClientSuppressionEffectsHandler`, `ClientGasMaskHandler`, `BulletDecalManager`, `BurnMarkManager`, `TacticalBreachingConfigScreen`, and all 7 TaCZ mixins (`LivingEntityAimMixin`, `LivingEntityReloadMixin`, `LivingEntityShootMixin`, `LivingEntitySprintMixin`, `LocalPlayerReloadMixin`, `LocalPlayerShootMixin`, `LocalPlayerSprintMixin`).
- **`#1614` `LocalPlayerReloadMixin` retarget:** Retargeted `@ModifyConstant` from stale `lambda$reload$2` (absent in TaCZ 26.4) to `lambda$reload$0` (`GunTime.isWithin(..., 100L)` at offset 37) with `BallisticBlockConfig.SPEC.isLoaded()` guard.
- **MC 26.4 Invisible GUI Text Fix (`TacticalBreachingConfigScreen`):** Fixed all 11 alpha=0 RGB text colors (`0xFFFFFF`, `0xA0A0A0`, `0xE0E0E0`, `0xFFD166`, `0x55FF55`, `0xFF5555`) to opaque `0xFF......` ARGB (`0xFFFFFFFF`, `0xFFA0A0A0`, `0xFFE0E0E0`, `0xFFFFD166`, `0xFF55FF55`, `0xFFFF5555`), plus `isLoaded()` / `minecraft != null` guards when opened from the Main Menu.
- **Tick & Render Optimizations:**
  - `BallisticDamageStore.tick`: empty-map fast-path, `level.isLoaded(pos)` chunk-load guard, hoisted `SHOW_CRACK_PROGRESS`.
  - `ArmorHitEffectHandler`: check `EntityKineticBullet` before config lookup, static `ARMOR_SLOTS`, `clearAll()` on `ServerStoppingEvent`.
  - `ClientMuzzleSmokeRenderer`: empty fast-path + hoisted config values out of 160-wisp inner tick/render loops.
  - `ClientCameraShakeHandler` & `ClientSuppressionEffectsHandler`: idle fast-paths + subnormal IEEE-754 float snap-to-zero (`< 1e-4F`).
  - `BulletDecalManager` & `BurnMarkManager`: empty-first fast-paths, 100ms cleanup throttle (instead of every render frame), hoisted lifetime/raining/material config lookups, precomputed per-decal/mark rotated `Basis`.
  - `GasMaskHandler` & `ClientGasMaskHandler`: check tick interval / worn `GasMaskItem` before config reads.

### 2. `out/jars_r5/taczaddon-1.2.0-neoforge-26.4.jar` (5 classes)
- **`#1726` `isLoaded()` guards:** Guarded TaCZ `KeyConfig.HOLD_TO_AIM` (`ClientConfig.CLIENT_CONFIG_SPEC.isLoaded()`) and `taczaddon` `ClientConfig` getters (`ClientConfig.SPEC.isLoaded()`) across `AimCameraController`, `ClientConfig`, `AbstractContainerScreenMixin`, and `ClientAttachmentItemTooltipMixin`.
- **Render-frame Hot-Path Optimization:** Cached `ModList.get().isLoaded("leawind_third_person" / "perspective_api")` in a `static final boolean` on `VanillaAimCamera`, short-circuited `VanillaAimCamera.end()` when inactive, and fast-pathed idle frames in `AimCameraController.update()` (eliminating per-frame `reset()` / `ModList` lookups when not holding a gun).

### 3. `out/jars_r5/tacz_turrets-neoforge-4.7.0-26.4.jar` (19 classes)
- **`#1726` `isLoaded()` guards:** Added `SPEC.isLoaded()` / `CLIENT_SPEC.isLoaded()` / `COMMON_SPEC.isLoaded()` / TaCZ `CommonConfig.COMMON_CONFIG_SPEC.isLoaded()` guards across `TACZTurretsConfig`, `DesignatorClient`, `TurretReloadSound`, `TurretRenderer`, `TurretScreen`, `ShootSoundMixin`, `TurretEventHandler`, `LaserDesignatorItem`, `TurretLayout`, and `TurretEntity`.
- **Leak Fixes:** Cleared `LaserDesignatorItem.AIMS` (strong `ServerLevel` refs) on `ServerStoppingEvent`, cleared `TurretReloadSound.PLAYING` and `DesignatorClient.firing` on `ClientPlayerNetworkEvent.LoggingOut`, wrapped `ThirdPersonMuzzleParticleManager.currentEntity` in `try/finally`, and cleared `TurretRenderer.RenderState.entityRef = null` after `postRenderPass`.
- **Java 25 & Tick/Render Optimizations:**
  - `LaserDesignatorItem.isActive`: zero-copy `CustomData.matchedBy(ACTIVE_MATCH)` replacing per-frame/per-tick `CompoundTag.copyTag()`.
  - `DesignatorClient.onSubmitGeometry`: lazy `MultiBufferSource.wrapping(...)` only when a visible active designator exists, single `activeHand()` check, reused JOML scratch objects.
  - `TurretReloadSound.onClientTick`: empty-`PLAYING` fast-paths avoiding `Integer` boxing and `removeIf`.
  - `TurretRenderer`: replaced per-frame Reflection `Field.get(this)` in `RenderState.getDataMap()` with a `static final MethodHandle` and used precomputed 6-direction `TurretEntity.frameMatrix(state.up)`.
  - `TurretEntity`: precomputed 6-direction `FRAMES` / `FRAME_MATRICES` lookup tables, cached `isSniper()` per stack+configVersion, version-gated `syncAttributes()`, throttled idle `NO_AMMO` `collectAmmo()` chest scans (10 ticks), cached `TACZTurretsConfig.maxRange()`.
  - `ShootSoundMixin`: check `instanceof TurretEntity` before config read.
  - `TurretScreen`: single `onlinePlayers()` stream+sort per frame instead of up to 6x.

### 4. `out/jars_r5/lrtactical-neoforge-26.4-0.4.4.jar` (3 classes)
- **`#1726` `isLoaded()` guards:** Stored `ClientConfig.SPEC` in `ClientConfig.init()` and guarded `ClientEventsHandler` (`renderBlindOverlay`, `handleShakeClient`) plus `InteractKeyTextOverlay` (TaCZ `RenderConfig.DISABLE_INTERACT_HUD_TEXT` via `CLIENT_CONFIG_SPEC.isLoaded()`).
- **Subnormal Camera-Shake Fix & Leak Guard:** Snapped `shakeTime <= 1e-4` to `0.0` in `ClientEventsHandler.computeCameraAngles` (preventing endless subnormal double decay after a single explosion), reset shake state on `ClientPlayerNetworkEvent.LoggingOut`, and fast-pathed empty `mainHandItem` in `tickAnimation`.

### 5. `out/jars_r5/tacz_eo-1.5.1+26.4-neoforge-26.4.jar` (3 classes)
- **Gun-Shot & Tooltip Optimization:** Added `stack.isEnchanted()` early-return and replaced `Stream.filter().forEach()` with an indexed `for` loop in `EnchantmentValueEffects.apply`.
- **Thread Safety:** Made `TACZEOConfig.initialized` `volatile` with double-checked locking.

### 6. `out/jars_r4/elite_x_quality_guns-6.1-mc26.4.jar` (3 classes)
- **`#1689` Opaque 0xFF ARGB Fix:** Fixed `EliteXConfigScreen.extractRenderState(GuiGraphicsExtractor)` text colors from alpha=0 `0x00FFFFFF` / `0x00A0A0A0` to opaque `0xFFFFFFFF` (`-1`) / `0xFFA0A0A0` (`-6250336`) while preserving the MC 26.4 single-argument override.
- **`#1726` `isLoaded()` guards & Optimization:** Guarded `EliteXConfig.allowAimingDuringReload` / `setAllowAimingDuringReload` with `SPEC.isLoaded()`, guarded `ExplodeUtilMixin` with `CommonConfig.COMMON_CONFIG_SPEC.isLoaded()`, and checked `isInWorldBounds`/`isLoaded`/`isAir` + reused `MutableBlockPos` before allocating immutable `BlockPos`.

## Verification
- `javac --release 25` (Temurin `25.0.5.1`): 42 Java files -> **71/71 `.class` files** (`rc=0`).
- `javap -v -p` across all 71 `.class` files: `major version: 69` (`71/71`), `0` GL/GLFW/`GlStateManager`/`blaze3d/opengl/` refs, all `@EventBusSubscriber` annotations verified `modid`-scoped.
- OW2 ASM 9.11 `CheckClassAdapter` + live Temurin 25 `java -Xverify:all`: **71/71 PASS (`errors=0`)**.
- In-memory spliced bytecode `toolchain/verify_jar.py` across all 6 JARs: **0 errors, 0 warnings, `max_major=69`**, exact 1:1 inner-class correspondence.
- `json.load` + SHA-256 verification on `patch_manifest.json`: **PASS**.

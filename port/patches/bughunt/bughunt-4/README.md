# bughunt-4 — `legendary_monsters` (`MobOverhaul-R5-Suite`) Deep Bug Hunt, Fix & Java 25 Optimization

- **Target JAR:** `out/jars_r5/legendary_monsters-neoforge-26.4-26.4-2.1.15.jar`
- **Target Suite:** `out/suites/MobOverhaul-R5-Suite-26.4.jar`
- **Staged Overlay Dir:** `out/patches/bughunt/bughunt-4/legendary_monsters-neoforge-26.4-26.4-2.1.15/`
- **Patch Manifest:** `out/patches/bughunt/bughunt-4/patch_manifest.json`
- **Totals:** `103` replacement entries (`102` `.class` + `1` `.json`), `7` delete entries (`6` invalid `#1707` assets + `1` obsolete `LMBufferSource$Vertex.class`).

## Summary of Fixes

### 1. EventBus & Config Guards (`#1590`, `#1726`)
- **`Withered_AbominationEntity`**: Stripped stray `@SubscribeEvent` on `aiStep()`; fixed `performAreaAttack()` NPE (`this.getTarget().level()` -> `this.level()`); fixed dead inverted `!LMCompat.isMobGriefing()` check; fixed attack range `&&`/`||` operator precedence; guarded `ModConfig.MOB_CONFIG` reads with `isLoaded()`.
- **`ClientEvent`**: Added `ModConfig.MOB_CONFIG_SPEC.isLoaded()` guards to `onCameraSetup`, `onCameraDistance`, and `renderBossOverlay`; skipped trig calls when `shakeAmplitude == 0`; null-guarded `previousCameraType`; added `ClientPlayerNetworkEvent.LoggingOut` cleanup to prevent cross-world boss-bar/music/render-block leaks.
- **`ItemAttributesRegistry`**: Added `isLoaded()` guard across all 39 config reads; fixed copy-paste wrong config multipliers on `SOUL_GREAT_SWORD` (`SoulGreatSword*`) and `THE_GREAT_FROST` (`TheGreatFrost*`); cached `BASE_REACH_ID` and converted 17 sequential checks into `else if` on `Item`.
- **`ForgeEvents`, `BossMusicPlayer`, `SoundBossMusic`, `WandOfCloudsRightClickEvent`**: Added `isLoaded()` guards, `player != null` & division-by-zero guards, fixed `nextInt() * 100` integer-overflow RNG, removed duplicate `addFreshEntity()` calls after `EntityType.spawn()`, and fixed `findClosestEmptyBlockY` for `y < 0`.

### 2. Full 92 Entity & 4 BE Renderer Audit + Java 25 Optimization (`#1692`)
- **Java 25 Vulkan Bridge (`LMBufferSource`)**: Eliminated per-vertex `Vertex` heap allocations via lazy flat primitive Struct-of-Arrays; removed dead `Matrix4f.invert()` computed every draw call; added `[0, 255]` ARGB channel clamping to prevent mod-256 color wraparound.
- **Renderer Compat Adapters (`LMMobRenderer`, `LMEntityRenderer`, `LMEyesLayer`, `LMBlockEntityRenderer`, `LMBERenderState`)**:
  - Stored `partialTick` in `LMBERenderState` (was hardcoded `0.0F` for all 4 BE renderers).
  - Populated `state.yRot` in `LMEntityRenderer.extractRenderState` (was always `0.0F`); passed entity yaw instead of `netHeadYaw` in `LMMobRenderer`.
  - Bridged `getWhiteOverlayProgress` in `LMMobRenderer` (fixes `BomberRenderer` pre-explosion flash) and `render(...)` in `LMEyesLayer` (fixes `Cloud_GolemRenderer` pulsing angry/normal eyes).
  - Cached `hasCustomRender` per renderer class to skip `LMBufferSource`/`PoseStack` allocation on 30+ renderers that do not override `render(...)`.
- **BE & Beam Culling**: Fixed `SwingingAxeRenderer` & `SomberTrapdoorRenderer` to override MC 26.4 0-arg `shouldRenderOffScreen()Z` (and guarded blockstate properties + removed per-frame `Matrix4f` alloc); disabled premature frustum culling (`affectedByCulling() -> false`) on long beams (`AnnihilationBeamRenderer`, `EnergyBeamRender2d`, `LightningBeamRenderer`, `LightningRenderer`).
- **Boss/Mob Scale Fixes**: Moved `poseStack.scale(...)` from `render(...)` into `scale(...)` on `Frostbitten_GolemRenderer` (1.5x), `PossessedPaladinRenderer` (1.75x), `TheObliteratorRenderer` (0.8x), `Shulker_MimicRenderer` (1.5x), and `SkeloraptorRenderer` (0.5x baby).
- **Vulkan Primitive Topology & Memory Leak Fixes**:
  - Switched `TheObliteratorRenderer` & `PosessedPaladinRenderer` 9-vertex ray loops from `RenderTypes.lightning()` (`QUADS`) to `RenderTypes.dragonRays()` (`TRIANGLES`) and fixed `TheObliteratorRenderer.vertex3` sign.
  - Replaced per-frame `layers.removeIf` + `new WitheredAbominationEyes(this, pEntity)` Entity/ClientLevel leak in `Withered_AbominationRenderer` with a single stateless `WitheredAbominationEyes` layer.
- **NPE, Alpha, Modulo & Push/Pop Fixes**: Fixed null camera in `PlasmaBallRenderer`, `AnnihilationBeamRenderer`, `EnergyBeamRender2d`; null `mc.player` in `LightningBeamRenderer` & `LightningRenderer`; null `blockState` in `LMFallingBlockRenderer`; null `minecraft.level` in `LightningRender`; clamped negative alpha in `TheObliteratorArmedCloneRenderer` & `FallingSoulBladeRenderer`; `Math.floorMod` in `FlameRocketRenderer`, `TheObliteratorFlameyBladesLayer`, `TheObliteratorUltimateFlame`; balanced `pushPose()` in `TornadoRenderer`; stripped post-`popPose()` scale in `IceSpikeRenderer` & `SoulHandRenderer`.
- **Missing/Wrong Textures (0 remaining in bytecode)**: Fixed `AnnihilationPortalRenderer` (`type_b/`), `ChorusEnergyBulletRenderer/Model`, `GoldenHalbertRenderer/Model`, `SpearRenderer/Model`, `SoulHandRenderer`, `AnnihilationPursuerEyes`, `FrostbittenGolemEye`, `PosessedPaladinRenderer`, and `ModBlockEntityWithoutLevelRenderer` (plus lazy model baking). Cached hot-path `Identifier`/`RenderType` constants in all anonymous `EyesLayer` renderers.

### 3. Asset & Particle Cleanup (`#1707`)
- Deleted all 6 invalid non-`[a-z0-9/._-]` asset entries (`new_posessed_paladinAll.png`, `new_posessed_paladinOldNEw.png`, `PatreonFIle.png`, `the_great_frost_3d2Old.png`, `ShulkerExplosionPurple.aseprite`, `Soul_Strike.gif`).
- Fixed `assets/legendary_monsters/particles/black_hole.json` by removing nonexistent `legendary_monsters:black_hole_5` frame.

### 4. Core Runtime Stability
- **`LegendaryMonsters`**: Fixed `BLASTPROOF_HELMET` `!= null && ... || ...` NPE precedence; fixed `workQueue` infinite-leak when `tick <= 0` and eliminated per-tick `ArrayList` allocation when idle.
- **`CommonProxy` / `ClientProxy` / `LMClientPayLoadHandler` / `LMServerPayLoadHandler`**: Switched `bossBarRenderTypes` to `ConcurrentHashMap`, fixed `removeBossBarRender(UUID)` key-type bug + `enqueueWork` thread safety, deduplicated `blockedEntityRenders`, and null-guarded `Minecraft.getInstance().level` in `handleMusic`.
- **Entity AI NPEs**: Fixed `getTarget()` NPEs in `Overgrown_colossusEntity` (plus inverted `!isMobGriefing`), `ChoruslingAttackGoal`, `BigCannonAttackGoal`, and `SideRollSpinGoal` (plus `nextInt() * 100` overflow); replaced `jdk.jfr.Event` import in `ShulkerShieldHurtEvent`.

## Verification
- `javac --release 25` (`Temurin 25.0.5.1`): `66` Java files -> `102` `.class` files, exit code `0`.
- `javap -v` on `102/102` `.class` files: `major == 69`, `0` GL/GLFW/`GlStateManager` refs, `0` missing texture refs, `0` `@SubscribeEvent` on `Withered_AbominationEntity`, `92` entity + `4` BE renderers preserved on `LegendaryMonsters$ClientModEvents`.
- `java -Xverify:all`: `102/102` classes loaded and verified + `LMBufferSource` & `detectCustomRender` unit assertions passed.
- `json.load`: `black_hole.json` and `patch_manifest.json` validated.

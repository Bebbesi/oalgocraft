# tactical-breaching-tacz-sbw ([TaCZ] Tactical Breaching)

- **Slug:** `tactical-breaching-tacz-sbw`
- **Upstream repository:** https://github.com/SmartStreamLabs/TaCZ-Tactical-Breaching-Forge
- **Branch / commit:** `main` @ `2a761b0f2f64c159f5b314e767614f0fdb62a063` (subproject `tacz-tactical-breaching-neoforge-1.21.1`)
- **Licence:** `AGPL-3.0-only` (from upstream `LICENSE` file; upstream `gradle.properties` and Modrinth list `GPL-3.0-only`).
- **Mod id / version:** `tacz_tactical_breaching` / `1.0.7`
- **Dependencies:** `neoforge` `[26.4,)`, `minecraft` `[26.4,26.5)`, `tacz` `[1.2.0,)`.
- **Target:** Minecraft `26.4`, NeoForge `26.4.0.32-beta`, ModDevGradle `2.0.150`, Gradle `9.4.1`, Java `25`.
- **Built jar:** `tacz_tactical_breaching-neoforge-26.4-1.0.7.jar` (193 classes, max major 69, 301 entries, SHA-256 `df79cf66e41b02828f12259e8f4db27ebe67b84406ee9ba02467e8450145b4a4`).

## Changes

- Upgraded `tacz-tactical-breaching-neoforge-1.21.1` to Gradle `9.4.1`, ModDevGradle `2.0.150`, Java `25`, NeoForge `26.4.0.32-beta`, `minecraft_version_range=[26.4,26.5)`, `neo_version_range=[26.4,)`, `loader_version_range=[1,)`, `tacz_version_range=[1.2.0,)`, `mod_license=AGPL-3.0-only`, and `tacz_tactical_breaching.mixins.json` `compatibilityLevel=JAVA_25`.
- Replaced 1.21.1 TaCZ jar paths in `build.gradle` with configurable `-PtaczJar` / `TACZ_JAR` (fallback `libs/`).
- Migrated all 10 world-effect renderers (`BulletDecalManager`, `BurnMarkManager`, `ClientBloodHitFxHandler`, `ClientIndoorSmokeManager`, `ClientMuzzleSmokeRenderer`, `ClientNightstickFlashlightHandler`, `ClientShockwaveDustManager`, `DynamicGunLightManager`, `GlassShardDebrisManager`, `PhysicalDebrisManager`) from removed `RenderSystem` / `Tesselator` / `BufferUploader` / `GameRenderer::getPosition*Shader` / `RenderLevelStageEvent` to NeoForge 26.4 `SubmitCustomGeometryEvent` + `SubmitNodeCollector.submitCustomGeometry(...)` with Vulkan-native `RenderTypes.debugQuads()`, `RenderTypes.lightning()`, and `RenderTypes.entityTranslucent(texture)` via `TacticalRenderTypes.java`.
- Replaced `FragGrenadeRenderTypes` and `BlockEntityWithoutLevelRenderer` item renderers (`FragGrenadeItemRenderer`, `FlashbangGrenadeItemRenderer`) with `RenderTypes.entityCutout(texture)` (emitting degenerate quads for mesh triangles) and MC 26.4 `NoDataSpecialModelRenderer` registered under `ClientRegistries.SPECIAL_MODEL_RENDERER_TYPE` (`items/{frag_grenade,flashbang_grenade}.json`).
- Migrated all 4 entity renderers (`FragGrenadeRenderer`, `FlashbangGrenadeRenderer`, `DroppedMagazineRenderer`, `ShellCasingRenderer`) to MC 26.4 `EntityRenderer<E, S>` with `EntityRenderState`, `ItemModelResolver`, `ItemStackRenderState`, and `submit(...)`.
- Migrated `ClientModEvents` from removed `RegisterMenuScreensEvent` / `EntityRenderersEvent.RegisterRenderers` to `DependentDeferredRegister.MenuScreen` and `DependentDeferredRegister.EntityRenderers`, registered on `Dist.CLIENT`.
- Replaced `org.lwjgl.glfw.GLFW` / `InputConstants.Type.KEYSYM` with `InputConstants.KEY_K` / `InputConstants.Type.KEYBOARD` and `KeyMapping.Category.GAMEPLAY` (0 `org/lwjgl/glfw/` references).
- Migrated `RenderGuiEvent.Post` -> `RenderHudEvent.Post`, `GuiGraphics` -> `GuiGraphicsExtractor` (`text`, `centeredText`, `blit(GuiPipeline.TEXTURED, ...)`, `Matrix3x2fStack.pushMatrix/popMatrix/scale`), `MagazineLoaderScreen` (`AbstractContainerScreen` `extractBackground`/`extractLabels`), `TacticalBreachingConfigScreen` (`extractRenderState`), and `MagazineLoaderMenu` (`Slot.Section`, `Prediction.SERVER_ONLY`, `IMenuTypeExtension.create`).
- Migrated `ModArmorMaterials` and `GasMaskItem` to MC 26.4 `ArmorMaterial` record + `Item.Properties.humanoidArmor(...)` + `assets/tacz_tactical_breaching/equipment/gas_mask.json` (also copy upstream `textures/models/armor/gas_mask_layer_1.png` to `textures/entity/equipment/humanoid/gas_mask.png`; binary PNGs are excluded from `changes.patch.txt`).
- Migrated `SoundType` -> `BlockSoundSet` / `BlockSoundSets` (`SoundSetHelper.java`), `ResourceLocation` -> `Identifier`, `ResourceKey.location()` -> `identifier()`, `InteractionResultHolder` -> `InteractionResult`, `CompoundTag` optional getters, entity `ValueInput` / `ValueOutput` + `hurtServer(...)` + `interact(..., Vec3)`, `ModEntities` `ResourceKey` build, `FMLLoader.getCurrent().getLoadingModList()`, `ModConfig.Type.SYNCED`, `ClientPacketDistributor.sendToServer`, `MenuProvider.writeClientSideData`, `Item.appendHoverText` (`TooltipDisplay`, `Consumer<Component>`), `Player.sendOverlayMessage`, `Direction.getUnitVec3i` / `getApproximateNearest`, `Items.DYE.red()`, `Items.STAINED_GLASS_PANE.white()`, `Blocks.COPPER_BLOCK.weathering()`, `Blocks.IRON_CHAIN`, `GameProfile.name()`, `level.getMinY()`, `level.getRandom()`, `level.isClientSide()`, `PoseStack.rotate(...)`, `Math.clamp`, `DustParticleOptions` packed RGB, `ItemParticleOption(Item)`, and `SingleQuadParticle.setColor`.
- Updated `LivingEntityAimMixin` target from SRG `m_6858_(Z)V` to `setSprinting(Z)V`.
- Migrated data/asset JSONs: `pack.mcmeta` (`min_format: 104, max_format: 129`), all 9 `tacz:gun_smith_table_crafting` recipes (object ingredients -> string ingredients, `minecraft:chain` -> `minecraft:iron_chain`), and created all 9 `assets/tacz_tactical_breaching/items/*.json` item definitions (7 standard + 2 `minecraft:special`).

## Removed or degraded

- `ShellCasingRenderer` uses the MC 26.4 `ItemStackRenderState` fallback item model instead of calling TaCZ `BedrockAmmoModel.render` directly (all casing physics, types, and sounds remain intact).
- `ClientGasMaskExtensions` drops the legacy 1.21.1 `HumanoidModel<LivingEntity>` override in favor of the MC 26.4 `equipment/gas_mask.json` asset.
- `ClientEffectRenderSafety.beginDepthTestedTranslucent/endDepthTestedTranslucent` are no-ops because MC 26.4 `RenderTypes` manage blend/depth/cull state per pipeline.
- Graphics-mode particle throttling (`minecraft.options.graphicsMode()`, removed in MC 26.4) defaults to `"fancy"` (particle-option throttling still works).
- `minecraft.options.hideGui` checks were removed because `RenderHudEvent.Post` is already HUD-gated.
- `HandcuffEventHandler` uses `PlayerEvent.BreakSpeed` cancellation instead of removed `BlockEvent.BreakEvent`.
- `LocalPlayerReloadMixin` still targets `lambda$reload$2` with `require = 0` (in TaCZ 26.4 the `100L` constant resides in `lambda$reload$0`).
- Binary PNG copy `textures/models/armor/gas_mask_layer_1.png` -> `textures/entity/equipment/humanoid/gas_mask.png` is omitted from `changes.patch.txt` (text diffs only) and must be copied when applying the patch.
- Optional `SuperbWarfare*` mixins remain gated behind `superbwarfare` mod presence (not installed in the 26.4 pack).

## Build and checks

- Gradle build (`gradlew build --no-daemon` via `gradle_gate.py`): `BUILD SUCCESSFUL` (exit 0).
- `check_jar.py`: `OK` (193 classes, max major 69, 301 entries, 0 OpenGL/GLFW/GlStateManager/Fabric API references, all 10 mixin classes present, all JSONs valid).
- Statically verified TaCZ 26.4 mixin targets against `tacz-neoforge-26.4-1.2.0-hotfix2.jar` bytecode: `LivingEntityAim.tickSprint` -> `setSprinting(Z)V`, `LivingEntityReload.lambda$reload$0` -> `getShootCoolDown()J`, `LivingEntityShoot.shoot` -> `sprintTimeS:F`, `LocalPlayerShoot.shoot` -> `getSynSprintTime()F`, `LivingEntitySprint.getProcessedSprintStatus(Z)Z`, `LocalPlayerSprint.getProcessedSprintStatus(Z)Z`.
- All patch files are UTF-8 without BOM and LF line endings, with no binaries or local paths.

Not tested in game.

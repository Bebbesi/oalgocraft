# oritechthings — MC 26.4 / NeoForge 26.4.0.32-beta Port

- **Mod ID**: `oritechthings`
- **Version**: `0.1.9`
- **Output JAR**: `out/jars/oritechthings-26.4-0.1.9.jar`
- **Toolchain**: Gradle `9.9.4`, ModDevGradle `2.0.150`, Temurin JDK `25.0.5.1`, `--release 25` (bytecode major `69`)
- **Dependencies**: `oritech-2.0.0-exp18`, `JEI-Suite-26.4`, `GeckoLib-Suite-26.4` (`compileOnly` for `EndericLaserBlockEntity` / `GeoBlockEntity` resolution)
- **Verification**: `toolchain/verify_jar.py` — **PASS** (`66` classes, `max_major=69`, `0` errors, `0` warnings, `0` new link problems)

## Summary of Changes
1. **Build & Metadata**:
   - Added `compileOnly name: 'GeckoLib-Suite-26.4'` to `build.gradle` so `AdvancedTargetDesignator` compiles against `EndericLaserBlockEntity` (`GeoBlockEntity`).
   - Kept `oritechthings.mixins.json` at `compatibilityLevel: "JAVA_25"` with no stale refmap.
   - `pack.mcmeta` uses `min_format: [104, 0]`, `max_format: [129, 0]`; `META-INF/neoforge.mods.toml` targets `loaderVersion = "[13,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`.
2. **Removed Obsolete Datagen & Worldgen Java Classes**:
   - Removed `src/main/java/com/lumengrid/oritechthings/datagen/` (13 files) and `src/main/java/com/lumengrid/oritechthings/worldgen/` (3 files) — all generated assets/data are already bundled in `src/main/resources/` (`blockstates`, `items` [55 defs], `lang`, `models`, `textures`, `loot_table`, `recipe`, `tags`).
   - Migrated `data/minecraft/worldgen/configured_feature/amethyst_geode.json` to MC 26.4 `data/minecraft/worldgen/feature/amethyst_geode.json` (flattened `GeodeFeature` schema with `minecraft:weighted` `inner_layer_provider`).
3. **Registration & Client/Server Split**:
   - `ModMenuTypes.java`: `Registries.MENU` + `ExtendedMenuSupplier<T>`.
   - `ModEntities.java`: `Registries.BLOCK_ENTITY_TYPE` / `Registries.ENTITY_TYPE` (removed deprecation warnings).
   - `GameBusClientEvents.java`: converted to `@Mod(value = OritechThings.MOD_ID, dist = Dist.CLIENT)` using `DependentDeferredRegister` (`createMenuScreens`, `createBlockEntityRenderers`, `createEntityRenderers`), and moved `AddClientReloadListenersEvent` here from `ModBusEvents.java` so dedicated servers never load client-only classes.
   - `OritechThings.java`: removed client-only `EntityRenderers.register(...)` and duplicate `NeoForge.EVENT_BUS.register(RenderWorldLastEvent.class)`.
4. **Rendering & GUI Migration (MC 26.4 / Vulkan / RenderPearl)**:
   - `RenderBlockUtils.java` & `RenderWorldLastEvent.java`: migrated from `RenderLevelStageEvent.AfterTranslucentBlocks` / `MultiBufferSource` / `getMainCamera()` / `renderBuffers()` to `ExtractLevelRenderStateEvent` + `SubmitCustomGeometryEvent` + `SubmitNodeCollector.submitCustomGeometry(..., RenderTypes.lines(), ...)` with `.setLineWidth(2.5f)` and removed unused `lastLogTime` / `System.currentTimeMillis()`.
   - `AcceleratorSpeedSensorBlockEntityRender.java`: `poseStack.mulPose(Axis.YP.rotationDegrees(...))` -> `poseStack.rotateDegrees(Axis.YP, state.rotation)`.
   - `AcceleratorSpeedSensorScreen.java`: 1-arg `extractContents` / `extractLabels`, `arrowToggle.setVisible(...)`, removed `EditBox.setFilter(...)` (sanitizes non-digits in `onSpeedEntered`), fixed linked status text color alpha (`0xFF55FF55` / `0xFFFF5555`).
   - `ToggleButton.java` / `CustomButton.java` / `Slider.java` / `FramePlacerScreen.java`: 1-arg `extractContents` / `extractWidgetRenderState` / `extractRenderState`.
   - `FramePlacerScreen.java` & `ScreenOpener.java`: `Minecraft.getInstance().setScreen(...)` -> `Minecraft.getInstance().gui.setScreen(...)`.
5. **Gameplay / Blocks / Items / Menus**:
   - `ModBlocks.java`: `SoundType.AMETHYST` -> `BlockSoundSets.AMETHYST_BLOCK`.
   - `ModItems.java`: `properties.spawnEgg(...)` -> `properties.spawns(...)`.
   - `InfestedAmethystBlock.java`: added `@Nullable Entity breaker` 6th parameter to `spawnAfterBreak`.
   - `AcceleratorSpeedSensorBlock.java`: removed obsolete `codec()` override; 1-arg `player.openMenu(menuProvider)`.
   - `AcceleratorMagneticFieldBlock.java`: 1-arg `player.openMenu(...)` (`ExpandableEnergyStorageBlockEntity` already implements `writeClientSideData`).
   - `AcceleratorSpeedSensorBlockEntity.java`: `getUpdateTag(HolderGetter.Provider)` and added `writeClientSideData` to send `BlockPos` to client menu.
   - `AcceleratorSpeedSensorMenu.java`: added `Slot.Section.INVENTORY` / `Slot.Section.HOTBAR`.
6. **Mixin Target Verification (`oritech-2.0.0-exp18.jar`)**:
   - `AcceleratorMotorBlockMixin.java`: **critical runtime fix** — `AcceleratorMotorBlock` no longer overrides `onRemove`; retargeted to `AcceleratorPassthroughBlock.affectNeighborsAfterRemoval(BlockState, ServerLevel, BlockPos, boolean)` guarded by `if (!((Object) this instanceof AcceleratorMotorBlock)) return;`.
   - Verified the other 6 mixins (`AcceleratorControllerBlockEntityMixin`, `AcceleratorMotorInteractionMixin`, `AcceleratorMotorTooltipMixin`, `AcceleratorParticleLogicMixin`, `DronePortEntityMixin`, `MachineAddonBlockMixin`) match exact target classes, methods, and shadowed fields in `oritech-2.0.0-exp18.jar`.
7. **Hygiene Checks**:
   - Zero OpenGL/GLFW/GlStateManager calls, zero `ClientLevel` leaks, zero `ModConfig.Type` / `Mth.clamp` / `PushReaction` issues.
   - All `recipe/` JSONs already use MC 26.4 flat string ingredients (`oritech:assembler` / `oritech:atomic_forge` / `minecraft:crafting_*`); zero legacy `recipe_unlocked` advancements.

# Create Realism (`realism` `0.7.1-mc26.4`) — MC 26.4 Port

## Target Stack
- Minecraft `26.4` (`pack.mcmeta`: `min_format: [104, 0]`, `max_format: [129, 0]`)
- NeoForge `26.4.0.32-beta` (`loaderVersion = "[13,)"`, EventBus 8.0.5)
- Create `6.0.11` + DragonLib `26.4` (via `C:\oalgo_v3_test\game\mods\Create-Suite-26.4.jar`)
- Java `25` (`--release 25`, bytecode major `69`, `compatibilityLevel: "JAVA_25"`)
- Native Vulkan (`RenderPearl`) + SDL3 (`lwjgl-sdl`) — zero OpenGL / GLFW / `GlStateManager` / `RenderSystem`

## Artifact
- **JAR**: `out/jars/realism-0.7.1-mc26.4.jar`
- **Size**: `452,937` bytes
- **Classes**: `99` (`min_major=69`, `max_major=69`)
- **SHA-256**: `150DDFEDEAE392C2D2A418D0C11E282563FA3ED6D9562A98DB970FE0718628AF`
- **Verification**: `verify_jar.py` → `PASS` (`errors=0, warnings=0`, `check_jar_links.py rc=0`, `99 changed classes, 0 new problems`)
- **Audit**: `BAD_RES: []`, `BAD_REFS: []`, `TOML_HAS_ARCH: False` (only string literal `purplecreate.tramways.*` inside `TramwaysCompat` reflection loader)

## Summary of Changes

### 1. Architectury Removal (Pure NeoForge 26.4)
Removed all 6 Architectury imports and the `architectury` mod dependency from `neoforge.mods.toml`:
- `RealismExpectPlatform.java`: removed `@ExpectPlatform`, delegates directly to `RealismExpectPlatformImpl`.
- `RealismSounds.java`: replaced Architectury `DeferredRegister` / `RegistrySupplier` with NeoForge `DeferredRegister.create(Registries.SOUND_EVENT, MOD_ID)` / `DeferredHolder`, registered on `modEventBus` in `RealismModForge`.
- `RNetworking.java` & `RNetworkingImpl.java`: removed `@ExpectPlatform`, wired `RNetworkingImpl.init(modEventBus)` directly in `RealismModForge` constructor (fixes `RegisterPayloadHandlersEvent` timing), fixed `NeoForgePacket.write` to write `readableBytes()` instead of backing array capacity, delegated clientbound handling to `RealismClientSetup.handleClientPacket` and serverbound sending to `RealismClientSetup.sendPacketToServer` (`ClientPacketDistributor.sendToServer`).
- `RealismClientSetup.java`: replaced `KeyMappingRegistry`, `ClientTickEvent.CLIENT_POST`, `ClientPlayerEvent.CLIENT_PLAYER_QUIT` with `RegisterKeyMappingsEvent`, NeoForge `ClientTickEvent.Post`, and `ClientPlayerNetworkEvent.LoggingOut`. Updated `KeyMapping` to use `KeyMapping.Category.register(RealismMod.id("realism"))`, `InputConstants.KEY_V`, and `mc.gui.screen()`.
- `CommonEventsImpl.java` & `ComputeCameraAngleser.java`: scoped `@EventBusSubscriber(modid = RealismMod.MOD_ID)` and removed removed `bus = EventBusSubscriber.Bus.MOD`; added null guards for player/carriage/entity.
- Removed stale resources: `architectury.common.json`, `realism-common-refmap.json`, `realism.accesswidener`, `forge-backup/`, `META-INF/jars/mixinextras-neoforge-0.3.5.jar`.

### 2. Optional Tramways Compatibility
- `TramwaysCompat.java`: rewritten with lazy pure reflection (`Class.forName`) so `purplecreate.tramways` is not required at compile time or runtime; uses `tag.getIntOr("Throttle", 0)`.
- `GenLang.java`: removed `TPonders` import and call.
- Removed compile-time-only `ITramSignPoint.java` and `mixinaccesors/TramSignDataAccessor.java` (removed from `realismCommon.mixins.json`).

### 3. Rendering & Input (Vulkan / SDL3 / MC 26.4)
- Zero `org.lwjgl.glfw.GLFW` imports: replaced with `InputConstants` (`KEY_ESCAPE`, `KEY_V`, `KEY_BACKSPACE`, `KEY_EQUALS`, `KEY_ADD`, `KEY_MINUS`, `KEY_RETURN`, `KEY_NUMPADENTER`) and 1-arg `InputConstants.isKeyDown(int)`.
- `ETCStools.java`: removed `RenderSystem`, `BufferUploader`, `Tesselator`, `BufferBuilder`, `MeshData`, `GameRenderer`, `DefaultVertexFormat`, `VertexFormat`, `Matrix4f`, `PoseStack`. Rewrote `renderElement` with `GuiPipeline.TEXTURED` and `optimizedRenderSpeedCurve` with Vulkan-native rotated `Matrix3x2fStack` + `GuiGraphicsExtractor.fill(GuiPipeline.DEFAULT, ...)` quads.
- `ETCS.java`: migrated `PoseStack` → `org.joml.Matrix3x2fStack`, removed `RenderSystem.setShaderTexture`, switched `blit` → `blit(GuiPipeline.TEXTURED, ...)`, `drawString` → `text(..., 0xFF..., ...)`, `Identifier.tryBuild` → `RealismMod.id`, `CompoundTag` getters → `*Or(...)` / `getCompoundOrEmpty`.
- `ETCSGui.java`: replaced GLFW keys and `pushPose`/`popPose` → `pushMatrix`/`popMatrix`.
- `AllRealismIcons.java`: updated `ScreenElement` import to `net.createmod.catnip.api.client.gui.element.ScreenElement` and 10-arg `GuiPipeline.TEXTURED` `blit`.
- `RealismScreens.java`: updated to MC 26.4 `Screen` API (`extractRenderState`, `mouseClicked(MouseButtonEvent, boolean)`, `keyPressed(KeyEvent)`) and `new DLScreen<>(builder)`.

### 4. Mixin Audit (`javap -p -s` vs live `Create-Suite-26.4.jar` & MC 26.4)
All configs set to `compatibilityLevel: "JAVA_25"`, no refmaps, zero interface targets, all client mixins under `"client"`.
- `realismCommon.mixins.json`:
  - `BezierConnectionMixin`: updated `Couple` import to `catnip.api.data.Couple`. Target fields/methods verified.
  - `CarriageDimensionalEntityMixin`: updated `Couple` & `VecHelper` imports, `Mth.clamp(double/float)` → `Math.clamp`. Target `this$0`, `rotationAnchors`, `alignEntity` verified.
  - `NavigationMixin`: verified `train`, `destination`, `control(TravellingPoint)`.
  - `OrientedContraptionEntityMixin`: `compound.getFloatOr("Roll", 0f)`. Target `getInitialYaw`, `writeAdditional`, `readAdditional` verified.
  - `ScheduleRuntimeMixin`: `level.getOverworldClockTime()`, `getLongOr`/`getBooleanOr`. Target `state`, `destinationReached`, `tickConditions`, `reset`, `write`, `read` verified.
  - `TrainMixin`: added `Level level` param to `tick(Level, CallbackInfo)`, `getCompoundOrEmpty`. Target `tick(Level)`, `earlyTick(Level)`, `write`, `read`, `acceleration` verified.
  - `client.CarriageContraptionEntityMixin`: verified `carriage`, `startControlling(BlockPos, Player)`.
  - `client.ControlsHandlerMixin`: fixed `@Redirect` target to `InputConstants;isKeyDown(I)Z`, removed `long window` arg and `GLFW`.
  - `client.StationScreenMixin`: `visible` → `isVisible()`/`setVisible(boolean)`, `Renderable` lambda `(graphics) ->`, removed stale `remap = true`.
  - `client.TrackPlacementMixin` & `mixinaccesors.PlacementInfoAccessor`: verified `end1`, `end2`, `curve`.
  - `mixinaccesors.ScreenAccessor`: verified `addRenderableWidget`, `addRenderableOnly`.
  - Removed `mixinaccesors.TramSignDataAccessor` (optional mod absent).
- `realismForge.mixins.json`:
  - Moved `TrackPlacementOverlayMixin` & `TrainHudMixin` from `"mixins"` to `"client"`.
  - `TrackPlacementOverlayMixin`: removed `DeltaTracker` param, `graphics.text(..., 0xFFFFFFFF, false)`.
  - `TrainHudMixin`: removed `DeltaTracker` param, updated `@At` target to `Lorg/joml/Matrix3x2fStack;pushMatrix()Lorg/joml/Matrix3x2fStack;`, added null check on `getCarriage()`.
  - `client.AbstractContraptionEntityMixin`: added `BlockPos pos` param to `AfterStopControlling(BlockPos, CallbackInfo)`, updated `VecHelper` import.
  - `client.OrientedContraptionEntityRenderMixin`: verified `applyLocalTransforms(PoseStack, float)`.

### 5. Miscellaneous 26.4 Fixes
- `RNBTHelper.java`: `putUUID`/`getUUID` → `store`/`read` with `UUIDUtil.CODEC`.
- `TrainSettings.java`: `getStringOr`/`getDoubleOr`/`getFloatOr`/`getBooleanOr` with safe enum fallback.
- `TimeOfDayRealistic.java`: `level.getOverworldClockTime()`, `context.contains(DEPART_AT)` / `getLongOr`, `Math.clamp(int, ...)`, `l.setVisible(false)`.
- `ETCSStartStopPacket.java`, `RouteGuidanceSavePacket.java`, `TrainSettingsSavePacket.java`: `player.server`/`player.getServer()` → `player.level().getServer()`.
- Catnip package relocations (`catnip.api.data.Couple`, `catnip.api.math.VecHelper`, `catnip.api.client.gui.element.ScreenElement`) across `RouteGuidance`, `RouteGuidanceManager`, `RouteTurnFinder`, `SignalFinder`.

### Notes
- Leftover unused `net/realism/javazoom/` and `META-INF/maven/javazoom/` resources from upstream were left untouched (unreferenced by Java code, pass `verify_jar.py` cleanly).
- Non-fatal deprecation warnings remain in `VecHelper.getCenterOf`/`VecHelper.lerp` and `TrainSettingsGui` raw generic types.

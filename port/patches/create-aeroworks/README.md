# Create: Aeroworks 1.5.0 — MC 26.4 / NeoForge 26.4.0.32-beta / Native Vulkan Port

Ported `create-aeroworks` (`modId = "aeroworks"`, `version = "1.5.0"`) from decompiled MC 1.21.1 source (`sources/create-aeroworks/decompiled/`, 157 Java files) to MC 26.4 / NeoForge 26.4.0.32-beta / Create 6.0.11 (`Create-Suite-26.4.jar`) / Sable 2.0.7 / Create: Aeronautics 1.3.2 / Simulated 1.3.2 / Java 25 (`--release 25`, bytecode major 69) / Vulkan + SDL3.

## Artifact
- **JAR**: `out\jars\aeroworks-26.4-1.5.0.jar` (`722,834` bytes, `640` entries, `213` classes, bytecode major `[69]`)
- **SHA-256**: `76660044A238BE01CF187B9085C0EDD7D5A11CBE14DFDF5E3F8BB5EAC6942428`
- **Build workspace**: `work\aero-bb-create-aeroworks\`

## Verification Summary
- **`verify_jar.py`**: `[PASS] aeroworks-26.4-1.5.0.jar: 213 classes, max_major=69, errors=0, warnings=0`
- **`check_jar_links.py`**: **0** non-sable/simulated/ASM link errors. All 52 reported entries are:
  - `40` `dev/ryanhcode/sable/*` (provided by `sable-neoforge-26.4-2.0.7.jar`)
  - `10` `dev/simulated_team/simulated/*` (provided by `simulated-neoforge-26.4-1.3.2.jar`)
  - `2` `org/objectweb/asm/tree/ClassNode.{fields,methods}` (provided by NeoForge runtime)
- **GL/GLFW/GSM/RenderSystem bytecode scan**: **0** hits across all 213 classes.
- **Excluded stale/optional artifacts**: `.cache` excluded; `drivebysable` and `drivebywire` compat classes and mixin configs excluded cleanly (mods absent from target stack).
- **Mixin audit** (`JAVA_25`, no stale refmap, client mixins under `"client"`):
  - `aeroworks.mixins.json`: `GameRendererMixin` (retargeted to `Minecraft#pick(F)V`, `player`, `hitResult`), `KeyboardHandlerMixin` (`keyPress(JILnet/minecraft/client/input/KeyEvent;)V`), `MouseHandlerMixin` (`onButton(JLnet/minecraft/client/input/MouseButtonInfo;I)V`, `onScroll(JDD)V`, `turnPlayer(D)V`) — all verified byte-for-byte via `javap`.
  - `aeroworks-simulated.mixins.json` (`requiredMods = ["simulated"]`, gated by `SimulatedMixinPlugin`): `LinkedTypewriterBlockEntityMixin` (`sendConnectMessage`, `sendDisconnectMessage`), `LinkedTypewriterInteractionHandlerMixin` (`tick()V`) — all verified byte-for-byte against `simulated-neoforge-26.4-1.3.2.jar`.

## Key Changes Applied
1. **Build & Dependencies (`build.gradle`, `gradle.properties`)**:
   - Wired `compileOnly files(...)` against `work\aero-deps\{sable,veil,aeronautics,offroad,simulated}`, `Create-Suite-26.4.jar`, `JEI-Suite-26.4.jar`, and `toolchain\nested_libs\{Registrate-MC26.4-1.6.0+nknown,sable-companion-common-1.21.1-1.6.0,mixinextras-neoforge-0.4.1}.jar`.
   - `org.gradle.daemon=false`, `-Xmx3G`, `--release 25` (major 69).
   - Excluded absent optional compat (`drivebysable`, `drivebywire`, `ChannelPublishDiff`), datagen-only (`foundation/data/**`), and GL shader class (`AeroworksShaders.java` + `assets/aeroworks/shaders/**`).
2. **Core MC 26.4 / NeoForge 26.4 / Create-Suite-26.4 API Migration**:
   - Bulk-remapped 76+ files: `ResourceLocation` -> `Identifier`, `GuiGraphics` -> `GuiGraphicsExtractor`, `RenderType` -> `rendertype.RenderType` + `RenderTypes`, `BakedQuad` -> `model.geometry.BakedQuad`, `BlockAndTintGetter` -> `renderer.block.BlockAndTintGetter`, `ModelData`/`ModelProperty` -> `neoforge.model.data.*`, `DirectionProperty` -> `EnumProperty<Direction>`, `ItemInteractionResult`/`InteractionResultHolder` -> `InteractionResult`, `Level.isClientSide` -> `isClientSide()`, `Mth.clamp` -> `Math.clamp`, `Catnip`/`Ponder` `.api.`/`.api.client.`/`.impl.client.` package splits, `CompoundTag` `*Or` / `getCompoundOrEmpty` / `getListOrEmpty` / `keySet()`, `DataComponentGetter`, `BlockSoundSet` (`state.getSounds(level).placeSound()`), `PoseStack.rotate(...)`, `Player.sendOverlayMessage(...)`, `Inventory.placeItemBackInInventory(..., Prediction.SERVER_ONLY)`.
   - Fixed `Config.java` Vineflower-hoisted `BUILDER.push`/`pop` ordering so config keys sit in their intended sections; switched `ModConfig.Type.COMMON` -> `Type.LOCAL` and `FMLEnvironment.dist` -> `FMLEnvironment.getDist()` in `Aeroworks.java`.
   - Rewrote `GamepadInput.java` as a clean zero-GLFW no-op stub (SDL3 stack).
   - Rewrote `MechanicalServoDialWidget.java` using pure `GuiGraphicsExtractor` segmented ring drawing + `InputConstants.isKeyDown(KEY_LSHIFT/KEY_RSHIFT)` + SDL3 `MouseButtonEvent#isLeftMouse()` (zero custom GL shaders).
   - Ported all 5 BlockEntityRenderers (`ConsoleRenderer`, `GyroscopeRenderer`, `JoystickRenderer`, `MechanicalServoRenderer`, `StepperServoRenderer`) and both item renderers (`ConsoleItemRenderer`, `ModuleItemRenderer`) to `Create-Suite-26.4.jar`'s `SafeBlockEntityRenderer` + `com.simibubi.create.foundation.render.{CachedBuffers,MultiBufferSource}` + `TransformStack`.
   - Ported all HUD overlays (`ConsoleHudOverlay` -> `HudLayer` + `RegisterHudLayersEvent`/`VanillaHudLayers`, `AnalogCaptureOverlay`), textures/icons (`GuiPipeline.TEXTURED`), widgets (`HoverTintIconButton`), and screens (`MechanicalServoScreen` -> `CreateAbstractSimiScreen`, `ConsoleScreen`, `ModuleConfigScreen`, `ModuleScreen`) with `0xFF` alpha text colors and `g.item(...)`/`g.text(...)`/`g.setTooltipForNextFrame(...)`.
   - Ported `C2SOpenModuleMenu` & `C2SOpenHeldModuleMenu` to `IMenuProviderExtension#writeClientSideData`.
   - Ported `AeroworksRecipeSerializers`, `ResetModuleRecipe`, and `TransformModuleRecipe` to MC 26.4 `CustomRecipe`/`CraftingRecipe`/`ShapelessRecipe.{MAP_CODEC,STREAM_CODEC,SERIALIZER}`.
   - Ported `ConsoleDeskOutlineRenderer` to `ExtractBlockOutlineRenderStateEvent#addCustomRenderer` with `setLineWidth(1.0F)`.
   - Ported `ModulePartials` to MC 26.4 `BlockStateModel`/`BlockStateModelPart`/`BakedQuad.position(int)`.
   - Ported `AeroworksKeys` to `KeyMapping.Category` + `InputConstants.Type.KEYBOARD`.
   - Ported `ConsoleControlClient` to `ClientInput`/`Input.EMPTY` and `RenderHudLayerEvent.Pre`/`VanillaHudLayers.CROSSHAIR`.
   - Ported `AnalogCapture` to `InputConstants.grabMouse`/`releaseMouse`.
   - Ported `DeskSkin` item serialization to `ItemStack.CODEC` with `NbtOps.INSTANCE`.
3. **Metadata & Resources**:
   - Normalized `META-INF/neoforge.mods.toml` (`loaderVersion="[13,)"`, `neoforge="[26.4.0-beta,)"`, `minecraft="[26.4,26.5)"`, `sable="[2.0.0,)"`, removed absent `driveby*` mixin entries).
   - Added `pack.mcmeta` (`min_format: [104, 0]`, `max_format: [129, 0]`).
   - Updated `aeroworks.mixins.json` and `aeroworks-simulated.mixins.json` to `JAVA_25`.
   - Generated all **42** `assets/aeroworks/items/*.json` definitions (including constant tint `-11140863` on `stepper_servo.json`).
   - Flattened all **51** recipe ingredients in `data/aeroworks/recipe/*.json` to MC 26.4 string format.

## Caveats
- **Copycat desk dynamic skinning**: `DeskSkinModel` delegates directly to the base copycat desk/stand `BlockStateModel` (renders cleanly without dynamic per-zone `BakedQuad` cropping).
- **Custom 3D item renderers**: `AeroworksClient` no longer registers `IClientItemExtensions#getCustomRenderer()` (removed in MC 26.4); items render via generated `assets/aeroworks/items/*.json`.
- **Socket ghost placement preview**: `SocketPlacementClient#onRenderLevelStage` is a no-op pending MC 26.4 `RenderPass` geometry port (removal highlight `Outliner` remains active).
- **Gamepad / raw joystick polling**: `GamepadInput` is stubbed (zero `org.lwjgl.glfw` dependency on SDL3 stack); keyboard/mouse console control works natively.
- **Mechanical Servo dial ring**: Rendered with segmented `GuiGraphicsExtractor.fill(...)` quads instead of the removed GL `servo_dial` shader (100% Vulkan-compatible).
- **Console/Servo screen 3D previews**: Use scaled `g.item(...)` previews instead of legacy `Lighting.setupFor3DItems()` / `BufferSource.endBatch()`.
- **Legacy 1.21.1 Joystick NBT migration**: `JoystickBlockEntity#migrateLegacyTag` is a no-op (MC 26.4 uses `CreateItemStackHandler` `ValueInput`).
- **Absent optional deps**: `drivebysable` and `drivebywire` compat modules & mixin configs are excluded cleanly.
- **Coexistence**: Inherits `sable` Profile A boundary (no `VS2-Suite` or `ScalableLux`).

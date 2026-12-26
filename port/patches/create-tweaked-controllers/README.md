# Create Tweaked Controllers (`create_tweaked_controllers`) — MC 26.4 Port

- **Target stack**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Temurin JDK 25 (`--release 25`, bytecode major `69`) / Vulkan + SDL3
- **Metadata**:
  - `mod_id`: `create_tweaked_controllers`
  - `mod_name`: `Create Tweaked Controllers`
  - `mod_version`: `1.2.7-mc26.4`
  - `license`: `MIT`
  - `authors`: `getItemFromBlock`
  - Dependencies: `neoforge [26.4.0-beta,)`, `minecraft [26.4,26.5)`, `create [6.0.0,)`
- **Output JAR**: `out/jars/create_tweaked_controllers-1.2.7-mc26.4.jar` (280,892 B, 94 classes)
- **SHA-256**: `0C327DDB3AEE3B8AD9D2DF4C70F06077613B74329A770B14DA7B11492F064011`
- **Verification**: `verify_jar.py` — `[PASS] create_tweaked_controllers-1.2.7-mc26.4.jar: 94 classes, max_major=69, errors=0, warnings=0, 0 new link problems`

## Key Migration Changes
1. Fixed `gradle.properties` and `META-INF/neoforge.mods.toml` real metadata & deps (`create_tweaked_controllers` `1.2.7-mc26.4`, MIT, `getItemFromBlock`).
2. Audited `create_tweaked_controllers.mixins.json`: `KineticBlockEntityMixin` targets `KineticBlockEntity.getFlickerScore()` (`public int getFlickerScore();` verified in `Create-Suite-26.4.jar`). `compatibilityLevel: JAVA_25`.
3. **Full SDL3 migration (zero `org.lwjgl.glfw` imports)**:
   - `GamepadInputs` -> `org.lwjgl.sdl.SDLGamepad` (with graceful one-time warn fallback if SDL gamepad subsystem isn't active).
   - `JoystickInputs` -> `org.lwjgl.sdl.SDLJoystick` (with graceful one-time warn fallback).
   - `MouseCursorHandler` -> `org.lwjgl.sdl.SDLMouse.SDL_GetMouseState` (+ `MouseHandler.getScaledXPos/getScaledYPos` fallback).
   - `KeyboardInput` / `ControlProfile` -> `InputConstants.KEY_*` (`KEY_RETURN`), `InputConstants.Type.KEYBOARD`, `KeyEvent(key, 0, 0, false)`, and `MouseButtonInput(1)` (SDL3 1-based left mouse button).
4. **GUI / Rendering (Vulkan / RenderPearl)**:
   - Migrated all `GuiGraphicsExtractor` calls: `blit(GuiPipeline.TEXTURED, ...)`, `text`/`centeredText` with explicit `0xFF` alpha byte on every text color, `item(...)`, `setComponentTooltipForNextFrame(...)`, `pose().pushMatrix()/popMatrix()`.
   - Removed all `RenderSystem.setShader*` / `Tesselator` / `BufferUploader` / `graphics.setColor` calls (`PlainRectRenderer` uses `GuiPipeline.TEXTURED` / `fill`).
   - Migrated `RegisterHudLayersEvent`, `VanillaHudLayers.HOTBAR`, `HudLayer`, `mc.gui.screen()`, `mc.gui.setScreen()`, `RenderTypes.textSeeThrough`, `LightCoordsUtil.FULL_BRIGHT`, `getRawHoveredSlot()`.
   - Migrated `AbstractSimiWidget` subclasses (`extractWidgetRenderState`), `ColoredButton` (`extractContents`), `ModMainConfigButton` (`extractContents`), `InputList` (`extractContent`, `NarrationTrigger`), `ModConfigScreen` (NeoForge `ConfigurationScreen`, `ConfirmLinkScreen.confirmLinkNow`), and all `InputConfig` screens (`extractRenderState`).
   - Migrated `TweakedLecternControllerRenderer` to `DataComponents.ITEM_MODEL` + `ModelManager.getItemModel`.
5. **Networking / Menus / Transfer / Memory Safety**:
   - `TweakedLinkedControllerItem`: `IMenuProviderExtension.writeClientSideData`, `InteractionResult`, `CreateItemStackHandler`, `addCooldown(ItemStack, 2)`.
   - `TweakedLinkedControllerMenu` / `ControllerItemSlot`: `CreateItemStackHandler`, `ResourceHandlerSlot` (`Slot.Section.CONTAINER`), `ContainerInput`, `playerInventory.getSelectedItem()`.
   - `ModPackets`: `ClientPacketDistributor.sendToServer`; `ModSyncedPeripheral`: `PacketDistributor.sendToAllPlayers`.
   - `TweakedLinkedControllerServerHandler`: replaced removed `WorldAttached` with synchronized `WeakHashMap` wrapper (prevents `Level` leaks).
   - `TweakedLecternControllerBlock` / `BlockEntity`: `affectNeighborsAfterRemoval`, `getAnalogOutputSignal(..., Direction)`, `getCloneItemStack(LevelReader, ...)`, `getBooleanOr`, UUID stored as `String`.
   - Zero `org.lwjgl.glfw`, `org.lwjgl.opengl`, `GlStateManager`, or `dev.oalgocraft.port` references. All blocks/items registered via Registrate 26.4 (`.setId(ResourceKey)` verified).

## Caveats
- `ControllerButton`/`DigitIcon` no longer tint textures via global `RenderSystem.setShaderColor` (removed in Vulkan/RenderPearl); icons render untinted cleanly. `PlainRect` trigger bars preserve full RGBA color via `graphics.fill`.
- `TweakedLinkedControllerItem.initializeClient` (`SimpleCustomRenderer`) was removed because `IClientItemExtensions` item custom renderers migrated to `SpecialModelRenderer` in 26.4; the item uses its bundled `items/` / model JSON cleanly.
- SDL3 gamepad/joystick button mapping assumes standard SDL3 controller layout and gracefully disables polling with a single warning if SDL gamepad natives are unavailable (e.g., headless server/test runs).

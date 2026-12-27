# lever drugster (`analogleverdrag`) — MC 26.4 Port

- **Upstream**: `lever-drugster-1.8.9.jar` (MC 1.21.1 / NeoForge)
- **Output JAR**: `out/jars/analogleverdrag-1.8.9-mc26.4.jar`
- **SHA-256**: `CE0613D931B029E07CFC9BBF8D8EE1D99BF9199B9F3F08442BBB671F045CAA6F`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Create `6.0.11` / Java 25 (major `69`)
- **Verification**: `verify_jar.py` PASS (`55 classes, max_major=69, errors=0, warnings=0, 55 changed classes, 0 new problems`)

## Key Migration Changes
1. **Metadata**: Fixed `modId` from staged `lever_drugster` to real **`analogleverdrag`**, version `1.8.9-mc26.4`, `displayName="lever drugster"`. NO dependency on Sable/Aero/Simulated.
2. **Mixins (`JAVA_25`)**:
   - Removed optional `SimulatedThrottleMouseMoveMixin` (targeting absent `dev.simulated_team.simulated.*`) from `analogleverdrag.mixins.json` and deleted the `.java` file.
   - All 7 remaining mixin targets verified present against live MC 26.4 / `Create-Suite-26.4.jar`.
   - Fixed `(Object)this` casts in `MouseHandlerMixin` and `RedstoneSignalMixin`.
3. **Zero GLFW / SDL3 Migration**:
   - Replaced all `org.lwjgl.glfw.GLFW` calls (`glfwGetMouseButton`, `glfwGetCursorPos`) across `ClientEvents`, `LeverDragClient`, and `SimulatedThrottleWheelCompat` with **`org.lwjgl.sdl.SDLMouse.SDL_GetMouseState`** (+ `MemoryStack` `FloatBuffer` for cursor coords) using SDL3 1-based mouse buttons.
4. **GUI / HUD / Input / MC 26.4 APIs**:
   - `ClientConfigScreen`: Migrated `render` -> `extractRenderState(GuiGraphicsExtractor)`, `Matrix3x2fStack` (`pushMatrix`/`popMatrix`/`translate`/`scale`/`rotate`), `text` (with `| 0xFF000000` alpha), `centeredText`, `GuiPipeline.TEXTURED` on `blit`, `setVisible`, `I18n.get` fallback, `minecraft.gui.setScreen`, and SDL3 `MouseButtonEvent` (`isLeftMouse()` / `x()` / `y()`).
   - `ClientOverlay`: Migrated `RegisterGuiLayersEvent` -> `RegisterHudLayersEvent`, `HudLayer#render(GuiGraphicsExtractor)`, `minecraft.gui.hud.isHidden()`, `Matrix3x2fStack`, `text` (preserved dynamic `argb(textAlpha, 255, 255, 255)`), `GuiPipeline.TEXTURED`.
   - `ClientKeyMappings`: Migrated to `KeyMapping.Category.register(...)` and `InputConstants.Type.KEYBOARD`.
   - `ClientEvents`, `LeverDragClient`, `ControllableCompat`, `ServerboundWrenchPickup`, `CommonEvents`, `AnalogLeverDrag`: `ModConfig.Type.LOCAL`, `BreakBlockEvent`, `ClientPacketDistributor.sendToServer`, `player.swing(..., SwingAnimation.DEFAULT, true)`, `player.drop(..., Prediction.PREDICTED)`, `spawnAfterBreak(..., player)`, `options.invertMouseY()`, `getCooldowns().isOnCooldown(held)`, `Math.clamp`, `minecraft.gui.screen()`, `.dimension().identifier()`, `SharedConstants.getCurrentVersion().name()`, `ConfirmLinkScreen.confirmLink(..., URI.create(...))`, `EnumProperty<Direction>` check in `LeverAccess`.

## Caveats
- `SimulatedThrottleMouseMoveMixin` was removed because Sable/Simulated is absent in the target pack; `SimulatedThrottleWheelCompat` remains reflection-guarded and safely no-ops when absent.

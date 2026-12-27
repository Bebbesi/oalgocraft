# ae2ct (AE2: Crafting Tree) — MC 26.4 Port

- **Mod ID**: `ae2ct`
- **Version**: `26.4-1.1.1`
- **Target**: Minecraft `26.4` / NeoForge `26.4.0.32-beta` / Java 25 (`--release 25`, class major 69) / Vulkan
- **Dependencies**: `AE2-Suite-26.4.jar`, `JEI-Suite-26.4.jar`

## Changes
- `AE2ct` / `JeiItem`: `ResourceLocation` -> `Identifier`.
- `Base`: Removed unavailable `EMI` branch (`EmiItem.java` deleted); JEI integration retained.
- `ChangeButton` / `SettingScreen` / `CraftingTreeScreen` / `Ae2CraftConfirmScreen`: `appeng.client.gui.Icon` -> `appeng.util.Icon`; removed unused `Minecraft.getInstance().getItemRenderer()` call; fixed decompiler cast `(CraftConfirmScreen)(Object)this`.
- `CraftingTreeScreen` & `CraftingTreeWidget`:
  - `GuiGraphics` -> `GuiGraphicsExtractor` (`Matrix3x2fStack`, `GuiPipeline.TEXTURED`, `horizontalLine`/`verticalLine`, `text`).
  - `appeng.api.client.AEKeyRendering` -> `appeng.client.api.AEKeyRendering`.
  - `FastColor.ARGB32` -> `ARGB` (full `0xFF` alpha).
  - SDL3 1-based mouse handling: replaced `btn == 0/1/2` with `MouseButtonEvent.isLeftMouse()` / `isRightMouse()` / `isMiddleMouse()`.
  - Updated `keyPressed` to `KeyEvent` + `InputConstants.KEY_*` constants; fixed duplicate `p` local variable from decompiler.
- `ScreenshotHelper`: Replaced OpenGL/RenderTarget/RenderSystem screenshot pipeline with pure Java2D `BufferedImage` rendering (zero GL calls, Vulkan-safe). Updated `ClickEvent` -> `ClickEvent.OpenFile(File)` and `net.minecraft.util.Util`.
- `ae2ct.mixins.json`: `compatibilityLevel: "JAVA_25"`, moved `Ae2CraftConfirmScreen` into `"client"` (prevents dedicated server crash).
- Updated `META-INF/neoforge.mods.toml` (`loaderVersion = "[13,)"`, `neoforge = "[26.4.0-beta,)"`, `minecraft = "[26.4,26.5)"`) and added `pack.mcmeta` (`pack_format: 104, min_format: 84, max_format: 129`).

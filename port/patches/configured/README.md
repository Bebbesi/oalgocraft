# configured (Configured) — Minecraft 26.4 / NeoForge 26.4.0.32-beta Port

- **Upstream source:** `MrCrayfish/Configured` (`v2.7.6+26.2`, license: `LGPL-3.0`)
- **Artifact:** `configured-neoforge-2.7.6+26.4.jar` (`modId=configured`, `version=2.7.6`)
- **Verification:** `testzip()==None`, `114` classes, max class major `69` (Java 25), `0` GL/GLFW/GlStateManager references
- **Patch diff:** `changes.patch.txt`

## Summary of 26.4 Changes
- **Build & Dependencies (`build.gradle`, `gradle.properties`, `common/build.gradle`, `neoforge/build.gradle`):**
  - Updated `net.neoforged.moddev` to `2.0.150`, `minecraft_version=26.4`, `neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`, `neoforge_version_range=[26.4,)`, and `framework_version=0.14.6` (linked against `framework-neoforge-0.14.6+26.4-signed.jar`).
- **26.4 GUI & Rendering APIs (`common/`):**
  - Migrated `RenderPipelines.GUI_TEXTURED` to `net.minecraft.client.gui.GuiPipeline.TEXTURED`.
  - Updated `extractRenderState`, `extractWidgetRenderState`, `extractContents`, `extractListItems`, and `extractContent` signatures to match Minecraft 26.4 (reading cursor position via `GuiGraphicsExtractor.mouseX()` / `mouseY()`).
  - Updated `Screen.INWORLD_HEADER_SEPARATOR` / `INWORLD_FOOTER_SEPARATOR` to `Screen.HEADER_SEPARATOR` / `Screen.FOOTER_SEPARATOR` in `ConfirmationScreen`.
  - Updated `AbstractWidget.isHoveredOrFocused()` to `isHovered() || isFocused()`, `AbstractWidget.visible` to `isVisible()` / `setVisible(true)`, `FormattedText.getString()` to `getString(FormattedText.DEFAULT_MAX_ITERATION)`, `NarratableEntry.narrationPriority()` to `narrationPriority(NarrationTrigger)`, and `DirectoryValidator.validateSymlink` to `validateAndResolveLink`.
  - Replaced `org.lwjgl.glfw.GLFW` constants in `ListMenuScreen` and `NeoForgeClientEvents` with `com.mojang.blaze3d.platform.InputConstants`.
- **NeoForge Config Types (`neoforge/`):**
  - Migrated `ModConfig.Type.COMMON` to `ModConfig.Type.LOCAL` and `ModConfig.Type.SERVER` to `ModConfig.Type.SYNCED` in `NeoForgeConfig`, `NeoForgeConfigProvider`, and `NeoForgeServerPlayHandler`.

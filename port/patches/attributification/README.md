# attributification — MC 26.4 / NeoForge 26.4.0.32-beta

- **Modrinth slug:** `attributification`
- **Mod ID:** `attributification`
- **Version:** `2.1.2`
- **License:** `MIT`
- **Upstream repo:** `https://github.com/kcorp12/attributification`
- **Base commit:** `4699938` (`main`)
- **Outcome:** `PASS` (`.\gradlew.bat :26.4-neoforge:build --no-daemon`, `BUILD SUCCESSFUL`)
- **Built JAR:** `C:\Users\User\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\attributification-neoforge-2.1.2+26.4.jar`
- **Verification:**
  - `zipfile.testzip() == None`: PASS
  - `META-INF/neoforge.mods.toml`: `modLoader="javafml"`, `modId="attributification"`, `version="2.1.2"`, deps `neoforge="[26.4.0.32-beta,)"`, `minecraft="[26.4]"`
  - Bytecode scan: 123 classes, max class major 69 (Java 25), 0 GL/GLFW/GlStateManager refs
- **Changes:**
  - Added `26.4-neoforge` Stonecutter target (`settings.gradle.kts`, `stonecutter.properties.toml`, `stonecutter.gradle.kts` with `net.neoforged.moddev 2.0.150` and `neoforge 26.4.0.32-beta`).
  - Updated GUI compat layer (`CompatScreen`, `CompatObjectEntry`, `CompatContainerEntry`, `GuiGfx`) for MC 26.4 `extractRenderState(GuiGraphicsExtractor)` / `extractContent(GuiGraphicsExtractor, boolean)`.
  - Updated `MappingsScreen` (`convertButton.setVisible(hasLegacy)`) and `MappingEntryScreen` (`NarratableEntry.narrationPriority(NarrationTrigger)`).

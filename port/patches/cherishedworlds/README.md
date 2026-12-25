# cherishedworlds — MC 26.4 / NeoForge 26.4.0.32-beta

- **Modrinth slug:** `cherished-worlds`
- **Mod ID:** `cherishedworlds`
- **Version:** `18.0.0+26.4`
- **License:** `LGPL-3.0-or-later`
- **Upstream repo:** `https://github.com/illusivesoulworks/cherishedworlds`
- **Base commit:** `e5a566e` (`26.x`)
- **Outcome:** `PASS` (`.\gradlew.bat :neoforge:build --no-daemon`, `BUILD SUCCESSFUL`)
- **Built JAR:** `C:\Users\User\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\cherishedworlds-neoforge-18.0.0+26.4.jar`
- **Verification:**
  - `zipfile.testzip() == None`: PASS
  - `META-INF/neoforge.mods.toml`: `modLoader="javafml"`, `modId="cherishedworlds"`, `version="18.0.0+26.4"`, deps `neoforge="[26.4,)"`, `minecraft="[26.4,)"`
  - Bytecode scan: 31 classes, max class major 69 (Java 25), 0 GL/GLFW/GlStateManager refs
- **Changes:**
  - Bumped `net.neoforged.moddev` to `2.0.150` in `build.gradle` and updated `gradle.properties` for `26.4` (`neo_form_version=26.4-1`, `neoforge_version=26.4.0.32-beta`).
  - Commented out `fabric` and `forge` subprojects in `settings.gradle` for NeoForge-only 26.4 build.
  - Updated `AbstractFavoritesListWidget.java` and `FavoriteCreateWorldWidget.java` for MC 26.4: `RenderPipelines.GUI_TEXTURED` -> `GuiPipeline.TEXTURED` and `extractWidgetRenderState(GuiGraphicsExtractor)` using `graphics.mouseX()` / `graphics.mouseY()`.

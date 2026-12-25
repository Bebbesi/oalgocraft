# beginnersdelight — MC 26.4 / NeoForge 26.4.0.32-beta

- **Modrinth slug:** `beginners-delight`
- **Mod ID:** `beginnersdelight`
- **Version:** `0.8.1`
- **License:** `LGPL-3.0-only`
- **Upstream repo:** `https://github.com/ksoichiro/BeginnersDelight`
- **Base commit:** `ab64c43` (`main`)
- **Outcome:** `PASS` (`.\gradlew.bat build --no-daemon`, `BUILD SUCCESSFUL`)
- **Built JAR:** `C:\Users\User\Desktop\oalgo\oalgocraft\_build\port-26-4-extra\ported\beginnersdelight-neoforge-26.4-0.8.1.jar`
- **Verification:**
  - `zipfile.testzip() == None`: PASS
  - `META-INF/neoforge.mods.toml`: `modLoader="javafml"`, `modId="beginnersdelight"`, `version="0.8.1"`, deps `neoforge="[26.4.0.32-beta,)"`, `minecraft="[26.4,26.5)"`
  - Bytecode scan: 38 classes, max class major 69 (Java 25), 0 GL/GLFW/GlStateManager refs
- **Changes:**
  - Replaced Architectury Loom `1.17.491` (which fails on MC 26.4 `"3-mojang"`) with a standalone `net.neoforged.moddev 2.0.150` build in `build.gradle` / `settings.gradle` compiling `common/26.4`, `neoforge/26.4`, and `neoforge/gamerule-modern`.
  - Updated `neoforge/26.4/src/main/resources/META-INF/neoforge.mods.toml` (`modLoader="javafml"`, `loaderVersion="[4,)"`, `neoforge="[26.4.0.32-beta,)"`, `minecraft="[26.4,26.5)"`).
  - Updated `VillageCommand.java` (`Commands.LEVEL_GAMEMASTERS` -> `new PermissionCheck.Require(Permissions.COMMANDS_GAMEMASTER)`).
  - Updated `VillageConfigScreen.java` (`Screen.extractRenderState(GuiGraphicsExtractor)`, `AbstractWidget.extractRenderState(GuiGraphicsExtractor)`, `Entry.extractContent(GuiGraphicsExtractor, boolean)`).
